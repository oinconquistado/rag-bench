"""The pages' own fonts and theme script: served from the package, under a policy that allows
nothing from another site. Fakes, no network."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ragbench.api import app, get_services
from ragbench.api.upload import get_grid, get_upload_limits
from tests.unit.api.test_api import services
from tests.unit.api.test_upload import LIMITS
from tests.unit.runner.conftest import make_grid


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    shared = services(tmp_path)
    app.dependency_overrides[get_services] = lambda: shared
    app.dependency_overrides[get_grid] = lambda: make_grid(tmp_path)
    app.dependency_overrides[get_upload_limits] = lambda: LIMITS
    yield TestClient(app)
    app.dependency_overrides.clear()


def _policy(html: str) -> dict[str, str]:
    meta = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)
    assert meta, "the page declares its policy"
    return {d.split()[0]: d.strip() for d in meta.group(1).split(";")}


@pytest.mark.parametrize("path", ["/", "/upload"])
def test_the_pages_load_their_fonts_and_script_from_the_site_only(
    client: TestClient, path: str
) -> None:
    page = client.get(path)
    assert page.status_code == 200
    policy = _policy(page.text)
    assert policy["default-src"] == "default-src 'none'"
    assert policy["font-src"] == "font-src 'self'"
    assert policy["script-src"] == "script-src 'self'"
    assert "http" not in " ".join(policy.values())  # no other origin anywhere
    for url in re.findall(r"""(?:src|href)=["']([^"']+)|url\(['"]?([^'")]+)""", page.text):
        target = url[0] or url[1]
        assert not target.startswith(("http:", "https:", "//")), target
    for asset in re.findall(r"/static/[\w./-]+", page.text):
        assert client.get(asset).status_code == 200, asset


@pytest.mark.parametrize("path", ["/", "/upload"])
def test_the_pages_offer_a_theme_switch_with_sun_and_moon(client: TestClient, path: str) -> None:
    page = client.get(path).text
    assert 'role="switch"' in page
    assert 'id="theme"' in page
    assert "icon-sun" in page
    assert "icon-moon" in page
    assert '<script src="/static/theme.js"></script>' in page


@pytest.mark.parametrize(
    ("name", "media"),
    [("fonts/montserrat-700.woff2", "font/woff2"), ("theme.js", "text/javascript")],
)
def test_a_bundled_asset_is_served(client: TestClient, name: str, media: str) -> None:
    response = client.get(f"/static/{name}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media)
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "max-age" in response.headers["cache-control"]
    assert len(response.content) > 0


@pytest.mark.parametrize(
    "name",
    [
        "fonts/nada.woff2",
        "licenses/lora-OFL.txt",
        "..%2F__init__.py",
        "fonts/..%2F..%2Fdeps.py",
        "fonts",
    ],
)
def test_anything_else_under_static_is_not_found(client: TestClient, name: str) -> None:
    response = client.get(f"/static/{name}")
    assert response.status_code == 404
    assert response.json() == {"error": "static_not_found"}
