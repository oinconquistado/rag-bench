# Retrieval and storage

Decision record: `docs/adr/0003-embeddings-and-vector-search.md`.

## Embeddings (`ragbench.embeddings`)

`Embedder` protocol: `model_id` and `embed(texts, kind)` with `kind` `query` or `passage`. `LocalE5` (default, `EMBED_MODEL=intfloat/multilingual-e5-small`) adds e5's prefixes and normalises; sentence-transformers is imported on first use, so unit tests never load it (they inject a fake model). `OpenAICompatEmbeddings` calls any OpenAI-compatible `/embeddings` with `LLM_BASE_URL`/`LLM_API_KEY` when `EMBED_PROVIDER=openai`. `CachedEmbedder` wraps either: SQLite at `.cache/embeddings.sqlite`, key (model, kind, sha256 of text), float64 vectors; `hits`, `misses` and `rows()` make cache behaviour observable.

## Stores (`ragbench.store`)

`VectorStore` protocol: `add(index, chunks, vectors) -> new rows`, `chunk_ids(index)` (empty when the index does not exist), `search(index, vector, top_k) -> [ScoredChunk]` (cosine, descending, ties by chunk id; `IndexMissing`, code `index_missing`, when the index was never built, in every store), `drop(index)`. `MemoryStore` is exact and in-process (unit tests, and the reference pgvector is checked against). `PgVectorStore` keeps one table per `IndexConfig` (`IndexConfig.table_name`: `rb_<chunker>_<size>_<overlap>_<model sha256[:12]>`) with columns `id, doc_id, start_offset, end_offset, text, embedding vector(dim)`, an HNSW cosine index and `hnsw.ef_search = 400`; it creates the `vector` extension if missing; a failed connection is `db_unreachable`.

## The database guard (`ragbench.store.guard`)

`check_database_url` runs before every connection. Only `postgresql://`/`postgres://` URLs are read (a keyword DSN or an empty URL is refused). Every host the driver could reach is checked: the URL's hosts (comma-separated multi-host too), `?host=`, `?hostaddr=`, and libpq's `PGHOST`/`PGHOSTADDR` when the URL names none. `localhost`, `127.0.0.1`, `::1`, `postgres` (CI service) and unix sockets pass; any other host only when `RAGBENCH_ALLOW_DB_HOST` names it exactly. `check_table_name` lets only `rb_*` names through, so `drop` can never touch another table. `tests/quality/test_db_and_sdk_imports.py` pins that `psycopg` is imported only in `store/pgvector.py`, which connects once, after the guard.

## Wiring (`ragbench.factory`)

`base_embedder(settings)`, `embedder(settings, cache)` (wrapped in the cache at `.cache/embeddings.sqlite`) and `open_store(settings)` build the configured parts for the CLI, the runner and the API. `Settings` ignores empty variables, so a copied `.env.example` loads the defaults.

## Indexing (`ragbench.retrieval.build_index`, `ragbench index`)

`build_index(docs, index, embedder, store)` refuses an index holding chunks the current corpus does not produce (`StaleIndex`, code `index_stale`: rebuild with `--reset`), then chunks every document, embeds all chunks through the cache, adds them to the store and reports `chunks`, `embedded` (cache misses) and `added`. `ragbench index --chunk-size N --overlap N [--corpus] [--cache] [--reset [--yes]]` does it against pgvector; `--reset` drops that index's table after confirmation. Indexing twice embeds nothing the second time.

## Retrieval (`ragbench.retrieval.retrieve`)

`retrieve(question, index, embedder, store, top_k)` embeds the question as a query (through the cache) and returns the store's top-k.

## Local database

`docker compose up -d` starts `pgvector/pgvector:pg17` on `127.0.0.1:5432` (user, password and database `ragbench`); `docker/initdb/001-vector.sql` creates the extension on a fresh volume. Integration tests (`uv run pytest -m integration`) need it running and download the e5 model on first use.
