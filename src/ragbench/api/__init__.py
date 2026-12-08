"""The local API (SPEC Phase 9): `uv run uvicorn ragbench.api:app` (binds 127.0.0.1).

An entry point only: it wires retrieve, generate and the judge, and turns every failure
into an error code, never a provider's text. Model output is returned as data and the
form playground renders it as escaped text.
"""

import hmac
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Form, Header, Request
from fastapi.responses import HTMLResponse, JSONResponse
from jinja2 import Environment, PackageLoader, StrictUndefined
from pydantic import BaseModel, Field, SecretStr, model_validator
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from ragbench import factory
from ragbench.api.site import router as site_router
from ragbench.config import (
    GeneratorConfig,
    GridConfig,
    IndexConfig,
    JudgeConfig,
    Settings,
    load_grid,
)
from ragbench.embeddings import CachedEmbedder
from ragbench.errors import RagbenchError
from ragbench.generate import generate
from ragbench.llm import LLMClient, LLMError
from ragbench.metrics.judge import Judge, JudgeResult
from ragbench.retrieval import retrieve
from ragbench.runfiles import MANIFEST, SUMMARY, read_json
from ragbench.store.base import VectorStore

GRID = Path("experiments/grid.yaml")
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
STATUS = {
    "access_denied": 401,
    "config_missing": 400,
    "index_missing": 409,
    "index_stale": 409,
    "run_not_found": 404,
    "site_not_found": 404,
    "db_unreachable": 503,
    "db_target_refused": 503,
}


@dataclass(frozen=True)
class Services:
    embedder: CachedEmbedder
    store: VectorStore
    llm: LLMClient | None  # none until the owner sets the provider key: model routes refuse
    embedding_model: str
    generator: GeneratorConfig
    judge: JudgeConfig | None
    configs: tuple[tuple[int, int, int], ...] = ()  # (chunk_size, overlap, top_k) offered
    api_token: SecretStr | None = None  # none configured: every model route is refused


def _llm_or_none(settings: Settings, grid: GridConfig) -> LLMClient | None:
    try:
        return factory.llm_client(settings, limits=grid.limits)
    except factory.MissingSetting:
        return None


@lru_cache(maxsize=1)
def get_services() -> Services:
    settings, grid = Settings(), load_grid(GRID)
    return Services(
        embedder=factory.embedder(settings, spec=grid.embedding),
        store=factory.open_store(settings),
        llm=_llm_or_none(settings, grid),
        embedding_model=grid.embedding.model,
        generator=grid.generator,
        judge=grid.judge,
        api_token=settings.ragbench_api_token,
        configs=tuple(
            sorted({(c.index.chunk_size, c.index.overlap, c.top_k) for c in grid.run_configs()})
        ),
    )


def get_runs_dir() -> Path:
    return Path("runs")


ServicesDep = Annotated[Services, Depends(get_services)]
app = FastAPI(title="rag-bench", version="0.1.0")
app.include_router(site_router)
templates = Environment(
    loader=PackageLoader("ragbench.api", "templates"),
    autoescape=True,
    undefined=StrictUndefined,
)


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


def _authorize(services: Services, presented: str | None) -> None:
    """Closed by default: a request reaches the model only with the configured token."""
    expected = services.api_token.get_secret_value() if services.api_token else ""
    if (
        not expected
        or not presented
        or not hmac.compare_digest(presented.encode(), expected.encode())
    ):
        raise RagbenchError("access_denied")


def _judged(call: Callable[[], JudgeResult]) -> JudgeResult:
    """A judge the provider could not reach is a code beside the answer, not a lost answer."""
    try:
        return call()
    except LLMError as error:
        return JudgeResult(None, error.code)


def _ask(services: Services, ask: AskRequest) -> dict[str, Any]:
    if services.llm is None:
        raise RagbenchError("config_missing", "set LLM_BASE_URL and LLM_API_KEY")
    if ask.evaluate and services.judge is None:
        raise RagbenchError("config_missing", "evaluating needs a judge model")
    index = IndexConfig(
        chunk_size=ask.chunk_size, overlap=ask.overlap, embedding_model=services.embedding_model
    )
    hits = retrieve(ask.question, index, services.embedder, services.store, ask.top_k)
    answer = generate(ask.question, hits, services.llm, services.generator)
    body: dict[str, Any] = {
        "answer": answer.text,
        "citations": answer.citations,
        "model": answer.completion.model,
        "cached": answer.completion.cached,
        "passages": [
            {
                "n": n,
                "doc": h.chunk.doc_id,
                "start": h.chunk.start,
                "end": h.chunk.end,
                "score": h.score,
                "text": h.chunk.text,
            }
            for n, h in enumerate(hits, 1)
        ],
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
    _authorize(services, token if scheme == "Bearer" else None)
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
    _authorize(services, token)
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
        view["result"] = _ask(services, ask)
    except RagbenchError as error:
        view["error"] = error.code
    return _page(services, **view)
