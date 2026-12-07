"""Deterministic test doubles shared by unit tests."""

import hashlib
import math
import threading
from collections.abc import Callable, Sequence

from ragbench.embeddings import Kind
from ragbench.llm import BackendReply, ChatRequest, LLMError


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


class FakeLLM:
    """A chat backend for tests. Replies come from `responder(request)` when given (stable
    under threads and resume), else from the scripted `replies` in order, else `default`.
    A reply may be an LLMError, which is raised."""

    def __init__(
        self,
        replies: Sequence["str | LLMError"] = (),
        default: str = "ok",
        responder: Callable[[ChatRequest], "str | LLMError"] | None = None,
        served_model: str | None = None,
    ) -> None:
        self.replies = list(replies)
        self.default = default
        self.responder = responder
        self.served_model = served_model
        self.requests: list[ChatRequest] = []
        self._lock = threading.Lock()

    def complete(self, request: ChatRequest) -> BackendReply:
        with self._lock:
            self.requests.append(request)
            if self.responder is not None:
                reply = self.responder(request)
            else:
                reply = self.replies.pop(0) if self.replies else self.default
        if isinstance(reply, LLMError):
            raise reply
        prompt_words = sum(len(m["content"].split()) for m in request.messages)
        model = self.served_model or request.model
        return BackendReply(reply, prompt_words, len(reply.split()), model)
