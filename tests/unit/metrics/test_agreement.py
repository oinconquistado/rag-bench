"""Judge vs human agreement: Cohen's kappa on known values, intervals by question."""

import pytest

from ragbench.metrics.agreement import Pair, agreement, cohen_kappa


def table(yy: int, yn: int, ny: int, nn: int) -> list[Pair]:
    """judge/human counts: yes-yes, judge yes-human no, judge no-human yes, no-no."""
    cells = (
        [(True, True)] * yy + [(True, False)] * yn + [(False, True)] * ny + [(False, False)] * nn
    )
    return [Pair(f"q{i:02d}", judge, human) for i, (judge, human) in enumerate(cells)]


def test_kappa_on_a_known_table() -> None:
    # po = 35/50 = 0.70; judge yes 25/50, human yes 30/50; pe = 0.5*0.6 + 0.5*0.4 = 0.50
    assert cohen_kappa(table(20, 5, 10, 15)) == pytest.approx(0.40)


def test_perfect_and_chance_agreement() -> None:
    assert cohen_kappa(table(10, 0, 0, 10)) == pytest.approx(1.0)
    assert cohen_kappa(table(5, 5, 5, 5)) == pytest.approx(0.0)


def test_kappa_is_undefined_when_both_raters_use_one_class() -> None:
    assert cohen_kappa(table(12, 0, 0, 0)) is None
    assert cohen_kappa([]) is None


def test_agreement_carries_intervals_and_class_balance() -> None:
    result = agreement(table(20, 5, 10, 15), seed=42)
    assert result["n"] == 50
    assert result["groups"] == 50
    assert result["agreement"]["mean"] == pytest.approx(0.70)
    assert result["agreement"]["low"] <= 0.70 <= result["agreement"]["high"]
    assert result["kappa"]["mean"] == pytest.approx(0.40)
    assert result["kappa"]["low"] <= 0.40 <= result["kappa"]["high"]
    assert result["judge_yes"] == pytest.approx(0.5)
    assert result["human_yes"] == pytest.approx(0.6)
    assert agreement(table(20, 5, 10, 15), seed=42) == result


def test_items_of_one_question_are_resampled_together() -> None:
    pairs = [Pair("q1", True, True)] * 30 + [Pair("q2", False, True)] * 30
    result = agreement(pairs, seed=42)
    assert result["groups"] == 2
    # resampling 2 questions: agreement is 0, 0.5 or 1 — never anything in between
    assert result["agreement"]["low"] in (0.0, 0.5, 1.0)
