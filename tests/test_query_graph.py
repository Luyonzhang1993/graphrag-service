from __future__ import annotations

from httpx import AsyncClient

from tests.conftest import upload_sample


async def test_query_modes(client: AsyncClient, knowledge_base: dict) -> None:
    await upload_sample(client, knowledge_base["id"])

    for mode in ("naive", "local", "global", "hybrid"):
        response = await client.post(
            f"/api/v1/knowledge-bases/{knowledge_base['id']}/query",
            json={"question": "张伟在哪里工作？", "mode": mode, "top_k": 5},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["mode"] == mode
        assert body["engine"] == "builtin"
        assert body["answer"]
        assert body["latency_ms"] >= 0

    response = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/query",
        json={"question": "张伟在哪里工作？", "mode": "local"},
    )
    body = response.json()
    assert body["citations"]
    assert body["citations"][0]["document_name"] == "sample.txt"
    assert body["entities"]
    assert any(entity["name"] == "张伟" for entity in body["entities"])


async def test_query_empty_question(client: AsyncClient, knowledge_base: dict) -> None:
    response = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/query",
        json={"question": "   ", "mode": "hybrid"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "empty_question"


async def test_stream_query(client: AsyncClient, knowledge_base: dict) -> None:
    await upload_sample(client, knowledge_base["id"])
    async with client.stream(
        "POST",
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/query/stream",
        json={"question": "张伟是谁？", "mode": "hybrid"},
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        text = "".join([chunk async for chunk in response.aiter_text()])

    assert "event: citations" in text
    assert "event: token" in text
    assert "event: done" in text


async def test_graph_and_stats(client: AsyncClient, knowledge_base: dict) -> None:
    await upload_sample(client, knowledge_base["id"])

    response = await client.get(f"/api/v1/knowledge-bases/{knowledge_base['id']}/graph")
    assert response.status_code == 200
    graph = response.json()
    assert graph["total_nodes"] > 0
    assert graph["total_edges"] > 0
    assert any(node["name"] == "张伟" for node in graph["nodes"])
    assert all(edge["source"] in {n["id"] for n in graph["nodes"]} for edge in graph["edges"])

    response = await client.get(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/graph",
        params={"entity": "张伟"},
    )
    assert response.status_code == 200
    filtered = response.json()
    assert filtered["nodes"]
    assert all("张伟" in node["name"] or node["degree"] > 0 for node in filtered["nodes"])

    response = await client.get(f"/api/v1/knowledge-bases/{knowledge_base['id']}/stats")
    assert response.status_code == 200
    stats = response.json()
    assert stats["documents"] == 1
    assert stats["chunks"] >= 1
    assert stats["entities"] >= 1
    assert stats["relations"] >= 1
