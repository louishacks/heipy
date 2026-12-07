"""Generic primitives: dated rule tables and the verification kit."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from fractions import Fraction

import pytest

from peritus.errors import ToolError
from peritus.rules import Period, RuleTable, fedlex
from peritus.tools import payroll, vat
from peritus.verify import EXACT, HALF_CENTIME, Tolerance, check, exact, verification

D = dt.date
SRC = fedlex("2009/615", "SR 641.20", "LTVA art. 25", D(2026, 12, 7))


def table() -> RuleTable[str]:
    return RuleTable(
        "test rates",
        checked_on=D(2026, 12, 7),
        periods=[
            Period(D(2018, 1, 1), D(2023, 12, 31), "old", sources=[SRC]),
            Period(D(2024, 1, 1), None, "new", sources=[SRC], notes=["in force"]),
        ],
    )


def test_rule_lookup_by_date() -> None:
    t = table()
    assert t.at(D(2018, 1, 1)).value == "old"
    assert t.at(D(2023, 12, 31)).value == "old"
    rule = t.at(D(2024, 1, 1))
    assert (rule.value, rule.start, rule.end) == ("new", D(2024, 1, 1), None)
    assert rule.notes == ["in force"]
    assert rule.sources[0].period == "2024-01-01 onwards"
    assert t.at(D(2020, 5, 5)).sources[0].period == "2018-01-01 to 2023-12-31"
    assert SRC.period is None  # the shared source is not modified


def test_rule_outside_the_table_and_after_the_check() -> None:
    t = table()
    with pytest.raises(ToolError, match="No pinned test rates for 2017-12-31"):
        t.at(D(2017, 12, 31))
    late = t.at(D(2027, 1, 1))
    assert late.value == "new"
    assert any("last checked on 2026-12-07" in n for n in late.notes)
    assert not any("last checked" in n for n in t.at(D(2026, 12, 7)).notes)


def test_rule_for_a_year() -> None:
    t = RuleTable(
        "params",
        checked_on=D(2026, 12, 7),
        periods=[Period(D(2025, 1, 1), D(2025, 6, 30), 1), Period(D(2025, 7, 1), None, 2)],
    )
    assert t.for_year(2026).value == 2
    with pytest.raises(ToolError, match="change during 2025"):
        t.for_year(2025)


@pytest.mark.parametrize(
    "periods",
    [
        [Period(D(2020, 1, 1), D(2019, 1, 1), 1)],  # ends before it starts
        [Period(D(2020, 1, 1), None, 1), Period(D(2021, 1, 1), None, 2)],  # open then more
        [Period(D(2020, 1, 1), D(2021, 1, 1), 1), Period(D(2021, 1, 1), None, 2)],  # overlap
        [Period(D(2022, 1, 1), None, 1), Period(D(2020, 1, 1), D(2020, 12, 31), 2)],  # unsorted
        [],
    ],
)
def test_rule_table_rejects_bad_periods(periods: list) -> None:
    with pytest.raises(ValueError):
        RuleTable("bad", checked_on=D(2026, 1, 1), periods=periods)


def test_fedlex_source() -> None:
    assert SRC.url == "https://www.fedlex.admin.ch/eli/cc/2009/615/fr"
    assert SRC.dataset_id == "SR 641.20"
    assert SRC.retrieved_at == dt.datetime(2026, 12, 7, tzinfo=dt.UTC)


def test_tools_use_the_tables() -> None:
    assert vat.rules(vat.RulesInput(date=D(2023, 6, 1))).normal_rate == 0.077
    assert vat.rules(vat.RulesInput(date=D(2023, 6, 1))).net_tax_rates == []
    with pytest.raises(ToolError, match="No pinned Swiss payroll parameters for 2024-01-01"):
        payroll.parameters(payroll.ParametersInput(year=2024))
    p2026 = payroll.parameters(payroll.ParametersInput(year=2026))
    assert any("last checked on 2026-12-07" in n for n in p2026.notes)
    assert payroll.parameters(payroll.ParametersInput(year=2025)).notes == []


def test_exact() -> None:
    assert exact(0.1) == Fraction(1, 10)
    assert exact(Decimal("0.081")) == Fraction(81, 1000)
    assert exact("1.5") == Fraction(3, 2)
    assert exact(3) == 3
    with pytest.raises(TypeError):
        exact(True)


def test_tolerance_and_check() -> None:
    assert Tolerance(absolute=0.01, relative=1e-6).limit(1e6) == 1.0
    assert Tolerance(absolute=0.01, relative=1e-6).limit(10) == 0.01
    assert check("x", Fraction(1, 3), 0.33, HALF_CENTIME).ok
    bad = check("x", 100, 100.01, HALF_CENTIME)
    assert not bad.ok and bad.abs_difference == pytest.approx(0.01)
    assert check("x", 2, 2.0, EXACT).ok


def test_verification_combines_checks_and_conditions() -> None:
    ok = check("a", 1, 1, EXACT)
    assert verification([ok], "m").consistent
    assert not verification([ok, check("b", 1, 2, EXACT)], "m").consistent
    v = verification([ok], "m", conditions={"same operation": False, "other": True})
    assert not v.consistent and v.failed_conditions == ["same operation"]
