"""Sampling judged items for blind human labels, and reading the labels back."""

import csv
import json
from pathlib import Path

import pytest

from ragbench.errors import RagbenchError
from ragbench.labels import measure_agreement, sample_items
from ragbench.runner import RunOptions, start_run
from tests.unit.runner.conftest import make_deps, make_grid, world  # noqa: F401


@pytest.fixture
def dev_run(world: Path) -> Path:  # noqa: F811
    grid = make_grid(world).model_copy(update={"split": "dev"})
    return start_run(grid, make_deps(world), world / "runs", RunOptions()).run_dir


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_a_dev_run_retrieves_each_question_once(dev_run: Path) -> None:
    rows = [json.loads(line) for line in (dev_run / "retrieval.jsonl").read_text().splitlines()]
    keys = [(r["config_id"], r["question_id"]) for r in rows]
    assert len(keys) == len(set(keys))


def test_the_sample_is_blind_seeded_and_deduplicated(dev_run: Path, tmp_path: Path) -> None:
    out = tmp_path / "labels"
    sample_items(dev_run, out, n=40, seed=42)
    rows = read_csv(out / "pending.csv")
    meta = json.loads((out / "sample.json").read_text())
    assert rows
    assert {r["human"] for r in rows} == {""}
    assert "judge" not in rows[0]
    assert set(meta["items"]) == {r["item_id"] for r in rows}
    assert meta["judge_model"] == "judge"
    assert meta["judge_prompts"]
    # both configs answer the same text: each (question, answer, item) appears once
    contents = [(r["question"], r["answer"], r["kind"], r["item"]) for r in rows]
    assert len(contents) == len(set(contents))
    first = (out / "pending.csv").read_bytes()
    again = tmp_path / "again"
    sample_items(dev_run, again, n=40, seed=42)
    assert (again / "pending.csv").read_bytes() == first


def test_exact_abstentions_have_no_abstention_item(dev_run: Path, tmp_path: Path) -> None:
    out = tmp_path / "labels"
    sample_items(dev_run, out, n=40, seed=42)
    for row in read_csv(out / "pending.csv"):
        if row["answer"] == "Não encontrei essa informação na base.":
            assert row["kind"] != "abstention"


def test_sampling_refuses_the_test_split(world: Path, tmp_path: Path) -> None:  # noqa: F811
    run_dir = start_run(make_grid(world), make_deps(world), world / "runs", RunOptions()).run_dir
    with pytest.raises(RagbenchError) as raised:
        sample_items(run_dir, tmp_path / "labels", n=40, seed=42)
    assert raised.value.code == "sample_test_split"


def test_sampling_never_overwrites_labels(dev_run: Path, tmp_path: Path) -> None:
    out = tmp_path / "labels"
    sample_items(dev_run, out, n=40, seed=42)
    with pytest.raises(RagbenchError) as raised:
        sample_items(dev_run, out, n=40, seed=42)
    assert raised.value.code == "labels_exist"
    sample_items(dev_run, out, n=40, seed=7, force=True)


def test_cells_that_a_spreadsheet_would_run_are_neutralised(dev_run: Path, tmp_path: Path) -> None:
    from ragbench.labels import neutralise, restore

    assert neutralise("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert neutralise("- item") == "'- item"
    assert neutralise("normal") == "normal"
    assert restore("'=HYPERLINK(1)") == "=HYPERLINK(1)"
    assert restore("'normal") == "'normal"


def labelled(dev_run: Path, tmp_path: Path) -> tuple[Path, list[dict[str, str]]]:
    out = tmp_path / "labels"
    sample_items(dev_run, out, n=40, seed=42)
    return out, read_csv(out / "pending.csv")


def test_agreement_from_labels(dev_run: Path, tmp_path: Path) -> None:
    out, rows = labelled(dev_run, tmp_path)
    meta = json.loads((out / "sample.json").read_text())["items"]
    for row in rows:  # the human agrees with the judge on every item but the first
        judge = meta[row["item_id"]]["judge"]
        row["human"] = "sim" if judge else "não"
    rows[0]["human"] = "não" if rows[0]["human"] == "sim" else "sim"
    rows[-1]["human"] = ""
    write_csv(out / "pending.csv", rows)
    result = measure_agreement(out, seed=42)
    assert result["labelled"] == len(rows) - 1
    assert result["pending"] == 1
    assert [d["item_id"] for d in result["disagreements"]] == [rows[0]["item_id"]]
    assert set(result["kinds"]) <= {"faithfulness", "coverage", "abstention"}
    written = json.loads((out / "agreement.json").read_text())
    assert written["judge_model"] == "judge"
    assert written == json.loads(json.dumps(result))


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda rows: rows.__setitem__(0, {**rows[0], "human": "talvez"}), "labels_invalid"),
        (lambda rows: rows.__setitem__(0, {**rows[0], "item_id": "zzz"}), "labels_invalid"),
        (lambda rows: rows.__setitem__(0, {**rows[0], "answer": "editada"}), "labels_invalid"),
        (lambda rows: rows.pop(0), "labels_invalid"),
    ],
)
def test_a_spreadsheet_edit_is_refused_by_item_id(
    dev_run: Path, tmp_path: Path, change: object, code: str
) -> None:
    out, rows = labelled(dev_run, tmp_path)
    change(rows)  # type: ignore[operator]
    write_csv(out / "pending.csv", rows)
    with pytest.raises(RagbenchError) as raised:
        measure_agreement(out, seed=42)
    assert raised.value.code == code


def test_the_judge_commands(dev_run: Path, tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from ragbench import cli

    out = tmp_path / "labels"
    sampled = CliRunner().invoke(cli.app, ["judge", "sample", str(dev_run), "--out", str(out)])
    assert sampled.exit_code == 0, sampled.output
    assert "label the `human` column" in sampled.output
    again = CliRunner().invoke(cli.app, ["judge", "sample", str(dev_run), "--out", str(out)])
    assert again.exit_code == 1
    assert "labels_exist" in again.output
    measured = CliRunner().invoke(cli.app, ["judge", "agreement", "--out", str(out)])
    assert measured.exit_code == 0, measured.output
    assert "labelled: 0" in measured.output
