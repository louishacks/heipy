"""Normalization, exact calculator and the number check of generated text."""

from __future__ import annotations

import datetime as dt

import pytest

from peritus import normalize
from peritus.errors import ToolError
from peritus.grounding import unsupported_numbers
from peritus.routing import ungrounded_values, unused_numbers
from peritus.tools import calc

REF = dt.date(2026, 5, 14)


def read(text: str) -> list[tuple[str, str]]:
    return [(m.text, m.describe()) for m in normalize.find(text, REF)]


# --------------------------------------------------------------------------- normalize


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "CHF 10'000 à 2,5 %",
            [("CHF 10'000", "10000 CHF"), ("2,5 %", "0.025 (percent as a decimal)")],
        ),
        ("1,5 Mio CHF", [("1,5 Mio CHF", "1500000 CHF")]),
        ("12'000.- CHF", [("12'000.- CHF", "12000 CHF")]),
        ("250 000 franchi", [("250 000 franchi", "250000 CHF")]),
        ("€ 300 und $1,200.50", [("€ 300", "300 EUR"), ("$1,200.50", "1200.5 USD")]),
        ("3 per cento", [("3 per cento", "0.03 (percent as a decimal)")]),
        ("2 Mrd", [("2 Mrd", "2000000000")]),
        ("10,000 people", [("10,000", "10000")]),
        ("31.12.2026", [("31.12.2026", "2026-12-31")]),
        ("1er mars 2026", [("1er mars 2026", "2026-03-01")]),
        ("31. Dezember 2026", [("31. Dezember 2026", "2026-12-31")]),
        ("May 5, 2026", [("May 5, 2026", "2026-05-05")]),
        ("2019-2023", [("2019-2023", "period 2019-01-01 to 2023-12-31")]),
        ("von 2020 bis 2024", [("von 2020 bis 2024", "period 2020-01-01 to 2024-12-31")]),
        ("dal 2018 al 2020", [("dal 2018 al 2020", "period 2018-01-01 to 2020-12-31")]),
        ("Q3 2025", [("Q3 2025", "period 2025-07-01 to 2025-09-30")]),
        ("primo trimestre 2025", [("primo trimestre 2025", "period 2025-01-01 to 2025-03-31")]),
        ("März 2026", [("März 2026", "period 2026-03-01 to 2026-03-31")]),
        ("à la fin du trimestre", [("fin du trimestre", "2026-06-30")]),
        ("Ende des Monats", [("Ende des Monats", "2026-05-31")]),
        ("l'année dernière", [("l'année dernière", "period 2025-01-01 to 2025-12-31")]),
        ("2. Quartal", [("2. Quartal", "period 2026-04-01 to 2026-06-30")]),
        ("CO2 et Q4", []),
        ("2024-2020", [("2024", "2024"), ("2020", "2020")]),  # not a range
        ("31.02.2026", [("31.02", "31.02")]),  # no such date: not read as one
    ],
)
def test_normalize(text: str, expected: list[tuple[str, str]]) -> None:
    assert read(text) == expected


def test_relative_needs_a_reference_and_is_marked() -> None:
    assert normalize.find("fin du trimestre") == []
    (m,) = normalize.find("aujourd'hui", REF)
    assert m.relative and m.date == REF
    assert not normalize.find("31.12.2026", REF)[0].relative


def test_routing_uses_normalized_values() -> None:
    query = "Chiffre d'affaires de 1,5 Mio CHF au taux de 6,2 %"
    inputs = {"turnover_incl_vat": 1_500_000, "net_tax_rate": 0.062}
    assert ungrounded_values(inputs, query, {}) == []
    assert unused_numbers(inputs, query) == []
    assert unused_numbers({"net_tax_rate": 0.062}, query) == [1_500_000]
    # "today" is implied, never a value the user stated
    assert unused_numbers({"amount": 80}, "Ein Produkt kostet heute CHF 80.", REF) == []


def test_expression_inputs_are_grounded() -> None:
    query = "Combien font 8,1 % de CHF 1'249.90, arrondi au centime ?"
    assert ungrounded_values({"expression": "round(1249.90 * 8.1%, 2)"}, query, {}) == []
    assert ungrounded_values({"expression": "101.24"}, query, {}) == ["expression (101.24)"]
    assert unused_numbers({"expression": "101.24"}, query) == [8.1, 1249.9]


# --------------------------------------------------------------------------- calculator


def ev(expression: str, **variables: float) -> calc.CalcResult:
    return calc.evaluate(calc.CalcInput(expression=expression, variables=variables))


@pytest.mark.parametrize(
    ("expression", "fraction"),
    [
        ("0.1 + 0.2", "3/10"),
        ("round(10'000 * (1 + 2.5%)^10, 2)", "256017/20"),  # 12800.85
        ("-2^2", "-4"),
        ("2^-1", "1/2"),
        ("2**3", "8"),
        ("1/3", "1/3"),
        ("min(3, 1, 2) * abs(-4)", "4"),
        ("100 × 8.1% ÷ 2", "81/20"),
        ("round(2.5) + round(-2.5) + round(0.125, 2)", "13/100"),  # half up, away from 0
    ],
)
def test_calc_exact(expression: str, fraction: str) -> None:
    r = ev(expression)
    assert r.exact and r.fraction == fraction
    check = calc.verify(calc.VerifyInput(request=calc.CalcInput(expression=expression), computed=r))
    assert check.consistent


