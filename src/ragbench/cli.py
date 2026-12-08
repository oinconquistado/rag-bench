"""The `ragbench` command line: parse, call, print."""

from pathlib import Path
from typing import Annotated, NoReturn

import typer

from ragbench import factory, golden_cli, judge_cli
from ragbench.chunking import FixedChunker
from ragbench.config import GeneratorConfig, IndexConfig, Settings, Split, load_grid
from ragbench.errors import RagbenchError
from ragbench.generate import generate
from ragbench.ingest import load_corpus
from ragbench.jobs import publish_run
from ragbench.report import build_report
from ragbench.report.compare import compare_runs
from ragbench.report.publish import check_publishable
from ragbench.retrieval import build_index, retrieve
from ragbench.runner import (
    RunDeps,
    RunOptions,
    Stage,
    latest_resumable,
    resume_run,
    start_run,
)

app = typer.Typer(
    no_args_is_help=True, help="rag-bench: a ruler for RAG.", pretty_exceptions_show_locals=False
)

app.add_typer(golden_cli.app, name="golden")
app.add_typer(judge_cli.app, name="judge")


AGREEMENT = Path("data/human_labels/agreement.json")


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


@app.command(name="index-grid")
def index_grid(
    grid_file: Annotated[Path, typer.Argument(help="Grid YAML, e.g. experiments/grid.yaml.")],
) -> None:
    """Build every index the grid uses (idempotent: only missing chunks are added)."""
    settings = Settings()
    try:
        grid = load_grid(grid_file)
        embedder, store = (
            factory.embedder(settings, spec=grid.embedding),
            factory.open_store(settings),
        )
        docs = load_corpus(grid.corpus)
        for config in sorted({c.index for c in grid.run_configs()}, key=lambda i: i.table_name):
            report = build_index(docs, config, embedder, store)
            typer.echo(f"index: {config.table_name} chunks: {report.chunks} added: {report.added}")
    except RagbenchError as error:
        fail(error)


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
        if not settings.gen_model:
            raise factory.MissingSetting("set GEN_MODEL to answer questions")
        llm = factory.llm_client(settings)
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


@app.command()
def run(
    grid_file: Annotated[Path, typer.Argument(help="Grid YAML, e.g. experiments/grid.yaml.")],
    stage: Annotated[Stage, typer.Option(help="retrieval: stage 1 only, no model.")] = "full",
    limit: Annotated[int | None, typer.Option(help="Evaluate only the first N questions.")] = None,
    split: Annotated[
        Split | None, typer.Option(help="Evaluate this split (default: grid).")
    ] = None,
    resume: Annotated[str | None, typer.Option(help="Run id to continue.")] = None,
    max_calls: Annotated[int | None, typer.Option(help="Call budget (default: grid).")] = None,
    stop_at_budget: Annotated[
        bool, typer.Option("--stop-at-budget", help="Spend up to the budget, then stop.")
    ] = False,
    runs_dir: Annotated[Path, typer.Option(help="Where runs are written.")] = Path("runs"),
    continue_latest: Annotated[
        bool, typer.Option("--continue", help="Resume the newest matching stopped run, if any.")
    ] = False,
) -> Path:
    """Run the grid: retrieval for every config, then generation and judging (resumable)."""
    settings = Settings()
    try:
        grid = load_grid(grid_file)
        if split:  # part of the grid, hence of its hash: a resume must repeat it
            grid = grid.model_copy(update={"split": split})
        deps = RunDeps(
            embedder=factory.embedder(settings, spec=grid.embedding),
            store=factory.open_store(settings),
            llm=factory.llm_client(settings, limits=grid.limits) if stage == "full" else None,
            provider=settings.llm_base_url or "none",
        )
        options = RunOptions(stage, limit, max_calls, stop_at_budget)
        target = runs_dir / resume if resume else None
        if continue_latest and target is None:
            target = latest_resumable(runs_dir, grid)
        if target is not None:
            outcome = resume_run(target, grid, deps, options)
            typer.echo(f"continued: {outcome.run_dir.name}")
        else:
            outcome = start_run(grid, deps, runs_dir, options)
            typer.echo(f"started: {outcome.run_dir.name}")
    except RagbenchError as error:
        fail(error)
    typer.echo(f"run: {outcome.run_dir.name}")
    typer.echo(f"status: {outcome.status}" + (f" ({outcome.code})" if outcome.code else ""))
    typer.echo(f"units: {outcome.units_done}/{outcome.units_total}, calls: {outcome.calls}")
    if outcome.status == "stopped":
        again = f" --split {split}" if split else ""
        typer.echo(f"resume with: ragbench run {grid_file}{again} --resume {outcome.run_dir.name}")
        # 3: the budget was spent as planned (a daily job succeeds); 4: the provider failed
        raise typer.Exit(code=3 if outcome.code == "budget_reached" else 4)
    return outcome.run_dir


@app.command(name="eval-job")
def eval_job(
    grid_file: Annotated[Path, typer.Argument(help="Grid YAML.")] = Path("experiments/grid.yaml"),
    runs_dir: Annotated[Path, typer.Option(help="Where runs are written.")] = Path("runs"),
) -> None:
    """The scheduled evaluation (Railway, ADR 0013): off until RAGBENCH_EVAL_MAX_CALLS is set."""
    settings = Settings()
    if settings.ragbench_eval_max_calls is None:
        typer.echo("eval: off (RAGBENCH_EVAL_MAX_CALLS is not set)")
        return
    index_grid(grid_file)
    try:
        run_dir = run(
            grid_file, max_calls=settings.ragbench_eval_max_calls, stop_at_budget=True,
            runs_dir=runs_dir, continue_latest=True,
        )  # fmt: skip
    except typer.Exit as stop:
        if stop.exit_code == 3:
            return  # this run's budget is spent: the next run continues the same run
        raise
    if settings.ragbench_publish != "on":
        typer.echo("publish: off (RAGBENCH_PUBLISH is not on)")
        return
    agreement = AGREEMENT if AGREEMENT.exists() else None
    problems = publish_run(run_dir, factory.open_site_store(settings), agreement)
    typer.echo(
        f"not published: {'; '.join(problems)}" if problems else f"published: {run_dir.name}"
    )


@app.command()
def report(
    run_dir: Annotated[Path, typer.Argument(help="A completed run, e.g. runs/<id>.")],
    out: Annotated[Path, typer.Option(help="Where the site is written.")] = Path("site"),
    agreement: Annotated[
        Path, typer.Option(help="Judge agreement (ragbench judge agreement), if measured.")
    ] = AGREEMENT,
    for_pages: Annotated[
        bool, typer.Option("--for-pages", help="Refuse unless the run may be published.")
    ] = False,
) -> None:
    """Build the static report (index.html, summary.md, quality.svg) from a run's files."""
    try:
        if for_pages:
            check_publishable(run_dir)
        written = build_report(run_dir, out, agreement if agreement.exists() else None)
    except RagbenchError as error:
        fail(error)
    for path in written:
        typer.echo(f"wrote {path}")


@app.command(name="compare")
def compare_command(
    head: Annotated[Path, typer.Argument(help="The PR's run.")],
    base: Annotated[Path | None, typer.Option(help="main's run, if there is one.")] = None,
    out: Annotated[Path | None, typer.Option(help="Write the markdown here.")] = None,
) -> None:
    """The eval smoke's PR comment: head against base, compared only when comparable."""
    text = compare_runs(base, head)
    if out:
        out.write_text(text, encoding="utf-8")
    typer.echo(text)
