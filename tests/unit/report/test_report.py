"""The static report: built from run files only, opens without a server, text is data."""

import json
import shutil
from pathlib import Path

import pytest

from ragbench.errors import RagbenchError
from ragbench.report import build_report
from ragbench.report.model import segments
from ragbench.runfiles import read_rows
from ragbench.runner import RunOptions, start_run
from tests.unit.runner.conftest import make_deps, make_grid, world  # noqa: F401

pytestmark = pytest.mark.report


def run(world: Path, **options: object) -> Path:  # noqa: F811
    return start_run(make_grid(world), make_deps(world), world / "runs",
                     RunOptions(**options)).run_dir  # type: ignore[arg-type]  # fmt: skip


def test_the_report_opens_without_a_server(world: Path) -> None:  # noqa: F811
    site = world / "site"
    written = build_report(run(world), site)
    assert sorted(p.name for p in written) == [
        "index.html", "playground.html", "quality.svg", "summary.md"]  # fmt: skip
    playground = (site / "playground.html").read_text(encoding="utf-8")
    assert "qual o prazo para reclamar de vício aparente?" in playground
    assert "<script" not in playground
    assert 'href="playground.html"' in (site / "index.html").read_text(encoding="utf-8")
    html = (site / "index.html").read_text(encoding="utf-8")
    for section in ("Resumo", "Qualidade por configuração", "Pareto qualidade \u00d7 custo",
                    "Qualidade por categoria", "Divergências", "Confiabilidade do juiz",
                    "Manifesto"):  # fmt: skip
        assert section in html
    assert "<script" not in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in html
    summary = (site / "summary.md").read_text(encoding="utf-8")
    assert ("venceu" in summary) or ("Empate técnico" in summary)
    assert "[" in summary  # intervals


def test_a_retrieval_only_run_reports_recall(world: Path) -> None:  # noqa: F811
    site = world / "site"
    build_report(run(world, stage="retrieval"), site)
    html = (site / "index.html").read_text(encoding="utf-8")
    assert "Recuperação" in html
    assert "Pareto" not in html
    assert "Divergências" not in html
    assert not (site / "playground.html").exists()
    assert "Recall@k" in (site / "summary.md").read_text(encoding="utf-8")


def test_model_and_corpus_text_is_escaped(world: Path) -> None:  # noqa: F811
    run_dir = run(world)
    copy = world / "copy"
    shutil.copytree(run_dir, copy)
    rows = read_rows(copy / "results.jsonl")
    first = json.loads((copy / "summary.json").read_text())["ranking"]["order"][0]["config_id"]
    for row in rows:
        if row["config_id"] == first:
            row["answer"] = "<script>alert(1)</script><b>negrito</b>"
            row["errors"] = {"coverage": "judge_invalid_json"}
            row["retrieved"][0]["text"] = "<img src=x onerror=alert(1)>" + " " * (
                row["retrieved"][0]["end"] - row["retrieved"][0]["start"] - 28
            )
    (copy / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    build_report(copy, world / "site")
    html = (world / "site" / "index.html").read_text(encoding="utf-8")
    playground = (world / "site" / "playground.html").read_text(encoding="utf-8")
    for page in (html, playground):
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
        assert "<b>negrito</b>" not in page
        assert "<img" not in page


def test_a_config_with_too_many_errors_is_flagged(world: Path) -> None:  # noqa: F811
    run_dir = run(world)
    summary = json.loads((run_dir / "summary.json").read_text())
    config = next(iter(summary["answers"]))
    summary["answers"][config]["flagged"] = True
    copy = world / "copy"
    shutil.copytree(run_dir, copy)
    (copy / "summary.json").write_text(json.dumps(summary))
    build_report(copy, world / "site")
    assert f"Mais de 5% de erros em: {config}" in (world / "site" / "index.html").read_text()


def test_an_unfinished_run_is_refused(world: Path) -> None:  # noqa: F811
    run_dir = run(world)
    (run_dir / "summary.json").unlink()
    with pytest.raises(RagbenchError) as raised:
        build_report(run_dir, world / "site")
    assert raised.value.code == "run_incomplete"


def test_a_run_of_another_version_is_refused(world: Path) -> None:  # noqa: F811
    run_dir = run(world)
    summary = json.loads((run_dir / "summary.json").read_text())
    (run_dir / "summary.json").write_text(json.dumps({**summary, "metrics_version": "2"}))
    with pytest.raises(RagbenchError) as raised:
        build_report(run_dir, world / "site")
    assert raised.value.code == "run_mismatch"


def test_divergences_show_the_question_largest_gap_first(world: Path) -> None:  # noqa: F811
    run_dir = run(world)
    copy = world / "copy"
    shutil.copytree(run_dir, copy)
    rows = read_rows(copy / "results.jsonl")
    first = json.loads((copy / "summary.json").read_text())["ranking"]["order"][0]["config_id"]
    for row in rows:
        if row["config_id"] == first and row["question_id"] == "q003":  # gap 0.5
            row["scores"].update(faithfulness=0.0, coverage=0.0)
        if row["config_id"] == first and row["question_id"] == "q002":  # an error: largest
            row["errors"] = {"coverage": "judge_invalid_json"}
    (copy / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    build_report(copy, world / "site")
    html = (world / "site" / "index.html").read_text(encoding="utf-8")
    assert "a empresa pode me expor ao ridículo na cobrança?" in html
    assert "Resposta esperada" in html
    assert html.index("<code>q002</code>") < html.index("<code>q003</code>")
    assert "<code>q001</code>" not in html


def test_evidence_is_highlighted_by_offsets() -> None:
    passage = {"doc": "cdc", "start": 100, "end": 120, "text": "abcdefghijklmnopqrst"}
    evidence = [
        {"doc": "cdc", "start": 105, "end": 110},
        {"doc": "outro", "start": 100, "end": 120},
    ]
    assert segments(passage, evidence) == [("abcde", False), ("fghij", True), ("klmnopqrst", False)]
    whole = [{"doc": "cdc", "start": 90, "end": 130}]
    assert segments(passage, whole) == [("abcdefghijklmnopqrst", True)]


def _agreement(world: Path, judge_model: str, prompts: str) -> Path:  # noqa: F811
    block = {"n": 30, "groups": 10, "judge_yes": 0.6, "human_yes": 0.5,
             "agreement": {"mean": 0.9, "low": 0.8, "high": 1.0},
             "kappa": {"mean": 0.79, "low": 0.55, "high": 1.0}}  # fmt: skip
    path = world / "agreement.json"
    measured = {"run_id": "x", "judge_model": judge_model, "judge_prompts": prompts,
                "labelled": 30, "pending": 2, "kinds": {"faithfulness": block},
                "disagreements": []}  # fmt: skip
    path.write_text(json.dumps(measured))
    return path


def test_the_judge_reliability_of_the_same_judge(world: Path) -> None:  # noqa: F811
    run_dir = run(world)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    agreement = _agreement(world, manifest["models"]["judge"], manifest["judge_prompts"])
    build_report(run_dir, world / "site", agreement)
    html = (world / "site" / "index.html").read_text(encoding="utf-8")
    assert "0,90 [0,80; 1,00]" in html
    assert "0,79 [0,55; 1,00]" in html
    assert "60% / 50%" in html


def test_another_judges_reliability_is_not_shown(world: Path) -> None:  # noqa: F811
    run_dir = run(world)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    build_report(run_dir, world / "site", _agreement(world, manifest["models"]["judge"], "old"))
    html = (world / "site" / "index.html").read_text(encoding="utf-8")
    assert "outro juiz" in html
    assert "0,79" not in html
