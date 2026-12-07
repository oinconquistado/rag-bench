"""Human labels for the judge (SPEC §11): a blind sample of judged items, and agreement.

`sample_items` writes `pending.csv` (one binary item per line, an empty `human` column,
never the judge's label) and `sample.json` (the judge's labels and a content hash per
item). `measure_agreement` reads the labelled CSV back, refuses any item that is unknown,
missing or altered, and writes `agreement.json`. Only `dev` runs are sampled: judge prompts
are tuned on dev, and reading disagreements on test questions would be a leak.
"""

import csv
import hashlib
import io
import json
import random
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from ragbench.errors import RagbenchError
from ragbench.metrics import METRICS_VERSION
from ragbench.metrics.agreement import Pair, agreement
from ragbench.metrics.judge import is_exact_abstention
from ragbench.runfiles import MANIFEST, RESULTS, SUMMARY, dumps, read_json, read_rows

PENDING, SAMPLE, AGREEMENT = "pending.csv", "sample.json", "agreement.json"
COLUMNS = ("item_id", "kind", "question", "passages", "answer", "item", "human")
KINDS = ("faithfulness", "coverage", "abstention")
PROMPTS = {
    "faithfulness": "A afirmação é sustentada pelos trechos? ",
    "coverage": "A resposta cobre este ponto? ",
    "abstention": "A resposta é uma recusa ou um encaminhamento para um humano?",
}
YES, NO = {"sim", "s", "yes", "1"}, {"não", "nao", "n", "no", "0"}
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def neutralise(cell: str) -> str:
    """A spreadsheet runs a cell that starts like a formula; model text is untrusted."""
    return "'" + cell if cell.startswith(FORMULA_START) else cell


def restore(cell: str) -> str:
    return cell[1:] if cell.startswith("'") and cell[1:].startswith(FORMULA_START) else cell


def _content_hash(fields: Mapping[str, str]) -> str:
    content = [fields[c].replace("\r\n", "\n") for c in COLUMNS[1:-1]]
    return hashlib.sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()


