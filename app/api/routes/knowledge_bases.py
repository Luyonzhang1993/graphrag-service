from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_engine_manager,
    get_knowledge_base,
    get_session,
    get_settings_from_request,
)
from app.config import Settings
from app.db.models import KnowledgeBase
from app.rag.registry import EngineManager
from app.schemas.common import Page
from app.schemas.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
)
from app.services import knowledge_base as kb_service

router = APIRouter(prefix="/knowledge-bases", tags=["knowledge-bases"])


def _to_out(knowledge_base: KnowledgeBase, document_count: int = 0) -> KnowledgeBaseOut:
    return KnowledgeBaseOut(
        id=knowledge_base.id,
        name=knowledge_base.name,
        description=knowledge_base.description,
        engine=knowledge_base.engine,
        status=knowledge_base.status,
        document_count=document_count,
        created_at=knowledge_base.created_at,
        updated_at=knowledge_base.updated_at,
    )


@router.post("", response_model=KnowledgeBaseOut, status_code=status.HTTP_201_CREATED)
async def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    settings: Settings = Depends(get_settings_from_request),
    session: AsyncSession = Depends(get_session),
) -> KnowledgeBaseOut:
    knowledge_base = await kb_service.create_knowledge_base(session, settings, payload)
    return _to_out(knowledge_base)


@router.get("", response_model=Page[KnowledgeBaseOut])
async def list_knowledge_bases(
    session: AsyncSession = Depends(get_session),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> Page[KnowledgeBaseOut]:
    rows, total, counts = await kb_service.list_knowledge_bases(session, limit, offset)
    return Page[KnowledgeBaseOut](
        items=[_to_out(row, counts.get(row.id, 0)) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{kb_id}", response_model=KnowledgeBaseOut)
async def get_knowledge_base_detail(
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    session: AsyncSession = Depends(get_session),
) -> KnowledgeBaseOut:
    count = await kb_service.count_documents(session, knowledge_base.id)
    return _to_out(knowledge_base, count)


@router.patch("/{kb_id}", response_model=KnowledgeBaseOut)
async def update_knowledge_base(
    payload: KnowledgeBaseUpdate,
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    session: AsyncSession = Depends(get_session),
) -> KnowledgeBaseOut:
    updated = await kb_service.update_knowledge_base(session, knowledge_base, payload)
    count = await kb_service.count_documents(session, updated.id)
    return _to_out(updated, count)


@router.delete("/{kb_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge_base(
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    settings: Settings = Depends(get_settings_from_request),
    manager: EngineManager = Depends(get_engine_manager),
    session: AsyncSession = Depends(get_session),
) -> Response:
    await kb_service.delete_knowledge_base(session, settings, manager, knowledge_base)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
