from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class GraphNode(BaseModel):
    id: str
    name: str
    type: str
    description: str = ""
    degree: int = 0
    mentions: int = 0


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    weight: float = 0
    description: str = ""


class GraphResponse(BaseModel):
    kb_id: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    total_nodes: int
    total_edges: int
    truncated: bool = False


class StatsResponse(BaseModel):
    kb_id: str
    engine: str
    documents: int
    chunks: int
    entities: int
    relations: int
    updated_at: datetime | None = None


class EngineInfo(BaseModel):
    name: str
    description: str
    supports_graph: bool = True
    supports_streaming: bool = True
    is_default: bool = False
    creatable: bool = True
