"""The report's view model, built from run files only (never the runner, LLM or store)."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from ragbench.golden import CATEGORIES
from ragbench.metrics.quality import question_quality
from ragbench.report.charts import BarChart, Scatter, bar_chart, fmt, pareto

DIVERGENCE_GAP = 0.5  # quality difference that makes a question a divergence
MAX_DIVERGENCES = 15
METRIC_LABELS = {
    "quality": "Qualidade",
    "faithfulness": "Fidelidade",
    "coverage": "Cobertura",
    "correct_abstention": "Abstenção correta",
    "false_abstention": "Falsa abstenção",
}
CATEGORY_LABELS = {
    "factual": "Factual",
    "multi_trecho": "Multi-trecho",
    "coloquial": "Coloquial",
    "nao_respondivel": "Não respondível",
}


def interval_text(block: Mapping[str, Any] | None) -> str:
    if not block or block.get("mean") is None:
        return "—"
    return f"{fmt(block['mean'])} [{fmt(block['low'])}; {fmt(block['high'])}]"


def headline(ranking: Mapping[str, Any]) -> str:
    comparison = ranking.get("comparison")
    order = ranking.get("order", [])
    metric = "qualidade" if ranking.get("by") == "quality" else "recall@k"
    if not comparison:
        return f"Uma única configuração avaliada: {order[0]['config_id']}." if order else "—"
    low, high = fmt(comparison["low"]), fmt(comparison["high"])
    diff = (
        f"diferença de {metric} {fmt(comparison['mean'])}, IC 95% [{low}; {high}], "
        f"{comparison['n']} perguntas"
    )
    if comparison["verdict"] == "venceu":
        return f"{comparison['first']} venceu {comparison['second']} ({diff})."
    return (f"Empate técnico entre {comparison['first']} e {comparison['second']} ({diff}: "
            "o intervalo inclui zero).")  # fmt: skip


def _quality_chart(ranking: Mapping[str, Any]) -> BarChart:
    order = ranking.get("order", [])
    top = [o["config_id"] for o in order[:1]]
    return bar_chart([(o["config_id"], o["mean"], o["low"], o["high"]) for o in order], top)


def _retrieval_chart(retrieval: Mapping[str, Any], split: str) -> BarChart:
    rows = []
    for config, splits in retrieval.items():
        block = splits.get(split, {}).get("recall", {})
        rows.append((config, block.get("mean"), block.get("low"), block.get("high")))
    rows.sort(key=lambda r: (-(r[1] if r[1] is not None else -1.0), r[0]))
    return bar_chart(rows, [rows[0][0]] if rows else [])


def _pareto(answers: Mapping[str, Any]) -> tuple[Scatter | None, str]:
    if not answers:
        return None, ""
    priced = any(a["operational"]["cost_usd"] > 0 for a in answers.values())
    label = "custo da geração (US$)" if priced else "tokens da geração (sem preço configurado)"
    points = []
    for config, a in answers.items():
        ops, quality = a["operational"], a["metrics"]["quality"]["mean"]
        cost = ops["cost_usd"] if priced else ops["generation"]["input_tokens"] + ops[
            "generation"]["output_tokens"]  # fmt: skip
        if quality is not None:
            points.append((config, float(cost), float(quality)))
    return pareto(points, label), label


def _categories(answers: Mapping[str, Any]) -> list[dict[str, Any]]:
    table = []
    for config, a in answers.items():
        cells = []
        for category in CATEGORIES:
            block = a["by_category"].get(category, {}).get("quality")
            cells.append(interval_text(block) + (f" (n={block['n']})" if block else ""))
        table.append({"config_id": config, "cells": cells})
    return table


def _divergences(
    results: Sequence[Mapping[str, Any]], first: str, second: str
) -> tuple[list[Any], int]:
    """Questions where the first two disagree, largest gap first (an error counts as the
    largest); at most MAX_DIVERGENCES, with how many more were left out."""
    by_question: dict[str, dict[str, Mapping[str, Any]]] = defaultdict(dict)
    for row in results:
        if row["config_id"] in (first, second):
            by_question[row["question_id"]][row["config_id"]] = row
    found = []
    for qid, pair in sorted(by_question.items()):
        if len(pair) < 2:
            continue
        qa, qb = question_quality(pair[first]), question_quality(pair[second])
        gap = 2.0 if qa is None or qb is None else abs(qa - qb)
        if gap >= DIVERGENCE_GAP:
            row = pair[first]
            found.append((gap, qid, {
                "question_id": qid,
                "category": CATEGORY_LABELS.get(row["category"], row["category"]),
                "question": row["question"],
                "expected": row["expected_answer"] or "(não respondível: o bot deve se abster)",
                "key_points": row["key_points"],
                "sides": [_side(pair[first], qa), _side(pair[second], qb)],
            }))  # fmt: skip
    found.sort(key=lambda f: (-f[0], f[1]))
    return [f[2] for f in found[:MAX_DIVERGENCES]], max(0, len(found) - MAX_DIVERGENCES)


def segments(passage: Mapping[str, Any], evidence: Sequence[Mapping[str, Any]]) -> list[Any]:
    """Split a passage's text into (text, is_evidence) runs, by offsets in its document."""
    start, text = passage["start"], passage["text"]
    marks = sorted(
        (max(e["start"], start) - start, min(e["end"], passage["end"]) - start)
        for e in evidence
        if e["doc"] == passage["doc"] and e["start"] < passage["end"] and e["end"] > start
    )
    runs, at = [], 0
    for lo, hi in marks:
        lo = max(lo, at)
        if lo > at:
            runs.append((text[at:lo], False))
        if hi > lo:
            runs.append((text[lo:hi], True))
            at = hi
    if at < len(text):
        runs.append((text[at:], False))
    return runs


