# ADR 0008 — The runner: two stages, resume, budget, errors and aggregation

- Status: accepted
- Date: 2026-12-07
- SPEC phase: 6
- Implements ADR 0002 decisions 2–3

## Decision

1. **Two stages.** Stage 1 builds each index once and retrieves once per question with the largest top-k (smaller k are prefixes), for the evaluated split and the shortlist split; no model is called and no LLM setting is needed (`--stage retrieval` stops here). The **shortlist** is the best `shortlist.size` configs by mean `shortlist.metric` on `shortlist.split` (default `dev`), ties by config id, recorded in the manifest and read back on resume. Without `shortlist`, every config goes to stage 2.
2. **Unit of work** = (config, question). Its row is appended to `results.jsonl` only when generation and every judge finished. **Content failures** (`judge_invalid_json`, `llm_truncated`, `llm_empty_answer`) are written into the row as codes. **Availability failures** (`llm_rate_limited`, `llm_timeout`, `llm_server_error`, `llm_connection`, `llm_auth`, `llm_bad_request`) leave the unit pending; `limits.breaker_failures` consecutive pending units stop the run cleanly (status `stopped`, the code in the manifest's session).
3. **Budget.** The runner estimates stage 2 at 4 calls per unit (generation and three judges, before JSON retries; an upper bound) and states it with the provider and models. `--max-calls` (default `limits.max_calls` = 60, the eval smoke's size) is a hard limit: above it the run is refused (`budget_exceeded`) before any call or file. `--stop-at-budget` instead runs the first `max_calls // 4` pending units and stops (`budget_reached`), resumable: the daily full run of ADR 0002.
4. **Resume** (`--resume <run id>`) recomputes the grid hash, the measurement hash and `METRICS_VERSION` and refuses any difference (`run_mismatch`); it evaluates the question ids recorded in the manifest, skips units already in `results.jsonl` and discards a line cut by a crash. With the response cache, a resumed run makes no call a continuous run would not, and its `summary.json` is byte-identical.
5. **Hashes.** The grid hash covers the whole grid file except `limits` (how calls are spent moves no number). The measurement hash covers `METRICS_VERSION`, every prompt file, the grid hash, the corpus text and the evaluated questions.
6. **Aggregation** (`ragbench.metrics.aggregate`, from rows sorted by (config, question)): a metric's mean is over rows where it was scored; failures are counted beside it (`errors`, `error_rate` = errors / (scored + errors)), never as 0; `None` without error is "not applicable" and counts nowhere. A config is `flagged` when more than 5% of its rows hold any error. Means per category, tokens, latency p50/p95 (nearest rank; a cached completion keeps its original latency), mean context size, and **cost of generation only** from `pricing` (the judge is the ruler's cost, not the bot's).
7. **Files.** `runs/<UTC timestamp>-<name>/`: `manifest.json` (run id, dates, git SHA and dirty flag per session, hashes, grid, models, library versions, seed, question ids, shortlist, estimated calls, sessions), `retrieval.jsonl`, `results.jsonl`, `summary.json` (no dates, so it is reproducible). Ranking and intervals arrive in Phase 7.
8. **Concurrency.** Retrieval runs in the main thread (the embedding cache is single-threaded); stage-2 units run in a thread pool of `limits.concurrency`, with `limits.requests_per_minute` pacing every call in `LLMClient`.

## Consequences

- `METRICS_VERSION` 2: the grid and aggregation rules are part of the measurement.
- A run's numbers depend only on its files: the report (Phase 7) reads them, never the runner.
