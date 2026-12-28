# GraphRAG 框架技术选型对比

> 结论基于 2026-12 的 PyPI / 官方仓库信息（LightRAG 1.5.8、Microsoft GraphRAG 3.3.0、Neo4j GraphRAG 1.24.0、LlamaIndex 0.14.x、Cognee 1.6.13、Graphiti 0.32.1、nano-graphrag 0.0.8.2）。版本迭代较快，落地前请以官方文档复核 API 与后端支持矩阵。

> **项目接入状态（2026-12-28 更新）**：已新增 `llamaindex` 引擎适配器（LlamaIndex `VectorStoreIndex` + DashScope 嵌入 + **pgvector**），默认引擎为 `llamaindex`；向量存储已从 Milvus 切换到 pgvector（按知识库建表 `data_rag_{kb_id}`，未配置 `RAG_PGVECTOR_DSN` 时回退 `SimpleVectorStore`）。实体/关系以 SQLite 为事实源并镜像到 **Apache AGE**，`/graph` 从 AGE 读取拓扑。`PropertyGraphIndex` 和 LLM 生成尚未接入。本文的 LightRAG 首选结论仍作为后续生产 GraphRAG 选型参考。

## 1. 结论先行

**首选 LightRAG 作为本项目的生产引擎**，用适配器嵌入现有 FastAPI 服务：

- Python/FastAPI 生态，提供 REST Server 与 WebUI 可做对照；
- 双层检索（local/global/hybrid/mix/naive），增量插入和按文档删除是原生能力；
- 支持 Milvus、Neo4j、PostgreSQL、MongoDB、Redis 等生产后端，正好匹配当前已有 Milvus；
- 索引成本显著低于 Microsoft GraphRAG，适合文档持续导入、更新频繁的知识库；
- 中文资料与 Qwen/DeepSeek 等 OpenAI 兼容模型实践较多。

**备选与分工：**

| 场景 | 建议 |
| --- | --- |
| 主线文档知识库、持续增量、要 API 化 | **LightRAG** |
| 已有 Neo4j，要求 schema 约束、Cypher 查询、图作为一等公民 | **Neo4j GraphRAG** |
| 离线批处理、需要社区级“全局主题总结” | **Microsoft GraphRAG**（作为独立批任务，不作为主查询链路） |
| 高度定制的抽取/检索流程，团队愿意自己组装 | **LlamaIndex PropertyGraphIndex** |
| 智能体记忆、事实随时间变化、需要时间有效性 | **Graphiti** |
| 想要开箱即用的完整平台（解析、UI、权限） | **RAGFlow**（平台替代，不是库） |
| 学习 GraphRAG 原理 / 极小原型 | **nano-graphrag** |

## 2. 本项目需求画像

| 维度 | 现状/要求 |
| --- | --- |
| 服务端 | Python + FastAPI + Uvicorn（已实现） |
| 导入方式 | REST API，文件 + 纯文本，异步任务 |
| 知识库 | 多知识库隔离、可删除、可重处理 |
| 图能力 | 实体/关系图谱、子图查询、实体过滤 |
| 查询 | 事实型问答 + 全局/主题型问题 |
| 更新频率 | 预期持续增量导入，需要按文档删除 |
| 现有基础设施 | Milvus v3.0.7 已运行；SQLite 元数据；单机 |
| 约束 | 中文文档为主；希望控制 LLM 成本；团队规模小 |

这些约束下，“索引成本低 + 增量友好 + Python 可嵌入 + 有生产存储后端”比“社区摘要最完整”更重要。

## 3. 候选方案总览

