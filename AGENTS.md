# AGENTS.md — Project Guide

> The rules, workflow, gates and invariants of this repo; each area's detail lives
> in `docs/system/` (› System documents), the full specification in `docs/SPEC.md`. A shipped
> change updates what it touches, here or there, **in the same commit**; both are read as truth
> by the next session. This file is loaded whole into every session and has a ceiling
> (`tests/quality/test_agents_size.py`): an area's description goes to its document. Lessons
> learned, the changelog and the measurement changelog live in `README.md`.

## Non-Negotiable Rules

1. **Branch from `development`** before any code change. Never code directly on `main`.
2. **Plan first** (T1 and up, *Change tiers*): decompose the task into a temporary YAML plan before anything else — including tests.
3. **BDD before TDD:** a behaviour change (T2 and up) is specified as Given / When / Then scenarios in the plan before any test exists.
4. **TDD is mandatory for behaviour:** Red → Green → Refactor; every test traces back to a scenario. A visual change (T1) is proven by its guards and template tests, not by a new test.
5. **Run only what the change's tier names** — never a full suite or a paid evaluation by default.
6. **Only necessary code:** the minimum that fulfils the scenarios. No speculative abstractions or "for later" scaffolding.
7. **Measurement integrity first:** a number is never tuned, edited or compared outside the rules of *Measurement Integrity*. When convenience and a correct number conflict, the correct number wins.
8. **The golden set is human territory:** an agent may draft questions, never mark them `reviewed: true`, and never edit a reviewed one unasked.
9. **Promotion is ordered and one-way:** `development` → `main`. Never skip it, never push to `main` directly.
10. **Paid or irreversible operations** (an evaluation that calls a paid or rate-limited model beyond the smoke, dropping indexes, rotating secrets, publishing the report) run **only after explicit user confirmation** — never as a side effect of another task.
11. **Documentation, code identifiers and commit messages in English.** User-facing copy (prompts, golden set, report, README) is Brazilian Portuguese.
12. **Respect module boundaries** at all times.
13. **No Pull Requests unless explicitly requested.** Default: merge the feature branch into `development`, then delete it. The promotion to `main` is the one PR, opened when the user asks for it.

### Priority order (when rules conflict)

1. Measurement integrity, secrets and data safety
2. Non-negotiable workflow rules
3. Module boundaries and architectural contracts
4. Test correctness and deterministic behaviour
5. Documentation consistency
6. Delivery efficiency

## Behavioural Guidelines

These bias toward caution over speed; for trivial tasks, use judgment. Where they conflict
with the rules above, the rules win.

1. **Think before coding.** State assumptions. If several interpretations exist, present them — don't pick silently. If a simpler approach exists, say so. If something is unclear, stop and ask.
2. **Simplicity first.** No features beyond the request, no abstractions for single-use code, no unrequested configurability, no error handling for impossible cases. If 200 lines could be 50, rewrite. *Would a senior engineer call this overcomplicated?*
3. **Surgical changes.** Don't "improve" adjacent code, comments or formatting; match the existing style. Mention unrelated dead code — don't delete it. Remove only the orphans **your** change created. Every changed line traces to the request.
4. **Goal-driven execution.** Turn tasks into verifiable goals ("fix the recall bug" → "a test reproduces it, then passes"). For multi-step work: `1. [step] → verify: [check]`. Strong success criteria let you loop alone; weak ones force constant clarification.
5. **A surprising number is a bug until explained.** A config that wins by a lot, a metric at 100% or 0%, a run that got cheaper for no reason: investigate before reporting.

## System documents

Read the document of what you touch before the code. The specification is `docs/SPEC.md`, the decisions in `docs/adr/`.

