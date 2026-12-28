# FileZ知识引擎

> 说明：本项目为实际生产项目的脱敏版本，用于作品集展示与技术交流。

面向 GraphRAG 的文档导入与知识库服务。服务端使用 **Python + FastAPI + Uvicorn**，通过 REST API 完成知识库创建、文档上传/文本导入、异步入库、图谱浏览和检索问答；RAG 引擎通过统一适配层接入，当前已提供 `builtin` 和 `llamaindex` 两种引擎，后续可继续接入 LightRAG、Microsoft GraphRAG、Neo4j GraphRAG 等框架。向量存储使用 **PostgreSQL + pgvector**（未配置时回退本地 `SimpleVectorStore`），图数据库使用 **PostgreSQL + Apache AGE**，原始文档使用 **MinIO 对象存储**。仓库同时包含一个 **React + Vite** 客户端（`frontend/`）。

> `builtin` 是**联调用的参考实现**（jieba 实体共现图 + BM25），不依赖 LLM；`llamaindex` 使用 LlamaIndex `VectorStoreIndex` + DashScope 嵌入 + pgvector 做向量检索。两者的分块/实体/关系仍以 SQLite 为事实源，并把实体/关系镜像到 Apache AGE 供图 API 读取。目前都还没有接入 LLM 生成；全局检索仍是启发式实体召回，不是社区摘要。生产框架选型见 [docs/rag-framework-selection.md](docs/rag-framework-selection.md)，LlamaIndex 接入细节见 [docs/llamaindex.md](docs/llamaindex.md)。

## 已实现能力

- 知识库 CRUD、按知识库隔离数据
- 文档导入：multipart 文件（`.txt/.md/.json/.csv/.pdf/.docx`）与纯文本 JSON 两种方式
- 异步入库：解析 → 分块 → 实体/关系抽取 → 索引，任务状态可轮询
- SHA-256 内容去重、失败原因回写、失败/完成文档可重新处理
- 四种查询模式：`naive` / `local` / `global` / `hybrid`，支持 SSE 流式返回
- 知识图谱查询：节点、边、度数、提及次数，支持按实体名过滤子图
- Apache AGE 图存储：异步连接池、实体/关系 CRUD、子图查询、健康检查、统计
- MinIO 对象存储：文档上传/下载/预览/删除、存量迁移、桶自动创建、健康检查，兼容历史本地文件
- DashScope 嵌入客户端：`qwen3.7-text-embedding-flash`，已验证 1024 维向量输出
- pgvector 向量存储：按知识库建表 `data_rag_{kb_id}`，1024 维 DashScope 嵌入，`naive`/`hybrid` 走 pgvector 余弦检索
- LlamaIndex 引擎：`VectorStoreIndex` 向量检索 + DashScope 嵌入 + pgvector；未配置 pgvector 时回退本地 `SimpleVectorStore`，图谱 API 从 AGE 读拓扑
- React 客户端：文档管理、流式问答、引用/实体展示、图谱探索、概览与连接设置
- 统计接口、可选 API Key、请求 ID、统一错误响应
- SQLite WAL + 外键级联；pytest 覆盖 CRUD、导入、查询、图谱、鉴权

## 架构

```mermaid
flowchart LR
    C[React 客户端 / SDK] -->|REST / SSE| A[FastAPI]
    A --> K[知识库 / 文档服务]
    A --> Q[查询 / 图谱 API]
    K --> DB[(SQLite 元数据)]
    K --> F[(MinIO / 本地对象存储)]
    K --> W[异步入库队列]
    W --> E[RAG Engine Adapter]
    Q --> E
    E --> B[builtin: BM25 + jieba 共现图]
    E --> LI[llamaindex: VectorStoreIndex + DashScope + pgvector]
    LI --> V[(pgvector: data_rag_{kb_id})]
    LI --> S[(SimpleVectorStore 本地回退)]
    LI --> DB
    E --> G[(Apache AGE 图谱)]
    E -.-> L[LightRAG / GraphRAG / 自定义引擎]
    L -.-> M[(pgvector / 其他向量库)]
```

