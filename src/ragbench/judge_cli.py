"""`ragbench judge ...`: sample judged items for human labels, then measure agreement."""

from pathlib import Path
from typing import Annotated, NoReturn

import typer

from ragbench.errors import RagbenchError
from ragbench.labels import measure_agreement, sample_items

app = typer.Typer(no_args_is_help=True, help="Check the LLM judge against human labels.")
LABELS = Path("data/human_labels")
LabelsOption = Annotated[Path, typer.Option(help="Folder of pending.csv and sample.json.")]
SeedOption = Annotated[int, typer.Option(help="Sampling and bootstrap seed.")]


def _fail(error: RagbenchError) -> NoReturn:
    typer.echo(str(error), err=True)
    raise typer.Exit(code=1) from None


@app.command()
def sample(
    run_dir: Annotated[Path, typer.Argument(help="A completed run on the dev split.")],
    n: Annotated[int, typer.Option(help="Answers to sample.")] = 40,
    out: LabelsOption = LABELS,
    seed: SeedOption = 42,
    force: Annotated[bool, typer.Option("--force", help="Replace existing labels.")] = False,
) -> None:
    """Export judged items, blind, to pending.csv: fill the `human` column with sim or não."""
    try:
        count = sample_items(run_dir, out, n, seed, force)
    except RagbenchError as error:
        _fail(error)
    typer.echo(f"wrote {count} items to {out / 'pending.csv'}; label the `human` column")


@app.command(name="agreement")
def agreement_command(out: LabelsOption = LABELS, seed: SeedOption = 42) -> None:
    """Agreement and Cohen's kappa between the judge and the human labels, per kind."""
    try:
        result = measure_agreement(out, seed)
    except RagbenchError as error:
        _fail(error)
    typer.echo(f"labelled: {result['labelled']}, pending: {result['pending']}")
    for kind, block in result["kinds"].items():
        agree, kappa = block["agreement"], block["kappa"]
        typer.echo(
            f"{kind}: agreement {agree['mean']:.2f} [{agree['low']}, {agree['high']}], "
            f"kappa {kappa['mean']} [{kappa['low']}, {kappa['high']}], n={block['n']}, "
            f"judge yes {block['judge_yes']:.2f}, human yes {block['human_yes']:.2f}"
        )
    for d in result["disagreements"]:
        typer.echo(f"  {d['item_id']}: judge {d['judge']}, human {d['human']}")
