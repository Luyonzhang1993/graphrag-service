# LlamaIndex 引擎接入

## 当前状态

项目已新增名为 `llamaindex` 的 RAG 引擎，当前 `.env` 将默认引擎设置为它：

```dotenv
RAG_DEFAULT_ENGINE=llamaindex
```

实现基于 **llama-index-core 0.14.x**，核心类是
[`app/rag/llamaindex/engine.py`](../app/rag/llamaindex/engine.py)。

## 组件

| 组件 | 实现 |
| --- | --- |
| 向量索引 | `llama_index.core.VectorStoreIndex` |
| 向量存储 | `PGVectorStore`（pgvector；按知识库建表 `data_rag_{kb_id}`）；未配置 `RAG_PGVECTOR_DSN` 时回退 `SimpleVectorStore`（本地 JSON） |
| 嵌入模型 | 项目已有 `DashScopeEmbeddingClient`，通过 `DashScopeLlamaEmbedding` 适配为 LlamaIndex `BaseEmbedding` |
| 嵌入模型名 | `qwen3.7-text-embedding-flash`（1024 维） |
| 向量索引位置 | pgvector 数据库 `rag_vectors` 中的 `data_rag_{kb_id}` 表（回退时为 `data/llamaindex/{kb_id}/`） |
| 图谱/实体 | SQLite `Chunk` / `Entity` / `Relation` / `Mention` 表 + 镜像到 Apache AGE（`rag_graph`） |
| 答案生成 | 抽取式（当前未调用 LLM） |

## 数据流

```text
文档
  └─ IngestService 解析文本
       └─ LlamaIndexEngine.ingest
            ├─ BuiltinEngine.ingest
            │    ├─ 分块写入 SQLite
            │    ├─ jieba 实体/关系写入 SQLite
            │    └─ 实体/关系镜像到 Apache AGE
            └─ 用同一批分块构建 LlamaIndex TextNode
                 └─ DashScopeEmbedding 生成向量
                      └─ 写入 pgvector 表 data_rag_{kb_id}（未配置时写 data/llamaindex/{kb_id}/）
```

同一文档重新入库时，会先删除该文档旧的向量节点，再写入新节点，避免重复。

## 查询模式

| 模式 | 实现 |
| --- | --- |
| `naive` | LlamaIndex 向量召回 |
| `hybrid` | LlamaIndex 向量召回 + builtin 图实体召回，RRF 融合 |
| `local` | builtin 图实体/关系召回 |
| `global` | builtin 核心实体召回 |

向量检索结果会用节点 metadata 中的 `chunk_id` 映射回 SQLite `Chunk`，因此引用、原文片段和图谱仍走现有 API。

**降级策略**：向量索引不存在、索引为空或查询嵌入失败时，`naive`/`hybrid` 自动回退到 builtin BM25；响应中的：

```json
{"metadata": {"retrieval": "bm25-fallback"}}
```

表示发生了回退。正常 LlamaIndex 向量检索为 `retrieval=llamaindex`，`local`/`global` 为 `retrieval=builtin-graph`。

## 删除行为

- 删除文档：删除 SQLite 中该文档的分块/实体/关系，按 `ref_doc_id` 从 pgvector 删除该文档向量，并清理 AGE 中失去引用的实体/关系；
- 删除知识库：清理 SQLite 数据，`DROP TABLE data_rag_{kb_id}`（回退模式删除 `data/llamaindex/{kb_id}/`），并删除 AGE 中该知识库的全部节点/边。

## 配置

```dotenv
RAG_DEFAULT_ENGINE=llamaindex
RAG_DASHSCOPE_API_KEY=sk-****
RAG_EMBEDDING_MODEL=qwen3.7-text-embedding-flash
RAG_EMBEDDING_BASE_URL=https://cn-beijing.maas.qianwenaiapi.com/api/v1
RAG_EMBEDDING_DIM=1024
RAG_PGVECTOR_DSN=postgresql://rag:rag_password@127.0.0.1:5434/rag_vectors
```

本地启动 pgvector：`docker compose -f docker-compose.pgvector.yml up -d`。`RAG_PGVECTOR_DSN` 为空时回退本地 `SimpleVectorStore`。当前 `.env` 已配置这些参数，API Key 只在后端读取。

也可以显式指定某次创建的知识库使用其他引擎：

```bash
curl -X POST http://127.0.0.1:8000/api/v1/knowledge-bases \
  -H 'Content-Type: application/json' \
  -d '{"name":"llama-kb","engine":"llamaindex"}'
```

`GET /api/v1/engines` 会列出 `builtin` 和 `llamaindex`。

## 验证

```bash
# 单元测试（使用离线 FakeEmbedding，不访问外部 API）
pytest -q tests/test_llamaindex_engine.py

# 真实嵌入 + 真实 API 的快速检查
python -m scripts.check_embedding
```

真实 API 的临时知识库测试步骤：

1. 创建 `engine=llamaindex` 的知识库；
2. 上传/粘贴文本并等待入库完成；
3. 调用 `naive` / `hybrid` 查询，检查 `engine=llamaindex`、`metadata.retrieval=llamaindex` 且有引用；
4. 调用图谱/统计接口；
5. 检查 pgvector 中有 `data_rag_{kb_id}` 表且向量维度为 1024：
   `docker exec graphrag-pgvector psql -U rag -d rag_vectors -c 'select count(*), vector_dims(embedding) from data_rag_<kb_id>;'`
6. 删除知识库，确认表已被删除（回退模式下确认 `data/llamaindex/{kb_id}/` 被清理）。

## 当前限制与后续

- **向量检索用 pgvector**：配置 `RAG_PGVECTOR_DSN` 后使用 `PGVectorStore`（按知识库建表，默认未建 HNSW 索引）；未配置时回退 `SimpleVectorStore`（本地 JSON，适合小规模）。
- **未使用 LlamaIndex PropertyGraphIndex**：图谱关系仍由 builtin 的 jieba 关键词规则抽取并写 SQLite，同时镜像到 Apache AGE；没有使用 LLM 抽取。
- **没有 LLM 答案生成**：当前仍是抽取式回答；后续可以接入 DashScope/Qwen LLM 做生成式 RAG。
- **已有知识库不自动切换**：现有 `GraphRAG 知识库` 的 `engine` 字段仍为 `builtin`；需要迁移时可以对它重新入库，或新建一个 `llamaindex` 知识库。
- **更换嵌入模型/分块参数后需要重建向量索引**：嵌入维度或分块变化时，旧向量数据不兼容（pgvector 表需删除重建）。