服务层只负责“知识库生命周期 + 文档/任务 + API”，分块、实体关系、向量与图索引由引擎适配器负责。这样更换 RAG 框架时不需要改 API。

## 目录结构

```text
app/
  api/            # 路由、依赖注入、鉴权
  core/           # 异常、ID、日志、请求中间件
  db/             # SQLAlchemy 模型与会话
  graph/          # Apache AGE 图存储客户端
  rag/            # 引擎抽象、分块/解析、builtin 参考引擎
  rag/llamaindex/ # LlamaIndex 向量检索适配器
  schemas/        # Pydantic 出入参
  services/       # 知识库、文档、入库任务
  storage/        # 本地文件 / MinIO 对象存储
  worker/         # 进程内异步任务队列
  config.py       # 环境变量配置
  main.py         # FastAPI 应用工厂
tests/            # pytest 测试
docs/             # 选型与设计文档
docker/age/       # AGE 初始化 SQL
docker-compose.minio.yml  # MinIO 编排
scripts/          # 运维/演示脚本
frontend/         # React + Vite 客户端
docs/minio.md     # MinIO 接入说明
```

## 快速开始

要求 Python 3.11+（本仓库 `.python-version` 为 3.13）。

```bash
cd /path/to/rag
source .venv/bin/activate
pip install -r requirements-dev.txt   # 只跑服务可用 requirements.txt
docker compose -f docker-compose.age.yml up -d
docker compose -f docker-compose.minio.yml up -d
cp .env.example .env

python main.py
# 或：uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Swagger：<http://127.0.0.1:8000/docs>
- 健康检查：`GET /healthz`；就绪检查：`GET /readyz`
- AGE 健康检查：`GET /api/v1/graph-store/health`
- 对象存储健康检查：`GET /api/v1/storage/health`
- 默认数据目录：`./data`，包含 `rag.db`、临时文件和历史本地 `uploads/`
- MinIO API：<http://127.0.0.1:9100>；控制台：<http://127.0.0.1:9101>

AGE 的端口、凭据、初始化和代码用法见 [docs/apache-age.md](docs/apache-age.md)。
MinIO 的端口、凭据、桶和代码用法见 [docs/minio.md](docs/minio.md)。

存量本地文档迁移到 MinIO（幂等，可先 dry-run）：

```bash
python -m scripts.migrate_documents_to_minio --dry-run
python -m scripts.migrate_documents_to_minio
```

### 启动前端

另开一个终端：

```bash
cd /path/to/rag/frontend
npm install
npm run dev
```

打开 <http://127.0.0.1:5173>。Vite 会把 `/api`、`/readyz` 代理到 `http://127.0.0.1:8000`，本地开发无需处理 CORS。

## 前端客户端

前端位于 [frontend/](frontend/)，使用 React 19 + TypeScript + Vite + d3-force：

- 知识库列表、创建与删除；
- 文档拖拽上传、粘贴文本、任务状态轮询、重新处理/删除；
- 混合/实体/全局/朴素四种问答模式，SSE 流式输出，引用来源与相关实体；
- 力导向图谱：实体筛选、节点选中、相邻实体、缩放与平移、全屏模式、移动端双指捏合缩放；
- 概览统计、Apache AGE 状态、连接设置（API Key 保存在浏览器 localStorage）；
- 支持 hash 直接访问 `#overview`、`#documents`、`#query`、`#graph`。

更多说明见 [frontend/README.md](frontend/README.md)。

