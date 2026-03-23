"""Embedding client: OpenAI text-embedding-3-large or Cohere embed-english-v3.0."""

from __future__ import annotations

import threading
from typing import Any

from app.config import settings

# Default model names
OPENAI_EMBED_MODEL = "text-embedding-3-large"
COHERE_EMBED_MODEL = "embed-english-v3.0"

_openai_async_lock = threading.Lock()
_openai_async: Any = None
_cohere_async_lock = threading.Lock()
_cohere_async: Any = None
_openai_sync_lock = threading.Lock()
_openai_sync: Any = None
_cohere_sync_lock = threading.Lock()
_cohere_sync: Any = None


def _get_openai_async():
    global _openai_async
    with _openai_async_lock:
        if _openai_async is None:
            from openai import AsyncOpenAI

            _openai_async = AsyncOpenAI(api_key=settings.openai_api_key)
        return _openai_async


def _get_openai_sync():
    global _openai_sync
    with _openai_sync_lock:
        if _openai_sync is None:
            from openai import OpenAI

            _openai_sync = OpenAI(api_key=settings.openai_api_key)
        return _openai_sync


def _get_cohere_async():
    global _cohere_async
    with _cohere_async_lock:
        if _cohere_async is None:
            import cohere

            _cohere_async = cohere.AsyncClient(api_key=settings.cohere_api_key)
        return _cohere_async


def _get_cohere_sync():
    global _cohere_sync
    with _cohere_sync_lock:
        if _cohere_sync is None:
            import cohere

            _cohere_sync = cohere.Client(api_key=settings.cohere_api_key)
        return _cohere_sync


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a list of texts. Returns list of vectors."""
    if not texts:
        return []
    if settings.embedding_provider == "openai":
        return await _embed_openai(texts)
    if settings.embedding_provider == "cohere":
        return await _embed_cohere(texts)
    raise ValueError(f"Unknown embedding_provider: {settings.embedding_provider}")


async def _embed_openai(texts: list[str]) -> list[list[float]]:
    client = _get_openai_async()
    resp = await client.embeddings.create(
        model=OPENAI_EMBED_MODEL,
        input=texts,
    )
    order = {e.index: e.embedding for e in resp.data}
    return [order[i] for i in range(len(texts))]


async def _embed_cohere(texts: list[str]) -> list[list[float]]:
    from cohere.types import EmbedInputType

    client = _get_cohere_async()
    resp = await client.embed(
        model=COHERE_EMBED_MODEL,
        input_type=EmbedInputType.SEARCH_DOCUMENT,
        texts=texts,
    )
    return [e for e in resp.embeddings]


async def embed_query(text: str) -> list[float]:
    """Embed a single query string (e.g. job posting). For Cohere, use search_query type."""
    if settings.embedding_provider == "openai":
        vecs = await _embed_openai([text])
        return vecs[0]
    if settings.embedding_provider == "cohere":
        from cohere.types import EmbedInputType

        client = _get_cohere_async()
        resp = await client.embed(
            model=COHERE_EMBED_MODEL,
            input_type=EmbedInputType.SEARCH_QUERY,
            texts=[text],
        )
        return resp.embeddings[0]
    raise ValueError(f"Unknown embedding_provider: {settings.embedding_provider}")


def embed_query_sync(text: str) -> list[float]:
    """
    Same as ``embed_query`` but blocking — for sync contexts (e.g. DSPy RLM tool)
    without creating a new asyncio event loop per call.
    """
    if settings.embedding_provider == "openai":
        client = _get_openai_sync()
        resp = client.embeddings.create(model=OPENAI_EMBED_MODEL, input=[text])
        return resp.data[0].embedding
    if settings.embedding_provider == "cohere":
        from cohere.types import EmbedInputType

        client = _get_cohere_sync()
        resp = client.embed(
            model=COHERE_EMBED_MODEL,
            input_type=EmbedInputType.SEARCH_QUERY,
            texts=[text],
        )
        return resp.embeddings[0]
    raise ValueError(f"Unknown embedding_provider: {settings.embedding_provider}")
