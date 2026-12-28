from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

QueryMode = Literal["naive", "local", "global", "hybrid"]


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    mode: QueryMode = "hybrid"
    top_k: int | None = Field(default=None, ge=1, le=50)


class CitationOut(BaseModel):
    document_id: str
    document_name: str
    chunk_id: str
    score: float
    snippet: str


class EntityRefOut(BaseModel):
    id: str
    name: str
    type: str
    description: str = ""
    mentions: int = 0


class QueryResponse(BaseModel):
    question: str
    answer: str
    mode: str
    engine: str
    citations: list[CitationOut]
    entities: list[EntityRefOut]
    latency_ms: float
    metadata: dict[str, Any] = Field(default_factory=dict)
