# AskDevOps AI

## About The Project

The DevOps AI Assistant is a Slack bot that leverages LLM to provide intelligent responses to DevOps-related questions. It uses a local ChromaDB vector database to store and search through historical Slack conversations, enabling it to provide context-aware answers based on past solutions and discussions.

### Features

- **AI-Powered Responses**: Uses AWS Bedrock or Azure OpenAI to generate intelligent, context-aware responses to DevOps questions
- **Multi-Provider Support**: Flexible configuration to use AWS Bedrock, Azure OpenAI, or mix both providers for different components
- **Historical Context**: Searches through archived Slack conversations to find similar past discussions and solutions
- **Thread Management**: Automatically archives completed conversations for future reference and learning
- **Smart Formatting**: Properly formats responses for Slack with appropriate markdown and code blocks
- **Auto-Leave Logic**: Automatically stops responding when DevOps team members take over conversations

### Architecture

The system consists of:

- **Slack Bot**: Python Flask application using Slack Bolt framework
- **AI Agent**: LangChain-powered agent with tool calling capabilities
- **Vector Database**: Local ChromaDB for storing conversation summaries and embeddings
- **Thread Archiver**: Daily cron job for processing and storing completed conversations

## Configuration

### Multi-Provider Support

The bot supports both **AWS Bedrock** and **Azure OpenAI** as AI providers. Each component can be configured independently to use either provider:

```bash
# Choose provider for each component ('azure' or 'bedrock')
MAIN_MODEL_PROVIDER=bedrock          # Main agent model
SUMMARY_MODEL_PROVIDER=bedrock       # Thread summary model
EMBEDDINGS_MODEL_PROVIDER=bedrock    # Vector embeddings
```

This allows flexible deployment options - use all Bedrock, all Azure, or mix providers based on your infrastructure and preferences.

### Required OAuth Scopes

The Slack bot requires the following OAuth scopes to function properly:

- **`channels:history`**
- **`channels:read`**
- **`chat:write`**
- **`commands`**
- **`files:write`**
- **`groups:history`**
- **`groups:read`**
- **`im:history`**
- **`im:read`**
- **`mpim:read`**
- **`users:read`**
- **`users:read.email`**
- **`users.profile:read`**
- **`reactions:write`**

### Required GitHub App Permissions

The GitHub App requires the following repository permissions to access workflows and logs:

- **`Pull requests`** - Read & Write
- **`Metadata`** - Read only
- **`Issues`** - Read & Write
- **`Contents`** - Read & Write
- **`Commit statuses`** - Read only

## Usage

### Slack Commands

Simply send a message to the **#askdevops** channel:

```
How do I troubleshoot Jenkins build failures?
```

```
My Kubernetes pod keeps crashing with OOMKilled errors
```

```
What's the best way to configure monitoring for our microservices?
```

### How It Works

The bot follows this flow:

1. **User asks a question** in Slack
2. **AI searches** the vector store for similar past conversations using AWS Bedrock or Azure OpenAI
3. **AI generates** a response using AWS Bedrock or Azure OpenAI
4. **Bot responds** with the answer + relevant historical context
5. **Thread gets archived** automatically when the conversation ends

## Vector Store

The bot uses **ChromaDB** to store and search through conversation history:

**What gets stored:**

- **Thread summaries** - AI-generated summaries with Problem/Solution/Technical Details
- **Vector embeddings** - Semantic search vectors for finding similar conversations
- **Metadata** - Channel, timestamp, participants, message count

**How search works:**

- User question gets converted to embeddings
- ChromaDB finds similar historical conversations using vector similarity
- AI uses both current question + historical context to generate better answers

**Database format:**

```
Subject: Jenkins job failing with GPG key error
Summary: Problem: Jenkins deployment fails with "gpg: signing failed" error
         Solution: Set GPG_TTY environment variable, restart Jenkins agent
         Technical Details: Jenkins CI/CD, GPG signing, Linux environment
Messages: 6
Channel: C1234567890
Thread: 1708712351.539439
```

## Thread Archiver

**Daily cron job** runs at 2:00 AM Israel time using APScheduler:

**What it does:**

- Fetches all threads from the last 7 days
- Finds threads with no activity in the last 24 hours
- Generates AI summaries for each completed thread
- Creates vector embeddings and stores in ChromaDB
- Runs on startup + daily schedule (currently commented out startup run)

**Why it's useful:**

- Captures all conversations, even when the bot wasn't involved
- Creates searchable knowledge base of DevOps solutions
- Provides historical context for future questions

## Knowledge Files

The bot uses two text files to provide accurate and context-aware responses:

### known_answers.txt

Contains pre-written answers for common DevOps questions and quick solutions:

**Purpose:**

- Quick answers for frequently asked questions
- Consistent responses for common issues
- Reduces response time for known problems

### knowledge.txt

Contains organizational information about infrastructure, teams, and tools:

**Purpose:**

- Provides context about your specific environment
- Enables personalized responses with actual URLs and contact info
- Helps AI understand your infrastructure and processes

Both files are automatically loaded into the AI's context, allowing it to provide organization-specific answers instead of generic responses.

## TODO

- [ ] Check if using alternative prompting formats is better than current Markdown: XML-style tags, JSON structure, Special delimiters, Anthropic-style tags
- [ ] Add Tools (Argocd, Confluence, Github, K8S)
- [ ] Add integration with JIRA for ticket creation / check if a ticket is already open regarding the same issue
- [ ] Automatic PR creation for GH permissions
- [ ] Migrate the indexed threads to json, for safer extraction of the summary
- [ ] Change tools to subagents?
- [ ] When saving thread in index, also keep last message ts, then when checking of thread was already saved, can check if last msg ts was changed and overwrite this tread in index
- [ ] Check if its better to not summerize the old threads, just embbed the first message, and pass the whole thread to the agent.
- [ ] Remove "Relevance" from the similar threads added to the promt, the threads already filtered by relevancy, no need to order them.
- [ ] Add tests



<!-- rescan 2026-09-30: verify severity-sorted AI issues -->

<!-- e2e rebaseline 2026-11-23 -->
