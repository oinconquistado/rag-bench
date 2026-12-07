"""Stage 1 for real: e5 + pgvector over the CDC and the drafted golden set.

Uses a temporary copy of the golden set marked reviewed, only to exercise the pipeline;
the real file keeps its flags (only a human reviews). No model calls.
"""

from pathlib import Path

import pytest

from ragbench.config import load_grid
from ragbench.embeddings import CachedEmbedder
from ragbench.runner import RunDeps, RunOptions, start_run
from ragbench.runner.files import read_json
from ragbench.store.pgvector import PgVectorStore

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def test_stage_1_over_the_cdc(tmp_path: Path, e5: CachedEmbedder, pg: PgVectorStore) -> None:
    golden = tmp_path / "golden.yaml"
    text = (ROOT / "data" / "golden" / "cdc.yaml").read_text(encoding="utf-8")
    golden.write_text(text.replace("reviewed: false", "reviewed: true"), encoding="utf-8")
    grid = load_grid(ROOT / "experiments" / "grid.yaml").model_copy(
        update={"golden": golden, "corpus": ROOT / "data" / "corpus"}
    )

    outcome = start_run(grid, RunDeps(e5, pg), tmp_path / "runs", RunOptions(stage="retrieval"))

    assert outcome.status == "completed"
    retrieval = read_json(outcome.run_dir / "summary.json")["retrieval"]
    assert len(retrieval) == 8
    for config, splits in sorted(retrieval.items()):
        recall = splits["test"]["recall"]["mean"]
        print(config, {s: round(splits[s]["recall"]["mean"], 3) for s in splits})
        assert 0.0 < recall <= 1.0
