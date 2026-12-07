"""Guard: the database driver and the model SDK are each reachable from one module only.

psycopg lives in ragbench/store/pgvector.py, which calls the guard before connecting;
the openai SDK lives in ragbench/embeddings.py (and ragbench/llm.py once it exists).
"""

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "ragbench"
ALLOWED = {
    "psycopg": {"store/pgvector.py"},
    "pgvector": {"store/pgvector.py"},
    "openai": {"embeddings.py", "llm.py"},
}


def importers(package: str) -> set[str]:
    pattern = re.compile(rf"^\s*(import|from)\s+{package}\b", re.MULTILINE)
    return {
        p.relative_to(SRC).as_posix()
        for p in SRC.rglob("*.py")
        if pattern.search(p.read_text(encoding="utf-8"))
    }


def test_driver_and_sdk_are_confined() -> None:
    for package, allowed in ALLOWED.items():
        assert importers(package) <= allowed, f"{package} imported outside {allowed}"


def test_the_pgvector_store_connects_only_through_the_guard() -> None:
    source = (SRC / "store" / "pgvector.py").read_text(encoding="utf-8")
    assert source.count("psycopg.connect(") == 1
    connect_at = source.index("psycopg.connect(")
    assert "check_database_url(" in source[:connect_at]
