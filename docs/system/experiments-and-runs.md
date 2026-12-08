# Experiments and runs

Decision records: `docs/adr/0002-free-tier-infrastructure.md`, `docs/adr/0008-runner-resume-budget-and-aggregation.md`.

## The grid (`experiments/grid.yaml`, `ragbench.config.GridConfig`)

`name`, `corpus`, `golden`, `split` (evaluated, default `test`), `embedding` (`provider`, `model`), `generator` and `judge` (`model`, `temperature`, `max_tokens`; judge also `json_mode`; the judge must differ), `grid` (`chunker`, `chunk_size`, `overlap`, `top_k` lists), `coverage_threshold`, `shortlist` (`size`, `metric`, `split`), `limits` (`concurrency`, `requests_per_minute`, `max_calls`, `breaker_failures`; outside the grid hash), `pricing` (model → `input_per_mtok`, `output_per_mtok` in USD), `seed`. `run_configs()` expands the axes into `RunConfig(index, top_k)` with ids like `fixed-500-200-k5`; configs sharing an `IndexConfig` share one index.

## Running (`ragbench.runner`, `ragbench run`)

`ragbench run experiments/grid.yaml [--stage full|retrieval] [--split dev|test] [--limit N] [--max-calls N] [--stop-at-budget] [--resume RUN_ID | --continue] [--runs-dir runs]`. `--continue` resumes the newest unfinished run that measures what the grid measures now (`runner.latest_resumable`), or starts one (after a complete grid: a new run, answered from the cache). Two runs started in the same second get a numbered suffix (`…Z-name-2`). Exit 0 complete; 3 stopped at the budget (`budget_reached`); 4 stopped by a failing provider. A grid may list `questions`: exactly those reviewed ids of `split` (the smoke, `experiments/smoke.yaml`); one missing refuses the run.

`ragbench eval-job [grid] [--runs-dir runs]` is the scheduled evaluation on Railway (ADR 0013): off (exit 0, nothing built or called) without `RAGBENCH_EVAL_MAX_CALLS`; otherwise `index-grid`, then `run --continue --stop-at-budget --max-calls <that budget>` (a spent budget exits 0, a failing provider 4), then, with `RAGBENCH_PUBLISH=on` and a run that passes `report.publish`, the report replaces the published site (`jobs.publish_run`, `rb_site`).

1. Select the reviewed questions of `split` (first N by id with `--limit`) and of the shortlist split; none → `golden_empty`.
2. **Stage 1** (`runner.stage1`): index once per `IndexConfig`, retrieve once per question at the largest k, score Recall@k/Hit@k/MRR per config → `retrieval.jsonl`. No model.
3. **Shortlist** from the shortlist split's retrieval means (ties by id).
4. **Budget**: estimate 4 calls per pending unit (on start and resume); over `--max-calls` → `budget_exceeded` (nothing written) unless `--stop-at-budget`. The budget is enforced call by call (`LLMClient.limit_calls`, JSON retries included): reaching it stops the run with `budget_reached`, resumable.
5. **Stage 2** (`runner.units`): per (config, question), rebuild passages from offsets, generate, judge abstention, faithfulness and coverage (answerable questions with key points: every golden one; the upload page's questions have none, ADR 0014) → one `results.jsonl` row. Content failures are codes in the row; availability failures leave the unit pending and feed the breaker.
6. When every unit is done, `summary.json` (`metrics.aggregate`). Exit code 3 and a resume hint when stopped.

## Run files (`runs/<YYYYMMDDTHHMMSSZ>-<name>/`, git-ignored, written by the runner only)

- `manifest.json`: run id, created_at, stage, `limit`, `corpus_public` (from `SOURCES.md`, for the publish check), `metrics_version`, `grid_hash`, `measurement_hash`, the grid, split, question ids, shortlist, estimated calls, models, library versions, seed, and one session per start/resume (UTC start, git SHA, dirty flag, calls, status, code).
- `retrieval.jsonl`: per (config, question) — split, category, answerable, retrieved passages (`chunk_id`, `doc`, `start`, `end`, `score`), `retrieval` scores or `null`.
- `results.jsonl`: per (config, question) of the shortlist — retrieved passages, `context_chars`, `answer`, `citations`, `generation` (served model, tokens, latency, cached, error), `judges` (score, error, verdict, usage per judge), `scores` (faithfulness, coverage, correct_abstention, false_abstention), `errors` (metric → code).
- `summary.json`: hashes, stage, split, question ids, shortlist, `retrieval` (config → split → metric → mean, n) and `answers` (config → n, errors, error_rate, flagged, metrics with mean/n/errors/error_rate, by_category, operational). No dates.

## Resume

`--resume <run id>` refuses a changed grid, measurement or `METRICS_VERSION` (`run_mismatch`), skips finished units, drops a truncated last line, and appends a session to the manifest.
