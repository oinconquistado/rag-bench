"""The project runs on the tester's machine only (ADR 0016): no published-report route and no
scheduled job; the evaluation and the report stay the CLI's `run` and `report`."""

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from ragbench import cli
from ragbench.api import app


def test_the_api_serves_no_published_report() -> None:
    assert TestClient(app).get("/site/index.html").status_code == 404


def test_the_cli_has_no_scheduled_job_but_runs_and_reports() -> None:
    commands = CliRunner().invoke(cli.app, ["--help"]).output
    assert "eval-job" not in commands
    assert "run" in commands
    assert "report" in commands
