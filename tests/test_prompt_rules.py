"""Prompt rules aimed at failure patterns of Apertus 70B (docs/prompt-rules.md).

These tests check what the model is shown and what the repair message says; whether the
model then makes fewer mistakes can only be measured by a live run.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from heipy import Runtime, SkillRegistry
from heipy.errors import StructuredOutputError
from heipy.models import MockAdapter
from heipy.models.base import Message, ModelRequest, shape_hint
from heipy.routing import EXTRACT_SYSTEM, SELECT_SYSTEM, Router, ungrounded_values, unused_days
from heipy.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"
ALL = {s.name: s for s in SkillRegistry.discover(SKILLS).list()}
TODAY = dt.date(2026, 12, 9)


def test_rules_name_the_patterns_seen() -> None:
    for words in ("never answer", "result", "Fill every field", "enum", "oo for"):
        assert words in EXTRACT_SYSTEM
    assert "checks that document" in SELECT_SYSTEM


async def test_extraction_prompt_lists_operations() -> None:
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
    assert prompt.index("Operations and") < prompt.index("<request>")
    # No example replies: Apertus copied their values (a QR reference base, v2-qr-02).
    assert "539007547034" not in prompt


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


# Silent errors of the run with these prompts (docs/prompt-rules.md, "Run 1"): the
# extractions below are Apertus's, replayed; each is now stopped instead of answered.


def test_a_day_of_the_request_left_out_is_unused() -> None:
    q = "J'ai commencé mon emploi le 01.03.2027, à 5 jours par semaine, j'ai 30 ans."
    skill = ALL["swiss-vacation-days"]
    assert unused_days(skill, {"year": 2027, "days_per_week": 5, "age": 30}, q, TODAY) == [
        "2027-03-01"
    ]
    assert unused_days(skill, {"year": 2027, "start": "2027-03-01", "age": 30}, q, TODAY) == []
    it = "Ho iniziato il 1° luglio 2027, 5 giorni alla settimana, ho 30 anni."
    assert unused_days(skill, {"year": 2027, "age": 30}, it, TODAY) == ["2027-07-01"]
    # A due date and the day after it (late interest from the 25th) count as the same.
    late = ALL["swiss-late-interest"]
    due = "Rechnung über CHF 5'800, am 24. März 2026 fällig, am 02.06.2026 bezahlt."
    held = {"amount": 5800, "start": "2026-03-25", "end": "2026-06-02"}
    assert unused_days(late, held, due, TODAY) == []


def test_parts_of_a_date_do_not_ground_a_number() -> None:
    q = "Ich arbeite seit dem 01.03.2019 im Betrieb. Die Kündigung kam am 15. Januar 2027 an."
    inputs = {"employment_start": "2019-03-01", "notice_received": "2027-01-15", "notice_months": 3}
    assert ungrounded_values(inputs, q, {}, TODAY) == ["notice_months"]


async def test_vacation_without_its_start_date_is_asked_again() -> None:
    q = "J'ai commencé mon emploi le 01.03.2027, à 5 jours par semaine, j'ai 30 ans. Combien de jours de vacances au minimum pour 2027 ?"
    model = MockAdapter([json.dumps({"year": 2027, "days_per_week": 5, "age": 30})] * 4)
    d = await Router(model, today=TODAY).route(
        q, list(ALL.values()), chosen=ALL["swiss-vacation-days"]
    )
    assert d.status == "needs_clarification"
    repair = "\n".join(m.content for m in model.requests[1].messages)
    assert "The request also states 2027-03-01" in repair
