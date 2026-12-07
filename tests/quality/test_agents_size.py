"""Guard: AGENTS.md is loaded whole into every session, so it has a ceiling.

Area detail belongs in docs/system/, not here. Ceiling set in Phase 0 just above
the initial size (282 lines, ~21.5 KB).
"""

from pathlib import Path

AGENTS = Path(__file__).resolve().parents[2] / "AGENTS.md"
MAX_LINES = 300
MAX_BYTES = 24 * 1024


def test_agents_md_stays_under_its_ceiling() -> None:
    text = AGENTS.read_bytes()
    lines = len(text.decode("utf-8").splitlines())
    assert lines <= MAX_LINES, f"AGENTS.md has {lines} lines (max {MAX_LINES})"
    assert len(text) <= MAX_BYTES, f"AGENTS.md has {len(text)} bytes (max {MAX_BYTES})"
