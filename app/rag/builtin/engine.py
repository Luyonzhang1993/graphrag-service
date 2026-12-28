from __future__ import annotations

import asyncio
import logging
import math
from collections import Counter
from dataclasses import dataclass
from time import perf_counter

from sqlalchemy import delete, exists, func, or_, select, text

from app.db.models import Chunk, Document, Entity, EntityMention, Relation, RelationMention
from app.rag.base import (
    BaseEngine,
    Citation,
    DocumentInput,
    EntityRef,
    GraphData,
    GraphEdgeData,
    GraphNodeData,
    IngestResult,
    QueryInput,
    QueryResult,
)
from app.rag.builtin.tokenizer import (
    ExtractedEntity,
    extract_entities,
    sentence_containing,
    snippet,
    tokenize,
)
from app.rag.chunking import chunk_text

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PreparedChunk:
    entities: list[ExtractedEntity]
    descriptions: dict[str, str]
    pairs: list[tuple[ExtractedEntity, ExtractedEntity, str]]


def _batched(items: list[str], size: int) -> list[list[str]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


class BuiltinEngine(BaseEngine):
    """轻量参考实现：jieba 实体/共现图谱 + BM25 检索，不需要 LLM。

    它保证服务在不接任何模型时也能端到端跑通，检索质量仅供联调与基线参考。
    生产环境请替换为 LightRAG / GraphRAG 等适配器。
    """

    name = "builtin"
    description = "内置参考引擎（jieba 关键词图谱 + BM25，无 LLM，仅用于联调/基线）"

    async def startup(self) -> None:
        from app.rag.builtin.tokenizer import initialize

        await asyncio.to_thread(initialize)

    async def health(self) -> dict[str, object]:
        async with self._session_factory() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok", "engine": self.name}

    # ------------------------------------------------------------------ ingest

    async def ingest(self, document: DocumentInput) -> IngestResult:
        await self.delete_document(document.kb_id, document.document_id)

        chunk_texts = chunk_text(
            document.text,
            size=self._settings.chunk_size,
            overlap=self._settings.chunk_overlap,
        )
        if not chunk_texts:
            raise ValueError("文档没有可索引的文本")

        prepared = await asyncio.to_thread(
            self._prepare_chunks,
            chunk_texts,
            self._settings.entity_top_k,
        )

        async with self._session_factory() as session:
            entity_by_name = await self._upsert_entities(session, document.kb_id, prepared)
            chunks = self._add_chunks(session, document.kb_id, document.document_id, chunk_texts)
            await session.flush()

            existing_relations = await self._load_relations(session, document.kb_id)
            relations, touched_relations = self._add_relations(
                session,
                document.kb_id,
                prepared,
                entity_by_name,
                existing_relations,
            )
            await session.flush()

            self._add_mentions(
                session,
                document.kb_id,
                document.document_id,
                chunks,
                prepared,
                entity_by_name,
                relations,
                existing_relations,
            )
            await session.commit()

        if self._age_store is not None:
            await self._mirror_touched(
                document.kb_id,
                entity_by_name,
                existing_relations,
                relations,
                touched_relations,
            )

        return IngestResult(
            chunk_count=len(chunk_texts),
            entity_count=len(entity_by_name),
            relation_count=len(touched_relations),
            metadata={"engine": self.name},
        )

    async def _mirror_touched(
        self,
        kb_id: str,
        entity_by_name: dict[str, Entity],
        existing_relations: dict[tuple[str, str], Relation],
        created_relations: dict[tuple[str, str], Relation],
        touched_relations: set[tuple[str, str]],
    ) -> None:
        """把本次入库触及的实体/关系镜像到 Apache AGE。"""

        assert self._age_store is not None
        nodes = [
            {
                "id": entity.id,
                "name": entity.name,
                "type": entity.type,
                "description": entity.description or "",
            }
            for entity in entity_by_name.values()
        ]
        relation_by_key = {**existing_relations, **created_relations}
        edges = []
        for key in touched_relations:
            relation = relation_by_key.get(key)
            if relation is None:
                continue
            edges.append(
                {
                    "id": relation.id,
                    "source_id": relation.source_id,
                    "target_id": relation.target_id,
                    "description": relation.description or "",
                    "weight": 1.0,
                }
            )
        await self._age_store.sync_graph(kb_id, nodes=nodes, edges=edges)

    async def _mirror_kb_to_age(self, kb_id: str) -> None:
        """把整个知识库的实体/关系回填到 AGE（用于已有 SQLite 数据的迁移）。"""

        assert self._age_store is not None
        async with self._session_factory() as session:
            entities = list((await session.scalars(select(Entity).where(Entity.kb_id == kb_id))).all())
            relations = list((await session.scalars(select(Relation).where(Relation.kb_id == kb_id))).all())
        nodes = [
            {
                "id": entity.id,
                "name": entity.name,
                "type": entity.type,
                "description": entity.description or "",
            }
            for entity in entities
        ]
        edges = [
            {
                "id": relation.id,
                "source_id": relation.source_id,
                "target_id": relation.target_id,
                "description": relation.description or "",
                "weight": 1.0,
            }
            for relation in relations
        ]
        await self._age_store.sync_graph(kb_id, nodes=nodes, edges=edges)

    def _prepare_chunks(self, chunk_texts: list[str], top_k: int) -> list[PreparedChunk]:
        prepared: list[PreparedChunk] = []
        for chunk in chunk_texts:
            entities = extract_entities(chunk, top_k=top_k)
            descriptions = {
                entity.normalized: sentence_containing(chunk, entity.name, max_len=240) or snippet(chunk, 200)
                for entity in entities
            }
            pairs: list[tuple[ExtractedEntity, ExtractedEntity, str]] = []
            for left in range(len(entities)):
                for right in range(left + 1, len(entities)):
                    first, second = entities[left], entities[right]
                    if first.normalized == second.normalized:
                        continue
                    description = sentence_containing(chunk, first.name, second.name, max_len=240) or snippet(
                        chunk, 160
                    )
                    pairs.append((first, second, description))
            prepared.append(PreparedChunk(entities=entities, descriptions=descriptions, pairs=pairs))
        return prepared

    async def _upsert_entities(
        self,
        session,
        kb_id: str,
        prepared: list[PreparedChunk],
    ) -> dict[str, Entity]:
        from app.core.ids import new_id

        names = sorted({entity.normalized for chunk in prepared for entity in chunk.entities})
        existing: dict[str, Entity] = {}
        for batch in _batched(names, 400):
            rows = await session.scalars(select(Entity).where(Entity.kb_id == kb_id, Entity.normalized_name.in_(batch)))
            existing.update({row.normalized_name: row for row in rows})

        created: dict[str, Entity] = {}
        for chunk in prepared:
            for entity in chunk.entities:
                if entity.normalized in existing or entity.normalized in created:
                    continue
                row = Entity(
                    id=new_id("ent"),
                    kb_id=kb_id,
                    name=entity.name,
                    normalized_name=entity.normalized,
                    type=entity.type,
                    description=chunk.descriptions.get(entity.normalized, ""),
                )
                session.add(row)
                created[entity.normalized] = row

        for chunk in prepared:
            for entity in chunk.entities:
                row = existing.get(entity.normalized)
                if row is not None and not row.description:
                    row.description = chunk.descriptions.get(entity.normalized, "")

        await session.flush()
        return {**existing, **created}

    def _add_chunks(self, session, kb_id: str, document_id: str, texts: list[str]) -> list[Chunk]:
        from app.core.ids import new_id

        chunks = [
            Chunk(id=new_id("chk"), kb_id=kb_id, doc_id=document_id, seq=index, text=value)
            for index, value in enumerate(texts)
        ]
        session.add_all(chunks)
        return chunks

    async def _load_relations(self, session, kb_id: str) -> dict[tuple[str, str], Relation]:
        rows = await session.scalars(select(Relation).where(Relation.kb_id == kb_id))
        return {(row.source_id, row.target_id): row for row in rows}

    def _add_relations(
        self,
        session,
        kb_id: str,
        prepared: list[PreparedChunk],
        entity_by_name: dict[str, Entity],
        existing: dict[tuple[str, str], Relation],
    ) -> tuple[dict[tuple[str, str], Relation], set[tuple[str, str]]]:
        from app.core.ids import new_id

        created: dict[tuple[str, str], Relation] = {}
        touched: set[tuple[str, str]] = set()
        for chunk in prepared:
            for first, second, description in chunk.pairs:
                source = entity_by_name[first.normalized]
                target = entity_by_name[second.normalized]
                key = (min(source.id, target.id), max(source.id, target.id))
                touched.add(key)
                if key in existing or key in created:
                    continue
                relation = Relation(
                    id=new_id("rel"),
                    kb_id=kb_id,
                    source_id=key[0],
                    target_id=key[1],
                    description=description,
                )
                session.add(relation)
                created[key] = relation
        return created, touched

    def _add_mentions(
        self,
        session,
        kb_id: str,
        document_id: str,
        chunks: list[Chunk],
        prepared: list[PreparedChunk],
        entity_by_name: dict[str, Entity],
        created_relations: dict[tuple[str, str], Relation],
        existing_relations: dict[tuple[str, str], Relation],
    ) -> None:
        from app.core.ids import new_id

        for chunk, data in zip(chunks, prepared, strict=True):
            for entity in data.entities:
                entity_row = entity_by_name[entity.normalized]
                session.add(
                    EntityMention(
                        id=new_id("emn"),
                        kb_id=kb_id,
                        doc_id=document_id,
                        chunk_id=chunk.id,
                        entity_id=entity_row.id,
                        count=entity.count,
                    )
                )
            for first, second, _ in data.pairs:
                source = entity_by_name[first.normalized]
                target = entity_by_name[second.normalized]
                key = (min(source.id, target.id), max(source.id, target.id))
                relation = created_relations.get(key) or existing_relations[key]
                session.add(
                    RelationMention(
                        id=new_id("rmn"),
                        kb_id=kb_id,
                        doc_id=document_id,
                        chunk_id=chunk.id,
                        relation_id=relation.id,
                        count=1,
                    )
                )

    # ------------------------------------------------------------------ delete

    async def delete_document(self, kb_id: str, document_id: str) -> None:
        async with self._session_factory() as session:
            orphan_relations = select(Relation.id).where(
                Relation.kb_id == kb_id,
                ~exists(
                    select(RelationMention.id).where(
                        RelationMention.relation_id == Relation.id,
                        RelationMention.doc_id != document_id,
                    )
                ),
            )
            orphan_relation_ids = list((await session.scalars(orphan_relations)).all())
            orphan_entities = select(Entity.id).where(
                Entity.kb_id == kb_id,
                ~exists(
                    select(EntityMention.id).where(
                        EntityMention.entity_id == Entity.id,
                        EntityMention.doc_id != document_id,
                    )
                ),
            )
            orphan_entity_ids = list((await session.scalars(orphan_entities)).all())

            await session.execute(
                delete(RelationMention).where(
                    RelationMention.kb_id == kb_id,
                    RelationMention.doc_id == document_id,
                )
            )
            await session.execute(
                delete(EntityMention).where(
                    EntityMention.kb_id == kb_id,
                    EntityMention.doc_id == document_id,
                )
            )
            await session.execute(delete(Chunk).where(Chunk.kb_id == kb_id, Chunk.doc_id == document_id))

            if orphan_relation_ids:
                await session.execute(delete(Relation).where(Relation.id.in_(orphan_relation_ids)))
            if orphan_entity_ids:
                await session.execute(delete(Entity).where(Entity.id.in_(orphan_entity_ids)))
            await session.commit()

        if self._age_store is not None:
            for relation_id in orphan_relation_ids:
                await self._age_store.delete_relation(kb_id, relation_id)
            for entity_id in orphan_entity_ids:
                await self._age_store.delete_entity(kb_id, entity_id)

    async def delete_kb(self, kb_id: str) -> None:
        async with self._session_factory() as session:
            for model in (RelationMention, EntityMention, Relation, Entity, Chunk):
                await session.execute(delete(model).where(model.kb_id == kb_id))
            await session.commit()
        if self._age_store is not None:
            await self._age_store.delete_kb(kb_id)

    # ------------------------------------------------------------------- query

    async def query(self, kb_id: str, query: QueryInput) -> QueryResult:
        started = perf_counter()
        top_k = max(1, query.top_k)

        async with self._session_factory() as session:
            entities: list[EntityRef] = []
            if query.mode == "naive":
                ranked = await self._naive(session, kb_id, query.question, top_k)
            elif query.mode == "local":
                ranked, entities = await self._local(session, kb_id, query.question, top_k)
            elif query.mode == "global":
                ranked, entities = await self._global(session, kb_id, top_k)
            else:
                naive_ranked = await self._naive(session, kb_id, query.question, top_k)
                local_ranked, entities = await self._local(session, kb_id, query.question, top_k)
                ranked = self._rrf(naive_ranked, local_ranked, top_k)

            citations = await self._citations(session, ranked)

        answer = self._compose_answer(query.mode, ranked, entities, query.question)
        return QueryResult(
            answer=answer,
            mode=query.mode,
            engine=self.name,
            citations=citations,
            entities=entities,
            latency_ms=(perf_counter() - started) * 1000,
            metadata={"answer_type": "extractive", "retrieved_chunks": len(ranked)},
        )

    async def _naive(self, session, kb_id: str, question: str, top_k: int) -> list[tuple[Chunk, float]]:
        rows = list((await session.scalars(select(Chunk).where(Chunk.kb_id == kb_id))).all())
        return await asyncio.to_thread(self._bm25, rows, question, top_k)

    def _bm25(self, rows: list[Chunk], question: str, top_k: int) -> list[tuple[Chunk, float]]:
        query_tokens = tokenize(question)
        if not rows or not query_tokens:
            return []

        tokenized = [(row, tokenize(row.text)) for row in rows]
        document_count = len(tokenized)
        document_frequency: Counter[str] = Counter()
        for _, tokens in tokenized:
            document_frequency.update(set(tokens))
        average_length = sum(len(tokens) for _, tokens in tokenized) / document_count or 1.0

        scored: list[tuple[Chunk, float]] = []
        for row, tokens in tokenized:
            if not tokens:
                continue
            frequencies = Counter(tokens)
            score = 0.0
            for term in set(query_tokens):
                frequency = frequencies.get(term, 0)
                if not frequency:
                    continue
                frequency_in_docs = document_frequency.get(term, 0)
                idf = math.log(1 + (document_count - frequency_in_docs + 0.5) / (frequency_in_docs + 0.5))
                score += idf * (frequency * 2.2) / (frequency + 1.2 * (0.25 + 0.75 * len(tokens) / average_length))
            if score > 0:
                scored.append((row, score))

        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]

    async def _local(
        self,
        session,
        kb_id: str,
        question: str,
        top_k: int,
    ) -> tuple[list[tuple[Chunk, float]], list[EntityRef]]:
        query_tokens = [token for token in tokenize(question) if len(token) >= 2]
        if not query_tokens:
            return [], []

        candidates = list((await session.scalars(select(Entity).where(Entity.kb_id == kb_id))).all())
        exact = [entity for entity in candidates if entity.normalized_name in query_tokens]
        if exact:
            matched = exact[:20]
        else:
            matched = [
                entity
                for entity in candidates
                if any(entity.normalized_name in token or token in entity.normalized_name for token in query_tokens)
            ][:20]
        if not matched:
            return [], []

        mention_rows = (
            await session.execute(
                select(EntityMention.chunk_id, EntityMention.entity_id, EntityMention.count).where(
                    EntityMention.entity_id.in_([entity.id for entity in matched])
                )
            )
        ).all()

        chunk_scores: Counter[str] = Counter()
        entity_mentions: Counter[str] = Counter()
        for chunk_id, entity_id, count in mention_rows:
            chunk_scores[chunk_id] += count
            entity_mentions[entity_id] += count

        rows = list((await session.scalars(select(Chunk).where(Chunk.id.in_(list(chunk_scores))))).all())
        by_id = {row.id: row for row in rows}
        ranked = sorted(
            ((by_id[chunk_id], float(score)) for chunk_id, score in chunk_scores.items() if chunk_id in by_id),
            key=lambda item: item[1],
            reverse=True,
        )[:top_k]

        entities = [
            EntityRef(
                id=entity.id,
                name=entity.name,
                type=entity.type,
                description=entity.description,
                mentions=entity_mentions.get(entity.id, 0),
            )
            for entity in sorted(matched, key=lambda item: entity_mentions.get(item.id, 0), reverse=True)
        ]
        return ranked, entities

    async def _global(
        self,
        session,
        kb_id: str,
        top_k: int,
    ) -> tuple[list[tuple[Chunk, float]], list[EntityRef]]:
        rows = (
            await session.execute(
                select(
                    Entity.id,
                    Entity.name,
                    Entity.type,
                    Entity.description,
                    func.sum(EntityMention.count).label("mentions"),
                )
                .join(EntityMention, EntityMention.entity_id == Entity.id)
                .where(Entity.kb_id == kb_id)
                .group_by(Entity.id)
                .order_by(func.sum(EntityMention.count).desc())
                .limit(15)
            )
        ).all()
        if not rows:
            return [], []

        entities = [
            EntityRef(
                id=row.id,
                name=row.name,
                type=row.type,
                description=row.description or "",
                mentions=int(row.mentions or 0),
            )
            for row in rows
        ]

        mention_rows = (
            await session.execute(
                select(EntityMention.chunk_id, EntityMention.count).where(
                    EntityMention.entity_id.in_([row.id for row in rows])
                )
            )
        ).all()
        chunk_scores: Counter[str] = Counter()
        for chunk_id, count in mention_rows:
            chunk_scores[chunk_id] += count

        chunk_rows = list((await session.scalars(select(Chunk).where(Chunk.id.in_(list(chunk_scores))))).all())
        by_id = {row.id: row for row in chunk_rows}
        ranked = sorted(
            ((by_id[chunk_id], float(score)) for chunk_id, score in chunk_scores.items() if chunk_id in by_id),
            key=lambda item: item[1],
            reverse=True,
        )[:top_k]
        return ranked, entities

    @staticmethod
    def _rrf(
        first: list[tuple[Chunk, float]],
        second: list[tuple[Chunk, float]],
        top_k: int,
    ) -> list[tuple[Chunk, float]]:
        fused: dict[str, tuple[Chunk, float]] = {}
        for ranking in (first, second):
            for rank, (row, _) in enumerate(ranking):
                previous = fused.get(row.id)
                score = 1.0 / (60 + rank + 1)
                fused[row.id] = (row, (previous[1] if previous else 0.0) + score)
        return sorted(fused.values(), key=lambda item: item[1], reverse=True)[:top_k]

    async def _citations(
        self,
        session,
        ranked: list[tuple[Chunk, float]],
        limit: int = 8,
    ) -> list[Citation]:
        if not ranked:
            return []
        rows = ranked[:limit]
        document_ids = {row.doc_id for row, _ in rows}
        documents = {
            row.id: row.filename
            for row in (await session.scalars(select(Document).where(Document.id.in_(document_ids)))).all()
        }
        return [
            Citation(
                document_id=row.doc_id,
                document_name=documents.get(row.doc_id, "unknown"),
                chunk_id=row.id,
                score=round(score, 6),
                snippet=snippet(row.text, 220),
            )
            for row, score in rows
        ]

    @staticmethod
    def _compose_answer(
        mode: str,
        ranked: list[tuple[Chunk, float]],
        entities: list[EntityRef],
        question: str,
    ) -> str:
        if mode == "global" and entities:
            lines = [
                f"- {entity.name}（{entity.type}，提及 {entity.mentions} 次）：{entity.description}"
                for entity in entities[:12]
            ]
            return "知识库中的核心实体：\n" + "\n".join(lines)

        if ranked:
            query_tokens = set(tokenize(question))
            sentences: list[str] = []
            for row, _ in ranked[:3]:
                candidate = BuiltinEngine._best_sentence(row.text, query_tokens)
                if candidate and candidate not in sentences:
                    sentences.append(candidate)
            if sentences:
                body = "\n".join(f"{index}. {item}" for index, item in enumerate(sentences, 1))
                return f"根据知识库检索到的相关内容（抽取式）：\n{body}"

        if entities:
            names = "、".join(entity.name for entity in entities[:8])
            return f"检索到以下相关实体：{names}。未找到可直接引用的原文片段。"
        return "未在知识库中检索到相关内容。"

    @staticmethod
    def _best_sentence(text: str, query_tokens: set[str]) -> str:
        sentences = [sentence.strip() for sentence in text.replace("\n", "。").split("。") if sentence.strip()]
        if not sentences:
            return ""
        best = max(
            sentences,
            key=lambda sentence: len(query_tokens & set(tokenize(sentence))),
        )
        return best[:220]

    # ------------------------------------------------------------------- graph

    async def graph(self, kb_id: str, *, limit: int, entity: str | None = None) -> GraphData:
        limit = max(1, min(limit, 500))
        if self._age_store is not None:
            return await self._graph_from_age(kb_id, limit=limit, entity=entity)
        return await self._graph_from_sqlite(kb_id, limit=limit, entity=entity)

    async def _graph_from_sqlite(self, kb_id: str, *, limit: int, entity: str | None = None) -> GraphData:
        async with self._session_factory() as session:
            total_nodes = (
                await session.scalar(select(func.count()).select_from(Entity).where(Entity.kb_id == kb_id)) or 0
            )
            total_edges = (
                await session.scalar(select(func.count()).select_from(Relation).where(Relation.kb_id == kb_id)) or 0
            )
            if total_nodes == 0:
                return GraphData([], [], 0, 0, False)

            if entity:
                pattern = f"%{entity.strip()}%"
                matched_ids = list(
                    (
                        await session.scalars(
                            select(Entity.id)
                            .where(
                                Entity.kb_id == kb_id,
                                or_(
                                    Entity.name.ilike(pattern),
                                    Entity.normalized_name.ilike(pattern),
                                ),
                            )
                            .limit(limit)
                        )
                    ).all()
                )
                if not matched_ids:
                    return GraphData([], [], total_nodes, total_edges, False)
                relations = list(
                    (
                        await session.scalars(
                            select(Relation)
                            .where(
                                Relation.kb_id == kb_id,
                                or_(
                                    Relation.source_id.in_(matched_ids),
                                    Relation.target_id.in_(matched_ids),
                                ),
                            )
                            .limit(limit * 4)
                        )
                    ).all()
                )
                node_ids = set(matched_ids)
                for relation in relations:
                    node_ids.add(relation.source_id)
                    node_ids.add(relation.target_id)
                node_ids = set(list(node_ids)[:limit])
                nodes = list((await session.scalars(select(Entity).where(Entity.id.in_(node_ids)))).all())
            else:
                ranked = (
                    await session.execute(
                        select(EntityMention.entity_id)
                        .where(EntityMention.kb_id == kb_id)
                        .group_by(EntityMention.entity_id)
                        .order_by(func.sum(EntityMention.count).desc())
                        .limit(limit)
                    )
                ).all()
                node_ids = {row[0] for row in ranked}
                nodes = list((await session.scalars(select(Entity).where(Entity.id.in_(node_ids)))).all())
                relations = list(
                    (
                        await session.scalars(
                            select(Relation).where(
                                Relation.kb_id == kb_id,
                                Relation.source_id.in_(node_ids),
                                Relation.target_id.in_(node_ids),
                            )
                        )
                    ).all()
                )

            nodes = [node for node in nodes if node.id in node_ids]
            relations = [
                relation for relation in relations if relation.source_id in node_ids and relation.target_id in node_ids
            ]

            degree: Counter[str] = Counter()
            for relation in relations:
                degree[relation.source_id] += 1
                degree[relation.target_id] += 1

            mentions: Counter[str] = Counter()
            if node_ids:
                mention_rows = (
                    await session.execute(
                        select(EntityMention.entity_id, func.sum(EntityMention.count))
                        .where(EntityMention.entity_id.in_(node_ids))
                        .group_by(EntityMention.entity_id)
                    )
                ).all()
                mentions.update({entity_id: int(total or 0) for entity_id, total in mention_rows})

            weights: dict[str, float] = {}
            relation_ids = [relation.id for relation in relations]
            for batch in _batched(relation_ids, 400):
                weight_rows = (
                    await session.execute(
                        select(RelationMention.relation_id, func.sum(RelationMention.count))
                        .where(RelationMention.relation_id.in_(batch))
                        .group_by(RelationMention.relation_id)
                    )
                ).all()
                weights.update({relation_id: float(total or 0) for relation_id, total in weight_rows})

        nodes.sort(key=lambda node: (degree.get(node.id, 0), mentions.get(node.id, 0)), reverse=True)
        return GraphData(
            nodes=[
                GraphNodeData(
                    id=node.id,
                    name=node.name,
                    type=node.type,
                    description=node.description or "",
                    degree=degree.get(node.id, 0),
                    mentions=mentions.get(node.id, 0),
                )
                for node in nodes
            ],
            edges=[
                GraphEdgeData(
                    id=relation.id,
                    source=relation.source_id,
                    target=relation.target_id,
                    weight=weights.get(relation.id, 0.0),
                    description=relation.description or "",
                )
                for relation in relations
            ],
            total_nodes=total_nodes,
            total_edges=total_edges,
            truncated=total_nodes > len(nodes) or total_edges > len(relations),
        )

    async def _graph_from_age(self, kb_id: str, *, limit: int, entity: str | None = None) -> GraphData:
        """从 Apache AGE 读取图谱拓扑，引用次数/边权重从 SQLite 聚合补齐。"""

        assert self._age_store is not None
        async with self._session_factory() as session:
            age_stats = await self._age_store.stats(kb_id)
            total_nodes = age_stats.nodes
            total_edges = age_stats.edges
            if total_nodes == 0:
                sqlite_nodes = (
                    await session.scalar(select(func.count()).select_from(Entity).where(Entity.kb_id == kb_id)) or 0
                )
                if sqlite_nodes > 0:
                    await self._mirror_kb_to_age(kb_id)
                    age_stats = await self._age_store.stats(kb_id)
                    total_nodes, total_edges = age_stats.nodes, age_stats.edges
            if total_nodes == 0:
                return GraphData([], [], 0, 0, False)

            if entity:
                pattern = f"%{entity.strip()}%"
                matched_ids = list(
                    (
                        await session.scalars(
                            select(Entity.id)
                            .where(
                                Entity.kb_id == kb_id,
                                or_(
                                    Entity.name.ilike(pattern),
                                    Entity.normalized_name.ilike(pattern),
                                ),
                            )
                            .limit(limit)
                        )
                    ).all()
                )
                if not matched_ids:
                    return GraphData([], [], total_nodes, total_edges, False)
                incident = await self._age_store.get_edges_incident(kb_id, matched_ids, limit=limit * 4)
                node_ids = set(matched_ids)
                for edge in incident:
                    node_ids.add(edge.source)
                    node_ids.add(edge.target)
                node_ids = set(list(node_ids)[:limit])
                edges = [edge for edge in incident if edge.source in node_ids and edge.target in node_ids]
            else:
                ranked = (
                    await session.execute(
                        select(EntityMention.entity_id)
                        .where(EntityMention.kb_id == kb_id)
                        .group_by(EntityMention.entity_id)
                        .order_by(func.sum(EntityMention.count).desc())
                        .limit(limit)
                    )
                ).all()
                node_ids = {row[0] for row in ranked}
                edges = await self._age_store.get_edges_for_nodes(kb_id, list(node_ids))

            nodes = await self._age_store.get_entities_by_ids(kb_id, list(node_ids))
            nodes = [node for node in nodes if node.id in node_ids]
            edges = [edge for edge in edges if edge.source in node_ids and edge.target in node_ids]

            degree: Counter[str] = Counter()
            for edge in edges:
                degree[edge.source] += 1
                degree[edge.target] += 1

            mentions: Counter[str] = Counter()
            if node_ids:
                mention_rows = (
                    await session.execute(
                        select(EntityMention.entity_id, func.sum(EntityMention.count))
                        .where(EntityMention.entity_id.in_(list(node_ids)))
                        .group_by(EntityMention.entity_id)
                    )
                ).all()
                mentions.update({entity_id: int(total or 0) for entity_id, total in mention_rows})

            weights: dict[str, float] = {}
            for batch in _batched([edge.id for edge in edges], 400):
                weight_rows = (
                    await session.execute(
                        select(RelationMention.relation_id, func.sum(RelationMention.count))
                        .where(RelationMention.relation_id.in_(batch))
                        .group_by(RelationMention.relation_id)
                    )
                ).all()
                weights.update({relation_id: float(total or 0) for relation_id, total in weight_rows})

        nodes.sort(key=lambda node: (degree.get(node.id, 0), mentions.get(node.id, 0)), reverse=True)
        return GraphData(
            nodes=[
                GraphNodeData(
                    id=node.id,
                    name=node.name,
                    type=node.type,
                    description=node.description or "",
                    degree=degree.get(node.id, 0),
                    mentions=mentions.get(node.id, 0),
                )
                for node in nodes
            ],
            edges=[
                GraphEdgeData(
                    id=edge.id,
                    source=edge.source,
                    target=edge.target,
                    weight=weights.get(edge.id, 0.0),
                    description=edge.description or "",
                )
                for edge in edges
            ],
            total_nodes=total_nodes,
            total_edges=total_edges,
            truncated=total_nodes > len(nodes) or total_edges > len(edges),
        )

    # ------------------------------------------------------------------- stats

    async def stats(self, kb_id: str) -> dict[str, object]:
        async with self._session_factory() as session:
            documents = (
                await session.scalar(select(func.count()).select_from(Document).where(Document.kb_id == kb_id)) or 0
            )
            chunks = await session.scalar(select(func.count()).select_from(Chunk).where(Chunk.kb_id == kb_id)) or 0
            entities = await session.scalar(select(func.count()).select_from(Entity).where(Entity.kb_id == kb_id)) or 0
            relations = (
                await session.scalar(select(func.count()).select_from(Relation).where(Relation.kb_id == kb_id)) or 0
            )
            updated_at = await session.scalar(select(func.max(Document.updated_at)).where(Document.kb_id == kb_id))
        return {
            "documents": documents,
            "chunks": chunks,
            "entities": entities,
            "relations": relations,
            "updated_at": updated_at,
        }
