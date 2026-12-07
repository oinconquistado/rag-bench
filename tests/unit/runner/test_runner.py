"""The runner end to end with fakes: stages, shortlist, budget, rows, breaker, resume."""

import json
import re
from pathlib import Path

import pytest

from ragbench.errors import RagbenchError
from ragbench.generate import ABSTENTION
from ragbench.prompts import load
from ragbench.runfiles import read_json, read_rows
from ragbench.runner import RunOptions, resume_run, start_run
from tests.fakes import FakeLLM
from tests.unit.runner.conftest import GOLDEN, failing_after, make_deps, make_grid, respond


def test_stage_1_measures_retrieval_with_no_model(world: Path) -> None:
    outcome = start_run(make_grid(world), make_deps(world, llm=False), world / "runs",
                        RunOptions(stage="retrieval"))  # fmt: skip
    assert outcome.status == "completed"
    rows = read_rows(outcome.run_dir / "retrieval.jsonl")
    assert len(rows) == 4 * 6  # 4 configs x (4 test + 2 dev questions)
    first = rows[0]
    assert set(first) >= {"config_id", "question_id", "split", "retrieved", "retrieval"}
    assert {"chunk_id", "doc", "start", "end", "score"} <= set(first["retrieved"][0])
    unanswerable = [r for r in rows if r["question_id"] == "q004"]
    assert all(r["retrieval"] is None for r in unanswerable)
    summary = read_json(outcome.run_dir / "summary.json")
    assert "fixed-120-0-k1" in summary["retrieval"]
    assert summary["answers"] == {}
    assert not (outcome.run_dir / "results.jsonl").exists()


def test_the_shortlist_comes_from_dev(world: Path) -> None:
    outcome = start_run(make_grid(world), make_deps(world), world / "runs", RunOptions())
    manifest = read_json(outcome.run_dir / "manifest.json")
    rows = read_rows(outcome.run_dir / "retrieval.jsonl")
    dev_recall = {}
    for config in {r["config_id"] for r in rows}:
        values = [r["retrieval"]["recall"] for r in rows
                  if r["config_id"] == config and r["split"] == "dev"]  # fmt: skip
        dev_recall[config] = sum(values) / len(values)
    expected = sorted(dev_recall, key=lambda c: (-dev_recall[c], c))[:2]
    assert manifest["shortlist"] == expected
    assert manifest["question_ids"] == ["q001", "q002", "q003", "q004"]


def test_nothing_reviewed_means_nothing_to_run(world: Path) -> None:
    (world / "golden.yaml").write_text(GOLDEN.replace("reviewed: true", "reviewed: false"))
    with pytest.raises(RagbenchError) as raised:
        start_run(make_grid(world), make_deps(world), world / "runs", RunOptions())
    assert raised.value.code == "golden_empty"
    assert not (world / "runs").exists()


def test_the_cost_is_stated_before_calls(world: Path) -> None:
    deps = make_deps(world)
    with pytest.raises(RagbenchError) as raised:
        start_run(make_grid(world), deps, world / "runs", RunOptions(max_calls=10))
    assert raised.value.code == "budget_exceeded"
    assert "32 calls" in str(raised.value)
    assert "fake" in str(raised.value)
    assert deps.llm is not None
    assert deps.llm.calls == 0
    assert not (world / "runs").exists()


def test_stop_at_budget_spends_up_to_it_and_stays_resumable(world: Path) -> None:
    grid = make_grid(world)
    deps = make_deps(world)
    outcome = start_run(grid, deps, world / "runs", RunOptions(max_calls=12, stop_at_budget=True))
    assert (outcome.status, outcome.code) == ("stopped", "budget_reached")
    assert 0 < outcome.units_done < outcome.units_total
    assert outcome.calls == 12
    resumed = resume_run(outcome.run_dir, grid, deps, RunOptions(max_calls=100))
    assert (resumed.status, resumed.units_done) == ("completed", 8)


