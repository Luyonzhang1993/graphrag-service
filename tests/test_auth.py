from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
async def secured_client(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "secured",
        api_key="secret-key",
        ingest_concurrency=1,
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport, base_url="http://test") as http_client:
            yield http_client


async def test_api_key_auth(secured_client: AsyncClient) -> None:
    response = await secured_client.get("/api/v1/knowledge-bases")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"

    response = await secured_client.get(
        "/api/v1/knowledge-bases",
        headers={"X-API-Key": "wrong"},
    )
    assert response.status_code == 401

    response = await secured_client.get(
        "/api/v1/knowledge-bases",
        headers={"X-API-Key": "secret-key"},
    )
    assert response.status_code == 200

    response = await secured_client.get(
        "/api/v1/knowledge-bases",
        headers={"Authorization": "Bearer secret-key"},
    )
    assert response.status_code == 200

    # 健康检查不要求鉴权
    response = await secured_client.get("/healthz")
    assert response.status_code == 200
