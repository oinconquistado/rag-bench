"""The experiment runner: stage 1 (retrieval, no model), shortlist, stage 2 (generate and
judge), resumable, with the run's cost stated and bounded before any call."""

from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from ragbench import runfiles as files
from ragbench.config import GridConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.errors import ErrorCode, RagbenchError
from ragbench.golden import Question, evaluation_set, load_golden
from ragbench.ingest import Document, corpus_public, load_corpus
from ragbench.llm import LLMClient
from ragbench.metrics import METRICS_VERSION
from ragbench.metrics.aggregate import (
    rank_answers,
    rank_retrieval,
    summarize_answers,
    summarize_retrieval,
)
from ragbench.metrics.judge import Judge
from ragbench.runner.manifest import environment, measurement_hash, new_manifest
from ragbench.runner.stage1 import run_retrieval, shortlist
from ragbench.runner.units import UnitPending, evaluate_unit
from ragbench.store.base import VectorStore

CALLS_PER_UNIT = 4  # generation + abstention + faithfulness + coverage, before JSON retries;
# the budget itself is enforced call by call in LLMClient, retries included
Stage = Literal["retrieval", "full"]


@dataclass
class RunDeps:
    embedder: CachedEmbedder
    store: VectorStore
    llm: LLMClient | None = None
    provider: str = "none"
    now: Callable[[], datetime] = lambda: datetime.now(UTC)


@dataclass(frozen=True)
class RunOptions:
    stage: Stage = "full"
    limit: int | None = None
    max_calls: int | None = None  # overrides grid.limits.max_calls
    stop_at_budget: bool = False


@dataclass(frozen=True)
class RunOutcome:
    run_dir: Path
    status: Literal["completed", "stopped"]
    code: ErrorCode | None
    units_done: int
    units_total: int
    calls: int


def _select(grid: GridConfig, limit: int | None) -> tuple[list[Question], list[Question]]:
    """(questions evaluated, questions retrieved in stage 1 = those + the shortlist split)."""
    golden = load_golden(grid.golden)
    available = sorted(evaluation_set(golden, grid.split), key=lambda q: q.id)
    if grid.questions is not None:  # an explicit list: every id must be there, or refuse
        missing = sorted(set(grid.questions) - {q.id for q in available})
        if missing:
            raise RagbenchError("golden_empty", f"not reviewed in {grid.split!r}: {missing}")
        available = [q for q in available if q.id in set(grid.questions)]
    evaluated = available[:limit]
    if not evaluated:
        raise RagbenchError("golden_empty", f"no reviewed question in split {grid.split!r}")
    extra: list[Question] = []
    if grid.shortlist and grid.shortlist.split != grid.split:
        extra = sorted(evaluation_set(golden, grid.shortlist.split), key=lambda q: q.id)
        if not extra:
            raise RagbenchError("golden_empty", f"no reviewed question in {grid.shortlist.split!r}")
    return evaluated, evaluated + extra


def _docs(grid: GridConfig) -> dict[str, Document]:
    return {d.doc_id: d for d in load_corpus(grid.corpus)}


def start_run(grid: GridConfig, deps: RunDeps, runs_dir: Path, options: RunOptions) -> RunOutcome:
    docs = _docs(grid)
    evaluated, retrieved = _select(grid, options.limit)
    rows = run_retrieval(grid, retrieved, docs, deps.embedder, deps.store)
    chosen = shortlist(grid, rows) if options.stage == "full" else []
    estimate = len(chosen) * len(evaluated) * CALLS_PER_UNIT
    if options.stage == "full":
        _check_budget(grid, deps, options, len(chosen) * len(evaluated))
    now = deps.now()
    run_dir = _new_run_dir(runs_dir, f"{now:%Y%m%dT%H%M%SZ}-{grid.name}")
    run_id = run_dir.name
    manifest = new_manifest(grid, run_id, options.stage, evaluated, docs, chosen, estimate, now)
    manifest |= {"limit": options.limit, "corpus_public": corpus_public(grid.corpus)}
    for row in rows:
        files.append_row(run_dir / files.RETRIEVAL, row)
    return _execute(run_dir, grid, deps, options, manifest, docs, evaluated)


def _new_run_dir(runs_dir: Path, run_id: str) -> Path:
    """A fresh folder: a second run started in the same second gets a numbered suffix."""
    runs_dir.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        run_dir = runs_dir / (run_id if n == 1 else f"{run_id}-{n}")
        try:
            run_dir.mkdir()
        except FileExistsError:
            continue
        return run_dir
    raise RagbenchError("run_mismatch", f"too many runs named {run_id}")  # pragma: no cover


def _budget(grid: GridConfig, options: RunOptions) -> int:
    return options.max_calls or grid.limits.max_calls


def _check_budget(grid: GridConfig, deps: RunDeps, options: RunOptions, units: int) -> None:
    """State the cost before any call; refuse above the budget unless asked to stop at it."""
    if deps.llm is None:
        raise RagbenchError("config_missing", "stage 2 needs LLM_BASE_URL")
    estimate, budget = units * CALLS_PER_UNIT, _budget(grid, options)
    if estimate > budget and not options.stop_at_budget:
        raise RagbenchError(
            "budget_exceeded",
            f"about {estimate} calls ({units} units x {CALLS_PER_UNIT}, more if a judge must "
            f"retry) on {deps.provider} with {grid.generator.model} / {grid.judge.model}; "
            f"--max-calls is {budget}. Raise it, or add --stop-at-budget",
        )


