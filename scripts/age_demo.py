"""向本地 Apache AGE 写入一个示例图，验证连接与读写，然后清理。

用法：
    python -m scripts.age_demo
    python -m scripts.age_demo --keep   # 保留示例数据
"""

from __future__ import annotations

import argparse
import asyncio

from app.config import Settings
from app.graph.age import AgeGraphStore

KB_ID = "kb_age_demo"


async def main(keep: bool) -> None:
    settings = Settings()
    store = AgeGraphStore.from_settings(settings)
    if store is None:
        print("未配置 RAG_AGE_DSN，请先启动 AGE 并在 .env 中设置连接串")
        return

    await store.startup()
    try:
        print("健康检查:", await store.health())

        await store.upsert_entity(
            kb_id=KB_ID,
            entity_id="e1",
            name="张伟",
            type="person",
            description="清华大学人工智能研究院研究员",
        )
        await store.upsert_entity(
            kb_id=KB_ID,
            entity_id="e2",
            name="清华大学",
            type="organization",
            description="北京的高校",
        )
        await store.upsert_entity(
            kb_id=KB_ID,
            entity_id="e3",
            name="知识图谱",
            type="concept",
            description="用图结构表示实体与关系",
        )
        await store.upsert_relation(
            kb_id=KB_ID,
            relation_id="r1",
            source_id="e1",
            target_id="e2",
            weight=2.0,
            description="张伟就职于清华大学",
        )
        await store.upsert_relation(
            kb_id=KB_ID,
            relation_id="r2",
            source_id="e1",
            target_id="e3",
            weight=1.0,
            description="张伟研究知识图谱",
        )

        print("统计:", await store.stats(KB_ID))
        print(
            "实体:",
            [(node.id, node.name, node.type) for node in await store.get_entities(KB_ID)],
        )
        print(
            "关系:",
            [(edge.source, edge.target, edge.weight) for edge in await store.get_relations(KB_ID)],
        )
        nodes, edges = await store.get_subgraph(KB_ID, entity="张伟")
        print("张伟的子图:", [(node.name, node.degree) for node in nodes], len(edges))
    finally:
        if keep:
            print(f"已保留示例数据（kb_id={KB_ID}），可用 delete_kb 清理")
        else:
            removed = await store.delete_kb(KB_ID)
            print(f"已清理示例数据（删除 {removed} 个实体节点）")
        await store.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="保留示例数据")
    arguments = parser.parse_args()
    asyncio.run(main(keep=arguments.keep))
