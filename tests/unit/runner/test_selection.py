"""Which questions a run evaluates, what its manifest records for publishing, and which
stopped run a scheduled job continues."""

from pathlib import Path

import pytest

from ragbench.errors import RagbenchError
from ragbench.runfiles import read_json
from ragbench.runner import RunOptions, latest_resumable, start_run
from tests.unit.runner.conftest import failing_after, make_deps, make_grid


def test_an_explicit_question_list_is_evaluated_exactly(world: Path) -> None:
    grid = make_grid(world, split="dev", questions=["q006", "q005"], shortlist=None)
    outcome = start_run(grid, make_deps(world), world / "runs", RunOptions(stage="retrieval"))
    assert read_json(outcome.run_dir / "manifest.json")["question_ids"] == ["q005", "q006"]


@pytest.mark.parametrize("ids", [["q005", "q001"], ["q005", "q007"], ["q005", "q999"]])
def test_a_listed_question_outside_the_reviewed_split_refuses_the_run(
    world: Path, ids: list[str]
) -> None:
    grid = make_grid(world, split="dev", questions=ids, shortlist=None)
    with pytest.raises(RagbenchError) as raised:
        start_run(grid, make_deps(world), world / "runs", RunOptions(stage="retrieval"))
    assert raised.value.code == "golden_empty"
    assert not (world / "runs").exists()


def test_the_manifest_records_what_publishing_checks(world: Path) -> None:
    (world / "corpus" / "SOURCES.md").write_text("# Sources\n\npublic: true\n")
    limited = start_run(make_grid(world), make_deps(world), world / "runs",
                        RunOptions(stage="retrieval", limit=2))  # fmt: skip
    manifest = read_json(limited.run_dir / "manifest.json")
    assert (manifest["limit"], manifest["corpus_public"]) == (2, True)


def test_a_corpus_without_a_public_flag_is_private(world: Path) -> None:
    outcome = start_run(make_grid(world), make_deps(world), world / "runs",
                        RunOptions(stage="retrieval"))  # fmt: skip
    assert read_json(outcome.run_dir / "manifest.json")["corpus_public"] is False


def test_the_newest_matching_stopped_run_is_continued(world: Path) -> None:
    grid = make_grid(world)
    runs = world / "runs"
    assert latest_resumable(runs, grid) is None
    stopped = start_run(grid, make_deps(world, failing_after(9)), runs, RunOptions())
    assert stopped.status == "stopped"
    assert latest_resumable(runs, grid) == stopped.run_dir
    other = grid.model_copy(update={"seed": 7})  # another grid: not this run's
    assert latest_resumable(runs, other) is None
