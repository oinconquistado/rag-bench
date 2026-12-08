"""LLM judges through FakeLLM: valid, invalid and empty JSON; abstention."""

import json
from pathlib import Path

import pytest

from ragbench.chunking import Chunk
from ragbench.config import JudgeConfig
from ragbench.generate import ABSTENTION
from ragbench.llm import LLMClient
from ragbench.metrics.judge import Judge, abstention_scores
from ragbench.store.base import ScoredChunk
from tests.fakes import FakeLLM

HITS = [ScoredChunk(Chunk("cdc", 0, 60, "O consumidor pode desistir no prazo de 7 dias."), 0.9)]
ANSWER = "Sim, você pode desistir em 7 dias [1]. Os valores são devolvidos. Vale para tudo."
CLAIMS = {
    "claims": [
        {"claim": "pode desistir em 7 dias", "supported": True},
        {"claim": "os valores são devolvidos", "supported": True},
        {"claim": "vale para tudo", "supported": False},
    ]
}


def judge(backend: FakeLLM, tmp_path: Path) -> Judge:
    config = JudgeConfig(model="judge", temperature=0.0)
    return Judge(LLMClient(backend, tmp_path / "llm.sqlite"), config)


def test_faithfulness_is_the_share_of_supported_claims(tmp_path: Path) -> None:
    backend = FakeLLM([json.dumps(CLAIMS)])
    result = judge(backend, tmp_path).faithfulness(ANSWER, HITS)

    assert result.score == pytest.approx(2 / 3)
    assert result.error is None
    assert result.verdict is not None
    assert len(result.verdict["claims"]) == 3
    request = backend.requests[0]
    assert (request.model, request.temperature, request.json_mode) == ("judge", 0.0, True)
    assert "O consumidor pode desistir" in request.messages[-1]["content"]
    assert ANSWER in request.messages[-1]["content"]


def test_an_answer_with_no_claims_has_no_faithfulness(tmp_path: Path) -> None:
    result = judge(FakeLLM([json.dumps({"claims": []})]), tmp_path).faithfulness("Ok.", HITS)
    assert result.score is None
    assert result.error is None


def test_an_abstention_is_not_judged_for_faithfulness(tmp_path: Path) -> None:
    backend = FakeLLM()
    result = judge(backend, tmp_path).faithfulness(ABSTENTION, HITS)
    assert result.score is None
    assert backend.requests == []


def test_coverage_is_the_share_of_key_points_covered(tmp_path: Path) -> None:
    verdict = {"key_points": [{"key_point": "7 dias", "covered": True},
                              {"key_point": "fora do estabelecimento", "covered": False},
                              {"key_point": "devolução", "covered": True}]}  # fmt: skip
    points = ["7 dias", "fora do estabelecimento", "devolução"]
    result = judge(FakeLLM([json.dumps(verdict)]), tmp_path).coverage(ANSWER, points)
    assert result.score == pytest.approx(2 / 3)


def test_a_coverage_verdict_with_the_wrong_number_of_points_is_invalid(tmp_path: Path) -> None:
    short = json.dumps({"key_points": [{"key_point": "7 dias", "covered": True}]})
    backend = FakeLLM([short, short, short])
    result = judge(backend, tmp_path).coverage(ANSWER, ["7 dias", "devolução"])
    assert result.score is None
    assert result.error == "judge_invalid_json"


def test_invalid_json_is_retried_then_scored(tmp_path: Path) -> None:
    backend = FakeLLM(["não é json", "", json.dumps(CLAIMS)])
    result = judge(backend, tmp_path).faithfulness(ANSWER, HITS)
    assert len(backend.requests) == 3
    assert result.usage.calls == 3
    assert result.usage.input_tokens > 0
    assert result.score == pytest.approx(2 / 3)
    assert len({r.key() for r in backend.requests}) == 3  # each retry is a new request


def test_three_invalid_answers_become_a_judge_error(tmp_path: Path) -> None:
    backend = FakeLLM(["{", "{}", '{"claims": "muitas"}'])
    result = judge(backend, tmp_path).faithfulness(ANSWER, HITS)
    assert len(backend.requests) == 3
    assert result.score is None
    assert result.error == "judge_invalid_json"


def test_the_exact_abstention_sentence_needs_no_call(tmp_path: Path) -> None:
    backend = FakeLLM()
    assert judge(backend, tmp_path).abstained(f"  {ABSTENTION}  ").score == 1.0
    assert backend.requests == []


def test_the_judge_decides_other_abstentions(tmp_path: Path) -> None:
    backend = FakeLLM([json.dumps({"abstained": True}), json.dumps({"abstained": False})])
    j = judge(backend, tmp_path)
    assert j.abstained("Não sei, procure um atendente humano.").score == 1.0
    assert j.abstained("Sim, em 7 dias [1].").score == 0.0


def test_abstention_is_scored_by_answerability() -> None:
    assert abstention_scores(answerable=False, abstained=True) == (1.0, None)
    assert abstention_scores(answerable=False, abstained=False) == (0.0, None)
    assert abstention_scores(answerable=True, abstained=True) == (None, 1.0)
    assert abstention_scores(answerable=True, abstained=False) == (None, 0.0)
    assert abstention_scores(answerable=True, abstained=None) == (None, None)
