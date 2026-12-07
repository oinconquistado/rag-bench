"""The database guard: only local targets, unless a host is named explicitly."""

import pytest

from ragbench.config import IndexConfig
from ragbench.store.guard import DatabaseTargetRefused, check_database_url, check_table_name
from ragbench.store.pgvector import PgVectorStore

REMOTE = "postgresql://rb:rb@db.example.com:5432/rb"


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://rb:rb@localhost:5432/rb",
        "postgresql://rb:rb@127.0.0.1/rb",
        "postgresql://rb:rb@postgres:5432/rb",
        "postgresql:///rb",
    ],
)
def test_local_targets_are_accepted(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAGBENCH_ALLOW_DB_HOST", raising=False)
    check_database_url(url)


def test_a_remote_database_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAGBENCH_ALLOW_DB_HOST", raising=False)
    with pytest.raises(DatabaseTargetRefused, match=r"db\.example\.com"):
        check_database_url(REMOTE)


def test_a_remote_host_hidden_in_the_query_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAGBENCH_ALLOW_DB_HOST", raising=False)
    with pytest.raises(DatabaseTargetRefused):
        check_database_url("postgresql://rb@localhost/rb?host=db.example.com")


@pytest.mark.parametrize("value", ["1", "true", "yes", "db.example"])
def test_a_truthy_value_does_not_unlock(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAGBENCH_ALLOW_DB_HOST", value)
    with pytest.raises(DatabaseTargetRefused):
        check_database_url(REMOTE)


def test_naming_the_host_unlocks_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAGBENCH_ALLOW_DB_HOST", "db.example.com")
    check_database_url(REMOTE)


def test_the_pgvector_store_is_refused_before_any_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RAGBENCH_ALLOW_DB_HOST", raising=False)
    with pytest.raises(DatabaseTargetRefused):
        PgVectorStore(REMOTE)


def test_table_names_are_owned_by_prefix() -> None:
    index = IndexConfig(chunk_size=500, overlap=200, embedding_model="intfloat/e5")
    name = index.table_name
    assert name.startswith("rb_fixed_500_200_")
    assert name != IndexConfig(chunk_size=500, overlap=200, embedding_model="other").table_name
    check_table_name(name)
    for bad in ["users", "rb_x; drop table users", "RB_X", "rb_"]:
        with pytest.raises(DatabaseTargetRefused):
            check_table_name(bad)
