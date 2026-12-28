from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """环境变量统一使用 ``RAG_`` 前缀。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="RAG_",
        extra="ignore",
    )

    # 服务
    app_name: str = "GraphRAG Service"
    environment: str = "development"
    debug: bool = False
    host: str = "127.0.0.1"
    port: int = 8000
    api_prefix: str = "/api/v1"
    api_key: str | None = None
    cors_origins: str = ""

    # 存储
    data_dir: Path = Path("data")
    database_url: str | None = None

    # 上传
    upload_max_bytes: int = 20 * 1024 * 1024
    allowed_extensions: str = ".txt,.md,.markdown,.json,.csv,.pdf,.docx"

    # 文档对象存储：local | minio
    storage_backend: str = "local"
    minio_endpoint: str = "127.0.0.1:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "graphrag-documents"
    minio_secure: bool = False
    minio_region: str | None = None

    # RAG 引擎
    default_engine: str = "builtin"
    ingest_concurrency: int = 2
    chunk_size: int = 900
    chunk_overlap: int = 120
    entity_top_k: int = 8
    query_top_k: int = 8

    # 预留：接入真实框架时使用
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    dashscope_api_key: str | None = None
    embedding_model: str = "qwen3.7-text-embedding-flash"
    embedding_base_url: str = "https://cn-beijing.maas.qianwenaiapi.com/api/v1"
    embedding_dim: int = 1024
    # 为空表示向量仍用本地 SimpleVectorStore；设置后 LlamaIndex 引擎使用 pgvector
    pgvector_dsn: str = ""

    # 图数据库：PostgreSQL + Apache AGE
    age_dsn: str | None = None
    age_graph: str = "rag_graph"
    age_pool_min_size: int = 1
    age_pool_max_size: int = 5
    age_connect_timeout: float = 10.0

    @field_validator("data_dir")
    @classmethod
    def _expand_data_dir(cls, value: Path) -> Path:
        return value.expanduser()

    @property
    def data_path(self) -> Path:
        return self.data_dir if self.data_dir.is_absolute() else Path.cwd() / self.data_dir

    @property
    def upload_dir(self) -> Path:
        return self.data_path / "uploads"

    @property
    def tmp_dir(self) -> Path:
        return self.data_path / "tmp"

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{self.data_path / 'rag.db'}"

    @property
    def extension_set(self) -> set[str]:
        return {item.strip().lower() for item in self.allowed_extensions.split(",") if item.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    def ensure_directories(self) -> None:
        self.data_path.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    return Settings()
