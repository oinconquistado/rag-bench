# ADR 0012 — The API hosted on Railway, closed by a token

- Status: superseded by ADR 0016 (the project runs locally only; the Railway project was deleted). Was: accepted (deployed with no `LLM_API_KEY` and no token: model routes refuse; no real `/ask` yet)
- Date: 2026-12-07
- Amends ADR 0002 decision 5 ("no hosted API")

## Context

The owner asked for the API on Railway, in a project of its own, production only. ADR 0002 kept the API local because it has no authentication and every question spends the owner's model quota; a public URL changes that.

## Decision

1. **Closed by default.** `POST /ask` and `POST /` (the form) answer only when `RAGBENCH_API_TOKEN` is configured and presented (`Authorization: Bearer <token>` or the form's password field), compared in constant time as UTF-8 bytes; otherwise 401 `access_denied` before any model call. Reading stays open: `GET /`, `GET /runs`, `GET /runs/{id}`, `/site/`. The page never echoes the token.
2. **One Railway project, one environment (`production`), two services (three since ADR 0013):** the API, built from the repository's `Dockerfile`, and Railway's PostgreSQL (its image ships pgvector; PostgreSQL 18, where local and CI run 17), reached on the private network only (no public TCP proxy). `DATABASE_URL` is a reference to the database service's variable, never a pasted value; `RAGBENCH_ALLOW_DB_HOST` names the private host, so the database guard stays strict.
3. **The image** holds runtime dependencies only (`uv sync --locked --no-dev`), the corpus, the golden set, the grids and the e5 model baked in (`HF_HUB_OFFLINE=1`), and runs unprivileged. `.dockerignore` is an allowlist: no `.env`, caches or runs enter it. At start, `ragbench index-grid experiments/grid.yaml` builds the grid's missing indexes (idempotent), then Uvicorn serves on `$PORT`.
4. **Secrets are the owner's to set:** `LLM_API_KEY` and `RAGBENCH_API_TOKEN` are set by the owner in Railway, never by an agent.

## Consequences

- The deploy runs `development`'s code at the deployed commit, not `main`'s; deploys are manual (`railway up`), not tied to the promotion.
- Railway bills by usage: one always-on API (~1 GB of memory with torch and e5) and one database.
- The embedding and response caches live in the container and are lost on redeploy (indexes live in Postgres, so a restart re-embeds nothing it already stored).
- `GET /runs` lists nothing: runs are produced locally or in CI and are not shipped in the image.
