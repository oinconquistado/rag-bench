# ADR 0006 — The golden set schema and how evidence is located

- Status: accepted
- Date: 2026-12-07
- SPEC phase: 4

## Context

Every metric is computed against the golden set: retrieval metrics against its evidence offsets, answer metrics against its key points and answerability. Its rules decide what a number means.

## Decision

1. **Schema** (`ragbench.golden.Question`, unknown fields refused): `id` (`qNNN`), `question`, `category` (`factual`, `multi_trecho`, `coloquial`, `nao_respondivel`), `answerable`, `expected_answer`, `key_points`, `evidence` (`doc`, `quote`), `split` (`dev`, `test`), `reviewed` (default `false`), `variant_of`.
2. **Consistency, refused at load with the question id:** unique ids; an answerable question has evidence, key points and an expected answer; a `nao_respondivel` question is `answerable: false` with no evidence; a `coloquial` question names `variant_of`, which must exist and share its split.
3. **Variants inherit** `answerable`, `expected_answer`, `key_points` and `evidence` from their original unless they set their own; a variant states only how the question is asked.
4. **Evidence by text.** A quote is located in the normalised document (ADR 0001) with any whitespace run matching any other, and must occur **exactly once**; an absent or ambiguous quote fails `ragbench golden validate`, listing every problem. Validate writes `<name>.offsets.json` (question id → `[{doc, start, end}]`) as a reviewable record; the evaluation locates evidence with the same function, so there is one source of truth.
5. **Only `reviewed: true` questions are evaluated** (`evaluation_set(questions, split)`). Agents may draft; only a human sets `reviewed: true` (AGENTS.md rule 8).
6. **Target distribution** (SPEC §6): 40% factual, 20% multi_trecho, 25% coloquial, 15% nao_respondivel; about 30% in `dev`. `ragbench golden stats` shows the actual shares against these targets.

## Consequences

- A corpus change that moves or rewords a quoted passage fails validation instead of silently shifting offsets.
- Editing a reviewed question is a measurement change, logged in the measurement changelog by the user.