| 方案 | 版本/许可 | 定位 | 图构建 | 查询模式 | 增量/删除 | 存储后端 | 服务化 | 适配度 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **LightRAG** | 1.5.8 / MIT | 轻量 GraphRAG 框架 | LLM 抽实体关系 + 双层索引 | naive/local/global/hybrid/mix | 原生增量插入、按文档删除并重建受影响子图 | JSON/Redis/Postgres/Mongo/OpenSearch；Milvus/Qdrant/FAISS/pgvector；NetworkX/Neo4j/Memgraph | 自带 FastAPI Server + WebUI + REST | ★★★★★ |
| **Microsoft GraphRAG** | 3.3.0 / MIT | 批处理知识图谱管线 | LLM 抽实体/关系/claim + Leiden 社区 + 社区报告 | global/local/DRIFT/basic | 支持增量索引与社区报告增量合并，但社区重算成本高 | Parquet + LanceDB/Azure AI Search 等向量库 | CLI/Python API，无内置服务 | ★★★☆☆ |
| **Neo4j GraphRAG** | 1.24.0 / Apache-2.0 | Neo4j 官方 GraphRAG 库 | Schema 约束的 LLM 抽取（SimpleKGPipeline） | 向量、向量+图遍历、混合、Text2Cypher | 依赖自建管线；按文档删除需自己实现 | Neo4j（图+向量+全文） | 库，无服务 | ★★★★☆（已有 Neo4j 时） |
| **LlamaIndex PropertyGraphIndex** | 0.14.x / MIT | 通用数据框架的图索引 | 可配置 Extractor（schema/implicit） | 同义词、向量上下文、Cypher 模板、Text2Cypher | 组件化，需自行编排 | Neo4j/SimpleGraphStore + 多种向量库 | 库 | ★★★☆☆ |
| **Cognee** | 1.6.13 / Apache-2.0 | 知识图谱记忆引擎 | ECL 管线（extract-cognify-load） | 图+向量混合检索 | 管线式增量，偏记忆场景 | Neo4j/Kuzu 等图库 + 向量库 + 关系库 | 库 + FastAPI 端点/MCP | ★★☆☆☆ |
| **Graphiti** | 0.32.1 / Apache-2.0 | 时序知识图谱（Agent Memory） | LLM 抽实体/事实，双时间轴 | 语义 + BM25 + 图遍历 | 原生增量 episode，事实失效而非删除 | Neo4j/FalkorDB/Neptune/Relate | 库 + 参考 REST/MCP | ★★☆☆☆ |
| **nano-graphrag** | 0.0.8.2 / MIT | 教学级最小实现 | LLM 抽实体关系 + 社区 | local/global | 弱，偏全量重建 | NetworkX + nano-vectordb | 无 | ★★☆☆☆（原型） |
| **RAGFlow** | 平台 / Apache-2.0 | 完整 RAG 平台 | DeepDoc 解析 + GraphRAG | 平台内检索/对话 | 平台管理 | Elasticsearch/Infinity + MySQL + MinIO + Redis | Docker 平台 + REST | ★★☆☆☆（平台替代） |

## 4. 逐项分析

### 4.1 LightRAG（推荐主线）

**核心机制**：把文档切块后，用 LLM 抽取实体和关系，形成“实体—关系”图，同时保留 chunk 向量索引；查询时先做关键词/实体定位，再同时走低层（具体实体）和高层（主题概念）检索。默认 `mix` 模式融合 local、global、naive 三路结果。

**优势**

- 成本可控：没有 GraphRAG 的社区报告生成，索引主要是“每块一次抽取 + 摘要”，查询也不需要多轮 map-reduce。
- 增量友好：`ainsert` 增量写入；删除文档时利用索引期缓存重建受影响实体/关系，不必全库重跑。
- 后端齐全：图存可用 Neo4j/Memgraph/NetworkX；向量可用 Milvus/Qdrant/FAISS/pgvector；KV 可用 JSON/Redis/PostgreSQL/MongoDB；2026 年还加入了 OpenSearch 统一后端。
- 工程化程度高：自带 `lightrag-server`、WebUI、REST API、API Key/账号体系、文档管理、引用、Rerank、RAGAS/Langfuse 集成。
- 中文与国产模型：对 OpenAI 兼容接口、Ollama、Qwen 等支持成熟，中文文档社区实践多。
- 多模态：可接 MinerU/Docling/RAG-Anything 处理 PDF、表格、图片、公式；分块策略可选 Fix/Recursive/Vector/Paragraph。

**短板**