| Touching | Read |
|---|---|
| Loading documents, normalisation, chunkers, offsets | `docs/system/ingestion-and-chunking.md` |
| Embeddings, the embedding cache, pgvector, index configs | `docs/system/retrieval-and-storage.md` |
| The LLM client, providers, the response cache, retries, prompts | `docs/system/llm-and-prompts.md` |
| The golden set: schema, evidence, categories, splits, review | `docs/system/golden-set.md` |
| Retrieval metrics, judges, abstention, cost, the quality score, bootstrap | `docs/system/evaluation.md` |
| The grid, the runner, resume, manifests, run files | `docs/system/experiments-and-runs.md` |
| The HTML report, its charts, `summary.md` | `docs/system/reporting.md` |
| The FastAPI app and the playground | `docs/system/api-and-playground.md` |
| Railway services, the build gate, the eval job, publishing, the gate script | `docs/system/operations.md` |

## Task Planning

Every task starts with a **temporary YAML plan** — no test is written and no code touched before it exists.
The cycle is **Plan → BDD scenarios → Red → Green → Refactor**.

- **Temporary:** lives in a git-ignored `.plan/` directory, never versioned, removed when the task closes.
- **Concise but unambiguous**, with logically grouped subtasks that can each be executed and verified alone.
- **Kept current:** when scope changes, update the plan in the same step.
- **Not a deliverable:** lasting decisions go into this file, its system document or an ADR; the changelog into `README.md`.
- **A SPEC phase is a task**, or several: one plan per task, never one plan for the whole SPEC.

```yaml
task: <short title>
spec_phase: <N, or "none">
target_branch: development
tier: <T0–T4>
behaviors:                 # BDD — written before any test
  - scenario: <name>
    given: <initial state>
    when: <action/event>
    then: <observable outcome>
blast_radius: <changed files/modules + their importers>
measurement_impact: <"none", or which metrics may move and why>   # T3 and up
groups:
  - name: contract & types
    steps: [<smallest actionable subtask>]
  - name: tests (Red)
    steps: [<…>]
  - name: implementation (Green)
    steps: [<…>]
smokes: <required connector/eval smokes, or "none + reason">
notes: <constraints, boundaries, affected modules>
```

## Change tiers

The highest tier a change touches picks its gates (never lowered by size): `uv run gate --tier <T>` runs them; `docs/system/operations.md` › Change tiers.

| Tier | Change | Plan and tests | Gates before merging into `development` |
|---|---|---|---|
| T0 | Docs, comments | None | the guards |
| T1 | Visual: report or playground templates, CSS, chart styling, copy; no number changes | One line in chat; no new test | the guards, ruff, mypy, the report's template tests |
| T2 | Behaviour that cannot move a score: CLI, API, runner plumbing, caches, storage, resume | Full cycle | the affected unit tests (`pytest-testmon`) and the T1 gates |
| T3 | Measurement: anything that can move a number — chunkers, retrieval, prompts, judges, metrics, thresholds, the quality score, stats, the golden set schema, default models | Full cycle + `measurement_impact` + ADR | the whole unit suite, the integration suite, the eval smoke, a `METRICS_VERSION` bump and a line in the measurement changelog |
| T4 | Deploy config (`Dockerfile`, Railway services), secrets and permissions, dependencies, the database schema, the corpus and its licence | Full cycle | the T3 gates that apply, `pip-audit` |

## Workflow

1. Discover the real state of the repo (`git status`, the last run in `runs/`, the SPEC phase in progress).
2. Get on the correct branch.
3. Write the YAML plan, then the BDD scenarios in it.
4. Write tests first, derived from the scenarios.
5. Implement until they pass; refactor.
6. Run the tier's gates.
7. Commit (English message, Conventional Commits) with tests and docs in the same commit.
8. Merge into `development`, push, delete the feature branch.

Promotion to `main` is a separate, deliberate step.

## BDD and TDD

- Scenarios are written **in domain language** (a question, its evidence, a retrieved passage, an abstention), never in implementation terms (tables, classes, endpoints).
- Cover the happy path **and** the edge cases that matter: evidence split across two chunks, an empty retrieval, a judge answering invalid JSON, a rate-limited provider, a resumed run.
- Rules that outlive the task go to `docs/`.
- A test with no scenario tests implementation details; a scenario with no test is an unverified promise — both are defects.
- **Red** — failing test encoding a scenario. **Green** — the minimum to pass. **Refactor** — improve without breaking it.
- **Connector smoke tests are mandatory** for every external integration (pgvector, each LLM provider, the embedding model download): written during Red, kept green, run before delivery.

