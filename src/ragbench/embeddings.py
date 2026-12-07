"""Embedders (local e5, OpenAI-compatible API) and the content-addressed embedding cache."""

import hashlib
import sqlite3
import threading
from array import array
from collections.abc import Sequence
from pathlib import Path
from typing import Any, ClassVar, Literal, Protocol, cast

import httpx2 as httpx
import openai

Kind = Literal["query", "passage"]
TIMEOUT_SECONDS = 60.0
MAX_RETRIES = 3


class Embedder(Protocol):
    model_id: str

    def embed(self, texts: Sequence[str], kind: Kind) -> list[list[float]]: ...


class SentenceModel(Protocol):
    def encode(self, sentences: Sequence[str], **kwargs: Any) -> Any: ...


class LocalE5:
    """multilingual-e5 on the local CPU. e5 needs `query: ` / `passage: ` prefixes."""

    PREFIXES: ClassVar[dict[Kind, str]] = {"query": "query: ", "passage": "passage: "}

    def __init__(self, model_id: str, model: SentenceModel | None = None) -> None:
        self.model_id = model_id
        self._model = model

    def embed(self, texts: Sequence[str], kind: Kind) -> list[list[float]]:
        prefixed = [self.PREFIXES[kind] + t for t in texts]
        vectors = self._load().encode(prefixed, normalize_embeddings=True, batch_size=32)
        return [[float(x) for x in v] for v in vectors]

    def _load(self) -> SentenceModel:
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # heavy: load on first use

            self._model = cast(SentenceModel, SentenceTransformer(self.model_id, device="cpu"))
        return self._model


class OpenAICompatEmbeddings:
    """Any OpenAI-compatible `/embeddings` endpoint (GitHub Models, OpenAI, Ollama)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_id: str,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.model_id = model_id
        self._client = openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=TIMEOUT_SECONDS,
            max_retries=MAX_RETRIES,
            http_client=http_client,
        )

    def embed(self, texts: Sequence[str], kind: Kind) -> list[list[float]]:
        response = self._client.embeddings.create(model=self.model_id, input=list(texts))
        return [list(item.embedding) for item in sorted(response.data, key=lambda d: d.index)]


class CachedEmbedder:
    """SQLite cache keyed by (model, kind, sha256(text)); only misses reach the embedder.

    Vectors are stored as float64, so a cached vector is bit-identical to a fresh one.
    Safe to share between threads: one call at a time (the API serves requests on a pool).
    """

    def __init__(self, inner: Embedder, path: Path) -> None:
        self.inner = inner
        self.model_id = inner.model_id
        self.hits = 0
        self.misses = 0
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS embeddings (model TEXT, kind TEXT, sha256 TEXT,"
            " vector BLOB, PRIMARY KEY (model, kind, sha256))"
        )

    def embed(self, texts: Sequence[str], kind: Kind) -> list[list[float]]:
        with self._lock:
            return self._embed(texts, kind)

    def _embed(self, texts: Sequence[str], kind: Kind) -> list[list[float]]:
        keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
        found = self._lookup(kind, set(keys))
        missing = list(dict.fromkeys(k for k in keys if k not in found))
        self.hits += len(keys) - sum(1 for k in keys if k not in found)
        self.misses += len(missing)
        if missing:
            text_of = dict(zip(keys, texts, strict=True))
            vectors = self.inner.embed([text_of[k] for k in missing], kind)
            rows = [
                (self.model_id, kind, k, array("d", v).tobytes())
                for k, v in zip(missing, vectors, strict=True)
            ]
            with self._db:
                self._db.executemany("INSERT OR IGNORE INTO embeddings VALUES (?, ?, ?, ?)", rows)
            found |= self._lookup(kind, set(missing))
        return [found[k] for k in keys]

    def rows(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT count(*) FROM embeddings").fetchone()[0])

    def _lookup(self, kind: Kind, keys: set[str]) -> dict[str, list[float]]:
        found: dict[str, list[float]] = {}
        ordered = sorted(keys)
        for i in range(0, len(ordered), 500):
            batch = ordered[i : i + 500]
            marks = ",".join("?" * len(batch))
            rows = self._db.execute(
                f"SELECT sha256, vector FROM embeddings WHERE model = ? AND kind = ?"  # noqa: S608
                f" AND sha256 IN ({marks})",
                (self.model_id, kind, *batch),
            )
            for key, blob in rows:
                found[key] = array("d", blob).tolist()
        return found
