from __future__ import annotations

import os
import uuid

import pytest

from app.graph.age import AgeGraphStore

AGE_TEST_DSN = os.getenv("RAG_AGE_TEST_DSN")


def test_decode_agtype() -> None:
    assert AgeGraphStore._decode('"张伟"') == "张伟"
    assert AgeGraphStore._decode("2") == 2
    assert AgeGraphStore._decode("null") is None

    vertex = '{"id": 1, "label": "Entity", "properties": {"id": "e1", "name": "张伟"}}::vertex'
    decoded = AgeGraphStore._decode(vertex)
    assert decoded["properties"]["id"] == "e1"


def test_invalid_graph_name() -> None:
    with pytest.raises(ValueError):
        AgeGraphStore("postgresql://localhost/rag", "bad-name")


@pytest.mark.skipif(not AGE_TEST_DSN, reason="未设置 RAG_AGE_TEST_DSN，跳过 AGE 集成测试")
async def test_age_graph_roundtrip() -> None:
    graph_name = f"rag_test_{uuid.uuid4().hex[:8]}"
    store = AgeGraphStore(AGE_TEST_DSN, graph_name, min_size=1, max_size=2)
    await store.startup()
    try:
        health = await store.health()
        assert health["status"] == "ok"
        assert health["age_version"] is not None

        await store.upsert_entity(
            kb_id="kb_test",
            entity_id="e1",
            name="张伟",
            type="person",
            description="研究员",
            metadata={"source": "pytest"},
        )
        await store.upsert_entity(
            kb_id="kb_test",
            entity_id="e2",
            name="清华大学",
            type="organization",
        )
        edge = await store.upsert_relation(
            kb_id="kb_test",
            relation_id="r1",
            source_id="e1",
            target_id="e2",
            weight=2.0,
            description="就职于",
        )
        assert edge is not None
        assert edge.source == "e1"
        assert edge.target == "e2"

        nodes = await store.get_entities("kb_test")
        assert {node.id for node in nodes} == {"e1", "e2"}
        assert next(node for node in nodes if node.id == "e1").metadata == {"source": "pytest"}

        edges = await store.get_relations("kb_test")
        assert len(edges) == 1
        assert edges[0].weight == 2.0

        stats = await store.stats("kb_test")
        assert (stats.nodes, stats.edges) == (2, 1)

        subgraph_nodes, subgraph_edges = await store.get_subgraph("kb_test", entity="张伟")
        assert {node.id for node in subgraph_nodes} == {"e1", "e2"}
        assert len(subgraph_edges) == 1

        assert await store.delete_relation("kb_test", "r1") == 1
        assert (await store.stats("kb_test")).edges == 0

        assert await store.delete_entity("kb_test", "e1") == 1
        remaining = await store.stats("kb_test")
        assert (remaining.nodes, remaining.edges) == (1, 0)
    finally:
        await store.delete_kb("kb_test")
        await store.drop_graph()
        await store.close()