## API 一览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/knowledge-bases` | 创建知识库，可指定 `engine` |
| GET | `/api/v1/knowledge-bases` | 分页列出知识库 |
| GET | `/api/v1/knowledge-bases/{kb_id}` | 知识库详情 |
| PATCH | `/api/v1/knowledge-bases/{kb_id}` | 修改名称/描述 |
| DELETE | `/api/v1/knowledge-bases/{kb_id}` | 删除知识库及其索引、文件 |
| POST | `/api/v1/knowledge-bases/{kb_id}/documents` | 上传文件，返回文档 + 任务（202） |
| POST | `/api/v1/knowledge-bases/{kb_id}/documents/text` | 导入纯文本，返回文档 + 任务（202） |
| GET | `/api/v1/knowledge-bases/{kb_id}/documents` | 列出文档，可按 `status` 过滤 |
| GET | `/api/v1/documents/{document_id}` | 文档详情（状态/分块数/实体数） |
| GET | `/api/v1/documents/{document_id}/preview` | 文档预览（Markdown/文本/PDF/DOCX 文本） |
| GET | `/api/v1/documents/{document_id}/file` | 原文件内联读取（PDF 等） |
| GET | `/api/v1/documents/{document_id}/download` | 下载原文件（attachment） |
| DELETE | `/api/v1/documents/{document_id}` | 删除文档并清理索引 |
| POST | `/api/v1/documents/{document_id}/reprocess` | 重新入库（202） |
| GET | `/api/v1/jobs/{job_id}` | 查询入库任务状态 |
| GET | `/api/v1/jobs` | 任务列表，可按 `kb_id`、`status` 过滤 |
| POST | `/api/v1/knowledge-bases/{kb_id}/query` | 检索问答 |
| POST | `/api/v1/knowledge-bases/{kb_id}/query/stream` | SSE 流式问答 |
| GET | `/api/v1/knowledge-bases/{kb_id}/graph` | 图谱子图（`limit`、`entity`） |
| GET | `/api/v1/knowledge-bases/{kb_id}/stats` | 文档/分块/实体/关系统计 |
| GET | `/api/v1/engines` | 可用引擎列表 |
| GET | `/api/v1/graph-store/health` | AGE 连接/版本/图状态 |
| GET | `/api/v1/graph-store/stats` | AGE 中节点/边数量（可按 `kb_id` 过滤） |
| GET | `/api/v1/storage/health` | 对象存储后端、Bucket 与连接状态 |

### 调用示例

```bash
# 示例中的 jq 仅用于取 JSON 字段，可用其他方式替代
BASE=http://127.0.0.1:8000/api/v1

# 1. 创建知识库
KB=$(curl -s -X POST "$BASE/knowledge-bases" \
  -H 'Content-Type: application/json' \
  -d '{"name":"产品手册","description":"内部产品文档"}' | jq -r .id)

# 2. 上传文件（metadata 可选，JSON 字符串）
curl -s -X POST "$BASE/knowledge-bases/$KB/documents" \
  -F "file=@./handbook.pdf" \
  -F 'metadata={"department":"product","version":"2026.12"}'

# 3. 轮询任务
curl -s "$BASE/jobs/<job_id>"

# 4. 检索问答
curl -s -X POST "$BASE/knowledge-bases/$KB/query" \
  -H 'Content-Type: application/json' \
  -d '{"question":"如何配置数据源？","mode":"hybrid","top_k":8}'

# 5. 流式问答（SSE）
curl -N -X POST "$BASE/knowledge-bases/$KB/query/stream" \
  -H 'Content-Type: application/json' \
  -d '{"question":"如何配置数据源？","mode":"hybrid"}'

# 6. 图谱与统计
curl -s "$BASE/knowledge-bases/$KB/graph?limit=100&entity=数据源"
curl -s "$BASE/knowledge-bases/$KB/stats"
```

纯文本导入：

```bash
curl -s -X POST "$BASE/knowledge-bases/$KB/documents/text" \
  -H 'Content-Type: application/json' \
  -d '{"title":"FAQ","text":"...","metadata":{"source":"manual"}}'
```

