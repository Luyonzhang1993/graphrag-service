from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import SettingsDep
from app.rag.registry import ENGINES
from app.schemas.graph import EngineInfo

router = APIRouter(prefix="/engines", tags=["engines"])


@router.get("", response_model=list[EngineInfo])
async def list_engines(settings: SettingsDep) -> list[EngineInfo]:
    return [
        EngineInfo(
            name=spec.name,
            description=spec.description,
            supports_graph=spec.supports_graph,
            supports_streaming=spec.supports_streaming,
            is_default=spec.name == settings.default_engine,
            creatable=spec.creatable,
        )
        for spec in ENGINES.values()
    ]
