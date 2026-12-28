"""验证 DashScope 嵌入配置，不打印 API Key。"""

from __future__ import annotations

import asyncio
import json

from app.config import Settings
from app.llm.embeddings import DashScopeEmbeddingClient, EmbeddingError


async def main() -> None:
    settings = Settings()
    client = DashScopeEmbeddingClient(settings)
    if not client.configured:
        print("未配置 RAG_DASHSCOPE_API_KEY / RAG_EMBEDDING_MODEL / RAG_EMBEDDING_BASE_URL")
        raise SystemExit(1)

    try:
        result = await client.embed(["知识图谱与检索增强生成测试"])
    except EmbeddingError as exc:
        print(f"嵌入请求失败: {exc}")
        raise SystemExit(1) from exc

    print(
        json.dumps(
            {
                "model": result.model,
                "vectors": len(result.vectors),
                "dimension": len(result.vectors[0]),
                "usage": result.usage,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