def test_resume_states_and_bounds_the_remaining_cost(world: Path) -> None:
    grid = make_grid(world)
    stopped = start_run(grid, make_deps(world, failing_after(9)), world / "runs", RunOptions())
    deps = make_deps(world)
    with pytest.raises(RagbenchError) as raised:
        resume_run(stopped.run_dir, grid, deps, RunOptions(max_calls=4))
    assert raised.value.code == "budget_exceeded"
    assert deps.llm is not None
    assert deps.llm.calls == 0


def test_the_call_budget_is_a_hard_limit_even_with_json_retries(world: Path) -> None:
    def invalid_judges(request):  # type: ignore[no-untyped-def]
        text = respond(request)
        if text.startswith("{"):
            return "não é json"
        return f"{text} {request.messages[-1]['content'][-40:]}"  # distinct per question

    deps = make_deps(world, FakeLLM(responder=invalid_judges))
    outcome = start_run(make_grid(world), deps, world / "runs",
                        RunOptions(max_calls=13, stop_at_budget=True))  # fmt: skip
    assert outcome.status == "stopped"
    assert outcome.code == "budget_reached"
    assert outcome.calls <= 13


def test_one_row_per_question_and_config(world: Path) -> None:
    outcome = start_run(make_grid(world), make_deps(world), world / "runs", RunOptions())
    rows = read_rows(outcome.run_dir / "results.jsonl")
    assert len(rows) == outcome.units_total == 8
    answered = next(r for r in rows if r["question_id"] == "q001")
    assert answered["answer"] == "Sim, conforme o trecho [1]."
    assert answered["citations"] == [1]
    assert answered["scores"]["faithfulness"] == 0.5
    assert answered["scores"]["coverage"] == 0.5
    assert answered["scores"]["false_abstention"] == 0.0
    assert answered["generation"]["latency_ms"] == 250.0
    assert answered["judges"]["coverage"]["verdict"]["key_points"][0]["covered"] is True
    refused = next(r for r in rows if r["question_id"] == "q004")
    assert refused["scores"]["correct_abstention"] == 1.0
    assert refused["scores"]["faithfulness"] is None
    assert refused["judges"]["coverage"] is None


def test_the_summary_ranks_with_intervals(world: Path) -> None:
    outcome = start_run(make_grid(world), make_deps(world), world / "runs", RunOptions())
    summary = read_json(outcome.run_dir / "summary.json")
    ranking = summary["ranking"]
    assert ranking["by"] == "quality"
    assert len(ranking["order"]) == 2
    assert ranking["comparison"]["verdict"] in {"venceu", "empate técnico"}
    rows = read_rows(outcome.run_dir / "results.jsonl")
    passage = rows[0]["retrieved"][0]
    assert passage["text"]
    assert "covers_evidence" in passage


def _behaviour(abstain: bool):  # type: ignore[no-untyped-def]
    """A bot that always (or never) abstains, judged by a lenient coverage judge."""

    def responder(request):  # type: ignore[no-untyped-def]
        system, last = request.messages[0]["content"], request.messages[-1]["content"]
        if system == load("generate_system"):
            return ABSTENTION if abstain else "Sim, conforme o trecho [1]."
        if system != load("judge_coverage_system"):
            return respond(request)
        points = re.findall(r"^\d+\. (.+)$", last, re.MULTILINE)
        return json.dumps({"key_points": [{"key_point": p, "covered": True} for p in points]})

    return FakeLLM(responder=responder)


def _quality(world: Path, abstain: bool) -> dict:  # type: ignore[type-arg]
    deps = make_deps(world, _behaviour(abstain))
    outcome = start_run(make_grid(world), deps, world / "runs", RunOptions())
    summary = read_json(outcome.run_dir / "summary.json")
    return next(iter(summary["answers"].values()))["metrics"]["quality"]  # type: ignore[no-any-return]


def test_a_bot_that_always_abstains_scores_only_the_unanswerable(world: Path) -> None:
    quality = _quality(world, abstain=True)
    assert quality["mean"] == 0.25  # 3 answerable at 0, 1 unanswerable at 1
    assert quality["errors"] == 0


