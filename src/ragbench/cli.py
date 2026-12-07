"""The `ragbench` command line: parse, call, print."""

from pathlib import Path
from typing import Annotated

import typer

from ragbench.chunking import FixedChunker
from ragbench.ingest import load_corpus

app = typer.Typer(no_args_is_help=True, help="rag-bench: a ruler for RAG.")


@app.callback()
def main() -> None:
    """rag-bench: a ruler for RAG."""


@app.command()
def ingest(
    corpus: Annotated[Path, typer.Option(help="Corpus folder.")] = Path("data/corpus"),
    chunk_size: Annotated[list[int], typer.Option(help="Chunk size in characters.")] = [500, 1000],  # noqa: B006
    overlap: Annotated[list[int], typer.Option(help="Overlap in characters.")] = [0, 200],  # noqa: B006
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Only report statistics.")] = False,
) -> None:
    """Load the corpus and report documents and chunks per (size, overlap)."""
    if not dry_run:
        typer.echo("ingest only reports (--dry-run); `ragbench index` writes an index.")
        raise typer.Exit(code=2)
    docs = load_corpus(corpus)
    typer.echo(f"documents: {len(docs)}")
    typer.echo(f"characters: {sum(len(d.text) for d in docs)}")
    for size in chunk_size:
        for ov in overlap:
            chunker = FixedChunker(size, ov)
            count = sum(len(chunker.chunk(d)) for d in docs)
            typer.echo(f"size={size} overlap={ov}: {count} chunks")
