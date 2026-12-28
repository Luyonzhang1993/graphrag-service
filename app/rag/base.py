from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings

if TYPE_CHECKING:
    from app.graph.age import AgeGraphStore


@dataclass(slots=True)
class DocumentInput:
    kb_id: str
    document_id: str
    filename: str
    content_type: str
    text: str
    path: Path | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class IngestResult:
    chunk_count: int = 0
    entity_count: int = 0
    relation_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Citation:
    document_id: str
    document_name: str
    chunk_id: str
    score: float
    snippet: str


@dataclass(slots=True)
class EntityRef:
    id: str
    name: str
    type: str
    description: str = ""
    mentions: int = 0


@dataclass(slots=True)
class QueryInput:
    question: str
    mode: str = "hybrid"
    top_k: int = 8


@dataclass(slots=True)
class QueryResult:
    answer: str
    mode: str
    engine: str
    citations: list[Citation] = field(default_factory=list)
    entities: list[EntityRef] = field(default_factory=list)
    latency_ms: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class GraphNodeData:
    id: str
    name: str
    type: str
    description: str = ""
    degree: int = 0
    mentions: int = 0


@dataclass(slots=True)
class GraphEdgeData:
    id: str
    source: str
    target: str
    weight: float = 0.0
    description: str = ""


@dataclass(slots=True)
class GraphData:
    nodes: list[GraphNodeData] = field(default_factory=list)
    edges: list[GraphEdgeData] = field(default_factory=list)
    total_nodes: int = 0
    total_edges: int = 0
    truncated: bool = False


@dataclass(slots=True)
class StreamEvent:
    event: str
    data: dict[str, Any]


class BaseEngine(ABC):
    """RAG 引擎适配接口。

    新的框架（LightRAG / GraphRAG / Neo4j GraphRAG ...）只需要实现本接口，
    API 层与存储层不需要改动。
    """

    name: str = "base"
    description: str = ""
    supports_graph: bool = True
    supports_streaming: bool = True
    # 为 True 时服务层不预解析文件，直接把 path 交给引擎（适合自带 PDF/DOCX/多模态解析的框架）
    prefer_raw_file: bool = False

    def __init__(
        self,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        age_store: AgeGraphStore | None = None,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._age_store = age_store

    async def startup(self) -> None:
        """进程启动时调用，可用于加载模型、连接外部存储。"""

    async def shutdown(self) -> None:
        """进程退出时调用。"""

    async def health(self) -> dict[str, Any]:
        return {"status": "ok", "engine": self.name}

    @abstractmethod
    async def ingest(self, document: DocumentInput) -> IngestResult:
        """索引一篇文档，要求幂等：重复调用应覆盖旧数据。"""

    @abstractmethod
    async def query(self, kb_id: str, query: QueryInput) -> QueryResult:
        """执行一次检索/问答。"""

    @abstractmethod
    async def graph(self, kb_id: str, *, limit: int, entity: str | None = None) -> GraphData:
        """返回知识图谱子图。"""

    @abstractmethod
    async def stats(self, kb_id: str) -> dict[str, Any]:
        """返回引擎侧统计信息。"""

    async def delete_document(self, kb_id: str, document_id: str) -> None:
        """删除文档对应的全部索引数据。"""

    async def delete_kb(self, kb_id: str) -> None:
        """删除知识库对应的全部索引数据。"""

    async def stream_query(self, kb_id: str, query: QueryInput) -> AsyncIterator[StreamEvent]:
        """默认实现：一次性返回完整答案；真实框架可覆盖为逐 token 流式返回。"""

        result = await self.query(kb_id, query)
        yield StreamEvent(
            "citations",
            {"citations": [asdict(citation) for citation in result.citations]},
        )
        yield StreamEvent(
            "entities",
            {"entities": [asdict(entity) for entity in result.entities]},
        )
        yield StreamEvent("token", {"text": result.answer})
        yield StreamEvent(
            "done",
            {
                "mode": result.mode,
                "engine": result.engine,
                "latency_ms": result.latency_ms,
            },
        )
