from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path
from time import perf_counter
from typing import Any

from llama_index.core import StorageContext, VectorStoreIndex, load_index_from_storage
from llama_index.core.embeddings import BaseEmbedding
from llama_index.core.schema import NodeRelationship, RelatedNodeInfo, TextNode
from llama_index.core.vector_stores import SimpleVectorStore
from llama_index.vector_stores.postgres import PGVectorStore
from sqlalchemy import create_engine, inspect, select, text

from app.db.models import Chunk
from app.llm.embeddings import DashScopeEmbeddingClient, EmbeddingError
from app.rag.base import DocumentInput, IngestResult, QueryInput, QueryResult
from app.rag.builtin.engine import BuiltinEngine
from app.rag.llamaindex.embeddings import DashScopeLlamaEmbedding

logger = logging.getLogger(__name__)


class LlamaIndexEngine(BuiltinEngine):
    """LlamaIndex 向量检索适配器。

    设置 ``RAG_PGVECTOR_DSN`` 后使用 ``PGVectorStore``（按知识库建表），
    否则回退到本地 ``SimpleVectorStore``（持久化到 ``data/llamaindex/{kb_id}``）。
    嵌入使用项目已有的 DashScope 客户端。
    实体/关系图谱由 builtin 引擎写入 SQLite 并镜像到 Apache AGE；
    ``naive``/``hybrid`` 使用 LlamaIndex 向量召回，``local``/``global`` 使用图检索。
    """

    name = "llamaindex"
    description = "LlamaIndex 向量检索（DashScope 嵌入 + pgvector/SimpleVectorStore）+ builtin 图谱"

    def __init__(
        self,
        settings,
        session_factory,
        *,
        embed_model: BaseEmbedding | None = None,
        age_store=None,
    ) -> None:
        super().__init__(settings, session_factory, age_store=age_store)
        self._embedding_client = DashScopeEmbeddingClient(settings)
        self._embedding_override = embed_model is not None
        self._embed_model = embed_model or DashScopeLlamaEmbedding(
            self._embedding_client,
            model_name=settings.embedding_model,
        )
        self._vector_root = settings.data_path / "llamaindex"
        self._use_pgvector = bool(settings.pgvector_dsn)
        self._embedding_dim = settings.embedding_dim
        self._kb_locks: dict[str, asyncio.Lock] = {}

    async def startup(self) -> None:
        await super().startup()
        self._vector_root.mkdir(parents=True, exist_ok=True)
        if not self._embedding_override and not self._embedding_client.configured:
            raise EmbeddingError("LlamaIndex 引擎未配置 DashScope 嵌入，请检查 RAG_DASHSCOPE_API_KEY")
        if self._use_pgvector:
            await asyncio.to_thread(self._ensure_pgvector)

    async def health(self) -> dict[str, object]:
        base = await super().health()
        return {
            **base,
            "retrieval": "llamaindex",
            "embedding_model": self._settings.embedding_model,
            "embedding_configured": self._embedding_client.configured or self._embedding_override,
            "vector_store": "PGVectorStore" if self._use_pgvector else "SimpleVectorStore",
        }

    # ------------------------------------------------------------------ paths

    def _kb_dir(self, kb_id: str) -> Path:
        return self._vector_root / kb_id

    def _lock_for(self, kb_id: str) -> asyncio.Lock:
        lock = self._kb_locks.get(kb_id)
        if lock is None:
            lock = asyncio.Lock()
            self._kb_locks[kb_id] = lock
        return lock

    # ------------------------------------------------------------- pgvector

    def _vector_table_name(self, kb_id: str) -> str:
        return f"rag_{kb_id}"

    def _data_table_name(self, kb_id: str) -> str:
        return f"data_{self._vector_table_name(kb_id)}"

    def _pgvector_engine(self):
        return create_engine(self._settings.pgvector_dsn)

    def _ensure_pgvector(self) -> None:
        engine = self._pgvector_engine()
        try:
            with engine.begin() as connection:
                connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        finally:
            engine.dispose()

    def _pgvector_table_exists(self, kb_id: str) -> bool:
        engine = self._pgvector_engine()
        try:
            return inspect(engine).has_table(self._data_table_name(kb_id))
        finally:
            engine.dispose()

    def _drop_pgvector_table(self, kb_id: str) -> None:
        engine = self._pgvector_engine()
        try:
            with engine.begin() as connection:
                connection.execute(text(f'DROP TABLE IF EXISTS "{self._data_table_name(kb_id)}"'))
        finally:
            engine.dispose()

    def _pgvector_store(self, kb_id: str) -> PGVectorStore:
        from sqlalchemy.engine import make_url

        url = make_url(self._settings.pgvector_dsn)
        return PGVectorStore.from_params(
            host=url.host or "127.0.0.1",
            port=str(url.port or 5432),
            database=url.database or "postgres",
            user=url.username or "postgres",
            password=url.password or "",
            table_name=self._vector_table_name(kb_id),
            embed_dim=self._embedding_dim,
            hybrid_search=False,
            text_search_config="simple",
            use_jsonb=True,
        )

    @staticmethod
    def _close_pgvector_store(store: PGVectorStore) -> None:
        asyncio.run(store.close())

    def _load_index_sync(self, kb_id: str) -> VectorStoreIndex:
        directory = self._kb_dir(kb_id)
        if (directory / "docstore.json").exists():
            storage = StorageContext.from_defaults(persist_dir=str(directory))
            return load_index_from_storage(storage, embed_model=self._embed_model)  # type: ignore[return-value]
        storage = StorageContext.from_defaults(vector_store=SimpleVectorStore())
        return VectorStoreIndex([], storage_context=storage, embed_model=self._embed_model)

    def _persist_sync(self, index: VectorStoreIndex, kb_id: str) -> None:
        self._kb_dir(kb_id).mkdir(parents=True, exist_ok=True)
        index.storage_context.persist(persist_dir=str(self._kb_dir(kb_id)))

    # ------------------------------------------------------------------ ingest

    async def ingest(self, document: DocumentInput) -> IngestResult:
        # BuiltinEngine.ingest 会回调 self.delete_document，因此这里不能持有同一把锁。
        result = await super().ingest(document)
        async with self._lock_for(document.kb_id):
            async with self._session_factory() as session:
                rows = list(
                    (
                        await session.execute(
                            select(Chunk.id, Chunk.text, Chunk.seq)
                            .where(
                                Chunk.kb_id == document.kb_id,
                                Chunk.doc_id == document.document_id,
                            )
                            .order_by(Chunk.seq)
                        )
                    ).all()
                )
            await asyncio.to_thread(
                self._upsert_document_sync,
                document.kb_id,
                document.document_id,
                document.filename,
                rows,
            )
        result.metadata = {
            **result.metadata,
            "engine": self.name,
            "retrieval": "llamaindex",
            "embedding_model": self._settings.embedding_model,
            "vector_nodes": len(rows),
        }
        return result

    def _upsert_document_sync(
        self,
        kb_id: str,
        document_id: str,
        document_name: str,
        rows: list[Any],
    ) -> None:
        nodes = [
            TextNode(
                id_=str(row.id),
                text=str(row.text),
                relationships={NodeRelationship.SOURCE: RelatedNodeInfo(node_id=document_id)},
                metadata={
                    "kb_id": kb_id,
                    "doc_id": document_id,
                    "document_name": document_name,
                    "chunk_id": str(row.id),
                    "seq": int(row.seq),
                },
            )
            for row in rows
        ]
        if self._use_pgvector:
            store = self._pgvector_store(kb_id)
            try:
                if self._pgvector_table_exists(kb_id):
                    store.delete(ref_doc_id=document_id)
                if nodes:
                    VectorStoreIndex(
                        nodes,
                        storage_context=StorageContext.from_defaults(vector_store=store),
                        embed_model=self._embed_model,
                    )
            finally:
                self._close_pgvector_store(store)
            return

        index = self._load_index_sync(kb_id)
        old_ids = [
            node_id for node_id, node in index.docstore.docs.items() if node.metadata.get("doc_id") == document_id
        ]
        if old_ids:
            index.delete_nodes(old_ids, delete_from_docstore=True)
        if nodes:
            index.insert_nodes(nodes)
        self._persist_sync(index, kb_id)

    # ------------------------------------------------------------------ delete

    async def delete_document(self, kb_id: str, document_id: str) -> None:
        async with self._lock_for(kb_id):
            await asyncio.to_thread(self._delete_document_sync, kb_id, document_id)
            await super().delete_document(kb_id, document_id)

    def _delete_document_sync(self, kb_id: str, document_id: str) -> None:
        if self._use_pgvector:
            if self._pgvector_table_exists(kb_id):
                store = self._pgvector_store(kb_id)
                try:
                    store.delete(ref_doc_id=document_id)
                finally:
                    self._close_pgvector_store(store)
            return

        if not (self._kb_dir(kb_id) / "docstore.json").exists():
            return
        index = self._load_index_sync(kb_id)
        node_ids = [
            node_id for node_id, node in index.docstore.docs.items() if node.metadata.get("doc_id") == document_id
        ]
        if not node_ids:
            return
        index.delete_nodes(node_ids, delete_from_docstore=True)
        self._persist_sync(index, kb_id)

    async def delete_kb(self, kb_id: str) -> None:
        async with self._lock_for(kb_id):
            await super().delete_kb(kb_id)
            if self._use_pgvector:
                await asyncio.to_thread(self._drop_pgvector_table, kb_id)
                return
            await asyncio.to_thread(shutil.rmtree, self._kb_dir(kb_id), True)

    # ------------------------------------------------------------------ query

    async def query(self, kb_id: str, query: QueryInput) -> QueryResult:
        if query.mode in {"local", "global"}:
            result = await super().query(kb_id, query)
            result.engine = self.name
            result.metadata = {**result.metadata, "retrieval": "builtin-graph"}
            return result

        started = perf_counter()
        top_k = max(1, query.top_k)
        vector_ranked, vector_fallback = await self._vector_ranked(kb_id, query.question, top_k)

        if query.mode == "naive":
            if vector_fallback:
                async with self._session_factory() as session:
                    ranked = await super()._naive(session, kb_id, query.question, top_k)
            else:
                ranked = vector_ranked
            entities = []
        else:
            async with self._session_factory() as session:
                local_ranked, entities = await super()._local(session, kb_id, query.question, top_k)
                if vector_fallback:
                    naive_ranked = await super()._naive(session, kb_id, query.question, top_k)
                    ranked = super()._rrf(naive_ranked, local_ranked, top_k)
                else:
                    ranked = super()._rrf(vector_ranked, local_ranked, top_k)

        async with self._session_factory() as session:
            citations = await super()._citations(session, ranked)
        answer = super()._compose_answer(query.mode, ranked, entities, query.question)
        return QueryResult(
            answer=answer,
            mode=query.mode,
            engine=self.name,
            citations=citations,
            entities=entities,
            latency_ms=(perf_counter() - started) * 1000,
            metadata={
                "answer_type": "extractive",
                "retrieval": "bm25-fallback" if vector_fallback else "llamaindex",
                "embedding_model": self._settings.embedding_model,
                "retrieved_chunks": len(ranked),
            },
        )

    async def _vector_ranked(
        self,
        kb_id: str,
        question: str,
        top_k: int,
    ) -> tuple[list[tuple[Chunk, float]], bool]:
        async with self._lock_for(kb_id):
            try:
                node_scores = await asyncio.to_thread(self._retrieve_sync, kb_id, question, top_k)
            except Exception as exc:  # noqa: BLE001 - 嵌入/索引异常时回退 BM25
                logger.warning("LlamaIndex 检索失败，回退 BM25: %s", exc)
                return [], True

        if not node_scores:
            return [], True

        async with self._session_factory() as session:
            rows = list(
                (
                    await session.scalars(
                        select(Chunk).where(
                            Chunk.kb_id == kb_id,
                            Chunk.id.in_([chunk_id for chunk_id, _ in node_scores]),
                        )
                    )
                ).all()
            )
        by_id = {row.id: row for row in rows}
        ranked: list[tuple[Chunk, float]] = []
        seen: set[str] = set()
        for chunk_id, score in node_scores:
            row = by_id.get(chunk_id)
            if row is None or chunk_id in seen:
                continue
            seen.add(chunk_id)
            ranked.append((row, float(score)))
        if not ranked:
            return [], True
        return ranked[:top_k], False

    def _retrieve_sync(self, kb_id: str, question: str, top_k: int) -> list[tuple[str, float]]:
        if self._use_pgvector:
            if not self._pgvector_table_exists(kb_id):
                return []
            store = self._pgvector_store(kb_id)
            try:
                index = VectorStoreIndex.from_vector_store(store, embed_model=self._embed_model)
                retriever = index.as_retriever(similarity_top_k=max(top_k * 2, top_k))
                results = retriever.retrieve(question)
                scores: list[tuple[str, float]] = []
                for result in results:
                    metadata = result.node.metadata or {}
                    if metadata.get("kb_id") not in {None, kb_id}:
                        continue
                    chunk_id = metadata.get("chunk_id") or result.node.id_
                    if chunk_id is None:
                        continue
                    scores.append((str(chunk_id), float(result.score or 0.0)))
                return scores
            finally:
                self._close_pgvector_store(store)

        if not (self._kb_dir(kb_id) / "docstore.json").exists():
            return []
        index = self._load_index_sync(kb_id)
        if not index.docstore.docs:
            return []
        retriever = index.as_retriever(similarity_top_k=max(top_k * 2, top_k))
        results = retriever.retrieve(question)
        scores: list[tuple[str, float]] = []
        for result in results:
            metadata = result.node.metadata or {}
            if metadata.get("kb_id") not in {None, kb_id}:
                continue
            chunk_id = metadata.get("chunk_id") or result.node.id_
            if chunk_id is None:
                continue
            scores.append((str(chunk_id), float(result.score or 0.0)))
        return scores