def _pending(
    run_dir: Path, manifest: dict[str, Any], evaluated: Sequence[Question]
) -> list[tuple[str, Question]]:
    done = {(r["config_id"], r["question_id"]) for r in files.read_rows(run_dir / files.RESULTS)}
    return [(c, q) for c in manifest["shortlist"] for q in evaluated if (c, q.id) not in done]


def _matching(
    run_dir: Path, grid: GridConfig
) -> tuple[dict[str, Any], dict[str, Document], list[Question]] | None:
    """The run's manifest, corpus and questions, if it measures what `grid` measures now."""
    manifest = files.read_json(run_dir / files.MANIFEST)
    if manifest["metrics_version"] != METRICS_VERSION or manifest["grid_hash"] != grid.grid_hash():
        return None
    docs = _docs(grid)
    by_id = {q.id: q for q in load_golden(grid.golden)}
    evaluated = [by_id[qid] for qid in manifest["question_ids"] if qid in by_id]
    if len(evaluated) != len(manifest["question_ids"]):
        return None
    if manifest["measurement_hash"] != measurement_hash(grid, evaluated, docs):
        return None
    return manifest, docs, evaluated


def latest_resumable(runs_dir: Path, grid: GridConfig) -> Path | None:
    """The newest unfinished run that measures what `grid` measures now, for a scheduled
    job to continue; a run left behind by a changed grid or ruler is not it."""
    for manifest in sorted(runs_dir.glob(f"*/{files.MANIFEST}"), reverse=True):
        run_dir = manifest.parent
        if not (run_dir / files.SUMMARY).exists() and _matching(run_dir, grid) is not None:
            return run_dir
    return None


def resume_run(run_dir: Path, grid: GridConfig, deps: RunDeps, options: RunOptions) -> RunOutcome:
    if not (run_dir / files.MANIFEST).exists():
        raise RagbenchError("run_not_found", str(run_dir))
    matching = _matching(run_dir, grid)
    if matching is None:
        raise RagbenchError("run_mismatch", "the grid, golden set, corpus, prompts or "
                            "METRICS_VERSION changed since this run started")  # fmt: skip
    manifest, docs, evaluated = matching
    stage: Stage = manifest["stage"]
    if stage == "full":
        _check_budget(grid, deps, options, len(_pending(run_dir, manifest, evaluated)))
    return _execute(run_dir, grid, deps, RunOptions(stage, None, options.max_calls,
                    options.stop_at_budget), manifest, docs, evaluated)  # fmt: skip


def _execute(
    run_dir: Path,
    grid: GridConfig,
    deps: RunDeps,
    options: RunOptions,
    manifest: dict[str, Any],
    docs: dict[str, Document],
    evaluated: Sequence[Question],
) -> RunOutcome:
    session = environment(deps.now())
    manifest["sessions"].append(session)
    files.write_json(run_dir / files.MANIFEST, manifest)
    retrieval = files.read_rows(run_dir / files.RETRIEVAL)
    calls_before = deps.llm.calls if deps.llm else 0
    if deps.llm is not None:
        deps.llm.limit_calls(_budget(grid, options))
    code: ErrorCode | None = None
    units_total = len(manifest["shortlist"]) * len(evaluated)
    if options.stage == "full":
        code = _stage2(run_dir, grid, deps, options, manifest, docs, evaluated, retrieval)
    done = len(files.read_rows(run_dir / files.RESULTS))
    calls = (deps.llm.calls if deps.llm else 0) - calls_before
    status: Literal["completed", "stopped"] = "completed" if done == units_total else "stopped"
    session.update({"calls": calls, "status": status, "code": code})
    files.write_json(run_dir / files.MANIFEST, manifest)
    if status == "completed":
        results = files.read_rows(run_dir / files.RESULTS)
        files.write_json(run_dir / files.SUMMARY, {
            "metrics_version": METRICS_VERSION,
            "grid_hash": manifest["grid_hash"],
            "measurement_hash": manifest["measurement_hash"],
            "stage": manifest["stage"],
            "split": manifest["split"],
            "question_ids": manifest["question_ids"],
            "shortlist": manifest["shortlist"],
            "retrieval": summarize_retrieval(retrieval, grid.seed),
            "answers": summarize_answers(results, grid.model_dump(mode="json")["pricing"],
                                         grid.seed),
            "ranking": rank_answers(results, grid.seed) if results
            else rank_retrieval(retrieval, manifest["split"], grid.seed),
        })  # fmt: skip
    return RunOutcome(run_dir, status, code, done, units_total, calls)


def _stage2(
    run_dir: Path,
    grid: GridConfig,
    deps: RunDeps,
    options: RunOptions,
    manifest: dict[str, Any],
    docs: dict[str, Document],
    evaluated: Sequence[Question],
    retrieval: Sequence[dict[str, Any]],
) -> ErrorCode | None:
    assert deps.llm is not None
    llm = deps.llm
    judge = Judge(llm, grid.judge)
    by_key = {(r["config_id"], r["question_id"]): r for r in retrieval}
    pending = _pending(run_dir, manifest, evaluated)
    code: ErrorCode | None = None
    failures = 0
    with ThreadPoolExecutor(max_workers=grid.limits.concurrency) as pool:
        futures: list[Future[dict[str, Any]]] = [
            pool.submit(evaluate_unit, by_key[(c, q.id)], q, docs, grid.generator, llm, judge)
            for c, q in pending
        ]
        for future in as_completed(futures):
            try:
                files.append_row(run_dir / files.RESULTS, future.result())
                failures = 0
            except UnitPending as pending_error:
                failures += 1
                code = pending_error.code  # the last reason a unit is still pending
                if code == "budget_reached" or failures >= grid.limits.breaker_failures:
                    for other in futures:
                        other.cancel()
                    break
    return code
