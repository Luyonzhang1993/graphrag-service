from __future__ import annotations

from typing import Any

from llama_index.core.embeddings import BaseEmbedding
from pydantic import PrivateAttr

from app.llm.embeddings import DashScopeEmbeddingClient


class DashScopeLlamaEmbedding(BaseEmbedding):
    """把项目的 DashScope 客户端适配成 LlamaIndex BaseEmbedding。"""

    _client: DashScopeEmbeddingClient = PrivateAttr()

    def __init__(
        self,
        client: DashScopeEmbeddingClient,
        *,
        model_name: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(model_name=model_name, **kwargs)
        self._client = client

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._client.embed_sync(query).vectors[0]

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._client.embed_sync(text).vectors[0]

    def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return self._client.embed_sync(texts).vectors

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return (await self._client.embed(query)).vectors[0]

    async def _aget_text_embedding(self, text: str) -> list[float]:
        return (await self._client.embed(text)).vectors[0]

    async def _aget_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return (await self._client.embed(texts)).vectors
