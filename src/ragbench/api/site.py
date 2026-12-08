"""The published report under /site/: read from the site store by exact path, report files
only, with a policy that allows no script (ADR 0013)."""

from functools import lru_cache
from pathlib import PurePosixPath
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from ragbench import factory
from ragbench.config import Settings
from ragbench.errors import RagbenchError
from ragbench.store.site import MEDIA_TYPES, SiteStore

POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'"

router = APIRouter()


@lru_cache(maxsize=1)
def get_site_store() -> SiteStore:
    return factory.open_site_store(Settings())


@router.get("/site/{path:path}")
def site(path: str, store: Annotated[SiteStore, Depends(get_site_store)]) -> Response:
    name = path + "index.html" if path == "" or path.endswith("/") else path
    media = MEDIA_TYPES.get(PurePosixPath(name).suffix)
    body = store.get(name) if media and ".." not in name.split("/") else None
    if body is None:
        raise RagbenchError("site_not_found")
    headers = {"Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff"}
    return Response(body, media_type=media, headers=headers)
