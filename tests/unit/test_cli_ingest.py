"""`ragbench ingest --dry-run` reports corpus statistics without writing anything."""

from pathlib import Path

from typer.testing import CliRunner

from ragbench.cli import app


def test_dry_run_ingest_reports_corpus_statistics(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("palavra " * 100)  # 800 chars
    (tmp_path / "b.md").write_text("curto")

    result = CliRunner().invoke(
        app,
        [
            "ingest",
            "--dry-run",
            "--corpus",
            str(tmp_path),
            "--chunk-size",
            "500",
            "--overlap",
            "0",
            "--overlap",
            "200",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "documents: 2" in result.output
    assert "characters: 804" in result.output
    assert "size=500 overlap=0: 3 chunks" in result.output
    assert "size=500 overlap=200: 4 chunks" in result.output


def test_ingest_without_dry_run_points_to_index(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["ingest", "--corpus", str(tmp_path)])
    assert result.exit_code != 0
    assert "ragbench index" in result.output
