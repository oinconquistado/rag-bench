"""LLM judges: faithfulness, key-point coverage and abstention, through LLMClient.

A judge answers JSON validated by a Pydantic model. Invalid JSON is retried twice, each
retry a new request (the previous output and a correction appended), then becomes
`judge_invalid_json` with no score: counted, never dropped. Provider failures (LLMError)
propagate to the caller, which decides whether the run stops.
"""

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, StrictBool, ValidationError

from ragbench.config import JudgeConfig
from ragbench.errors import ErrorCode
from ragbench.generate import ABSTENTION, format_passages
from ragbench.llm import ChatRequest, Completion, LLMClient
from ragbench.prompts import load, render
from ragbench.store.base import ScoredChunk

JSON_ATTEMPTS = 3  # the first try and two retries
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


class Claim(BaseModel):
    claim: str
    supported: StrictBool


class FaithfulnessVerdict(BaseModel):
    claims: list[Claim]


class KeyPointVerdict(BaseModel):
    key_point: str
    covered: StrictBool


class CoverageVerdict(BaseModel):
    key_points: list[KeyPointVerdict]


class AbstentionVerdict(BaseModel):
    abstained: StrictBool


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    calls: int = 0  # attempts, cached or not

    def add(self, completion: Completion) -> "Usage":
        return Usage(
            self.input_tokens + completion.input_tokens,
            self.output_tokens + completion.output_tokens,
            self.latency_ms + completion.latency_ms,
            self.calls + 1,
        )


@dataclass(frozen=True)
class JudgeResult:
    score: float | None  # None: not applicable, or an error
    error: ErrorCode | None = None
    verdict: dict[str, Any] | None = None
    usage: Usage = Usage()


def abstention_scores(
    answerable: bool, abstained: bool | None
) -> tuple[float | None, float | None]:
    """(correct abstention, false abstention): the first for unanswerable questions only,
    the second for answerable ones only."""
    if abstained is None:
        return None, None
    value = 1.0 if abstained else 0.0
    return (None, value) if answerable else (value, None)


def is_exact_abstention(answer: str) -> bool:
    return answer.strip() == ABSTENTION


class Judge:
    def __init__(self, llm: LLMClient, config: JudgeConfig) -> None:
        self.llm = llm
        self._config = config

    def faithfulness(self, answer: str, hits: Sequence[ScoredChunk]) -> JudgeResult:
        if is_exact_abstention(answer):
            return JudgeResult(None)
        user = render("judge_faithfulness_user", context=format_passages(hits), answer=answer)
        verdict, error, usage = self._ask("judge_faithfulness_system", user, FaithfulnessVerdict)
        if verdict is None:
            return JudgeResult(None, error, usage=usage)
        claims = verdict.claims
        score = sum(c.supported for c in claims) / len(claims) if claims else None
        return JudgeResult(score, None, verdict.model_dump(), usage)

    def coverage(self, answer: str, key_points: Sequence[str]) -> JudgeResult:
        listed = "\n".join(f"{n}. {point}" for n, point in enumerate(key_points, 1))
        user = render("judge_coverage_user", key_points=listed, answer=answer)
        verdict, error, usage = self._ask(
            "judge_coverage_system",
            user,
            CoverageVerdict,
            valid=lambda v: len(v.key_points) == len(key_points),
        )
        if verdict is None:
            return JudgeResult(None, error, usage=usage)
        covered = sum(p.covered for p in verdict.key_points)
        return JudgeResult(covered / len(key_points), None, verdict.model_dump(), usage)

    def abstained(self, answer: str) -> JudgeResult:
        if is_exact_abstention(answer):
            return JudgeResult(1.0, None, {"abstained": True, "exact_sentence": True})
        user = render("judge_abstention_user", answer=answer)
        verdict, error, usage = self._ask("judge_abstention_system", user, AbstentionVerdict)
        if verdict is None:
            return JudgeResult(None, error, usage=usage)
        score = 1.0 if verdict.abstained else 0.0
        return JudgeResult(score, None, verdict.model_dump(), usage)

    def _ask[V: BaseModel](
        self,
        system: str,
        user: str,
        model: type[V],
        valid: Callable[[V], bool] = lambda v: True,
    ) -> tuple[V | None, ErrorCode | None, Usage]:
        messages: list[dict[str, str]] = [
            {"role": "system", "content": load(system)},
            {"role": "user", "content": user},
        ]
        usage = Usage()
        for _ in range(JSON_ATTEMPTS):
            request = ChatRequest(
                model=self._config.model,
                messages=tuple(messages),
                temperature=self._config.temperature,
                max_tokens=self._config.max_tokens,
                json_mode=self._config.json_mode,
            )
            completion = self.llm.complete(request)
            usage = usage.add(completion)
            raw = completion.text
            verdict = _parse(raw, model)
            if verdict is not None and valid(verdict):
                return verdict, None, usage
            messages += [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": load("judge_retry")},
            ]
        return None, "judge_invalid_json", usage


def _parse[V: BaseModel](raw: str, model: type[V]) -> V | None:
    fenced = _FENCE.match(raw)
    text = fenced.group(1) if fenced else raw
    try:
        return model.model_validate(json.loads(text))
    except (ValueError, ValidationError):
        return None
