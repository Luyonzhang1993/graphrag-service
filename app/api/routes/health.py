from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.api.deps import (
    get_engine_manager,
    get_session,
    get_settings_from_request,
)
from app.config import Settings
from app.core.errors import service_unavailable
from app.rag.registry import EngineManager

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz(settings: Settings = Depends(get_settings_from_request)) -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": __version__,
        "environment": settings.environment,
    }


@router.get("/readyz")
async def readyz(
    request: Request,
    settings: Settings = Depends(get_settings_from_request),
    session: AsyncSession = Depends(get_session),
    manager: EngineManager = Depends(get_engine_manager),
) -> dict[str, object]:
    try:
        await session.execute(text("SELECT 1"))
        engine = await manager.get(settings.default_engine)
        engine_health = await engine.health()
        age_store = getattr(request.app.state, "age_graph", None)
        age_health = await age_store.health() if age_store is not None else None
        storage = getattr(request.app.state, "storage", None)
        storage_health = await storage.health() if storage is not None else None
    except Exception as exc:  # noqa: BLE001 - 就绪探针需要把原因返回给调用方
        raise service_unavailable(f"服务未就绪: {exc}", code="not_ready") from exc
    return {
        "status": "ready",
        "database": "ok",
        "engine": engine_health,
        "age": age_health,
        "storage": storage_health,
    }
