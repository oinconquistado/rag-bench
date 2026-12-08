"""The upload page (ADR 0014): measure the grid's configurations on a document the user
brings. One stateless multipart POST, closed by the token; nothing is stored, and every
document, question and model string is rendered as escaped text."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile

from ragbench.api.deps import GRID, STATUS, ServicesDep, authorize, pages_grid, templates
from ragbench.config import GridConfig, Settings, load_grid
from ragbench.errors import RagbenchError
from ragbench.runner.adhoc import (
    CALLS_PER_QUESTION,
    MAX_EVIDENCE_CHARS,
    MAX_QUESTION_CHARS,
    AdhocQuestion,
    UploadRejected,
    measure,
    read_upload,
)

FORM_ALLOWANCE = 64_000  # bytes beyond the file: questions, evidence, multipart framing


@dataclass(frozen=True)
class UploadLimits:
    max_bytes: int
    max_questions: int


@lru_cache(maxsize=1)
def get_upload_limits() -> UploadLimits:
    settings = Settings()
    return UploadLimits(settings.ragbench_upload_max_bytes, settings.ragbench_upload_max_questions)


@lru_cache(maxsize=1)
def get_grid() -> GridConfig:
    return pages_grid(load_grid(GRID), Settings())


GridDep = Annotated[GridConfig, Depends(get_grid)]
LimitsDep = Annotated[UploadLimits, Depends(get_upload_limits)]
router = APIRouter()


def _page(
    grid: GridConfig, limits: UploadLimits, error: RagbenchError | None = None, **view: Any
) -> HTMLResponse:
    page = templates.get_template("upload.html.j2").render(
        limits=limits,
        configs=[c.config_id for c in grid.run_configs()],
        generator=grid.generator.model,
        judge=grid.judge.model,
        calls_per_question=CALLS_PER_QUESTION,
        max_question=MAX_QUESTION_CHARS,
        max_evidence=MAX_EVIDENCE_CHARS,
        max_calls=grid.limits.max_calls,
        error=error.code if error else None,
        error_question=getattr(error, "question", None),
        **({"questions": [], "chosen": "", "result": None} | view),
    )
    status = STATUS.get(error.code, 502 if error.code.startswith("llm_") else 500) if error else 200
    return HTMLResponse(page, status_code=status)


def _text(form: FormData, name: str) -> str:
    value = form.get(name)
    return value.strip() if isinstance(value, str) else ""


@router.get("/upload", response_class=HTMLResponse)
def upload_form(grid: GridDep, limits: LimitsDep) -> HTMLResponse:
    return _page(grid, limits)


@router.post("/upload", response_class=HTMLResponse)
async def upload_measure(
    request: Request, services: ServicesDep, grid: GridDep, limits: LimitsDep
) -> HTMLResponse:
    declared = int(request.headers.get("content-length") or 0)
    if not declared or declared > limits.max_bytes + FORM_ALLOWANCE:  # refused unread
        return _page(grid, limits, UploadRejected("upload_too_large"))
    form = await request.form(max_files=1, max_fields=2 * limits.max_questions + 2)
    questions = [
        AdhocQuestion(_text(form, f"q{n}"), _text(form, f"e{n}"))
        for n in range(1, limits.max_questions + 1)
        if _text(form, f"q{n}") or _text(form, f"e{n}")
    ]
    chosen = _text(form, "generate")
    if chosen:  # only generating calls the model; measuring retrieval spends nothing
        authorize(services, _text(form, "token"))
    view: dict[str, Any] = {"questions": questions, "chosen": chosen}
    file = form.get("file")
    try:
        if not isinstance(file, UploadFile):
            raise UploadRejected("upload_invalid")
        doc = read_upload(file.filename or "", await file.read(), limits.max_bytes)
        result = await run_in_threadpool(
            measure, doc, questions, grid, services.embedder, services.llm, chosen or None
        )
    except RagbenchError as error:
        return _page(grid, limits, error, **view)
    return _page(grid, limits, result=result, **view)
