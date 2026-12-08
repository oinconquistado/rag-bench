# ADR 0001 — Text normalisation and the fixed-size chunker

- Status: accepted
- Date: 2026-12-07
- SPEC phase: 1

## Context

Every retrieval metric is computed from character offsets: an evidence quote is located in the document text and a retrieved chunk covers it by overlap of `[start, end)`. The text the offsets refer to, and how chunks are cut, therefore belong to the measurement.

## Decision

1. **One normalisation for every format** (`ragbench.ingest.normalize`): Unicode NFC, `\n` line ends, tabs and non-breaking spaces become spaces, trailing spaces removed, at most one blank line in a row, the whole text stripped. HTML is first reduced to its visible text, one paragraph per block element, with whitespace inside a paragraph collapsed. Quotes in the golden set are located in this normalised text.
2. **`FixedChunker(size, overlap)` in characters.** A chunk ends right after the strongest boundary found in the back half of its window: paragraph break, line break, sentence or clause punctuation (`. ? ! ; :` followed by a space), a space; with none, it is cut at `size`. The window starts past the overlap so every chunk advances. The next chunk starts exactly `overlap` characters before the previous one ends, even mid-word: overlap is exact, not snapped.
3. **Validity:** `size > 0` and `0 <= overlap < size`.
4. **Offsets are the truth:** `doc.text[start:end] == chunk.text`, the chunks cover the document whole and in order; pinned by a `hypothesis` property test.

## Consequences

- Chunks vary between `size/2` and `size` characters (CDC, size 500: median 446), so "chunk size" in the report means the upper bound.
- Changing the normalisation or the boundary rules moves offsets, so it is a T3 change: it needs a new ADR and a `METRICS_VERSION` bump once that exists (Phase 5/6).
- The structural chunker (one chunk per article) is v1.1 and gets its own ADR.
