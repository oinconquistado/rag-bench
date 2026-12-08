"""The pages answer with the models the tester names (GEN_MODEL, JUDGE_MODEL: a local model,
ADR 0017); without them the grid decides. Runs never read these settings."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from ragbench.api.deps import pages_grid
from ragbench.config import Settings
from tests.unit.runner.conftest import make_grid


def settings(**env: str) -> Settings:
    return Settings(_env_file=None, **env)  # type: ignore[call-arg]


def test_named_models_answer_and_judge_on_the_pages(tmp_path: Path) -> None:
    grid = make_grid(tmp_path)
    local = pages_grid(grid, settings(gen_model="qwen2.5:3b", judge_model="gemma3:4b"))
    assert local.generator.model == "qwen2.5:3b"
    assert local.judge.model == "gemma3:4b"
    assert local.generator.max_tokens == grid.generator.max_tokens
    assert local.run_configs() == grid.run_configs()
    assert local.limits == grid.limits


def test_without_named_models_the_grid_decides(tmp_path: Path) -> None:
    grid = make_grid(tmp_path)
    assert pages_grid(grid, settings()) == grid


def test_a_generator_equal_to_the_judge_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        pages_grid(make_grid(tmp_path), settings(gen_model="judge"))
