"""Step kinds of community skills: conditions, brackets, lookups, dates, rounding, messages.

Every expected value is worked out by hand in the comment next to it. The rates and scales
below are test data, not real Swiss values."""

from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from heipy import community
from heipy.errors import ToolError
from heipy.tools.formula import FormulaInput, VerifyInput, add_months, evaluate_on, verify

TODAY = dt.date(2026, 12, 8)
SRC = {
    "url": "https://www.fedlex.admin.ch/eli/cc/63/837_843_843/fr",
    "institution": "Fedlex",
    "title": "Test source",
}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(community, "_today", lambda: TODAY)


def run(steps: list[dict[str, Any]], values: dict[str, Any], **extra: Any) -> Any:
    params = FormulaInput.model_validate(
        {"values": values, "formulas": steps, "checked_on": "2026-12-01"} | extra
    )
    result = evaluate_on(params, TODAY)
    v = verify(VerifyInput(request=params, computed=result))
    assert v.consistent, v
    return result


def value(steps: list[dict[str, Any]], values: dict[str, Any], **extra: Any) -> Any:
    line = run(steps, values, **extra).results[-1]
    return line.date if line.date else line.value


# ------------------------------------------------------------------ the engine

CONDITION = {
    "name": "contribution",
    "label": "Contribution",
    "kind": "condition",
    "cases": [{"when": [{"left": "salary", "op": ">", "right": "22680"}], "then": "salary * 10%"}],
    "otherwise": "0",
}


def test_condition() -> None:
    assert value([CONDITION], {"salary": 30000}) == 3000  # 30'000 x 10 %
    assert value([CONDITION], {"salary": 20000}) == 0
    assert value([CONDITION], {"salary": 22680}) == 0  # > is strict


def test_condition_any_and_is() -> None:
    step = {
        "name": "fee",
        "label": "Fee",
        "kind": "condition",
        "cases": [
            {
                "when": [
                    {"left": "status", "op": "is", "right": "student"},
                    {"left": "age", "op": "<", "right": "18"},
                ],
                "match": "any",
                "then": "0",
            }
        ],
        "otherwise": "50",
    }
    choices = {"status": {"student": 1, "worker": 2}}
    keys = {"status": "choice"}
    assert value([step], {"status": "student", "age": 30}, choices=choices, keys=keys) == 0
    assert value([step], {"status": "worker", "age": 16}, choices=choices, keys=keys) == 0
    assert value([step], {"status": "worker", "age": 30}, choices=choices, keys=keys) == 50


def brackets(mode: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "name": "tax",
        "label": "Tax",
        "kind": "brackets",
        "of": "income",
        "mode": mode,
        "brackets": [{"start": "2026-01-01", "source": SRC, "rows": rows}],
    }


PROGRESSIVE = brackets(
    "progressive",
    [{"up_to": 10000, "rate": 0}, {"up_to": 50000, "rate": 0.1}, {"rate": 0.2}],
)


def test_brackets_progressive() -> None:
    # 10'000 at 0 + 40'000 at 10 % + 10'000 at 20 % = 6'000
    assert value([PROGRESSIVE], {"income": 60000}) == 6000
    assert value([PROGRESSIVE], {"income": 30000}) == 2000  # 20'000 at 10 %
    assert value([PROGRESSIVE], {"income": 5000}) == 0
    result = run([PROGRESSIVE], {"income": 60000})
    assert result.rules[0].name == "tax" and result.sources[0].url == SRC["url"]


def test_brackets_step() -> None:
    step = brackets("step", [{"up_to": 50000, "amount": 50}, {"amount": 100, "rate": 0.01}])
    assert value([step], {"income": 50000}) == 50  # upper limit included
    assert value([step], {"income": 60000}) == 700  # 100 + 1 % of 60'000


def test_brackets_rows_checked() -> None:
    with pytest.raises(ValueError, match="no upper limit"):
        run([brackets("step", [{"up_to": 10, "amount": 1}])], {"income": 1})
    with pytest.raises(ValueError, match="increase"):
        run([brackets("step", [{"up_to": 10}, {"up_to": 5}, {}])], {"income": 1})


