"""The published report in Postgres: a publish replaces the whole site, and a publish that
fails half-way leaves the previous site whole."""

import psycopg
import pytest

from ragbench.config import Settings
from ragbench.store.pgvector import PgSiteStore

pytestmark = pytest.mark.integration


def test_a_publish_replaces_the_whole_site_or_nothing() -> None:
    site = PgSiteStore(Settings(_env_file=None).database_url)  # type: ignore[call-arg]
    site.replace({"index.html": b"<h1>v1</h1>", "playground.html": b"p"})
    site.replace({"index.html": b"<h1>v2</h1>"})
    assert site.get("index.html") == b"<h1>v2</h1>"
    assert site.get("playground.html") is None
    with pytest.raises(psycopg.errors.NotNullViolation):
        site.replace({"index.html": b"<h1>v3</h1>", "quality.svg": None})  # type: ignore[dict-item]
    assert site.get("index.html") == b"<h1>v2</h1>"
    site.replace({})  # leave no fake report behind in the local database