- 没有 Leiden 社区划分与社区报告，`global` 是“高层关键词/主题召回”，不等价于 GraphRAG 的“全库社区总结”。需要“这份语料整体讲了哪些主题”的问题，GraphRAG 更强。
- 图质量依赖 LLM 抽取质量；小模型容易漏实体、关系方向不稳定。
- 默认文件存储只适合小规模；生产要换 PostgreSQL/Milvus/Neo4j 并调并发、超时、缓存。
- 官方建议“集成优先用 REST Server”，直接嵌 SDK 需要自己处理存储初始化、并发与升级兼容。

**适合**：持续导入的企业文档库、需要 API 化、中文为主、成本敏感、要增量删除。

### 4.2 Microsoft GraphRAG

**核心机制**：文本单元 → LLM 抽取实体/关系/claim → Leiden 社区检测 → 为每个社区生成摘要/报告 → 全局查询对社区报告做 map-reduce；本地查询围绕实体及其邻居展开；DRIFT 结合两者。

**优势**

- “全局理解”能力最强：适合“这套文档的核心主题、风险、主要玩家是谁”之类 corpus-level 问题。
- 管线成熟、可配置、可替换 prompt/模型；输出 Parquet，便于离线分析。
- MIT 许可，微软维护，文档与研究资料完整。

**短板**

- 索引贵：实体/关系抽取之外，还要为多层社区生成报告；大语料 token 成本高、耗时长。
- 增量虽支持（含社区报告增量合并），但社区划分/报告在频繁更新下容易碎片化，通常仍要周期性全量重建。
- 无内置 HTTP 服务、无 UI、无多租户；要自己包一层 API、任务与权限。
- 默认 parquet + 向量库的工作流与“在线低延迟问答”不完全匹配，查询延迟较高。

**适合**：离线/准离线语料分析、研究报告、情报总结、批量主题洞察；不适合作为高频增量的在线主链路。

### 4.3 Neo4j GraphRAG

**核心机制**：官方 Python 包，提供 `SimpleKGPipeline`/`Pipeline` 做 schema 约束的实体关系抽取，把 chunk、实体、关系写入 Neo4j；检索侧提供向量检索、向量 + Cypher 图遍历、混合检索、Text2Cypher 等。

**优势**

- 图是“一等公民”：schema、约束、Cypher、图算法、可视化、权限都现成。
- 抽取可控：可指定 node/relationship 类型与 pattern，减少开放式抽取的噪声；支持从文本/PDF 构建。
- 企业级运维：Neo4j 的备份、监控、集群、Aura 托管成熟；适合已有图数据库团队。
- 检索组合灵活：向量召回后按关系扩展，或直接让 LLM 生成 Cypher。

**短板**

- 无社区检测/社区报告，开箱的“全局总结”弱；需要自己写图算法或 Cypher。
- 删除/更新、文档生命周期、任务队列都要自建；`SimpleKGPipeline` 偏“建图”，不是完整 RAG 服务。
- 绑定 Neo4j；如果团队没有图数据库运维经验，会引入额外复杂度。
- 依赖 APOC；Text2Cypher 的准确率需要评测与兜底。

**适合**：已有 Neo4j、知识图谱是核心资产、需要 schema 约束与复杂图查询的企业。

### 4.4 LlamaIndex PropertyGraphIndex

**核心机制**：在 LlamaIndex 的索引体系上增加属性图索引；通过 SchemaLLMPathExtractor/ImplicitPathExtractor 等组件抽实体与路径，图存 Neo4j 或内存，向量存任意 VectorStore；检索可用 LLMSynonymRetriever、VectorContextRetriever、CypherTemplateRetriever、TextToCypherRetriever 等组合。

**优势**

- 生态最大：文档解析、切分、向量库、检索器、评估、可观测性都有现成集成。
- 可定制性最强：抽取 schema、prompt、图 schema、检索路径都能替换。
- 同一套框架可同时做普通 RAG 与图 RAG，便于渐进式演进。

**短板**

- “框架”而非“方案”：社区报告、增量删除、文档状态、任务编排都要自己实现。
- 抽象层多，排障与性能调优门槛高；版本迭代快，API 稳定性一般。
- 没有开箱的 GraphRAG 全局查询。

**适合**：平台型团队、需要深度定制、已有 LlamaIndex 技术栈。

### 4.5 Cognee

