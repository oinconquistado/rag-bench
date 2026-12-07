"""Guard: workflows are least-privilege and pinned (AGENTS.md, Security and Privacy)."""

import re
from pathlib import Path
from typing import Any

import yaml

WORKFLOWS = sorted((Path(__file__).resolve().parents[2] / ".github" / "workflows").glob("*.yml"))
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


def load(path: Path) -> dict[Any, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def jobs() -> list[tuple[str, str, dict[str, Any]]]:
    return [(p.name, name, job) for p in WORKFLOWS for name, job in load(p)["jobs"].items()]


def test_there_are_workflows() -> None:
    assert {p.name for p in WORKFLOWS} >= {"ci.yml", "eval-smoke.yml", "eval-full.yml"}


def test_every_action_is_pinned_by_commit_sha() -> None:
    for path in WORKFLOWS:
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.search(r"uses:\s*(\S+)", line)
            if match:
                assert PINNED.match(match.group(1)), f"{path.name}: {match.group(1)} not pinned"


def test_the_default_is_read_only_and_every_job_declares_its_permissions() -> None:
    for path in WORKFLOWS:
        assert load(path)["permissions"] == {"contents": "read"}, path.name
    for workflow, name, job in jobs():
        assert "permissions" in job, f"{workflow}:{name} has no permissions"


def test_no_workflow_runs_untrusted_code_with_secrets() -> None:
    for path in WORKFLOWS:
        assert "pull_request_target" not in load(path)[True], path.name  # `on:` loads as True


def test_write_permissions_are_where_they_belong() -> None:
    for workflow, name, job in jobs():
        permissions = job["permissions"]
        if "pages" in permissions:
            assert job.get("environment", {}).get("name") == "github-pages", f"{workflow}:{name}"
        if permissions.get("pull-requests") == "write":
            text = yaml.safe_dump(job)
            assert "secrets." not in text, f"{workflow}:{name} writes to PRs and sees a secret"
            assert "actions/checkout" not in text, f"{workflow}:{name} checks out code"


def test_secrets_reach_only_steps_that_need_them() -> None:
    for workflow, name, job in jobs():
        assert "secrets." not in yaml.safe_dump(job.get("env", {})), f"{workflow}:{name} job env"
