"""Triages incoming support tickets with Claude."""
from anthropic import Anthropic

client = Anthropic()


def triage(ticket: str) -> str:
    msg = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=300,
        messages=[{"role": "user", "content": "Classify this ticket:\n" + ticket}],
    )
    return msg.content[0].text