def _side(row: Mapping[str, Any], quality: float | None) -> dict[str, Any]:
    return {
        "config_id": row["config_id"],
        "answer": row["answer"] if row["answer"] is not None else "(sem resposta)",
        "quality": fmt(quality),
        "errors": ", ".join(sorted(f"{k}: {v}" for k, v in row["errors"].items())),
        "passages": [
            {**p, "score": fmt(p["score"], 3), "segments": segments(p, row["evidence"])}
            for p in row["retrieved"]
        ],
    }


JUDGE_KINDS = {"faithfulness": "Fidelidade (por afirmação)", "coverage": "Cobertura (por item)",
               "abstention": "Abstenção"}  # fmt: skip


def _judge_reliability(
    agreement: Mapping[str, Any] | None, manifest: Mapping[str, Any]
) -> dict[str, Any] | None:
    """Per kind, never pooled: kinds differ in balance (abstention is mostly "não")."""
    if agreement is None or not agreement["kinds"]:
        return None
    same = (agreement["judge_model"] == manifest["models"]["judge"]
            and agreement["judge_prompts"] == manifest.get("judge_prompts"))  # fmt: skip
    rows = [
        {
            "kind": JUDGE_KINDS[kind],
            "agreement": interval_text(block["agreement"]),
            "kappa": interval_text(block["kappa"]),
            "n": block["n"],
            "groups": block["groups"],
            "balance": f"{fmt(block['judge_yes'] * 100, 0)}% / {fmt(block['human_yes'] * 100, 0)}%",
        }
        for kind, block in agreement["kinds"].items()
    ]
    return {
        "same_judge": same,
        "model": agreement["judge_model"],
        "rows": rows,
        "pending": agreement["pending"],
        "disagreements": len(agreement["disagreements"]),
    }


def build_view(
    manifest: Mapping[str, Any],
    summary: Mapping[str, Any],
    results: Sequence[Mapping[str, Any]],
    agreement: Mapping[str, Any] | None,
) -> dict[str, Any]:
    ranking, answers = summary["ranking"], summary["answers"]
    comparison = ranking.get("comparison") or {}
    sessions = manifest.get("sessions", [])
    return {
        "run_id": manifest["run_id"],
        "created_at": datetime.fromisoformat(manifest["created_at"]).strftime("%d/%m/%Y %H:%M UTC"),
        "stage": summary["stage"],
        "split": summary["split"],
        "questions": len(summary["question_ids"]),
        "headline": headline(ranking),
        "formula": ranking.get("formula", ""),
        "quality_chart": _quality_chart(ranking) if ranking.get("by") == "quality" else None,
        "retrieval_chart": _retrieval_chart(summary["retrieval"], summary["split"]),
        "retrieval_table": sorted(
            (c, interval_text(s.get(summary["split"], {}).get("recall")))
            for c, s in summary["retrieval"].items()
        ),
        "pareto": _pareto(answers),
        "metric_labels": METRIC_LABELS,
        "answers": {
            c: {
                "metrics": {m: interval_text(a["metrics"].get(m)) for m in METRIC_LABELS},
                "errors": a["errors"],
                "n": a["n"],
                "flagged": a["flagged"],
                "error_rate": fmt(a["error_rate"] * 100, 1),
            }
            for c, a in answers.items()
        },
        "flagged": sorted(c for c, a in answers.items() if a["flagged"]),
        "category_labels": [CATEGORY_LABELS[c] for c in CATEGORIES],
        "categories": _categories(answers),
        "divergences": _divergences(results, comparison["first"], comparison["second"])
        if comparison and ranking.get("by") == "quality"
        else ([], 0),
        "comparison": comparison,
        "judge": _judge_reliability(agreement, manifest),
        "manifest": {
            "metrics_version": manifest["metrics_version"],
            "models": manifest["models"],
            "libraries": manifest["libraries"],
            "git_sha": sessions[0]["git_sha"] if sessions else "unknown",
            "git_dirty": any(s.get("git_dirty") for s in sessions),
            "sessions": len(sessions),
            "measurement_hash": manifest["measurement_hash"],
            "grid_hash": manifest["grid_hash"],
            "shortlist": manifest["shortlist"],
        },
    }


def playground_view(
    results: Sequence[Mapping[str, Any]], order: Sequence[str]
) -> list[dict[str, Any]]:
    """Every question with each config's answer and passages, configs in ranking order:
    the static playground published with the report."""
    rank = {config: i for i, config in enumerate(order)}
    by_question: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in results:
        by_question[row["question_id"]].append(row)
    questions = []
    for qid, rows in sorted(by_question.items()):
        rows = sorted(rows, key=lambda r: (rank.get(r["config_id"], len(rank)), r["config_id"]))
        first = rows[0]
        questions.append({
            "question_id": qid,
            "category": CATEGORY_LABELS.get(first["category"], first["category"]),
            "question": first["question"],
            "expected": first["expected_answer"] or "(não respondível: o bot deve se abster)",
            "sides": [_side(r, question_quality(r)) for r in rows],
        })  # fmt: skip
    return questions
