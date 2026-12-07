"""The one LLM client: cache, bounded retries, Retry-After, error codes, token counts."""

import itertools
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest

from ragbench.llm import ChatRequest, LLMClient, LLMError, OpenAIChatBackend
from tests.fakes import FakeLLM

REQUEST = ChatRequest(
    model="gen", messages=({"role": "user", "content": "posso devolver?"},), temperature=0.0
)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

    def __call__(self) -> float:
        self.now += 0.25
        return self.now


def client(backend: FakeLLM, tmp_path: Path, clock: Clock | None = None) -> LLMClient:
    clock = clock or Clock()
    return LLMClient(backend, tmp_path / "llm.sqlite", sleep=clock.sleep, clock=clock)


def test_the_same_request_twice_costs_one_call(tmp_path: Path) -> None:
    backend = FakeLLM(["Sim, em 7 dias [1]."])
    first = client(backend, tmp_path).complete(REQUEST)
    second = client(backend, tmp_path).complete(REQUEST)

    assert len(backend.requests) == 1
    assert (first.cached, second.cached) == (False, True)
    assert second.text == first.text
    assert (second.input_tokens, second.output_tokens) == (first.input_tokens, first.output_tokens)
    assert second.latency_ms == first.latency_ms


def test_the_served_model_is_recorded_and_cached(tmp_path: Path) -> None:
    backend = FakeLLM(["ok"], served_model="gen-002")
    assert client(backend, tmp_path).complete(REQUEST).model == "gen-002"
    assert client(FakeLLM(), tmp_path).complete(REQUEST).model == "gen-002"


def test_only_provider_calls_are_counted(tmp_path: Path) -> None:
    llm = client(FakeLLM(), tmp_path)
    llm.complete(REQUEST)
    llm.complete(REQUEST)
    assert llm.calls == 1


def test_requests_are_paced(tmp_path: Path) -> None:
    clock = Clock()
    starts: list[float] = []

    def responder(request: ChatRequest) -> str:
        starts.append(clock.now)
        return request.messages[0]["content"]

    llm = LLMClient(FakeLLM(responder=responder), tmp_path / "llm.sqlite",
                    requests_per_minute=30, sleep=clock.sleep, clock=clock)  # fmt: skip
    for text in ("a", "b", "c"):
        llm.complete(ChatRequest("gen", ({"role": "user", "content": text},), temperature=0.0))

    assert all(later - earlier >= 2.0 for earlier, later in itertools.pairwise(starts))


def test_concurrent_identical_requests_reach_the_provider_once(tmp_path: Path) -> None:
    gate = threading.Event()

    def responder(request: ChatRequest) -> str:
        gate.wait(timeout=5)
        return "uma vez"

    backend = FakeLLM(responder=responder)
    llm = LLMClient(backend, tmp_path / "llm.sqlite", concurrency=4)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(llm.complete, REQUEST) for _ in range(2)]
        gate.set()
        texts = [f.result(timeout=5).text for f in futures]
    assert texts == ["uma vez", "uma vez"]
    assert len(backend.requests) == 1


def test_a_call_budget_is_never_exceeded(tmp_path: Path) -> None:
    llm = client(FakeLLM(), tmp_path)
    llm.limit_calls(2)
    for text in ("a", "b"):
        llm.complete(ChatRequest("gen", ({"role": "user", "content": text},), temperature=0.0))
    with pytest.raises(LLMError, match="budget_reached"):
        llm.complete(ChatRequest("gen", ({"role": "user", "content": "c"},), temperature=0.0))
    assert llm.calls == 2
    assert llm.complete(REQUEST.__class__("gen", ({"role": "user", "content": "a"},), 0.0)).cached


def test_a_different_parameter_is_a_different_request(tmp_path: Path) -> None:
    backend = FakeLLM()
    llm = client(backend, tmp_path)
    llm.complete(REQUEST)
    llm.complete(ChatRequest(REQUEST.model, REQUEST.messages, temperature=0.7))
    assert len(backend.requests) == 2


def test_a_rate_limited_provider_is_retried_honouring_retry_after(tmp_path: Path) -> None:
    clock = Clock()
    backend = FakeLLM([LLMError("llm_rate_limited", retry_after=7.0), "Sim."])
    completion = client(backend, tmp_path, clock).complete(REQUEST)

    assert completion.text == "Sim."
    assert clock.slept == [7.0]
    assert completion.input_tokens > 0
    assert completion.output_tokens == 1
    assert completion.latency_ms > 0


