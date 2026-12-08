"""The eval smoke: experiments/smoke.yaml against the real provider (about 60 calls).

Runs with `-m "eval and smoke"` (the T3 gate, before the promotion PR). Needs LLM_API_KEY
and the 15 smoke questions reviewed; the gate reports it N/A locally when either is
missing, and fails in CI. Uses the project's content-addressed caches.
"""

from pathlib import Path

import pytest

from ragbench import factory
from ragbench.config import Settings, load_grid
from ragbench.runfiles import read_json
from ragbench.runner import RunDeps, RunOptions, start_run

pytestmark = [pytest.mark.eval, pytest.mark.smoke]
ROOT = Path(__file__).resolve().parents[2]


def test_the_smoke_completes_within_its_error_budget(tmp_path: Path) -> None:
    grid = load_grid(ROOT / "experiments" / "smoke.yaml").model_copy(
        update={"corpus": ROOT / "data" / "corpus", "golden": ROOT / "data" / "golden" / "cdc.yaml"}
    )
    settings = Settings()
    deps = RunDeps(
        embedder=factory.embedder(settings, ROOT / factory.EMBEDDING_CACHE, spec=grid.embedding),
        store=factory.open_store(settings),
        llm=factory.llm_client(settings, ROOT / factory.LLM_CACHE, grid.limits),
        provider=settings.llm_base_url or "none",
    )
    outcome = start_run(grid, deps, tmp_path / "runs", RunOptions())
    assert outcome.status == "completed", outcome.code
    answers = read_json(outcome.run_dir / "summary.json")["answers"]
    for config, block in answers.items():
        assert not block["flagged"], f"{config}: {block['error_rate']:.0%} errors"
