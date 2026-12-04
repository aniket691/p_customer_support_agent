"""Embedding providers for the RAG pipeline.

Two implementations are supported:

* ``OpenAICompatibleEmbeddingProvider`` — any ``/embeddings`` endpoint that
  speaks the OpenAI wire format (OpenAI, HuggingFace TEI, BGE servers, ...).
* ``HashingEmbeddingProvider`` — a deterministic local embedder based on
  signed feature hashing. It needs no API key, which keeps RAG usable with
  only the Groq LLM key configured. It is a lexical bag-of-words model, not a
  semantic model, so production should set ``EMBEDDING_PROVIDER`` to an API.

Both return L2-normalised vectors so cosine similarity is a dot product.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

import httpx

from app.core.config import Settings, get_settings

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_BIGRAM_WEIGHT = 0.5


class EmbeddingProvider(Protocol):
    """Provider-independent embedding interface (ADR-003)."""

    @property
    def dimension(self) -> int: ...

    async def embed_query(self, text: str) -> list[float]: ...

    async def embed_batch(self, texts: list[str]) -> list[list[float]]: ...


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens, used by the local embedder and lexical rerank."""
    return _TOKEN_RE.findall(text.lower())


def _normalise(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0.0:
        return vector
    return [value / norm for value in vector]


def _bucket(token: str, dimension: int) -> int:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % dimension


def _sign(token: str) -> float:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=1).digest()
    return -1.0 if digest[0] & 1 else 1.0


class HashingEmbeddingProvider:
    """Deterministic signed hashing embedder with no external dependency."""

    def __init__(self, dimension: int = 1536) -> None:
        if dimension < 32:
            raise ValueError("Embedding dimension must be at least 32.")
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        tokens = tokenize(text)
        if not tokens:
            return vector

        for token in tokens:
            vector[_bucket(token, self._dimension)] += _sign(token)

        for first, second in zip(tokens, tokens[1:], strict=False):
            bigram = f"{first}__{second}"
            vector[_bucket(bigram, self._dimension)] += _BIGRAM_WEIGHT * _sign(bigram)

        return _normalise(vector)

    async def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]


class OpenAICompatibleEmbeddingProvider:
    """Embedding client for any OpenAI-compatible ``/embeddings`` endpoint."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        dimension: int = 1536,
        timeout: float = 45.0,
    ) -> None:
        if not api_key.strip():
            raise ValueError("Embedding API key is required.")
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._dimension = dimension
        self.timeout = timeout

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.post(
                    f"{self.base_url}/embeddings",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={"model": self.model, "input": texts},
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                raise RuntimeError(f"Embedding request failed: {exc}") from exc

        payload = response.json()
        rows = sorted(payload.get("data", []), key=lambda row: row.get("index", 0))
        vectors = [row["embedding"] for row in rows]
        if len(vectors) != len(texts):
            raise RuntimeError(
                f"Embedding endpoint returned {len(vectors)} vectors for {len(texts)} inputs."
            )
        for vector in vectors:
            if len(vector) != self._dimension:
                raise RuntimeError(
                    "Embedding dimension mismatch: expected "
                    f"{self._dimension}, got {len(vector)}. "
                    "Align EMBEDDING_MODEL/EMBEDDING_DIMENSIONS with the vector column."
                )
        return [_normalise([float(value) for value in vector]) for vector in vectors]

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed_batch([text])
        return vectors[0]


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    """Build the configured embedding provider."""
    resolved = settings or get_settings()
    provider = resolved.embedding_provider.lower()

    if provider in {"local", "hashing"}:
        return HashingEmbeddingProvider(resolved.embedding_dimensions)

    if provider == "openai_compatible":
        return OpenAICompatibleEmbeddingProvider(
            api_key=resolved.require_embedding_key(),
            base_url=resolved.embedding_base_url,
            model=resolved.embedding_model,
            dimension=resolved.embedding_dimensions,
        )

    raise RuntimeError(f"Unsupported embedding provider: {resolved.embedding_provider}")
