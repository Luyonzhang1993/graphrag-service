from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import not_found, unauthorized
from app.db.models import Document, KnowledgeBase
from app.db.session import Database
from app.rag.registry import EngineManager
from app.storage.files import StorageManager


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.db
    async with database.session_factory() as session:
        yield session


def get_settings_from_request(request: Request) -> Settings:
    return request.app.state.settings


def get_engine_manager(request: Request) -> EngineManager:
    return request.app.state.engine_manager


def get_storage(request: Request) -> StorageManager:
    return request.app.state.storage


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings_from_request)]
ManagerDep = Annotated[EngineManager, Depends(get_engine_manager)]
StorageDep = Annotated[StorageManager, Depends(get_storage)]

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def require_api_key(
    request: Request,
    x_api_key: str | None = Depends(_api_key_header),
) -> None:
    settings: Settings = request.app.state.settings
    if not settings.api_key:
        return

    token = x_api_key
    if not token:
        authorization = request.headers.get("Authorization", "")
        if authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()

    if not token or not secrets.compare_digest(
        token.encode("utf-8"),
        settings.api_key.encode("utf-8"),
    ):
        raise unauthorized()


async def get_knowledge_base(kb_id: str, session: SessionDep) -> KnowledgeBase:
    knowledge_base = await session.get(KnowledgeBase, kb_id)
    if knowledge_base is None:
        raise not_found(
            "知识库不存在",
            code="knowledge_base_not_found",
            details={"kb_id": kb_id},
        )
    return knowledge_base


async def get_document(document_id: str, session: SessionDep) -> Document:
    document = await session.get(Document, document_id)
    if document is None:
        raise not_found(
            "文档不存在",
            code="document_not_found",
            details={"document_id": document_id},
        )
    return document
