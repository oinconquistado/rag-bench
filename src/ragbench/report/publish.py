"""What may be published (the README's numbers, a report shared from GitHub) or pasted in a
PR: decided from run files only, fail closed. Numbers people see come from a complete,
full-grid run on the whole `test` split of a public corpus, at the current METRICS_VERSION."""

from pathlib import Path

from ragbench.errors import RagbenchError
from ragbench.metrics import METRICS_VERSION
from ragbench.runfiles import MANIFEST, SUMMARY, read_json


def publish_problems(run_dir: Path) -> list[str]:
    if not (run_dir / MANIFEST).exists():
        return ["no manifest"]
    manifest = read_json(run_dir / MANIFEST)
    problems = []
    if not (run_dir / SUMMARY).exists():
        problems.append("the run is not complete")
    if manifest.get("metrics_version") != METRICS_VERSION:
        problems.append(f"METRICS_VERSION {manifest.get('metrics_version')} is not current")
    if manifest.get("stage") != "full":
        problems.append("stage is not full")
    if manifest.get("split") != "test":
        problems.append("split is not test")
    if manifest.get("limit", "absent") is not None:
        problems.append("a --limit was used (or not recorded)")
    if manifest.get("grid", {}).get("questions") is not None:
        problems.append("an explicit questions list was used")
    if manifest.get("corpus_public") is not True:
        problems.append("the corpus is not marked public: true")
    return problems


def check_publishable(run_dir: Path) -> None:
    problems = publish_problems(run_dir)
    if problems:
        raise RagbenchError("not_publishable", "; ".join(problems))
