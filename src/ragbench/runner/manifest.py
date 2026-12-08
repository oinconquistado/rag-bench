"""What a run records about itself: hashes that decide comparability, and its context."""

import hashlib
import json
import subprocess
from collections.abc import Mapping, Sequence
from datetime import datetime
from importlib import metadata
from pathlib import Path
from typing import Any

from ragbench import prompts
from ragbench.config import GridConfig
from ragbench.golden import Question
from ragbench.ingest import Document
from ragbench.metrics import METRICS_VERSION

ROOT = Path(__file__).resolve().parents[3]
LIBRARIES = ("ragbench", "openai", "sentence-transformers", "torch", "pgvector", "psycopg",
             "pydantic")  # fmt: skip


def _sha(payload: Any) -> str:
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def measurement_hash(
    grid: GridConfig, questions: Sequence[Question], docs: Mapping[str, Document]
) -> str:
    """Everything that can move a number: the metrics version, every prompt, the grid
    (models, thresholds, configs), the corpus text and the evaluated questions."""
    return _sha(
        {
            "metrics_version": METRICS_VERSION,
            "prompts": prompts.fingerprint(),
            "grid": grid.grid_hash(),
            "corpus": {doc_id: _sha(doc.text) for doc_id, doc in sorted(docs.items())},
            "questions": [q.model_dump(mode="json") for q in sorted(questions, key=lambda q: q.id)],
        }
    )


def _git(*args: str) -> str:
    try:
        return subprocess.run(  # noqa: S603
            ("git", *args),  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "absent"


def environment(now: datetime) -> dict[str, Any]:
    return {
        "started_at": now.isoformat(),
        "git_sha": _git("rev-parse", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
    }


def new_manifest(
    grid: GridConfig,
    run_id: str,
    stage: str,
    questions: Sequence[Question],
    docs: Mapping[str, Document],
    shortlist: Sequence[str],
    estimated_calls: int,
    now: datetime,
) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "created_at": now.isoformat(),
        "stage": stage,
        "metrics_version": METRICS_VERSION,
        "grid_hash": grid.grid_hash(),
        "measurement_hash": measurement_hash(grid, questions, docs),
        "grid": grid.model_dump(mode="json"),
        "split": grid.split,
        "question_ids": [q.id for q in questions],
        "shortlist": list(shortlist),
        "estimated_calls": estimated_calls,
        "judge_prompts": prompts.fingerprint("judge_"),
        "models": {
            "generator": grid.generator.model,
            "judge": grid.judge.model,
            "embedding": grid.embedding.model,
        },
        "libraries": {name: _version(name) for name in LIBRARIES},
        "seed": grid.seed,
        "sessions": [],
    }
