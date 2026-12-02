from anthropic import Anthropic

client = Anthropic()


def summarize(text: str) -> str:
    resp = client.messages.create(
        model="claude-opus-4-1",
        max_tokens=600,
        messages=[{"role": "user", "content": f"Summarize:\n{text}"}],
    )
    return resp.content[0].text