错误响应统一为：

```json
{
  "error": {"code": "duplicate_document", "message": "相同内容的文档已存在", "details": {"document_id": "doc_..."}},
  "request_id": "..."
}
```

## 配置

所有环境变量使用 `RAG_` 前缀，可写入 `.env`。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `RAG_HOST` / `RAG_PORT` | `127.0.0.1` / `8000` | 服务监听地址 |
| `RAG_DEBUG` | `false` | 调试日志、SQL echo |
| `RAG_API_KEY` | 空 | 设置后要求请求头 `X-API-Key` 或 `Bearer` token |
| `RAG_DATA_DIR` | `./data` | 数据库与上传文件目录 |
| `RAG_DATABASE_URL` | 空 | 默认 SQLite；可换 `postgresql+asyncpg://...` |
| `RAG_UPLOAD_MAX_BYTES` | `20971520` | 单文件上限（20 MB） |
| `RAG_ALLOWED_EXTENSIONS` | `.txt,.md,.markdown,.json,.csv,.pdf,.docx` | 允许的扩展名 |
| `RAG_DEFAULT_ENGINE` | `builtin` | 默认引擎；当前项目 `.env` 已设置为 `llamaindex` |
| `RAG_INGEST_CONCURRENCY` | `2` | 单进程入库并发数 |
| `RAG_CHUNK_SIZE` / `RAG_CHUNK_OVERLAP` | `900` / `120` | builtin 分块参数 |
| `RAG_ENTITY_TOP_K` | `8` | builtin 每块抽取实体数 |
| `RAG_QUERY_TOP_K` | `8` | 默认召回条数 |
| `RAG_PGVECTOR_DSN` | 空 | pgvector 连接串；项目 `.env` 指向 `postgresql://rag:rag_password@127.0.0.1:5434/rag_vectors`，为空时回退本地 `SimpleVectorStore` |
| `RAG_EMBEDDING_DIM` | `1024` | 嵌入维度，需与模型输出一致（pgvector 建表与 `SimpleVectorStore` 共用） |
| `RAG_AGE_DSN` | 空 | AGE 连接串；设置后启动时强制连接 |
| `RAG_AGE_GRAPH` | `rag_graph` | AGE 图名 |
| `RAG_AGE_POOL_MIN_SIZE` / `RAG_AGE_POOL_MAX_SIZE` | `1` / `5` | psycopg 连接池大小 |
| `RAG_STORAGE_BACKEND` | `local` | `minio` 或 `local`；项目 `.env` 设为 `minio` |
| `RAG_MINIO_ENDPOINT` | `127.0.0.1:9000` | MinIO S3 API 地址；本地编排映射到 `9100` |
| `RAG_MINIO_ACCESS_KEY` / `RAG_MINIO_SECRET_KEY` | `minioadmin` | MinIO 根凭据；项目 `.env` 使用本地开发凭据 |
| `RAG_MINIO_BUCKET` | `graphrag-documents` | 文档 Bucket，启动时自动创建 |
| `RAG_MINIO_SECURE` | `false` | 是否使用 HTTPS |
| `RAG_DASHSCOPE_API_KEY` | 空 | 阿里云百炼 / DashScope API Key，仅后端读取 |
| `RAG_EMBEDDING_MODEL` | `qwen3.7-text-embedding-flash` | 嵌入模型 |
| `RAG_EMBEDDING_BASE_URL` | `https://cn-beijing.maas.qianwenaiapi.com/api/v1` | DashScope 网关地址 |

### 嵌入模型（DashScope）

当前 `.env` 已配置阿里云百炼 API Key 和 `qwen3.7-text-embedding-flash`。调用封装在 [app/llm/embeddings.py](app/llm/embeddings.py)，支持单条文本和文本列表，返回向量及 token 使用量。

验证命令（不会输出 API Key）：

```bash
python -m scripts.check_embedding
make embedding-check
```

