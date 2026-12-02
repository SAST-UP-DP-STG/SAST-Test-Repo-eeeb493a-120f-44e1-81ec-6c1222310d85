import anthropic

client = anthropic.Anthropic()


def keywords(text: str) -> str:
    resp = client.messages.create(
        model="claude-haiku-4-5",
        max_tokens=200,
        messages=[{"role": "user", "content": f"List 5 keywords for:\n{text}"}],
    )
    return resp.content[0].text
