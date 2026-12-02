import os
from functools import lru_cache

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")


@lru_cache(maxsize=1)
def get_client():
    """Create the OpenRouter client on first use, so a missing key
    fails the request that needs it rather than server start-up."""
    return OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=os.getenv("OPENROUTER_API_KEY"),
    )


def chat(messages, temperature=0.2):
    response = get_client().chat.completions.create(
        model=MODEL,
        messages=messages,
        temperature=temperature,
    )
    return response.choices[0].message.content or ""
