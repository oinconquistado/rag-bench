# ADR 0013 — CI, the scheduled evaluation and the report on Railway

- Status: accepted (built; verified locally, with a probe service and by manual deploys of `development` 3c6dd7e to `api` and `eval`; the link to `main` waits for the Railway account's access to the GitHub repository; no scheduled run, no publish yet)
- Date: 2026-12-08
- Supersedes ADR 0011; amends ADR 0002 decisions 1, 3 and 5 and ADR 0012 decision 2

## Context

The GitHub account's billing lock refused every Actions job (each failed in about 4 s), so `ci`, `eval-smoke` and `eval-full` never ran. The owner asked to drop GitHub's CI/CD and run everything on Railway, deploying production on every push to `main`, with the scheduled evaluation and the public report built now and the schedule off.

Railway has no PR checks or PR comments, no static hosting like Pages, and a volume belongs to one service. A probe service (2026-12-08) showed: a deploy with no cron schedule runs the start command once and, with restart policy `NEVER`, stays stopped; a volume survives across cron runs; an unprivileged user cannot write to a fresh volume (Railway mounts it as root); the schedule can be set and cleared through Railway's API.

## Decision

1. **No GitHub Actions.** The three workflows, their guard (`test_workflows.py`) and the gate's `actionlint` step are removed. The gate stays local (`uv run gate`), the one way to run a tier.
2. **The build is the CI.** The `Dockerfile`'s `check` stage installs the dev dependencies and runs `gate --tier T2`; the runtime stage copies a marker from it, so a red commit fails the build and Railway keeps the live deploy. The integration suite never runs against Railway's database (its tables share the `rb_` prefix with the live indexes): it stays local, against docker compose.
3. **Two services meant to deploy from `main` on every push:** `api` (the image's default command) and `eval` (the same image, another start command), with wait-for-CI off and the `Dockerfile` path pinned, so `main` builds nothing until it holds the `Dockerfile`. Connecting them needs the Railway account to have access to the GitHub repository (refused on 2026-12-08: "User does not have access to the repo"); until then, deploys are manual: `railway up` from a clean clone of a pushed commit.
4. **The scheduled evaluation is off in code, not only in the schedule.** `ragbench eval-job` does nothing (exit 0) unless `RAGBENCH_EVAL_MAX_CALLS` is set; with it, it builds missing indexes and runs `run --continue --stop-at-budget` with that budget: a spent budget exits 0 (the next run continues the same run), a failing provider exits 4. **The budget is per run, not per day:** every start of the job spends up to it, and the job starts on each cron tick, each deploy of `eval` and each change of its variables (a variable change redeploys the service), so setting `RAGBENCH_EVAL_MAX_CALLS` itself starts a run. The cron schedule is the owner's to set (Railway's service settings) and the budget, `LLM_API_KEY` and `RAGBENCH_PUBLISH` are the owner's to set; an agent sets none of them.
5. **State lives on the `eval` service's volume** (`/app/state`: `cache/` and `runs/`; the image links `.cache` and `runs` there). The service starts as root (`RAILWAY_RUN_UID=0`) only to hand the volume to `app`, then drops privileges with `setpriv`.
6. **The report reaches the API through Postgres.** With `RAGBENCH_PUBLISH=on`, a complete run that passes `report.publish` (complete, full grid, `test` split, no limit or question list, public corpus, current `METRICS_VERSION`) is built and replaces the whole `rb_site` table in one transaction; otherwise nothing is published and the reasons are printed. The API serves it at `/site/` by exact path, only `.html`, `.svg` and `.md`, with `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src 'self'` and `nosniff`. Setting `RAGBENCH_PUBLISH=on` is the owner's confirmation that publishing needs.
7. **The promotion PR** has no automatic smoke: the eval smoke runs locally (`uv run gate --tier T3`) and `ragbench compare` is pasted in the PR by hand.

## Consequences

- No check guards a PR; a merge to `main` is checked by its own build, after the fact.
- Numbers published from Railway come from PostgreSQL 18 (local and the smoke use 17); HNSW with `ef_search` above the table size returns the exact top-k on both.
- Railway bills the `eval` service only while it runs, plus its volume; the API stays always on.
- `/site/` no longer serves a local `site/` folder: locally, open `site/index.html` from disk.
- Configuring a service: `railway environment edit` reported success but applied nothing; service settings (restart policy, cron, Dockerfile path) go through `railway api` (`serviceInstanceUpdate`). The commands are in `docs/system/operations.md`.
