# Evaluation

Decision record: `docs/adr/0007-metrics-and-judges.md`.

## Retrieval metrics (`ragbench.metrics.retrieval`, pure)

`covers(Span, LocatedEvidence, threshold)`: same document and overlap ≥ `threshold` (default `DEFAULT_COVERAGE_THRESHOLD = 0.5`) of the evidence's characters. `retrieval_scores(ranked spans, evidence, k, threshold) -> RetrievalScores(recall, hit, mrr) | None`: Evidence Recall@k, Hit@k and MRR over the top-k; `None` for questions without evidence (unanswerable).

## Answer metrics (`ragbench.metrics.judge`)

`Judge(llm, JudgeConfig)` with `faithfulness(answer, hits)`, `coverage(answer, key_points)` and `abstained(answer)`, each returning `JudgeResult(score, error, verdict)`. Verdicts are Pydantic models (`FaithfulnessVerdict`, `CoverageVerdict`, `AbstentionVerdict`, strict booleans). Prompts: `prompts/judge_*.txt`; retries append `judge_retry.txt`. Invalid JSON: three attempts, then `error = "judge_invalid_json"` and `score = None`, counted in the denominator as its own column. `LLMError` propagates. `None` scores mean not applicable (no claims, abstention, unanswerable) when `error` is `None`.

`abstention_scores(answerable, abstained) -> (correct_abstention, false_abstention)`: the first only for unanswerable questions, the second only for answerable ones.

## The measurement version

`ragbench.metrics.METRICS_VERSION` names the measurement. `ragbench.version_check` (the T3 gate's `metrics-version` step) compares the working tree with the merge base of `development` (`GATE_BASE` to override): if a path in `MEASUREMENT_PATHS` changed, the version must differ from the base's and `README.md`'s measurement changelog must contain `METRICS_VERSION <new>`.

## Still to come

Operational metrics (tokens, cost, latency p50/p95, context size), the quality score and bootstrap intervals: SPEC Phases 6–7.
