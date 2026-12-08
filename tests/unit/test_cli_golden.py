"""`ragbench golden validate` and `ragbench golden stats`."""

import json
from pathlib import Path

from typer.testing import CliRunner

from ragbench.cli import app

GOLDEN = """
- id: q001
  question: "Posso desistir da compra online?"
  category: factual
  answerable: true
  expected_answer: "Sim, em 7 dias."
  key_points: ["7 dias"]
  evidence: [{doc: cdc, quote: "pode desistir do contrato"}]
  split: test
  reviewed: true
- id: q002
  question: "posso devolver oq comprei no site?"
  category: coloquial
  variant_of: q001
  split: test
- id: q003
  question: "Qual o prazo de reembolso de passagem aérea?"
  category: nao_respondivel
  answerable: false
  split: dev
"""


def setup(tmp_path: Path, golden: str = GOLDEN) -> list[str]:
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "cdc.txt").write_text("O consumidor pode desistir do contrato.")
    (tmp_path / "golden.yaml").write_text(golden)
    return ["--golden", str(tmp_path / "golden.yaml"), "--corpus", str(tmp_path / "corpus")]


def test_validate_records_offsets(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["golden", "validate", *setup(tmp_path)])

    assert result.exit_code == 0, result.output
    assert "3 questions, 1 reviewed" in result.output
    offsets = json.loads((tmp_path / "golden.offsets.json").read_text())
    assert offsets["q001"] == [{"doc": "cdc", "start": 13, "end": 38}]
    assert offsets["q002"] == offsets["q001"]
    assert offsets["q003"] == []


def test_validate_lists_every_quote_not_found(tmp_path: Path) -> None:
    broken = GOLDEN.replace("pode desistir do contrato", "pode cancelar o contrato")
    result = CliRunner().invoke(app, ["golden", "validate", *setup(tmp_path, broken)])
    assert result.exit_code == 1
    assert "q001" in result.output
    assert "q002" in result.output
    assert "pode cancelar o contrato" in result.output
    assert not (tmp_path / "golden.offsets.json").exists()


def test_validate_reports_a_schema_error_without_a_traceback(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["golden", "validate", *setup(tmp_path, GOLDEN + GOLDEN)])
    assert result.exit_code == 1
    assert "duplicate id" in result.output
    assert "Traceback" not in result.output


def test_stats_show_the_distribution(tmp_path: Path) -> None:
    args = setup(tmp_path)[:2]
    result = CliRunner().invoke(app, ["golden", "stats", *args])
    assert result.exit_code == 0, result.output
    assert "factual: 1 (33%, target 40%)" in result.output
    assert "coloquial: 1 (33%, target 25%)" in result.output
    assert "multi_trecho: 0 (0%, target 20%)" in result.output
    assert "test: 2" in result.output
    assert "dev: 1" in result.output
    assert "reviewed: 1 of 3" in result.output
