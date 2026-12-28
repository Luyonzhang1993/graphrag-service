# MinIO 对象存储接入

本项目把上传的原始文档保存到 MinIO（S3 兼容对象存储），知识库/文档元数据仍保存在 SQLite，图数据使用 Apache AGE。

## 1. 镜像选择说明

MinIO 官方在 2025 年停止公开发布社区版 Docker 镜像，Docker Hub 的 `minio/minio` 和公开的 `quay.io/minio/minio` 已不可匿名拉取。因此本项目使用 Chainguard 维护的公开 MinIO 镜像：

```text
cgr.dev/chainguard/minio:latest
```

该镜像内是 MinIO 本体（当前验证版本 `RELEASE.2026-12-14T00-10-59Z`），并带有 `mc` 客户端。MinIO 使用 AGPLv3 许可；如果公司对镜像供应链有严格要求，建议自建构建流程或评估团队认可的 S3 兼容替代品。

当前验证过的镜像 digest：

```text
cgr.dev/chainguard/minio@sha256:a5d54a78afeaed84a5e8b58e68bb19257945156cecf1ed3bf463e9301a514ac4
```

## 2. 启动

仓库根目录提供 [docker-compose.minio.yml](../docker-compose.minio.yml)：

```bash
cd /path/to/rag
docker compose -f docker-compose.minio.yml up -d
docker compose -f docker-compose.minio.yml ps
```

| 项 | 值 |
| --- | --- |
| 容器名 | `graphrag-minio` |
| 镜像 | `cgr.dev/chainguard/minio:latest` |
| S3 API | `http://127.0.0.1:9100` |
| Web 控制台 | `http://127.0.0.1:9101` |
| 用户 / 密码 | `ragadmin` / `ragadmin_password`（仅本地开发） |
| Bucket | `graphrag-documents` |
| 数据卷 | `graphrag_minio_data` |
| 端口绑定 | 仅 `127.0.0.1` |

容器内端口映射为 `9100 → 9000`（API）和 `9101 → 9001`（Console），避开 Milvus 自带的 `milvus-minio` 使用的 9000/9001 端口。

健康检查使用镜像内的 `mc ready local`，别名通过 `MC_HOST_local` 环境变量提供。

## 3. 验证

```bash
curl -fsS http://127.0.0.1:9100/minio/health/live
curl -fsS http://127.0.0.1:9100/minio/health/ready
curl -s  http://127.0.0.1:8000/readyz
curl -s  http://127.0.0.1:8000/api/v1/storage/health
```

控制台：<http://127.0.0.1:9101>，使用 `ragadmin / ragadmin_password` 登录。

查看对象：

```bash
docker exec graphrag-minio mc ls local
docker exec graphrag-minio mc ls --recursive local/graphrag-documents
```

Bucket 由应用启动时自动创建；也可以手动创建：

```bash
docker exec graphrag-minio mc mb local/graphrag-documents
```

## 4. 服务配置

`.env`（参考 `.env.example`）：

```dotenv
RAG_STORAGE_BACKEND=minio
RAG_MINIO_ENDPOINT=127.0.0.1:9100
RAG_MINIO_ACCESS_KEY=ragadmin
RAG_MINIO_SECRET_KEY=ragadmin_password
RAG_MINIO_BUCKET=graphrag-documents
RAG_MINIO_SECURE=false
# RAG_MINIO_REGION=
```

- `RAG_STORAGE_BACKEND=minio`：新文档写入 MinIO；
- `RAG_STORAGE_BACKEND=local`：回退到本地 `data/uploads/`，不依赖 MinIO；
- 配置为 `minio` 但 MinIO 不可用时，应用启动会快速失败，避免静默写入错误位置；
- `RAG_MINIO_ENDPOINT` 不要带 `http://` 也可以；带 scheme 时会自动识别 HTTPS。

## 5. 存储模型

`Document.storage_path` 保存的是 URI，而不是固定路径：

| 来源 | storage_path |
| --- | --- |
| 新 MinIO 文档 | `minio://graphrag-documents/kb/{kb_id}/{doc_id}.{ext}` |
| 新本地文档 | `file:///Users/.../data/uploads/{kb_id}/{doc_id}.{ext}` |
| 历史本地文档 | `/Users/.../data/uploads/...`（兼容读取） |

写入后端由 `RAG_STORAGE_BACKEND` 决定；读取和删除时按 URI 协议路由：

