from __future__ import annotations

import pytest
from llama_index.core.embeddings import BaseEmbedding

from app.config import Settings
from app.db.models import Document, KnowledgeBase
from app.db.session import Database
from app.rag.base import DocumentInput, QueryInput
from app.rag.llamaindex.engine import LlamaIndexEngine
from app.rag.registry import ENGINES

TEXT = """张伟是清华大学人工智能研究院的研究员，长期从事知识图谱与检索增强生成（RAG）研究。
李娜是北京智源人工智能研究院的工程师，负责 GraphRAG 平台的工程建设。
"""

KEYWORDS = ("张伟", "李娜", "RAG")


class KeywordEmbedding(BaseEmbedding):
    """离线测试用嵌入：按关键词出现次数生成向量。"""

    @staticmethod
    def _vector(text: str) -> list[float]:
        return [float(text.count(keyword)) for keyword in KEYWORDS]

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._vector(query)

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._vector(text)

    def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return self._vector(query)

    async def _aget_text_embedding(self, text: str) -> list[float]:
        return self._vector(text)

    async def _aget_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]


@pytest.fixture
async def engine(tmp_path):
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        api_key=None,
        chunk_size=300,
        chunk_overlap=40,
    )
    settings.ensure_directories()
    database = Database(settings)
    await database.create_all()
    async with database.session_factory() as session:
        session.add(KnowledgeBase(id="kb_llama", name="llama-test", engine="llamaindex"))
        session.add(
            Document(
                id="doc_llama",
                kb_id="kb_llama",
                filename="sample.txt",
                content_type="text/plain",
                size_bytes=len(TEXT.encode("utf-8")),
                sha256="a" * 64,
                storage_path="file:///tmp/sample.txt",
            )
        )
        await session.commit()

    engine = LlamaIndexEngine(settings, database.session_factory, embed_model=KeywordEmbedding())
    await engine.startup()
    try:
        yield engine
    finally:
        await engine.shutdown()
        await database.dispose()


def test_llamaindex_engine_is_registered() -> None:
    assert "llamaindex" in ENGINES
    assert ENGINES["llamaindex"].supports_graph


async def test_llamaindex_ingest_query_graph_and_delete(engine: LlamaIndexEngine, tmp_path) -> None:
    document = DocumentInput(
        kb_id="kb_llama",
        document_id="doc_llama",
        filename="sample.txt",
        content_type="text/plain",
        text=TEXT,
    )
    result = await engine.ingest(document)
    assert result.chunk_count >= 1
    assert result.entity_count >= 1
    assert result.metadata["engine"] == "llamaindex"
    assert result.metadata["vector_nodes"] == result.chunk_count

    directory = tmp_path / "data" / "llamaindex" / "kb_llama"
    assert (directory / "docstore.json").exists()
    index = engine._load_index_sync("kb_llama")
    assert (
        sum(1 for node in index.docstore.docs.values() if node.metadata.get("doc_id") == "doc_llama")
        == result.chunk_count
    )

    # 同一文档重复入库必须覆盖旧向量节点，而不是重复追加。
    again = await engine.ingest(document)
    assert again.chunk_count == result.chunk_count
    index = engine._load_index_sync("kb_llama")
    assert (
        sum(1 for node in index.docstore.docs.values() if node.metadata.get("doc_id") == "doc_llama")
        == again.chunk_count
    )

    naive = await engine.query("kb_llama", QueryInput(question="张伟在哪里工作？", mode="naive", top_k=5))
    assert naive.engine == "llamaindex"
    assert naive.metadata["retrieval"] == "llamaindex"
    assert naive.citations
    assert naive.citations[0].document_name == "sample.txt"

    hybrid = await engine.query("kb_llama", QueryInput(question="张伟在哪里工作？", mode="hybrid", top_k=5))
    assert hybrid.engine == "llamaindex"
    assert hybrid.entities

    local = await engine.query("kb_llama", QueryInput(question="张伟在哪里工作？", mode="local", top_k=5))
    assert local.engine == "llamaindex"
    assert local.metadata["retrieval"] == "builtin-graph"

    graph = await engine.graph("kb_llama", limit=100)
    assert graph.total_nodes > 0
    stats = await engine.stats("kb_llama")
    assert stats["documents"] == 1
    assert stats["chunks"] == result.chunk_count

    await engine.delete_document("kb_llama", "doc_llama")
    index = engine._load_index_sync("kb_llama")
    assert not any(node.metadata.get("doc_id") == "doc_llama" for node in index.docstore.docs.values())

    fallback = await engine.query("kb_llama", QueryInput(question="张伟在哪里工作？", mode="naive", top_k=5))
    assert fallback.engine == "llamaindex"
    assert fallback.metadata["retrieval"] == "bm25-fallback"
    assert fallback.citations == []

    await engine.delete_kb("kb_llama")
    assert not directory.exists()
