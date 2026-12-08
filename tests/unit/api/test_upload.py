"""The upload page: a document within the limit, questions with their evidence, the
measurement rendered as escaped text. Closed by the token; fakes, no network."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ragbench.api import app, get_services
from ragbench.api.upload import UploadLimits, get_grid, get_upload_limits
from tests.fakes import FakeLLM
from tests.unit.api.test_api import TOKEN, services
from tests.unit.runner.conftest import CORPUS, make_grid, respond

LIMITS = UploadLimits(max_bytes=2000, max_questions=3)
FORM = {
    "q1": "posso desistir da compra fora do estabelecimento?",
    "e1": "pode desistir do contrato no prazo de sete dias",
    "q2": "qual o prazo de reembolso de passagem aérea?",
    "e2": "",
    "generate": "",
    "token": TOKEN,
}


def upload(raw: bytes, name: str = "documento.txt") -> dict[str, tuple[str, bytes, str]]:
    return {"file": (name, raw, "text/plain")}


@pytest.fixture
def backend() -> FakeLLM:
    return FakeLLM(responder=respond)


@pytest.fixture
def client(tmp_path: Path, backend: FakeLLM) -> Iterator[TestClient]:
    shared = services(tmp_path, backend)
    app.dependency_overrides[get_services] = lambda: shared
    app.dependency_overrides[get_grid] = lambda: make_grid(tmp_path)
    app.dependency_overrides[get_upload_limits] = lambda: LIMITS
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_the_form_shows_the_limits_without_a_token(client: TestClient) -> None:
    page = client.get("/upload")
    assert page.status_code == 200
    assert "2 KB" in page.text
    assert page.text.count('name="q') == LIMITS.max_questions
    assert "fixed-400-0-k2" in page.text  # a configuration to generate with


def test_measuring_retrieval_calls_no_model(client: TestClient, backend: FakeLLM) -> None:
    page = client.post("/upload", data=FORM, files=upload(CORPUS.encode()))
    assert page.status_code == 200, page.text
    assert "Recall@k" in page.text
    assert "fixed-120-0-k1" in page.text
    assert backend.requests == []


def test_generating_on_a_chosen_configuration(client: TestClient, backend: FakeLLM) -> None:
    form = {**FORM, "generate": "fixed-400-0-k2"}
    page = client.post("/upload", data=form, files=upload(CORPUS.encode()))
    assert page.status_code == 200, page.text
    assert "Sim, conforme o trecho [1]." in page.text
    assert 0 < len(backend.requests) <= 3 * 2


def test_measuring_retrieval_needs_no_token(client: TestClient, backend: FakeLLM) -> None:
    page = client.post("/upload", data={**FORM, "token": ""}, files=upload(CORPUS.encode()))
    assert page.status_code == 200, page.text
    assert "Recall@k" in page.text
    assert backend.requests == []


def test_generating_without_the_token_is_refused(client: TestClient, backend: FakeLLM) -> None:
    form = {**FORM, "generate": "fixed-400-0-k2", "token": "errado"}
    refused = client.post("/upload", data=form, files=upload(CORPUS.encode()))
    assert refused.status_code == 401
    assert refused.json() == {"error": "access_denied"}
    assert backend.requests == []


def test_a_document_over_the_limit_is_refused(client: TestClient) -> None:
    page = client.post("/upload", data=FORM, files=upload(b"a" * (LIMITS.max_bytes + 1)))
    assert page.status_code == 413
    assert "upload_too_large" in page.text


def test_a_request_declaring_more_than_the_limit_is_refused_unread(client: TestClient) -> None:
    huge = b"a" * (LIMITS.max_bytes * 100)
    page = client.post("/upload", data=FORM, files=upload(huge))
    assert page.status_code == 413
    assert "upload_too_large" in page.text


def test_an_oversized_request_is_refused_before_the_token_is_read(client: TestClient) -> None:
    huge = b"a" * (LIMITS.max_bytes * 100)
    page = client.post("/upload", data={**FORM, "token": "errado"}, files=upload(huge))
    assert page.status_code == 413


def test_the_form_says_what_leaves_the_request(client: TestClient) -> None:
    page = client.get("/upload").text
    assert "não é guardado" in page
    assert "provedor" in page
    assert "cache" in page


def test_evidence_not_in_the_document_names_the_question(client: TestClient) -> None:
    form = {**FORM, "e2": "um trecho que o documento não tem"}
    page = client.post("/upload", data=form, files=upload(CORPUS.encode()))
    assert page.status_code == 422
    assert "evidence_not_found" in page.text
    assert "pergunta 2" in page.text


def test_generating_without_a_provider_key_is_config_missing(tmp_path: Path) -> None:
    keyless = replace(services(tmp_path), llm=None)
    app.dependency_overrides[get_services] = lambda: keyless
    app.dependency_overrides[get_grid] = lambda: make_grid(tmp_path)
    app.dependency_overrides[get_upload_limits] = lambda: LIMITS
    try:
        client = TestClient(app)
        retrieval = client.post("/upload", data=FORM, files=upload(CORPUS.encode()))
        generation = client.post("/upload", data={**FORM, "generate": "fixed-400-0-k2"},
                                 files=upload(CORPUS.encode()))  # fmt: skip
    finally:
        app.dependency_overrides.clear()
    assert retrieval.status_code == 200
    assert generation.status_code == 400
    assert "config_missing" in generation.text


def test_document_and_answer_text_render_as_text(client: TestClient) -> None:
    hostile = "Art. 1. <script>alert(1)</script> O prazo de desistência é de sete dias."
    form = {
        **FORM,
        "e1": "O prazo de desistência é de sete dias",
        "q2": "",
        "generate": "fixed-400-0-k2",
    }  # the chosen configuration shows its passages
    page = client.post("/upload", data=form, files=upload(hostile.encode()))
    assert page.status_code == 200, page.text
    assert "<script>alert(1)</script>" not in page.text
    assert "&lt;script&gt;" in page.text
