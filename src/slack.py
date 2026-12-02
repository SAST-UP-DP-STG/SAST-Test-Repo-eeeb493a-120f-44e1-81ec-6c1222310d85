from slack_sdk import WebClient
from langchain_core.tools import tool
from utilities.config import Config
from utilities.logger import logger
from slack_sdk.errors import SlackApiError

slack_client = WebClient(token=Config.SLACK_CLIENT_TOKEN)


@tool
def get_user_details_from_slack(user_id: str) -> dict:
    """
    Get user details from Slack.

    Args:
        user_id: Slack user ID

    Returns:
        Dictionary with user details (email, name, title, department, team)
    """
    return get_user_details(user_id)


def get_user_details(user_id: str) -> str:
    if not user_id:
        return {}

    try:
        response = slack_client.users_profile_get(user=user_id)
        profile = response.get("profile", {})

        user_data = {}

        # Get email
        email = profile.get("email", "")
        if email:
            user_data["email"] = email

        # Get real name
        real_name = profile.get("real_name", "")
        if real_name:
            user_data["name"] = real_name

        # Get title/role
        title = profile.get("title", "")
        if title:
            user_data["title"] = title

        # Get custom fields
        fields = profile.get("fields", {})

        department = fields.get("Xf03SKL3R4TB", {}).get("value", "")
        if department:
            user_data["department"] = department

        team = fields.get("Xf03S42KN6SZ", {}).get("value", "")
        if team:
            user_data["team"] = team

        return user_data

    except SlackApiError as e:
        logger.error(f"Error fetching user info: {e.response['error']}")
        return {}


def get_user_details_as_string(user_id: str) -> str:
    """
    Get user details from Slack as formatted string.

    Args:
        user_id: Slack user ID

    Returns:
        Formatted string with user details
    """
    user_data = get_user_details(user_id)
    if not user_data:
        return ""

    details = []

    if user_data.get("email"):
        details.append(f"Email: {user_data['email']}")

    if user_data.get("name"):
        details.append(f"Name: {user_data['name']}")

    if user_data.get("title"):
        details.append(f"Title: {user_data['title']}")

    if user_data.get("department"):
        details.append(f"Department: {user_data['department']}")

    if user_data.get("team"):
        details.append(f"Team: {user_data['team']}")

    return ", ".join(details) if details else ""
