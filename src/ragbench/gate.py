"""The one way to run a change tier's gates: `uv run gate --tier T0..T4`.

Each tier lists its steps (AGENTS.md, "Change tiers"). Every step runs even after a
failure, so one run shows everything that is red. A pytest step whose suite collects
no tests is either N/A (shown in the summary with its reason) or a failure, per step.
"""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

NO_TESTS_COLLECTED = 5  # pytest's exit code when nothing was collected or selected
ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Step:
    name: str
    command: tuple[str, ...]
    empty: str | None = None  # reason shown as N/A when no tests are collected; None = fail
    ready: Callable[[], str | None] | None = None  # a reason it cannot run: N/A here, fail in CI


def smoke_ready() -> str | None:
    """The eval smoke needs a key and its 15 questions reviewed by a human."""
    from ragbench.config import Settings, load_grid
    from ragbench.golden import evaluation_set, load_golden

    if not Settings(_env_file=ROOT / ".env").llm_api_key:
        return "no LLM_API_KEY"
    grid = load_grid(ROOT / "experiments" / "smoke.yaml")
    reviewed = {q.id for q in evaluation_set(load_golden(ROOT / grid.golden), grid.split)}
    missing = set(grid.questions or []) - reviewed
    return f"{len(missing)} smoke questions not reviewed" if missing else None


def _pytest(*args: str) -> tuple[str, ...]:
    return ("pytest", "-q", *args)


GUARDS = Step("guards", _pytest("tests/quality"))
RUFF_CHECK = Step("ruff-check", ("ruff", "check", "."))
RUFF_FORMAT = Step("ruff-format", ("ruff", "format", "--check", "."))
MYPY = Step("mypy", ("mypy",))
REPORT_TEMPLATES = Step(
    "report-templates", _pytest("-m", "report"), empty="no report templates yet"
)
UNIT_AFFECTED = Step("unit-affected", _pytest("--testmon"), empty="no test affected by the change")
UNIT_ALL = Step("unit-all", _pytest())
INTEGRATION = Step("integration", _pytest("-m", "integration"), empty="no integration tests yet")
EVAL_SMOKE = Step("eval-smoke", _pytest("-m", "eval and smoke"), ready=lambda: smoke_ready())
METRICS_VERSION = Step("metrics-version", ("python", "-m", "ragbench.version_check"))
ACTIONLINT = Step("actionlint", ("actionlint",))
PIP_AUDIT = Step("pip-audit", ("pip-audit", "--skip-editable", "--progress-spinner", "off"))

_T1 = [GUARDS, RUFF_CHECK, RUFF_FORMAT, MYPY, REPORT_TEMPLATES]
_T3 = [*_T1, UNIT_ALL, INTEGRATION, EVAL_SMOKE, METRICS_VERSION]
TIERS: dict[str, list[Step]] = {
    "T0": [GUARDS],
    "T1": _T1,
    "T2": [*_T1, UNIT_AFFECTED],
    "T3": _T3,
    "T4": [*_T3, ACTIONLINT, PIP_AUDIT],
}


def _subprocess_run(step: Step) -> int:
    print(f"\n=== {step.name}: {' '.join(step.command)}", flush=True)
    return subprocess.run(step.command, cwd=ROOT, check=False).returncode  # noqa: S603


def run_tier(tier: str, run: Callable[[Step], int] = _subprocess_run) -> int:
    passed: list[str] = []
    failed: list[str] = []
    not_applicable: list[str] = []
    for step in TIERS[tier]:
        reason = step.ready() if step.ready else None
        if reason and os.environ.get("CI"):
            print(f"\n=== {step.name}: cannot run in CI: {reason}", flush=True)
            failed.append(f"{step.name} ({reason})")
            continue
        if reason:
            not_applicable.append(f"{step.name} ({reason})")
            continue
        code = run(step)
        if code == 0:
            passed.append(step.name)
        elif code == NO_TESTS_COLLECTED and step.empty is not None:
            not_applicable.append(f"{step.name} ({step.empty})")
        else:
            failed.append(step.name)
    print(f"\n=== gate {tier}")
    print(f"passed: {', '.join(passed) or '-'}")
    print(f"N/A:    {', '.join(not_applicable) or '-'}")
    print(f"failed: {', '.join(failed) or '-'}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="gate", description=__doc__)
    parser.add_argument("--tier", required=True, choices=sorted(TIERS))
    args = parser.parse_args(argv)
    sys.exit(run_tier(args.tier))