## Branch Promotion

| Branch | Publishes | Purpose |
|---|---|---|
| `development` | — | Daily work; feature branches merge here |
| `main` | what is deployed to Railway (by hand), the published report, the README's numbers | **What recruiters and users see** |

- Always by merge, always in order. Never merge a feature branch into `main`; never rebase or force-push `development` or `main`.
- **To `main`:** a PR the user asks for; the eval smoke runs locally and its `ragbench compare` against `main` is pasted there; the whole unit and integration suites green on the commit; the README's numbers come from a full run of the same `METRICS_VERSION`.
- **Publishing the report** runs from `main`'s eval service only, on a full run, once the user sets `RAGBENCH_PUBLISH=on`.
- **Hotfix:** branch from `main`, fix, merge to `main` (with approval), then back-merge into `development` immediately.

## Measurement Integrity

The product is a number people trust. These rules protect it; each one is pinned by a guard under `tests/quality/`.

- **Comparable means same version.** Every run records `METRICS_VERSION` and a measurement hash (prompts, metric thresholds, judge model, golden set test split). The report **refuses** to compare runs whose hashes differ.
- **Tune on `dev`, report on `test`.** The golden set carries a `split`; prompts, thresholds and chunkers are tuned on `dev` only. Numbers in the README and the published report come from `test`. Looking at `test` failures to tweak a prompt is a leak: say so and move the question to `dev`.
- **Never edit the ruler to change the result.** No golden set edit, threshold change or prompt change is made *because* a config looks bad; a real error in a reviewed question is fixed by the user and logged in the measurement changelog.
- **Runs are immutable.** `runs/<id>/` is written once by the runner; reports are generated from its files only. Nothing hand-edits a result, a summary or a chart.
- **The judge is not the generator.** Config load refuses a judge model equal to the generator model.
- **Uncertainty is always shown.** No score is reported without its 95% bootstrap interval; a difference whose paired interval includes zero is written "empate técnico", never "venceu".
- **Errors are counted, not dropped.** A `judge_error` or a failed generation stays in the denominator as its own column; a run with more than 5% errors is flagged in the report.
- **Determinism:** temperature 0, fixed seeds, sorted inputs; two runs from the same cache produce byte-identical `summary.json`.

## Data, Cost and Environment Safety

