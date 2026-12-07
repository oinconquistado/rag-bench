"""The one LLM client: every chat call goes through `LLMClient`.

It owns the content-addressed response cache, bounded retries with exponential backoff
(honouring Retry-After), a concurrency semaphore, token counts and latency. Providers
(Gemini, OpenAI, Ollama, any OpenAI-compatible API) differ only by base URL.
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
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: float  # of the call that produced it (kept when served from cache)
    cached: bool


class ChatBackend(Protocol):
    def complete(self, request: ChatRequest) -> tuple[str, int, int]:
        """Return (text, input tokens, output tokens) or raise LLMError."""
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

    def complete(self, request: ChatRequest) -> tuple[str, int, int]:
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
        return text, usage.prompt_tokens if usage else 0, usage.completion_tokens if usage else 0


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
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(cache_path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS completions (key TEXT PRIMARY KEY, text TEXT,"
            " input_tokens INTEGER, output_tokens INTEGER, latency_ms REAL)"
        )

    def complete(self, request: ChatRequest) -> Completion:
        key = request.key()
        with self._lock:
            row = self._db.execute(
                "SELECT text, input_tokens, output_tokens, latency_ms FROM completions"
                " WHERE key = ?",
                (key,),
            ).fetchone()
        if row:
            return Completion(row[0], row[1], row[2], row[3], cached=True)
        completion = self._call(request)
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR IGNORE INTO completions VALUES (?, ?, ?, ?, ?)",
                (key, completion.text, completion.input_tokens, completion.output_tokens,
                 completion.latency_ms),
            )  # fmt: skip
        return completion

    def _call(self, request: ChatRequest) -> Completion:
        for attempt in range(self._max_retries + 1):
            try:
                with self._slots:
                    started = self._clock()
                    text, tokens_in, tokens_out = self._backend.complete(request)
                    latency_ms = (self._clock() - started) * 1000
                return Completion(text, tokens_in, tokens_out, latency_ms, cached=False)
            except LLMError as error:
                if error.code not in RETRYABLE or attempt == self._max_retries:
                    raise
                wait = error.retry_after or self._backoff * 2**attempt
                self._sleep(min(wait, self._max_wait))
        raise AssertionError("unreachable")  # pragma: no cover
