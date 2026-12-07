# Evaluation

Decision record: `docs/adr/0007-metrics-and-judges.md`.

## Retrieval metrics (`ragbench.metrics.retrieval`, pure)

`covers(Span, LocatedEvidence, threshold)`: same document and overlap ≥ `threshold` (default `DEFAULT_COVERAGE_THRESHOLD = 0.5`) of the evidence's characters. `retrieval_scores(ranked spans, evidence, k, threshold) -> RetrievalScores(recall, hit, mrr) | None`: Evidence Recall@k, Hit@k and MRR over the top-k; `None` for questions without evidence (unanswerable).

## Answer metrics (`ragbench.metrics.judge`)

`Judge(llm, JudgeConfig)` with `faithfulness(answer, hits)`, `coverage(answer, key_points)` and `abstained(answer)`, each returning `JudgeResult(score, error, verdict)`. Verdicts are Pydantic models (`FaithfulnessVerdict`, `CoverageVerdict`, `AbstentionVerdict`, strict booleans). Prompts: `prompts/judge_*.txt`; retries append `judge_retry.txt`. Invalid JSON: three attempts, then `error = "judge_invalid_json"` and `score = None`, counted in the denominator as its own column. `LLMError` propagates. `None` scores mean not applicable (no claims, abstention, unanswerable) when `error` is `None`.

`abstention_scores(answerable, abstained) -> (correct_abstention, false_abstention)`: the first only for unanswerable questions, the second only for answerable ones.

## The measurement version

`ragbench.metrics.METRICS_VERSION` names the measurement. `ragbench.version_check` (the T3 gate's `metrics-version` step) compares the working tree with the merge base of `development` (`GATE_BASE` to override): if a path in `MEASUREMENT_PATHS` changed, the version must differ from the base's and `README.md`'s measurement changelog must contain `METRICS_VERSION <new>`.

## Aggregation, quality and statistics

- `metrics.aggregate` (ADR 0008): means over scored rows, errors counted apart, `flagged` above 5% errors; operational metrics (tokens, generation cost, latency p50/p95, context size).
- `metrics.quality` (ADR 0009): per question, answerable → mean of faithfulness and coverage; unanswerable → correct abstention; any error → no quality. Config quality = mean over questions.
- `metrics.stats` (ADR 0009, pure, seeded): `bootstrap(values, seed)` → 95% percentile interval over 1000 resamples; `compare(a, b, seed)` → paired difference interval and `"venceu"` / `"empate técnico"`.
- `summary.json` `ranking`: configs by quality (recall@k for retrieval-only runs) with intervals, and the paired comparison of the first two.

## Judge reliability (`ragbench.labels`, `ragbench.metrics.agreement`, ADR 0010)

1. `ragbench run experiments/grid.yaml --split dev` (paid; states its cost first).
2. `ragbench judge sample runs/<id> --n 40 [--seed 42] [--out data/human_labels]` → `pending.csv` (blind binary items, `human` empty) and `sample.json` (judge labels, item hashes, judge model, judge prompt fingerprint). Refuses a `test` run and existing labels.
3. A human fills `human` with `sim` / `não` (blank = pending).
4. `ragbench judge agreement` → `agreement.json`: per kind (faithfulness claims, coverage key points, abstention) agreement and Cohen's kappa with 95% intervals resampling questions, n, questions, "sim" rates, disagreements.
5. `ragbench report runs/<id> [--agreement data/human_labels/agreement.json]` shows it when judge model and judge prompts match the run's manifest.
