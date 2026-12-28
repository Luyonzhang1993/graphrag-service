# Apache AGE 图数据库接入

本项目使用 **PostgreSQL + Apache AGE** 作为 GraphRAG 的图数据库。AGE 在 PostgreSQL 上提供 `ag_catalog.cypher(graph, $$ ... $$)` 函数，可以直接用 Cypher 读写图，同时保留 PostgreSQL 的事务、备份、监控和 SQL 生态。

## 1. 版本选择与注意事项

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Apache AGE | **1.7.0** | LightRAG 的 `PGGraphStorage` 验证可用的最高版本 |
| PostgreSQL | 17.x | 官方镜像 `apache/age:release_PG17_1.7.0` |
| 镜像 | `apache/age:release_PG17_1.7.0` | amd64 / arm64 均有 |

> **不要升级到 AGE 1.8.0**：LightRAG 明确拒绝 AGE >= 1.8.0，因为 `id()` 开始返回 `graphid`，会破坏 `get_knowledge_graph`，并可能触发 PostgreSQL 后端崩溃（[apache/age#2500](https://github.com/apache/age/issues/2500)）。当前镜像已固定为 1.7.0。

另一个需要提前知道的点：**LightRAG 的 `PGGraphStorage`（AGE 适配）已被标记为 deprecated，未来版本会移除**，官方新推荐 `PGTableGraphStorage`（纯 PostgreSQL 表，不依赖扩展）。所以 AGE 适合“需要 Cypher/图查询、愿意自己维护图存储”的路线；如果后续完全交给 LightRAG 管理图，建议再对比一次 `PGTableGraphStorage`。本项目的 `AgeGraphStore` 是框架无关的，不绑定 LightRAG。

## 2. 启动容器

仓库根目录提供了 [docker-compose.age.yml](../docker-compose.age.yml)：

```bash
cd /path/to/rag
docker compose -f docker-compose.age.yml up -d
```

等价的手动命令：

```bash
docker run -d \
  --name graphrag-age \
  --restart unless-stopped \
  -e POSTGRES_USER=rag \
  -e POSTGRES_PASSWORD=rag_password \
  -e POSTGRES_DB=rag \
  -p 5433:5432 \
  -v graphrag_age_data:/var/lib/postgresql/data \
  apache/age:release_PG17_1.7.0
```

| 项 | 值 |
| --- | --- |
| 容器名 | `graphrag-age` |
| 宿主端口 | `5433`（避开本机可能占用的 5432） |
| 数据库 | `rag` |
| 用户 / 密码 | `rag` / `rag_password`（仅本地开发） |
| 数据卷 | `graphrag_age_data` |
| 图名 | `rag_graph` |

首次创建数据卷时，[init.sql](../docker/age/init.sql) 会自动执行 `CREATE EXTENSION age` 并创建 `rag_graph`。如果数据卷已经存在，初始化脚本不会重复执行，但应用启动时会自动补建扩展/图，也可以手动执行下面的 SQL。

## 3. 验证

```bash
docker ps --filter name=graphrag-age
docker exec graphrag-age psql -U rag -d rag -tAc \
  "SELECT extversion FROM pg_extension WHERE extname='age'"
# 1.7.0

curl -s http://127.0.0.1:8000/api/v1/graph-store/health
```

手动执行 Cypher：

```bash
docker exec -it graphrag-age psql -U rag -d rag
```

```sql
LOAD 'age';
SET search_path = ag_catalog, "$user", public;
SELECT * FROM cypher('rag_graph', $$
  MATCH (n:Entity)
  RETURN n
  LIMIT 5
$$) AS (n agtype);
```

## 4. 服务配置

`.env`（参考 `.env.example`）：

```dotenv
RAG_AGE_DSN=postgresql://rag:rag_password@127.0.0.1:5433/rag
RAG_AGE_GRAPH=rag_graph
RAG_AGE_POOL_MIN_SIZE=1
RAG_AGE_POOL_MAX_SIZE=5
RAG_AGE_CONNECT_TIMEOUT=10
```

留空 `RAG_AGE_DSN` 表示不启用 AGE，服务仍可用 SQLite 的 builtin 图存储。

启动后：

- `GET /readyz`：数据库、引擎、AGE 都健康才返回 ready；
- `GET /api/v1/graph-store/health`：返回 AGE 版本、PostgreSQL 版本、当前 graph；
- `GET /api/v1/graph-store/stats?kb_id=...`：返回该知识库在 AGE 中的节点/边数量。

若配置了 `RAG_AGE_DSN` 但 AGE 不可用，应用会**启动失败**（fail fast），而不是静默降级。这样部署时能尽早发现配置/网络问题。

## 5. 代码用法

`app/graph/age.py` 提供 `AgeGraphStore`，使用 `psycopg` 异步连接池：

```python
from app.config import Settings
from app.graph.age import AgeGraphStore

settings = Settings()
store = AgeGraphStore.from_settings(settings)   # 未配置 DSN 时返回 None
assert store is not None

await store.startup()                          # 建池、CREATE EXTENSION、确保 graph 存在
try:
    await store.upsert_entity(
        kb_id="kb_1",
        entity_id="e1",
        name="张伟",
        type="person",
        description="研究员",
        metadata={"source": "handbook.pdf"},
    )
    await store.upsert_entity(
        kb_id="kb_1",
        entity_id="e2",
        name="清华大学",
        type="organization",
    )
    await store.upsert_relation(
        kb_id="kb_1",
        relation_id="r1",
        source_id="e1",
        target_id="e2",
        weight=2.0,
        description="就职于",
    )

    nodes, edges = await store.get_subgraph("kb_1", entity="张伟")
    print([n.name for n in nodes], len(edges))
    print(await store.stats("kb_1"))
finally:
    await store.close()
```

FastAPI 生命周期已经自动处理 `startup` / `close`，业务代码通过 `request.app.state.age_graph` 取实例。

### 方法一览

| 方法 | 说明 |
| --- | --- |
| `health()` | 版本、数据库、graph 是否存在 |
| `stats(kb_id=None)` | 节点/边数量 |
| `upsert_entity(...)` | `MERGE` 顶点，按 `(id, kb_id)` 去重 |
| `upsert_relation(...)` | `MERGE` 边，要求两端实体已存在 |
| `get_entities(kb_id, limit, name_contains)` | 查询实体 |
| `get_relations(kb_id, limit)` | 查询关系 |
| `get_subgraph(kb_id, limit, entity)` | 基础子图，支持实体名过滤并带一度邻居 |
| `delete_entity(kb_id, entity_id)` | 删除顶点及其边 |
| `delete_relation(kb_id, relation_id)` | 删除边 |
| `delete_kb(kb_id)` | 删除知识库全部图数据 |
| `drop_graph()` | 删除整个 graph（运维/测试用） |

## 6. 数据模型

```cypher
(:Entity {
  id: "e1",              // 业务实体 ID
  kb_id: "kb_...",       // 知识库隔离
  name: "张伟",
  type: "person",
  description: "...",
  metadata: "{\"source\":\"handbook.pdf\"}",  // JSON 字符串
  updated_at: "2026-12-14T..."
})

(:Entity)-[:RELATED_TO {
  id: "r1",
  kb_id: "kb_...",
  weight: 2.0,
  description: "就职于",
  metadata: "{}",
  updated_at: "..."
}]->(:Entity)
```

- 每个知识库用 `kb_id` 属性隔离，查询必须带 `kb_id`；
- `metadata` 统一存 JSON 字符串，避免 agtype 嵌套类型的兼容问题；
- 当前只建 `Entity` / `RELATED_TO`，后续可扩展 `Chunk`、`Document`、`MENTIONED_IN` 等标签。

## 7. 运维

```bash
# 查看容器日志
docker logs -f graphrag-age

# 备份（AGE 数据在普通 PostgreSQL 表里，pg_dump 可覆盖）
docker exec graphrag-age pg_dump -U rag rag > backup.sql

# 停止但保留数据
docker compose -f docker-compose.age.yml down

# 停止并删除数据（危险）
docker compose -f docker-compose.age.yml down -v
```

重置图（保留数据库和其他表）：

```sql
LOAD 'age';
SET search_path = ag_catalog, "$user", public;
SELECT drop_graph('rag_graph', true);
SELECT create_graph('rag_graph');
```

## 8. 与 LightRAG 的关系

- LightRAG 的 `PGGraphStorage` 可以直接使用本 AGE 实例，配置 `LIGHTRAG_GRAPH_STORAGE=PGGraphStorage` 以及 `POSTGRES_*`（host/port/user/password/database）。
- **不要和本项目共用同一个 graph 名**：LightRAG 会按 workspace 创建自己的 label，与本项目的 `Entity`/`RELATED_TO` 模型不同。建议给 LightRAG 单独建 graph（例如 `lightrag_graph`）。
- 再次强调：`PGGraphStorage` 已 deprecated；如果后续不想维护 AGE 适配，可以切到 `PGTableGraphStorage`，它不需要 AGE，但也就没有原生 Cypher。

## 9. 当前边界

- `builtin` 演示引擎的图谱仍存在 SQLite 的 `entities/relations` 表，`/knowledge-bases/{kb_id}/graph` 还没有改读 AGE；
- 本次完成的是：**AGE 容器 + 通用图存储客户端 + 服务启动/就绪检查 + 健康/统计接口 + 集成测试**；
- 下一步接入 LightRAG（或自定义引擎）时，让引擎的图写入走 `AgeGraphStore`，或直接使用 LightRAG 的 `PGGraphStorage`。

