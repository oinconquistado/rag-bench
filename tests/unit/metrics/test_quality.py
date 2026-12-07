"""The quality score on known values."""

from typing import Any

from ragbench.metrics.quality import question_quality


def row(answerable: bool, **scores: Any) -> dict[str, Any]:
    base = {"faithfulness": None, "coverage": None, "correct_abstention": None,
            "false_abstention": None}  # fmt: skip
    return {"answerable": answerable, "scores": {**base, **scores}, "errors": {}}


def test_an_answerable_question_averages_faithfulness_and_coverage() -> None:
    assert question_quality(row(True, faithfulness=1.0, coverage=0.5)) == 0.75


def test_a_false_abstention_scores_zero_whatever_the_coverage_judge_said() -> None:
    assert question_quality(row(True, coverage=1.0, false_abstention=1.0)) == 0.0


def test_an_unanswerable_question_scores_its_abstention() -> None:
    assert question_quality(row(False, faithfulness=0.0, correct_abstention=0.0)) == 0.0
    assert question_quality(row(False, correct_abstention=1.0)) == 1.0


def test_a_question_with_an_error_has_no_quality() -> None:
    errored = row(True, faithfulness=1.0)
    errored["errors"] = {"coverage": "judge_invalid_json"}
    assert question_quality(errored) is None
