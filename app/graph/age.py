from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app.config import Settings

logger = logging.getLogger(__name__)

_GRAPH_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MAX_LIMIT = 5000


def _batched(items: list[Any], size: int = 500) -> list[list[Any]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


class AgeGraphError(RuntimeError):
    """Apache AGE 连接或查询失败。"""


@dataclass(slots=True)
class AgeNode:
    id: str
    name: str
    type: str = "concept"
    description: str = ""
    degree: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AgeEdge:
    id: str
    source: str
    target: str
    weight: float = 1.0
    description: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AgeGraphStats:
    nodes: int
    edges: int


class AgeGraphStore:
    """基于 Apache AGE 的通用实体关系图存储。

    数据模型：
    - 顶点 ``(:Entity {id, kb_id, name, type, description, metadata, updated_at})``
    - 边 ``(:Entity)-[:RELATED_TO {id, kb_id, weight, description, metadata}]->(:Entity)``

    每个知识库通过 ``kb_id`` 属性隔离；同一 PostgreSQL 实例可承载多个 graph。
    """

    def __init__(
        self,
        dsn: str,
        graph_name: str = "rag_graph",
        *,
        min_size: int = 1,
        max_size: int = 5,
        connect_timeout: float = 10.0,
    ) -> None:
        if not _GRAPH_NAME_RE.fullmatch(graph_name):
            raise ValueError("AGE 图名只能包含字母、数字、下划线，且不能以数字开头")
        if not dsn:
            raise ValueError("AGE DSN 不能为空")

        self._dsn = dsn
        self.graph_name = graph_name
        self._min_size = max(1, min_size)
        self._max_size = max(self._min_size, max_size)
        self._connect_timeout = max(1.0, connect_timeout)
        self._pool: AsyncConnectionPool | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> AgeGraphStore | None:
        if not settings.age_dsn:
            return None
        return cls(
            settings.age_dsn,
            settings.age_graph,
            min_size=settings.age_pool_min_size,
            max_size=settings.age_pool_max_size,
            connect_timeout=settings.age_connect_timeout,
        )

    @property
    def configured(self) -> bool:
        return self._pool is not None

    async def startup(self) -> None:
        if self._pool is not None:
            return

        pool = AsyncConnectionPool(
            self._dsn,
            min_size=self._min_size,
            max_size=self._max_size,
            open=False,
            kwargs={"connect_timeout": int(self._connect_timeout)},
        )
        try:
            await pool.open(wait=True, timeout=self._connect_timeout)
            async with pool.connection() as connection:
                await self._ensure_extension(connection)
                await self._prepare_session(connection)
                await self._ensure_graph(connection)
        except Exception as exc:  # noqa: BLE001
            await pool.close()
            logger.error("Apache AGE 初始化失败: %s", exc)
            raise AgeGraphError("无法连接 Apache AGE，请检查 RAG_AGE_DSN、容器状态与 age 扩展权限") from exc

        self._pool = pool
        logger.info("Apache AGE 已连接: graph=%s", self.graph_name)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    @asynccontextmanager
    async def _connection(self) -> AsyncIterator[AsyncConnection]:
        if self._pool is None:
            raise AgeGraphError("AGE 连接池尚未初始化")
        async with self._pool.connection() as connection:
            await self._prepare_session(connection)
            yield connection

    @staticmethod
    async def _prepare_session(connection: AsyncConnection) -> None:
        await connection.execute("LOAD 'age'")
        await connection.execute('SET search_path = ag_catalog, "$user", public')

    @staticmethod
    async def _ensure_extension(connection: AsyncConnection) -> None:
        try:
            await connection.execute("CREATE EXTENSION IF NOT EXISTS age")
        except Exception:  # noqa: BLE001 - 非超级用户但扩展已安装时继续
            await connection.rollback()
            cursor = await connection.execute("SELECT 1 FROM pg_extension WHERE extname = 'age'")
            if await cursor.fetchone() is None:
                raise AgeGraphError("age 扩展未安装，且当前用户无权创建") from None

    async def _ensure_graph(self, connection: AsyncConnection) -> None:
        cursor = await connection.execute(
            "SELECT 1 FROM ag_catalog.ag_graph WHERE name = %s",
            (self.graph_name,),
        )
        if await cursor.fetchone() is None:
            # graph_name 已通过正则校验，不能包含 SQL 注入字符
            await connection.execute(f"SELECT ag_catalog.create_graph('{self.graph_name}')")

    async def _cypher(
        self,
        connection: AsyncConnection,
        body: str,
        params: dict[str, Any] | None,
        columns: str,
    ) -> list[tuple[Any, ...]]:
        sql = f"SELECT * FROM ag_catalog.cypher('{self.graph_name}', $cypher${body}$cypher$, %s::agtype) AS ({columns})"
        payload = json.dumps(params or {}, ensure_ascii=False)
        cursor = await connection.execute(sql, (payload,))
        return list(await cursor.fetchall())

    @staticmethod
    def _decode(value: Any) -> Any:
        """把 AGE 返回的 agtype 文本转成 Python 对象。"""

        if not isinstance(value, str):
            return value
        text = value
        for suffix in ("::vertex", "::edge", "::path"):
            if text.endswith(suffix):
                text = text[: -len(suffix)]
                break
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return value

    @classmethod
    def _node(cls, value: Any) -> AgeNode:
        data = cls._decode(value)
        if not isinstance(data, dict):
            raise AgeGraphError(f"无法解析 AGE 顶点: {value!r}")
        properties = data.get("properties") or {}
        metadata = properties.get("metadata")
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except json.JSONDecodeError:
                metadata = {}
        if not isinstance(metadata, dict):
            metadata = {}
        return AgeNode(
            id=str(properties.get("id", "")),
            name=str(properties.get("name", "")),
            type=str(properties.get("type", "concept")),
            description=str(properties.get("description", "")),
            metadata=metadata,
        )

    @classmethod
    def _edge(cls, source_value: Any, edge_value: Any, target_value: Any) -> AgeEdge:
        source = cls._node(source_value)
        target = cls._node(target_value)
        data = cls._decode(edge_value)
        if not isinstance(data, dict):
            raise AgeGraphError(f"无法解析 AGE 边: {edge_value!r}")
        properties = data.get("properties") or {}
        metadata = properties.get("metadata")
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except json.JSONDecodeError:
                metadata = {}
        if not isinstance(metadata, dict):
            metadata = {}
        return AgeEdge(
            id=str(properties.get("id", "")),
            source=source.id,
            target=target.id,
            weight=float(properties.get("weight") or 1.0),
            description=str(properties.get("description", "")),
            metadata=metadata,
        )

    @staticmethod
    def _clamp_limit(limit: int) -> int:
        return max(1, min(int(limit), _MAX_LIMIT))

    @staticmethod
    def _dump_metadata(metadata: dict[str, Any] | None) -> str:
        return json.dumps(metadata or {}, ensure_ascii=False)

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    async def health(self) -> dict[str, Any]:
        async with self._connection() as connection:
            cursor = await connection.execute("SELECT current_database(), version()")
            database, version = await cursor.fetchone()

            cursor = await connection.execute("SELECT extversion FROM pg_extension WHERE extname = 'age'")
            age_row = await cursor.fetchone()

            cursor = await connection.execute(
                "SELECT 1 FROM ag_catalog.ag_graph WHERE name = %s",
                (self.graph_name,),
            )
            graph_exists = await cursor.fetchone() is not None

        version_parts = (version or "").split()
        return {
            "status": "ok" if graph_exists else "degraded",
            "backend": "apache-age",
            "graph": self.graph_name,
            "database": database,
            "age_version": age_row[0] if age_row else None,
            "postgres_version": version_parts[1] if len(version_parts) > 1 else None,
        }

    async def stats(self, kb_id: str | None = None) -> AgeGraphStats:
        params: dict[str, Any] = {}
        if kb_id:
            params["kb_id"] = kb_id
            node_match = "MATCH (n:Entity {kb_id: $kb_id})"
            edge_match = "MATCH (a:Entity {kb_id: $kb_id})-[r:RELATED_TO]->(b:Entity {kb_id: $kb_id})"
        else:
            node_match = "MATCH (n:Entity)"
            edge_match = "MATCH ()-[r:RELATED_TO]->()"

        async with self._connection() as connection:
            nodes = await self._count(connection, f"{node_match} RETURN count(n)", params)
            edges = await self._count(connection, f"{edge_match} RETURN count(r)", params)
        return AgeGraphStats(nodes=nodes, edges=edges)

    async def _count(
        self,
        connection: AsyncConnection,
        body: str,
        params: dict[str, Any],
    ) -> int:
        rows = await self._cypher(connection, body, params, "total agtype")
        if not rows:
            return 0
        try:
            return int(self._decode(rows[0][0]))
        except (TypeError, ValueError):
            return 0

    async def upsert_entity(
        self,
        *,
        kb_id: str,
        entity_id: str,
        name: str,
        type: str = "concept",
        description: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AgeNode:
        params = {
            "id": entity_id,
            "kb_id": kb_id,
            "name": name,
            "type": type,
            "description": description,
            "metadata": self._dump_metadata(metadata),
            "updated_at": self._now(),
        }
        body = """
            MERGE (n:Entity {id: $id, kb_id: $kb_id})
            SET n.name = $name, n.type = $type, n.description = $description,
                n.metadata = $metadata, n.updated_at = $updated_at
            RETURN n
        """
        async with self._connection() as connection:
            rows = await self._cypher(connection, body, params, "n agtype")
        if not rows:
            raise AgeGraphError("写入 AGE 顶点失败")
        return self._node(rows[0][0])

    async def upsert_relation(
        self,
        *,
        kb_id: str,
        relation_id: str,
        source_id: str,
        target_id: str,
        weight: float = 1.0,
        description: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> AgeEdge | None:
        params = {
            "id": relation_id,
            "kb_id": kb_id,
            "source_id": source_id,
            "target_id": target_id,
            "weight": float(weight),
            "description": description,
            "metadata": self._dump_metadata(metadata),
            "updated_at": self._now(),
        }
        body = """
            MATCH (a:Entity {id: $source_id, kb_id: $kb_id}),
                  (b:Entity {id: $target_id, kb_id: $kb_id})
            MERGE (a)-[r:RELATED_TO {id: $id}]->(b)
            SET r.kb_id = $kb_id, r.weight = $weight, r.description = $description,
                r.metadata = $metadata, r.updated_at = $updated_at
            RETURN r
        """
        async with self._connection() as connection:
            rows = await self._cypher(connection, body, params, "r agtype")
        if not rows:
            return None
        data = self._decode(rows[0][0])
        properties = data.get("properties", {}) if isinstance(data, dict) else {}
        metadata_value = properties.get("metadata")
        if isinstance(metadata_value, str):
            try:
                metadata_value = json.loads(metadata_value)
            except json.JSONDecodeError:
                metadata_value = {}
        return AgeEdge(
            id=str(properties.get("id", relation_id)),
            source=source_id,
            target=target_id,
            weight=float(properties.get("weight") or weight),
            description=str(properties.get("description", description)),
            metadata=metadata_value if isinstance(metadata_value, dict) else {},
        )

    async def sync_graph(
        self,
        kb_id: str,
        *,
        nodes: list[dict[str, Any]],
        edges: list[dict[str, Any]],
    ) -> int:
        """批量镜像实体/关系，供引擎在入库后调用；同一条连接内完成。"""

        async with self._connection() as connection:
            for node in nodes:
                params = {
                    "id": str(node["id"]),
                    "kb_id": kb_id,
                    "name": str(node.get("name", "")),
                    "type": str(node.get("type", "concept")),
                    "description": str(node.get("description", "")),
                    "metadata": self._dump_metadata(node.get("metadata")),
                    "updated_at": self._now(),
                }
                body = """
                    MERGE (n:Entity {id: $id, kb_id: $kb_id})
                    SET n.name = $name, n.type = $type, n.description = $description,
                        n.metadata = $metadata, n.updated_at = $updated_at
                    RETURN n
                """
                await self._cypher(connection, body, params, "n agtype")

            for edge in edges:
                params = {
                    "id": str(edge["id"]),
                    "kb_id": kb_id,
                    "source_id": str(edge["source_id"]),
                    "target_id": str(edge["target_id"]),
                    "weight": float(edge.get("weight") or 1.0),
                    "description": str(edge.get("description", "")),
                    "metadata": self._dump_metadata(edge.get("metadata")),
                    "updated_at": self._now(),
                }
                body = """
                    MATCH (a:Entity {id: $source_id, kb_id: $kb_id}),
                          (b:Entity {id: $target_id, kb_id: $kb_id})
                    MERGE (a)-[r:RELATED_TO {id: $id}]->(b)
                    SET r.kb_id = $kb_id, r.weight = $weight, r.description = $description,
                        r.metadata = $metadata, r.updated_at = $updated_at
                    RETURN r
                """
                await self._cypher(connection, body, params, "r agtype")

        return len(nodes) + len(edges)

    async def get_entities(
        self,
        kb_id: str | None = None,
        *,
        limit: int = 100,
        name_contains: str | None = None,
    ) -> list[AgeNode]:
        params: dict[str, Any] = {}
        body = "MATCH (n:Entity"
        if kb_id:
            body += " {kb_id: $kb_id}"
            params["kb_id"] = kb_id
        body += ")"
        if name_contains:
            body += " WHERE n.name CONTAINS $name"
            params["name"] = name_contains
        body += f" RETURN n LIMIT {self._clamp_limit(limit)}"

        async with self._connection() as connection:
            rows = await self._cypher(connection, body, params, "n agtype")
        nodes = [self._node(row[0]) for row in rows]
        nodes.sort(key=lambda node: node.name)
        return nodes

    async def get_relations(
        self,
        kb_id: str | None = None,
        *,
        limit: int = 200,
    ) -> list[AgeEdge]:
        params: dict[str, Any] = {}
        if kb_id:
            params["kb_id"] = kb_id
            body = "MATCH (a:Entity {kb_id: $kb_id})-[r:RELATED_TO]->(b:Entity {kb_id: $kb_id})"
        else:
            body = "MATCH (a:Entity)-[r:RELATED_TO]->(b:Entity)"
        body += f" RETURN a, r, b LIMIT {self._clamp_limit(limit)}"

        async with self._connection() as connection:
            rows = await self._cypher(
                connection,
                body,
                params,
                "a agtype, r agtype, b agtype",
            )
        return [self._edge(row[0], row[1], row[2]) for row in rows]

    async def get_entities_by_ids(self, kb_id: str, ids: list[str]) -> list[AgeNode]:
        ids = list(dict.fromkeys(ids))
        if not ids:
            return []
        nodes: list[AgeNode] = []
        async with self._connection() as connection:
            for batch in _batched(ids):
                body = "MATCH (n:Entity) WHERE n.kb_id = $kb_id AND n.id IN $ids RETURN n"
                rows = await self._cypher(
                    connection,
                    body,
                    {"kb_id": kb_id, "ids": batch},
                    "n agtype",
                )
                nodes.extend(self._node(row[0]) for row in rows)
        return nodes

    async def get_edges_for_nodes(self, kb_id: str, node_ids: list[str]) -> list[AgeEdge]:
        ids = list(dict.fromkeys(node_ids))
        if not ids:
            return []
        edges: list[AgeEdge] = []
        async with self._connection() as connection:
            for batch in _batched(ids):
                body = (
                    "MATCH (a:Entity)-[r:RELATED_TO]->(b:Entity) "
                    "WHERE r.kb_id = $kb_id AND a.id IN $ids AND b.id IN $ids "
                    "RETURN a, r, b"
                )
                rows = await self._cypher(
                    connection,
                    body,
                    {"kb_id": kb_id, "ids": batch},
                    "a agtype, r agtype, b agtype",
                )
                edges.extend(self._edge(row[0], row[1], row[2]) for row in rows)
        return edges

    async def get_edges_incident(
        self,
        kb_id: str,
        node_ids: list[str],
        *,
        limit: int = 200,
    ) -> list[AgeEdge]:
        ids = list(dict.fromkeys(node_ids))
        if not ids:
            return []
        body = (
            "MATCH (a:Entity)-[r:RELATED_TO]->(b:Entity) "
            "WHERE r.kb_id = $kb_id AND (a.id IN $ids OR b.id IN $ids) "
            "RETURN a, r, b LIMIT " + str(self._clamp_limit(limit))
        )
        async with self._connection() as connection:
            rows = await self._cypher(
                connection,
                body,
                {"kb_id": kb_id, "ids": ids},
                "a agtype, r agtype, b agtype",
            )
        return [self._edge(row[0], row[1], row[2]) for row in rows]

    async def get_subgraph(
        self,
        kb_id: str,
        *,
        limit: int = 100,
        entity: str | None = None,
    ) -> tuple[list[AgeNode], list[AgeEdge]]:
        """返回一个基础子图；指定 entity 时包含该实体的直接邻居。"""

        limit = self._clamp_limit(limit)
        edges = await self.get_relations(kb_id, limit=max(limit * 4, 200))

        if entity:
            seeds = await self.get_entities(kb_id, limit=limit, name_contains=entity)
            seed_ids = {node.id for node in seeds}
            edges = [edge for edge in edges if edge.source in seed_ids or edge.target in seed_ids]
            node_ids = set(seed_ids)
            for edge in edges:
                node_ids.add(edge.source)
                node_ids.add(edge.target)
            candidates = await self.get_entities(kb_id, limit=limit * 3)
            nodes = [node for node in candidates if node.id in node_ids][:limit]
        else:
            nodes = await self.get_entities(kb_id, limit=limit)
            node_ids = {node.id for node in nodes}
            edges = [edge for edge in edges if edge.source in node_ids and edge.target in node_ids]

        node_ids = {node.id for node in nodes}
        edges = [edge for edge in edges if edge.source in node_ids and edge.target in node_ids]
        degree: dict[str, int] = {}
        for edge in edges:
            degree[edge.source] = degree.get(edge.source, 0) + 1
            degree[edge.target] = degree.get(edge.target, 0) + 1
        for node in nodes:
            node.degree = degree.get(node.id, 0)
        return nodes, edges

    async def delete_entity(self, kb_id: str, entity_id: str) -> int:
        body = "MATCH (n:Entity {id: $id, kb_id: $kb_id}) DETACH DELETE n RETURN 1"
        async with self._connection() as connection:
            rows = await self._cypher(
                connection,
                body,
                {"id": entity_id, "kb_id": kb_id},
                "ok agtype",
            )
        return len(rows)

    async def delete_relation(self, kb_id: str, relation_id: str) -> int:
        body = "MATCH ()-[r:RELATED_TO {id: $id, kb_id: $kb_id}]->() DELETE r RETURN 1"
        async with self._connection() as connection:
            rows = await self._cypher(
                connection,
                body,
                {"id": relation_id, "kb_id": kb_id},
                "ok agtype",
            )
        return len(rows)

    async def delete_kb(self, kb_id: str) -> int:
        body = "MATCH (n:Entity {kb_id: $kb_id}) DETACH DELETE n RETURN 1"
        async with self._connection() as connection:
            rows = await self._cypher(
                connection,
                body,
                {"kb_id": kb_id},
                "ok agtype",
            )
        return len(rows)

    async def clear_all(self) -> int:
        body = "MATCH (n:Entity) DETACH DELETE n RETURN 1"
        async with self._connection() as connection:
            rows = await self._cypher(connection, body, {}, "ok agtype")
        return len(rows)

    async def drop_graph(self) -> None:
        async with self._connection() as connection:
            await connection.execute(f"SELECT ag_catalog.drop_graph('{self.graph_name}', true)")
