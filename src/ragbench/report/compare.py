"""The eval smoke's PR comment: the PR's run against `main`'s, from run files only.

Two runs are compared (paired bootstrap per metric, "empate técnico" when the interval
includes zero) only when they measure the same thing: same METRICS_VERSION and
measurement hash. Otherwise both tables are shown side by side, marked not comparable.
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ragbench.metrics.quality import question_quality
from ragbench.metrics.stats import compare
from ragbench.report.charts import fmt
from ragbench.report.model import METRIC_LABELS, interval_text
from ragbench.runfiles import MANIFEST, RESULTS, SUMMARY, read_json, read_rows

Run = tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]


def _load(run_dir: Path | None) -> Run | None:
    if run_dir is None or not (run_dir / SUMMARY).exists():
        return None
    return read_json(run_dir / MANIFEST), read_json(run_dir / SUMMARY), read_rows(run_dir / RESULTS)


def _values(rows: Sequence[Mapping[str, Any]], config: str, metric: str) -> dict[str, float]:
    values = {}
    for row in rows:
        if row["config_id"] != config:
            continue
        value = question_quality(row) if metric == "quality" else row["scores"].get(metric)
        if value is not None and not (metric != "quality" and row["errors"].get(metric)):
            values[row["question_id"]] = float(value)
    return values


def _table(summary: Mapping[str, Any]) -> list[str]:
    lines = ["| Configuração | Métrica | Valor (IC 95%) |", "|---|---|---|"]
    for config, answers in summary.get("answers", {}).items():  # an older run may lack some
        for metric, label in METRIC_LABELS.items():
            block = answers.get("metrics", {}).get(metric)
            lines.append(f"| `{config}` | {label} | {interval_text(block)} |")
    return lines


def _paired(base: Run, head: Run) -> list[str]:
    seed = head[0]["seed"]
    lines = [
        "| Configuração | Métrica | main | PR | PR \u2212 main (IC 95%) |",
        "|---|---|---|---|---|",
    ]
    for config in sorted(set(head[1]["answers"]) & set(base[1]["answers"])):
        for metric, label in METRIC_LABELS.items():
            result = compare(_values(head[2], config, metric), _values(base[2], config, metric),
                             seed)  # fmt: skip
            old = interval_text(base[1]["answers"][config]["metrics"][metric])
            new = interval_text(head[1]["answers"][config]["metrics"][metric])
            diff = (f"{fmt(result.mean)} [{fmt(result.low)}; {fmt(result.high)}] "
                    f"{result.verdict}" if result.n else "—")  # fmt: skip
            lines.append(f"| `{config}` | {label} | {old} | {new} | {diff} |")
    return lines


def compare_runs(base_dir: Path | None, head_dir: Path) -> str:
    head = _load(head_dir)
    if head is None:
        return "## rag-bench · eval smoke\n\nA execução do PR não terminou: sem números.\n"
    if head[0].get("corpus_public") is not True:
        return "## rag-bench · eval smoke\n\nCorpus privado: os números não são comentados.\n"
    manifest = head[0]
    title = [f"## rag-bench · eval smoke · `{manifest['run_id']}`", "",
             f"{len(manifest['question_ids'])} perguntas do split `{manifest['split']}`, "
             f"METRICS_VERSION {manifest['metrics_version']}.", ""]  # fmt: skip
    base = _load(base_dir)
    if base is None:
        return "\n".join([*title, "Execução da `main`: sem base para comparar.", "",
                          *_table(head[1]), ""])  # fmt: skip
    same = (base[0]["metrics_version"] == manifest["metrics_version"]
            and base[0]["measurement_hash"] == manifest["measurement_hash"])  # fmt: skip
    if not same:
        return "\n".join([
            *title,
            f"Medições não comparáveis (METRICS_VERSION {base[0]['metrics_version']} na `main`, "
            f"{manifest['metrics_version']} no PR, ou hash da medição diferente): os números "
            "aparecem lado a lado e não são comparados.", "",
            "**main**", "", *_table(base[1]), "", "**PR**", "", *_table(head[1]), "",
        ])  # fmt: skip
    return "\n".join([*title, *_paired(base, head), "",
                      "Diferença com IC 95% por bootstrap pareado; \"empate técnico\" quando o "
                      "intervalo inclui zero.", ""])  # fmt: skip