**核心机制**：ECL（Extract-Cognify-Load）管线，把文档/对话/结构化数据转成“向量 + 图 + 关系”的记忆层，提供 add/cognify/search 等 API，定位是 AI memory / 语义层。

**优势**

- 上手快，管线封装程度高；支持多种图库/向量库后端。
- 面向 Agent 记忆与持续学习，和“文档知识库”有交集。
- 有 FastAPI 端点与 MCP 集成，便于做原型。

**短板**

- 更偏“记忆引擎”，文档管理、任务、权限、增量删除的生产能力不如 LightRAG 完整。
- 生态与中文资料相对少，版本仍在快速演进。
- 复杂 schema/图查询的可控性一般。

**适合**：Agent 长期记忆、个人/团队第二大脑、快速验证图记忆。

### 4.6 Graphiti

**核心机制**：时序上下文图（temporal context graph）。每个事实带有效时间窗口，新信息到来时旧事实失效而非删除；支持 episode 溯源、自定义 Pydantic 本体、语义 + BM25 + 图遍历混合检索、增量写入。

**优势**

- 时序/矛盾处理最强：适合“某人现在/曾经在哪里工作”这类随时间变化的问题。
- 增量实时写入，查询延迟低；图后端可选 Neo4j/FalkorDB/Neptune/Relate。
- 本体可自定义，工程接口清晰；有参考 REST/MCP 服务。

**短板**

- 不是文档 QA 框架：没有 chunk 级检索、社区报告、文档生命周期；需要自己把文档切成 episode 并管理。
- 依赖 LLM 结构化输出，小模型容易抽取失败；每 episode 多次 LLM 调用，成本不低。
- 参考服务无鉴权，生产要自建服务层。

**适合**：Agent 记忆、客户/项目上下文、事实频繁变化且需要历史追溯。

### 4.7 nano-graphrag

**核心机制**：约千行的最小 GraphRAG 实现，NetworkX 图 + nano-vectordb，实体/关系抽取 + 社区报告 + local/global 查询。

**优势**：代码短、易读易改，适合学习算法与快速实验。

**短板**：无生产存储、无增量删除、无并发/任务/鉴权；实体消歧与图质量有限。

**适合**：教学、论文复现、一次性原型；不建议生产。

### 4.8 RAGFlow（平台型替代）

**定位**：完整 RAG 平台，自带 DeepDoc 文档解析、切分、知识库管理、GraphRAG、Web UI、REST API、用户/权限。依赖 Elasticsearch/Infinity、MySQL、MinIO、Redis，Docker 部署。

**优势**：开箱即用、解析能力强、非技术用户可用、图谱与检索一体。

**短板**：重、定制成本高、与现有 FastAPI 服务融合不如库灵活；GraphRAG 只是平台能力之一。

**适合**：想直接采购/部署一套平台、而不是自研服务层的团队。

## 5. 关键维度对比

### 5.1 索引成本与增量

| 方案 | 索引 LLM 调用 | 增量更新 | 按文档删除 | 适用更新频率 |
| --- | --- | --- | --- | --- |
| LightRAG | 每 chunk 抽取 + 摘要 | 原生 | 原生（重建受影响子图） | 高 |
| GraphRAG | 抽取 + 多层社区报告 | 支持，但社区报告重算贵 | 需重建/合并 | 低-中 |
| Neo4j GraphRAG | 抽取（schema 约束） | 自建 | 自建 | 中 |
| LlamaIndex | 抽取（可配置） | 自建 | 自建 | 中 |
| Cognee | 管线抽取 | 管线级 | 部分 | 中 |
| Graphiti | 每 episode 抽取/去重 | 原生 | 失效而非删除 | 高 |

### 5.2 查询能力

| 方案 | 事实型（local） | 全局/主题型 | 多跳 | 时序 |
| --- | --- | --- | --- | --- |
| LightRAG | 强 | 中-强（mix） | 中 | 弱 |
| GraphRAG | 强 | 最强 | 中 | 弱 |
| Neo4j GraphRAG | 强 | 弱（需自建） | 最强（Cypher） | 中 |
| LlamaIndex | 强 | 弱（需自建） | 强（可编排） | 中 |
| Graphiti | 强 | 弱 | 强 | 最强 |

