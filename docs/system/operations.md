# Operations

## Change tiers and the gate script

`uv run gate --tier <T>` (`src/ragbench/gate.py`) is the one way to run a tier's gates, before every merge (there is no CI: ADR 0016). Every step runs even after a failure; the summary lists passed, N/A and failed steps, and any failure exits non-zero.

| Tier | Steps |
|---|---|
| T0 | guards (`tests/quality`) |
| T1 | T0 + `ruff check`, `ruff format --check`, `mypy` (strict, `src/`), report template tests (`-m report`) |
| T2 | T1 + affected unit tests (`pytest --testmon`) |
| T3 | T1 + whole unit suite, integration suite (`-m integration`), eval smoke (`-m "eval and smoke"`), `metrics-version` (`python -m ragbench.version_check`) |
| T4 | T3 + `pip-audit` |

A pytest step that collects nothing (exit code 5) is **N/A** with its reason only where that is legitimate: report templates and integration before they exist, and testmon finding no affected test. An empty whole unit suite is a failure. The `eval-smoke` step checks first that it can run (`gate.smoke_ready`: an `LLM_API_KEY` and the 15 smoke questions reviewed): if not, it is N/A with the reason locally and a failure in CI (`CI` set).

## Test markers

Unit tests (default, `uv run pytest`) run from an empty temporary working directory with the project's env variables cleared (`tests/unit/conftest.py`), so a local `.env` never leaks in, and with Python internet sockets disabled by `pytest-socket` (C extensions such as libpq bypass it: unit tests must use `MemoryStore`, never `PgVectorStore`); `tests/conftest.py` re-enables them only for tests marked `integration` or `eval`. Markers: `integration` (pgvector from docker compose), `eval` (real models, costs calls), `smoke` (the 15-question eval smoke), `report` (template tests).

## Guards (`tests/quality/`)

- `test_file_size.py`: no `.py` file in `src/` or `tests/` over 300 lines.
- `test_agents_size.py`: `AGENTS.md` at most 300 lines and 24 KiB.
- `test_socket_guard.py`: a unit test cannot open an internet socket; an integration test can.
- `test_db_and_sdk_imports.py`: `psycopg`/`pgvector` only in `store/pgvector.py` (connecting once, after the guard); `openai` only in `embeddings.py` and `llm.py`.

The T3 and T4 gates run the integration suite: `docker compose up -d` first.

## Running locally (ADR 0016)

No cloud deployment: the Railway project was deleted and the repository is the distribution.

- **Tester:** `docker compose --profile app up --build` builds the `Dockerfile` (runtime dependencies and the e5 model baked in, user `app`), starts Postgres, then the API: `ragbench index-grid experiments/grid.yaml` (idempotent) and Uvicorn, published on `127.0.0.1:8000` only. `.env` is read if present (`LLM_*`, `GEN_MODEL`, `JUDGE_MODEL`, `RAGBENCH_API_TOKEN`); `DATABASE_URL` is set by the compose file to the `postgres` service, which the database guard accepts. Caches and runs live in the `state` volume; `down -v` drops it and the database.
- **Developer:** `docker compose up -d` starts the database alone (the API is in the `app` profile), and everything else runs through `uv run`.
- **No CI:** the gates run locally before every merge; the integration suite and the eval smoke are part of T3.
