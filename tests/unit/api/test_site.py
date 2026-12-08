"""The report the eval job published is served under /site/, with a restrictive policy."""

import pytest
from fastapi.testclient import TestClient

from ragbench.api import app
from ragbench.api.site import get_site_store
from ragbench.store.site import MemorySiteStore


@pytest.fixture
def client() -> TestClient:
    site = MemorySiteStore()
    site.replace({"index.html": b"<h1>relatorio</h1>", "quality.svg": b"<svg/>"})
    app.dependency_overrides[get_site_store] = lambda: site
    yield TestClient(app)  # type: ignore[misc]
    app.dependency_overrides.clear()


def test_the_report_index_is_served_with_its_policy(client: TestClient) -> None:
    page = client.get("/site/")
    assert page.status_code == 200
    assert page.text == "<h1>relatorio</h1>"
    assert page.headers["content-type"].startswith("text/html")
    assert "default-src 'none'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"


def test_the_chart_is_served_as_svg(client: TestClient) -> None:
    chart = client.get("/site/quality.svg")
    assert chart.status_code == 200
    assert chart.headers["content-type"].startswith("image/svg+xml")


@pytest.mark.parametrize("path", ["/site/nada.html", "/site/notes.txt", "/site/..%2Findex.html"])
def test_unknown_or_disallowed_paths_are_not_found(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 404
    assert response.json() == {"error": "site_not_found"}


def test_nothing_published_yet_is_not_found() -> None:
    app.dependency_overrides[get_site_store] = MemorySiteStore
    try:
        assert TestClient(app).get("/site/").json() == {"error": "site_not_found"}
    finally:
        app.dependency_overrides.clear()
