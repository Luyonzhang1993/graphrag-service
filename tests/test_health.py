from __future__ import annotations

from httpx import AsyncClient


async def test_root_and_health(client: AsyncClient) -> None:
    response = await client.get("/")
    assert response.status_code == 200
    assert response.json()["api"] == "/api/v1"

    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Request-ID"]

    response = await client.get("/readyz")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["database"] == "ok"
    assert body["engine"]["engine"] == "builtin"


async def test_list_engines(client: AsyncClient) -> None:
    response = await client.get("/api/v1/engines")
    assert response.status_code == 200
    engines = response.json()
    assert {engine["name"] for engine in engines} == {"builtin", "llamaindex"}
    builtin = next(engine for engine in engines if engine["name"] == "builtin")
    assert builtin["is_default"] is True


async def test_graph_store_disabled_by_default(client: AsyncClient) -> None:
    response = await client.get("/api/v1/graph-store/health")
    assert response.status_code == 200
    assert response.json()["configured"] is False
    assert response.json()["status"] == "disabled"

    response = await client.get("/api/v1/graph-store/stats")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "age_not_configured"
