"""Chunkers: split a document into chunks whose offsets are the truth.

Invariant (property-tested): `doc.text[chunk.start:chunk.end] == chunk.text`, and the
chunks of a document cover it whole, in order.
"""

from dataclasses import dataclass

from ragbench.ingest import Document

# Preferred break points, strongest first. A chunk ends right after the separator.
BOUNDARIES: tuple[tuple[str, ...], ...] = (
    ("\n\n",),
    ("\n",),
    (". ", "? ", "! ", "; ", ": "),
    (" ",),
)


@dataclass(frozen=True)
class Chunk:
    doc_id: str
    start: int
    end: int
    text: str

    @property
    def chunk_id(self) -> str:
        return f"{self.doc_id}:{self.start}:{self.end}"


class FixedChunker:
    """Chunks of at most `size` characters; consecutive chunks share exactly `overlap`.

    A chunk ends at the strongest boundary found in the back half of its window (and
    beyond the overlap, so every chunk advances); with no boundary, it is cut at `size`.
    """

    def __init__(self, size: int, overlap: int) -> None:
        if size <= 0 or overlap < 0 or overlap >= size:
            raise ValueError(f"invalid chunk settings: size={size} overlap={overlap}")
        self.size = size
        self.overlap = overlap

    def chunk(self, doc: Document) -> list[Chunk]:
        text = doc.text
        chunks: list[Chunk] = []
        start = 0
        while start < len(text):
            end = self._end(text, start)
            chunks.append(Chunk(doc.doc_id, start, end, text[start:end]))
            if end == len(text):
                break
            start = end - self.overlap
        return chunks

    def _end(self, text: str, start: int) -> int:
        hard_end = start + self.size
        if hard_end >= len(text):
            return len(text)
        low = start + max(self.overlap + 1, self.size // 2)
        for separators in BOUNDARIES:
            found = max(text.rfind(sep, low, hard_end) for sep in separators)
            if found >= 0:
                return found + len(next(s for s in separators if text.startswith(s, found)))
        return hard_end
