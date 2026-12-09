"""Prompt rules aimed at failure patterns of Apertus 70B (docs/prompt-rules.md).

These tests check what the model is shown and what the repair message says; whether the
model then makes fewer mistakes can only be measured by a live run.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from heipy import Runtime, SkillRegistry
from heipy.errors import StructuredOutputError
from heipy.models import MockAdapter
from heipy.models.base import Message, ModelRequest, shape_hint
from heipy.routing import EXTRACT_SYSTEM, SELECT_SYSTEM, example_inputs
from heipy.skills import load_skill
from heipy.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"
ALL = [load_skill(d) for d in sorted(SKILLS.iterdir()) if (d / "SKILL.md").exists()]


def _skill(name: str):  # type: ignore[no-untyped-def]
    return next(s for s in ALL if s.name == name)


@pytest.mark.parametrize("skill", ALL, ids=lambda s: s.name)
def test_examples_shown_to_the_model_are_valid_inputs(skill) -> None:  # type: ignore[no-untyped-def]
    for example in example_inputs(skill):
        assert not list(Draft202012Validator(skill.input_schema).iter_errors(example))
        assert not set(example) & set(skill.spec.documents.values())


def test_examples_cover_different_operations() -> None:
    ops = [e["operation"] for e in example_inputs(_skill("iban-check"))]
    assert len(ops) == len(set(ops)) >= 2


def test_rules_name_the_patterns_seen() -> None:
    for words in ("never answer", "result", "Leave out every field", "enum", "oo for"):
        assert words in EXTRACT_SYSTEM
    assert "checks that document" in SELECT_SYSTEM


async def test_extraction_prompt_lists_operations_and_examples() -> None:
    extracted = {"operation": "iban", "iban": "CH93 0076 2011 6238 5295 7"}
    model = MockAdapter(
        [
            json.dumps({"skill": "iban-check", "confidence": "high", "reason": "t"}),
            json.dumps(extracted),
            "Valid.",
        ]
    )
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0)
    await rt.run("Is the IBAN CH93 0076 2011 6238 5295 7 valid?")
    prompt = next(
        r.messages[1].content for r in model.requests if r.messages[0].content == EXTRACT_SYSTEM
    )
    assert "Operations and their fields (* = required):\n- iban(iban*" in prompt
    assert "their values are not the user's" in prompt
    # the request comes after the schema notes
    assert prompt.index("Valid replies") < prompt.index("<request>")


SCHEMA = {
    "oneOf": [
        {
            "type": "object",
            "properties": {"operation": {"const": "iban"}, "iban": {"type": "string"}},
            "required": ["operation", "iban"],
            "additionalProperties": False,
        },
        {
            "type": "object",
            "properties": {"operation": {"const": "bic"}, "bic": {"type": "string"}},
            "required": ["operation", "bic"],
            "additionalProperties": False,
        },
    ]
}


def test_shape_hint_names_outputs_and_the_operation_fields() -> None:
    hint = shape_hint({"operation": "iban", "valid": True}, SCHEMA)
    assert "Remove valid" in hint
    assert "Operation iban takes only these fields (* = required): operation*, iban*" in hint
    assert shape_hint({"operation": "iban", "iban": "x"}, SCHEMA).startswith("Operation iban")
    assert shape_hint("not an object", SCHEMA) == ""
    assert shape_hint({"result": 2000}, {"type": "object"}) == ""


async def test_repair_message_carries_the_hint() -> None:
    m = MockAdapter(['{"operation": "iban", "valid": true}', '{"operation": "iban", "iban": "x"}'])
    req = ModelRequest(messages=[Message(role="user", content="IBAN x valid?")])
    out = await m.generate_structured(req, SCHEMA)
    assert out.attempts == 2
    assert "Remove valid" in m.requests[1].messages[-1].content


async def test_repair_without_json_keeps_the_plain_message() -> None:
    m = MockAdapter(["yes", "yes", "yes"])
    req = ModelRequest(messages=[Message(role="user", content="?")])
    with pytest.raises(StructuredOutputError):
        await m.generate_structured(req, SCHEMA)
    assert "Remove" not in m.requests[1].messages[-1].content
