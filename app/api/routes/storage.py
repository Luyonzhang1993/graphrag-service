from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.errors import service_unavailable
from app.schemas.storage import StorageHealth
from app.storage.files import StorageManager

router = APIRouter(prefix="/storage", tags=["storage"])


@router.get("/health", response_model=StorageHealth)
async def storage_health(request: Request) -> StorageHealth:
    storage: StorageManager | None = getattr(request.app.state, "storage", None)
    if storage is None:
        raise service_unavailable("未配置对象存储", code="storage_not_configured")
    try:
        health = await storage.health()
    except Exception as exc:  # noqa: BLE001
        raise service_unavailable(
            f"对象存储不可用: {exc}",
            code="storage_unavailable",
        ) from exc
    return StorageHealth(**health)
