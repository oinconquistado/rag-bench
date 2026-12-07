# Operations

## Change tiers and the gate script

`uv run gate --tier <T>` (`src/ragbench/gate.py`) is the one way to run a tier's gates, locally and in CI. Every step runs even after a failure; the summary lists passed, N/A and failed steps, and any failure exits non-zero.

| Tier | Steps |
|---|---|
| T0 | guards (`tests/quality`) |
| T1 | T0 + `ruff check`, `ruff format --check`, `mypy` (strict, `src/`), report template tests (`-m report`) |
| T2 | T1 + affected unit tests (`pytest --testmon`) |
| T3 | T1 + whole unit suite, integration suite (`-m integration`), eval smoke (`-m "eval and smoke"`) |
| T4 | T3 + `actionlint`, `pip-audit` |

A pytest step that collects nothing (exit code 5) is **N/A** with its reason only where that is legitimate: report templates, integration and eval smoke before they exist, and testmon finding no affected test. An empty whole unit suite is a failure. The `METRICS_VERSION` bump check joins T3 when `METRICS_VERSION` exists (SPEC Phase 5).

## Test markers

Unit tests (default, `uv run pytest`) run from an empty temporary working directory with the project's env variables cleared (`tests/unit/conftest.py`), so a local `.env` never leaks in, and with Python internet sockets disabled by `pytest-socket` (C extensions such as libpq bypass it: unit tests must use `MemoryStore`, never `PgVectorStore`); `tests/conftest.py` re-enables them only for tests marked `integration` or `eval`. Markers: `integration` (pgvector from docker compose), `eval` (real models, costs calls), `smoke` (the 15-question eval smoke), `report` (template tests).

## Guards (`tests/quality/`)

- `test_file_size.py`: no `.py` file in `src/` or `tests/` over 300 lines.
- `test_agents_size.py`: `AGENTS.md` at most 300 lines and 24 KiB.
- `test_socket_guard.py`: a unit test cannot open an internet socket; an integration test can.
- `test_db_and_sdk_imports.py`: `psycopg`/`pgvector` only in `store/pgvector.py` (connecting once, after the guard); `openai` only in `embeddings.py` and `llm.py`.

The T3 and T4 gates run the integration suite: `docker compose up -d` first.

## Workflows

- `ci.yml` — every push and PR, two jobs. `checks`: `uv sync --locked` then `uv run gate --tier T2` (no network, no models). `integration`: a `pgvector/pgvector:pg17` service container on `localhost:5432` and `uv run pytest -m integration`, with the Hugging Face cache kept by `actions/cache`. Least privilege (`contents: read`); actions pinned by commit SHA with the tag in a comment.
- `eval-smoke.yml`, `eval-full.yml` — SPEC Phase 10, shaped by `docs/adr/0002-free-tier-infrastructure.md`: free tier only, two-stage grid, opt-in daily resumable full run.
