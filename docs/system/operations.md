# Operations

## Change tiers and the gate script

`uv run gate --tier <T>` (`src/ragbench/gate.py`) is the one way to run a tier's gates, locally and in CI. Every step runs even after a failure; the summary lists passed, N/A and failed steps, and any failure exits non-zero.

| Tier | Steps |
|---|---|
| T0 | guards (`tests/quality`) |
| T1 | T0 + `ruff check`, `ruff format --check`, `mypy` (strict, `src/`), report template tests (`-m report`) |
| T2 | T1 + affected unit tests (`pytest --testmon`) |
| T3 | T1 + whole unit suite, integration suite (`-m integration`), eval smoke (`-m "eval and smoke"`), `metrics-version` (`python -m ragbench.version_check`) |
| T4 | T3 + `actionlint`, `pip-audit` |

A pytest step that collects nothing (exit code 5) is **N/A** with its reason only where that is legitimate: report templates and integration before they exist, and testmon finding no affected test. An empty whole unit suite is a failure. The `eval-smoke` step checks first that it can run (`gate.smoke_ready`: an `LLM_API_KEY` and the 15 smoke questions reviewed): if not, it is N/A with the reason locally and a failure in CI (`CI` set).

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
- `eval-smoke.yml` — PRs into `main` from this repository's `development`: the smoke (`experiments/smoke.yaml`) on the PR's code and on `main`'s (own databases, shared content-addressed caches saved even on failure; any failure on `main`'s side = no base), `ragbench compare`, then a separate no-secret, no-checkout job with `pull-requests: write` posts or updates the comment. Needs the `LLM_API_KEY` secret.
- `eval-full.yml` — `main` only; manual (`max_calls`, `publish`) or the daily schedule when the repository variable `EVAL_FULL_SCHEDULE` is `on`. `ragbench run experiments/grid.yaml --continue --stop-at-budget`: exit 3 (budget spent) is success, 4 (provider failing) a failure. `.cache` and `runs/` restored by prefix and saved under a unique key even after failure; an artifact only for a public corpus. A manual `publish` of a complete run builds `site/` cleanly with `ragbench report --for-pages` and deploys through the `github-pages` environment (add required reviewers there).
- `tests/quality/test_workflows.py` pins the workflow rules (SHA pins, read-only default, per-job permissions, no `pull_request_target`, Pages only behind the environment, no secret or checkout in a PR-writing job). Decision record: `docs/adr/0011-evaluation-workflows-and-publishing.md`.