LOOKUP = {
    "name": "rate",
    "label": "Rate",
    "kind": "lookup",
    "by": "where",
    "unit": "ratio",
    "table": [{"start": "2026-01-01", "source": SRC, "values": {"VD": 0.5, "ZH": 0.3}}],
}


def test_lookup_by_canton_and_postcode() -> None:
    assert value([LOOKUP], {"where": "vd"}, keys={"where": "canton"}) == 0.5
    assert value([LOOKUP], {"where": 8001}, keys={"where": "postcode"}) == 0.3  # Zürich
    assert value([LOOKUP], {"where": 1003}, keys={"where": "postcode"}) == 0.5  # Lausanne
    with pytest.raises(ToolError, match="no value for 'GE'"):
        run([LOOKUP], {"where": "GE"}, keys={"where": "canton"})
    other = LOOKUP | {"fallback": 0.1}
    assert value([other], {"where": "GE"}, keys={"where": "canton"}) == 0.1
    with pytest.raises(ToolError, match="postal code"):
        run([LOOKUP], {"where": 1}, keys={"where": "postcode"})


def date_step(op: str, **over: Any) -> dict[str, Any]:
    unit = "date" if op.startswith("add") else "days"
    return {"name": "d", "label": "D", "kind": "date", "op": op, "start": "a", "unit": unit} | over


DATES = {"dates": ["a", "b"]}


def test_dates_between() -> None:
    days = date_step("days_between", end="b")
    assert value([days], {"a": "2026-01-01", "b": "2026-03-01"}, **DATES) == 59  # 31 + 28
    months = date_step("months_between", end="b", unit="months")
    assert value([months], {"a": "2026-01-31", "b": "2026-02-28"}, **DATES) == 1
    assert value([months], {"a": "2026-01-31", "b": "2026-02-27"}, **DATES) == 0
    years = date_step("years_between", end="b", unit="years")
    # 29 Feb 2020 + 72 months = 28 Feb 2026
    assert value([years], {"a": "2020-02-29", "b": "2026-02-28"}, **DATES) == 6
    assert value([years], {"a": "2020-03-01", "b": "2026-02-28"}, **DATES) == 5


def test_dates_add_and_working_days() -> None:
    add = date_step("add_months", amount="1")
    assert value([add], {"a": "2026-01-31"}, **DATES) == dt.date(2026, 2, 28)
    add = date_step("add_days", amount="n * 7")
    assert value([add], {"a": "2026-12-24", "n": 2}, **DATES) == dt.date(2027, 1, 7)
    # 21-31 Dec 2026 in Vaud: 9 weekdays, minus Christmas (Friday 25) = 8
    count = date_step("working_days", end="b", canton="VD")
    assert value([count], {"a": "2026-12-21", "b": "2026-12-31"}, **DATES) == 8
    # Thursday 24 Dec + 1 working day: 25 is Christmas, then the weekend -> Monday 28
    later = date_step("add_working_days", amount="1", canton="where")
    got = value([later], {"a": "2026-12-24", "where": "VD"}, keys={"where": "canton"}, **DATES)
    assert got == dt.date(2026, 12, 28)
    assert run([later], {"a": "2026-12-24", "where": "VD"}, keys={"where": "canton"}, **DATES)
    assert add_months(dt.date(2024, 1, 31), 1) == dt.date(2024, 2, 29)


def test_date_step_then_count() -> None:
    steps = [
        date_step("add_months", name="end", amount="3"),
        date_step("days_between", end="end"),
    ]
    assert value(steps, {"a": "2026-01-15"}, **DATES) == 90  # 15 Jan to 15 Apr


def test_round_to_five_centimes() -> None:
    step = {"name": "x", "label": "X", "expression": "amount", "unit": "CHF", "round_to": 0.05}
    assert value([step], {"amount": 10.024}) == 10.0
    assert value([step], {"amount": 10.025}) == 10.05  # half up
    assert value([step], {"amount": 10.074}) == 10.05


