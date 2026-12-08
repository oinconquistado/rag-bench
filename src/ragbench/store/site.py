"""The published report, kept in Postgres: the eval service builds it on its own volume and
the API serves it (ADR 0013). A publish replaces the whole site at once."""

from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

SITE_TABLE = "rb_site"
MEDIA_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".md": "text/markdown; charset=utf-8",
}


class SiteStore(Protocol):
    def replace(self, files: Mapping[str, bytes]) -> None: ...

    def get(self, path: str) -> bytes | None: ...


class MemorySiteStore:
    def __init__(self) -> None:
        self._files: dict[str, bytes] = {}

    def replace(self, files: Mapping[str, bytes]) -> None:
        self._files = dict(files)

    def get(self, path: str) -> bytes | None:
        return self._files.get(path)


def site_files(site_dir: Path) -> dict[str, bytes]:
    """The report's files under `site_dir`, by relative path; anything else is left out."""
    return {
        p.relative_to(site_dir).as_posix(): p.read_bytes()
        for p in sorted(site_dir.rglob("*"))
        if p.is_file() and p.suffix in MEDIA_TYPES
    }
