"""Guard: HTML sinks are allowlisted. Autoescape is on; `|safe` and `Markup` appear only
in the places listed here (none today)."""

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "ragbench"
ALLOWED: set[str] = set()
SINK = re.compile(r"\|\s*safe\b|\bMarkup\b|autoescape\s*=\s*False|\{%\s*autoescape\s+false")


def test_no_unlisted_html_sink() -> None:
    found = {
        p.relative_to(SRC).as_posix()
        for p in SRC.rglob("*")
        if p.suffix in {".py", ".j2", ".html"} and SINK.search(p.read_text(encoding="utf-8"))
    }
    assert found <= ALLOWED, f"unlisted HTML sinks: {sorted(found - ALLOWED)}"


def test_every_jinja_environment_autoescapes() -> None:
    for path in SRC.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"Environment\(", source):
            call = source[match.start() : source.find("\n    )", match.start())]
            assert "autoescape=True" in call, path
