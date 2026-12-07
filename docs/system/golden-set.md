# Golden set

Decision record: `docs/adr/0006-golden-set-schema.md`.

## File

`data/golden/cdc.yaml`: a YAML list of questions (`ragbench.golden.Question`). Fields: `id` (`qNNN`), `question`, `category` (`factual`, `multi_trecho`, `coloquial`, `nao_respondivel`, the vocabulary `golden.CATEGORIES`), `answerable`, `expected_answer`, `key_points` (used by the coverage judge), `evidence` (`doc`, `quote`), `split` (`dev` for tuning, `test` for published numbers), `reviewed`, `variant_of`. A `coloquial` question names its original in `variant_of`, stays in its split and inherits its answerability, answer, key points and evidence.

## Loading (`load_golden`)

Validates the schema and the consistency rules (unique ids; answerable ⇒ evidence + key points + expected answer; `nao_respondivel` ⇒ not answerable, no evidence; variants point to an existing question in the same split), resolves variants, and raises `GoldenSetError` naming the question. `evaluation_set(questions, split)` returns only reviewed questions of a split: that is what a run evaluates.

## Evidence (`locate_evidence`)

A quote must appear exactly once in its normalised document, whitespace-insensitive; the result is `LocatedEvidence(doc, start, end)`. Absent or repeated quotes raise `EvidenceNotFound`.

## Commands

- `ragbench golden validate [--golden data/golden/cdc.yaml] [--corpus data/corpus]`: loads, locates every quote, lists every problem and exits 1, or writes `data/golden/cdc.offsets.json` and prints the question and reviewed counts.
- `ragbench golden stats [--golden ...]`: counts and shares per category against the SPEC targets (40/20/25/15%), per split, and reviewed.

## Review

Agents draft questions with `reviewed: false` and never set it to `true` nor edit a reviewed question unasked. The human reviewer checks each question against the law text (is the expected answer right and complete, do the key points follow from the quotes, is a `nao_respondivel` question really absent from the corpus), then sets `reviewed: true`. Variants of a question keep its split. Tune prompts and thresholds on `dev` only; a `test` question used for tuning moves to `dev`.
