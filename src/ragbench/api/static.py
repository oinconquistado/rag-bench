"""The pages' own assets under /static/: the bundled fonts and the theme script, by exact
name only. Licence texts ship beside them and are not served."""

from pathlib import Path

from fastapi import APIRouter, Response

from ragbench.errors import RagbenchError

ROOT = Path(__file__).parent / "static"
MEDIA_TYPES = {".woff2": "font/woff2", ".js": "text/javascript"}
ASSETS = {
    p.relative_to(ROOT).as_posix(): MEDIA_TYPES[p.suffix]
    for p in ROOT.rglob("*")
    if p.is_file() and p.suffix in MEDIA_TYPES
}
HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=86400"}

router = APIRouter()


@router.get("/static/{name:path}")
def static(name: str) -> Response:
    media = ASSETS.get(name)
    if media is None:
        raise RagbenchError("static_not_found")
    return Response((ROOT / name).read_bytes(), media_type=media, headers=HEADERS)
