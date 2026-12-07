"""The `ragbench` command line: parse, call, print."""

from pathlib import Path
from typing import Annotated, NoReturn

import typer

from ragbench import factory, golden_cli
from ragbench.chunking import FixedChunker
from ragbench.config import GeneratorConfig, IndexConfig, Settings
from ragbench.errors import RagbenchError
from ragbench.generate import generate
from ragbench.ingest import load_corpus
from ragbench.retrieval import build_index, retrieve

app = typer.Typer(
    no_args_is_help=True, help="rag-bench: a ruler for RAG.", pretty_exceptions_show_locals=False
)

app.add_typer(golden_cli.app, name="golden")


def fail(error: RagbenchError) -> NoReturn:
    """Print our own message (code first) and exit 1: never a traceback or provider text."""
    typer.echo(str(error), err=True)
    raise typer.Exit(code=1) from None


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


@app.command()
def index(
    chunk_size: Annotated[int, typer.Option(help="Chunk size in characters.")],
    overlap: Annotated[int, typer.Option(help="Overlap in characters.")],
    corpus: Annotated[Path, typer.Option(help="Corpus folder.")] = Path("data/corpus"),
    cache: Annotated[Path, typer.Option(help="Embedding cache.")] = factory.EMBEDDING_CACHE,
    reset: Annotated[bool, typer.Option("--reset", help="Drop this index first.")] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before --reset.")] = False,
) -> None:
    """Chunk, embed (cached) and store the corpus for one index configuration."""
    settings = Settings()
    config = IndexConfig(
        chunk_size=chunk_size, overlap=overlap, embedding_model=settings.embed_model
    )
    try:
        store = factory.open_store(settings)
        if reset:
            if not yes:
                typer.confirm(f"Drop index {config.table_name}?", abort=True)
            store.drop(config)
        report = build_index(load_corpus(corpus), config, factory.embedder(settings, cache), store)
    except RagbenchError as error:
        fail(error)
    typer.echo(f"index: {config.table_name}")
    typer.echo(f"chunks: {report.chunks}")
    typer.echo(f"newly embedded: {report.embedded}")
    typer.echo(f"added: {report.added}")


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="The question, in Portuguese.")],
    chunk_size: Annotated[int, typer.Option(help="Chunk size of the index.")] = 1000,
    overlap: Annotated[int, typer.Option(help="Overlap of the index.")] = 0,
    top_k: Annotated[int, typer.Option(help="Passages to retrieve.")] = 5,
    cache: Annotated[Path, typer.Option(help="Embedding cache.")] = factory.EMBEDDING_CACHE,
) -> None:
    """Answer one question from an index and show the passages it used."""
    settings = Settings()
    config = IndexConfig(
        chunk_size=chunk_size, overlap=overlap, embedding_model=settings.embed_model
    )
    try:
        llm = factory.llm_client(settings)
        assert settings.gen_model is not None  # checked by llm_client
        store = factory.open_store(settings)
        hits = retrieve(question, config, factory.embedder(settings, cache), store, top_k)
        answer = generate(question, hits, llm, GeneratorConfig(model=settings.gen_model))
    except RagbenchError as error:
        fail(error)
    typer.echo(answer.text)
    typer.echo("")
    for n, hit in enumerate(hits, start=1):
        chunk = hit.chunk
        typer.echo(f"[{n}] {chunk.doc_id} {chunk.start}-{chunk.end} score={hit.score:.3f}")
        typer.echo(f"    {chunk.text.strip()}")
