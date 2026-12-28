from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import bad_request
from app.rag.base import BaseEngine
from app.rag.builtin.engine import BuiltinEngine

if TYPE_CHECKING:
    from app.graph.age import AgeGraphStore


def _build_llamaindex(settings, session_factory, age_store):
    from app.rag.llamaindex.engine import LlamaIndexEngine

    return LlamaIndexEngine(settings, session_factory, age_store=age_store)


@dataclass(frozen=True, slots=True)
class EngineSpec:
    name: str
    description: str
    factory: Callable[
        [Settings, async_sessionmaker[AsyncSession], AgeGraphStore | None],
        BaseEngine,
    ]
    supports_graph: bool = True
    supports_streaming: bool = True
    creatable: bool = True


ENGINES: dict[str, EngineSpec] = {
    "builtin": EngineSpec(
        name="builtin",
        description="内置参考引擎（jieba 关键词图谱 + BM25，无 LLM，仅用于联调/基线）",
        factory=lambda settings, session_factory, age_store: BuiltinEngine(
            settings,
            session_factory,
            age_store=age_store,
        ),
        creatable=False,
    ),
    "llamaindex": EngineSpec(
        name="llamaindex",
        description="LlamaIndex 向量检索（DashScope 嵌入）+ builtin SQLite 图谱",
        factory=_build_llamaindex,
    ),
}


class EngineManager:
    """按名称延迟创建并复用引擎实例。"""

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        age_store: AgeGraphStore | None = None,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._age_store = age_store
        self._engines: dict[str, BaseEngine] = {}
        self._lock = asyncio.Lock()

    async def get(self, name: str) -> BaseEngine:
        spec = ENGINES.get(name)
        if spec is None:
            raise bad_request(
                f"未知的 RAG 引擎: {name}",
                code="unknown_engine",
                details={"available": sorted(ENGINES)},
            )
        engine = self._engines.get(name)
        if engine is not None:
            return engine

        async with self._lock:
            engine = self._engines.get(name)
            if engine is None:
                engine = spec.factory(self._settings, self._session_factory, self._age_store)
                await engine.startup()
                self._engines[name] = engine
        return engine

    async def close(self) -> None:
        for engine in self._engines.values():
            await engine.shutdown()
        self._engines.clear()