- `minio://` → `MinioStorage`
- `file://` 或普通路径 → `LocalStorage`

因此切换存储后端后，**旧文档仍然可以读取、重处理、删除**；新文档进入 MinIO。历史本地文件通过迁移脚本搬到 MinIO。

入库时的流程：

1. 上传接口把原始文件写入 MinIO，计算 SHA-256，并把文档记录写入 SQLite；
2. 入库任务从 MinIO 下载对象到 `data/tmp/` 临时文件；
3. 解析/分块/抽取按原逻辑执行；
4. 任务结束后删除临时文件；知识库文档本身仍归 MinIO 管理。

### 5.1 存量文档迁移

脚本：[scripts/migrate_documents_to_minio.py](../scripts/migrate_documents_to_minio.py)

```bash
# 只检查，不写入
python -m scripts.migrate_documents_to_minio --dry-run

# 正式迁移：校验大小和 SHA-256，写入 MinIO 并更新 SQLite，成功后删除本地副本
python -m scripts.migrate_documents_to_minio

# 迁移后保留本地文件
python -m scripts.migrate_documents_to_minio --keep-local
```

特点：

- 幂等：`storage_path` 已经是 `minio://` 的文档会跳过；
- 先校验文件大小和 SHA-256 与数据库记录一致，再写入 MinIO；
- MinIO 上传并校验成功后，才更新 `documents.storage_path` 并提交；
- 默认在提交成功后删除本地文件，`--keep-local` 可保留；
- 任一篇失败会记录失败数并以非 0 状态退出，但不会阻塞其他文档。

当前演示知识库的 3 篇文档已按该流程迁移完成，`data/uploads/` 中对应本地文件已删除。

## 6. 代码位置

[app/storage/files.py](../app/storage/files.py)：

- `StorageBackend`：读写接口；
- `LocalStorage`：本地文件后端；
- `MinioStorage`：MinIO 后端的 `put/get/remove`、临时文件物化、Bucket 检查；
- `StorageManager`：按配置选择写入后端，按 URI 路由读取/删除；
- `build_storage(settings)`：应用工厂使用。

后端生命周期会自动调用 `startup()` / `close()`；业务代码通过依赖注入拿到 `StorageManager`。

## 7. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/storage/health` | 当前对象存储后端、Bucket、连接状态 |
| GET | `/api/v1/documents/{id}/preview` | JSON 预览：文本/Markdown/DOCX 提取文本，PDF 返回内联地址 |
| GET | `/api/v1/documents/{id}/file` | 原文件内联读取（`Content-Disposition: inline`） |
| GET | `/api/v1/documents/{id}/download` | 原文件下载（`Content-Disposition: attachment`） |

`/readyz` 也会返回 `storage` 健康信息。上传接口和文档接口的请求/响应结构没有变化；只是新文档的 `storage_path` 变成了 `minio://...`（数据库内部字段）。

预览/下载通过 FastAPI 代理 MinIO，因此继续受 `X-API-Key` 鉴权保护；前端通过 fetch 拿 Blob 后展示或保存，不直接暴露 MinIO 地址。

## 8. 运维

```bash
# 停止但保留数据
docker compose -f docker-compose.minio.yml down

# 删除容器并清空数据（危险）
docker compose -f docker-compose.minio.yml down -v

# 查看日志
docker logs -f graphrag-minio

# 备份示例：先把 Bucket 镜像到容器内临时目录，再复制到宿主
docker exec graphrag-minio mc mirror --overwrite local/graphrag-documents /tmp/minio-backup
docker cp graphrag-minio:/tmp/minio-backup ./minio-backup
```

备份也可以直接使用 MinIO 控制台的导出能力，或对 `graphrag_minio_data` 卷做快照。

## 9. 安全与限制

- 当前 `ragadmin` 是 MinIO root 用户，只适合本地开发；生产应创建最小权限的 access key，并启用 TLS。
- 端口只绑定 `127.0.0.1`，不要直接把 9101 控制台暴露到公网。
- 应用使用 root 凭据访问 Bucket；后续可改为受限 IAM 策略。
- 下载/预览暂未使用预签名 URL；单文件上限 20 MB，读取时会全量载入内存。
- 存量文档需运行迁移脚本，不会在服务启动时自动搬移。

## 10. 测试

```bash
RAG_MINIO_TEST_ENDPOINT=127.0.0.1:9100 \
  pytest tests/test_minio_storage.py
```
