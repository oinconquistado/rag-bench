"""Guard: no Python module in src/ or tests/ exceeds the 300-line limit."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAX_LINES = 300


def oversized(root: Path, max_lines: int = MAX_LINES) -> list[str]:
    found = []
    for path in sorted(root.rglob("*.py")):
        lines = len(path.read_text(encoding="utf-8").splitlines())
        if lines > max_lines:
            found.append(f"{path.relative_to(root)}: {lines} lines")
    return found


def test_guard_flags_a_file_over_the_limit(tmp_path: Path) -> None:
    (tmp_path / "big.py").write_text("x = 1\n" * (MAX_LINES + 1))
    (tmp_path / "ok.py").write_text("x = 1\n" * MAX_LINES)
    assert oversized(tmp_path) == [f"big.py: {MAX_LINES + 1} lines"]


def test_no_module_exceeds_the_line_limit() -> None:
    found = oversized(ROOT / "src") + oversized(ROOT / "tests")
    assert not found, f"split these modules (>{MAX_LINES} lines): {found}"
