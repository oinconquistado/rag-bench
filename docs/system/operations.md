# Operations

## Change tiers and the gate script

`uv run gate --tier <T>` (`src/ragbench/gate.py`) is the one way to run a tier's gates, locally and in the image build (the `Dockerfile`'s `check` stage runs T2). Every step runs even after a failure; the summary lists passed, N/A and failed steps, and any failure exits non-zero.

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

## Railway (ADR 0012, ADR 0013)

No GitHub Actions: the GitHub account's billing lock refused every job. One Railway project, `rag-bench`, one environment, `production`, three services: `Postgres` (Railway's image, pgvector, private network only), `api` and `eval`. `api` and `eval` build the repository's `Dockerfile` (path pinned). They are not linked to the repository (manual operation, ADR 0013): deploy by hand, `railway link --project <id> --environment production --service <svc>` in a clean clone of a pushed commit, then `railway up --service <svc> --ci` (never from the working tree, never `railway init`). The project's ids are in Railway; nothing here depends on them.

- **The build is the CI:** the `check` stage runs `gate --tier T2`; a red commit fails the build and the live deploy stays. The integration suite and the eval smoke run locally only (`uv run gate --tier T3`); never point the integration suite at Railway's database.
- **`api`:** pre-deploy command `ragbench index-grid experiments/grid.yaml` (once per deploy), start command `sh -c 'exec uvicorn ragbench.api:app --host 0.0.0.0 --port ${PORT:-8000}'`, `sleepApplication` on (sleeps when idle, wakes on a request). Variables: `DATABASE_URL=${{Postgres.DATABASE_URL}}`, `RAGBENCH_ALLOW_DB_HOST=${{Postgres.RAILWAY_PRIVATE_DOMAIN}}`, `LLM_BASE_URL`, `GEN_MODEL`, `JUDGE_MODEL`; the owner sets `LLM_API_KEY` and `RAGBENCH_API_TOKEN` (and, optionally, `RAGBENCH_UPLOAD_MAX_BYTES` and `RAGBENCH_UPLOAD_MAX_QUESTIONS` for the upload page, ADR 0014).
- **`eval`:** start command `sh -c 'mkdir -p /app/state/cache /app/state/runs && chown -R app /app/state && exec setpriv --reuid=app --regid=app --init-groups ragbench eval-job'`, restart policy `NEVER`, a volume at `/app/state`, `RAILWAY_RUN_UID=0` (root only to hand the volume to `app`), the same database and model variables as `api`. Off until the owner sets `RAGBENCH_EVAL_MAX_CALLS` (and `LLM_API_KEY`); it publishes only with `RAGBENCH_PUBLISH=on` and a publishable run. The budget is per run: every start spends up to it, and the job starts on each deploy, each change of the service's variables (which redeploys it) and each cron tick, so set the budget last. Run it by hand: `railway service redeploy --service eval` (the same image) or `railway up --service eval` (new code). No cron schedule is set; one could be (UTC, at least 5 minutes apart; a run still going skips the next).
- **Reading a job:** `railway logs --service eval`; runs, caches and the built site stay on the volume (`railway volume browse`).
- **Service settings** go through Railway's API, not `railway environment edit` (which reports success and applies nothing):

```bash
railway api 'mutation($s:String!,$e:String!){ serviceInstanceUpdate(serviceId:$s, environmentId:$e,
  input:{restartPolicyType: NEVER, dockerfilePath: "Dockerfile", startCommand: "<as above>"}) }' \
  --raw-var s=<service id> --raw-var e=<environment id>
# the schedule: input:{cronSchedule: "17 9 * * *"} to turn it on, input:{cronSchedule: null} to turn it off
```

- **Never** print `railway variables` or dump them as JSON: they hold the database password and the owner's keys.
