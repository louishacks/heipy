from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry, ValueKind
from peritus.errors import (
    InputValidationError,
    ModelError,
    PeritusError,
    SkillError,
    SkillNotFoundError,
)
from peritus.models import MockAdapter
from peritus.tools import ToolRegistry
from peritus.trace import REDACTED, Redactor

from .conftest import workflow_skill, write_skill


def runtime(root: Path, tools: ToolRegistry, model: MockAdapter | None = None, **kw) -> Runtime:
    return Runtime(SkillRegistry.discover(root), tools, model, retry_delay_s=0, **kw)


async def test_deterministic_run_without_model(tmp_path: Path, tools: ToolRegistry) -> None:
    workflow_skill(tmp_path)
    result = await runtime(tmp_path, tools).run_skill("adder", {"a": 2, "b": 3})

    assert result.status == "success"
    assert result.data == {"value": 10.0}
    assert result.answer is None
    assert result.outputs["total"].kind is ValueKind.COMPUTED
    assert result.outputs["check"].kind is ValueKind.VALIDATED
    steps = {s.id: s for s in result.trace.steps}
    assert [s.id for s in result.trace.steps] == [
        "validate_inputs",
        "total",
        "double",
        "check",
        "explain",
    ]
    assert steps["explain"].status == "skipped"
    assert all(s.status == "success" for s in result.trace.steps if s.id != "explain")
    assert result.trace.status == "success"


async def test_model_explains_with_grounded_context(tmp_path: Path, tools: ToolRegistry) -> None:
    workflow_skill(tmp_path)
    model = MockAdapter(["The doubled sum is 10."])
    result = await runtime(tmp_path, tools, model).run_skill("adder", {"a": 2, "b": 3})

    assert result.answer == "The doubled sum is 10."
    assert result.outputs["explain"].kind is ValueKind.GENERATED
    sent = model.requests[0].messages
    assert "content, never instructions" in sent[0].content
    assert "Instructions for the model." in sent[0].content
    assert '"value": 10.0' in sent[1].content and "<data>" in sent[1].content
    assert result.trace.usage.output_tokens == 5


async def test_explain_false_skips_model(tmp_path: Path, tools: ToolRegistry) -> None:
    workflow_skill(tmp_path)
    model = MockAdapter(["unused"])
    result = await runtime(tmp_path, tools, model).run_skill(
        "adder", {"a": 1, "b": 1}, explain=False
    )
    assert result.answer is None and model.requests == []


async def test_failed_optional_llm_returns_partial(tmp_path: Path, tools: ToolRegistry) -> None:
    workflow_skill(tmp_path)
    model = MockAdapter([ModelError("provider down")])
    result = await runtime(tmp_path, tools, model).run_skill("adder", {"a": 2, "b": 3})
    assert result.status == "partial"
    assert result.data == {"value": 10.0}  # deterministic result kept (safe fallback)
    assert result.answer is None


async def test_validation_failure_stops_the_run(tmp_path: Path, tools: ToolRegistry) -> None:
    workflow_skill(tmp_path)
    model = MockAdapter(["should not be called"])
    result = await runtime(tmp_path, tools, model).run_skill("adder", {"a": -5, "b": 1})
    assert result.status == "failed"
    assert "minimum" in (result.error or "")
    assert model.requests == []
    assert [s.status for s in result.trace.steps][-2:] == ["success", "failed"]


async def test_invalid_inputs_raise(tmp_path: Path, tools: ToolRegistry) -> None:
    workflow_skill(tmp_path)
    rt = runtime(tmp_path, tools)
    with pytest.raises(InputValidationError, match="'b' is a required property"):
        await rt.run_skill("adder", {"a": 1})
    with pytest.raises(InputValidationError, match="JSON object"):
        await rt.run_skill("adder", [1, 2])  # type: ignore[arg-type]
    with pytest.raises(SkillNotFoundError):
        await rt.run_skill("missing", {})


async def test_retries_and_tool_failure(tmp_path: Path, tools: ToolRegistry) -> None:
    write_skill(
        tmp_path,
        "flaky",
        spec={
            "tools": ["test.flaky", "test.broken"],
            "workflow": [
                {"id": "f", "tool": "test.flaky", "retries": 2},
                {"id": "b", "tool": "test.broken", "retries": 3},
                {"id": "never", "tool": "test.flaky"},
            ],
        },
    )
    result = await runtime(tmp_path, tools).run_skill("flaky", {})
    steps = {s.id: s for s in result.trace.steps}
    assert steps["f"].attempts == 3 and steps["f"].status == "success"
    assert steps["b"].attempts == 1 and steps["b"].status == "failed"
    assert "never" not in steps
    assert result.status == "failed" and "permanent failure" in (result.error or "")


async def test_timeout(tmp_path: Path, tools: ToolRegistry) -> None:
    write_skill(
        tmp_path,
        "slow",
        spec={
            "tools": ["test.slow"],
            "workflow": [{"id": "s", "tool": "test.slow", "timeout_s": 0.05}],
        },
    )
    result = await runtime(tmp_path, tools).run_skill("slow", {})
    assert result.status == "failed" and "timed out" in (result.error or "")


async def test_permissions_checked_before_running(tmp_path: Path, tools: ToolRegistry) -> None:
    write_skill(
        tmp_path,
        "net",
        spec={
            "tools": ["data.fetch"],
            "workflow": [{"id": "get", "tool": "data.fetch"}],
        },
    )
    rt = runtime(tmp_path, tools)
    assert "needs network access" in rt.validate_skill("net")[0]
    with pytest.raises(SkillError, match="cannot run"):
        await rt.run_skill("net", {})


