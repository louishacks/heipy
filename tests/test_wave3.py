"""Wave 3 of the showcase skills (small companies): late interest, audit, depreciation,
break-even. Expected values are worked out by hand in the comments."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry, documents
from peritus.errors import ToolError
from peritus.tools import business, default_registry, ledger, payroll, sme

ROOT = Path(__file__).resolve().parents[1]
SKILLS = SkillRegistry.discover(ROOT / "skills")


def runtime() -> Runtime:
    return Runtime(SKILLS, default_registry(), None, retry_delay_s=0)


# --------------------------------------------------------------------------- late interest


@pytest.mark.parametrize(
    ("fields", "days", "interest"),
    [
        # 1 March to 31 August 2026: 31+30+31+30+31+31 = 184 days; 12,000 x 5 % x 184 / 365
        ({"amount": 12000, "start": "2026-03-01", "end": "2026-08-31"}, 184, 302.47),
        # 30/360: 6 months of 30 days = 180 days; 12,000 x 5 % / 2 = 300
        ({"amount": 12000, "start": "2026-03-01", "end": "2026-08-31", "day_count": "30/360"},
         180, 300.0),
        # a whole leap-free year at 8 % agreed: 365 days, 1,000 x 8 % = 80
        ({"amount": 1000, "start": "2026-01-01", "end": "2026-12-31", "rate": 0.08}, 365, 80.0),
    ],
)  # fmt: skip
def test_late_interest_by_hand(fields: dict[str, object], days: int, interest: float) -> None:
    req = business.InterestRequest.model_validate(fields)
    r = business.late_interest(req)
    assert (r.days, r.interest) == (days, interest)
    assert r.total == round(float(str(fields["amount"])) + interest, 2)
    assert business.verify_interest(
        business.InterestVerifyInput(request=req, computed=r)
    ).consistent


def test_late_interest_refuses_end_before_start() -> None:
    with pytest.raises(ValueError):
        business.InterestRequest(amount=1, start="2026-02-01", end="2026-01-01")


# --------------------------------------------------------------------------- audit


def year(balance: float, revenue: float, jobs: float) -> business.YearFigures:
    return business.YearFigures(balance_sheet_total=balance, revenue=revenue, full_time_jobs=jobs)


@pytest.mark.parametrize(
    ("previous", "last", "audit"),
    [
        (year(25e6, 45e6, 100), year(22e6, 30e6, 260), "ordinary"),  # two and two
        (year(25e6, 45e6, 100), year(10e6, 30e6, 100), "limited"),  # only one year
        (year(3e6, 5e6, 8), year(3.2e6, 5.5e6, 9), "limited, opting out possible"),
        (year(20e6, 40e6, 250), year(20e6, 40e6, 250), "limited"),  # equal is not above
    ],
)
def test_audit_thresholds(
    previous: business.YearFigures, last: business.YearFigures, audit: str
) -> None:
    req = business.AuditRequest(previous_year=previous, last_year=last)
    r = business.audit(req)
    assert r.audit == audit
    assert business.verify_audit(business.AuditVerifyInput(request=req, computed=r)).consistent


def test_listed_company_is_always_audited_ordinarily() -> None:
    req = business.AuditRequest(
        previous_year=year(1, 1, 1), last_year=year(1, 1, 1), listed_or_bonds=True
    )
    assert business.audit(req).audit == "ordinary"


# --------------------------------------------------------------------------- depreciation


def test_vehicle_declining_40_percent() -> None:
    # 50,000 x 40 % = 20,000; 30,000 x 40 % = 12,000; 18,000 x 40 % = 7,200 -> 10,800
    req = business.DepreciationRequest(cost=50000, category="motor_vehicles", years=3)
    r = business.depreciation(req)
    assert [y.depreciation for y in r.schedule] == [20000, 12000, 7200]
    assert r.book_value_end == 10800 and r.rate == 0.4
    assert business.verify_depreciation(
        business.DepreciationVerifyInput(request=req, computed=r)
    ).consistent


def test_straight_line_is_half_the_rate_and_stops_at_zero() -> None:
    # IT 40 % -> 20 % of 10,000 = 2,000 a year, written off after 5 years
    req = business.DepreciationRequest(
        cost=10000, category="it_hardware_software", method="straight_line", years=6
    )
    r = business.depreciation(req)
    assert [y.depreciation for y in r.schedule] == [2000] * 5 + [0]
    assert r.book_value_end == 0


def test_residential_building_with_land_is_one_and_a_half_percent() -> None:
    r = business.depreciation(
        business.DepreciationRequest(cost=1_000_000, category="residential_building_with_land",
                                     years=1)
    )  # fmt: skip
    assert r.result == 15000


def test_depreciation_needs_one_rate() -> None:
    with pytest.raises(ValueError):
        business.DepreciationRequest(cost=1, years=1)
    # The person's own rate wins over the category's normal rate, a useful life over both.
    both = business.DepreciationRequest(cost=1, years=1, rate=0.1, category="motor_vehicles")
    assert both.rate == 0.1 and both.category is None
    life = business.DepreciationRequest(cost=1, years=1, rate=0.1, useful_life=5)
    assert life.rate is None and life.method == "straight_line"


# --------------------------------------------------------------------------- break-even


def test_break_even_by_hand() -> None:
    # margin 80 - 50 = 30; 120,000 / 30 = 4,000 units = CHF 320,000;
    # at 5,000 units: profit 5,000 x 30 - 120,000 = 30,000, safety margin 1,000 / 5,000
    req = business.BreakEvenRequest(
        fixed_costs=120000, price=80, variable_cost=50, expected_units=5000
    )
    r = business.break_even(req)
    assert (r.break_even_units, r.break_even_revenue) == (4000, 320000)
    assert (r.profit_at_expected, r.safety_margin) == (30000, 0.2)
    assert business.verify_break_even(
        business.BreakEvenVerifyInput(request=req, computed=r)
    ).consistent


def test_break_even_rounds_units_up_and_refuses_no_margin() -> None:
    r = business.break_even(business.BreakEvenRequest(fixed_costs=100, price=7, variable_cost=4))
    assert r.break_even_units_rounded_up == 34  # 100 / 3 = 33.3
    with pytest.raises(ToolError):
        business.break_even(business.BreakEvenRequest(fixed_costs=1, price=5, variable_cost=5))


# --------------------------------------------------------------------------- leasing


def test_leasing_against_a_loan() -> None:
    # loan: 36,000 at 5 %/12 over 48 months -> 829.05 a month (annuity formula);
    # loan cost 4,000 + 48 x 829.05... - 16,000; leasing cost 4,000 + 48 x 450 = 25,600
    req = sme.LeasingRequest(price=40000, down_payment=4000, monthly_lease=450, months=48,
                             residual_value=16000, loan_rate=0.05)  # fmt: skip
    r = sme.leasing(req)
    assert r.loan_payment == 829.05 and r.leasing_cost == 25600
    assert r.loan_cost == 27794.62 and r.cheaper == "leasing"
    assert 0.0151 < r.leasing_effective_rate < 0.0153
    assert sme.verify_leasing(sme.LeasingVerifyInput(request=req, computed=r)).consistent


def test_leasing_without_interest_has_a_zero_rate() -> None:
    # 12 x 1,000 repays exactly 12,000: rate 0
    req = sme.LeasingRequest(price=12000, monthly_lease=1000, months=12, loan_rate=0)
    r = sme.leasing(req)
    assert abs(r.leasing_effective_rate) < 1e-6 and r.loan_payment == 1000
    assert r.cheaper == "equal"


# --------------------------------------------------------------------------- cash flow


def test_cash_flow_by_hand() -> None:
    # +30,000 - 25,000 - 4,000 = +1,000 a month; VAT 9,000 in months 3, 6, 9, 12
    # closing 20,000 + 12,000 - 36,000 = -4,000; month 12: 20,000 + 12,000 - 36,000
    req = sme.CashFlowRequest(
        start="2027-01-01",
        opening_balance=20000,
        items=[
            sme.CashItem(label="Sales", amount=30000, direction="in"),
            sme.CashItem(label="Salaries", amount=25000, direction="out"),
            sme.CashItem(label="Rent", amount=4000, direction="out"),
            sme.CashItem(label="VAT", amount=9000, direction="out", first_month=3,
                         every_months=3),
        ],
    )  # fmt: skip
    r = sme.cash_flow(req)
    assert [m.closing for m in r.months][:3] == [21000, 22000, 14000]
    assert r.closing_balance == -4000 and r.negative_months == ["2027-12"]
    assert (r.total_inflows, r.total_outflows) == (360000, 384000)
    assert sme.verify_cash_flow(sme.CashFlowVerifyInput(request=req, computed=r)).consistent


def test_cash_flow_months_run_into_the_next_year() -> None:
    req = sme.CashFlowRequest(
        start="2026-11-15",
        opening_balance=0,
        items=[sme.CashItem(label="Bonus", amount=100, direction="in", every_months=12)],
    )
    r = sme.cash_flow(req)
    assert r.months[0].month == "2026-11" and r.months[2].month == "2027-01"
    assert r.total_inflows == 100


# --------------------------------------------------------------------------- legal forms


@pytest.mark.parametrize(
    ("founders", "capital", "revenue", "possible", "register"),
    [
        (1, 0, 50_000, ["sole_proprietorship"], "voluntary"),
        (1, 25_000, 100_000, ["sole_proprietorship", "gmbh"], "required"),  # CO 931: >= 100k
        (2, 30_000, 0, ["general_partnership", "gmbh"], "voluntary"),
        (3, 60_000, 0, ["general_partnership", "gmbh", "ag"], "voluntary"),
    ],
)
def test_legal_forms(
    founders: int, capital: float, revenue: float, possible: list[str], register: str
) -> None:
    req = sme.LegalFormRequest(founders=founders, capital=capital, revenue=revenue)
    r = sme.legal_forms(req)
    assert r.possible_forms == possible
    assert r.forms[0].commercial_register == register
    assert sme.verify_legal_forms(sme.LegalFormVerifyInput(request=req, computed=r)).consistent


def test_legal_form_articles_exist_in_the_code_snapshot() -> None:
    from peritus.law import article

    req = sme.LegalFormRequest(founders=2)
    for form in sme.legal_forms(req).forms:
        for number in form.articles:
            assert article("CO", number, "fr").text


# --------------------------------------------------------------------------- payslips


def test_payslips_of_a_team_by_hand() -> None:
    # 2027: AHV/IV/EO 5.3 %, ALV 1.1 %, NBU 1.2 % as given; BVG age 35: 10 % / 2 of the
    # coordinated salary 72,000 - 26,880 = 45,120 -> 2,256 a year = 188 a month.
    # Anna: 6,000 - 318 - 66 - 72 - 188 = 5,356.
    # Marc (24, 13 salaries): 4,500 - 238.50 - 49.50 - 54 - 0 (no BVG credit below 25) = 4,158
    params = payroll.parameters(payroll.ParametersInput(year=2027))
    req = payroll.BatchRequest(
        year=2027,
        employees=[
            payroll.Employee(name="Anna", gross_salary=6000, age=35),
            payroll.Employee(name="Marc", gross_salary=4500, age=24, salaries_per_year=13),
        ],
        accident_nonoccupational_rate=0.012,
    )
    r = payroll.batch(payroll.BatchInput(request=req, parameters=params))
    assert [s.net_per_salary for s in r.payslips] == [5356, 4158]
    assert r.total_gross_annual == 72000 + 58500
    assert payroll.verify_batch(
        payroll.BatchVerifyInput(request=req, parameters=params, computed=r)
    ).consistent


async def test_payslips_csv_fills_the_table_without_a_model() -> None:
    csv = b"name;gross_salary;age;salaries_per_year\nAnna;6000;35;12\nMarc;4500;24;13\n"
    doc = documents.read_document("team.csv", csv)
    draft = await runtime().prefill_document(doc, skill="swiss-payroll-batch")
    rows = draft.values["employees"]
    assert [(r["name"], r["gross_salary"], r["age"]) for r in rows] == [
        ("Anna", 6000, 35),
        ("Marc", 4500, 24),
    ]


# --------------------------------------------------------------------------- ledger

BANK = (
    "Datum;Text;Kategorie;Betrag\n"
    "05.01.2027;Kunde A;Verkauf;1'200.50\n"
    "12.01.2027;Miete;Miete;-2'000.00\n"
    "03.02.2027;Kunde B;Verkauf;3'400.00\n"
    "15.02.2027;Lohn;Personal;-2'500.00\n"
    "xx;unreadable;;12\n"
)


def test_ledger_summary_by_hand() -> None:
    # January: +1,200.50 -2,000 = -799.50; February: +3,400 -2,500 = +900; net 100.50
    req = ledger.LedgerRequest(text=BANK)
    r = ledger.summary(req)
    assert [(m.month, m.net) for m in r.months] == [("2027-01", -799.5), ("2027-02", 900)]
    assert (r.total_inflows, r.total_outflows, r.net) == (4600.5, 4500, 100.5)
    assert r.categories[0].category == "Verkauf" and r.categories[0].total == 4600.5
    assert r.skipped_rows == 1 and r.columns["amount"] == "Betrag"
    assert ledger.verify(ledger.LedgerVerifyInput(request=req, computed=r)).consistent


def test_ledger_debit_and_credit_columns_with_decimal_commas() -> None:
    text = "date;libellé;débit;crédit\n2027-03-01;Vente;;1000,50\n2027-03-02;Achat;250,25;\n"
    r = ledger.summary(ledger.LedgerRequest(text=text))
    assert (r.total_inflows, r.total_outflows, r.net) == (1000.5, 250.25, 750.25)
    assert "category" not in r.columns


def test_ledger_without_a_date_column_asks_for_it() -> None:
    with pytest.raises(ToolError, match="date_column"):
        ledger.summary(ledger.LedgerRequest(text="a;b\n1;2\n"))


# --------------------------------------------------------------------------- skills

MODELS = {
    "swiss-late-interest": (business.InterestRequest, business.InterestResult),
    "swiss-audit-requirement": (business.AuditRequest, business.AuditResult),
    "swiss-depreciation": (business.DepreciationRequest, business.DepreciationResult),
    "break-even": (business.BreakEvenRequest, business.BreakEvenResult),
    "leasing-or-loan": (sme.LeasingRequest, sme.LeasingResult),
    "cash-flow-forecast": (sme.CashFlowRequest, sme.CashFlowResult),
    "swiss-legal-forms": (sme.LegalFormRequest, sme.LegalFormResult),
    "swiss-payroll-batch": (payroll.BatchRequest, payroll.BatchResult),
    "accounting-export-summary": (ledger.LedgerRequest, ledger.LedgerResult),
}


@pytest.mark.parametrize("skill", sorted(MODELS))
def test_schemas_match_the_tool_models(skill: str) -> None:
    for name, model in zip(("input.json", "output.json"), MODELS[skill], strict=True):
        on_disk = json.loads((ROOT / "skills" / skill / "schemas" / name).read_text())
        assert on_disk == model.model_json_schema(), name


EXAMPLES = sorted(p for s in MODELS for p in (ROOT / "skills" / s / "examples").glob("*.json"))


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: f"{p.parent.parent.name}/{p.stem}")
async def test_skill_runs_without_a_model(example: Path) -> None:
    result = await runtime().run_skill(example.parent.parent.name, json.loads(example.read_text()))
    assert result.status == "success", result.error
