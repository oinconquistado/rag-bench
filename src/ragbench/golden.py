"""The golden set: schema, loading, variants, locating evidence by its text.

Evidence is marked by a quote, not a chunk id (chunk ids change with every chunking).
A quote is found in the normalised document with any run of whitespace matching any
other, and must occur exactly once. Only `reviewed: true` questions are evaluated, and
only a human sets that flag.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ragbench.config import Split
from ragbench.ingest import Document

Category = Literal["factual", "multi_trecho", "coloquial", "nao_respondivel"]
CATEGORIES: tuple[Category, ...] = ("factual", "multi_trecho", "coloquial", "nao_respondivel")
SPLITS: tuple[Split, ...] = ("dev", "test")
TARGET_SHARE: dict[Category, float] = {
    "factual": 0.40,
    "multi_trecho": 0.20,
    "coloquial": 0.25,
    "nao_respondivel": 0.15,
}  # SPEC §6


class GoldenSetError(Exception):
    pass


class EvidenceNotFound(GoldenSetError):
    pass


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    doc: str
    quote: str = Field(min_length=1)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^q\d{3}$")
    question: str = Field(min_length=1)
    category: Category
    answerable: bool | None = None  # a variant may leave it to its original
    expected_answer: str | None = None
    key_points: list[str] = []
    evidence: list[Evidence] = []
    split: Split
    reviewed: bool = False
    variant_of: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.category == "coloquial" and self.variant_of is None:
            raise ValueError("a coloquial question needs variant_of")
        if self.category == "nao_respondivel" and (self.answerable or self.evidence):
            raise ValueError("a nao_respondivel question is answerable: false, with no evidence")
        return self


@dataclass(frozen=True)
class LocatedEvidence:
    doc: str
    start: int
    end: int


def _check_resolved(q: Question) -> None:
    if q.answerable is None:
        raise GoldenSetError(f"{q.id}: answerable is required")
    if q.answerable and not (q.evidence and q.key_points and q.expected_answer):
        raise GoldenSetError(f"{q.id}: an answerable question needs evidence, key_points and "
                             "expected_answer")  # fmt: skip
    if not q.answerable and q.evidence:
        raise GoldenSetError(f"{q.id}: an unanswerable question carries no evidence")


def _inherit(q: Question, by_id: Mapping[str, Question]) -> Question:
    if q.variant_of is None:
        return q
    original = by_id.get(q.variant_of)
    if original is None:
        raise GoldenSetError(f"{q.id}: variant_of {q.variant_of} does not exist")
    if original.split != q.split:
        raise GoldenSetError(f"{q.id}: a variant stays in its original's split ({original.split})")
    return q.model_copy(
        update={
            "answerable": original.answerable if q.answerable is None else q.answerable,
            "expected_answer": q.expected_answer or original.expected_answer,
            "key_points": q.key_points or original.key_points,
            "evidence": q.evidence or original.evidence,
        }
    )


def load_golden(path: Path) -> list[Question]:
    """Load, validate and resolve variants; errors name the question and the rule."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    questions: list[Question] = []
    for item in raw:
        try:
            questions.append(Question.model_validate(item))
        except ValidationError as error:
            qid = item.get("id", "?") if isinstance(item, dict) else "?"
            first = error.errors()[0]
            raise GoldenSetError(f"{qid}: {first['loc']} {first['msg']}") from None
    by_id: dict[str, Question] = {}
    for q in questions:
        if q.id in by_id:
            raise GoldenSetError(f"duplicate id {q.id}")
        by_id[q.id] = q
    resolved = [_inherit(q, by_id) for q in questions]
    for q in resolved:
        _check_resolved(q)
    return resolved


def _pattern(quote: str) -> re.Pattern[str]:
    return re.compile(r"\s+".join(re.escape(word) for word in quote.split()))


def locate_evidence(q: Question, docs: Mapping[str, Document]) -> list[LocatedEvidence]:
    located = []
    for ev in q.evidence:
        doc = docs.get(ev.doc)
        if doc is None:
            raise EvidenceNotFound(f"{q.id}: document {ev.doc!r} is not in the corpus")
        matches = list(_pattern(ev.quote).finditer(doc.text))
        if not matches:
            raise EvidenceNotFound(f"{q.id}: quote not found in {ev.doc}: {ev.quote!r}")
        if len(matches) > 1:
            raise EvidenceNotFound(
                f"{q.id}: quote found {len(matches)} times in {ev.doc}, use a longer quote: "
                f"{ev.quote!r}"
            )
        located.append(LocatedEvidence(ev.doc, matches[0].start(), matches[0].end()))
    return located


def evaluation_set(questions: Sequence[Question], split: Split) -> list[Question]:
    """The questions a run evaluates: reviewed by a human and in the split."""
    return [q for q in questions if q.reviewed and q.split == split]
