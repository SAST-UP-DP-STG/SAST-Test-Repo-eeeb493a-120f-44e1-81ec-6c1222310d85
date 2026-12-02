from openai import OpenAI

client = OpenAI()


def sentiment(text: str) -> str:
    resp = client.chat.completions.create(
        model="gpt-4.1-nano",
        messages=[{"role": "user", "content": f"Is this positive, negative or neutral?\n{text}"}],
    )
    return resp.choices[0].message.content