def test_retry_waits_grow_exponentially_and_are_bounded(tmp_path: Path) -> None:
    clock = Clock()
    errors = [LLMError("llm_rate_limited", retry_after=600.0)] + [
        LLMError("llm_timeout") for _ in range(2)
    ]
    client(FakeLLM([*errors, "ok"]), tmp_path, clock).complete(REQUEST)
    assert clock.slept == [60.0, 2.0, 4.0]


def test_a_provider_that_keeps_failing_gives_an_error_code(tmp_path: Path) -> None:
    backend = FakeLLM([LLMError("llm_server_error") for _ in range(10)])
    with pytest.raises(LLMError) as raised:
        client(backend, tmp_path).complete(REQUEST)
    assert raised.value.code == "llm_server_error"
    assert str(raised.value) == "llm_server_error"
    assert len(backend.requests) == 4


def test_a_bad_request_is_not_retried(tmp_path: Path) -> None:
    backend = FakeLLM([LLMError("llm_bad_request"), "never"])
    with pytest.raises(LLMError, match="llm_bad_request"):
        client(backend, tmp_path).complete(REQUEST)
    assert len(backend.requests) == 1


def test_failures_are_not_cached(tmp_path: Path) -> None:
    with pytest.raises(LLMError):
        client(FakeLLM([LLMError("llm_bad_request")]), tmp_path).complete(REQUEST)
    backend = FakeLLM(["agora sim"])
    assert client(backend, tmp_path).complete(REQUEST).text == "agora sim"


def openai_backend(handler: Any) -> OpenAIChatBackend:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAIChatBackend("https://api.example/v1", "secret-key", http_client=http)


def test_the_openai_backend_sends_the_request_and_reads_usage() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "gen",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "Sim [1]."}}],
            "usage": {"prompt_tokens": 42, "completion_tokens": 3, "total_tokens": 45},
        })  # fmt: skip

    request = ChatRequest("gen", REQUEST.messages, temperature=0.0, max_tokens=64, json_mode=True)
    reply = openai_backend(handler).complete(request)

    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("Sim [1].", 42, 3)
    assert reply.model == "gen"
    assert seen["model"] == "gen"
    assert seen["temperature"] == 0.0
    assert seen["max_tokens"] == 64
    assert seen["response_format"] == {"type": "json_object"}


def reply(choices: list[dict[str, Any]]) -> httpx.Response:
    return httpx.Response(200, json={
        "id": "x", "object": "chat.completion", "created": 0, "model": "gen", "choices": choices,
        "usage": {"prompt_tokens": 42, "completion_tokens": 512, "total_tokens": 554},
    })  # fmt: skip


@pytest.mark.parametrize(
    ("choices", "code"),
    [
        ([], "llm_empty_answer"),
        ([{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": None}}],
         "llm_empty_answer"),
        ([{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": " "}}],
         "llm_empty_answer"),
        ([{"index": 0, "finish_reason": "length",
           "message": {"role": "assistant", "content": "Sim, o prazo"}}], "llm_truncated"),
    ],
)  # fmt: skip
def test_a_reply_that_is_not_an_answer_becomes_a_code(
    choices: list[dict[str, Any]], code: str
) -> None:
    with pytest.raises(LLMError) as raised:
        openai_backend(lambda request: reply(choices)).complete(REQUEST)
    assert raised.value.code == code


def test_an_unset_max_tokens_is_not_sent() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        message = {"role": "assistant", "content": "ok"}
        return reply([{"index": 0, "finish_reason": "stop", "message": message}])

    openai_backend(handler).complete(REQUEST)
    assert "max_tokens" not in seen
    assert "response_format" not in seen


@pytest.mark.parametrize(
    ("status", "code"),
    [(429, "llm_rate_limited"), (500, "llm_server_error"), (503, "llm_server_error"),
     (400, "llm_bad_request"), (401, "llm_auth"), (404, "llm_bad_request")],
)  # fmt: skip
def test_provider_errors_become_codes(status: int, code: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = {"error": {"message": "echo: posso devolver?"}}
        return httpx.Response(status, json=body, headers={"retry-after": "7"})

    with pytest.raises(LLMError) as raised:
        openai_backend(handler).complete(REQUEST)
    assert raised.value.code == code
    assert "posso devolver" not in str(raised.value)
    if code == "llm_rate_limited":
        assert raised.value.retry_after == 7.0


def test_a_timeout_becomes_a_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMError, match="llm_timeout"):
        openai_backend(handler).complete(REQUEST)
