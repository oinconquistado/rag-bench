"""Bootstrap intervals and paired comparisons: known differences, ties, determinism."""

import random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ragbench.metrics.stats import bootstrap, compare

values = st.lists(st.floats(min_value=0, max_value=1, allow_nan=False), min_size=1, max_size=60)


@given(values)
def test_the_interval_contains_the_mean(xs: list[float]) -> None:
    interval = bootstrap(xs, seed=42, resamples=200)
    assert interval.low - 1e-12 <= interval.mean <= interval.high + 1e-12
    assert interval.n == len(xs)


def test_the_same_seed_gives_the_same_interval() -> None:
    rng = random.Random(1)
    xs = [rng.random() for _ in range(70)]
    assert bootstrap(xs, seed=42) == bootstrap(xs, seed=42)
    assert bootstrap(xs, seed=42) != bootstrap(xs, seed=7)


def test_equal_values_have_a_point_interval() -> None:
    interval = bootstrap([0.5] * 30, seed=42)
    assert (interval.low, interval.mean, interval.high) == (0.5, 0.5, 0.5)


def test_no_values_no_interval() -> None:
    assert bootstrap([], seed=42) is None


def test_a_known_difference_is_detected() -> None:
    rng = random.Random(3)
    b = {f"q{i}": rng.uniform(0.2, 0.6) for i in range(70)}
    a = {q: v + 0.3 + rng.uniform(-0.05, 0.05) for q, v in b.items()}
    result = compare(a, b, seed=42)
    assert result.low > 0
    assert result.mean == pytest.approx(0.3, abs=0.02)
    assert result.verdict == "venceu"
    assert result.n == 70


def test_a_tie_is_a_tie() -> None:
    rng = random.Random(5)
    a = {f"q{i}": rng.random() for i in range(70)}
    b = {q: min(1.0, max(0.0, v + rng.choice([-0.02, 0.02]))) for q, v in a.items()}
    result = compare(a, b, seed=42)
    assert result.low <= 0 <= result.high
    assert result.verdict == "empate técnico"


def test_comparison_uses_only_questions_both_scored() -> None:
    result = compare({"q1": 1.0, "q2": 1.0, "q3": 0.0}, {"q1": 0.0, "q2": 0.0}, seed=42)
    assert result.n == 2
