"""T3 gate step: a measurement change bumps METRICS_VERSION and logs it.

Compares the working tree with the merge base of `development` (or GATE_BASE). If any
measurement path changed, METRICS_VERSION must differ from the base's and the README's
measurement changelog must name the new version.
"""

import os
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION_FILE = "src/ragbench/metrics/__init__.py"
MEASUREMENT_PATHS = (
    "src/ragbench/chunking.py",
    "src/ragbench/config.py",
    "src/ragbench/embeddings.py",
    "src/ragbench/generate.py",
    "src/ragbench/golden.py",
    "src/ragbench/ingest.py",
    "src/ragbench/retrieval.py",
    "src/ragbench/metrics/",
    "src/ragbench/prompts/",
    "src/ragbench/runner/",
    "src/ragbench/store/",
    "data/corpus/",
    "data/golden/",
)
_VERSION = re.compile(r'^METRICS_VERSION = "([^"]+)"', re.MULTILINE)


def check(changed: Sequence[str], old: str | None, new: str, readme: str) -> list[str]:
    touched = sorted(p for p in changed if p.startswith(MEASUREMENT_PATHS))
    if not touched:
        return []
    if old == new:
        return [f"measurement changed ({', '.join(touched)}) but METRICS_VERSION is still {new}"]
    changelog = readme.partition("## Measurement changelog")[2].partition("\n## ")[0]
    if f"METRICS_VERSION {new}" not in changelog:
        return [f"METRICS_VERSION {new} is missing from the README measurement changelog"]
    return []


def _git(*args: str) -> str:
    return subprocess.run(  # noqa: S603 - fixed git arguments
        ("git", *args),  # noqa: S607 - git from PATH, like every developer tool here
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def main() -> None:
    base = _git("merge-base", "HEAD", os.environ.get("GATE_BASE", "development")).strip()
    changed = (
        _git("diff", "--name-only", base).split()
        + _git("ls-files", "--others", "--exclude-standard").split()
    )
    try:
        old_match = _VERSION.search(_git("show", f"{base}:{VERSION_FILE}"))
    except subprocess.CalledProcessError:
        old_match = None  # the version is introduced by this change
    new_match = _VERSION.search((ROOT / VERSION_FILE).read_text(encoding="utf-8"))
    assert new_match, f"METRICS_VERSION not found in {VERSION_FILE}"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    problems = check(changed, old_match.group(1) if old_match else None, new_match.group(1), readme)
    for problem in problems:
        print(problem)
    print("metrics version: ok" if not problems else "metrics version: FAILED")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
