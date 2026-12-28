from __future__ import annotations

from pydantic import BaseModel


class GraphStoreHealth(BaseModel):
    configured: bool
    status: str
    backend: str = "apache-age"
    graph: str | None = None
    database: str | None = None
    age_version: str | None = None
    postgres_version: str | None = None


class GraphStoreStats(BaseModel):
    graph: str
    kb_id: str | None = None
    nodes: int
    edges: int
