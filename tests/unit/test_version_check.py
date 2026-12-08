"""A measurement change must bump METRICS_VERSION and log it in the measurement changelog."""

from ragbench.version_check import MEASUREMENT_PATHS, check

README_V1 = "## Measurement changelog\n\n- METRICS_VERSION 1: first.\n\n## Lessons learned\n"
README_V2 = README_V1.replace(
    "- METRICS_VERSION 1", "- METRICS_VERSION 2: judge.\n- METRICS_VERSION 1"
)


def test_a_change_outside_the_measurement_needs_nothing() -> None:
    assert check(["src/ragbench/cli.py", "README.md"], "1", "1", README_V1) == []


def test_a_measurement_change_without_a_bump_is_refused() -> None:
    problems = check(["src/ragbench/prompts/judge_x.txt"], "1", "1", README_V1)
    assert problems
    assert "METRICS_VERSION" in problems[0]


def test_a_bump_without_a_changelog_line_is_refused() -> None:
    problems = check(["src/ragbench/metrics/judge.py"], "1", "2", README_V1)
    assert problems
    assert "changelog" in problems[0]


def test_a_bumped_and_logged_change_passes() -> None:
    assert check(["data/golden/cdc.yaml"], "1", "2", README_V2) == []


def test_the_measurement_covers_what_moves_a_number() -> None:
    for path in ["src/ragbench/chunking.py", "src/ragbench/ingest.py", "src/ragbench/retrieval.py",
                 "src/ragbench/generate.py", "src/ragbench/golden.py", "src/ragbench/embeddings.py",
                 "src/ragbench/prompts/generate_system.txt", "src/ragbench/metrics/retrieval.py",
                 "data/golden/cdc.yaml", "data/corpus/cdc.txt",
                 "src/ragbench/runner/units.py", "src/ragbench/runner/stage1.py"]:  # fmt: skip
        assert any(path.startswith(prefix) for prefix in MEASUREMENT_PATHS), path
