"""`ragbench golden ...`: validate evidence and show the set's distribution."""

import json
from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from ragbench.golden import (
    CATEGORIES,
    SPLITS,
    TARGET_SHARE,
    GoldenSetError,
    load_golden,
    locate_evidence,
)
from ragbench.ingest import load_corpus

app = typer.Typer(no_args_is_help=True, help="Validate and inspect the golden set.")
GOLDEN = Path("data/golden/cdc.yaml")

GoldenOption = Annotated[Path, typer.Option(help="Golden set YAML.")]


@app.command()
def validate(
    golden: GoldenOption = GOLDEN,
    corpus: Annotated[Path, typer.Option(help="Corpus folder.")] = Path("data/corpus"),
) -> None:
    """Locate every evidence quote; write <name>.offsets.json; fail listing what is missing."""
    try:
        questions = load_golden(golden)
    except GoldenSetError as error:
        typer.echo(f"invalid golden set: {error}", err=True)
        raise typer.Exit(code=1) from None
    docs = {d.doc_id: d for d in load_corpus(corpus)}
    offsets: dict[str, list[dict[str, str | int]]] = {}
    problems: list[str] = []
    for q in questions:
        try:
            located = locate_evidence(q, docs)
        except GoldenSetError as error:
            problems.append(str(error))
            continue
        offsets[q.id] = [{"doc": e.doc, "start": e.start, "end": e.end} for e in located]
    if problems:
        typer.echo(f"{len(problems)} evidence problems:", err=True)
        for problem in problems:
            typer.echo(f"  {problem}", err=True)
        raise typer.Exit(code=1)
    target = golden.with_suffix(".offsets.json")
    target.write_text(json.dumps(offsets, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    reviewed = sum(q.reviewed for q in questions)
    typer.echo(f"ok: {len(questions)} questions, {reviewed} reviewed; offsets in {target}")


@app.command()
def stats(golden: GoldenOption = GOLDEN) -> None:
    """Counts per category (against the SPEC targets), per split and reviewed."""
    try:
        questions = load_golden(golden)
    except GoldenSetError as error:
        typer.echo(f"invalid golden set: {error}", err=True)
        raise typer.Exit(code=1) from None
    total = len(questions) or 1
    by_category = Counter(q.category for q in questions)
    typer.echo(f"questions: {len(questions)}")
    for category in CATEGORIES:
        count = by_category[category]
        typer.echo(
            f"  {category}: {count} ({count / total:.0%}, target {TARGET_SHARE[category]:.0%})"
        )
    by_split = Counter(q.split for q in questions)
    for split in SPLITS:
        typer.echo(f"  {split}: {by_split[split]}")
    typer.echo(f"reviewed: {sum(q.reviewed for q in questions)} of {len(questions)}")
