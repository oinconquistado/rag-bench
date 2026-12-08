# Reporting

Decision record: `docs/adr/0009-statistics-quality-score-and-report.md`.

`ragbench report runs/<id> [--out site] [--agreement data/human_labels/agreement.json]` (`ragbench.report.build_report`) reads `manifest.json`, `summary.json`, `results.jsonl` and, when present, the judge agreement (ADR 0010; shown only for the same judge model and judge prompts) and writes:

- `site/index.html`: static, no JavaScript, CSP `default-src 'none'`, opens from a local file. Sections: summary (winner or "empate técnico" with the paired interval; >5% error warning), quality per config with 95% error bars and a metrics table, retrieval recall@k per config, Pareto quality × generation cost, quality per category, divergences between the first two (answers, passages, evidence highlighted), judge reliability, manifest.
- `site/summary.md`: the short version for PR comments and the README (headline, metrics table with intervals, METRICS_VERSION, commit).
- `site/quality.svg`: the main chart alone (quality, or recall@k for a retrieval-only run).

A run without `summary.json` is refused (`run_incomplete`); a run of another `METRICS_VERSION` too (`run_mismatch`).

## Code

- `report/model.py`: the view model, pure; formatting in PT-BR (decimal comma, intervals as `0,62 [0,50; 0,88]`); `segments()` splits a passage into evidence / non-evidence runs by offsets.
- `report/charts.py`: SVG geometry (bars on 0..1 with error bars; Pareto scatter with its front).
- `report/templates/`: `index.html.j2`, `summary.md.j2`, `_bars.svg.j2`, `_pareto.svg.j2`. Autoescape is on and `StrictUndefined`; no `|safe`/`Markup` (`tests/quality/test_html_sinks.py`).
- Boundary: never imports the runner, LLM client, store, embeddings or generator (`tests/quality/test_report_boundary.py`).

Template tests carry the `report` pytest marker, which the T1 gate selects.

## Publishing and the PR comparison (ADR 0011)

- `ragbench report runs/<id> --for-pages` refuses (`not_publishable`, with every reason) unless the run is complete, at the current `METRICS_VERSION`, stage full, on the whole `test` split (no `--limit`, no `questions` list), of a corpus marked `public: true` (`report/publish.py`).
- `ragbench compare runs/<pr> [--base runs/<main>] [--out comment.md]` (`report/compare.py`): paired comparison per config and metric when both runs have the same `METRICS_VERSION` and measurement hash; side-by-side tables marked "não comparáveis" otherwise; "sem base" without a base; no numbers for a private corpus.
