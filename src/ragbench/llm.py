"""The one LLM client: every chat call goes through `LLMClient`.

It owns the content-addressed response cache, bounded retries with exponential backoff
(honouring Retry-After), a concurrency semaphore, token counts and latency. Providers
(Gemini, OpenAI, any remote OpenAI-compatible API) differ only by base URL and key.
"""

import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import httpx2 as httpx
import openai

from ragbench.errors import ErrorCode, RagbenchError

TIMEOUT_SECONDS = 120.0
RETRYABLE: frozenset[ErrorCode] = frozenset(
    {"llm_rate_limited", "llm_timeout", "llm_server_error", "llm_connection"}
)


class LLMError(RagbenchError):
    def __init__(self, code: ErrorCode, retry_after: float | None = None) -> None:
        super().__init__(code)
        self.retry_after = retry_after


@dataclass(frozen=True)
class ChatRequest:
    model: str
    messages: tuple[dict[str, str], ...]
    temperature: float
    max_tokens: int | None = None
    json_mode: bool = False

    def key(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class BackendReply:
    text: str
    input_tokens: int
    output_tokens: int
    model: str  # the model that actually served the request (providers reroute ids)


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: float  # of the call that produced it (kept when served from cache)
    cached: bool
    model: str


class ChatBackend(Protocol):
    def complete(self, request: ChatRequest) -> BackendReply:
        """Return the reply or raise LLMError."""
        ...


class OpenAIChatBackend:
    """Chat completions on any OpenAI-compatible endpoint; failures become error codes."""

    def __init__(
        self, base_url: str, api_key: str, http_client: httpx.Client | None = None
    ) -> None:
        self._client = openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=TIMEOUT_SECONDS,
            max_retries=0,  # LLMClient retries, so waits are bounded and observable
            http_client=http_client,
        )

    def complete(self, request: ChatRequest) -> BackendReply:
        try:
            response = self._client.chat.completions.create(
                model=request.model,
                messages=list(request.messages),  # type: ignore[arg-type]
                temperature=request.temperature,
                max_tokens=request.max_tokens if request.max_tokens is not None else openai.omit,
                response_format={"type": "json_object"} if request.json_mode else openai.omit,
            )
        except openai.APIError as error:
            raise _to_llm_error(error) from None
        if not response.choices:
            raise LLMError("llm_empty_answer")
        choice = response.choices[0]
        if choice.finish_reason == "length":
            raise LLMError("llm_truncated")  # e.g. reasoning used up max_tokens
        text = choice.message.content or ""
        if not text.strip():
            raise LLMError("llm_empty_answer")
        usage = response.usage
        return BackendReply(
            text,
            usage.prompt_tokens if usage else 0,
            usage.completion_tokens if usage else 0,
            response.model or request.model,
        )


def _to_llm_error(error: openai.APIError) -> LLMError:
    if isinstance(error, openai.APITimeoutError):
        return LLMError("llm_timeout")
    if isinstance(error, openai.APIConnectionError):
        return LLMError("llm_connection")
    if isinstance(error, openai.RateLimitError):
        return LLMError("llm_rate_limited", _retry_after(error.response.headers))
    if isinstance(error, openai.AuthenticationError | openai.PermissionDeniedError):
        return LLMError("llm_auth")
    if isinstance(error, openai.APIStatusError) and error.status_code >= 500:
        return LLMError("llm_server_error")
    return LLMError("llm_bad_request")


def _retry_after(headers: httpx.Headers) -> float | None:
    try:
        return float(headers.get("retry-after", ""))
    except ValueError:
        return None


class LLMClient:
    def __init__(
        self,
        backend: ChatBackend,
        cache_path: Path,
        *,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
        max_wait_seconds: float = 60.0,
        concurrency: int = 4,
        requests_per_minute: float | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._backend = backend
        self._max_retries = max_retries
        self._backoff = backoff_seconds
        self._max_wait = max_wait_seconds
        self._slots = threading.BoundedSemaphore(concurrency)
        self._sleep = sleep
        self._clock = clock
        self._lock = threading.Lock()
        self._interval = 60.0 / requests_per_minute if requests_per_minute else 0.0
        self._pace_lock = threading.Lock()
        self._last_start: float | None = None
        self.calls = 0  # requests the provider answered (cache hits excluded)
        self._budget: int | None = None
        self._reserved = 0  # calls in flight, counted against the budget
        self._inflight: dict[str, threading.Lock] = {}
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(cache_path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS completions (key TEXT PRIMARY KEY, text TEXT,"
            " input_tokens INTEGER, output_tokens INTEGER, latency_ms REAL, model TEXT)"
        )

    def limit_calls(self, calls: int) -> None:
        """From now on, allow at most `calls` more provider calls (cache hits are free)."""
        with self._lock:
            self._budget = self.calls + calls

    def complete(self, request: ChatRequest) -> Completion:
        key = request.key()
        with self._lock:
            key_lock = self._inflight.setdefault(key, threading.Lock())
        with key_lock:  # identical concurrent requests: one provider call, the rest hit cache
            cached = self._cached(key)
            if cached:
                return cached
            completion = self._call(request)
            self._store(key, completion)
            return completion

    def _cached(self, key: str) -> Completion | None:
        with self._lock:
            row = self._db.execute(
                "SELECT text, input_tokens, output_tokens, latency_ms, model FROM completions"
                " WHERE key = ?",
                (key,),
            ).fetchone()
        if not row:
            return None
        return Completion(row[0], row[1], row[2], row[3], cached=True, model=row[4])

    def _store(self, key: str, completion: Completion) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO completions VALUES (?, ?, ?, ?, ?, ?)",
                (key, completion.text, completion.input_tokens, completion.output_tokens,
                 completion.latency_ms, completion.model),
            )  # fmt: skip

    def _reserve(self) -> None:
        with self._lock:
            if self._budget is not None and self.calls + self._reserved >= self._budget:
                raise LLMError("budget_reached")
            self._reserved += 1

    def _call(self, request: ChatRequest) -> Completion:
        for attempt in range(self._max_retries + 1):
            try:
                self._reserve()
                try:
                    with self._slots:
                        self._pace()
                        started = self._clock()
                        reply = self._backend.complete(request)
                        latency_ms = (self._clock() - started) * 1000
                finally:
                    with self._lock:
                        self._reserved -= 1
                with self._lock:
                    self.calls += 1
                return Completion(
                    reply.text,
                    reply.input_tokens,
                    reply.output_tokens,
                    latency_ms,
                    cached=False,
                    model=reply.model,
                )
            except LLMError as error:
                if error.code not in RETRYABLE or attempt == self._max_retries:
                    raise
                wait = error.retry_after or self._backoff * 2**attempt
                self._sleep(min(wait, self._max_wait))
        raise AssertionError("unreachable")  # pragma: no cover

    def _pace(self) -> None:
        """Space request starts at least 60/requests_per_minute seconds apart."""
        if not self._interval:
            return
        with self._pace_lock:
            if self._last_start is not None:
                wait = self._last_start + self._interval - self._clock()
                if wait > 0:
                    self._sleep(wait)
            self._last_start = self._clock()
