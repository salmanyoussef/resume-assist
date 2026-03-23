"""Quick API key test for Ressist.

Usage:
  cd backend
  .venv/bin/python scripts/test_api_key.py
"""

from __future__ import annotations

import asyncio

from app.config import settings


async def test_openai() -> None:
    from openai import AsyncOpenAI

    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is empty.")

    client = AsyncOpenAI(api_key=settings.openai_api_key)
    # Tiny, cheap request: 1 embedding input.
    await client.embeddings.create(
        model="text-embedding-3-large",
        input=["Ressist API key smoke test."],
    )
    print("OK: OpenAI API key works (embeddings request succeeded).")


async def test_cohere() -> None:
    import cohere
    from cohere.types import EmbedInputType

    if not settings.cohere_api_key:
        raise RuntimeError("COHERE_API_KEY is empty.")

    client = cohere.AsyncClient(api_key=settings.cohere_api_key)
    await client.embed(
        model="embed-english-v3.0",
        input_type=EmbedInputType.SEARCH_QUERY,
        texts=["Ressist API key smoke test."],
    )
    print("OK: Cohere API key works (embedding request succeeded).")


async def main() -> None:
    provider = (settings.embedding_provider or "").strip().lower()
    print(f"Testing provider: {provider or '(empty)'}")
    if provider == "openai":
        await test_openai()
    elif provider == "cohere":
        await test_cohere()
    else:
        raise RuntimeError(
            "Unknown EMBEDDING_PROVIDER. Set EMBEDDING_PROVIDER=openai or cohere in .env."
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(f"FAIL: {exc}")
        raise SystemExit(1)
