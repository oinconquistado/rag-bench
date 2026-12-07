"""The grid file: expansion, ids, grouping by index, the judge rule, the grid hash."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from ragbench.config import GridConfig, Limits, load_grid

ROOT = Path(__file__).resolve().parents[3]
GRID = {
    "name": "t",
    "corpus": "c",
    "golden": "g.yaml",
    "generator": {"model": "gen"},
    "judge": {"model": "judge"},
    "grid": {"chunk_size": [500, 1000], "overlap": [0, 200], "top_k": [3, 5]},
}


def test_a_grid_expands_into_configurations_grouped_by_index() -> None:
    configs = GridConfig.model_validate(GRID).run_configs()
    ids = [c.config_id for c in configs]
    assert len(ids) == 8 == len(set(ids))
    assert ids[0] == "fixed-1000-0-k3"
    assert len({c.index for c in configs}) == 4
    assert {c.top_k for c in configs if c.index.chunk_size == 500 and c.index.overlap == 0} == {
        3,
        5,
    }


def test_the_judge_must_differ_from_the_generator() -> None:
    with pytest.raises(ValidationError, match="judge model must differ"):
        GridConfig.model_validate({**GRID, "judge": {"model": "gen"}})


def test_limits_do_not_change_the_grid_hash() -> None:
    grid = GridConfig.model_validate(GRID)
    cheaper = grid.model_copy(update={"limits": Limits(max_calls=10)})
    colder = GridConfig.model_validate({**GRID, "coverage_threshold": 0.6})
    assert grid.grid_hash() == cheaper.grid_hash()
    assert grid.grid_hash() != colder.grid_hash()


def test_the_experiment_file_loads() -> None:
    grid = load_grid(ROOT / "experiments" / "grid.yaml")
    assert len(grid.run_configs()) == 8
    assert grid.shortlist is not None
    assert grid.shortlist.split == "dev"


@pytest.mark.parametrize("name", ["a/b", "../x", "v1.2", "", "-x"])
def test_a_grid_name_is_a_plain_run_id_part(name: str) -> None:
    with pytest.raises(ValidationError):
        GridConfig.model_validate({**GRID, "name": name})


def test_the_smoke_is_15_dev_questions_on_one_config_within_its_budget() -> None:
    import yaml

    from ragbench.runner import CALLS_PER_UNIT

    smoke = load_grid(ROOT / "experiments" / "smoke.yaml")
    assert smoke.split == "dev"
    assert len(smoke.run_configs()) == 1
    assert smoke.questions is not None
    assert len(set(smoke.questions)) == 15
    golden = yaml.safe_load((ROOT / "data" / "golden" / "cdc.yaml").read_text(encoding="utf-8"))
    entries = golden["questions"] if isinstance(golden, dict) else golden
    by_id = {q["id"]: q for q in entries}
    assert {by_id[q]["split"] for q in smoke.questions} == {"dev"}
    assert len({by_id[q]["category"] for q in smoke.questions}) == 4
    planned = len(smoke.questions) * CALLS_PER_UNIT
    assert planned < smoke.limits.max_calls  # headroom for judge JSON retries
