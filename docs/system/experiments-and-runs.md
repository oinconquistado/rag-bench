# Experiments and runs

`experiments/grid.yaml` expands into configurations grouped by `IndexConfig` (top-k never reindexes). The runner writes `runs/<timestamp>-<name>/` once: `manifest.json`, `results.jsonl`, `summary.json`. Runs are resumable, concurrency-bounded and refuse to start above `--max-calls` without confirmation. The grid runs in two stages (ADR 0002): retrieval-only over many configurations, then generation and judging for a shortlist chosen on `dev`. Status: not built yet (SPEC Phase 6).
