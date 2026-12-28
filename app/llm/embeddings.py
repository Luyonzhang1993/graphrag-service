from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings


class EmbeddingError(RuntimeError):
    """DashScope 嵌入请求失败。"""


@dataclass(slots=True)
class EmbeddingResult:
    model: str
    vectors: list[list[float]]
    usage: dict[str, Any] = field(default_factory=dict)


class DashScopeEmbeddingClient:
    """阿里云百炼 DashScope 文本嵌入客户端。"""

    def __init__(self, settings: Settings) -> None:
        self._api_key = settings.dashscope_api_key
        self._model = settings.embedding_model
        self._base_url = settings.embedding_base_url

    @property
    def configured(self) -> bool:
        return bool(self._api_key and self._model and self._base_url)

    async def embed(self, texts: str | list[str]) -> EmbeddingResult:
        return await asyncio.to_thread(self.embed_sync, texts)

    def embed_sync(self, texts: str | list[str]) -> EmbeddingResult:
        """同步版本，供 LlamaIndex 等同步接口调用。"""

        if not self.configured:
            raise EmbeddingError("未配置 DashScope API Key、嵌入模型或网关地址")

        inputs = [texts] if isinstance(texts, str) else list(texts)
        if not inputs or any(not text.strip() for text in inputs):
            raise EmbeddingError("嵌入输入不能为空")

        return self._embed_sync(inputs)

    def _embed_sync(self, texts: list[str]) -> EmbeddingResult:
        import dashscope
        from dashscope import TextEmbedding

        dashscope.base_http_api_url = self._base_url
        response = TextEmbedding.call(
            model=self._model,
            input=texts,
            api_key=self._api_key,
        )

        status_code = getattr(response, "status_code", None)
        if status_code != 200:
            message = getattr(response, "message", None) or "DashScope 嵌入请求失败"
            code = getattr(response, "code", None)
            raise EmbeddingError(f"{message} (status={status_code}, code={code})")

        output = getattr(response, "output", None) or {}
        embeddings = output.get("embeddings") if isinstance(output, dict) else None
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise EmbeddingError("DashScope 返回的 embeddings 数量与输入不一致")

        ordered = sorted(embeddings, key=lambda item: int(item.get("text_index", 0)))
        vectors: list[list[float]] = []
        for item in ordered:
            vector = item.get("embedding")
            if not isinstance(vector, list) or not vector:
                raise EmbeddingError("DashScope 返回了空的向量")
            vectors.append([float(value) for value in vector])

        usage = getattr(response, "usage", None)
        if not isinstance(usage, dict):
            usage = getattr(usage, "__dict__", {}) or {}
        return EmbeddingResult(model=self._model, vectors=vectors, usage=usage)
