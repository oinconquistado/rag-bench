"""Fixed-size chunking: offsets are the truth of a chunk."""

import itertools

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ragbench.chunking import FixedChunker
from ragbench.ingest import Document

ALPHABET = st.sampled_from(list("abc de.\n;á"))


def doc(text: str) -> Document:
    return Document(doc_id="d", text=text, source="d.txt", metadata={})


@st.composite
def size_and_overlap(draw: st.DrawFn) -> tuple[int, int]:
    size = draw(st.integers(min_value=1, max_value=80))
    overlap = draw(st.integers(min_value=0, max_value=size - 1))
    return size, overlap


@given(text=st.text(ALPHABET, max_size=600), params=size_and_overlap())
def test_chunks_are_exact_slices_that_cover_the_document(
    text: str, params: tuple[int, int]
) -> None:
    size, overlap = params
    chunks = FixedChunker(size, overlap).chunk(doc(text))

    for chunk in chunks:
        assert chunk.doc_id == "d"
        assert text[chunk.start : chunk.end] == chunk.text
        assert 0 < len(chunk.text) <= size
    if not text:
        assert chunks == []
        return
    assert chunks[0].start == 0
    assert chunks[-1].end == len(text)
    for prev, nxt in itertools.pairwise(chunks):
        assert prev.start < nxt.start <= prev.end


@given(text=st.text(ALPHABET, min_size=1, max_size=600), params=size_and_overlap())
def test_overlap_is_respected(text: str, params: tuple[int, int]) -> None:
    size, overlap = params
    chunks = FixedChunker(size, overlap).chunk(doc(text))
    for prev, nxt in itertools.pairwise(chunks):
        assert prev.end - nxt.start == overlap


def test_a_chunk_ends_after_a_paragraph_break_first() -> None:
    text = "Primeira frase. Segunda frase.\n\nOutro parágrafo continua aqui"
    first = FixedChunker(40, 0).chunk(doc(text))[0]
    assert first.text == "Primeira frase. Segunda frase.\n\n"


def test_a_chunk_ends_after_a_sentence_when_there_is_no_paragraph() -> None:
    text = "Primeira frase curta. Segunda frase bem mais longa que segue"
    first = FixedChunker(40, 0).chunk(doc(text))[0]
    assert first.text == "Primeira frase curta. "


def test_a_chunk_ends_after_a_space_when_there_is_no_sentence() -> None:
    text = "palavra palavra palavra palavra palavra palavra"
    first = FixedChunker(20, 0).chunk(doc(text))[0]
    assert first.text == "palavra palavra "


def test_a_word_is_cut_only_when_the_window_has_no_boundary() -> None:
    text = "x" * 25
    chunks = FixedChunker(10, 0).chunk(doc(text))
    assert [c.text for c in chunks] == ["x" * 10, "x" * 10, "x" * 5]


@pytest.mark.parametrize(("size", "overlap"), [(0, 0), (-5, 0), (10, -1), (10, 10), (10, 11)])
def test_invalid_chunker_settings_are_refused(size: int, overlap: int) -> None:
    with pytest.raises(ValueError, match="chunk"):
        FixedChunker(size, overlap)
