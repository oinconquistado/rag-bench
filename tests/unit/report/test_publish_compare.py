"""Publishing refuses anything but a complete test run of a public corpus; the PR comment
compares two runs only when they measure the same thing."""

import json
from pathlib import Path

import pytest

from ragbench.errors import RagbenchError
from ragbench.report.compare import compare_runs
from ragbench.report.publish import check_publishable
from ragbench.runner import RunOptions, start_run
from tests.unit.runner.conftest import make_deps, make_grid, world  # noqa: F401

pytestmark = pytest.mark.report


def public(world: Path) -> None:  # noqa: F811
    (world / "corpus" / "SOURCES.md").write_text("public: true\n")


def full_run(world: Path, runs: str = "runs", **grid: object) -> Path:  # noqa: F811
    options = RunOptions(limit=grid.pop("limit", None))  # type: ignore[arg-type]
    return start_run(make_grid(world, **grid), make_deps(world), world / runs,
                     options).run_dir  # fmt: skip


def test_a_complete_public_test_run_is_publishable(world: Path) -> None:  # noqa: F811
    public(world)
    check_publishable(full_run(world))


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        (lambda w: full_run(w, limit=2), "limit"),
        (lambda w: full_run(w, split="dev"), "split"),
        (lambda w: full_run(w, questions=["q001", "q002"]), "questions"),
    ],
)
def test_anything_else_is_refused(world: Path, setup: object, reason: str) -> None:  # noqa: F811
    public(world)
    run_dir = setup(world)  # type: ignore[operator]
    with pytest.raises(RagbenchError) as raised:
        check_publishable(run_dir)
    assert raised.value.code == "not_publishable"
    assert reason in str(raised.value)


def test_a_private_corpus_is_never_published(world: Path) -> None:  # noqa: F811
    with pytest.raises(RagbenchError, match="public"):
        check_publishable(full_run(world))


def test_an_unfinished_or_retrieval_run_is_refused(world: Path) -> None:  # noqa: F811
    public(world)
    retrieval = start_run(make_grid(world), make_deps(world), world / "runs",
                          RunOptions(stage="retrieval")).run_dir  # fmt: skip
    with pytest.raises(RagbenchError, match="stage"):
        check_publishable(retrieval)
    (retrieval / "summary.json").unlink()
    with pytest.raises(RagbenchError, match="complete"):
        check_publishable(retrieval)


def test_the_same_measurement_is_compared_paired(world: Path) -> None:  # noqa: F811
    public(world)
    base, head = full_run(world, "base"), full_run(world, "head")
    text = compare_runs(base, head)
    assert "| Qualidade |" in text
    assert "empate técnico" in text


def test_a_different_measurement_is_shown_side_by_side_not_compared(
    world: Path,  # noqa: F811
) -> None:
    public(world)
    base, head = full_run(world, "base"), full_run(world, "head")
    summary = json.loads((base / "summary.json").read_text())
    (base / "summary.json").write_text(json.dumps({**summary, "metrics_version": "0"}))
    manifest = json.loads((base / "manifest.json").read_text())
    (base / "manifest.json").write_text(json.dumps({**manifest, "metrics_version": "0"}))
    text = compare_runs(base, head)
    assert "não comparáveis" in text
    assert "venceu" not in text
    assert "empate técnico" not in text


def test_an_older_base_without_some_metrics_is_still_shown(world: Path) -> None:  # noqa: F811
    public(world)
    base, head = full_run(world, "base"), full_run(world, "head")
    summary = json.loads((base / "summary.json").read_text())
    for answers in summary["answers"].values():
        del answers["metrics"]["quality"]
    (base / "summary.json").write_text(json.dumps({**summary, "metrics_version": "2"}))
    manifest = json.loads((base / "manifest.json").read_text())
    (base / "manifest.json").write_text(json.dumps({**manifest, "metrics_version": "2"}))
    text = compare_runs(base, head)
    assert "não comparáveis" in text
    assert "| Qualidade | — |" in text


def test_no_base_is_said_plainly(world: Path) -> None:  # noqa: F811
    public(world)
    text = compare_runs(None, full_run(world))
    assert "sem base" in text


def test_a_private_corpus_gets_no_comment(world: Path) -> None:  # noqa: F811
    text = compare_runs(None, full_run(world))
    assert "privado" in text
    assert "|" not in text


def test_the_commands(world: Path, tmp_path: Path) -> None:  # noqa: F811
    from typer.testing import CliRunner

    from ragbench import cli

    head = full_run(world)
    refused = CliRunner().invoke(cli.app, ["report", str(head), "--for-pages",
                                           "--out", str(tmp_path / "site")])  # fmt: skip
    assert refused.exit_code == 1
    assert "not_publishable" in refused.output
    assert not (tmp_path / "site").exists()
    out = tmp_path / "comment.md"
    compared = CliRunner().invoke(cli.app, ["compare", str(head), "--out", str(out)])
    assert compared.exit_code == 0
    assert "privado" in out.read_text()
