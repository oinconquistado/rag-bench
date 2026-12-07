"""The gate runs exactly a tier's steps and reports N/A suites instead of hiding them."""

import pytest

from ragbench import gate
from ragbench.gate import NO_TESTS_COLLECTED, Step


@pytest.fixture(autouse=True)
def smoke_is_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate, "smoke_ready", lambda: None)
    monkeypatch.delenv("CI", raising=False)


def test_a_smoke_that_cannot_run_is_na_locally_and_a_failure_in_ci(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(gate, "smoke_ready", lambda: "no LLM_API_KEY")
    code, ran = run_with({}, "T3")
    assert code == 0
    assert "eval-smoke" not in ran
    assert "eval-smoke (no LLM_API_KEY)" in capsys.readouterr().out
    monkeypatch.setenv("CI", "true")
    code, _ = run_with({}, "T3")
    assert code == 1


def run_with(codes: dict[str, int], tier: str) -> tuple[int, list[str]]:
    ran: list[str] = []

    def fake_run(step: Step) -> int:
        ran.append(step.name)
        return codes.get(step.name, 0)

    return gate.run_tier(tier, fake_run), ran


@pytest.mark.parametrize("tier", ["T0", "T1", "T2", "T3", "T4"])
def test_a_tier_runs_exactly_its_steps_in_order(tier: str) -> None:
    code, ran = run_with({}, tier)
    assert code == 0
    assert ran == [step.name for step in gate.TIERS[tier]]


def test_tiers_are_cumulative_where_the_guide_says_so() -> None:
    names = {tier: [s.name for s in steps] for tier, steps in gate.TIERS.items()}
    assert names["T0"] == ["guards"]
    assert names["T1"][: len(names["T0"])] == names["T0"]
    assert set(names["T1"]) < set(names["T2"])
    assert set(names["T1"]) < set(names["T3"])
    assert set(names["T3"]) < set(names["T4"])
    assert {"actionlint", "pip-audit"} <= set(names["T4"])


def test_a_failing_step_fails_the_gate_but_the_rest_still_run() -> None:
    code, ran = run_with({"ruff-check": 1}, "T1")
    assert code == 1
    assert ran == [step.name for step in gate.TIERS["T1"]]


def test_a_missing_suite_is_reported_not_applicable(capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = run_with({"integration": NO_TESTS_COLLECTED}, "T3")
    assert code == 0
    na_line = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("N/A"))
    assert "integration (no integration tests yet)" in na_line


def test_nothing_affected_under_testmon_passes() -> None:
    code, _ = run_with({"unit-affected": NO_TESTS_COLLECTED}, "T2")
    assert code == 0


def test_an_empty_unit_suite_is_a_failure() -> None:
    code, _ = run_with({"unit-all": NO_TESTS_COLLECTED}, "T3")
    assert code == 1


def test_unknown_tier_is_refused() -> None:
    with pytest.raises(SystemExit):
        gate.main(["--tier", "T9"])
