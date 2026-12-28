from __future__ import annotations

from httpx import AsyncClient

from tests.conftest import SAMPLE_TEXT, wait_for_job


async def test_knowledge_base_crud(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "kb-one", "description": "first"},
    )
    assert response.status_code == 201
    created = response.json()
    assert created["name"] == "kb-one"
    assert created["engine"] == "builtin"
    assert created["document_count"] == 0

    response = await client.get("/api/v1/knowledge-bases")
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 1
    assert page["items"][0]["id"] == created["id"]

    response = await client.get(f"/api/v1/knowledge-bases/{created['id']}")
    assert response.status_code == 200
    assert response.json()["description"] == "first"

    response = await client.patch(
        f"/api/v1/knowledge-bases/{created['id']}",
        json={"name": "kb-renamed", "description": "updated"},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "kb-renamed"

    response = await client.delete(f"/api/v1/knowledge-bases/{created['id']}")
    assert response.status_code == 204

    response = await client.get(f"/api/v1/knowledge-bases/{created['id']}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "knowledge_base_not_found"


async def test_duplicate_and_unknown_engine(client: AsyncClient) -> None:
    payload = {"name": "duplicated", "description": ""}
    assert (await client.post("/api/v1/knowledge-bases", json=payload)).status_code == 201

    response = await client.post("/api/v1/knowledge-bases", json=payload)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "knowledge_base_exists"

    response = await client.post(
        "/api/v1/knowledge-bases",
        json={"name": "bad-engine", "engine": "missing"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unknown_engine"


async def test_validation_error_envelope(client: AsyncClient) -> None:
    response = await client.post("/api/v1/knowledge-bases", json={"name": "   "})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["request_id"]


async def test_delete_knowledge_base_cascades(client: AsyncClient, knowledge_base: dict) -> None:
    upload = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents/text",
        json={"title": "cascade", "text": SAMPLE_TEXT},
    )
    document_id = upload.json()["document"]["id"]
    await wait_for_job(client, upload.json()["job"]["id"])

    response = await client.delete(f"/api/v1/knowledge-bases/{knowledge_base['id']}")
    assert response.status_code == 204

    assert (await client.get(f"/api/v1/documents/{document_id}")).status_code == 404
    assert (await client.get(f"/api/v1/knowledge-bases/{knowledge_base['id']}/stats")).status_code == 404
