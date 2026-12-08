"""How far the judge agrees with a human: percent agreement and Cohen's kappa. Pure, seeded.

Items of one question (claims, key points, the same question under several configs) are
not independent, so intervals resample questions, not items.
"""

import random
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ragbench.metrics.stats import CONFIDENCE, RESAMPLES


@dataclass(frozen=True)
class Pair:
    group: str  # the question the item belongs to
    judge: bool
    human: bool


def percent_agreement(pairs: Sequence[Pair]) -> float | None:
    return sum(p.judge == p.human for p in pairs) / len(pairs) if pairs else None


def cohen_kappa(pairs: Sequence[Pair]) -> float | None:
    """(po - pe) / (1 - pe). Undefined (None) when chance agreement is total: both raters
    used a single, identical class."""
    if not pairs:
        return None
    n = len(pairs)
    po = sum(p.judge == p.human for p in pairs) / n
    judge_yes = sum(p.judge for p in pairs) / n
    human_yes = sum(p.human for p in pairs) / n
    pe = judge_yes * human_yes + (1 - judge_yes) * (1 - human_yes)
    return None if pe == 1 else (po - pe) / (1 - pe)


def _cluster_interval(
    groups: Sequence[Sequence[Pair]],
    statistic: Callable[[Sequence[Pair]], float | None],
    seed: int,
) -> dict[str, Any]:
    flat = [p for g in groups for p in g]
    mean = statistic(flat)
    if mean is None:
        return {"mean": None, "low": None, "high": None}
    rng = random.Random(seed)  # noqa: S311 - resampling, not cryptography
    values = []
    for _ in range(RESAMPLES):
        drawn = [p for _ in groups for p in groups[rng.randrange(len(groups))]]
        value = statistic(drawn)
        if value is not None:
            values.append(value)
    if len(values) < RESAMPLES // 2:  # too few defined resamples to bound it
        return {"mean": mean, "low": None, "high": None}
    values.sort()
    tail = (1 - CONFIDENCE) / 2
    low = values[int(tail * len(values))]
    high = values[min(len(values) - 1, int((1 - tail) * len(values)))]
    return {"mean": mean, "low": min(low, mean), "high": max(high, mean)}


def agreement(pairs: Sequence[Pair], seed: int) -> dict[str, Any]:
    by_group: dict[str, list[Pair]] = defaultdict(list)
    for pair in pairs:
        by_group[pair.group].append(pair)
    groups = [by_group[g] for g in sorted(by_group)]
    n = len(pairs)
    return {
        "n": n,
        "groups": len(groups),
        "judge_yes": sum(p.judge for p in pairs) / n if n else None,
        "human_yes": sum(p.human for p in pairs) / n if n else None,
        "agreement": _cluster_interval(groups, percent_agreement, seed),
        "kappa": _cluster_interval(groups, cohen_kappa, seed),
    }