def test_calc_variables_and_approximations() -> None:
    r = ev("(1 + r)^(1/n) - 1", r=0.5, n=3)
    assert not r.exact and r.fraction is None
    assert r.result == pytest.approx(1.5 ** (1 / 3) - 1, abs=1e-15)
    assert ev("sqrt(2)").decimal == "1.414213562373095"
    assert ev("1/3").decimal == "0.333333333333333"


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("__import__('os')", "Unexpected character"),
        ("a.b", "Unexpected character"),
        ("open(1)", "Unknown function"),
        ("x + 1", "Unknown variable 'x'"),
        ("1/0", "Division by zero"),
        ("2^100000", "Exponent larger"),
        ("9^999^999", "too large"),
        ("10 % 3", "Unexpected '3'"),
        ("(" * 50 + "1" + ")" * 50, "nested too deeply"),
        ("-" * 60 + "1", "nested too deeply"),
        ("(-8)^(1/3)", "negative"),
        ("round(1, 0.5)", "whole number"),
        ("1 +", "ends too early"),
        ("", "Empty"),
    ],
)
def test_calc_refuses(expression: str, message: str) -> None:
    with pytest.raises((ToolError, ValueError), match=message):
        calc.evaluate(calc.CalcInput.model_construct(expression=expression, variables={}))


def test_calc_verify_catches_a_wrong_result() -> None:
    req = calc.CalcInput(expression="1/3")
    wrong = ev("1/3").model_copy(update={"result": 0.3334})
    assert not calc.verify(calc.VerifyInput(request=req, computed=wrong)).consistent


def test_calc_variable_names_cannot_shadow_functions() -> None:
    with pytest.raises(ToolError, match="clash"):
        ev("sqrt + 1", sqrt=4)


# --------------------------------------------------------------------------- answer check


DATA = {
    "inputs": {"principal": 10000, "annual_rate": 0.05, "years": 20},
    "calculate": {"result": 26532.977051, "display": "CHF 26'532.98", "date": "2026-12-31"},
}


@pytest.mark.parametrize(
    "text",
    [
        "Après 20 ans à 5 %, le capital atteint CHF 26'532.98.",
        "Le capital atteint environ CHF 26'533.",
        "It grows to CHF 26,532.98 by 31 December 2026, in 3 steps.",
        "Das Kapital von 10'000 Franken wächst auf 26'532.98.",
    ],
)
def test_supported_answers(text: str) -> None:
    assert unsupported_numbers(text, DATA) == []


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("Le capital atteint CHF 26'540.", ["CHF 26'540"]),
        ("Soit un gain de 165,3 %.", ["165,3 %"]),
        ("After 25 years it is CHF 26'532.98.", ["25"]),
        ("Le 30 juin 2027, le capital…", ["30 juin 2027"]),
    ],
)
def test_unsupported_answers(text: str, flagged: list[str]) -> None:
    assert unsupported_numbers(text, DATA) == flagged


def test_request_numbers_are_allowed() -> None:
    assert unsupported_numbers("Pour 15 ans…", DATA) == ["15"]
    assert unsupported_numbers("Pour 15 ans…", DATA, request="sur 15 ans") == []


def test_names_lengths_and_defaults_are_not_unused_values() -> None:
    # Found live (2026-12-07): these requests were sent back for clarification.
    qrr = {"operation": "create_reference", "kind": "qrr", "base": "0" * 21 + "12345"}
    query = (
        f"Chiffre de contrôle de la référence QR dont les 26 premiers chiffres sont {qrr['base']} ?"
    )
    assert unused_numbers(qrr, query) == []
    scor = {"operation": "create_reference", "kind": "scor", "base": "INV2026001"}
    assert unused_numbers(scor, "Check digits of the ISO 11649 reference for INV2026001?") == []
    assert unused_numbers({"rate": 0.081}, "LTVA art. 25: 8,1 %") == []
    salary = {"gross_salary": 6500}
    query = "Salaire brut de CHF 6'500 par mois, 12 salaires"
    assert unused_numbers(salary, query) == [12]
    assert unused_numbers(salary, query, defaults={"salaries_per_year": 12}) == []
    assert unused_numbers({"x": "AB"}, "3 items for AB") == [3]  # short strings don't count


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (2023, dt.date(2023, 12, 31)),
        ("2026", dt.date(2026, 12, 31)),
        ("2026-02", dt.date(2026, 2, 28)),
        ("2024-12", dt.date(2024, 12, 31)),
        ("2026-06-30T12:30:00", dt.date(2026, 6, 30)),
        ("2026-06-30", dt.date(2026, 6, 30)),
    ],
)
def test_lenient_dates(value: object, expected: dt.date) -> None:
    # Found live: a year alone was read by Pydantic as a Unix timestamp and refused.
    from peritus.tools import vat

    assert vat.rules(vat.RulesInput(date=value)).date == expected


def test_answer_check_accepts_what_live_answers_legitimately_wrote() -> None:
    # gdp-01: "CHF 800'337.32 millions" for a value of 800337.32 (in millions)
    assert unsupported_numbers("CHF 800'337.32 millions", {"value": 800337.32}) == []
    # vat-06: a negative result written as a reduction
    assert unsupported_numbers("reduce your VAT by CHF 4'179.19", {"result": -4179.19}) == []
    # une-02: the year before the data, for a year-on-year change
    data = {"years": [{"year": 2023, "change": -0.0845}]}
    assert unsupported_numbers("Compared with 2022, it fell.", data) == []
    assert unsupported_numbers("Compared with 2019, it fell.", data) == ["2019"]


def test_yes_no_digits_are_not_unused_values() -> None:
    # vat-08: "Réponds 1 pour oui, 0 pour non"
    inputs = {"operation": "registration_check", "annual_turnover": 180000}
    assert unused_numbers(inputs, "CHF 180'000 par an. Réponds 1 pour oui, 0 pour non.") == []
