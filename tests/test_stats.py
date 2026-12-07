"""Statistics tools and the statistical-analysis skill."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from peritus import Runtime, SkillRegistry
from peritus.errors import ToolError
from peritus.tools import default_registry
from peritus.tools.stats import (
    CORRELATION_NOT_CAUSATION,
    AnalyzeInput,
    StatsResult,
    VerifyInput,
    analyze,
    verify,
)

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "statistical-analysis"
EXAMPLES = sorted((SKILL / "examples").glob("*.json"))


def run(req: dict) -> StatsResult:
    return analyze(AnalyzeInput.model_validate(req))


def test_describe_known_values() -> None:
    r = run({"operation": "describe", "values": [1, 2, 3, 4, 10]})
    assert r.statistics["mean"] == 4.0
    assert r.statistics["median"] == 3.0
    assert r.statistics["std"] == pytest.approx(3.5355339059)
    assert (r.statistics["q1"], r.statistics["q3"]) == (2.0, 4.0)


def test_pearson_matches_reference_and_states_no_causation() -> None:
    r = run({"operation": "correlation", "x": [1, 2, 3, 4, 5, 6], "y": [2, 4, 5, 4, 6, 8]})
    assert r.statistics["r"] == pytest.approx(0.916515139, abs=1e-9)
    assert r.statistics["p_value"] == pytest.approx(0.0101636, abs=1e-6)
    assert CORRELATION_NOT_CAUSATION in r.caveats
    assert r.interpretation[0].startswith("Very strong positive")


def test_spearman_with_ties() -> None:
    req = {
        "operation": "correlation",
        "method": "spearman",
        "x": [1, 2, 2, 4, 5],
        "y": [5, 3, 3, 2, 1],
    }
    r = run(req)
    assert r.statistics["r"] == pytest.approx(-1.0)
    assert "p < 0.0001" in r.interpretation[1]
    assert verify(
        VerifyInput.model_validate({"request": req, "computed": r.model_dump()})
    ).consistent


def test_constant_variable_gives_undefined_correlation() -> None:
    r = run({"operation": "correlation", "x": [1, 1, 1], "y": [1, 2, 3]})
    assert r.statistics["r"] is None
    assert "undefined" in r.interpretation[0]


def test_regression_exact_line() -> None:
    r = run({"operation": "regression", "x": [0, 1, 2, 3], "y": [1, 3, 5, 7]})
    assert r.statistics["slope"] == pytest.approx(2.0)
    assert r.statistics["intercept"] == pytest.approx(1.0)
    assert r.statistics["r_squared"] == pytest.approx(1.0)


def test_regression_on_constant_x_fails_clearly() -> None:
    with pytest.raises(ToolError, match="constant"):
        run({"operation": "regression", "x": [2, 2, 2], "y": [1, 2, 3]})


def test_welch_t_test() -> None:
    r = run(
        {"operation": "compare_means", "a": [5.1, 4.9, 5.3, 5.0], "b": [4.2, 4.5, 4.4, 4.0, 4.6]}
    )
    assert r.statistics["difference"] == pytest.approx(0.735)
    assert r.statistics["p_value"] == pytest.approx(0.001093, abs=1e-6)


@pytest.mark.parametrize(
    "req",
    [
        {"operation": "correlation", "x": [1, 2, 3], "y": [1, 2]},
        {"operation": "correlation", "x": [1, 2], "y": [1, 2]},
        {"operation": "describe", "values": []},
        {"operation": "describe", "values": [1, float("nan")]},
        {"operation": "compare_means", "a": [1], "b": [1, 2]},
    ],
)
def test_invalid_inputs_are_rejected(req: dict) -> None:
    with pytest.raises(ValidationError):
        AnalyzeInput.model_validate(req)


def test_verify_catches_a_wrong_statistic() -> None:
    req = {"operation": "regression", "x": [0, 1, 2, 3], "y": [1, 3, 5, 7]}
    computed = run(req).model_dump()
    computed["statistics"]["slope"] = 2.1
    assert not verify(VerifyInput.model_validate({"request": req, "computed": computed})).consistent


@pytest.mark.parametrize("name", ["input.json", "output.json"])
def test_schemas_match_the_tool_models(name: str) -> None:
    model = AnalyzeInput if name == "input.json" else StatsResult
    assert json.loads((SKILL / "schemas" / name).read_text()) == model.model_json_schema()


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: p.stem)
async def test_skill_examples_run(example: Path) -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    assert rt.validate_skill("statistical-analysis") == []
    result = await rt.run_skill("statistical-analysis", json.loads(example.read_text()))
    assert result.status == "success", result.error
    assert result.outputs["verify"].value["consistent"] is True