def _check_run(run_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    if not (run_dir / SUMMARY).exists():
        raise RagbenchError("run_incomplete", f"{run_dir} has no summary.json; resume it first")
    summary, manifest = read_json(run_dir / SUMMARY), read_json(run_dir / MANIFEST)
    if summary.get("metrics_version") != METRICS_VERSION:
        raise RagbenchError("run_mismatch", f"{run_dir} is METRICS_VERSION "
                            f"{summary.get('metrics_version')}, not {METRICS_VERSION}")  # fmt: skip
    if summary["split"] != "dev":
        raise RagbenchError("sample_test_split", "sample a run on the dev split (--split dev): "
                            "judge prompts are tuned on dev only")  # fmt: skip
    return summary, manifest


def _passages(row: Mapping[str, Any]) -> str:
    return "\n\n".join(f"[{n}] {p['doc']} {p['start']}-{p['end']}\n{p['text']}"
                       for n, p in enumerate(row["retrieved"], 1))  # fmt: skip


def _items(row: Mapping[str, Any]) -> Iterator[tuple[str, str, bool]]:
    """(kind, item text, judge label) for every binary call the judge made on this row."""
    judges = row["judges"]
    claims = ((judges.get("faithfulness") or {}).get("verdict") or {}).get("claims", [])
    for claim in claims:
        yield "faithfulness", claim["claim"], claim["supported"]
    points = ((judges.get("coverage") or {}).get("verdict") or {}).get("key_points", [])
    for key_point, verdict in zip(row["key_points"], points, strict=False):
        yield "coverage", key_point, verdict["covered"]
    abstention = (judges.get("abstention") or {}).get("verdict")
    if abstention and not is_exact_abstention(row["answer"]):  # the fast path is no judge
        yield "abstention", "", abstention["abstained"]


def sample_items(run_dir: Path, out: Path, n: int, seed: int, force: bool = False) -> int:
    _, manifest = _check_run(run_dir)
    if (out / PENDING).exists() and not force:
        raise RagbenchError("labels_exist", f"{out / PENDING} exists: labels are human work "
                            "(--force replaces it)")  # fmt: skip
    seen, units = set(), []
    for row in sorted(
        read_rows(run_dir / RESULTS), key=lambda r: (r["question_id"], r["config_id"])
    ):
        if row["errors"] or row["answer"] is None or (row["question_id"], row["answer"]) in seen:
            continue  # configs that answered alike are labelled once
        if not any(True for _ in _items(row)):
            continue  # nothing a judge decided (an exact abstention on an unanswerable one)
        seen.add((row["question_id"], row["answer"]))
        units.append(row)
    chosen = random.Random(seed).sample(units, min(n, len(units)))  # noqa: S311
    lines, items = [], {}
    for row in sorted(chosen, key=lambda r: (r["question_id"], r["config_id"])):
        for i, (kind, text, judge) in enumerate(_items(row), 1):
            item_id = f"{row['question_id']}.{row['config_id']}.{kind[0]}{i}"
            fields = {"item_id": item_id, "kind": kind, "question": row["question"],
                      "passages": _passages(row), "answer": row["answer"],
                      "item": PROMPTS[kind] + text, "human": ""}  # fmt: skip
            lines.append(fields)
            items[item_id] = {
                "question_id": row["question_id"],
                "config_id": row["config_id"],
                "kind": kind,
                "judge": judge,
                "hash": _content_hash(fields),
            }
    out.mkdir(parents=True, exist_ok=True)
    with (out / PENDING).open("w", encoding="utf-8-sig", newline="") as f:  # BOM: for Excel
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows({k: neutralise(v) for k, v in line.items()} for line in lines)
    meta = {"run_id": manifest["run_id"], "seed": seed, "units": len(chosen),
            "judge_model": manifest["models"]["judge"],
            "judge_prompts": manifest["judge_prompts"], "items": items}  # fmt: skip
    (out / SAMPLE).write_text(dumps(meta), encoding="utf-8")
    return len(lines)


def _label(value: str, item_id: str) -> bool | None:
    value = value.strip().lower()
    if not value:
        return None
    if value in YES | NO:
        return value in YES
    raise RagbenchError("labels_invalid", f"{item_id}: human must be sim or não")


def _read_labels(path: Path) -> list[dict[str, str]]:
    """The CSV as a spreadsheet may save it: with or without a BOM, `,` or `;`, extra
    columns ignored; a missing column is refused."""
    text = path.read_text(encoding="utf-8-sig")
    header = text.split("\n", 1)[0]
    delimiter = ";" if header.count(";") > header.count(",") else ","
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    absent = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
    if absent:
        raise RagbenchError("labels_invalid", f"columns missing: {', '.join(absent)}")
    rows = []
    for r in reader:
        cells = {c: r.get(c) for c in COLUMNS}
        rows.append({c: restore(v) if isinstance(v, str) else "" for c, v in cells.items()})
    return rows


def measure_agreement(out: Path, seed: int) -> dict[str, Any]:
    """Agreement per kind; written to agreement.json only when something was labelled."""
    meta = read_json(out / SAMPLE)
    items = meta["items"]
    rows = _read_labels(out / PENDING)
    found = [r.get("item_id", "") for r in rows]
    unknown = sorted(set(found) - set(items))
    missing = sorted(set(items) - set(found))
    if unknown or missing or len(found) != len(set(found)):
        raise RagbenchError("labels_invalid", f"unknown items {unknown[:5]}, missing {missing[:5]}"
                            " or repeated ones; the CSV must keep every item_id once")  # fmt: skip
    pairs: dict[str, list[Pair]] = {k: [] for k in KINDS}
    disagreements, pending = [], 0
    for row in rows:
        item = items[row["item_id"]]
        if _content_hash(row) != item["hash"]:
            raise RagbenchError("labels_invalid", f"{row['item_id']}: its text was edited")
        human = _label(row["human"], row["item_id"])
        if human is None:
            pending += 1
            continue
        pairs[item["kind"]].append(Pair(item["question_id"], item["judge"], human))
        if human != item["judge"]:
            disagreements.append({"item_id": row["item_id"], "kind": item["kind"],
                                  "item": row["item"], "answer": row["answer"],
                                  "judge": item["judge"], "human": human})  # fmt: skip
    result = {
        "run_id": meta["run_id"],
        "judge_model": meta["judge_model"],
        "judge_prompts": meta["judge_prompts"],
        "labelled": sum(len(p) for p in pairs.values()),
        "pending": pending,
        "kinds": {k: agreement(p, seed) for k, p in pairs.items() if p},
        "disagreements": disagreements,
    }
    if result["labelled"]:
        (out / AGREEMENT).write_text(dumps(result), encoding="utf-8")
    return result
