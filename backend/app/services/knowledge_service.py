"""Tenant-scoped knowledge ingestion, chunking, and retrieval."""

from __future__ import annotations

import math
import re
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingProvider, tokenize
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument


def chunk_text(
    text: str,
    *,
    size: int = 800,
    overlap: int = 120,
) -> list[str]:
    """Split text into overlapping chunks on paragraph/sentence boundaries."""
    cleaned = text.replace("\r\n", "\n").strip()
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    if not cleaned:
        return []
    if len(cleaned) <= size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + size, len(cleaned))
        if end < len(cleaned):
            window = cleaned[start:end]
            minimum = int(size * 0.6)
            best = -1
            cut = 0
            for marker in ("\n\n", "\n", ". ", "? ", "! "):
                position = window.rfind(marker)
                if position >= minimum and position > best:
                    best = position
                    cut = position + len(marker)
            if best >= 0:
                end = start + cut

        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)

    return chunks


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return dot / (left_norm * right_norm)


def _lexical_overlap(query_tokens: set[str], content: str) -> float:
    if not query_tokens:
        return 0.0
    content_tokens = set(tokenize(content))
    if not content_tokens:
        return 0.0
    return len(query_tokens & content_tokens) / len(query_tokens)


class KnowledgeService:
    """Ingest documents and search tenant knowledge with citations."""

    def __init__(
        self,
        db: AsyncSession,
        embedder: EmbeddingProvider,
        *,
        chunk_size: int = 800,
        chunk_overlap: int = 120,
    ) -> None:
        self.db = db
        self.embedder = embedder
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    # ------------------------------------------------------------------
    # Ingestion
    # ------------------------------------------------------------------

    async def create_document(
        self,
        *,
        organization_id: UUID,
        title: str,
        content: str,
        source_type: str = "manual",
        file_name: str | None = None,
        mime_type: str | None = None,
        file_size_bytes: int | None = None,
        checksum_sha256: str | None = None,
        uploaded_by: UUID | None = None,
    ) -> KnowledgeDocument:
        """Persist a document and its embedded chunks synchronously.

        Document ingestion is intentionally synchronous for manual/small text
        sources. PDF parsing belongs in the background worker phase.
        """
        document = KnowledgeDocument(
            organization_id=organization_id,
            title=title.strip(),
            source_type=source_type,
            file_name=file_name,
            mime_type=mime_type,
            file_size_bytes=file_size_bytes,
            checksum_sha256=checksum_sha256,
            content=content,
            status="processing",
            uploaded_by=uploaded_by,
        )
        self.db.add(document)
        await self.db.flush()
        await self._index_chunks(document, content)
        return document

    async def _index_chunks(self, document: KnowledgeDocument, content: str) -> None:
        """Chunk, embed, and store a document's text, replacing old chunks."""
        chunks = chunk_text(content, size=self.chunk_size, overlap=self.chunk_overlap)
        if not chunks:
            raise ValueError("Document has no indexable text.")

        await self.db.execute(
            delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
        )

        vectors = await self.embedder.embed_batch(chunks)
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
            self.db.add(
                KnowledgeChunk(
                    organization_id=document.organization_id,
                    document_id=document.id,
                    chunk_index=index,
                    content=chunk,
                    token_count=len(tokenize(chunk)),
                    embedding=vector,
                    metadata_={},
                )
            )

        document.chunk_count = len(chunks)
        document.status = "indexed"
        document.error_message = None
        await self.db.flush()

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    async def list_documents(
        self,
        *,
        organization_id: UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[KnowledgeDocument], int]:
        total = (
            await self.db.execute(
                select(func.count())
                .select_from(KnowledgeDocument)
                .where(KnowledgeDocument.organization_id == organization_id)
            )
        ).scalar() or 0

        result = await self.db.execute(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.organization_id == organization_id)
            .order_by(KnowledgeDocument.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all()), int(total)

    async def get_document(
        self, *, document_id: UUID, organization_id: UUID
    ) -> KnowledgeDocument | None:
        result = await self.db.execute(
            select(KnowledgeDocument).where(
                KnowledgeDocument.id == document_id,
                KnowledgeDocument.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def delete_document(self, document: KnowledgeDocument) -> None:
        await self.db.delete(document)
        await self.db.flush()

    async def reindex_document(self, document: KnowledgeDocument) -> KnowledgeDocument:
        """Re-chunk and re-embed an existing document from its stored text."""
        if not document.content or not document.content.strip():
            raise ValueError("Document has no stored text to re-index.")
        document.status = "processing"
        await self.db.flush()
        await self._index_chunks(document, document.content)
        return document

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    async def search(
        self,
        *,
        organization_id: UUID,
        query: str,
        top_k: int = 5,
        candidate_k: int = 30,
        min_score: float = 0.05,
    ) -> list[dict]:
        """Return scored chunks strictly scoped to one organization.

        PostgreSQL uses pgvector cosine distance. SQLite (tests) computes the
        same metric in Python. A light lexical boost improves short keyword
        queries without needing a second FTS index.
        """
        query = query.strip()
        if not query:
            return []

        query_vector = await self.embedder.embed_query(query)
        dialect = self.db.get_bind().dialect.name

        rows: list[tuple[KnowledgeChunk, str, float]] = []
        if dialect == "postgresql":
            distance = KnowledgeChunk.embedding.cosine_distance(query_vector)
            result = await self.db.execute(
                select(KnowledgeChunk, KnowledgeDocument.title, distance.label("distance"))
                .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
                .where(KnowledgeChunk.organization_id == organization_id)
                .order_by(distance)
                .limit(candidate_k)
            )
            rows = [
                (chunk, title, 1.0 - float(distance_value))
                for chunk, title, distance_value in result.all()
            ]
        else:
            result = await self.db.execute(
                select(KnowledgeChunk, KnowledgeDocument.title)
                .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
                .where(KnowledgeChunk.organization_id == organization_id)
                .limit(max(candidate_k * 10, 200))
            )
            rows = [
                (chunk, title, _cosine(query_vector, list(chunk.embedding)))
                for chunk, title in result.all()
            ]

        query_tokens = set(tokenize(query))
        scored: list[tuple[float, KnowledgeChunk, str]] = []
        for chunk, title, similarity in rows:
            overlap = _lexical_overlap(query_tokens, chunk.content)
            score = 0.75 * max(similarity, 0.0) + 0.25 * overlap
            if score >= min_score:
                scored.append((score, chunk, title))

        scored.sort(key=lambda item: item[0], reverse=True)
        results: list[dict] = []
        for score, chunk, title in scored[:top_k]:
            results.append(
                {
                    "document_id": str(chunk.document_id),
                    "title": title,
                    "chunk_id": str(chunk.id),
                    "content": chunk.content,
                    "snippet": chunk.content[:280],
                    "score": round(score, 4),
                }
            )
        return results