### 5.3 中文与模型生态

- **LightRAG**：中文文档、Qwen/DeepSeek/Ollama 实践最多，OpenAI 兼容接口即可接入。
- **GraphRAG**：prompt 可配语言，效果取决于模型；中文实体抽取建议用 Qwen/DeepSeek 等强模型并做 prompt 调优。
- **Neo4j / LlamaIndex**：本身与语言无关，schema 与 prompt 由你控制；中文效果取决于 LLM 与 embedding。
- **Graphiti / Cognee**：支持 OpenAI 兼容接口，但中文社区资料较少。

## 6. 与现有服务层的集成方案

服务层已经定义了 `BaseEngine`，集成 LightRAG 只需新增一个适配器（示意，实际 API 以安装版本为准）：

```python
class LightRAGEngine(BaseEngine):
    name = "lightrag"

    async def startup(self) -> None:
        # 为每个 KB 创建一个 LightRAG 实例（或按 KB 懒加载）
        ...

    async def ingest(self, document: DocumentInput) -> IngestResult:
        rag = await self._instance(document.kb_id)
        await rag.ainsert(
            document.text,
            ids=document.document_id,
            file_paths=document.filename,
        )
        return IngestResult(chunk_count=..., metadata={"engine": "lightrag"})

    async def query(self, kb_id: str, query: QueryInput):
        rag = await self._instance(kb_id)
        mode = {"naive": "naive", "local": "local", "global": "global", "hybrid": "mix"}[query.mode]
        result = await rag.aquery(query.question, param={"mode": mode})
        ...
```

### 6.1 两种集成方式

| 方式 | 做法 | 优点 | 缺点 |
| --- | --- | --- | --- |
| **SDK 嵌入**（推荐） | 在 `BaseEngine` 中调用 `lightrag-hku` | 生命周期可控、少一跳网络、便于做 KB 级隔离 | 需跟随 LightRAG 版本升级，注意并发/存储初始化 |
| **Sidecar REST** | 适配器调用 `lightrag-server` | 进程隔离、可直接用其 WebUI/文档管理 | 两套 API/鉴权/任务，KB 映射与权限要额外设计 |

### 6.2 关键设计点

1. **每个知识库一个 workspace**：`working_dir=data/engines/lightrag/{kb_id}`；Milvus collection 加 `rag_{kb_id}` 前缀，Neo4j 用 label/数据库隔离。避免不同 KB 的实体互相污染。
2. **文档 ID 贯穿**：把 `doc_xxx` 作为 LightRAG 的 `ids`/`file_paths` 标识，删除时调用 `adelete_by_doc_id`，与业务侧 Document 对齐。
3. **解析归属**：LightRAG 自带 PDF/DOCX/Markdown 解析与分块。适配器应声明 `prefer_raw_file = True`，把 `document.path` 交给 LightRAG，保留表格/标题结构；服务层当前的文本抽取只作为兜底。否则会丢失版面信息。
4. **查询模式映射**：`naive→naive`、`local→local`、`global→global`、`hybrid→mix`（LightRAG 的 mix 才融合三路）。
5. **引用映射**：把 LightRAG 返回的 references/context 映射成 `Citation(document_id, chunk_id, score, snippet)`；若拿不到 chunk id，用文件+片段哈希兜底。
6. **并发与限流**：同一 KB 的写入串行化（KB 级锁），全局 LLM 调用加信号量；把 LightRAG 的 LLM/embedding timeout 调到大于业务侧任务超时。
7. **存储演进**：开发期 JSON + NetworkX；生产期 PostgreSQL（KV/doc status）+ Milvus（向量）+ Neo4j 或 Apache AGE（图）；切换 embedding 模型必须重建向量索引。
8. **升级策略**：锁定 `lightrag-hku` 版本，适配器做契约测试；LightRAG 的存储 schema 变更可能要求重建 workspace。

### 6.3 如果图数据库选 Apache AGE

本项目当前已经在本机部署 PostgreSQL 17 + Apache AGE 1.7.0，并提供框架无关的 `AgeGraphStore`，详见 [apache-age.md](apache-age.md)。选 AGE 前需要知道两件事：

