from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app

SAMPLE_TEXT = """张伟是清华大学人工智能研究院的研究员，长期从事知识图谱与检索增强生成（RAG）研究。
李娜是北京智源人工智能研究院的工程师，负责 GraphRAG 平台的工程建设。
张伟与李娜合作发表了论文《面向企业知识库的图谱增强检索》，该论文提出了 LightRAG 的改进方案。
"""


@pytest.fixture
async def app(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        api_key=None,
        ingest_concurrency=1,
        chunk_size=300,
        chunk_overlap=40,
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


@pytest.fixture
async def knowledge_base(client: AsyncClient) -> dict:
    response = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "test-kb", "description": "unit test"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def wait_for_job(client: AsyncClient, job_id: str, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = await client.get(f"/api/v1/jobs/{job_id}")
        assert response.status_code == 200, response.text
        body = response.json()
        if body["status"] in {"succeeded", "failed"}:
            return body
        await asyncio.sleep(0.02)
    raise AssertionError(f"job {job_id} 未在 {timeout}s 内完成")


async def upload_sample(client: AsyncClient, kb_id: str) -> dict:
    response = await client.post(
        f"/api/v1/knowledge-bases/{kb_id}/documents/text",
        json={"title": "sample.txt", "text": SAMPLE_TEXT, "metadata": {"source": "pytest"}},
    )
    assert response.status_code == 202, response.text
    body = response.json()
    job = await wait_for_job(client, body["job"]["id"])
    assert job["status"] == "succeeded", job
    return body["document"]
