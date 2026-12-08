# ADR 0016 — Local only: no cloud, Docker Compose for testers

- Status: accepted. Verified with unit tests, the integration suite and `docker compose --profile app up --build` on the owner's machine (pages and assets served on 127.0.0.1:8000); the Railway project deleted
- Date: 2026-12-08
- Supersedes ADR 0012 and ADR 0013

## Context

The API ran on Railway behind a token (ADR 0012), with a scheduled evaluation job and the report published to Postgres and served at `/site/` (ADR 0013). The owner decided that a portfolio project should not keep a public endpoint: any hosted copy exposes the API, its caches (which may hold model answers quoting an uploaded document) and the owner's quota. A tester should clone the repository and run it on their own machine, with their own key.

## Decision

1. **No cloud deployment.** The Railway project is deleted (API, eval job, database, volume). The repository on GitHub is the distribution.
2. **Two local paths.** A tester runs `docker compose --profile app up --build`: Postgres and the API, the grid's indexes built on start, the API published on `127.0.0.1:8000` only. A developer keeps `uv` and `docker compose up -d` (the database alone; the `app` profile keeps that command unchanged for tests and development).
3. **The token guards model calls only.** Anything that calls the model needs `RAGBENCH_API_TOKEN`; the README explains it as a password the tester makes up. What calls no model needs no token: the playground without a key shows the retrieved passages, and an upload's retrieval is measured without one (amending ADR 0014, where the token also bounded a hosted API's CPU). No key is shipped in the repository: a key published on GitHub is scraped within minutes. Cross-site refusal and the database guard are unchanged.
4. **Cloud-only code goes.** `ragbench eval-job`, `jobs.publish_run`, the `rb_site` store, the `/site/` route, `RAGBENCH_EVAL_MAX_CALLS` and `RAGBENCH_PUBLISH` are removed. `report --for-pages` stays: it decides which runs may give the README its numbers.
5. **No gate in the image build.** The `Dockerfile`'s `check` stage was Railway's CI; a tester's build now installs runtime dependencies only. The gates run locally before every merge (`uv run gate --tier <T>`).

## Consequences

- No online demo: seeing it work takes one command and a free Gemini key.
- No automatic check on pushes or PRs; the local gates are the only check (as they already were in practice).
- `config.py` and `store/` lose fields and a table: `METRICS_VERSION` 11, with no number moving.
