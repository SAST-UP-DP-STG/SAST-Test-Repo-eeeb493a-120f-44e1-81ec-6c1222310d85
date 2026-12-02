from slack_sdk.errors import SlackApiError
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
import time
from typing import List, Dict
from utilities.logger import logger
from utilities.config import Config
from thread_summary_store import ThreadSummaryStore
from prompt_system import PromptSystem
from agent import DevOpsAgent
from thread_archiver import ThreadArchiver
from tools.argocd import get_all_argocd_tools
from langchain_community.agent_toolkits.github.toolkit import GitHubToolkit
from langchain_community.utilities.github import GitHubAPIWrapper
import re
from slack import get_user_details_from_slack, get_user_details_as_string, slack_client

# Initialize components
app = App(token=Config.SLACK_CLIENT_TOKEN)

# Bedrock client now handled by LangChain agent

thread_store = ThreadSummaryStore()
prompt_system = PromptSystem()

# Initialize GitHub tools
github = GitHubAPIWrapper(github_repository=Config.GITHUB_REPOSITORY, github_app_id=Config.GITHUB_APP_ID, github_app_private_key=Config.GITHUB_APP_PRIVATE_KEY, github_base_branch=Config.GITHUB_BASE_BRANCH)
toolkit = GitHubToolkit.from_github_api_wrapper(github)
github_tools = toolkit.get_tools()

# Fix tool names for OpenAI API compatibility (convert to snake_case)
for tool in github_tools:
    tool.name = re.sub(r'[^a-zA-Z0-9_.-]', '', tool.name.lower().replace(" ", "_"))

# Initialize LangChain agent with tools (direct approach)
agent = DevOpsAgent(tools=[*get_all_argocd_tools(), *github_tools, get_user_details_from_slack])


def get_thread_history(channel_id: str, thread_ts: str, limit: int = None) -> List[Dict]:
    """Fetch the full thread history for context."""
    try:
        logger.debug(f"Fetching thread history for channel: {channel_id}, thread: {thread_ts}")
        response = slack_client.conversations_replies(
            channel=channel_id,
            ts=thread_ts,
            limit=limit or Config.MAX_NUM_OF_MESSAGES_IN_CONTEXT
        )
        messages = response.get("messages", [])
        logger.debug(f"Retrieved {len(messages)} messages from thread")
        return messages
    except SlackApiError as e:
        logger.error(f"Error fetching thread history: {e.response['error']}")
        return []


def get_ai_response(messages: List[Dict], similar_threads: List[Dict] = None, user_details: str = "") -> str:
    """Get AI response using LangChain agent with tool calling."""
    try:
        logger.info("Requesting AI response from LangChain agent")

        # Build prompts using the prompt system
        # Note: LangChain automatically handles tool descriptions when tools are bound
        system_prompt = prompt_system.build_system_prompt(similar_threads, user_details)
        user_prompt = prompt_system.build_user_prompt(messages)

        # Use the LangChain agent instead of direct Bedrock calls
        ai_response = agent.invoke(system_prompt, user_prompt)

        if ai_response:
            logger.info("Successfully received AI response from LangChain agent")
            return ai_response
        else:
            logger.error("Agent returned empty response")
            return None

    except Exception as e:
        logger.error(f"Error getting AI response from agent: {str(e)}")
        return None


def handle_escalation(channel_id: str, thread_ts: str, escalation_type: str, reason: str):
    """Handle escalation of issues to DevOps team."""
    try:
        if escalation_type == "URGENT":
            message = f"🚨 URGENT ESCALATION 🚨\n{reason}\n\n{Config.ONCALL_TAG} please handle immediately!"
        elif escalation_type == "NORMAL":
            message = f"Escalation: {reason}\n\n{Config.ONCALL_TAG} please assist when available."
        elif escalation_type == "TICKET":
            message = f"This issue requires a JIRA ticket.\n{reason}\nPlease create a ticket at: <{Config.JIRA_CREATE_TICKET_URL}|OPS Backlog>\n\nYou can continue the conversation here or {Config.ONCALL_TAG} will assist when available."
        else:
            message = f"Escalation needed: {reason}\n\n{Config.ONCALL_TAG} please assist."

        slack_client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts,
            text=message
        )

        # Thread is now escalated - future decisions based on thread history

    except SlackApiError as e:
        logger.error(f"Error handling escalation: {e.response['error']}")


