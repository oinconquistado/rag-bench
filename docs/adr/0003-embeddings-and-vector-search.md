# ADR 0003 — Embeddings, their cache and vector search

- Status: accepted
- Date: 2026-12-07
- SPEC phase: 2

## Context

Which passage is retrieved depends on the embedding model, how its input is prepared, and how the store searches. All three belong to the measurement. The project also promises determinism: two runs from the same cache give byte-identical summaries.

## Decision

1. **Default model `intfloat/multilingual-e5-small`** (384 dims) on the local CPU through sentence-transformers, torch from the CPU wheel index (no CUDA stack). Inputs get e5's prefixes, `query: ` for questions and `passage: ` for chunks; vectors are L2-normalised. An OpenAI-compatible `/embeddings` endpoint is the alternative (`EMBED_PROVIDER=openai`), with no prefixes.
2. **Content-addressed cache** in SQLite, keyed by (model id, kind, sha256 of the text). Vectors are stored as float64, so a cached vector equals a fresh one bit for bit. Identical texts are embedded once.
3. **Search by cosine similarity**, score `1 - cosine distance`, ties broken by chunk id. pgvector uses one `rb_*` table per `IndexConfig` (chunker, size, overlap, a hash of the embedding model) with an HNSW index (`vector_cosine_ops`). HNSW is approximate, so each session sets `hnsw.ef_search = 400`, at least the size of every CDC index (the largest, size 500 / overlap 200, has 364 chunks); an integration test checks that pgvector's top-5 equals the exact in-memory top-5 on the CDC, for the smallest (1000/0) and the largest (500/200) index. A corpus with larger indexes must raise `ef_search` or accept the approximation in a new ADR.
4. **An index belongs to one version of the corpus.** The table name carries the chunking and the model, not the corpus. `build_index` refuses to add to an index holding chunk ids the current corpus does not produce (`index_stale`), and points to `--reset`; stale offsets would otherwise be retrieved and scored against a document that changed.
5. **The OpenAI SDK for embeddings lives in `ragbench.embeddings`**, with an explicit timeout and bounded retries from the SDK. AGENTS.md routes every *LLM* call through `LLMClient` (Phase 3); embedding calls are not LLM calls and stay confined to this module, enforced by `tests/quality/test_db_and_sdk_imports.py`.

## Consequences

- Changing the model, the prefixes, the normalisation or the search parameters is a T3 change.
- The first run downloads the model (~470 MB) into the Hugging Face cache; CI caches it.
