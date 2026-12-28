from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.core.errors import service_unavailable
from app.graph.age import AgeGraphStore
from app.schemas.graph_store import GraphStoreHealth, GraphStoreStats

router = APIRouter(prefix="/graph-store", tags=["graph-store"])


def _store(request: Request) -> AgeGraphStore | None:
    return getattr(request.app.state, "age_graph", None)


@router.get("/health", response_model=GraphStoreHealth)
async def graph_store_health(request: Request) -> GraphStoreHealth:
    store = _store(request)
    if store is None:
        return GraphStoreHealth(configured=False, status="disabled")
    try:
        health = await store.health()
    except Exception as exc:  # noqa: BLE001
        raise service_unavailable(f"Apache AGE 不可用: {exc}", code="age_unavailable") from exc
    return GraphStoreHealth(configured=True, **health)


@router.get("/stats", response_model=GraphStoreStats)
async def graph_store_stats(
    request: Request,
    kb_id: str | None = Query(default=None, max_length=64),
) -> GraphStoreStats:
    store = _store(request)
    if store is None:
        raise service_unavailable(
            "未配置 Apache AGE，请设置 RAG_AGE_DSN",
            code="age_not_configured",
        )
    try:
        stats = await store.stats(kb_id)
    except Exception as exc:  # noqa: BLE001
        raise service_unavailable(f"Apache AGE 查询失败: {exc}", code="age_unavailable") from exc
    return GraphStoreStats(
        graph=store.graph_name,
        kb_id=kb_id,
        nodes=stats.nodes,
        edges=stats.edges,
    )
