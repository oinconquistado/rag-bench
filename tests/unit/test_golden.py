"""The golden set: schema rules, variants, locating evidence, selecting what is evaluated."""

from pathlib import Path

import pytest

from ragbench.golden import (
    EvidenceNotFound,
    GoldenSetError,
    evaluation_set,
    load_golden,
    locate_evidence,
)
from ragbench.ingest import Document

DOC = Document(
    "cdc",
    "Art. 49. O consumidor pode desistir do contrato, no prazo de 7 dias a contar de sua\n"
    "assinatura.\n\nParágrafo único. Os valores pagos serão devolvidos.\n\n"
    "Art. 50. A garantia contratual é complementar à legal.",
    "cdc.txt",
    {},
)

BASE = """
- id: q001
  question: "Comprei pela internet e me arrependi. Posso devolver?"
  category: factual
  answerable: true
  expected_answer: "Sim, em até 7 dias."
  key_points: ["prazo de 7 dias"]
  evidence:
    - doc: cdc
      quote: "O consumidor pode desistir do contrato, no prazo de 7 dias"
  split: test
  reviewed: true
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "golden.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_well_formed_golden_set_loads(tmp_path: Path) -> None:
    extra = """
- id: q040
  question: "Qual o prazo para reembolso de passagem aérea cancelada?"
  category: nao_respondivel
  answerable: false
  split: dev
"""
    (q1, q40) = load_golden(write(tmp_path, BASE + extra))
    assert q1.id == "q001"
    assert q1.evidence[0].doc == "cdc"
    assert q1.reviewed is True
    assert q40.reviewed is False
    assert q40.evidence == []


def test_a_colloquial_variant_inherits_from_its_original(tmp_path: Path) -> None:
    variant = """
- id: q002
  question: "vcs sabem se posso devolver coisa q comprei no site??"
  category: coloquial
  variant_of: q001
  split: test
"""
    _, q2 = load_golden(write(tmp_path, BASE + variant))
    assert q2.answerable is True
    assert q2.evidence[0].quote.startswith("O consumidor pode desistir")
    assert q2.key_points == ["prazo de 7 dias"]
    assert q2.expected_answer == "Sim, em até 7 dias."


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (BASE, "duplicate id q001"),
        ("""
- id: q003
  question: "x"
  category: factual
  answerable: true
  expected_answer: "y"
  key_points: ["z"]
  split: dev
""", "q003"),
        ("""
- id: q004
  question: "x"
  category: nao_respondivel
  answerable: true
  split: dev
""", "q004"),
        ("""
- id: q005
  question: "x"
  category: nao_respondivel
  answerable: false
  evidence: [{doc: cdc, quote: "Art. 50"}]
  split: dev
""", "q005"),
        ("""
- id: q006
  question: "x"
  category: coloquial
  variant_of: q999
  split: test
""", "q999"),
        ("""
- id: q007
  question: "x"
  category: coloquial
  variant_of: q001
  split: dev
""", "q007"),
        ("""
- id: q008
  question: "x"
  category: opiniao
  answerable: false
  split: dev
""", "q008"),
    ],
)  # fmt: skip
def test_inconsistent_questions_are_refused(tmp_path: Path, extra: str, message: str) -> None:
    with pytest.raises(GoldenSetError, match=message):
        load_golden(write(tmp_path, BASE + extra))


def test_evidence_is_located_by_its_text_up_to_whitespace(tmp_path: Path) -> None:
    (q1,) = load_golden(write(tmp_path, BASE.replace("de 7 dias", "de   7\n dias")))
    (located,) = locate_evidence(q1, {"cdc": DOC})
    assert DOC.text[located.start : located.end] == (
        "O consumidor pode desistir do contrato, no prazo de 7 dias"
    )
    assert located.doc == "cdc"


def test_a_quote_across_a_line_break_is_found(tmp_path: Path) -> None:
    text = BASE.replace(
        "O consumidor pode desistir do contrato, no prazo de 7 dias", "a contar de sua assinatura"
    )
    (q1,) = load_golden(write(tmp_path, text))
    (located,) = locate_evidence(q1, {"cdc": DOC})
    assert DOC.text[located.start : located.end] == "a contar de sua\nassinatura"


def test_a_quote_that_is_not_in_the_document_fails(tmp_path: Path) -> None:
    (q1,) = load_golden(write(tmp_path, BASE.replace("no prazo de 7 dias", "no prazo de 30 dias")))
    with pytest.raises(EvidenceNotFound, match="q001"):
        locate_evidence(q1, {"cdc": DOC})


def test_a_quote_in_an_unknown_document_fails(tmp_path: Path) -> None:
    (q1,) = load_golden(write(tmp_path, BASE.replace("doc: cdc", "doc: lgpd")))
    with pytest.raises(EvidenceNotFound, match="lgpd"):
        locate_evidence(q1, {"cdc": DOC})


def test_an_ambiguous_quote_fails(tmp_path: Path) -> None:
    doc = Document("cdc", DOC.text + "\n\nArt. 49. O consumidor pode desistir.", "cdc.txt", {})
    (q1,) = load_golden(write(tmp_path, BASE.replace(
        "O consumidor pode desistir do contrato, no prazo de 7 dias", "O consumidor pode desistir"
    )))  # fmt: skip
    with pytest.raises(EvidenceNotFound, match="longer quote"):
        locate_evidence(q1, {"cdc": doc})


def test_only_reviewed_questions_of_the_split_are_evaluated(tmp_path: Path) -> None:
    more = """
- id: q010
  question: "x"
  category: nao_respondivel
  answerable: false
  split: test
- id: q011
  question: "y"
  category: nao_respondivel
  answerable: false
  split: dev
  reviewed: true
"""
    golden = load_golden(write(tmp_path, BASE + more))
    assert [q.id for q in evaluation_set(golden, "test")] == ["q001"]
    assert [q.id for q in evaluation_set(golden, "dev")] == ["q011"]
