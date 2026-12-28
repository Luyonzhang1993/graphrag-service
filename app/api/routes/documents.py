from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_document,
    get_engine_manager,
    get_knowledge_base,
    get_session,
    get_settings_from_request,
    get_storage,
)
from app.config import Settings
from app.core.errors import bad_request, not_found, service_unavailable
from app.db.models import Document, Job, KnowledgeBase
from app.rag.loaders import TEXT_EXTENSIONS, guess_content_type, load_document_text
from app.rag.registry import EngineManager
from app.schemas.common import Page
from app.schemas.document import (
    DocumentOut,
    DocumentPreview,
    DocumentUploadResponse,
    TextDocumentCreate,
)
from app.schemas.job import JobOut
from app.services import document as document_service
from app.storage.files import StorageError, StorageManager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["documents"])
_PREVIEW_MAX_CHARS = 200_000


def _to_out(document: Document) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        kb_id=document.kb_id,
        filename=document.filename,
        content_type=document.content_type,
        size_bytes=document.size_bytes,
        sha256=document.sha256,
        status=document.status,
        error=document.error,
        chunk_count=document.chunk_count,
        entity_count=document.entity_count,
        metadata=document.meta or {},
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def _parse_metadata(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise bad_request("metadata 必须是合法 JSON", code="invalid_metadata") from exc
    if not isinstance(value, dict):
        raise bad_request("metadata 必须是 JSON 对象", code="invalid_metadata")
    return value


def _enqueue(request: Request, job: Job) -> None:
    try:
        request.app.state.queue.submit(job.id)
    except Exception:  # noqa: BLE001 - 队列关闭是极端情况，任务会在重启后恢复
        logger.exception("任务 %s 入队失败", job.id)


async def _read_document_bytes(document: Document, store: StorageManager) -> bytes:
    try:
        async with store.materialize(document.storage_path) as path:
            return await asyncio.to_thread(path.read_bytes)
    except FileNotFoundError as exc:
        raise not_found(
            "文档文件不存在，可能已被移动或删除",
            code="document_file_not_found",
            details={"document_id": document.id},
        ) from exc
    except StorageError as exc:
        raise service_unavailable(
            "对象存储暂时不可用",
            code="storage_unavailable",
        ) from exc


async def _extract_preview_text(document: Document, store: StorageManager) -> str:
    try:
        async with store.materialize(document.storage_path) as path:
            return await asyncio.to_thread(load_document_text, path)
    except FileNotFoundError as exc:
        raise not_found(
            "文档文件不存在，可能已被移动或删除",
            code="document_file_not_found",
            details={"document_id": document.id},
        ) from exc
    except StorageError as exc:
        raise service_unavailable(
            "对象存储暂时不可用",
            code="storage_unavailable",
        ) from exc


def _content_disposition(disposition: str, filename: str) -> str:
    safe = filename.replace("\r", "").replace("\n", "").replace('"', "'")
    ascii_name = safe.encode("ascii", "ignore").decode("ascii").strip() or "document"
    return f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(safe, safe='')}"


def _media_type(document: Document) -> str:
    return document.content_type or guess_content_type(document.filename)


@router.post(
    "/knowledge-bases/{kb_id}/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    request: Request,
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    file: UploadFile = File(...),
    metadata: str | None = Form(default=None),
    settings: Settings = Depends(get_settings_from_request),
    session: AsyncSession = Depends(get_session),
    store: StorageManager = Depends(get_storage),
) -> DocumentUploadResponse:
    document, job = await document_service.create_uploaded_document(
        session,
        settings,
        store,
        knowledge_base,
        file,
        _parse_metadata(metadata),
    )
    _enqueue(request, job)
    return DocumentUploadResponse(document=_to_out(document), job=JobOut.model_validate(job))


@router.post(
    "/knowledge-bases/{kb_id}/documents/text",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_text_document(
    request: Request,
    payload: TextDocumentCreate,
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    settings: Settings = Depends(get_settings_from_request),
    session: AsyncSession = Depends(get_session),
    store: StorageManager = Depends(get_storage),
) -> DocumentUploadResponse:
    document, job = await document_service.create_text_document(
        session,
        settings,
        store,
        knowledge_base,
        payload,
    )
    _enqueue(request, job)
    return DocumentUploadResponse(document=_to_out(document), job=JobOut.model_validate(job))


@router.get("/knowledge-bases/{kb_id}/documents", response_model=Page[DocumentOut])
async def list_documents(
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    session: AsyncSession = Depends(get_session),
    document_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> Page[DocumentOut]:
    rows, total = await document_service.list_documents(
        session,
        knowledge_base.id,
        status=document_status,
        limit=limit,
        offset=offset,
    )
    return Page[DocumentOut](
        items=[_to_out(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_document_detail(document: Document = Depends(get_document)) -> DocumentOut:
    return _to_out(document)


@router.get("/documents/{document_id}/preview", response_model=DocumentPreview)
async def preview_document(
    document: Document = Depends(get_document),
    store: StorageManager = Depends(get_storage),
    settings: Settings = Depends(get_settings_from_request),
) -> DocumentPreview:
    suffix = Path(document.filename).suffix.lower()
    base = {
        "document_id": document.id,
        "filename": document.filename,
        "content_type": _media_type(document),
        "download_url": f"{settings.api_prefix}/documents/{document.id}/download",
    }

    if suffix == ".pdf":
        return DocumentPreview(
            **base,
            kind="pdf",
            content_url=f"{settings.api_prefix}/documents/{document.id}/file",
        )

    if suffix in TEXT_EXTENSIONS or suffix == ".docx":
        text = await _extract_preview_text(document, store)
        if suffix == ".json":
            try:
                text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
            except json.JSONDecodeError:
                pass
        truncated = len(text) > _PREVIEW_MAX_CHARS
        return DocumentPreview(
            **base,
            kind="text",
            text=text[:_PREVIEW_MAX_CHARS],
            truncated=truncated,
        )

    return DocumentPreview(
        **base,
        kind="unsupported",
        message="该格式暂不支持在线预览，请下载原文件查看。",
    )


@router.get("/documents/{document_id}/file")
async def get_document_file(
    document: Document = Depends(get_document),
    store: StorageManager = Depends(get_storage),
) -> Response:
    content = await _read_document_bytes(document, store)
    return Response(
        content=content,
        media_type=_media_type(document),
        headers={
            "Content-Disposition": _content_disposition("inline", document.filename),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents/{document_id}/download")
async def download_document(
    document: Document = Depends(get_document),
    store: StorageManager = Depends(get_storage),
) -> Response:
    content = await _read_document_bytes(document, store)
    return Response(
        content=content,
        media_type=_media_type(document),
        headers={
            "Content-Disposition": _content_disposition("attachment", document.filename),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document: Document = Depends(get_document),
    session: AsyncSession = Depends(get_session),
    manager: EngineManager = Depends(get_engine_manager),
    store: StorageManager = Depends(get_storage),
) -> Response:
    await document_service.delete_document(session, manager, store, document)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=JobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reprocess_document(
    request: Request,
    document: Document = Depends(get_document),
    session: AsyncSession = Depends(get_session),
) -> JobOut:
    job = await document_service.reprocess_document(session, document)
    _enqueue(request, job)
    return JobOut.model_validate(job)
