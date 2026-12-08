"""The local API (SPEC Phase 9): `uv run uvicorn ragbench.api:app` (binds 127.0.0.1).

An entry point only: it wires retrieve, generate and the judge, and turns every failure
into an error code, never a provider's text. Model output is returned as data and the
form playground renders it as escaped text.
"""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Form, Header, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, model_validator
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from ragbench.api.deps import STATUS, Services, ServicesDep, authorize, get_services, templates
from ragbench.api.static import router as static_router
from ragbench.api.upload import router as upload_router
from ragbench.config import IndexConfig
from ragbench.errors import RagbenchError
from ragbench.generate import generate
from ragbench.llm import LLMError
from ragbench.metrics.judge import Judge, JudgeResult
from ragbench.retrieval import retrieve
from ragbench.runfiles import MANIFEST, SUMMARY, read_json
from ragbench.store.base import ScoredChunk

__all__ = ["Services", "app", "get_runs_dir", "get_services"]

RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def get_runs_dir() -> Path:
    return Path("runs")


app = FastAPI(title="rag-bench", version="0.1.0")
app.include_router(static_router)
app.include_router(upload_router)


SAME_SITE = {"same-origin", "none"}  # Sec-Fetch-Site values a foreign page cannot send


class RefuseCrossSite(BaseHTTPMiddleware):
    """Any page the browser has open could POST to 127.0.0.1 and spend the user's key: a
    request a browser marks as coming from another site, or whose Origin is another host,
    is refused before it reaches the model."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method != "GET":
            fetch_site = request.headers.get("sec-fetch-site")
            origin = request.headers.get("origin")
            foreign_origin = origin is not None and origin.split("://", 1)[
                -1
            ] != request.headers.get("host")
            if (fetch_site and fetch_site not in SAME_SITE) or foreign_origin:
                return JSONResponse({"error": "cross_site_refused"}, status_code=403)
        return await call_next(request)


app.add_middleware(RefuseCrossSite)


@app.exception_handler(RagbenchError)
def _as_code(request: Request, error: RagbenchError) -> JSONResponse:
    status = STATUS.get(error.code, 502 if error.code.startswith("llm_") else 500)
    return JSONResponse({"error": error.code}, status_code=status)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    chunk_size: int = Field(default=1000, gt=0)
    overlap: int = Field(default=0, ge=0)
    top_k: int = Field(default=5, ge=1, le=20)
    evaluate: bool = False

    @model_validator(mode="after")
    def _overlap_below_size(self) -> "AskRequest":
        if self.overlap >= self.chunk_size:
            raise ValueError("overlap must be smaller than chunk_size")
        return self


def _judged(call: Callable[[], JudgeResult]) -> JudgeResult:
    """A judge the provider could not reach is a code beside the answer, not a lost answer."""
    try:
        return call()
    except LLMError as error:
        return JudgeResult(None, error.code)


def _retrieve(services: Services, ask: AskRequest) -> list[ScoredChunk]:
    index = IndexConfig(
        chunk_size=ask.chunk_size, overlap=ask.overlap, embedding_model=services.embedding_model
    )
    return retrieve(ask.question, index, services.embedder, services.store, ask.top_k)


def _passages(hits: list[ScoredChunk]) -> list[dict[str, Any]]:
    return [
        {
            "n": n,
            "doc": h.chunk.doc_id,
            "start": h.chunk.start,
            "end": h.chunk.end,
            "score": h.score,
            "text": h.chunk.text,
        }
        for n, h in enumerate(hits, 1)
    ]


def _ask(services: Services, ask: AskRequest) -> dict[str, Any]:
    if services.llm is None:
        raise RagbenchError("config_missing", "set LLM_BASE_URL and LLM_API_KEY")
    if ask.evaluate and services.judge is None:
        raise RagbenchError("config_missing", "evaluating needs a judge model")
    hits = _retrieve(services, ask)
    answer = generate(ask.question, hits, services.llm, services.generator)
    body: dict[str, Any] = {
        "answer": answer.text,
        "citations": answer.citations,
        "model": answer.completion.model,
        "cached": answer.completion.cached,
        "passages": _passages(hits),
        "evaluation": None,
    }
    if ask.evaluate and services.judge is not None:
        judge = Judge(services.llm, services.judge)
        abstention = _judged(lambda: judge.abstained(answer.text))
        faithfulness = _judged(lambda: judge.faithfulness(answer.text, hits))
        body["evaluation"] = {
            "abstained": None if abstention.score is None else abstention.score == 1.0,
            "faithfulness": faithfulness.score,
            "errors": {
                k: r.error
                for k, r in (("abstention", abstention), ("faithfulness", faithfulness))
                if r.error
            },
        }
    return body


@app.post("/ask")
def ask(
    request: AskRequest,
    services: ServicesDep,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    scheme, _, token = (authorization or "").partition(" ")
    authorize(services, token if scheme == "Bearer" else None)
    return _ask(services, request)


@app.get("/runs")
def runs(runs_dir: Annotated[Path, Depends(get_runs_dir)]) -> list[dict[str, Any]]:
    found = []
    for run in sorted(runs_dir.glob("*/" + MANIFEST), reverse=True):
        manifest = read_json(run)
        found.append(
            {
                key: manifest.get(key)
                for key in ("run_id", "created_at", "stage", "split", "metrics_version")
            }
            | {"complete": (run.parent / SUMMARY).exists()}
        )
    return found


@app.get("/runs/{run_id}")
def run(run_id: str, runs_dir: Annotated[Path, Depends(get_runs_dir)]) -> dict[str, Any]:
    folder = runs_dir / run_id
    if not RUN_ID.match(run_id) or not (folder / MANIFEST).is_file():
        raise RagbenchError("run_not_found")
    summary = folder / SUMMARY
    return {
        "manifest": read_json(folder / MANIFEST),
        "summary": read_json(summary) if summary.exists() else None,
    }


def _page(services: Services, **view: Any) -> HTMLResponse:
    choices = [f"{c}-{o}-{k}" for c, o, k in services.configs]
    page = templates.get_template("playground.html.j2")
    return HTMLResponse(
        page.render(
            choices=choices,
            has_model=services.llm is not None,
            **({"question": "", "chosen": "", "result": None, "error": None} | view),
        )
    )


@app.get("/", response_class=HTMLResponse)
def playground(services: ServicesDep) -> HTMLResponse:
    return _page(services)


@app.post("/", response_class=HTMLResponse)
def playground_ask(
    question: Annotated[str, Form(max_length=1000)],
    config: Annotated[str, Form()],
    services: ServicesDep,
    token: Annotated[str, Form()] = "",
) -> HTMLResponse:
    keyless = services.llm is None  # retrieval only: nothing to spend, nothing to protect
    if not keyless:
        authorize(services, token)
    view: dict[str, Any] = {"question": question, "chosen": config}
    choices = {f"{c}-{o}-{k}": (c, o, k) for c, o, k in services.configs}
    if config not in choices or not question.strip():
        return _page(services, **view, error="escolha uma configuração e escreva a pergunta")
    size, overlap, top_k = choices[config]
    try:
        ask = AskRequest(
            question=question,
            chunk_size=size,
            overlap=overlap,
            top_k=top_k,
            evaluate=services.judge is not None,
        )
        view["result"] = (
            {"answer": None, "passages": _passages(_retrieve(services, ask))}
            if keyless
            else _ask(services, ask)
        )
    except RagbenchError as error:
        view["error"] = error.code
    return _page(services, **view)
