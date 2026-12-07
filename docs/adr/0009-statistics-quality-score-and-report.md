# ADR 0009 — Statistics, the quality score and the static report

- Status: accepted
- Date: 2026-12-07
- SPEC phase: 7

## Decision

1. **Bootstrap over questions** (`ragbench.metrics.stats`, pure): 1000 resamples with replacement, `random.Random(grid.seed)`, percentile 95% interval of the mean (the interval always contains the mean). Every mean in `summary.json` carries `low`, `high`, `n`.
2. **Paired comparison** of the first two configs: bootstrap of the per-question difference over the questions both scored. The verdict is `"venceu"` only when the interval excludes zero; otherwise `"empate técnico"`.
3. **Quality score** (`ragbench.metrics.quality`): per question, an answerable question scores the mean of its scored faithfulness and coverage, and **0 when the bot abstained** (a false abstention, whatever the coverage judge said: otherwise a bot that abstains on everything would score well); an unanswerable one scores its correct abstention. A config's quality is the mean over questions, so each question type weighs by its share of the set — the SPEC's "ponderada pela proporção de cada tipo". A question with any error has no quality and is counted apart (`quality.errors`), never as 0; two configs' means can therefore cover different questions, while their paired comparison uses only the questions both scored. The formula is printed in the report.
4. **Ranking** in `summary.json`: by quality when stage 2 ran, by recall@k on the evaluated split for retrieval-only runs; ties by config id.
5. **Run rows carry what the report needs**: each retrieval row has the question's located evidence and, per passage, `covers_evidence`; each result row has the question text, expected answer, key points and the passage text. The report never re-reads the corpus.
6. **Charts are inline SVG rendered by Jinja templates, no JavaScript** (the SPEC suggested Chart.js): the page opens from a local file with a CSP of `default-src 'none'`, nothing is fetched, and autoescape covers every label. Hover is the SVG `<title>`; every chart has a table beside it. `site/quality.svg` is the main chart alone, for the README.
7. **Divergences**: questions where the first two configs' quality differs by 0.5 or more, or either has an error; largest gap first (an error first of all), up to 15 with the number omitted, side by side with the question, the expected answer, answers and retrieved passages, the evidence highlighted by offsets. Shown only when stage 2 ran.
10. **Versions**: the report renders runs of the current `METRICS_VERSION` only and refuses others (`run_mismatch`).
8. **Pareto** quality × generation cost (US$ from `pricing`; generation tokens when no price is configured). The judge's cost is the ruler's, not the bot's.
9. **Boundary**: `ragbench.report` imports run-file helpers (`ragbench.runfiles`, moved out of the runner), pure metrics and the golden vocabulary only; a guard loads it in a subprocess and fails if the runner, LLM client, store, embeddings or generator come along.

## Consequences

- `METRICS_VERSION` 3: intervals, quality and ranking change `summary.json`.
- With about 70 questions, intervals are wide; the report says so and refuses to call a winner inside the noise.