def test_a_bot_that_never_abstains_loses_the_unanswerable(world: Path) -> None:
    quality = _quality(world, abstain=False)
    assert quality["mean"] == 0.5625  # 3 x mean(faithfulness 0.5, coverage 1), 1 x 0
    assert quality["errors"] == 0


def test_a_content_failure_is_written_as_a_code(world: Path) -> None:
    def respond_badly(request):  # type: ignore[no-untyped-def]
        text = respond(request)
        return "não é json" if text.startswith('{"claims"') else text

    deps = make_deps(world, FakeLLM(responder=respond_badly))
    outcome = start_run(make_grid(world), deps, world / "runs", RunOptions())
    rows = read_rows(outcome.run_dir / "results.jsonl")
    answered = next(r for r in rows if r["question_id"] == "q001")
    assert answered["errors"] == {"faithfulness": "judge_invalid_json"}
    summary = read_json(outcome.run_dir / "summary.json")
    config = summary["answers"][answered["config_id"]]
    assert config["metrics"]["faithfulness"]["errors"] == 3
    assert config["flagged"] is True


def test_a_failing_provider_stops_the_run_cleanly(world: Path) -> None:
    outcome = start_run(make_grid(world), make_deps(world, failing_after(9)), world / "runs",
                        RunOptions())  # fmt: skip
    assert (outcome.status, outcome.code) == ("stopped", "llm_server_error")
    assert 0 < outcome.units_done < outcome.units_total
    assert not (outcome.run_dir / "summary.json").exists()
    manifest = read_json(outcome.run_dir / "manifest.json")
    assert manifest["sessions"][-1]["code"] == "llm_server_error"


@pytest.mark.parametrize("concurrency", [1, 4])
def test_a_resumed_run_equals_a_continuous_one(world: Path, concurrency: int) -> None:
    grid = make_grid(world, limits={"concurrency": concurrency, "max_calls": 1000,
                                    "breaker_failures": 2})  # fmt: skip
    continuous_deps = make_deps(world, cache="cache-a")
    continuous = start_run(grid, continuous_deps, world / "runs-a", RunOptions())

    first = make_deps(world, failing_after(9), cache="cache-b")
    stopped = start_run(grid, first, world / "runs-b", RunOptions())
    second = make_deps(world, cache="cache-b")
    assert stopped.status == "stopped"
    assert 0 < stopped.units_done < stopped.units_total
    resumed = resume_run(stopped.run_dir, grid, second, RunOptions())

    assert resumed.status == "completed"
    assert first.llm is not None
    assert first.llm.calls == 9
    assert (stopped.run_dir / "summary.json").read_bytes() == (
        continuous.run_dir / "summary.json"
    ).read_bytes()
    assert continuous_deps.llm
    assert first.llm
    assert second.llm
    assert first.llm.calls + second.llm.calls == continuous_deps.llm.calls


def test_resume_refuses_a_different_measurement(world: Path) -> None:
    grid = make_grid(world)
    outcome = start_run(grid, make_deps(world, failing_after(5)), world / "runs", RunOptions())
    changed = make_grid(world, coverage_threshold=0.6)
    with pytest.raises(RagbenchError) as raised:
        resume_run(outcome.run_dir, changed, make_deps(world), RunOptions())
    assert raised.value.code == "run_mismatch"


def test_a_truncated_last_line_is_tolerated(world: Path) -> None:
    grid = make_grid(world)
    outcome = start_run(grid, make_deps(world, failing_after(9)), world / "runs", RunOptions())
    results = outcome.run_dir / "results.jsonl"
    done = len(read_rows(results))
    with results.open("a", encoding="utf-8") as handle:
        handle.write('{"config_id": "fixed-1')
    resumed = resume_run(outcome.run_dir, grid, make_deps(world), RunOptions())
    assert resumed.status == "completed"
    assert done < len(read_rows(results)) == 8
