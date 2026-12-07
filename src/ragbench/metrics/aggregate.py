"""Aggregate run rows into the summary: pure, deterministic (rows sorted before any sum).

A metric's mean is over the rows where it was scored; rows where it failed are counted
in `errors` beside it (never as 0, never dropped). `None` with no error means "not
applicable" (e.g. coverage of an unanswerable question) and counts nowhere. A config
whose rows fail more than ERROR_FLAG_RATE is flagged.
"""

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

RETRIEVAL_METRICS = ("recall", "hit", "mrr")
ANSWER_METRICS = ("faithfulness", "coverage", "correct_abstention", "false_abstention")
ERROR_FLAG_RATE = 0.05

Row = Mapping[str, Any]


def percentile(values: Sequence[float], p: float) -> float | None:
    """Nearest-rank percentile; None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _sorted(rows: Iterable[Row]) -> list[Row]:
    return sorted(rows, key=lambda r: (r["config_id"], r["question_id"]))


def summarize_retrieval(rows: Iterable[Row]) -> dict[str, dict[str, Any]]:
    """config -> split -> metric -> {mean, n}; unanswerable rows (no scores) are skipped."""
    groups: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for row in _sorted(rows):
        groups[(row["config_id"], row["split"])].append(row)
    summary: dict[str, dict[str, Any]] = defaultdict(dict)
    for (config, split), group in sorted(groups.items()):
        scored = [r["retrieval"] for r in group if r["retrieval"] is not None]
        summary[config][split] = {
            name: {"mean": _mean([s[name] for s in scored]), "n": len(scored)}
            for name in RETRIEVAL_METRICS
        }
    return dict(summary)


def _metric_block(rows: Sequence[Row], name: str) -> dict[str, Any]:
    scored = [r["scores"][name] for r in rows if r["scores"].get(name) is not None]
    errors = sum(1 for r in rows if r["errors"].get(name))
    applicable = len(scored) + errors
    return {
        "mean": _mean(scored),
        "n": len(scored),
        "errors": errors,
        "error_rate": errors / applicable if applicable else 0.0,
    }


def _metrics(rows: Sequence[Row]) -> dict[str, Any]:
    return {name: _metric_block(rows, name) for name in ANSWER_METRICS}


def _operational(rows: Sequence[Row], pricing: Mapping[str, Mapping[str, float]]) -> dict[str, Any]:
    gen = [r["generation"] for r in rows]
    judge_usages = [u["usage"] for r in rows for u in r["judges"].values() if u]
    cost = 0.0
    for g in gen:
        price = pricing.get(g.get("model") or "", {})
        cost += g["input_tokens"] * price.get("input_per_mtok", 0.0)
        cost += g["output_tokens"] * price.get("output_per_mtok", 0.0)
    gen_latency = [g["latency_ms"] for g in gen if g["latency_ms"] is not None]
    judge_latency = [sum(u["usage"]["latency_ms"] for u in r["judges"].values() if u) for r in rows]
    return {
        "generation": {
            "input_tokens": sum(g["input_tokens"] for g in gen),
            "output_tokens": sum(g["output_tokens"] for g in gen),
            "latency_p50_ms": percentile(gen_latency, 50),
            "latency_p95_ms": percentile(gen_latency, 95),
        },
        "judge": {
            "input_tokens": sum(u["input_tokens"] for u in judge_usages),
            "output_tokens": sum(u["output_tokens"] for u in judge_usages),
            "calls": sum(u["calls"] for u in judge_usages),
            "latency_p50_ms": percentile(judge_latency, 50),
            "latency_p95_ms": percentile(judge_latency, 95),
        },
        "context_chars_mean": _mean([float(r["context_chars"]) for r in rows]),
        "cost_usd": cost / 1_000_000,  # generation only; judge cost is the ruler's, not the bot's
    }


def summarize_answers(
    rows: Iterable[Row], pricing: Mapping[str, Mapping[str, float]]
) -> dict[str, dict[str, Any]]:
    """config -> {n, errors, error_rate, flagged, metrics, by_category, operational}."""
    groups: dict[str, list[Row]] = defaultdict(list)
    for row in _sorted(rows):
        groups[row["config_id"]].append(row)
    summary = {}
    for config, group in sorted(groups.items()):
        failed = sum(1 for r in group if any(r["errors"].values()))
        categories: dict[str, list[Row]] = defaultdict(list)
        for row in group:
            categories[row["category"]].append(row)
        summary[config] = {
            "n": len(group),
            "errors": failed,
            "error_rate": failed / len(group),
            "flagged": failed / len(group) > ERROR_FLAG_RATE,
            "metrics": _metrics(group),
            "by_category": {c: _metrics(rs) for c, rs in sorted(categories.items())},
            "operational": _operational(group, pricing),
        }
    return summary