def test_messages_and_summary() -> None:
    result = run(
        [CONDITION | {"unit": "CHF"}],
        {"salary": 20000},
        messages=[
            {
                "when": [{"left": "salary", "op": "<=", "right": "22680"}],
                "level": "warning",
                "text": {"fr": "Sous le seuil"},
            },
            {"when": [{"left": "salary", "op": ">", "right": "22680"}], "text": {"fr": "Non"}},
        ],
        summary={"fr": "Pour {salary} CHF : {contribution}."},
    )
    assert [m.text for m in result.messages] == [{"fr": "Sous le seuil"}]
    assert result.summary == {"fr": "Pour 20000 CHF : CHF 0.00."}


# ------------------------------------------------------------------ community files


def skill(**over: Any) -> dict[str, Any]:
    """A skill written in French only, with a canton, a condition, a lookup and a date."""
    data: dict[str, Any] = {
        "format": 1,
        "name": "test-steps",
        "category": "work",
        "owner": "octocat",
        "checked_on": "2026-12-01",
        "review_by": "2027-12-01",
        "title": {"fr": "Essai des étapes"},
        "description": {"fr": "Un skill d'essai avec toutes les sortes d'étapes."},
        "inputs": [
            {"name": "salary", "type": "number", "unit": "CHF", "label": {"fr": "Salaire"}},
            {"name": "canton", "type": "canton", "label": {"fr": "Canton"}},
            {"name": "start", "type": "date", "label": {"fr": "Début"}},
        ],
        "formulas": [
            {
                "name": "rate",
                "label": {"fr": "Taux"},
                "kind": "lookup",
                "by": "canton",
                "unit": "ratio",
                "table": [{"start": "2026-01-01", "source": SRC, "values": {"VD": 0.1, "ZH": 0.2}}],
            },
            {
                "name": "due",
                "label": {"fr": "Montant"},
                "kind": "condition",
                "unit": "CHF",
                "round_to": 0.05,
                "cases": [
                    {
                        "when": [{"left": "salary", "op": ">", "right": "1000"}],
                        "then": "salary * rate",
                    }
                ],
                "otherwise": "0",
            },
            {
                "name": "pay_by",
                "label": {"fr": "Payer d'ici"},
                "kind": "date",
                "op": "add_working_days",
                "start": "start",
                "amount": "10",
                "canton": "canton",
                "unit": "date",
            },
        ],
        "messages": [
            {
                "when": [{"left": "canton", "op": "is", "right": "ZH"}],
                "text": {"fr": "Taux zurichois"},
            }
        ],
        "summary": {"fr": "À payer : {due} d'ici au {pay_by}."},
        "tests": [
            {
                # 5'432.10 x 20 % = 1'086.42 -> 1'086.40 (5 centimes)
                # 10 working days after Mon 7 Dec 2026 in Zurich: 8-11, 14-18, 21 Dec
                "name": "Zurich",
                "inputs": {"salary": 5432.10, "canton": "ZH", "start": "2026-12-07"},
                "expect": {"due": 1086.40, "pay_by": "2026-12-21"},
            }
        ],
    }
    data.update(over)
    return copy.deepcopy(data)


def test_one_language_is_enough() -> None:
    report = community.check(skill(), today=TODAY)
    assert report.ok, report.errors
    assert report.tests[0].ok
    assert any("not yet written in de, it, en" in w.message for w in report.warnings)
    files = community.build(community.parse_draft(skill())[0])  # type: ignore[arg-type]
    assert "Essai des étapes" in files["translations.yaml"]
    assert "Zürich" in files["translations.yaml"] or "Zurich" in files["translations.yaml"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda d: d["formulas"][1]["cases"][0]["when"][0].update(left="wage"), "unknown names"),
        (lambda d: d["messages"][0]["when"][0].update(right="XX"), "not an option"),
        (lambda d: d["messages"][0]["when"][0].update(left="salary"), "not a choice"),
        (lambda d: d["formulas"][0].update(by="salary"), "not a choice"),
        (lambda d: d["formulas"][0]["table"][0]["values"].update(XX=1), "'XX' is not an option"),
        (lambda d: d["formulas"][2].update(start="due"), "not a date input"),
        (lambda d: d["formulas"][2].update(canton="Vaud"), "canton code"),
        (lambda d: d["formulas"][2].pop("amount"), "needs an amount"),
        (lambda d: d["formulas"][1].update(expression=None, cases=[]), "needs cases"),
        (lambda d: d.update(summary={"fr": "Total {nothing}"}), "unknown value"),
        (lambda d: d["formulas"][0]["table"][0]["source"].update(url="https://x.com"), "official"),
        (lambda d: d["tests"][0]["expect"].update(pay_by="2026-12-22"), "expected 2026-12-22"),
        (lambda d: d.update(reference_date="salary"), "must be a date input"),
    ],
)
def test_checks_of_steps(change: Any, expected: str) -> None:
    data = skill()
    change(data)
    report = community.check(data, today=TODAY)
    found = [f"{e.where}: {e.message}" for e in report.errors]
    assert any(expected in e for e in found), found


