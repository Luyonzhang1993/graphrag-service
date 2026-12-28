from __future__ import annotations

import logging
import shutil

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import bad_request, conflict
from app.core.ids import new_id
from app.db.models import Document, KnowledgeBase
from app.rag.registry import ENGINES, EngineManager
from app.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseUpdate

logger = logging.getLogger(__name__)


async def create_knowledge_base(
    session: AsyncSession,
    settings: Settings,
    payload: KnowledgeBaseCreate,
) -> KnowledgeBase:
    engine = payload.engine or settings.default_engine
    if engine not in ENGINES:
        raise bad_request(
            f"未知的 RAG 引擎: {engine}",
            code="unknown_engine",
            details={"available": sorted(ENGINES)},
        )
    if payload.engine and not ENGINES[engine].creatable:
        raise bad_request(
            f"引擎 {engine} 不支持新建知识库",
            code="engine_not_creatable",
            details={"available": sorted(name for name, spec in ENGINES.items() if spec.creatable)},
        )

    existing = await session.scalar(
        select(KnowledgeBase.id).where(func.lower(KnowledgeBase.name) == payload.name.lower())
    )
    if existing:
        raise conflict("同名知识库已存在", code="knowledge_base_exists")

    knowledge_base = KnowledgeBase(
        id=new_id("kb"),
        name=payload.name,
        description=payload.description,
        engine=engine,
    )
    session.add(knowledge_base)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise conflict("同名知识库已存在", code="knowledge_base_exists") from exc

    await session.refresh(knowledge_base)
    return knowledge_base


async def list_knowledge_bases(
    session: AsyncSession,
    limit: int,
    offset: int,
) -> tuple[list[KnowledgeBase], int, dict[str, int]]:
    total = await session.scalar(select(func.count()).select_from(KnowledgeBase)) or 0
    rows = list(
        (
            await session.scalars(
                select(KnowledgeBase).order_by(KnowledgeBase.created_at.desc()).limit(limit).offset(offset)
            )
        ).all()
    )
    counts = {
        kb_id: count
        for kb_id, count in (
            await session.execute(select(Document.kb_id, func.count(Document.id)).group_by(Document.kb_id))
        ).all()
    }
    return rows, total, counts


async def count_documents(session: AsyncSession, kb_id: str) -> int:
    return await session.scalar(select(func.count()).select_from(Document).where(Document.kb_id == kb_id)) or 0


async def update_knowledge_base(
    session: AsyncSession,
    knowledge_base: KnowledgeBase,
    payload: KnowledgeBaseUpdate,
) -> KnowledgeBase:
    if payload.name is not None and payload.name.lower() != knowledge_base.name.lower():
        existing = await session.scalar(
            select(KnowledgeBase.id).where(
                func.lower(KnowledgeBase.name) == payload.name.lower(),
                KnowledgeBase.id != knowledge_base.id,
            )
        )
        if existing:
            raise conflict("同名知识库已存在", code="knowledge_base_exists")
        knowledge_base.name = payload.name

    if payload.description is not None:
        knowledge_base.description = payload.description

    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise conflict("同名知识库已存在", code="knowledge_base_exists") from exc

    await session.refresh(knowledge_base)
    return knowledge_base


async def delete_knowledge_base(
    session: AsyncSession,
    settings: Settings,
    manager: EngineManager,
    knowledge_base: KnowledgeBase,
) -> None:
    engine = await manager.get(knowledge_base.engine)
    await engine.delete_kb(knowledge_base.id)
    await session.delete(knowledge_base)
    await session.commit()
    shutil.rmtree(settings.upload_dir / knowledge_base.id, ignore_errors=True)
