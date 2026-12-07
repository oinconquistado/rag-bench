"""Loading a corpus into normalised documents."""

from pathlib import Path

from ragbench.ingest import load_corpus, normalize


def write(root: Path, name: str, text: str, encoding: str = "utf-8") -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode(encoding))


def test_a_corpus_of_mixed_formats_is_loaded(tmp_path: Path) -> None:
    write(tmp_path, "b.txt", "texto simples")
    write(tmp_path, "a.md", "# Título\n\ncorpo")
    write(tmp_path, "sub/c.html", "<html><body><p>página</p></body></html>")
    write(tmp_path, "SOURCES.md", "public: true")
    write(tmp_path, "image.png", "not text")

    docs = load_corpus(tmp_path)

    assert [d.doc_id for d in docs] == ["a", "b", "sub/c"]
    assert [d.source for d in docs] == ["a.md", "b.txt", "sub/c.html"]
    assert [d.metadata["format"] for d in docs] == ["md", "txt", "html"]
    assert docs[1].text == "texto simples"


def test_text_is_normalised_the_same_way_for_every_format() -> None:
    raw = "Cafe\u0301 \u00a0com\tleite  \r\nlinha 2\r\n\r\n\r\n\r\nparágrafo\n\n"
    assert normalize(raw) == "Café  com leite\nlinha 2\n\nparágrafo"


def test_normalisation_is_idempotent() -> None:
    once = normalize("a \r\n\r\n\r\nb\u00a0c ")
    assert normalize(once) == once


def test_an_html_page_becomes_plain_paragraphs(tmp_path: Path) -> None:
    write(
        tmp_path,
        "lei.html",
        "<html><head><title>T</title><style>p{}</style></head><body>"
        "<script>alert(1)</script>"
        "<p>Art. 1&ordm; O presente\n   código estabelece</p>"
        "<p>Art. 2&ordm;&nbsp;Consumidor<br>é toda pessoa</p>"
        "</body></html>",
    )
    (doc,) = load_corpus(tmp_path)
    assert doc.text == "Art. 1º O presente código estabelece\n\nArt. 2º Consumidor\n\né toda pessoa"


def test_an_empty_corpus_loads_nothing(tmp_path: Path) -> None:
    assert load_corpus(tmp_path) == []