- **LightRAG 的 AGE 适配已进入维护期**：`PGGraphStorage` 仍支持 AGE 1.7.0，但已被标记为 deprecated，未来版本会移除；LightRAG 新推荐 `PGTableGraphStorage`（纯 PostgreSQL 表，不依赖 AGE 扩展）。
- **AGE 1.8.0 不兼容**：LightRAG 明确拒绝 AGE >= 1.8.0（`id()` 返回 `graphid`，会破坏图查询并可能触发崩溃）。因此镜像固定为 1.7.0。

两条可选路线：

| 路线 | 做法 | 适合 |
| --- | --- | --- |
| **保留 AGE + 自研/自定义图存储** | 使用本项目的 `AgeGraphStore`，或自定义 LightRAG 适配器直接写 AGE | 需要 Cypher、图查询、与 PostgreSQL 同实例 |
| **改用 LightRAG `PGTableGraphStorage`** | 不装 AGE，图存在普通 PostgreSQL 表 | 希望长期跟随 LightRAG 主线、减少扩展维护 |

如果最终仍选 AGE，建议：锁定 `lightrag-hku` 版本、不要依赖 `PGGraphStorage` 的新特性、并准备好在未来迁移到 `PGTableGraphStorage` 或自研图存储。

## 7. 推荐落地路线

**Phase 1（1-2 周）：LightRAG POC**

- 选 500-1000 篇真实中文文档（含 PDF/Word/表格），用 Qwen/DeepSeek + bge-m3 建库；
- 实现 `LightRAGEngine`，跑通导入、删除、四种查询、图谱、引用；
- 记录索引耗时、token 成本、P95 延迟、增量删除耗时。

**Phase 2（2-4 周）：生产化**

- Milvus 向量 + 图库（Neo4j 或 Apache AGE）+ PostgreSQL KV/元数据；Alembic 迁移；
- 任务队列换 Arq/Celery，支持多实例；加限流、重试、死信；
- 加 Rerank、引用高亮、评测集（RAGAS + 人工）、Langfuse 追踪；
- 多租户/RBAC/审计。

**Phase 3：按需引入 GraphRAG**

- 若“全局主题总结/风险洞察”是刚需，把 Microsoft GraphRAG 作为离线批任务，产出社区报告写入独立索引；
- 在线查询仍走 LightRAG，避免 GraphRAG 的查询成本与延迟进入主链路。

## 8. 选型验证清单（POC 必须回答）

- [ ] 1000 篇文档全量索引耗时、token 成本、失败率？
- [ ] 新增 100 篇 / 删除 10 篇的增量耗时？图是否明显碎片化？
- [ ] 50 个真实问题上，local / mix / global 的召回与答案质量（人工 + RAGAS）？
- [ ] 中文实体消歧、简称/全称、跨文档同名实体是否可接受？
- [ ] P95 查询延迟、并发 20 时的稳定性？
- [ ] Milvus/Neo4j 故障时服务如何降级？任务如何重试？
- [ ] 换 embedding 模型/升级框架版本的迁移成本？
- [ ] 许可、数据合规、模型供应商是否满足要求？

## 9. 参考

- [LightRAG（HKUDS）](https://github.com/HKUDS/LightRAG) / [LightRAG Server 文档](https://github.com/HKUDS/LightRAG/blob/main/docs/LightRAG-API-Server.md)
- [Microsoft GraphRAG](https://microsoft.github.io/graphrag/) / [索引概览](https://microsoft.github.io/graphrag/index/overview/)
- [Neo4j GraphRAG for Python](https://github.com/neo4j/neo4j-graphrag-python) / [官方文档](https://neo4j.com/docs/neo4j-graphrag-python/)
- [LlamaIndex PropertyGraphIndex](https://docs.llamaindex.ai/en/stable/module_guides/indexing/lpg_index_guide/)
- [Cognee](https://github.com/topoteretes/cognee)
- [Graphiti](https://github.com/getzep/graphiti)
- [nano-graphrag](https://github.com/gusye1234/nano-graphrag)
- [RAGFlow](https://github.com/infiniflow/ragflow)
