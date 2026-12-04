"""Knowledge base ingestion and retrieval endpoints."""

from __future__ import annotations

import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import get_embedding_provider
from app.core.config import Settings, get_settings
from app.core.dependencies import OrgContext, OrgRole, require_org_membership
from app.core.exceptions import AppError
from app.db.session import get_db_session
from app.schemas.knowledge import (
    DocumentCreate,
    DocumentListOut,
    DocumentOut,
    KnowledgeSearchOut,
    KnowledgeSearchRequest,
    KnowledgeSearchResult,
)
from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix="/organizations/{org_id}", tags=["knowledge"])

_MAX_UPLOAD_BYTES = 2 * 1024 * 1024
_ALLOWED_SUFFIXES = {".txt", ".md", ".markdown", ".csv"}


def _service(db: AsyncSession, settings: Settings) -> KnowledgeService:
    return KnowledgeService(
        db,
        get_embedding_provider(settings),
        chunk_size=settings.chunk_size_chars,
        chunk_overlap=settings.chunk_overlap_chars,
    )


async def _ingest(
    *,
    db: AsyncSession,
    settings: Settings,
    organization_id: UUID,
    user_id: UUID,
    title: str,
    content: str,
    source_type: str,
    file_name: str | None = None,
    mime_type: str | None = None,
    file_size_bytes: int | None = None,
    checksum_sha256: str | None = None,
) -> DocumentOut:
    service = _service(db, settings)
    try:
        document = await service.create_document(
            organization_id=organization_id,
            title=title,
            content=content,
            source_type=source_type,
            file_name=file_name,
            mime_type=mime_type,
            file_size_bytes=file_size_bytes,
            checksum_sha256=checksum_sha256,
            uploaded_by=user_id,
        )
        await db.commit()
    except (RuntimeError, ValueError) as exc:
        await db.rollback()
        raise AppError(
            code="DOCUMENT_INGEST_FAILED",
            message="The document could not be indexed.",
            status_code=502,
            details={"reason": str(exc)[:500]},
        ) from exc
    return DocumentOut.model_validate(document)


@router.post(
    "/documents",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_document(
    body: DocumentCreate,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    """Index a manual text document synchronously."""
    return await _ingest(
        db=db,
        settings=settings,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        title=body.title,
        content=body.content,
        source_type=body.source_type,
    )


@router.post(
    "/documents/upload",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    """Index a small UTF-8 text/Markdown/CSV file.

    PDF/binary parsing is deliberately deferred to the background-worker phase,
    so unsupported suffixes are rejected with a clear error.
    """
    filename = file.filename or "upload.txt"
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in _ALLOWED_SUFFIXES:
        raise AppError(
            code="UNSUPPORTED_FILE_TYPE",
            message="Only .txt, .md, .markdown, and .csv files are supported right now.",
            status_code=415,
        )

    payload = await file.read()
    if len(payload) > _MAX_UPLOAD_BYTES:
        raise AppError(
            code="FILE_TOO_LARGE",
            message="Files must be 2 MB or smaller.",
            status_code=413,
        )
    content = payload.decode("utf-8", errors="replace").strip()
    if not content:
        raise AppError(
            code="EMPTY_FILE",
            message="The uploaded file has no readable text.",
            status_code=422,
        )

    return await _ingest(
        db=db,
        settings=settings,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        title=(title or filename).strip()[:255],
        content=content,
        source_type="upload",
        file_name=filename[:255],
        mime_type=file.content_type,
        file_size_bytes=len(payload),
        checksum_sha256=hashlib.sha256(payload).hexdigest(),
    )


@router.get("/documents", response_model=DocumentListOut)
async def list_documents(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> DocumentListOut:
    documents, total = await _service(db, settings).list_documents(
        organization_id=ctx.organization.id,
        limit=limit,
        offset=offset,
    )
    return DocumentListOut(
        items=[DocumentOut.model_validate(document) for document in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/documents/{doc_id}", response_model=DocumentOut)
async def get_document(
    doc_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    document = await _service(db, settings).get_document(
        document_id=doc_id, organization_id=ctx.organization.id
    )
    if document is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
            status_code=404,
        )
    return DocumentOut.model_validate(document)


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    doc_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> None:
    service = _service(db, settings)
    document = await service.get_document(document_id=doc_id, organization_id=ctx.organization.id)
    if document is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
            status_code=404,
        )
    await service.delete_document(document)
    await db.commit()


@router.post(
    "/documents/{doc_id}/reindex",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reindex_document(
    doc_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> DocumentOut:
    """Re-chunk and re-embed a document from its stored text."""
    service = _service(db, settings)
    document = await service.get_document(document_id=doc_id, organization_id=ctx.organization.id)
    if document is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
            status_code=404,
        )
    try:
        updated = await service.reindex_document(document)
        await db.commit()
    except (RuntimeError, ValueError) as exc:
        await db.rollback()
        raise AppError(
            code="DOCUMENT_REINDEX_FAILED",
            message="The document could not be re-indexed.",
            status_code=502,
            details={"reason": str(exc)[:500]},
        ) from exc
    return DocumentOut.model_validate(updated)


@router.post("/knowledge/search", response_model=KnowledgeSearchOut)
async def search_knowledge(
    body: KnowledgeSearchRequest,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> KnowledgeSearchOut:
    """Preview retrieval results for a query (admin console KB tester)."""
    results = await _service(db, settings).search(
        organization_id=ctx.organization.id,
        query=body.query,
        top_k=body.top_k,
    )
    return KnowledgeSearchOut(results=[KnowledgeSearchResult(**result) for result in results])
