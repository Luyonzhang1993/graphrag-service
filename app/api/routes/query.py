from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.api.deps import (
    get_engine_manager,
    get_knowledge_base,
    get_settings_from_request,
)
from app.config import Settings
from app.core.errors import AppError, bad_request
from app.db.models import KnowledgeBase
from app.rag.base import QueryInput
from app.rag.registry import EngineManager
from app.schemas.graph import StatsResponse
from app.schemas.query import CitationOut, EntityRefOut, QueryRequest, QueryResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["query"])


def _query_input(payload: QueryRequest, settings: Settings) -> QueryInput:
    question = payload.question.strip()
    if not question:
        raise bad_request("问题不能为空", code="empty_question")
    return QueryInput(
        question=question,
        mode=payload.mode,
        top_k=payload.top_k or settings.query_top_k,
    )


@router.post("/knowledge-bases/{kb_id}/query", response_model=QueryResponse)
async def query_knowledge_base(
    payload: QueryRequest,
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    manager: EngineManager = Depends(get_engine_manager),
    settings: Settings = Depends(get_settings_from_request),
) -> QueryResponse:
    engine = await manager.get(knowledge_base.engine)
    query = _query_input(payload, settings)
    result = await engine.query(knowledge_base.id, query)
    return QueryResponse(
        question=query.question,
        answer=result.answer,
        mode=result.mode,
        engine=result.engine,
        citations=[CitationOut(**asdict(citation)) for citation in result.citations],
        entities=[EntityRefOut(**asdict(entity)) for entity in result.entities],
        latency_ms=round(result.latency_ms, 3),
        metadata=result.metadata,
    )


def _sse(event: str, data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {payload}\n\n"


@router.post("/knowledge-bases/{kb_id}/query/stream")
async def stream_query(
    payload: QueryRequest,
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    manager: EngineManager = Depends(get_engine_manager),
    settings: Settings = Depends(get_settings_from_request),
) -> StreamingResponse:
    engine = await manager.get(knowledge_base.engine)
    query = _query_input(payload, settings)

    async def event_stream():
        try:
            async for event in engine.stream_query(knowledge_base.id, query):
                yield _sse(event.event, event.data)
        except asyncio.CancelledError:
            raise
        except AppError as exc:
            yield _sse("error", {"code": exc.code, "message": exc.message})
        except Exception:
            logger.exception("流式查询失败")
            yield _sse("error", {"code": "query_failed", "message": "查询失败，请稍后重试"})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/knowledge-bases/{kb_id}/stats", response_model=StatsResponse)
async def knowledge_base_stats(
    knowledge_base: KnowledgeBase = Depends(get_knowledge_base),
    manager: EngineManager = Depends(get_engine_manager),
) -> StatsResponse:
    engine = await manager.get(knowledge_base.engine)
    stats = await engine.stats(knowledge_base.id)
    return StatsResponse(
        kb_id=knowledge_base.id,
        engine=knowledge_base.engine,
        documents=stats.get("documents", 0),
        chunks=stats.get("chunks", 0),
        entities=stats.get("entities", 0),
        relations=stats.get("relations", 0),
        updated_at=stats.get("updated_at"),
    )
