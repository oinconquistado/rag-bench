"""Summary aggregates on known values: means over scored values, errors counted apart."""

from typing import Any

import pytest

from ragbench.metrics.aggregate import (
    percentile,
    rank_answers,
    summarize_answers,
    summarize_retrieval,
)


def retrieval_row(config: str, qid: str, split: str, recall: float | None) -> dict[str, Any]:
    scores = None if recall is None else {"recall": recall, "hit": float(recall > 0), "mrr": recall}
    return {"config_id": config, "question_id": qid, "split": split, "category": "factual",
            "retrieval": scores}  # fmt: skip


def answer_row(
    qid: str, faith: float | None, faith_error: str | None = None, category: str = "factual"
) -> dict[str, Any]:
    return {
        "config_id": "c1", "question_id": qid, "category": category, "answerable": True,
        "context_chars": 1000,
        "generation": {"input_tokens": 100, "output_tokens": 20, "latency_ms": 400.0,
                       "model": "gen", "error": None},
        "judges": {"faithfulness": {"usage": {"input_tokens": 50, "output_tokens": 10,
                                              "latency_ms": 100.0, "calls": 1}}},
        "scores": {"faithfulness": faith, "coverage": 1.0, "correct_abstention": None,
                   "false_abstention": 0.0},
        "errors": {"faithfulness": faith_error} if faith_error else {},
    }  # fmt: skip


def test_retrieval_means_per_config_and_split_skip_unanswerables() -> None:
    rows = [
        retrieval_row("c1", "q1", "test", 1.0),
        retrieval_row("c1", "q2", "test", 0.5),
        retrieval_row("c1", "q3", "test", None),
        retrieval_row("c1", "q4", "dev", 0.0),
    ]
    summary = summarize_retrieval(rows)
    assert summary["c1"]["test"]["recall"]["mean"] == 0.75
    assert summary["c1"]["test"]["recall"]["n"] == 2
    assert summary["c1"]["dev"]["recall"]["mean"] == 0.0


def test_errors_are_counted_apart_from_the_mean() -> None:
    rows = [
        answer_row("q1", 1.0),
        answer_row("q2", 0.5),
        answer_row("q3", None, "judge_invalid_json"),
    ]
    faith = summarize_answers(rows, pricing={})["c1"]["metrics"]["faithfulness"]
    assert faith["mean"] == 0.75
    assert faith["n"] == 2
    assert faith["errors"] == 1
    assert faith["error_rate"] == pytest.approx(1 / 3)


def test_a_config_with_more_than_5_percent_errors_is_flagged() -> None:
    clean = [answer_row(f"q{i:02d}", 1.0) for i in range(20)]
    assert summarize_answers(clean, pricing={})["c1"]["flagged"] is False
    one_bad = [*clean[:19], answer_row("q99", None, "llm_truncated")]
    assert summarize_answers(one_bad, pricing={})["c1"]["error_rate"] == 0.05
    assert summarize_answers(one_bad, pricing={})["c1"]["flagged"] is False
    two_bad = [*clean[:18], answer_row("q98", None, "x"), answer_row("q99", None, "x")]
    assert summarize_answers(two_bad, pricing={})["c1"]["flagged"] is True


def test_not_applicable_is_neither_scored_nor_an_error() -> None:
    rows = [answer_row("q1", None), answer_row("q2", 0.0)]
    faith = summarize_answers(rows, pricing={})["c1"]["metrics"]["faithfulness"]
    assert (faith["mean"], faith["n"], faith["errors"]) == (0.0, 1, 0)


def test_categories_are_summarised_too() -> None:
    rows = [answer_row("q1", 1.0), answer_row("q2", 0.0, category="coloquial")]
    by_category = summarize_answers(rows, pricing={})["c1"]["by_category"]
    assert by_category["factual"]["faithfulness"]["mean"] == 1.0
    assert by_category["coloquial"]["faithfulness"]["mean"] == 0.0


def test_operational_metrics() -> None:
    rows = [answer_row("q1", 1.0), answer_row("q2", 1.0)]
    pricing = {"gen": {"input_per_mtok": 1.0, "output_per_mtok": 10.0}}
    ops = summarize_answers(rows, pricing=pricing)["c1"]["operational"]
    assert ops["generation"]["input_tokens"] == 200
    assert ops["judge"]["output_tokens"] == 20
    assert ops["generation"]["latency_p50_ms"] == 400.0
    assert ops["context_chars_mean"] == 1000.0
    assert ops["cost_usd"] == pytest.approx((200 * 1.0 + 40 * 10.0) / 1_000_000)


def test_the_ranking_compares_the_first_two_paired() -> None:
    rows = [answer_row(f"q{i:02d}", 1.0) for i in range(30)]
    worse = [{**answer_row(f"q{i:02d}", 0.0), "config_id": "c2"} for i in range(30)]
    ranking = rank_answers(rows + worse)
    assert [o["config_id"] for o in ranking["order"]] == ["c1", "c2"]
    assert ranking["order"][0]["mean"] == 1.0
    assert ranking["comparison"]["verdict"] == "venceu"
    assert "fidelidade" in ranking["formula"]
    tied = rank_answers(rows + [{**r, "config_id": "c2"} for r in rows])
    assert tied["comparison"]["verdict"] == "empate técnico"


def test_every_score_carries_its_interval() -> None:
    rows = [answer_row("q1", 1.0), answer_row("q2", 0.5)]
    faith = summarize_answers(rows, pricing={})["c1"]["metrics"]["faithfulness"]
    assert faith["low"] <= faith["mean"] <= faith["high"]


def test_percentile_is_nearest_rank() -> None:
    values = [float(v) for v in range(1, 101)]
    assert percentile(values, 50) == 50.0
    assert percentile(values, 95) == 95.0
    assert percentile([7.0], 95) == 7.0
    assert percentile([], 50) is None