- **Confirm the target before any database action.** Every entry point that reaches Postgres goes through one guard (`ragbench.store.guard`): it accepts `localhost` and the CI service only, unless `RAGBENCH_ALLOW_DB_HOST` **names** the host (a truthy value does not unlock it). A test fails if an entry point bypasses it.
- **Tables are owned by prefix.** The tool only creates, reads or drops `rb_*` tables; `ragbench index --reset` refuses anything else.
- **Every paid run states its cost first.** The runner estimates calls and tokens before starting and refuses above `--max-calls` (default: the smoke's size). Over it, state what will run, on which provider and at what estimated cost, then wait.
- **Every wait is bounded:** a timeout on every LLM and embedding call, bounded retries with exponential backoff, `Retry-After` honoured on 429, a concurrency semaphore per provider.
- **A provider that keeps failing is cut off, not waited on:** after N consecutive failures (no answer, 5xx, 429 beyond the retries) the runner stops cleanly and the run stays resumable.
- **Caches are content-addressed** (sha256 of model + input + parameters), never keyed by time or run; deleting a cache costs money, so it needs confirmation.

## Security and Privacy

- **Secrets via env only**, validated at boot by `Settings`; `.env*` is git-ignored, `.env.example` holds names and no values. A provider key is never logged, printed or written in a manifest.
- **Railway is least-privilege:** keys, the API token, the eval budget and publishing are service variables the user sets, never an agent, never printed; the database is on the private network only; the eval service runs as root only to hand its volume to `app`.
- **Corpus and model output are untrusted text.** A document may carry a prompt injection; the generator's prompt delimits it, and the report treats every corpus, question and model string as data.
- **HTML sinks are allowlisted.** Jinja2 autoescape is on everywhere; `|safe` and `Markup` appear only in the places listed by `tests/quality/test_html_sinks.py`. The playground renders model output as text, never as HTML or Markdown-to-HTML without sanitising.
- **Only public corpora are published.** A corpus declares `public: true|false` in `SOURCES.md`; runs of a private corpus contain its text and never reach the published report or a PR.
- **No personal data in the corpus, golden set or fixtures.** The demo corpus is public legislation; a user's private corpus stays out of version control.
- **Provider errors are tokens, never prose:** a failure becomes a code (`llm_rate_limited`, `llm_timeout`, `judge_invalid_json`, `db_unreachable`); a provider's message may echo input, so it is never stored or rendered.
- **The README carries the disclaimer:** a technical demonstration, not legal advice.
- Security findings rank above delivery: fix or record them in `docs/security-backlog.md` before shipping.

## Implementation Standard

- **Reuse before you add.** Check the existing protocols and helpers first. If logic appears in more than one place, extract one primitive and keep wrappers thin.
- **300-line file limit** (`tests/quality/test_file_size.py`). Split larger modules.
- **No dead code.** `ruff check --fix` and `ruff format` before every commit; `mypy --strict` on `src/`.
- **One vocabulary per concern.** Categories, error codes, metric names and thresholds each live in one module; the report and the API import them, never restate them.
- **Invariants become tests.** A rule worth writing down here is worth a static guard under `tests/quality/` that fails when it is broken.
- **Every LLM call goes through `ragbench.llm.LLMClient`** (cache, retry, timeout, token count, error codes). Calling an SDK directly is a guard failure.
- **Judges answer JSON validated by a Pydantic model**, never parsed from free text; at most two retries on invalid JSON, then `judge_error`.
- **Prompts are files** under `src/ragbench/prompts/`, versioned and part of the measurement hash; never f-strings scattered in code.
- **Offsets are the truth of a chunk:** `doc.text[start:end] == chunk.text` holds for every chunker, pinned by a property test.
- **Config is data:** grids and settings are YAML and env read into Pydantic models; no magic numbers in the pipeline.
- **Dates are UTC ISO** in every run file; the report formats them for display.

## Testing

- **A good test validates behaviour and contract**, not implementation, from a deterministic state it sets up itself.
- **Scope before running:** by tier. T2 runs the affected tests (`pytest-testmon`); T3 the whole unit suite, the integration suite and the eval smoke. The full evaluation runs only on request.
- **Markers:** unit (default, no IO), `integration` (pgvector from `docker compose`), `eval` (real models, costs calls). `uv run pytest` runs unit only.
- **Unit tests never touch the network:** `FakeLLM`, `FakeEmbedder` and `MemoryStore`; a socket guard fails any test that opens a connection.
- **The eval smoke** is the fixed list of 15 `dev` questions on the default config; it runs locally, when its tier asks and before the promotion PR.
- **Coverage is measured, never guessed** (`pytest-cov`), with unit and integration merged.
- **Quality gates:** the pre-commit hook stays fast (secrets scan + ruff only). No "known failures" list — fix red, don't tolerate it.
- **When implementation changes:** update tests in the same commit; drop obsolete ones; a bug fixed without coverage gets a test that would have failed before.
- **Property tests** (`hypothesis`) for chunkers, offset overlap and bootstrap; **known-value tests** for Recall@k, MRR, Cohen's kappa and the quality score.
- **Flakiness:** no sleeps, no wall-clock in assertions, seeds everywhere.

## Architecture and Boundaries

A Python package (`src/ragbench`) with a CLI and a small API. Dependencies point one way:

```
cli, api  →  runner  →  generate, metrics, retrieval  →  llm, embeddings, store  →  config
report    →  (run files only)
```

| Module | Responsibility |
|---|---|
| `config` | `Settings` (env) and the YAML models (grid, index config, golden set) |
| `ingest`, `chunking` | Documents and chunks with offsets; pure, no IO but reading the corpus |
| `embeddings` | `Embedder` protocol, local e5 and OpenAI-compatible, the embedding cache |
| `store` | `VectorStore` protocol, pgvector and in-memory, the database guard |
| `llm`, `prompts` | The one LLM client and the prompt files |
| `generate`, `retrieval` | Answering a question from an index config |
| `golden` | Loading, validating and locating evidence |
| `metrics` | `retrieval` (pure), `judge` (through `LLMClient`), `stats` (pure) |
| `runner` | The grid, resume, the manifest; writes run files (`runfiles`: their names and readers); `adhoc` measures an uploaded document, writing nothing |
| `labels` | Blind judge samples for human labels, and judge-vs-human agreement |
| `report` | Static site and `summary.md` from run files |
| `api`, `cli` | Entry points only: parse, call, print |

- `report` never imports `runner`, `llm` or `store`: it reads files, so any run can be re-rendered offline.
- `metrics.retrieval` and `metrics.stats` are pure: no IO, no clock, no randomness without a passed seed.
- `api` and `cli` hold no logic a test would need to reach.
- Providers are swapped by config (`base_url`, model id), never by branching in feature code.

## Stack

| Layer | Technologies |
|---|---|
| Language | Python 3.12, `uv` (lockfile versioned) |
| Interfaces | Typer (CLI), FastAPI + Uvicorn (API), Pydantic v2 + pydantic-settings |
| Retrieval | sentence-transformers (`intfloat/multilingual-e5-small`), PostgreSQL 17 + pgvector (HNSW, cosine), `psycopg` 3 |
| Models | Remote only, one OpenAI-compatible client: Gemini API (default, ADR 0005) or OpenAI by `base_url`; no local LLM |
| Report | Jinja2 (autoescape), static HTML, inline SVG charts (no JavaScript) |
| Quality | ruff, mypy (strict), pytest, pytest-testmon, pytest-cov, hypothesis, pip-audit |
| Infra | Docker Compose (local pgvector); Railway, production only: the API, the eval job and Postgres, deployed by hand (`railway up`), the API asleep when idle, the T2 gate in the image build (ADR 0012, 0013) |

- Commands run through `uv run`; no global installs, no `pip install` outside `uv`.
- The gate script (`uv run gate --tier <T>`) is the one way to run a tier's gates, locally and in the image build.

## Common Mistakes

- Coding on `main`; skipping the plan; tests without scenarios or after implementation
- Tuning a prompt or threshold on `test` questions; comparing runs of different `METRICS_VERSION`
- Reporting a winner without its interval; dropping `judge_error` rows from the denominator
- Marking golden questions `reviewed: true`, or editing a reviewed one unasked
- Starting a paid run without stating its cost; deleting a cache unasked
- Calling a model SDK directly instead of `LLMClient`; a unit test that touches the network
- Rendering corpus or model text as HTML; publishing a private corpus's run
- Leaving documentation for "follow-up"; opening PRs automatically

## Checklists

### Before first commit

- [ ] New, scoped English branch from `development`?
- [ ] Tier chosen; for T2 and up, YAML plan with BDD scenarios written before any test?
- [ ] For T3, `measurement_impact` stated and an ADR drafted?
- [ ] Tests written first, each traceable to a scenario; blast radius scoped?
- [ ] Module boundaries respected; no file over 300 lines; no dead code; ruff and mypy pass?
- [ ] Documentation updated in the same commit?

### Before delivery

- [ ] The tier's gates pass; every scenario covered by a passing test?
- [ ] Fakes match the current contract; required smokes added and run?
- [ ] No secrets, private corpus text or run files versioned?
- [ ] For T3: `METRICS_VERSION` bumped, measurement changelog updated, eval smoke green?

### Before promotion

- [ ] `development` → `main` by a PR the user asked for, no direct push?
- [ ] Eval smoke run locally and its compare pasted on the PR; unit and integration suites green on the commit?
- [ ] README numbers from a full run of the current `METRICS_VERSION`, on the `test` split?
- [ ] Publishing (`RAGBENCH_PUBLISH`) set by the user; the corpus is `public: true`?
- [ ] Hotfix back-merge planned?