def add_reaction(channel_id: str, message_ts: str, reaction_name: str = "robot_face"):
    """Add robot face reaction to indicate AI processing."""
    try:
        slack_client.reactions_add(
            channel=channel_id,
            timestamp=message_ts,
            name=reaction_name
        )
    except SlackApiError as e:
        logger.warning(f"Could not add reaction: {e.response['error']}")


def remove_reaction(channel_id: str, message_ts: str, reaction_name: str = "robot_face"):
    """Remove robot face reaction."""
    try:
        slack_client.reactions_remove(
            channel=channel_id,
            timestamp=message_ts,
            name=reaction_name
        )
    except SlackApiError as e:
        logger.warning(f"Could not remove reaction: {e.response['error']}")


def handle_message(event):
    """Process incoming message events - simplified version."""
    channel_id = event["channel"]
    thread_ts = event.get("thread_ts", event["ts"])
    message_ts = event["ts"]
    user_id = event.get("user", "")

    # Check message length
    message_text = event.get("text", "")
    if len(message_text) > Config.MAX_USER_MESSAGE_LENGTH:
        slack_client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts,
            text=f"Your message is too long. Please keep messages under {Config.MAX_USER_MESSAGE_LENGTH} characters."
        )
        return

    logger.info(f"Processing message in channel: {channel_id}")

    # Get user details for context
    user_details = get_user_details_as_string(user_id)

    # Get thread history
    thread_history = get_thread_history(channel_id, thread_ts)

    # Find similar threads for context
    similar_threads = []
    if not event.get('thread_ts'):  # Only for new threads
        try:
            similar_threads = thread_store.find_similar_threads(message_text, Config.MAX_NUM_OF_SIMILAR_THREADS)
        except Exception as e:
            logger.error(f"Error finding similar threads: {e}")

    # Add robot face reaction to indicate AI processing
    add_reaction(channel_id, message_ts)

    # Get AI response with user details context
    ai_response = get_ai_response(thread_history, similar_threads, user_details)

    if not ai_response:
        slack_client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts,
            text=f"I'm sorry, I couldn't generate a response.\n{Config.ONCALL_TAG} please handle this."
        )
        remove_reaction(channel_id, message_ts)
        # Thread failed - future decisions based on thread history
        return

    # Remove surrounding double quotes if present
    if (ai_response.startswith('"') and ai_response.endswith('"')) or (ai_response.startswith('`') and ai_response.endswith('`')):
        ai_response = ai_response[1:-1]

    ai_response = ai_response.replace("**", "*")  # Sometimes LLM returns **bold** instead of *bold*

    # Handle escalation responses
    if "ESCALATE_" in ai_response:
        clean_ai_response = ai_response[ai_response.find("ESCALATE_"):].replace("*", "").strip()
        parts = clean_ai_response.split(": ", 1)
        escalation_type = parts[0].replace("ESCALATE_", "")
        reason = parts[1] if len(parts) > 1 else "Issue requires DevOps attention"
        if reason[-1] == "`" and reason.count("`") == 1:
            reason = reason[:-1]
        handle_escalation(channel_id, thread_ts, escalation_type, reason)
        remove_reaction(channel_id, message_ts)
        return

    # Send normal response
    try:
        # Check if this is first bot response to greet user
        is_first_bot_response = not any(msg.get("user") == Config.SLACK_BOT_MEMBER_ID for msg in thread_history)

        if is_first_bot_response:
            response_text = f"Hello <@{event['user']}>!\nI'm an AI bot that will try to help you with this issue. If I can't resolve it, I will escalate to the DevOps team, or you can ask me to escalate at any time.\n\n{ai_response}"
        else:
            response_text = ai_response

        slack_client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread_ts,
            text=response_text
        )

        remove_reaction(channel_id, message_ts)

    except SlackApiError as e:
        logger.error(f"Error sending message: {e.response['error']}")
        remove_reaction(channel_id, message_ts)