def test_preview() -> None:
    out = community.preview(skill(), {"salary": 2000, "canton": "VD", "start": "2026-12-07"})
    assert out["ok"] and out["verified"]
    result = out["result"]
    assert [line["display"] for line in result["results"]] == [
        "10 %",
        "CHF 200.00",  # 2'000 x 10 %
        "2026-12-21",
    ]
    assert result["summary"] == {"fr": "À payer : CHF 200.00 d'ici au 2026-12-21."}
    assert result["messages"] == []
    missing = community.preview(skill(), {"canton": "VD"})
    assert not missing["ok"] and "salary" in missing["errors"][0]["message"]
    partial = {k: v for k, v in skill().items() if k in ("inputs", "formulas")}
    assert community.preview(partial, {"salary": 1, "canton": "ZH", "start": "2026-12-07"})["ok"]
    bad = community.preview({"inputs": []}, {})
    assert not bad["ok"]
    far = community.preview(skill(), {"salary": 1, "canton": "VD", "start": "9999-12-30"})
    assert not far["ok"] and "out of range" in far["errors"][0]["message"]


def test_preview_endpoint(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from heipy import Runtime, SkillRegistry
    from heipy.api import create_app
    from heipy.tools import default_registry

    rt = Runtime(SkillRegistry(tmp_path), default_registry(), retry_delay_s=0)
    client = TestClient(create_app(rt))
    r = client.post(
        "/community/preview",
        json={"draft": skill(), "values": {"salary": 2000, "canton": "VD", "start": "2026-12-07"}},
    )
    assert r.status_code == 200 and r.json()["ok"]


def test_preview_runs_a_draft_being_written() -> None:
    draft = skill()
    draft["formulas"][0]["table"][0]["source"] = {"url": "", "institution": "", "title": ""}
    draft["formulas"][1]["label"] = {"fr": ""}
    out = community.preview(draft, {"salary": 2000, "canton": "VD", "start": "2026-12-07"})
    assert out["ok"], out
    assert not community.check(draft, today=TODAY).ok  # the real check still asks for them


def test_main_result() -> None:
    out = community.preview(
        skill(main="due"), {"salary": 2000, "canton": "VD", "start": "2026-12-07"}
    )
    assert out["result"]["display"] == "CHF 200.00" and out["result"]["result"] == 200
    bad = community.check(skill(main="nothing"), today=TODAY)
    assert any("main result" in e.message for e in bad.errors)


def test_skill_with_steps_runs_in_the_runtime(tmp_path: Path) -> None:
    import asyncio

    import yaml

    from heipy import Runtime, SkillRegistry
    from heipy.tools import default_registry

    (tmp_path / "community").mkdir()
    data = skill(main="due")
    (tmp_path / "community" / "test-steps.yaml").write_text(yaml.safe_dump(data), "utf-8")
    reg = SkillRegistry.discover(tmp_path)
    assert not reg.errors, reg.errors
    rt = Runtime(reg, default_registry(), retry_delay_s=0)
    r = asyncio.run(
        rt.run_skill("test-steps", {"salary": 5432.10, "canton": "ZH", "start": "2026-12-07"})
    )
    assert r.status == "success", r.error
    assert r.data["display"] == "CHF 1'086.40"
    assert r.data["summary"] == {"fr": "À payer : CHF 1'086.40 d'ici au 2026-12-21."}
    assert r.data["messages"] == [{"level": "info", "text": {"fr": "Taux zurichois"}}]
    assert r.outputs["verify"].value["consistent"] is True
    assert r.sources[0].url == SRC["url"]
