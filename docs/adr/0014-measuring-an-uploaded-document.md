# ADR 0014 — Measuring an uploaded document

- Status: accepted. Verified with unit tests (fakes) and a local Uvicorn with the real e5 model (a 28 KB document, retrieval only, no model call); not yet with a real provider call
- Date: 2026-12-08
- Amends SPEC §2 (a hosted panel was out of scope for v1) and ADR 0012 (a second model route behind the token)

## Context

The owner asked for an interface where a user uploads a document, within a size limit, and measures the RAG on it, everything hosted ("tudo remoto"), with only the API keys left to the owner. A document the user brings has no golden set: nothing says which passage answers which question, so the benchmark's measurement cannot apply as is. The owner chose retrieval **and** generation with the judges over retrieval only or free questions without evidence.

The SPEC's rules still hold: a number needs its interval, errors are counted, the judge differs from the generator, every paid call is bounded and stated first, untrusted text is data, and a private corpus never reaches the report.

## Decision

1. **The user writes the reference.** Up to `RAGBENCH_UPLOAD_MAX_QUESTIONS` (default 5) questions, each with an evidence quote copied from the document, located exactly as the golden set's (`golden.locate_evidence`: once, whitespace-insensitive). An empty evidence means the document cannot answer: the bot should abstain. A quote not found once refuses the submission, naming the question, before anything is embedded.
2. **Retrieval on every configuration, free.** Stage 1 (`runner.stage1.run_retrieval`) runs on an in-memory store for the grid's configurations: Recall@k, Hit@k and MRR per configuration with 95% bootstrap intervals (`metrics.stats`, the grid's seed), and Recall@k per question. No model call.
3. **Generation and the judges on one chosen configuration, optional.** `runner.units.evaluate_unit` answers and judges abstention and faithfulness; coverage is not judged (the user gives no key points: `evaluate_unit` judges coverage only when a question has them). The quality score is `metrics.quality.question_quality`, so it is faithfulness for answerable questions and correct abstention for the rest. The page states the cost before the user sends (up to 3 first-attempt calls per question, the generator and judge models) and refuses with `budget_exceeded` when `3 × questions` exceeds the grid's `limits.max_calls`. A provider that stops answering ends generation with its code; questions already judged are kept.
4. **Hosted behind the token, stateless.** `GET /upload` (the form, open) and `POST /upload` (one multipart request, `RAGBENCH_API_TOKEN` required, cross-site refused). The document is `.md`, `.txt` or `.html` in UTF-8, at most `RAGBENCH_UPLOAD_MAX_BYTES` (default 50 000) bytes; a request whose declared length exceeds the limit plus 64 KB for the form is refused unread (`upload_too_large`). Its `doc_id` is fixed (`documento`), never the file's name. The work runs on the thread pool.
5. **Nothing is stored or published.** No run directory, no `rb_*` table, no report: the result exists only in the response, labelled "medição avulsa", not comparable with the benchmark (another document, questions nobody reviewed, no coverage judge). The page renders every document, question and model string as escaped text.
6. **Models are remote only.** The API starts without a model client when `LLM_API_KEY` is missing: pages show, retrieval works, generation answers `config_missing`.

## Consequences

- The numbers on the page have wide intervals: with five questions a configuration's interval often spans most of [0, 1]. The page says that a difference inside them is a technical tie.
- The two content-addressed caches keep derived data of an uploaded document on the API container's disk: the embedding cache stores vectors keyed by a hash (no text), and the response cache stores the model's answers, which may quote the document. Railway's container disk is ephemeral (lost at each deploy) and private to the service; recorded in `docs/security-backlog.md`.
- Each upload embeds the document once per index configuration on the API's CPU (four indexes: about 8 s for 28 KB locally, including loading the model). The token bounds who can spend it.
- `config.py`, `ingest.py` and `runner/` are measurement paths: `METRICS_VERSION` 9, with no number moving (golden answerable questions always carry key points, so coverage runs for every run row as before).