def should_bot_respond_to_thread(channel_id: str, thread_ts: str, current_message_text: str = "") -> bool:
    """Check if bot should respond to this thread based on thread state."""
    try:
        # Get thread history to analyze state
        thread_history = get_thread_history(channel_id, thread_ts, limit=50)
        if not thread_history:
            return True  # If we can't get history, assume we should respond

        # Check if DevOps team has already responded
        for msg in thread_history:
            if msg.get('user') in Config.DEVOPS_TEAM_MEMBERS_IDS:
                logger.debug(f"DevOps team member already responded in thread: {thread_ts}")
                return False

        # Check if bot has already escalated this thread
        bot_user_id = Config.SLACK_BOT_MEMBER_ID
        for msg in thread_history:
            if (msg.get('user') == bot_user_id and
                msg.get('text') and
                    ('ESCALATE' in msg.get('text', '') or Config.ONCALL_TAG in msg.get('text', ''))):
                logger.debug(f"Bot already escalated thread: {thread_ts}")
                return False

        # Check if bot already failed to respond in this thread
        for msg in thread_history:
            if (msg.get('user') == bot_user_id and
                msg.get('text') and
                    "I'm sorry, I couldn't generate a response" in msg.get('text', '')):
                logger.debug(f"Bot already failed to respond in thread: {thread_ts}")
                return False

        return True
    except Exception as e:
        logger.error(f"Error checking thread state for {thread_ts}: {e}")
        return True  # If error, err on side of responding


def should_skip_event(event):
    """Check if we should skip processing this event."""

    # Skip if not in allowed channels
    if event.get('channel') not in Config.ALLOWED_CHANNELS:
        logger.debug(f"Skipping event because channel is not allowed: {event.get('channel')}")
        return True

    # Skip certain event subtypes
    subtypes_to_skip = {
        'channel_join', 'channel_leave', 'message_changed', 'message_deleted',
        'thread_broadcast', 'bot_message', 'channel_topic', 'channel_purpose',
        'channel_name', 'channel_archive', 'channel_unarchive', 'pinned_item', 'unpinned_item'
    }

    subtype = event.get('subtype')

    # Skip if: has skippable subtype, is from bot, or has no text
    if (subtype in subtypes_to_skip or
        event.get('bot_id') is not None or
        'text' not in event or
            not event.get('text').strip()):
        return True

    thread_ts = event.get("thread_ts", event.get("ts"))
    message_text = event.get('text', '')

    # Check for bot tagging override before auto-leave logic
    bot_tagged = f"<@{Config.SLACK_BOT_MEMBER_ID}>" in message_text
    if bot_tagged:
        logger.debug(f"Bot tagged in message, responding in thread: {thread_ts}")
        return False

    # Skip old messages/threads
    current_time = time.time()
    thread_time = float(thread_ts)
    message_time = float(event.get('ts', current_time))

    if (current_time - thread_time > Config.THREAD_AGE_LIMIT_SECS or
            current_time - message_time > Config.MESSAGE_AGE_LIMIT_SECS):
        logger.debug(f"Skipping old thread/message: {thread_ts}")
        return True

    # Auto-leave if DevOps team member responds, UNLESS bot is tagged
    if event.get('user') in Config.DEVOPS_TEAM_MEMBERS_IDS and not bot_tagged:
        logger.debug(f"DevOps team member responded, leaving thread: {thread_ts}")
        return True

    # Check if bot should respond to this thread based on state
    if not should_bot_respond_to_thread(event.get('channel'), thread_ts, message_text):
        return True

    return False


@app.event("app_home_opened")
def handle_app_home_opened(body, logger):
    """Handle app home opened events (no action needed)."""
    pass


@app.event("message")
def handle_message_events(event, say):
    """Handle incoming message events."""
    if should_skip_event(event):
        logger.debug(f"Skipping event type: {event.get('subtype', 'regular message')}")
        return

    handle_message(event)


if __name__ == "__main__":
    logger.info("Starting Slack bot with Azure OpenAI...")
    try:
        # Health checks
        logger.info("Performing startup health checks...")

        # Check vector store health
        if not thread_store.health_check():
            logger.error("Vector store health check failed")
            raise RuntimeError("Vector store is not accessible")

        # Log vector store stats
        stats = thread_store.get_stats()
        logger.info(f"Vector store stats: {stats}")

        # Start thread archiver in background
        logger.info("Starting daily thread archiver...")
        archiver = ThreadArchiver()
        archiver.start()

        # Start the bot
        handler = SocketModeHandler(app_token=Config.SLACK_SOCKET_TOKEN, app=app)
        logger.info("Bot startup complete, listening for messages...")
        handler.start()

    except KeyboardInterrupt:
        logger.info("Bot shutdown requested")
    except Exception as e:
        logger.error(f"Error: {str(e)}")
