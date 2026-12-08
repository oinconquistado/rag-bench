"""The API: ask, evaluate on the spot, runs, the form playground. Fakes, no network."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ragbench.api import Services, app, get_runs_dir, get_services
from ragbench.config import GeneratorConfig, IndexConfig, JudgeConfig
from ragbench.embeddings import CachedEmbedder
from ragbench.ingest import Document
from ragbench.llm import LLMClient, LLMError
from ragbench.retrieval import build_index
from ragbench.store.memory import MemoryStore
from tests.fakes import FakeEmbedder, FakeLLM
from tests.unit.runner.conftest import CORPUS, respond

TOKEN = "um-token-de-teste"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
INDEX = IndexConfig(chunk_size=400, overlap=0, embedding_model="fake-embedder")


def services(tmp_path: Path, backend: FakeLLM | None = None, judge: bool = True) -> Services:
    embedder = CachedEmbedder(FakeEmbedder(), tmp_path / "emb.sqlite")
    store = MemoryStore()
    build_index([Document("cdc", CORPUS, "cdc.txt")], INDEX, embedder, store)
    llm = LLMClient(backend or FakeLLM(responder=respond), tmp_path / "llm.sqlite",
                    sleep=lambda s: None)  # fmt: skip
    return Services(
        embedder=embedder,
        store=store,
        llm=llm,
        embedding_model="fake-embedder",
        generator=GeneratorConfig(model="gen"),
        judge=JudgeConfig(model="judge") if judge else None,
        configs=((400, 0, 2),),
        api_token=SecretStr(TOKEN),
    )


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    app.dependency_overrides[get_services] = lambda: services(tmp_path)
    app.dependency_overrides[get_runs_dir] = lambda: tmp_path / "runs"
    yield TestClient(app, headers=AUTH)  # type: ignore[misc]
    app.dependency_overrides.clear()


ASK = {"question": "posso desistir da compra fora do estabelecimento?", "chunk_size": 400,
       "overlap": 0, "top_k": 2}  # fmt: skip


def test_asking_returns_the_answer_and_its_passages(client: TestClient) -> None:
    response = client.post("/ask", json=ASK)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == "Sim, conforme o trecho [1]."
    assert body["citations"] == [1]
    assert len(body["passages"]) == 2
    first = body["passages"][0]
    assert CORPUS[first["start"] : first["end"]] == first["text"]
    assert "evaluation" not in body or body["evaluation"] is None


def test_evaluating_on_the_spot(client: TestClient) -> None:
    body = client.post("/ask", json={**ASK, "evaluate": True}).json()
    assert body["evaluation"]["abstained"] is False
    assert body["evaluation"]["faithfulness"] == 0.5


def test_evaluating_without_a_judge_is_refused(tmp_path: Path) -> None:
    app.dependency_overrides[get_services] = lambda: services(tmp_path, judge=False)
    try:
        response = TestClient(app, headers=AUTH).post("/ask", json={**ASK, "evaluate": True})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 400
    assert response.json() == {"error": "config_missing"}


def test_a_missing_index_is_a_code(client: TestClient) -> None:
    response = client.post("/ask", json={**ASK, "chunk_size": 999})
    assert response.status_code == 409
    assert response.json() == {"error": "index_missing"}


def test_a_failing_provider_is_a_code_never_its_text(tmp_path: Path) -> None:
    def broken(request):  # type: ignore[no-untyped-def]
        return LLMError("llm_auth")

    app.dependency_overrides[get_services] = lambda: services(tmp_path, FakeLLM(responder=broken))
    try:
        response = TestClient(app, headers=AUTH).post("/ask", json=ASK)
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 502
    assert response.json() == {"error": "llm_auth"}


def test_a_question_is_validated(client: TestClient) -> None:
    assert client.post("/ask", json={**ASK, "question": ""}).status_code == 422
    assert client.post("/ask", json={**ASK, "top_k": 0}).status_code == 422


def write_run(runs: Path, run_id: str, complete: bool) -> None:
    run = runs / run_id
    run.mkdir(parents=True)
    manifest = {"run_id": run_id, "created_at": "2026-12-07T00:00:00+00:00", "stage": "full",
                "split": "test", "metrics_version": "4"}  # fmt: skip
    (run / "manifest.json").write_text(json.dumps(manifest))
    if complete:
        (run / "summary.json").write_text(json.dumps({"ranking": {"order": []}}))


def test_runs_are_listed_newest_first_and_read(client: TestClient, tmp_path: Path) -> None:
    write_run(tmp_path / "runs", "20261201T000000Z-a", complete=True)
    write_run(tmp_path / "runs", "20261205T000000Z-b", complete=False)
    runs = client.get("/runs").json()
    assert [r["run_id"] for r in runs] == ["20261205T000000Z-b", "20261201T000000Z-a"]
    assert [r["complete"] for r in runs] == [False, True]
    one = client.get("/runs/20261201T000000Z-a").json()
    assert one["manifest"]["split"] == "test"
    assert one["summary"] == {"ranking": {"order": []}}


@pytest.mark.parametrize("run_id", ["nope", "..%2F..%2Fetc", ".hidden", "a%2F..%2F.."])
def test_an_unknown_run_is_404(client: TestClient, run_id: str) -> None:
    response = client.get(f"/runs/{run_id}")
    assert response.status_code == 404


def test_the_form_playground_renders_text_not_html(tmp_path: Path) -> None:
    def echoing(request):  # type: ignore[no-untyped-def]
        if "assistente" in request.messages[0]["content"]:
            return "<script>alert(1)</script> veja [1]"
        return respond(request)

    app.dependency_overrides[get_services] = lambda: services(tmp_path, FakeLLM(responder=echoing))
    try:
        client = TestClient(app, headers=AUTH)
        page = client.get("/")
        assert page.status_code == 200
        assert "<form" in page.text
        answered = client.post(
            "/", data={"question": "<b>oi</b>", "config": "400-0-2", "token": TOKEN}
        )
    finally:
        app.dependency_overrides.clear()
    assert answered.status_code == 200
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in answered.text
    assert "<script>alert" not in answered.text
    assert "&lt;b&gt;oi&lt;/b&gt;" in answered.text


def test_one_shared_set_of_services_answers_concurrent_requests(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    shared = services(tmp_path)  # built once, in this thread, like the cached real one
    app.dependency_overrides[get_services] = lambda: shared
    try:
        client = TestClient(app, headers=AUTH)
        questions = [f"{ASK['question']} {n}" for n in range(8)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            codes = list(pool.map(
                lambda q: client.post("/ask", json={**ASK, "question": q}).status_code,
                questions,
            ))  # fmt: skip
    finally:
        app.dependency_overrides.clear()
    assert codes == [200] * 8


def test_a_judge_failure_keeps_the_answer(tmp_path: Path) -> None:
    def judge_limited(request):  # type: ignore[no-untyped-def]
        if "avaliador" in request.messages[0]["content"]:
            return LLMError("llm_rate_limited")
        return respond(request)

    app.dependency_overrides[get_services] = lambda: services(
        tmp_path, FakeLLM(responder=judge_limited)
    )
    try:
        response = TestClient(app, headers=AUTH).post("/ask", json={**ASK, "evaluate": True})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == "Sim, conforme o trecho [1]."
    assert body["evaluation"]["errors"]["faithfulness"] == "llm_rate_limited"


@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_a_foreign_page_cannot_make_the_api_call_the_model(client: TestClient, site: str) -> None:
    headers = {"Sec-Fetch-Site": site, "Origin": "https://evil.example"}
    form = client.post(
        "/", data={"question": "oi", "config": "400-0-2", "token": TOKEN}, headers=headers
    )
    assert form.status_code == 403
    assert form.json() == {"error": "cross_site_refused"}
    plain = client.post("/ask", content=json.dumps(ASK), headers={**headers,
                        "content-type": "text/plain"})  # fmt: skip
    assert plain.status_code in (403, 422)


def test_the_playground_itself_may_post(client: TestClient) -> None:
    headers = {"Sec-Fetch-Site": "same-origin", "Origin": "http://testserver"}
    assert client.post("/", data={"question": "oi", "config": "400-0-2", "token": TOKEN},
                       headers=headers).status_code == 200  # fmt: skip


def test_an_impossible_index_is_rejected(client: TestClient) -> None:
    response = client.post("/ask", json={**ASK, "chunk_size": 100, "overlap": 100})
    assert response.status_code == 422
