from __future__ import annotations

import logging
import re
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import bad_request, conflict, payload_too_large, unsupported_media
from app.core.ids import new_id
from app.db.models import Document, Job, KnowledgeBase
from app.rag.loaders import SUPPORTED_EXTENSIONS, TEXT_EXTENSIONS, guess_content_type
from app.rag.registry import EngineManager
from app.schemas.document import TextDocumentCreate
from app.storage.files import StorageManager, StoredFile

logger = logging.getLogger(__name__)

_UNSAFE_FILENAME = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_filename(name: str) -> str:
    name = Path(name or "").name.strip()
    name = _UNSAFE_FILENAME.sub("", name)
    return name[:255]


async def create_uploaded_document(
    session: AsyncSession,
    settings: Settings,
    store: StorageManager,
    knowledge_base: KnowledgeBase,
    upload: UploadFile,
    metadata: dict | None,
) -> tuple[Document, Job]:
    filename = sanitize_filename(upload.filename or "")
    if not filename:
        raise bad_request("缺少文件名", code="missing_filename")

    suffix = Path(filename).suffix.lower()
    if suffix not in settings.extension_set or suffix not in SUPPORTED_EXTENSIONS:
        raise unsupported_media(
            f"不支持的文件类型: {suffix or '(无扩展名)'}",
            code="unsupported_extension",
            details={"allowed": sorted(settings.extension_set & SUPPORTED_EXTENSIONS)},
        )

    document_id = new_id("doc")
    stored = await store.save_upload(knowledge_base.id, document_id, upload, filename)
    existing = await session.scalar(
        select(Document.id).where(
            Document.kb_id == knowledge_base.id,
            Document.sha256 == stored.sha256,
        )
    )
    if existing:
        await store.delete(stored.uri)
        raise conflict(
            "相同内容的文档已存在",
            code="duplicate_document",
            details={"document_id": existing},
        )

    content_type = upload.content_type
    if not content_type or content_type == "application/octet-stream":
        content_type = guess_content_type(filename)

    return await _persist_document(
        session,
        store,
        knowledge_base,
        document_id=document_id,
        filename=filename,
        content_type=content_type,
        stored=stored,
        metadata=metadata,
    )


async def create_text_document(
    session: AsyncSession,
    settings: Settings,
    store: StorageManager,
    knowledge_base: KnowledgeBase,
    payload: TextDocumentCreate,
) -> tuple[Document, Job]:
    title = sanitize_filename(payload.title) or "untitled.txt"
    if Path(title).suffix.lower() not in TEXT_EXTENSIONS:
        title = f"{title}.txt"

    content = payload.text.encode("utf-8")
    if len(content) > settings.upload_max_bytes:
        raise payload_too_large(
            f"内容超过大小限制（{settings.upload_max_bytes} 字节）",
            code="file_too_large",
        )

    document_id = new_id("doc")
    stored = await store.save_bytes(knowledge_base.id, document_id, title, content)
    existing = await session.scalar(
        select(Document.id).where(
            Document.kb_id == knowledge_base.id,
            Document.sha256 == stored.sha256,
        )
    )
    if existing:
        await store.delete(stored.uri)
        raise conflict(
            "相同内容的文档已存在",
            code="duplicate_document",
            details={"document_id": existing},
        )

    return await _persist_document(
        session,
        store,
        knowledge_base,
        document_id=document_id,
        filename=title,
        content_type="text/plain",
        stored=stored,
        metadata=payload.metadata,
    )


async def _persist_document(
    session: AsyncSession,
    store: StorageManager,
    knowledge_base: KnowledgeBase,
    *,
    document_id: str,
    filename: str,
    content_type: str,
    stored: StoredFile,
    metadata: dict | None,
) -> tuple[Document, Job]:
    document = Document(
        id=document_id,
        kb_id=knowledge_base.id,
        filename=filename,
        content_type=content_type,
        size_bytes=stored.size,
        sha256=stored.sha256,
        status="pending",
        storage_path=stored.uri,
        meta=metadata or {},
    )
    job = Job(
        id=new_id("job"),
        kb_id=knowledge_base.id,
        document_id=document_id,
        kind="ingest",
        status="queued",
        progress=0.0,
        message="等待处理",
    )
    session.add_all([document, job])
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        await store.delete(stored.uri)
        raise conflict(
            "相同内容的文档已存在",
            code="duplicate_document",
        ) from exc

    await session.refresh(document)
    await session.refresh(job)
    return document, job


async def list_documents(
    session: AsyncSession,
    kb_id: str,
    *,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Document], int]:
    conditions = [Document.kb_id == kb_id]
    if status:
        conditions.append(Document.status == status)

    total = await session.scalar(select(func.count()).select_from(Document).where(*conditions)) or 0
    rows = list(
        (
            await session.scalars(
                select(Document).where(*conditions).order_by(Document.created_at.desc()).limit(limit).offset(offset)
            )
        ).all()
    )
    return rows, total


async def delete_document(
    session: AsyncSession,
    manager: EngineManager,
    store: StorageManager,
    document: Document,
) -> None:
    knowledge_base = await session.get(KnowledgeBase, document.kb_id)
    if knowledge_base is not None:
        engine = await manager.get(knowledge_base.engine)
        await engine.delete_document(document.kb_id, document.id)
    await store.delete(document.storage_path)
    await session.delete(document)
    await session.commit()


async def reprocess_document(session: AsyncSession, document: Document) -> Job:
    active_job = await session.scalar(
        select(Job).where(
            Job.document_id == document.id,
            Job.status.in_(("queued", "running")),
        )
    )
    if active_job is not None:
        raise conflict(
            "文档正在处理中，请等待当前任务结束",
            code="document_busy",
            details={"job_id": active_job.id},
        )

    document.status = "pending"
    document.error = None
    document.chunk_count = 0
    document.entity_count = 0
    job = Job(
        id=new_id("job"),
        kb_id=document.kb_id,
        document_id=document.id,
        kind="ingest",
        status="queued",
        progress=0.0,
        message="等待重新处理",
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return job
