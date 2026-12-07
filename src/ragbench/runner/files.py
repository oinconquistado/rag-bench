"""The files of a run: written by the runner only, read by the report.

`results.jsonl` and `retrieval.jsonl` hold one JSON object per line, appended as units
finish; a line cut by a crash is discarded on the next read.
"""

import json
import threading
from pathlib import Path
from typing import Any

MANIFEST = "manifest.json"
RETRIEVAL = "retrieval.jsonl"
RESULTS = "results.jsonl"
SUMMARY = "summary.json"

_append_lock = threading.Lock()


def dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2) + "\n"


def write_json(path: Path, obj: Any) -> None:
    path.write_text(dumps(obj), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def append_row(path: Path, row: dict[str, Any]) -> None:
    line = json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n"
    with _append_lock, path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()


def read_rows(path: Path) -> list[dict[str, Any]]:
    """All complete rows; a trailing partial line (a crash mid-write) is cut off the file."""
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8")
    rows: list[dict[str, Any]] = []
    good = 0
    for line in raw.splitlines(keepends=True):
        if not line.endswith("\n"):
            break
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            break
        good += len(line)
    if good != len(raw):
        path.write_text(raw[:good], encoding="utf-8")
    return rows
