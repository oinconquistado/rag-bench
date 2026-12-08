# API and playground

Decision records: `docs/adr/0002-free-tier-infrastructure.md` (decision 5: a static playground on Pages and a Codespaces devcontainer), amended by `docs/adr/0012-hosted-api-on-railway.md` (the API hosted on Railway, closed by a token) and `docs/adr/0013-ci-and-evaluation-on-railway.md` (the published report served by the API).

## The local API (`ragbench.api:app`)

`uv run uvicorn ragbench.api:app` (127.0.0.1:8000). An entry point only: it composes `retrieve`, `generate` and `Judge`; services (embedder, store, LLM client, generator and judge configs, the offered configurations) come from `experiments/grid.yaml` and the env through `get_services`, which tests replace with fakes (`app.dependency_overrides`).

- `POST /ask` `{question (1–1000 chars), chunk_size=1000, overlap=0, top_k=5 (1–20), evaluate=false}` → `answer`, `citations`, served `model`, `cached`, `passages` (n, doc, start, end, score, text) and, with `evaluate`, `evaluation` (`abstained`, `faithfulness`, `errors`; coverage needs a golden question's key points, so it is not judged here). Every call to `/ask` may call the model (the response cache makes repeats free).
- `GET /runs` → runs newest first (`run_id`, `created_at`, `stage`, `split`, `metrics_version`, `complete`). `GET /runs/{id}` → its `manifest` and `summary` (or `null`); an id that is not a plain name or has no manifest → 404 `run_not_found`.
- `GET /site/{path}` serves the published report (`api/site.py`): the eval job's last publish, read from Postgres (`rb_site`, `store/site.py`) by exact path, only `.html`, `.svg` and `.md`, with a script-free CSP header and `nosniff`; anything else is 404 `site_not_found` (ADR 0013). Locally, open `site/index.html` from disk instead.
- `GET /` and `POST /` (form): the playground — a question, a configuration from the grid, the answer, the passages and the judge's notes, all rendered as escaped text (Jinja2 autoescape, CSP `default-src 'none'`).
- **Model routes need the access token:** `POST /ask` and `POST /` answer only when `RAGBENCH_API_TOKEN` is set and presented (`Authorization: Bearer <token>`, or the form's `token` field); otherwise 401 `access_denied` before any model call, so an API with no token configured never spends the key. Reading routes stay open. Locally, set the token in `.env` to use the playground.
- **Cross-site requests are refused:** any page open in the browser could POST to 127.0.0.1 and spend the user's key, so a non-GET request whose `Sec-Fetch-Site` is not `same-origin`/`none`, or whose `Origin` is another host, gets 403 `cross_site_refused`.
- **One set of services for every request:** `get_services` is cached; requests run on a thread pool, so the embedding cache and the LLM client are thread-safe. A judge the provider cannot reach after a good answer becomes a code in `evaluation.errors`, the answer is kept. `overlap >= chunk_size` is a 422.
- **Models and configurations come from `experiments/grid.yaml`** (as in a run), not from `GEN_MODEL`/`JUDGE_MODEL`, which `ragbench ask` uses. The form playground always judges: about three calls per new question.
- Failures are codes, never a provider's text: `{"error": code}` with 400 (`config_missing`), 401 (`access_denied`), 404 (`run_not_found`, `site_not_found`), 403 (`cross_site_refused`), 409 (`index_missing`, `index_stale`), 502 (`llm_*`), 503 (`db_unreachable`, `db_target_refused`); invalid input is FastAPI's 422.

- **Look:** both pages share `templates/_style.html.j2` (palette, type, form controls) and `_theme_toggle.html.j2`, a light/dark switch in CSS alone (`:has()`, no JavaScript under the CSP); it starts from the system's `prefers-color-scheme` and is not remembered across requests. Fonts are named stacks (Montserrat, IBM Plex Sans/Mono, Lora) used only when installed locally: the CSP loads nothing from outside.

## The upload page (`api/upload.py`, `runner/adhoc.py`)

ADR 0014. `GET /upload` shows the form (open); `POST /upload` measures (multipart, `RAGBENCH_API_TOKEN` in the form's `token`, cross-site refused). One stateless request: a document (`.md`, `.txt`, `.html`, UTF-8, at most `RAGBENCH_UPLOAD_MAX_BYTES`, default 50 000), up to `RAGBENCH_UPLOAD_MAX_QUESTIONS` (default 5) questions as fields `q1..qN` with their evidence quotes `e1..eN` (empty: the document cannot answer), and `generate` (empty, or one of the grid's config ids).

- `runner.adhoc.read_upload` turns the bytes into a `Document` (`doc_id` always `documento`); `runner.adhoc.measure` locates every quote first (`evidence_not_found` names the question), checks the generation request (`upload_invalid` for an unknown config, `config_missing` without a model client, `budget_exceeded` when `3 × questions > limits.max_calls`), then runs stage 1 on a fresh `MemoryStore` for every grid configuration and, if asked, `evaluate_unit` on the chosen one. Coverage is not judged (no key points). A question longer than 1000 characters or an evidence longer than 2000 is `upload_invalid` (they reach paid prompts). The page says what leaves the request: when generating, questions and passages go to the provider and answers stay in the response cache until the next deploy.
- The page shows Recall@k, Hit@k and MRR per configuration with 95% intervals and n (answerable questions), Recall@k per question, and for the chosen configuration quality, faithfulness, correct and false abstention with intervals, errors counted, each answer with its citations and passages (evidence marked). A provider failure ends generation with its code; judged questions stay.
- A request declaring more than the limit plus 64 KB (`FORM_ALLOWANCE`) is refused unread with 413 `upload_too_large`; the file's own bytes are checked again. Errors render in the page with their status (413, 422 `upload_invalid`/`evidence_not_found`, 400 `config_missing`/`budget_exceeded`, 502 `llm_*`); `access_denied` is the JSON 401 of every model route.
- Nothing is written: no run, no table, no report. Shared pieces (`Services`, `get_services`, `authorize`, `STATUS`, the templates) live in `api/deps.py`; `get_grid` and `get_upload_limits` are dependencies tests replace.

## The static playground

`ragbench report` also writes `site/playground.html` for runs that reached stage 2: every evaluated question with each configuration's answer (ranking order), quality, retrieved passages and the evidence highlighted. Static, no JavaScript; linked from `index.html`.

## Codespaces (`.devcontainer/devcontainer.json`)

Python 3.12 image, Docker-in-Docker for the pgvector compose service, `uv sync --locked`, the non-secret Gemini settings as container env, and `LLM_API_KEY` and `RAGBENCH_API_TOKEN` as Codespaces secrets of the user's own (never committed). Port 8000 is forwarded for the API, private by default: making it public lets anyone spend the key (`docs/security-backlog.md`). Not yet started in a real Codespace.

## The hosted API (Railway)

ADR 0012, ADR 0013. One Railway project, environment `production` only: the API service (built from `Dockerfile`, deployed by hand, asleep when idle), the `eval` service and a PostgreSQL service on the private network (`docs/system/operations.md` › Railway). A pre-deploy command runs `ragbench index-grid experiments/grid.yaml` (builds the grid's missing indexes, idempotent) once per deploy, and the service starts Uvicorn alone on `$PORT`, so waking from sleep is quick. Service variables: `DATABASE_URL` as a reference to the database's, `RAGBENCH_ALLOW_DB_HOST` naming the private host, the non-secret Gemini settings; the owner sets `LLM_API_KEY` and `RAGBENCH_API_TOKEN` there. Until both exist, the playground shows the form and refuses every question: without a token `access_denied`, without the key `config_missing` (the API starts without a model client; `get_services` builds one only when `LLM_BASE_URL` and `LLM_API_KEY` are set). A manual deploy (`railway up`) is from a clean checkout of a pushed commit, never the working tree.
