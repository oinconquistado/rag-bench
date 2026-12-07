"""`ragbench report runs/<id>`: a static site from a run's files only.

The report never imports the runner, the LLM client or the store: any run can be
re-rendered offline. Jinja2 autoescape is on for every template; corpus, question and
model strings are data.
"""

from pathlib import Path

from jinja2 import Environment, PackageLoader, StrictUndefined

from ragbench.errors import RagbenchError
from ragbench.metrics import METRICS_VERSION
from ragbench.report.model import build_view
from ragbench.runfiles import MANIFEST, RESULTS, SUMMARY, read_json, read_rows


def _environment() -> Environment:
    return Environment(
        loader=PackageLoader("ragbench.report", "templates"),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def build_report(run_dir: Path, out_dir: Path, agreement: Path | None = None) -> list[Path]:
    """`agreement`: the judge-vs-human measurement (`ragbench judge agreement`), shown only
    when it measured this run's judge model and judge prompts."""
    if not (run_dir / SUMMARY).exists():
        raise RagbenchError("run_incomplete", f"{run_dir} has no summary.json; resume it first")
    summary = read_json(run_dir / SUMMARY)
    if summary.get("metrics_version") != METRICS_VERSION:
        raise RagbenchError(
            "run_mismatch",
            f"{run_dir} was measured with METRICS_VERSION {summary.get('metrics_version')}; "
            f"this report renders version {METRICS_VERSION}",
        )
    view = build_view(
        read_json(run_dir / MANIFEST),
        summary,
        read_rows(run_dir / RESULTS),
        read_json(agreement) if agreement else None,
    )
    env = _environment()
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for template, name in (("index.html.j2", "index.html"), ("summary.md.j2", "summary.md")):
        target = out_dir / name
        target.write_text(env.get_template(template).render(**view), encoding="utf-8")
        written.append(target)
    chart, title = view["quality_chart"], "Qualidade por configuração, com IC 95%"
    if chart is None:
        chart, title = view["retrieval_chart"], "Recall@k por configuração, com IC 95%"
    target = out_dir / "quality.svg"  # the main chart on its own, for the README
    target.write_text(env.get_template("_bars.svg.j2").render(chart=chart, title=title),
                      encoding="utf-8")  # fmt: skip
    written.append(target)
    return written
