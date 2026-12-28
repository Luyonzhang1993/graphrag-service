from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from app.config import Settings
from app.storage.files import build_storage

MINIO_ENDPOINT = os.getenv("RAG_MINIO_TEST_ENDPOINT")


@pytest.mark.skipif(not MINIO_ENDPOINT, reason="未设置 RAG_MINIO_TEST_ENDPOINT，跳过 MinIO 集成测试")
async def test_minio_storage_roundtrip(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        storage_backend="minio",
        minio_endpoint=MINIO_ENDPOINT,
        minio_access_key=os.getenv("RAG_MINIO_TEST_ACCESS_KEY", "ragadmin"),
        minio_secret_key=os.getenv("RAG_MINIO_TEST_SECRET_KEY", "ragadmin_password"),
        minio_bucket=os.getenv("RAG_MINIO_TEST_BUCKET", "graphrag-documents"),
        minio_secure=False,
    )
    storage = build_storage(settings)
    stored = None
    try:
        await storage.startup()
        health = await storage.health()
        assert health["status"] == "ok"
        assert health["backend"] == "minio"

        document_id = f"doc_test_{uuid.uuid4().hex[:8]}"
        stored = await storage.save_bytes(
            "kb_test",
            document_id,
            "minio-test.txt",
            b"hello minio",
        )
        assert stored.uri.startswith("minio://")

        async with storage.materialize(stored.uri) as materialized:
            assert materialized.read_bytes() == b"hello minio"

        # 兼容历史本地文件：即使当前写入后端是 MinIO，旧路径仍可读取
        legacy = tmp_path / "legacy.txt"
        legacy.write_text("legacy", encoding="utf-8")
        await storage.delete(str(legacy))
        assert not legacy.exists()
    finally:
        if stored is not None:
            await storage.delete(stored.uri)
        await storage.close()
