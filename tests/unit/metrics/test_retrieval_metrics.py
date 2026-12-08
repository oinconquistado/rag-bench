"""Retrieval metrics on hand-built cases: coverage by character overlap."""

import pytest

from ragbench.golden import LocatedEvidence
from ragbench.metrics.retrieval import Span, covers, retrieval_scores

EV = LocatedEvidence("cdc", 1000, 1100)  # 100 characters


def span(start: int, end: int, doc: str = "cdc") -> Span:
    return Span(doc, start, end)


def test_a_passage_covers_evidence_by_character_overlap() -> None:
    assert covers(span(1050, 1500), EV, threshold=0.5)
    assert not covers(span(1051, 1500), EV, threshold=0.5)
    assert covers(span(900, 1200), EV, threshold=0.5)
    assert not covers(span(1000, 1100, doc="lgpd"), EV, threshold=0.5)
    assert not covers(span(0, 1000), EV, threshold=0.5)


def test_evidence_split_across_two_passages() -> None:
    first, second = span(500, 1060), span(1060, 1600)  # 60% / 40% of the evidence
    only_second = retrieval_scores([second], [EV], k=5, threshold=0.5)
    assert only_second is not None
    assert (only_second.recall, only_second.hit, only_second.mrr) == (0.0, 0.0, 0.0)

    both = retrieval_scores([second, first], [EV], k=5, threshold=0.5)
    assert both is not None
    assert (both.recall, both.hit, both.mrr) == (1.0, 1.0, 0.5)


def test_retrieval_metrics_on_known_values() -> None:
    other = LocatedEvidence("cdc", 5000, 5100)
    ranked = [span(0, 10), span(20, 30), span(990, 1110), span(40, 50), span(60, 70)]
    scores = retrieval_scores(ranked, [EV, other], k=5, threshold=0.5)
    assert scores is not None
    assert scores.recall == 0.5
    assert scores.hit == 1.0
    assert scores.mrr == pytest.approx(1 / 3)


def test_only_the_top_k_count() -> None:
    ranked = [span(0, 10), span(20, 30), span(990, 1110)]
    scores = retrieval_scores(ranked, [EV], k=2, threshold=0.5)
    assert scores is not None
    assert (scores.recall, scores.hit, scores.mrr) == (0.0, 0.0, 0.0)


def test_nothing_covered_and_empty_retrieval_score_zero() -> None:
    for ranked in ([span(0, 10)], []):
        scores = retrieval_scores(ranked, [EV], k=5, threshold=0.5)
        assert scores is not None
        assert (scores.recall, scores.hit, scores.mrr) == (0.0, 0.0, 0.0)


def test_unanswerable_questions_have_no_retrieval_metrics() -> None:
    assert retrieval_scores([span(0, 10)], [], k=5, threshold=0.5) is None


def test_the_threshold_is_configurable() -> None:
    assert covers(span(1080, 1500), EV, threshold=0.2)
    assert not covers(span(1080, 1500), EV, threshold=0.5)
