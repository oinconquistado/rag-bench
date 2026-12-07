# ADR 0011 — Evaluation workflows, the PR comparison and publishing

- Status: accepted (built and statically checked; not yet run: see Consequences)
- Date: 2026-12-07
- SPEC phase: 10 (§10); amends ADR 0002 decision 3, follows ADR 0005

## Decision

1. **Workflows stay thin; decisions live in tested Python.** Which run to continue (`ragbench run --continue` → `runner.latest_resumable`), what may be published (`ragbench report --for-pages` → `report.publish`), what the PR comment says (`ragbench compare` → `report.compare`). A guard (`tests/quality/test_workflows.py`) pins the rules: every action pinned by a 40-hex SHA, read-only default, `permissions` on every job, no `pull_request_target`, `pages` only in a job bound to the `github-pages` environment, a PR-writing job sees no secret and checks out no code.
2. **The eval smoke** is `experiments/smoke.yaml`: 15 fixed `dev` ids in proportion to dev's categories (6 factual, 3 multi-trecho, 4 coloquial, 2 não respondível; q062 left out as borderline), on the default configuration (`ask`'s 1000/0, top 5), 60 calls planned, 90 allowed (JSON retries). A grid's `questions` list must be all reviewed and in the split, or the run is refused (`golden_empty`), never shrunk. The T3 gate's `eval-smoke` step is N/A locally, with its reason, when there is no `LLM_API_KEY` or a smoke question is unreviewed, and fails in CI.
3. **`eval-smoke.yml`** runs on PRs into `main` from the same repository's `development` only. It runs the smoke on the PR's code and on `main`'s, each with its own database and the shared content-addressed caches (saved even after a failure). Any failure on `main`'s side means "sem base". A separate job, with `pull-requests: write`, no secret and no checkout, posts or updates the comment.
4. **The comparison** is paired (bootstrap per metric, "empate técnico" when the interval includes zero) only between runs with the same `METRICS_VERSION` and measurement hash. Otherwise both tables appear side by side, marked not comparable. A private corpus gets no numbers in a comment.
5. **`eval-full.yml`** runs on `main` only, by hand or on a daily schedule that does nothing unless the repository variable `EVAL_FULL_SCHEDULE` is `on`. One concurrency group, never cancelled. It continues the newest stopped run that measures what the grid measures now, or starts one, spending at most `max_calls` (`--stop-at-budget`). Exit 0 is complete, **3 is the budget spent as planned (success)**, **4 is a failing provider (the job fails)**. State (`.cache`, `runs/`) is restored by prefix and saved under a unique key even after a failure; it becomes an artifact only for a public corpus.
6. **Publishing is fail-closed, from run files only.** The manifest records `limit` and `corpus_public` (from `SOURCES.md`; no flag means private). `--for-pages` requires: complete, current `METRICS_VERSION`, stage full, split `test`, no `--limit`, no `questions` list, `corpus_public: true`. Only a manual run with `publish: true` builds the site, into a clean folder, and the deploy job goes through the `github-pages` environment, where the owner adds required reviewers (the user's confirmation). A scheduled run never publishes.

## Consequences

- `METRICS_VERSION` 6 (grid `questions`, manifest `limit` and `corpus_public`; no number moves).
- **Not accepted yet:** none of this has run. It needs the GitHub billing lock lifted, the `LLM_API_KEY` repository secret, Pages enabled with reviewers on `github-pages`, the schedule variable if wanted, the smoke questions reviewed, and a promotion PR. Each is the user's step.
- Most promotions bump `METRICS_VERSION`, so the smoke comment will often show two tables, not a difference.
