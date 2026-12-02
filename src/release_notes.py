"""Drafts release notes from merged PR titles."""
from anthropic import Anthropic

client = Anthropic()


def draft(titles: list[str]) -> str:
    msg = client.messages.create(
        model="claude-haiku-4-5",
        max_tokens=800,
        messages=[{"role": "user", "content": "Write release notes:\n" + "\n".join(titles)}],
    )
    return msg.content[0].text
