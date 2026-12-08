"""The published report: only report files are taken, and a publish replaces the whole site."""

from pathlib import Path

from ragbench.store.site import MemorySiteStore, site_files


def test_only_report_files_are_taken_from_a_built_site(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<p>oi</p>", encoding="utf-8")
    (tmp_path / "quality.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "summary.md").write_text("# r", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    (tmp_path / "run.py").write_text("x", encoding="utf-8")
    assert sorted(site_files(tmp_path)) == ["index.html", "quality.svg", "summary.md"]


def test_a_publish_replaces_the_whole_site() -> None:
    site = MemorySiteStore()
    site.replace({"index.html": b"old", "playground.html": b"old"})
    site.replace({"index.html": b"new"})
    assert site.get("index.html") == b"new"
    assert site.get("playground.html") is None
