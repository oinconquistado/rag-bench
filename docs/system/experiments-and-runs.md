# Experiments and runs

`experiments/grid.yaml` expands into configurations grouped by `IndexConfig` (top-k never reindexes). The runner writes `runs/<timestamp>-<name>/` once: `manifest.json`, `results.jsonl`, `summary.json`. Runs are resumable, concurrency-bounded and refuse to start above `--max-calls` without confirmation. Status: not built yet (SPEC Phase 6).
