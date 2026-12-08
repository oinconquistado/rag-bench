"""Load a corpus folder into normalised documents.

Supported formats: .md and .txt (read as-is) and .html (visible text, one paragraph per
block element). SOURCES.md is the corpus manifest, not a document, and is skipped.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

FORMATS = {".md": "md", ".txt": "txt", ".html": "html", ".htm": "html"}
MANIFEST = "SOURCES.md"

_BLOCK_TAGS = {
    "p", "br", "div", "tr", "li", "ul", "ol", "table", "blockquote", "center",
    "h1", "h2", "h3", "h4", "h5", "h6",
}  # fmt: skip
_HIDDEN_TAGS = {"head", "script", "style", "title"}


@dataclass(frozen=True)
class Document:
    doc_id: str
    text: str
    source: str
    metadata: dict[str, str] = field(default_factory=dict)


def normalize(text: str) -> str:
    """NFC, `\\n` line ends, spaces for tabs and nbsp, no trailing spaces, <= 1 blank line."""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\t", " ").replace("\u00a0", " ")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._tag(tag, opening=True)

    def handle_endtag(self, tag: str) -> None:
        self._tag(tag, opening=False)

    def _tag(self, tag: str, *, opening: bool) -> None:
        if tag in _HIDDEN_TAGS:
            self._hidden += 1 if opening else -1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(re.sub(r"[ \t\r\n]+", " ", data))


def html_to_text(html: str) -> str:
    parser = _VisibleText()
    parser.feed(html)
    paragraphs = (p.strip(" ") for p in "".join(parser.parts).split("\n"))
    return "\n\n".join(p for p in paragraphs if p)


def document_from_text(doc_id: str, raw: str, fmt: str, source: str) -> Document:
    """A document from raw text in one of FORMATS' values (an uploaded file, a corpus file)."""
    text = html_to_text(raw) if fmt == "html" else raw
    return Document(doc_id=doc_id, text=normalize(text), source=source, metadata={"format": fmt})


def load_document(path: Path, root: Path) -> Document:
    relative = path.relative_to(root)
    return document_from_text(
        relative.with_suffix("").as_posix(),
        path.read_text(encoding="utf-8"),
        FORMATS[path.suffix.lower()],
        relative.as_posix(),
    )


def load_corpus(root: Path) -> list[Document]:
    paths = (
        p
        for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in FORMATS and p.name != MANIFEST
    )
    docs = [load_document(p, root) for p in paths]
    return sorted(docs, key=lambda d: d.doc_id)


def corpus_public(corpus: Path) -> bool:
    """`public: true` in the corpus's SOURCES.md; anything else (no file, no flag) is
    private, so a run of it is never published or pasted in a PR."""
    sources = corpus / MANIFEST
    if not sources.exists():
        return False
    return re.search(r"^public:\s*true\s*$", sources.read_text(encoding="utf-8"), re.M) is not None
