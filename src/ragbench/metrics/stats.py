"""Bootstrap over questions: 95% intervals and paired comparisons. Pure, seeded.

Percentile method: resample the questions with replacement `resamples` times, take the
mean each time, and read the 2.5th and 97.5th percentiles of those means.
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

RESAMPLES = 1000
CONFIDENCE = 0.95
Verdict = Literal["venceu", "empate técnico"]


@dataclass(frozen=True)
class Interval:
    mean: float
    low: float
    high: float
    n: int


@dataclass(frozen=True)
class Comparison:
    mean: float  # mean of (a - b) over questions both scored
    low: float
    high: float
    n: int
    verdict: Verdict


def _means(values: Sequence[float], seed: int, resamples: int) -> list[float]:
    rng = random.Random(seed)  # noqa: S311 - resampling, not cryptography
    n = len(values)
    return sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples))


def bootstrap(values: Sequence[float], seed: int, resamples: int = RESAMPLES) -> Interval | None:
    if not values:
        return None
    means = _means(values, seed, resamples)
    tail = (1 - CONFIDENCE) / 2
    low = means[int(tail * resamples)]
    high = means[min(resamples - 1, int((1 - tail) * resamples))]
    mean = sum(values) / len(values)
    return Interval(mean, min(low, mean), max(high, mean), len(values))


def compare(
    a: Mapping[str, float], b: Mapping[str, float], seed: int, resamples: int = RESAMPLES
) -> Comparison:
    """Paired bootstrap of a - b over the questions both scored. A difference whose
    interval includes zero is a tie ("empate técnico"), never a win."""
    common = sorted(set(a) & set(b))
    diffs = [a[q] - b[q] for q in common]
    interval = bootstrap(diffs, seed, resamples) or Interval(0.0, 0.0, 0.0, 0)
    verdict: Verdict = "empate técnico" if interval.low <= 0 <= interval.high else "venceu"
    return Comparison(interval.mean, interval.low, interval.high, interval.n, verdict)
