"""`ragbench run`: wiring, the stage-1 path with no LLM settings, stopped runs."""

from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from ragbench import cli, factory
from ragbench.store.memory import MemoryStore
from tests.fakes import FakeEmbedder


def write_grid(world: Path) -> Path:
    grid = {
        "name": "cli", "corpus": str(world / "corpus"), "golden": str(world / "golden.yaml"),
        "embedding": {"model": "fake-embedder"}, "generator": {"model": "gen"},
        "judge": {"model": "judge"},
        "grid": {"chunk_size": [400], "overlap": [0], "top_k": [2]},
    }  # fmt: skip
    path = world / "grid.yaml"
    path.write_text(yaml.safe_dump(grid))
    return path


@pytest.fixture
def wired(monkeypatch: pytest.MonkeyPatch) -> None:
    store = MemoryStore()
    monkeypatch.setattr(factory, "open_store", lambda settings: store)
    monkeypatch.setattr(factory, "base_embedder", lambda settings, spec=None: FakeEmbedder())


@pytest.mark.usefixtures("wired")
def test_stage_1_runs_with_no_llm_settings(world: Path) -> None:
    result = CliRunner().invoke(
        cli.app,
        ["run", str(write_grid(world)), "--stage", "retrieval", "--runs-dir", str(world / "runs")],
    )
    assert result.exit_code == 0, result.output
    assert "status: completed" in result.output
    (run_dir,) = (world / "runs").iterdir()
    assert (run_dir / "summary.json").exists()


@pytest.mark.usefixtures("wired")
def test_a_full_run_without_llm_settings_names_them(world: Path) -> None:
    result = CliRunner().invoke(
        cli.app, ["run", str(write_grid(world)), "--runs-dir", str(world / "runs")]
    )
    assert result.exit_code == 1
    assert "config_missing" in result.output


@pytest.mark.usefixtures("wired")
def test_the_split_can_be_chosen_and_is_recorded(world: Path) -> None:
    result = CliRunner().invoke(
        cli.app,
        ["run", str(write_grid(world)), "--stage", "retrieval", "--split", "dev",
         "--runs-dir", str(world / "runs")],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    (run_dir,) = (world / "runs").iterdir()
    assert '"split": "dev"' in (run_dir / "summary.json").read_text()


@pytest.mark.usefixtures("wired")
def test_continue_resumes_the_stopped_run_or_starts_one(world: Path) -> None:
    grid = str(write_grid(world))
    runs = str(world / "runs")
    first = CliRunner().invoke(cli.app, ["run", grid, "--stage", "retrieval", "--continue",
                                         "--runs-dir", runs])  # fmt: skip
    assert first.exit_code == 0, first.output
    assert "started" in first.output


@pytest.mark.usefixtures("wired")
def test_index_grid_builds_every_index_of_the_grid_once(world: Path) -> None:
    grid = str(write_grid(world))
    first = CliRunner().invoke(cli.app, ["index-grid", grid])
    assert first.exit_code == 0, first.output
    assert first.output.count("index: rb_fixed_400_0_") == 1
    again = CliRunner().invoke(cli.app, ["index-grid", grid])
    assert "added: 0" in again.output
