"""The `ragbench` command line: parse, call, print."""

from pathlib import Path
from typing import Annotated

import typer

from ragbench.chunking import FixedChunker
from ragbench.config import IndexConfig, Settings
from ragbench.embeddings import CachedEmbedder, Embedder, LocalE5, OpenAICompatEmbeddings
from ragbench.ingest import load_corpus
from ragbench.retrieval import build_index
from ragbench.store.base import VectorStore
from ragbench.store.pgvector import PgVectorStore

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


def base_embedder(settings: Settings) -> Embedder:
    if settings.embed_provider == "local":
        return LocalE5(settings.embed_model)
    if settings.llm_base_url is None or settings.llm_api_key is None:
        raise typer.BadParameter("EMBED_PROVIDER=openai needs LLM_BASE_URL and LLM_API_KEY")
    key = settings.llm_api_key.get_secret_value()
    return OpenAICompatEmbeddings(settings.llm_base_url, key, settings.embed_model)


def open_store(settings: Settings) -> VectorStore:
    return PgVectorStore(settings.database_url)


@app.command()
def index(
    chunk_size: Annotated[int, typer.Option(help="Chunk size in characters.")],
    overlap: Annotated[int, typer.Option(help="Overlap in characters.")],
    corpus: Annotated[Path, typer.Option(help="Corpus folder.")] = Path("data/corpus"),
    cache: Annotated[Path, typer.Option(help="Embedding cache.")] = Path(
        ".cache/embeddings.sqlite"
    ),
    reset: Annotated[bool, typer.Option("--reset", help="Drop this index first.")] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before --reset.")] = False,
) -> None:
    """Chunk, embed (cached) and store the corpus for one index configuration."""
    settings = Settings()
    config = IndexConfig(
        chunk_size=chunk_size, overlap=overlap, embedding_model=settings.embed_model
    )
    store = open_store(settings)
    if reset:
        if not yes:
            typer.confirm(f"Drop index {config.table_name}?", abort=True)
        store.drop(config)
    embedder = CachedEmbedder(base_embedder(settings), cache)
    report = build_index(load_corpus(corpus), config, embedder, store)
    typer.echo(f"index: {config.table_name}")
    typer.echo(f"chunks: {report.chunks}")
    typer.echo(f"newly embedded: {report.embedded}")
    typer.echo(f"added: {report.added}")
