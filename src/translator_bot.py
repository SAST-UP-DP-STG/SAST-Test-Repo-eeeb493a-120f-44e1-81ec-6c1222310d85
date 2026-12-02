from openai import OpenAI

client = OpenAI()


def translate(text: str, lang: str = "fr") -> str:
    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": f"Translate to {lang}:\n{text}"}],
    )
    return resp.choices[0].message.content