实测结果：模型返回 1024 维向量。API Key 只保存在后端 `.env`（已被 `.gitignore` 忽略，文件权限 600），不会下发给前端。

### LlamaIndex 引擎

当前项目 `.env` 已设置 `RAG_DEFAULT_ENGINE=llamaindex`，新建知识库默认使用 LlamaIndex 引擎。主要实现：

- 依赖：`llama-index-core`（0.14.x）+ `llama-index-vector-stores-postgres`；配置 `RAG_PGVECTOR_DSN` 时使用 pgvector（`PGVectorStore`），每个知识库一张表 `data_rag_{kb_id}`（1024 维）；未配置时回退 `SimpleVectorStore`，持久化目录为 `data/llamaindex/{kb_id}`；
- 入库：沿用 builtin 的分块、jieba 实体/关系抽取和 SQLite 图谱数据，同时把同一批分块写入 LlamaIndex 向量索引，使用 `qwen3.7-text-embedding-flash` 生成嵌入；
- 查询：
  - `naive`：LlamaIndex 向量召回；
  - `hybrid`：LlamaIndex 向量召回 + builtin 图实体召回，RRF 融合；
  - `local` / `global`：沿用 builtin 的图检索；
  - 答案目前仍是抽取式，没有调用 LLM；
- 图谱/统计 API：实体/关系仍写 SQLite（用于实体召回、Mention 统计），并镜像到 Apache AGE；`/graph` 读取 AGE 拓扑，Mention 次数与边权重从 SQLite 聚合补齐；首次读取旧知识库时会自动把 SQLite 实体/关系回填到 AGE；
- 删除：文档删除会按 `ref_doc_id` 从 pgvector 删除该文档向量并清理 AGE 孤儿实体/关系；知识库删除会 `DROP TABLE data_rag_{kb_id}` 并清理 AGE 中该知识库的全部节点/边；
- 降级：向量索引不存在或查询嵌入失败时，向量模式会自动回退到 builtin BM25（响应 `metadata.retrieval=bm25-fallback`）。

pgvector 的启动方式：`docker compose -f docker-compose.pgvector.yml up -d`（仅监听 `127.0.0.1:5434`）。LlamaIndex 索引的架构与限制详见 [docs/llamaindex.md](docs/llamaindex.md)。

## 接入真实 RAG 框架

实现 `app/rag/base.py` 中的 `BaseEngine`，然后在 `app/rag/registry.py` 注册即可：

```python
class MyEngine(BaseEngine):
    name = "my-engine"
    description = "..."

    async def startup(self) -> None: ...
    async def ingest(self, document: DocumentInput) -> IngestResult: ...
    async def query(self, kb_id: str, query: QueryInput) -> QueryResult: ...
    async def graph(self, kb_id: str, *, limit: int, entity: str | None = None) -> GraphData: ...
    async def stats(self, kb_id: str) -> dict: ...
    async def delete_document(self, kb_id: str, document_id: str) -> None: ...
    async def delete_kb(self, kb_id: str) -> None: ...
```

创建知识库时传 `"engine": "my-engine"` 即可按库选择引擎。接口契约、LightRAG 映射方式与选型建议见 **[docs/rag-framework-selection.md](docs/rag-framework-selection.md)**。

如果引擎自带 PDF/DOCX/多模态解析（例如 LightRAG），把 `prefer_raw_file` 设为 `True`，服务层会跳过预解析、直接把原始文件路径交给引擎。

## 测试

```bash
pytest
ruff check app tests main.py
cd frontend && npm run build && npm run lint
```

当前 27 个常规测试 + AGE/MinIO 两个集成测试（未设置对应环境变量时自动跳过），覆盖：健康检查、知识库 CRUD、级联删除、校验/冲突、文本/文件/DOCX 导入、去重、非法扩展名、失败回写、删除清理、重新处理、文档预览/下载、四种查询模式、SSE、图谱、统计、API Key、DashScope 嵌入客户端、LlamaIndex 引擎入库/查询/删除、AGE 图读写、MinIO 对象读写。

