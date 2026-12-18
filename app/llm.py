import os

import httpx
from google import genai
from google.genai import errors
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
# USD per 1M tokens (paid tier until 31 Dec 2026; change in .env after that)
INPUT_PRICE = float(os.getenv("INPUT_PRICE", "0.75"))
OUTPUT_PRICE = float(os.getenv("OUTPUT_PRICE", "3.75"))

_client = None


def get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"],
                               http_options={"timeout": 30000})  # ms
    return _client


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, errors.APIError):
        return exc.code in (429, 500, 502, 503, 504)
    return isinstance(exc, httpx.TransportError)


@retry(retry=retry_if_exception(_retryable), stop=stop_after_attempt(3),
       wait=wait_exponential(min=1, max=8), reraise=True)
def _open_stream(contents):
    stream = iter(get_client().models.generate_content_stream(
        model=MODEL, contents=contents))
    return next(stream), stream  # errors show up on the first chunk


def stream_reply(history: list[dict], usage: dict):
    """Yield text pieces and fill `usage` with token counts."""
    contents = [{"role": "model" if m["role"] == "assistant" else "user",
                 "parts": [{"text": m["content"]}]} for m in history]
    first, rest = _open_stream(contents)

    def chunks():
        yield first
        yield from rest

    for chunk in chunks():
        meta = chunk.usage_metadata
        if meta:
            usage["input"] = meta.prompt_token_count or 0
            usage["output"] = ((meta.candidates_token_count or 0)
                               + (meta.thoughts_token_count or 0))
        if chunk.text:
            yield chunk.text


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * INPUT_PRICE + output_tokens * OUTPUT_PRICE) / 1_000_000
