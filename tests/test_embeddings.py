from __future__ import annotations

from types import SimpleNamespace

import dashscope
import pytest

from app.config import Settings
from app.llm.embeddings import DashScopeEmbeddingClient, EmbeddingError
from app.rag.llamaindex.embeddings import DashScopeLlamaEmbedding


def _settings(**overrides) -> Settings:
    values = {
        "_env_file": None,
        "dashscope_api_key": "test-key",
        "embedding_model": "test-model",
        "embedding_base_url": "http://example.test/api/v1",
    }
    values.update(overrides)
    return Settings(**values)


def _response(**kwargs) -> SimpleNamespace:
    defaults = {
        "status_code": 200,
        "message": "",
        "code": "",
        "output": {"embeddings": []},
        "usage": {},
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


async def test_embedding_orders_vectors_and_usage(monkeypatch) -> None:
    calls: list[dict] = []

    def fake_call(**kwargs):
        calls.append(kwargs)
        return _response(
            output={
                "embeddings": [
                    {"text_index": 1, "embedding": [0.3, 0.4]},
                    {"text_index": 0, "embedding": [0.1, 0.2]},
                ]
            },
            usage={"total_tokens": 2},
        )

    monkeypatch.setattr(dashscope.TextEmbedding, "call", fake_call)
    result = await DashScopeEmbeddingClient(_settings()).embed(["a", "b"])
    assert result.model == "test-model"
    assert result.vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert result.usage == {"total_tokens": 2}
    assert calls[0]["api_key"] == "test-key"
    assert calls[0]["model"] == "test-model"


async def test_embedding_error_is_raised(monkeypatch) -> None:
    monkeypatch.setattr(
        dashscope.TextEmbedding,
        "call",
        lambda **kwargs: _response(status_code=400, message="invalid api key"),
    )
    with pytest.raises(EmbeddingError, match="invalid api key"):
        await DashScopeEmbeddingClient(_settings()).embed("hello")


async def test_embedding_requires_configuration(monkeypatch) -> None:
    monkeypatch.delenv("RAG_DASHSCOPE_API_KEY", raising=False)
    client = DashScopeEmbeddingClient(_settings(dashscope_api_key=None))
    with pytest.raises(EmbeddingError, match="未配置"):
        await client.embed("hello")


class _FakeEmbeddingClient:
    def embed_sync(self, texts: str | list[str]):
        inputs = [texts] if isinstance(texts, str) else list(texts)
        return SimpleNamespace(vectors=[[float(len(text))] for text in inputs])

    async def embed(self, texts: str | list[str]):
        return self.embed_sync(texts)


async def test_llamaindex_embedding_adapter() -> None:
    model = DashScopeLlamaEmbedding(_FakeEmbeddingClient(), model_name="fake-embedding")
    assert model.get_text_embedding("abc") == [3.0]
    assert model.get_text_embedding_batch(["a", "bb"]) == [[1.0], [2.0]]
    assert await model.aget_query_embedding("abcd") == [4.0]
