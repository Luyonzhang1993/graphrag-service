from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_engine_manager, get_knowledge_base
from app.db.models import KnowledgeBase
from app.rag.registry import EngineManager
from app.schemas.graph import GraphEdge, GraphNode, GraphResponse

router = APIRouter(tags=["graph"])


@router.get("/knowledge-bases/{kb_id}/graph", response_model=GraphResponse)
async def get_graph(
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    manager: EngineManager = Depends(get_engine_manager),
    limit: int = Query(default=100, ge=1, le=500),
    entity: str | None = Query(default=None, max_length=128),
) -> GraphResponse:
    engine = await manager.get(knowledge_base.engine)
    graph = await engine.graph(knowledge_base.id, limit=limit, entity=entity)
    return GraphResponse(
        kb_id=knowledge_base.id,
        nodes=[GraphNode(**asdict(node)) for node in graph.nodes],
        edges=[GraphEdge(**asdict(edge)) for edge in graph.edges],
        total_nodes=graph.total_nodes,
        total_edges=graph.total_edges,
        truncated=graph.truncated,
    )
