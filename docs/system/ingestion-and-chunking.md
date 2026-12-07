# Ingestion and chunking

Loads `.md`, `.txt` and `.html` files from a corpus directory into `Document(doc_id, text, source, metadata)` with normalised text, then splits them into `Chunk(doc_id, start, end, text)`. Offsets are the truth of a chunk: `doc.text[start:end] == chunk.text` for every chunker, pinned by a property test. Chunkers: `fixed(size, overlap)` in characters (v1), `structural` (one chunk per article, v1.1). Status: not built yet (SPEC Phase 1).
