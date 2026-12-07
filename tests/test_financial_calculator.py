"""End-to-end tests of the financial-calculator skill with the real tool registry."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from peritus import Runtime, SkillRegistry, ValueKind
from peritus.cli import app
from peritus.errors import InputValidationError
from peritus.models import MockAdapter
from peritus.tools import ToolRegistry, default_registry, finance
from peritus.tools.finance import CalculateInput, FinanceResult

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
SKILL = SKILLS / "financial-calculator"
EXAMPLES = sorted((SKILL / "examples").glob("*.json"))


def runtime(model: MockAdapter | None = None, tools: ToolRegistry | None = None) -> Runtime:
    return Runtime(
        SkillRegistry.discover(SKILLS), tools or default_registry(), model, retry_delay_s=0
    )


def test_skill_is_valid() -> None:
    rt = runtime()
    skill = rt.get_skill("financial-calculator")
    assert skill.level.value == "workflow" and skill.version == "0.2.0"
    assert rt.validate_skill("financial-calculator") == []


@pytest.mark.parametrize(
    ("name", "model"), [("input.json", CalculateInput), ("output.json", FinanceResult)]
)
def test_schemas_match_the_tool_models(name: str, model: type) -> None:
    on_disk = json.loads((SKILL / "schemas" / name).read_text())
    assert on_disk == model.model_json_schema(), (
        f"schemas/{name} is out of date: regenerate it from {model.__name__}.model_json_schema()"
    )


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: p.stem)
async def test_examples_run_deterministically(example: Path) -> None:
    inputs = json.loads(example.read_text())
    result = await runtime().run_skill("financial-calculator", inputs)
    assert result.status == "success", result.error
    assert result.data["operation"] == inputs["operation"]
    assert result.outputs["calculate"].kind is ValueKind.COMPUTED
    assert result.outputs["verify"].kind is ValueKind.VALIDATED
    assert result.outputs["verify"].value["consistent"] is True
    assert result.answer is None
    assert result.sources == []  # nothing retrieved: all values are computed


async def test_known_value_and_trace() -> None:
    result = await runtime().run_skill(
        "financial-calculator",
        {
            "operation": "compound_interest",
            "principal": 10_000,
            "annual_rate": 0.05,
            "years": 20,
        },
    )
    assert result.data["result"] == 26_532.98
    assert [(s.id, s.status) for s in result.trace.steps] == [
        ("validate_inputs", "success"),
        ("calculate", "success"),
        ("check_output", "success"),
        ("verify", "success"),
        ("check_consistency", "success"),
        ("explain", "skipped"),
    ]


async def test_explanation_is_grounded_in_computed_values() -> None:
    model = MockAdapter(["After 20 years, 10,000 CHF grows to 26,532.98 CHF."])
    result = await runtime(model).run_skill(
        "financial-calculator",
        {
            "operation": "compound_interest",
            "principal": 10_000,
            "annual_rate": 0.05,
            "years": 20,
        },
    )
    assert result.status == "success"
    assert result.answer and "26,532.98" in result.answer
    system, user = model.requests[0].messages
    assert "Never recompute" in system.content
    assert "26532.98" in user.content  # the computed value is in the data block
    assert model.requests[0].temperature == 0


async def test_model_failure_keeps_the_deterministic_result() -> None:
    model = MockAdapter([TimeoutError(), TimeoutError()])
    result = await runtime(model).run_skill(
        "financial-calculator",
        {
            "operation": "present_value",
            "future_value": 10_000,
            "annual_rate": 0.05,
            "years": 10,
        },
    )
    assert result.status == "partial"
    assert result.data["result"] == 6_139.13 and result.answer is None
    explain = result.trace.steps[-1]
    assert explain.status == "failed" and explain.attempts == 2  # one retry


async def test_inconsistent_calculation_fails_the_run() -> None:
    """If the calculator were wrong, the independent check must stop the run."""
    tools = ToolRegistry()

    @tools.tool("finance.calculate")
    def bad_calculate(p: CalculateInput) -> FinanceResult:
        return finance.calculate(p).model_copy(update={"result": 1.0})

    tools.tool("finance.verify", kind=ValueKind.VALIDATED)(finance.verify)
    model = MockAdapter(["must not be called"])
    result = await runtime(model, tools).run_skill(
        "financial-calculator",
        {
            "operation": "compound_interest",
            "principal": 10_000,
            "annual_rate": 0.05,
            "years": 20,
        },
    )
    assert result.status == "failed"
    assert "check_consistency" in [s.id for s in result.trace.steps if s.status == "failed"]
    assert model.requests == []


async def test_bad_inputs() -> None:
    rt = runtime()
    with pytest.raises(InputValidationError):
        await rt.run_skill("financial-calculator", {"operation": "compound_interest"})
    with pytest.raises(InputValidationError):  # 5 instead of 0.05
        await rt.run_skill(
            "financial-calculator",
            {
                "operation": "compound_interest",
                "principal": 1,
                "annual_rate": 5,
                "years": 1,
            },
        )
    # Cross-field rule only the tool knows: reported as a failed run, not a crash.
    result = await rt.run_skill(
        "financial-calculator",
        {
            "operation": "inflation_adjustment",
            "amount": 1,
            "annual_inflation_rate": 0.02,
        },
    )
    assert result.status == "failed" and "annual_inflation_rate and years" in result.error


def test_cli_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_PROVIDER", "none")
    monkeypatch.delenv("PERITUS_TRACES_DIR", raising=False)
    out = CliRunner().invoke(
        app,
        [
            "run",
            "financial-calculator",
            "--input",
            str(ROOT / "examples/compound-interest.json"),
            "--skills-dir",
            str(SKILLS),
        ],
    )
    assert out.exit_code == 0, out.stderr
    assert json.loads(out.stdout)["data"]["result"] == 26_532.98