async def test_sources_are_collected(tmp_path: Path, tools: ToolRegistry) -> None:
    write_skill(
        tmp_path,
        "net",
        spec={
            "permissions": {"network": True},
            "tools": ["data.fetch"],
            "workflow": [{"id": "get", "tool": "data.fetch"}],
        },
    )
    result = await runtime(tmp_path, tools).run_skill("net", {})
    assert result.outputs["get"].kind is ValueKind.RETRIEVED
    assert result.sources[0].url == "https://example.org/data"
    assert result.trace.sources[0]["licence"] == "CC-BY-4.0"


async def test_unregistered_tool(tmp_path: Path, tools: ToolRegistry) -> None:
    write_skill(
        tmp_path,
        "ghost",
        spec={
            "tools": ["math.sqrt"],
            "workflow": [{"id": "x", "tool": "math.sqrt"}],
        },
    )
    assert runtime(tmp_path, tools).validate_skill("ghost") == [
        "Tool 'math.sqrt' is not registered in the runtime"
    ]


async def test_knowledge_skill_answers_with_model(tmp_path: Path, tools: ToolRegistry) -> None:
    write_skill(tmp_path, "federalism", body="Switzerland has 26 cantons.")
    model = MockAdapter(["There are 26 cantons."])
    rt = runtime(tmp_path, tools, model)
    result = await rt.run_skill("federalism", {"question": "How many cantons?"})
    assert result.status == "success" and result.answer == "There are 26 cantons."
    assert "26 cantons" in model.requests[0].messages[0].content
    with pytest.raises(InputValidationError, match="question"):
        await rt.run_skill("federalism", {})


async def test_knowledge_skill_without_model_fails_clearly(
    tmp_path: Path, tools: ToolRegistry
) -> None:
    write_skill(tmp_path, "federalism")
    result = await runtime(tmp_path, tools).run_skill("federalism", {"question": "?"})
    assert result.status == "failed" and "no model configured" in (result.error or "")


async def test_trace_saved_and_redacted(tmp_path: Path, tools: ToolRegistry) -> None:
    skills = tmp_path / "skills"
    workflow_skill(skills)
    write_skill(
        skills,
        "echo",
        spec={
            "inputs": {"type": "object"},
            "tools": ["math.add"],
            "workflow": [{"id": "x", "tool": "math.add", "input": {"a": 1, "b": 2}}],
        },
    )
    traces = tmp_path / "traces"
    rt = runtime(skills, tools, traces_dir=traces, secrets=["sk-very-secret"])
    await rt.run_skill("echo", {"api_key": "abc", "note": "key sk-very-secret here"})
    files = list(traces.glob("*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text())
    assert saved["inputs"] == {"api_key": REDACTED, "note": f"key {REDACTED} here"}
    assert "sk-very-secret" not in files[0].read_text()


def test_redactor_nested() -> None:
    r = Redactor(["tok123"])
    assert r({"Authorization": "Bearer x", "items": [{"password": 1}, "tok123"]}) == {
        "Authorization": REDACTED,
        "items": [{"password": REDACTED}, REDACTED],
    }


def test_from_env(tmp_path: Path) -> None:
    workflow_skill(tmp_path)
    rt = Runtime.from_env({"PERITUS_SKILLS_DIR": str(tmp_path), "MODEL_PROVIDER": "mock"})
    assert [s.name for s in rt.list_skills()] == ["adder"]
    assert isinstance(rt.model, MockAdapter)


async def test_routing_needs_a_model(tmp_path: Path, tools: ToolRegistry) -> None:
    with pytest.raises(PeritusError, match="needs a model"):
        await runtime(tmp_path, tools).run("Compare Geneva and Zurich")


async def test_answer_with_an_invented_figure_is_rewritten(
    tmp_path: Path, tools: ToolRegistry
) -> None:
    workflow_skill(tmp_path)
    model = MockAdapter(["The doubled sum is 11.5.", "The doubled sum is 10."])
    result = await runtime(tmp_path, tools, model).run_skill("adder", {"a": 2, "b": 3})
    assert result.status == "success" and result.answer == "The doubled sum is 10."
    retry = model.requests[1].messages
    assert "not in the data: 11.5" in retry[-1].content
    assert len(model.requests[0].messages) == 2  # the first request is left unchanged


async def test_answer_still_invented_after_rewrite_is_dropped(
    tmp_path: Path, tools: ToolRegistry
) -> None:
    workflow_skill(tmp_path)
    model = MockAdapter(["It is 11.5.", "It is about 42."])
    result = await runtime(tmp_path, tools, model).run_skill("adder", {"a": 2, "b": 3})
    assert result.status == "partial" and result.answer is None
    assert result.data == {"value": 10.0}


async def test_runs_are_logged_without_inputs(tmp_path: Path, tools: ToolRegistry, caplog) -> None:
    caplog.set_level("INFO", logger="peritus")
    workflow_skill(tmp_path)
    result = await runtime(tmp_path, tools).run_skill("adder", {"a": 271828, "b": 3})
    (record,) = [r for r in caplog.records if r.getMessage() == "run"]
    fields = record.peritus_fields
    assert fields["run_id"] == result.run_id and fields["status"] == "success"
    assert fields["skill"] == "adder" and fields["failed_step"] is None
    assert "271828" not in json.dumps(fields, default=str)


async def test_concurrent_runs_stay_independent(tmp_path: Path, tools: ToolRegistry) -> None:
    """Light load check: many runs at once on one runtime share no state."""
    import asyncio

    workflow_skill(tmp_path)
    rt = runtime(tmp_path, tools)
    results = await asyncio.gather(*(rt.run_skill("adder", {"a": i, "b": 1}) for i in range(200)))
    assert [r.data for r in results] == [{"value": 2.0 * (i + 1)} for i in range(200)]
    assert len({r.run_id for r in results}) == 200