AGE 集成测试：

```bash
RAG_AGE_TEST_DSN=postgresql://rag:rag_password@127.0.0.1:5433/rag \
  pytest tests/test_age_graph.py

RAG_MINIO_TEST_ENDPOINT=127.0.0.1:9100 \
  pytest tests/test_minio_storage.py
```

## 已知限制

- **单进程任务队列**：使用 `asyncio.Queue`，不支持多实例横向扩展；多实例部署需换 Celery / Arq / Redis Streams。
- **元数据默认 SQLite**：适合单机与中小规模；生产建议 PostgreSQL，并补 Alembic 迁移。
- **builtin 引擎仅用于联调**：抽取式答案、词法检索，不调用 LLM，图谱为关键词共现，不代表最终效果。
- **图谱是「SQLite 事实源 + AGE 镜像」**：实体/关系/Mention 仍以 SQLite 为事实源，AGE 提供图拓扑；不是把 AGE 作为唯一图存储。首次访问旧库会自动回填。
- **builtin 的 SSE 只是协议封装**：答案一次性返回；接入真实引擎后可覆盖 `stream_query` 实现逐 token 输出。
- **LlamaIndex 目前只接入了向量检索**：`llamaindex` 使用 DashScope 嵌入 + pgvector 做 `naive`/`hybrid` 向量检索，但答案仍是抽取式，没有 LLM 生成；图谱由 builtin 的 jieba 规则抽取，未使用 LlamaIndex `PropertyGraphIndex`。
- **向量存储默认 pgvector**：配置 `RAG_PGVECTOR_DSN` 时按知识库建表 `data_rag_{kb_id}`；未配置时回退 `SimpleVectorStore`（本地 JSON，适合单机小规模，查询时全量加载）。pgvector 目前未建 HNSW 索引，数据量大时建议加上 ANN 索引。
- **已有知识库不会自动切换引擎**：当前 `GraphRAG 知识库` 仍是 `builtin`；新建知识库默认使用 `llamaindex`，如需迁移存量库需要重新入库。
- **无 OCR**：扫描版 PDF/图片型文档会入库失败并给出原因。
- **无文档版本管理**：按 SHA-256 去重，同内容重复上传返回 409。
- **对象存储镜像来源**：MinIO 社区 Docker 镜像已停止公开发布，当前使用 `cgr.dev/chainguard/minio:latest`；正式生产请评估镜像供应链或自建构建。
- **存量迁移需手动执行**：`scripts/migrate_documents_to_minio.py` 幂等可用，本次已将演示知识库的 3 篇文档迁移到 MinIO，本地副本已删除。
- **下载/预览走应用代理**：当前通过 FastAPI 读取 MinIO 后返回，支持 API Key；暂未使用 MinIO 预签名 URL，单文件上限 20 MB 时全量读入内存。
- **鉴权较轻**：仅静态 API Key，无用户/RBAC/租户隔离/限流。
- **任务进度较粗**：只有 0.05 / 0.3 / 1.0 几个阶段，真实框架可上报更细进度。

## Roadmap

1. 完善 LlamaIndex 引擎：pgvector HNSW 索引、LLM 答案生成和 `PropertyGraphIndex`
2. 评估 LightRAG / Microsoft GraphRAG 作为生产 GraphRAG 引擎（见选型文档）
3. PostgreSQL KV/元数据与图存储生产化
4. PostgreSQL + Alembic、独立任务队列（Arq/Celery）
5. 文档版本、批量导入、目录监听、增量更新
6. 大文件分片、预签名下载与断点续传
7. Rerank、引用高亮、RAGAS 评测、Langfuse 追踪
8. 多租户与 RBAC、限流、审计日志
