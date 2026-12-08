"""Unit tests run from an empty working directory, so a developer's `.env` never leaks in."""

from pathlib import Path

import pytest

ENV_VARS = (
    "LLM_BASE_URL",
    "LLM_API_KEY",
    "GEN_MODEL",
    "JUDGE_MODEL",
    "EMBED_PROVIDER",
    "EMBED_MODEL",
    "DATABASE_URL",
    "RAGBENCH_ALLOW_DB_HOST",
    "PGHOST",
    "PGHOSTADDR",
)


@pytest.fixture(autouse=True)
def _isolated_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
