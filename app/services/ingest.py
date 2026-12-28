from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.base import utcnow
from app.db.models import Document, Job, KnowledgeBase
from app.rag.base import DocumentInput, IngestResult
from app.rag.loaders import load_document_text
from app.rag.registry import EngineManager
from app.storage.files import StorageManager

logger = logging.getLogger(__name__)


class IngestService:
    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        manager: EngineManager,
        storage: StorageManager,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._manager = manager
        self._storage = storage

    async def process(self, job_id: str) -> None:
        async with self._session_factory() as session:
            job = await session.get(Job, job_id)
            if job is None or job.status not in {"queued", "running"}:
                return

            document = await session.get(Document, job.document_id)
            if document is None:
                job.status = "failed"
                job.progress = 1.0
                job.error = "文档记录不存在"
                job.finished_at = utcnow()
                await session.commit()
                return

            knowledge_base = await session.get(KnowledgeBase, job.kb_id)
            if knowledge_base is None:
                job.status = "failed"
                job.progress = 1.0
                job.error = "知识库不存在"
                job.finished_at = utcnow()
                await session.commit()
                return

            job.status = "running"
            job.started_at = utcnow()
            job.progress = 0.05
            job.message = "读取并解析文档"
            job.error = None
            document.status = "processing"
            document.error = None
            await session.commit()

            snapshot = {
                "kb_id": document.kb_id,
                "document_id": document.id,
                "filename": document.filename,
                "content_type": document.content_type,
                "storage_uri": document.storage_path,
                "metadata": dict(document.meta or {}),
                "engine": knowledge_base.engine,
            }

        try:
            engine = await self._manager.get(snapshot["engine"])
            async with self._storage.materialize(snapshot["storage_uri"]) as path:
                if engine.prefer_raw_file:
                    text = ""
                else:
                    text = await asyncio.to_thread(load_document_text, path)
                await self._mark_progress(job_id, 0.3, "构建向量与图谱索引")
                result = await engine.ingest(
                    DocumentInput(
                        kb_id=snapshot["kb_id"],
                        document_id=snapshot["document_id"],
                        filename=snapshot["filename"],
                        content_type=snapshot["content_type"],
                        text=text,
                        path=path,
                        metadata=snapshot["metadata"],
                    )
                )
        except Exception as exc:  # noqa: BLE001 - 失败原因写入任务，不向上抛
            await self._mark_failed(job_id, exc)
            return

        await self._mark_succeeded(job_id, result)

    async def _mark_progress(self, job_id: str, progress: float, message: str) -> None:
        async with self._session_factory() as session:
            job = await session.get(Job, job_id)
            if job is None:
                return
            job.progress = progress
            job.message = message
            await session.commit()

    async def _mark_succeeded(self, job_id: str, result: IngestResult) -> None:
        async with self._session_factory() as session:
            job = await session.get(Job, job_id)
            if job is None:
                return
            document = await session.get(Document, job.document_id)
            if document is not None:
                document.status = "ready"
                document.error = None
                document.chunk_count = result.chunk_count
                document.entity_count = result.entity_count
            job.status = "succeeded"
            job.progress = 1.0
            job.message = f"完成：{result.chunk_count} 个分块，{result.entity_count} 个实体"
            job.error = None
            job.finished_at = utcnow()
            await session.commit()

    async def _mark_failed(self, job_id: str, exc: Exception) -> None:
        message = (str(exc).strip() or exc.__class__.__name__)[:2000]
        logger.exception("入库任务 %s 失败: %s", job_id, message)
        async with self._session_factory() as session:
            job = await session.get(Job, job_id)
            if job is None:
                return
            document = await session.get(Document, job.document_id)
            if document is not None:
                document.status = "failed"
                document.error = message
            job.status = "failed"
            job.progress = 1.0
            job.message = "处理失败"
            job.error = message
            job.finished_at = utcnow()
            await session.commit()

    async def recover(self, submit) -> None:
        """服务重启后，把中断的任务重新入队。"""

        async with self._session_factory() as session:
            jobs = list((await session.scalars(select(Job).where(Job.status.in_(("queued", "running"))))).all())
            for job in jobs:
                job.status = "queued"
                job.progress = 0.0
                job.started_at = None
                job.finished_at = None
                job.error = None
                job.message = "服务重启后重新排队"
            await session.execute(update(Document).where(Document.status == "processing").values(status="pending"))
            await session.commit()
            job_ids = [job.id for job in jobs]

        for job_id in job_ids:
            submit(job_id)
