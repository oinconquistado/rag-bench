# ADR 0010 — Validating the judge against human labels

- Status: accepted
- Date: 2026-12-07
- SPEC phase: 8 (§11)

## Decision

1. **Dev only.** `ragbench judge sample` refuses a run evaluated on `test` (`sample_test_split`): judge prompts are tuned on `dev`, and reading the judge's disagreements on `test` questions would be a leak. `ragbench run --split dev` evaluates `dev` (the split is part of the grid hash, so a resume repeats it). That run is a separate paid run (about 21 questions × shortlist × 4 calls).
2. **Blind, binary items.** The sample draws `--n` answers (seeded) from rows without errors, after collapsing configs that gave the same answer to the same question. Each answer becomes binary items: every claim the faithfulness judge extracted (supported?), every key point (covered?), and the abstention decision (refusal?), except when the exact abstention sentence decided it with no judge. `pending.csv` holds the question, passages, answer, item and an empty `human` column (`sim` / `não`); the judge's labels live only in `sample.json`.
3. **Spreadsheet-safe.** The CSV is written with a UTF-8 BOM (Excel) and read with or without one, `,` or `;`, extra columns ignored, a missing column refused. Cells that a spreadsheet would run as a formula (`=`, `+`, `-`, `@`, tab, CR) are prefixed with `'` and restored on read. Each item carries an id and a sha256 of its text in `sample.json`; `judge agreement` refuses unknown, missing, repeated or edited items (`labels_invalid`), naming the item id. Sampling never overwrites labels without `--force` (`labels_exist`).
4. **Agreement per kind, never pooled.** For each kind: percent agreement and Cohen's kappa ((po − pe)/(1 − pe); undefined when both raters used one class), each with a 95% bootstrap interval that **resamples questions, not items** (items of one question are not independent), plus n, the number of questions and the "sim" rate of judge and human (abstention is mostly "não", so its kappa is unstable). Written to `data/human_labels/agreement.json` with the disagreements — only when at least one item is labelled: no labels is not a measurement. Answers with no judged item (an exact abstention on an unanswerable question) are not sampled.
5. **The report shows it only for the same judge.** The manifest records `judge_prompts` (sha256 of the `judge_*` prompt files); the report shows `agreement.json` only when its judge model and judge prompts match the run's, and warns otherwise.
6. **Labels are human territory**, like the golden set: an agent never fills the `human` column. A private corpus's sample stays out of version control.

## Consequences

- `METRICS_VERSION` 4 (the manifest gains `judge_prompts`; a new reliability measurement).
- Faithfulness labels cover the claims the judge extracted, not the ones it missed.
- Tuning judge prompts on the labelled disagreements makes that sample's agreement optimistic: re-measure on a fresh seed afterwards.
