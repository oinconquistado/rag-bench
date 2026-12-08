"""The scheduled evaluation on Railway: off until the owner sets a budget; spends at most
that budget a day on one resumable run; publishes only a publishable run, and only when
the owner turned publishing on."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ragbench import cli, factory
from ragbench.llm import LLMError
from ragbench.store.site import MemorySiteStore
from tests.fakes import FakeLLM
from tests.unit.runner.test_cli_continue import line
from tests.unit.runner.test_cli_run import write_grid


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> MemorySiteStore:
    published = MemorySiteStore()
    monkeypatch.setattr(factory, "open_site_store", lambda settings: published)
    return published


def job(world: Path) -> tuple[int, str]:
    result = CliRunner().invoke(
        cli.app, ["eval-job", str(write_grid(world)), "--runs-dir", str(world / "runs")]
    )
    return result.exit_code, result.output


def test_without_a_budget_the_evaluation_is_off(
    world: Path, backend: FakeLLM, site: MemorySiteStore
) -> None:
    code, output = job(world)
    assert code == 0, output
    assert "eval: off" in output
    assert backend.requests == []
    assert not (world / "runs").exists()


def test_a_day_spends_its_budget_and_the_next_day_continues(
    world: Path, backend: FakeLLM, site: MemorySiteStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RAGBENCH_EVAL_MAX_CALLS", "4")
    code, output = job(world)
    assert code == 0, output
    assert "budget_reached" in output
    stopped = line(output, "started")
    monkeypatch.setenv("RAGBENCH_EVAL_MAX_CALLS", "100")
    code, output = job(world)
    assert code == 0, output
    assert line(output, "continued") == stopped
    assert line(output, "status") == "completed"


def test_a_failing_provider_fails_the_job(
    world: Path, backend: FakeLLM, site: MemorySiteStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RAGBENCH_EVAL_MAX_CALLS", "100")
    backend.responder = lambda request: LLMError("llm_server_error")
    code, output = job(world)
    assert code == 4, output


def test_a_complete_run_is_not_published_while_publishing_is_off(
    world: Path, backend: FakeLLM, site: MemorySiteStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world / "corpus" / "SOURCES.md").write_text("public: true\n", encoding="utf-8")
    monkeypatch.setenv("RAGBENCH_EVAL_MAX_CALLS", "100")
    code, output = job(world)
    assert code == 0, output
    assert "publish: off" in output
    assert site.get("index.html") is None


def test_a_run_that_may_not_be_published_is_not(
    world: Path, backend: FakeLLM, site: MemorySiteStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RAGBENCH_EVAL_MAX_CALLS", "100")
    monkeypatch.setenv("RAGBENCH_PUBLISH", "on")
    code, output = job(world)  # the corpus has no SOURCES.md: private
    assert code == 0, output
    assert "not published" in output
    assert "public: true" in output
    assert site.get("index.html") is None


def test_a_publishable_run_replaces_the_published_report(
    world: Path, backend: FakeLLM, site: MemorySiteStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world / "corpus" / "SOURCES.md").write_text("public: true\n", encoding="utf-8")
    site.replace({"old.html": b"old"})
    monkeypatch.setenv("RAGBENCH_EVAL_MAX_CALLS", "100")
    monkeypatch.setenv("RAGBENCH_PUBLISH", "on")
    code, output = job(world)
    assert code == 0, output
    assert "published:" in output
    assert b"<html" in (site.get("index.html") or b"")
    assert site.get("old.html") is None
