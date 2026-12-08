# Ingestion and chunking

Decision record: `docs/adr/0001-normalisation-and-fixed-chunking.md`.

## Documents (`ragbench.ingest`)

`load_corpus(root)` reads every `.md`, `.txt`, `.html`/`.htm` file under `root` (recursively, UTF-8) into `Document(doc_id, text, source, metadata)`, sorted by `doc_id`. `doc_id` is the path relative to the root without its extension (`cdc`, `sub/x`); `source` keeps the extension; `metadata["format"]` is `md`, `txt` or `html`. `SOURCES.md` is the corpus manifest and is skipped; other extensions are ignored. `document_from_text(doc_id, raw, fmt, source)` is the one path from raw text to a `Document`, shared by `load_document` and the upload page (ADR 0014).

Normalisation (`normalize`), applied to every format: NFC, `\n` line ends, tabs and nbsp to spaces, no trailing spaces, at most one blank line, stripped. HTML first becomes its visible text (no `head`, `script`, `style`, `title`), one paragraph per block element, whitespace inside a paragraph collapsed.

## Chunks (`ragbench.chunking`)

`Chunk(doc_id, start, end, text)` with `doc.text[start:end] == text` (property-tested). `FixedChunker(size, overlap)`: at most `size` characters; ends after the strongest boundary in the back half of the window (paragraph, line, `. ? ! ; :` + space, space), else cut at `size`; the next chunk starts exactly `overlap` before the previous end. Requires `size > 0` and `0 <= overlap < size`. The structural chunker (one chunk per article) is v1.1.

## Corpus

`data/corpus/` holds the demo corpus; `data/corpus/SOURCES.md` lists each file's origin, collection date and licence, and declares `public: true|false`. The CDC (`cdc.txt`, ~83k characters) is the compiled text from planalto.gov.br, cleaned as described there.

## CLI

`ragbench ingest --dry-run [--corpus data/corpus] [--chunk-size N ...] [--overlap N ...]` prints the number of documents, characters and chunks per (size, overlap); defaults mirror the v1 grid (500, 1000 × 0, 200). Without `--dry-run` it exits 2: writing an index is `ragbench index` (Phase 2).
