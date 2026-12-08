"""A deployed API is closed by default: only a configured token lets a request reach the
model. Reading (the form, the runs) stays open."""

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ragbench.api import app, get_runs_dir, get_services
from tests.fakes import FakeLLM
from tests.unit.api.test_api import ASK, TOKEN, services
from tests.unit.runner.conftest import respond


def client_for(tmp_path: Path, token: str | None) -> tuple[TestClient, FakeLLM]:
    backend = FakeLLM(responder=respond)
    shared = replace(services(tmp_path, backend), api_token=SecretStr(token) if token else None)
    app.dependency_overrides[get_services] = lambda: shared
    app.dependency_overrides[get_runs_dir] = lambda: tmp_path / "runs"
    return TestClient(app), backend


@pytest.fixture(autouse=True)
def _clear() -> None:
    yield  # type: ignore[misc]
    app.dependency_overrides.clear()


def test_without_a_configured_token_nothing_reaches_the_model(tmp_path: Path) -> None:
    client, backend = client_for(tmp_path, None)
    assert client.post("/ask", json=ASK, headers={"Authorization": "Bearer x"}).status_code == 401
    form = client.post("/", data={"question": "oi", "config": "400-0-2", "token": ""})
    assert form.status_code == 401
    assert form.json() == {"error": "access_denied"}
    assert backend.requests == []
    assert client.get("/").status_code == 200
    assert client.get("/runs").json() == []


@pytest.mark.parametrize("header", [None, "Bearer errado", "Basic " + TOKEN, TOKEN])
def test_a_wrong_or_missing_token_is_refused(tmp_path: Path, header: str | None) -> None:
    client, backend = client_for(tmp_path, TOKEN)
    headers = {"Authorization": header} if header else {}
    response = client.post("/ask", json=ASK, headers=headers)
    assert response.status_code == 401
    assert response.json() == {"error": "access_denied"}
    assert backend.requests == []


def test_the_right_token_answers_and_is_never_echoed(tmp_path: Path) -> None:
    client, _ = client_for(tmp_path, TOKEN)
    asked = client.post("/ask", json=ASK, headers={"Authorization": f"Bearer {TOKEN}"})
    assert asked.status_code == 200
    page = client.post("/", data={"question": "oi", "config": "400-0-2", "token": TOKEN})
    assert page.status_code == 200
    assert "Resposta" in page.text
    assert TOKEN not in page.text
    wrong = client.post("/", data={"question": "oi", "config": "400-0-2", "token": "errado"})
    assert wrong.status_code == 401


def test_a_same_origin_post_behind_a_proxy_is_not_cross_site(tmp_path: Path) -> None:
    client, _ = client_for(tmp_path, TOKEN)
    headers = {"Origin": "https://rag-bench.up.railway.app", "Host": "rag-bench.up.railway.app",
               "Sec-Fetch-Site": "same-origin"}  # fmt: skip
    page = client.post("/", data={"question": "oi", "config": "400-0-2", "token": TOKEN},
                       headers=headers)  # fmt: skip
    assert page.status_code == 200


def test_a_token_with_accents_is_compared_not_crashed(tmp_path: Path) -> None:
    client, backend = client_for(tmp_path, "senha-com-acentuação")
    wrong = client.post("/", data={"question": "oi", "config": "400-0-2", "token": "é"})
    assert wrong.status_code == 401
    assert backend.requests == []
    right = client.post(
        "/", data={"question": "oi", "config": "400-0-2", "token": "senha-com-acentuação"}
    )
    assert right.status_code == 200


def test_without_a_provider_key_the_api_refuses_and_the_playground_retrieves(
    tmp_path: Path,
) -> None:
    keyless = replace(services(tmp_path), llm=None)
    app.dependency_overrides[get_services] = lambda: keyless
    client = TestClient(app)
    refused = client.post("/ask", json=ASK, headers={"Authorization": f"Bearer {TOKEN}"})
    assert refused.status_code == 400
    assert refused.json() == {"error": "config_missing"}
    page = client.get("/")
    assert page.status_code == 200
    assert 'name="token"' not in page.text  # nothing to protect: no model is called
    assert "só os trechos recuperados" in page.text
    form = client.post("/", data={"question": "posso desistir da compra?", "config": "400-0-2"})
    assert form.status_code == 200
    assert "Trechos recuperados" in form.text
    assert "[1] cdc" in form.text
    assert "<h2>Resposta</h2>" not in form.text
    assert "precisam de uma chave" in form.text


def test_with_a_provider_key_the_playground_asks_for_the_token(tmp_path: Path) -> None:
    client, _ = client_for(tmp_path, TOKEN)
    assert 'name="token"' in client.get("/").text
