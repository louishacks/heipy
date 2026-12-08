"""Symbolic maths (SymPy) and physics formulas. Expected values are worked out by hand in
the comments, not taken from the tools."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from peritus import Runtime, SkillRegistry
from peritus.errors import ToolError
from peritus.tools import default_registry, physics, symbolic

ROOT = Path(__file__).resolve().parents[1]
SKILLS = SkillRegistry.discover(ROOT / "skills")


def solve(*equations: str, unknowns: list[str] | None = None) -> symbolic.SolveResult:
    params = symbolic.SolveInput(equations=list(equations), unknowns=unknowns)
    result = symbolic.solve(params)
    check = symbolic.verify_solve(symbolic.SolveVerifyInput(request=params, computed=result))
    assert check.consistent, check
    return result


def calculus(**request: Any) -> symbolic.CalculusResult:
    result = symbolic.calculus(symbolic.CalculusInput.model_validate(request))
    check = symbolic.verify_calculus(
        symbolic.CalculusVerifyInput.model_validate({"request": request, "computed": result})
    )
    assert check.consistent, check
    assert check.checks or check.failed_conditions == []
    return result


def decimals(result: symbolic.SolveResult) -> list[float | None]:
    return [s.decimal for s in result.solutions]


# --------------------------------------------------------------------------- parser


@pytest.mark.parametrize(
    "text",
    [
        "__import__('os')",
        "x.__class__",
        "lambda: 1",
        "eval(x)",
        "sympify(x)",
        "x; y",
        "open('f')",
        "x[0]",
        "Symbol('x')",
        "xy + 1",  # a product must be written x*y
        "log(x)",  # ln(x) or log(x, 10): "log" alone is ambiguous
        "1 2",
    ],
)
def test_parser_refuses_anything_outside_the_grammar(text: str) -> None:
    with pytest.raises(ToolError):
        symbolic.parse(text)


def test_parser_reads_school_notation() -> None:
    # implicit products, superscripts, typographic minus and root sign
    assert symbolic.parse("2x² − 3x") == symbolic.parse("2*x^2 - 3*x")
    assert symbolic.parse("3(x+1)(x-1)") == symbolic.parse("3*(x+1)*(x-1)")
    assert symbolic.parse("√2 x") == symbolic.parse("sqrt(2)*x")
    assert symbolic.parse("2**3") == symbolic.parse("2^3")


def test_sympy_never_reads_text() -> None:
    """sympify/parse_expr call eval: the module must not use them."""
    source = (ROOT / "src/peritus/tools/symbolic.py").read_text(encoding="utf-8")
    for name in ("sympify(", "parse_expr(", "lambdify(", "eval(", "exec("):
        assert name not in source.replace("_no_equals(", ""), name


def test_limits_refuse_runaway_inputs() -> None:
    with pytest.raises(ToolError, match="Exponent"):
        solve("x = 9^999")
    with pytest.raises(ToolError, match="longer"):
        symbolic.parse("x+" * 200 + "1")
    with pytest.raises(ToolError, match="nested"):
        symbolic.parse("(" * 40 + "x" + ")" * 40)


def test_slow_computation_is_stopped_and_the_worker_restarts() -> None:
    hard = {"operation": "integral", "expression": "e^(x^2)*sin(x)^3*ln(x)*tan(x)^2"}
    with pytest.raises(ToolError, match="stopped"):
        symbolic.WORKER.run("calculus", hard, time_limit=0.05)
    assert decimals(solve("x + 1 = 3")) == [2]


# --------------------------------------------------------------------------- equations


def test_quadratic_with_steps() -> None:
    # 2x^2 - 3x - 5 = 0: discriminant 9 + 40 = 49, x = (3 ± 7) / 4 = -1 or 5/2
    r = solve("2x^2 - 3x - 5 = 0")
    assert (r.kind, r.degree, r.discriminant) == ("polynomial", 2, 49)
    assert [s.exact for s in r.solutions] == ["-1", "5/2"]
    assert any("Discriminant" in s for s in r.steps)


def test_irrational_and_complex_roots() -> None:
    # x^2 = 2: ±sqrt(2); x^2 + 1 = 0: ±i, no real solution
    assert [s.exact for s in solve("x^2 = 2").solutions] == ["-sqrt(2)", "sqrt(2)"]
    r = solve("x^2 + 1 = 0")
    assert r.solution_sets == 0 and r.complex_solutions == ["x = -I", "x = I"]


def test_rational_equation_excludes_the_pole() -> None:
    # x/(x-1) = 1/(x-1): x = 1 would solve the numerator but is excluded
    r = solve("x/(x - 1) = 1/(x - 1)")
    assert r.solution_sets == 0 and r.excluded == ["1"]


def test_systems() -> None:
    # x + y = 10, x - y = 2: 2x = 12
    r = solve("x + y = 10", "x - y = 2")
    assert [(s.variable, s.decimal) for s in r.solutions] == [("x", 6), ("y", 4)]
    # circle and line: x + y = 7 and x^2 + y^2 = 25 give (3, 4) and (4, 3)
    r = solve("x^2 + y^2 = 25", "x + y = 7")
    assert r.solution_sets == 2


def test_parameters_and_unknowns() -> None:
    # a*x + b = 0 for x: x = -b/a
    r = solve("a*x + b = 0", unknowns=["x"])
    assert [s.exact for s in r.solutions] == ["-b/a"] and r.solutions[0].decimal is None
    with pytest.raises(ToolError, match="name the unknown"):
        solve("a*x + b = 0")


def test_transcendental_and_periodic() -> None:
    assert decimals(solve("2^x = 8")) == [3]  # 2^3 = 8
    assert solve("ln(x) = 2").solutions[0].exact == "exp(2)"
    r = solve("sin(x) = 0")  # x = n*pi, checked by substituting n = -1..2
    assert r.infinite and r.general_solution and r.general_solution.endswith("(n integer)")


def test_no_and_every_solution() -> None:
    assert solve("x + 1 = x").solution_sets == 0
    assert solve("2(x + 1) = 2x + 2").infinite


def test_a_wrong_solution_is_caught() -> None:
    params = symbolic.SolveInput(equations=["2x = 6"])
    good = symbolic.solve(params)
    bad = good.model_copy(
        update={"solutions": [symbolic.Root(set=1, variable="x", exact="4", decimal=4)]}
    )
    check = symbolic.verify_solve(symbolic.SolveVerifyInput(request=params, computed=bad))
    assert not check.consistent


# --------------------------------------------------------------------------- calculus


def test_derivatives() -> None:
    # (x^3 - 2x + sin x)' = 3x^2 - 2 + cos x; (e^(2x))'' = 4 e^(2x)
    assert calculus(operation="derivative", expression="x^3 - 2x + sin(x)").result == (
        "3*x^2 + cos(x) - 2"
    )
    assert calculus(operation="derivative", expression="e^(2x)", order=2).result == ("4*exp(2*x)")


def test_integrals() -> None:
    # ∫ 3x^2 + 1 = x^3 + x; ∫_0^3 x^2 = 27/3 = 9; ∫_0^∞ e^-x = 1; ∫ 1/x = ln x
    assert calculus(operation="integral", expression="3x^2 + 1").result == "x^3 + x"
    r = calculus(operation="integral", expression="x^2", lower="0", upper="3")
    assert r.decimal == 9
    assert calculus(operation="integral", expression="e^(-x)", lower="0", upper="oo").decimal == 1
    assert calculus(operation="integral", expression="1/x").result == "ln(x)"


def test_limits() -> None:
    # sin x / x -> 1; (x^2 - 4)/(x - 2) -> 4; (1 + 1/n)^n -> e; 1/x -> +oo from the right
    assert calculus(operation="limit", expression="sin(x)/x", point="0").decimal == 1
    assert calculus(operation="limit", expression="(x^2-4)/(x-2)", point="2").decimal == 4
    r = calculus(operation="limit", expression="(1+1/n)^n", point="oo")
    assert r.decimal == pytest.approx(math.e)
    r = calculus(operation="limit", expression="1/x", point="0", direction="right")
    assert r.result == "oo" and r.decimal is None


def test_a_wrong_derivative_is_caught() -> None:
    request = {"operation": "derivative", "expression": "x^3"}
    good = symbolic.calculus(symbolic.CalculusInput.model_validate(request))
    bad = good.model_copy(update={"result": "3*x^2 + 1"})
    check = symbolic.verify_calculus(
        symbolic.CalculusVerifyInput.model_validate({"request": request, "computed": bad})
    )
    assert not check.consistent


# --------------------------------------------------------------------------- physics


def physics_run(**request: Any) -> physics.PhysicsResult:
    params = physics.PhysicsInput.model_validate(request)
    result = physics.compute(params)
    assert physics.verify(physics.VerifyInput(request=params, computed=result)).consistent
    return result


def test_free_fall_both_ways() -> None:
    # h = 9.81 * 3^2 / 2 = 44.145 m; t = sqrt(2 * 45 / 9.81) = 3.0289 s
    r = physics_run(formula="free_fall_distance", known={"t": {"value": 3, "unit": "s"}})
    assert r.magnitude == pytest.approx(44.145) and r.assumed
    r = physics_run(formula="free_fall_distance", known={"h": {"value": 45, "unit": "m"}})
    assert r.magnitude == pytest.approx(math.sqrt(90 / 9.81)) and r.solved == "t = sqrt(2*h/g)"


def test_units_are_converted() -> None:
    # E = 240 kJ, m = 1200 kg: v = sqrt(2 * 240000 / 1200) = 20 m/s = 72 km/h
    r = physics_run(
        formula="kinetic_energy",
        known={"m": {"value": 1200, "unit": "kg"}, "E": {"value": 240, "unit": "kJ"}},
        unit="km/h",
    )
    assert (r.magnitude, r.magnitude_si, r.unit) == (pytest.approx(72), pytest.approx(20), "km/h")
    # 230 V / 46 Ω = 5 A = 5000 mA
    r = physics_run(
        formula="ohm", known={"U": {"value": 230}, "R": {"value": 46, "unit": "kΩ"}}, unit="mA"
    )
    assert r.magnitude == pytest.approx(5)  # 230 V / 46'000 Ω = 0.005 A


def test_physics_refuses_unclear_requests() -> None:
    with pytest.raises(ToolError, match="not a unit of"):
        physics_run(formula="ohm", known={"U": {"value": 230, "unit": "kg"}, "R": {"value": 4}})
    with pytest.raises(ToolError, match="but one"):
        physics_run(formula="ohm", known={"U": {"value": 230}})
    with pytest.raises(ToolError, match="has no"):
        physics_run(formula="ohm", known={"U": {"value": 1}, "R": {"value": 1}, "x": {"value": 1}})


# --------------------------------------------------------------------------- skills

MODELS = {
    "equation-solver": (symbolic.SolveInput, symbolic.SolveResult),
    "calculus": (symbolic.CalculusInput, symbolic.CalculusResult),
    "physics-formulas": (physics.PhysicsInput, physics.PhysicsResult),
}


@pytest.mark.parametrize("skill", sorted(MODELS))
def test_schemas_match_the_tool_models(skill: str) -> None:
    for name, model in zip(("input.json", "output.json"), MODELS[skill], strict=True):
        on_disk = json.loads((ROOT / "skills" / skill / "schemas" / name).read_text("utf-8"))
        assert on_disk == model.model_json_schema(), name


EXAMPLES = sorted(p for s in MODELS for p in (ROOT / "skills" / s / "examples").glob("*.json"))


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: f"{p.parent.parent.name}/{p.stem}")
async def test_skill_runs_without_a_model(example: Path) -> None:
    runtime = Runtime(SKILLS, default_registry(), None, retry_delay_s=0)
    result = await runtime.run_skill(
        example.parent.parent.name, json.loads(example.read_text("utf-8"))
    )
    assert result.status == "success", result.error
