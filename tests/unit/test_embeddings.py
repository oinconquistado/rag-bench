"""Embedders and the content-addressed embedding cache."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx2 as httpx

from ragbench.embeddings import CachedEmbedder, LocalE5, OpenAICompatEmbeddings
from tests.fakes import FakeEmbedder


class RecordingModel:
    def __init__(self) -> None:
        self.sentences: list[str] = []
        self.kwargs: dict[str, Any] = {}

    def encode(self, sentences: Sequence[str], **kwargs: Any) -> list[list[float]]:
        self.sentences.extend(sentences)
        self.kwargs = kwargs
        return [[0.6, 0.8] for _ in sentences]


def test_e5_sees_the_right_prefixes() -> None:
    model = RecordingModel()
    e5 = LocalE5("intfloat/multilingual-e5-small", model=model)

    e5.embed(["art. 49"], "passage")
    e5.embed(["posso devolver?"], "query")

    assert model.sentences == ["passage: art. 49", "query: posso devolver?"]
    assert model.kwargs["normalize_embeddings"] is True


def test_e5_returns_plain_float_lists() -> None:
    vectors = LocalE5("m", model=RecordingModel()).embed(["a", "b"], "passage")
    assert vectors == [[0.6, 0.8], [0.6, 0.8]]
    assert all(type(x) is float for v in vectors for x in v)


def test_reindexing_costs_nothing(tmp_path: Path) -> None:
    texts = ["o consumidor pode desistir", "prazo de sete dias", "o consumidor pode desistir"]
    inner = FakeEmbedder()
    first = CachedEmbedder(inner, tmp_path / "cache.sqlite").embed(texts, "passage")
    assert len(inner.calls) == 1
    assert inner.calls[0][1] == ["o consumidor pode desistir", "prazo de sete dias"]

    again = CachedEmbedder(inner, tmp_path / "cache.sqlite")
    second = again.embed(texts, "passage")

    assert len(inner.calls) == 1
    assert (again.hits, again.misses) == (3, 0)
    assert again.rows() == 2
    assert second == first


def test_a_query_and_a_passage_with_the_same_text_are_cached_apart(tmp_path: Path) -> None:
    inner = FakeEmbedder()
    cache = CachedEmbedder(inner, tmp_path / "cache.sqlite")
    cache.embed(["devolução"], "query")
    cache.embed(["devolução"], "passage")
    assert len(inner.calls) == 2
    assert cache.rows() == 2


def test_models_are_cached_apart(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite"
    CachedEmbedder(FakeEmbedder("a"), path).embed(["x"], "query")
    other = FakeEmbedder("b")
    CachedEmbedder(other, path).embed(["x"], "query")
    assert len(other.calls) == 1


def test_openai_compatible_embeddings_send_the_texts_and_keep_their_order() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        data = [
            {"object": "embedding", "index": 1, "embedding": [0.0, 1.0]},
            {"object": "embedding", "index": 0, "embedding": [1.0, 0.0]},
        ]
        usage = {"prompt_tokens": 2, "total_tokens": 2}
        return httpx.Response(
            200, json={"object": "list", "data": data, "model": "emb", "usage": usage}
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    embedder = OpenAICompatEmbeddings("https://api.example/v1", "key", "emb", http_client=client)

    vectors = embedder.embed(["a", "b"], "query")

    assert seen["input"] == ["a", "b"]
    assert seen["model"] == "emb"
    assert vectors == [[1.0, 0.0], [0.0, 1.0]]
