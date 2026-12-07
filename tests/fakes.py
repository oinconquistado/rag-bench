"""Deterministic test doubles shared by unit tests."""

import hashlib
import math
from collections.abc import Sequence

from ragbench.embeddings import Kind


class FakeEmbedder:
    """Bag-of-words vectors: texts sharing words are close. Counts its calls."""

    def __init__(self, model_id: str = "fake-embedder", dim: int = 64) -> None:
        self.model_id = model_id
        self.dim = dim
        self.calls: list[tuple[Kind, list[str]]] = []

    def embed(self, texts: Sequence[str], kind: Kind) -> list[list[float]]:
        self.calls.append((kind, list(texts)))
        return [self._vector(t) for t in texts]

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in text.lower().split():
            bucket = int(hashlib.sha256(word.encode()).hexdigest(), 16) % self.dim
            vec[bucket] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]
