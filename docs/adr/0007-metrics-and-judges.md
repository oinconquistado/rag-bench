# ADR 0007 — Retrieval metrics, LLM judges and METRICS_VERSION

- Status: accepted
- Date: 2026-12-07
- SPEC phase: 5

## Decision

1. **Coverage of evidence by a passage:** same document and `overlap / evidence length >= 0.5` (configurable). Evidence split across passages is covered only by a passage holding at least the threshold on its own; coverage is never summed across passages.
2. **Retrieval metrics** over the top-k: Evidence Recall@k (covered evidences / evidences), Hit@k (any covered), MRR (1 / rank of the first passage covering any evidence, 0 if none). Unanswerable questions get `None` (not applicable), never 0.
3. **Faithfulness:** the judge splits the answer into atomic claims and marks each supported by the retrieved passages; score = supported / claims. An answer with no claims, and the exact abstention sentence (not sent to the judge), get `None`.
4. **Coverage:** one verdict per key point, in order; a verdict with a different count is invalid. Score = covered / key points.
5. **Abstention:** the exact sentence `Não encontrei essa informação na base.` is an abstention without a call; any other answer goes to a boolean judge (refusing, not finding, or handing over to a human counts; a partial answer does not). Unanswerable questions score correct abstention 1/0; answerable questions that abstain count a false abstention, reported apart.
6. **Judges answer JSON** validated by Pydantic models with strict booleans; one surrounding Markdown code fence is tolerated. Invalid output is retried twice, each retry a new request carrying the previous output and a correction (so the response cache cannot replay the same failure); after three invalid outputs the result is `judge_invalid_json` with no score, kept in the denominator. Provider failures propagate to the runner.
7. **Judge defaults:** temperature 0, `json_mode` on (configurable, since not every provider documents it), `max_tokens` unset for reasoning models.
8. **`METRICS_VERSION = "1"`** (`ragbench.metrics`). The T3 gate's `metrics-version` step refuses a change to a measurement path (corpus, golden set, chunking, embeddings, retrieval, store, generation, prompts, metrics, config) unless the version changed and the README's measurement changelog names it.

## Consequences

- Prompt files for the judges are part of `prompts.fingerprint()`, hence of the measurement hash.
- The judges have not met a real provider yet; their first real calls (key-gated) may require a version bump if the prompts or `json_mode` must change.
