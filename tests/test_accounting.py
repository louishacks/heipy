"""Accounting pack: swiss-vat, swiss-payroll and swiss-qr-bill.

Expected values are worked out by hand from the official rules (see each comment), not
taken from the tools.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

import pytest
from stdnum.ch import esr

from peritus import Runtime, SkillRegistry, ValueKind
from peritus.errors import ToolError
from peritus.models import MockAdapter
from peritus.tools import ToolRegistry, default_registry, payments, payroll, vat

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
PACK = ["swiss-vat", "swiss-payroll", "swiss-qr-bill"]


def runtime(model: MockAdapter | None = None, tools: ToolRegistry | None = None) -> Runtime:
    return Runtime(
        SkillRegistry.discover(SKILLS), tools or default_registry(), model, retry_delay_s=0
    )


# --------------------------------------------------------------------------- VAT


def vat_calc(request: dict, day: str = "2026-06-30") -> vat.VatResult:
    rules = vat.rules(vat.RulesInput(date=dt.date.fromisoformat(day)))
    params = vat.CalculateInput.model_validate({"request": request, "rules": rules})
    result = vat.calculate(params)
    check = vat.verify(vat.VerifyInput(request=params.request, rules=rules, computed=result))
    assert check.consistent, check
    return result


def test_vat_rates_by_date() -> None:
    r2026 = vat.rules(vat.RulesInput(date=dt.date(2026, 6, 30)))
    assert (r2026.normal_rate, r2026.reduced_rate, r2026.accommodation_rate) == (
        0.081,
        0.026,
        0.038,
    )
    assert len(r2026.net_tax_rates) == 10 and r2026.sources[0].dataset_id == "SR 641.20"
    r2023 = vat.rules(vat.RulesInput(date=dt.date(2023, 12, 31)))
    assert (r2023.normal_rate, r2023.reduced_rate, r2023.accommodation_rate) == (
        0.077,
        0.025,
        0.037,
    )
    assert r2023.net_tax_rates == []  # pinned only from 2025
    # the special accommodation rate is limited to 2027 (art. 25 al. 4 LTVA)
    assert vat.rules(vat.RulesInput(date=dt.date(2028, 1, 1))).accommodation_rate is None
    with pytest.raises(ToolError, match="2018-01-01"):
        vat.rules(vat.RulesInput(date=dt.date(2017, 12, 31)))
    late = vat.rules(vat.RulesInput(date=dt.date(2026, 12, 31)))
    assert any("8.5 %" in n for n in late.notes)


@pytest.mark.parametrize(
    ("request_", "day", "expected"),
    [
        ({"operation": "add_vat", "amount": 1000}, "2026-06-30", 1081.00),
        ({"operation": "add_vat", "amount": 1000}, "2023-06-30", 1077.00),
        # 54.80 x 0.026 / 1.026 = 1.3887
        ({"operation": "extract_vat", "amount": 54.8, "category": "reduced"}, "2026-01-05", 1.39),
        # 250 x 0.038 = 9.50 -> 259.50
        ({"operation": "add_vat", "amount": 250, "category": "accommodation"}, "2026-08-01", 259.5),
        # 120000 x 0.081/1.081 + 30000 x 0.026 - 4200 = 8991.67 + 780 - 4200
        (
            {
                "operation": "effective_method",
                "sales": [
                    {"amount": 120000},
                    {"amount": 30000, "category": "reduced", "includes_vat": False},
                ],
                "input_tax": 4200,
            },
            "2026-09-30",
            5571.67,
        ),
        # 210000 x 0.053
        (
            {
                "operation": "net_tax_rate_method",
                "turnover_incl_vat": 210000,
                "net_tax_rate": 0.053,
            },
            "2026-12-31",
            11130.00,
        ),
        # 540000 x 0.062 - (540000 x 0.081/1.081 - 15000) = 33480 - 25462.53
        (
            {
                "operation": "compare_methods",
                "turnover_incl_vat": 540000,
                "input_tax": 15000,
                "net_tax_rate": 0.062,
            },
            "2026-12-31",
            8017.47,
        ),
        ({"operation": "registration_check", "annual_turnover": 100000}, "2026-01-01", 1.0),
        ({"operation": "registration_check", "annual_turnover": 99999.95}, "2026-01-01", 0.0),
        (
            {"operation": "registration_check", "annual_turnover": 200000, "nonprofit": True},
            "2026-01-01",
            0.0,
        ),
    ],
)
def test_vat_known_values(request_: dict, day: str, expected: float) -> None:
    assert vat_calc(request_, day).result == expected


def test_vat_details_and_refund() -> None:
    r = vat_calc({"operation": "extract_vat", "amount": 1081})
    assert r.details == {"gross": 1081.0, "vat": 81.0, "net": 1000.0}
    refund = vat_calc(
        {"operation": "effective_method", "sales": [{"amount": 10810}], "input_tax": 2000}
    )
    assert refund.result == -1190.0 and refund.details["refund"] is True
    compare = vat_calc(
        {
            "operation": "compare_methods",
            "turnover_incl_vat": 540000,
            "input_tax": 15000,
            "net_tax_rate": 0.062,
        },
        "2026-12-31",
    )
    assert compare.details["cheaper_method"] == "effective"


def test_vat_rejects_unknown_rates_and_dates() -> None:
    with pytest.raises(ToolError, match="not an official net tax rate"):
        vat_calc(
            {"operation": "net_tax_rate_method", "turnover_incl_vat": 1, "net_tax_rate": 0.059}
        )
    with pytest.raises(ToolError, match="pinned only from 2025"):
        vat_calc(
            {"operation": "net_tax_rate_method", "turnover_incl_vat": 1, "net_tax_rate": 0.062},
            "2024-06-30",
        )
    with pytest.raises(ToolError, match="accommodation"):
        vat_calc({"operation": "add_vat", "amount": 1, "category": "accommodation"}, "2028-01-01")


def test_vat_verify_catches_a_wrong_result() -> None:
    rules = vat.rules(vat.RulesInput(date=dt.date(2026, 1, 1)))
    req = vat.CalculateInput.model_validate(
        {"request": {"operation": "add_vat", "amount": 100}, "rules": rules}
    )
    wrong = vat.calculate(req).model_copy(update={"result": 107.7})
    assert not vat.verify(
        vat.VerifyInput(request=req.request, rules=rules, computed=wrong)
    ).consistent


# --------------------------------------------------------------------------- payroll


def pay(**request) -> payroll.PayrollResult:
    params = payroll.parameters(payroll.ParametersInput(year=request.get("year", 2026)))
    req = payroll.PayrollRequest(**request)
    result = payroll.calculate(payroll.CalculateInput(request=req, parameters=params))
    check = payroll.verify(payroll.VerifyInput(request=req, parameters=params, computed=result))
    assert check.consistent, check
    return result


def test_payroll_monthly_salary() -> None:
    # 72'000 a year. AHV/IV/EO 5.3 % = 3'816; ALV 1.1 % = 792; BVG: 72'000 - 26'460 =
    # 45'540 coordinated, age 40 -> 10 %, half = 2'277. Total 6'885 a year, 573.75 a month.
    r = pay(gross_salary=6000, age=40)
    assert r.bvg_coordinated_salary == 45540.0
    assert r.total_deductions_per_salary == 573.75
    assert r.net_per_salary == 5426.25 and r.result == 5426.25
    assert r.employer_cost_per_salary == 6573.75
    assert r.display == "CHF 5'426.25"


def test_payroll_high_salary_with_insurer_rates() -> None:
    # 160'000: AHV/IV/EO 8'480; ALV on 148'200 = 1'630.20; BVG max coordinated 64'260 x 7.5 %
    # = 4'819.50; NBU 1.2 % on 148'200 = 1'778.40. Employer adds BU 0.1 % on 148'200 = 148.20
    # and FAK 1.25 % on 160'000 = 2'000.
    r = pay(
        gross_salary=160000,
        period="year",
        age=52,
        accident_nonoccupational_rate=0.012,
        accident_occupational_rate=0.001,
        family_compensation_rate=0.0125,
    )
    assert r.bvg_coordinated_salary == 64260.0
    assert r.total_deductions_annual == 16708.10
    assert r.net_annual == 143291.90
    assert r.employer_cost_annual == 177077.90
    assert any("no solidarity" in a for a in r.assumptions)


def test_payroll_bvg_thresholds() -> None:
    low = pay(gross_salary=1500, age=30, children_under_16=2)  # 18'000 < 22'680
    assert low.bvg_coordinated_salary is None
    assert low.family_allowances_min_per_month == 430.0  # 2 x 215
    assert [x.item for x in low.employee_deductions] == ["AHV/IV/EO", "ALV"]
    small = pay(gross_salary=2000, age=25)  # 24'000 > 22'680: minimum coordinated 3'780
    assert small.bvg_coordinated_salary == 3780.0
    assert small.employee_deductions[-1].annual == 132.30  # 3'780 x 7 % / 2
    young = pay(gross_salary=5000, age=22)
    assert len(young.employee_deductions) == 2
    assert any("no age credit" in a for a in young.assumptions)
    no_age = pay(gross_salary=5000)
    assert any("Age not given" in a for a in no_age.assumptions)


def test_payroll_thirteen_salaries() -> None:
    # 78'000: 4'134 + 858 + (78'000 - 26'460) x 5 % = 2'577 -> 7'569; net 70'431 / 13
    r = pay(gross_salary=6000, salaries_per_year=13, age=40)
    assert r.net_annual == 70431.0 and r.net_per_salary == 5417.77


def test_payroll_year_must_be_pinned() -> None:
    with pytest.raises(ToolError, match="2028"):
        payroll.parameters(payroll.ParametersInput(year=2028))
    p = payroll.parameters(payroll.ParametersInput(year=2025))
    assert p.bvg_entry_threshold == 22680 and p.child_allowance_min == 215


def test_payroll_2027_parameters() -> None:
    p = payroll.parameters(payroll.ParametersInput(year=2027))
    assert (p.bvg_entry_threshold, p.bvg_coordination_deduction) == (23040, 26880)
    assert (p.bvg_max_salary, p.bvg_min_coordinated_salary) == (92160, 3840)
    assert p.ahv_rate == 0.0435 and p.alv_max_salary == 148200
    assert any("2027" in (s.period or "") for s in p.sources)
    # 84'000 at 40: 4'452 + 924 + (84'000 - 26'880) x 5 % = 2'856 -> net 75'768
    r = pay(gross_salary=7000, age=40, year=2027)
    assert r.net_annual == 75768.0 and r.bvg_coordinated_salary == 57120.0


# --------------------------------------------------------------------------- QR-bill

CREDITOR = {
    "name": "Robert Schneider AG",
    "street": "Rue du Lac",
    "building_number": "1268",
    "postal_code": "2501",
    "town": "Biel",
}
QR_IBAN = "CH44 3199 9123 0008 8901 2"
IBAN = "CH93 0076 2011 6238 5295 7"
QRR = "210000000003139471430009017"


def qr(**request) -> payments.QrBillResult:
    params = payments.ProcessInput.model_validate(request)
    result = payments.process(params)
    check = payments.verify(payments.VerifyInput(request=params.root, computed=result))
    assert check.consistent, check
    return result


def failed(r: payments.QrBillResult) -> list[str]:
    return [c.check for c in r.checks if not c.ok]


def test_create_references() -> None:
    r = qr(operation="create_reference", kind="qrr", base="21000000000313947143000901")
    assert r.result == QRR and r.display == "21 00000 00003 13947 14300 09017"
    assert r.check_digits == 7
    short = qr(operation="create_reference", kind="qrr", base="12345")
    assert len(short.result) == 27 and short.result.startswith("0" * 21 + "12345")
    scor = qr(operation="create_reference", kind="scor", base="539007547034")
    assert scor.result == "RF18539007547034" and scor.display == "RF18 5390 0754 7034"
    assert scor.check_digits == 18
    with pytest.raises(ToolError):
        qr(operation="create_reference", kind="qrr", base="12A")


def test_valid_qr_bill_and_payload() -> None:
    r = qr(operation="check", account=QR_IBAN, reference=QRR, amount=1949.75, creditor=CREDITOR)
    assert r.valid and r.account_type == "QR-IBAN" and r.reference_type == "QRR"
    lines = r.payload.split("\r\n")
    assert lines[:4] == ["SPC", "0200", "1", "CH4431999123000889012"]
    assert lines[4:11] == ["S", "Robert Schneider AG", "Rue du Lac", "1268", "2501", "Biel", "CH"]
    assert "1949.75" in lines and "QRR" in lines and lines[-1] == "EPD"
    ordinary = qr(
        operation="check", account=IBAN, reference="RF18 5390 0754 7034", creditor=CREDITOR
    )
    assert ordinary.valid and ordinary.reference_type == "SCOR"


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"account": "CH44 3199 9123 0008 8901 3"}, ["iban_checksum", "reference_matches_account"]),
        ({"reference": "RF18539007547034"}, ["reference_matches_account"]),  # QR-IBAN needs QRR
        ({"account": IBAN}, ["reference_matches_account"]),  # QRR needs a QR-IBAN
        ({"reference": QRR[:-1] + "8"}, ["reference"]),
        ({"amount": 0}, ["amount"]),
        ({"currency": "USD"}, ["currency"]),
        ({"creditor": {**CREDITOR, "postal_code": ""}}, ["creditor_address"]),
        ({"account": "DE89 3704 0044 0532 0130 00", "reference": ""}, ["iban_country"]),
    ],
)
def test_invalid_qr_bill_data(changes: dict, expected: list[str]) -> None:
    request = {
        "operation": "check",
        "account": QR_IBAN,
        "reference": QRR,
        "amount": 100,
        "creditor": CREDITOR,
    } | changes
    r = qr(**request)
    assert not r.valid and r.payload is None
    assert failed(r) == expected


def test_independent_mod10_matches_stdnum() -> None:
    rng = random.Random(7)
    for _ in range(500):
        digits = "".join(rng.choice("0123456789") for _ in range(26))
        assert payments.mod10_check_digit(digits) == esr.calc_check_digit(digits)


# --------------------------------------------------------------------------- skills


@pytest.mark.parametrize("name", PACK)
def test_skills_are_valid(name: str) -> None:
    rt = runtime()
    assert rt.validate_skill(name) == []
    assert rt.get_skill(name).metadata["category"] == "accounting"


@pytest.mark.parametrize(
    ("skill", "name", "model"),
    [
        ("swiss-vat", "input.json", vat.CalculateRequest),
        ("swiss-vat", "output.json", vat.VatResult),
        ("swiss-payroll", "input.json", payroll.PayrollRequest),
        ("swiss-payroll", "output.json", payroll.PayrollResult),
        ("swiss-qr-bill", "input.json", payments.ProcessInput),
        ("swiss-qr-bill", "output.json", payments.QrBillResult),
    ],
)
def test_schemas_match_the_tool_models(skill: str, name: str, model: type) -> None:
    on_disk = json.loads((SKILLS / skill / "schemas" / name).read_text())
    assert on_disk == model.model_json_schema(), f"{skill}/schemas/{name} is out of date"


EXAMPLES = sorted(p for s in PACK for p in (SKILLS / s / "examples").glob("*.json"))


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda p: f"{p.parts[-3]}/{p.stem}")
async def test_examples_run(example: Path) -> None:
    skill = example.parts[-3]
    result = await runtime().run_skill(skill, json.loads(example.read_text()))
    assert result.status == "success", result.error
    assert result.outputs["verify"].value["consistent"] is True
    if skill != "swiss-qr-bill":
        first = "rules" if skill == "swiss-vat" else "parameters"
        assert result.outputs[first].kind is ValueKind.RETRIEVED
        assert result.outputs["calculate"].kind is ValueKind.COMPUTED
        assert result.sources and all(s.url.startswith("https://") for s in result.sources)
    else:
        assert result.sources == []


async def test_wrong_vat_calculation_fails_the_run() -> None:
    tools = ToolRegistry()
    tools.tool("vat.rules", kind=ValueKind.RETRIEVED)(vat.rules)

    @tools.tool("vat.calculate")
    def bad(p: vat.CalculateInput) -> vat.VatResult:
        return vat.calculate(p).model_copy(update={"result": 1077.0})  # old 7.7 % rate

    tools.tool("vat.verify", kind=ValueKind.VALIDATED)(vat.verify)
    model = MockAdapter(["must not be called"])
    result = await runtime(model, tools).run_skill(
        "swiss-vat", {"operation": "add_vat", "amount": 1000, "date": "2026-01-01"}
    )
    assert result.status == "failed" and model.requests == []


async def test_explanation_gets_rules_and_result() -> None:
    model = MockAdapter(["La TVA de 8,1 % porte le montant à CHF 1'081.00."])
    result = await runtime(model).run_skill(
        "swiss-vat", {"operation": "add_vat", "amount": 1000, "date": "2026-01-01"}
    )
    assert result.status == "success" and "1'081.00" in result.answer
    user = model.requests[0].messages[1].content
    assert "0.081" in user and "SR 641.20" in user and "CHF 1'081.00" in user


async def test_routing_accepts_iban_digits_as_used() -> None:
    from peritus.routing import unused_numbers

    query = f"Vérifie la QR-facture: compte {QR_IBAN}, référence {QRR}, montant 1949.75"
    inputs = {
        "operation": "check",
        "account": QR_IBAN.replace(" ", ""),
        "reference": QRR,
        "amount": 1949.75,
        "creditor": CREDITOR,
    }
    assert unused_numbers(inputs, query) == []
    assert unused_numbers({**inputs, "amount": None}, query) == [1949.75]


# --------------------------------------------------------------------------- benchmark tasks

TASK_INPUTS = {
    "vat-01": ("swiss-vat", {"operation": "add_vat", "amount": 2400, "date": "2026-06-30"}),
    "vat-02": (
        "swiss-vat",
        {
            "operation": "extract_vat",
            "amount": 180,
            "category": "accommodation",
            "date": "2026-03-01",
        },
    ),
    "vat-03": (
        "swiss-vat",
        {"operation": "extract_vat", "amount": 64.2, "category": "reduced", "date": "2026-09-01"},
    ),
    "vat-04": ("swiss-vat", {"operation": "extract_vat", "amount": 1077, "date": "2023-06-30"}),
    "vat-05": (
        "swiss-vat",
        {
            "operation": "net_tax_rate_method",
            "turnover_incl_vat": 180000,
            "net_tax_rate": 0.053,
            "date": "2026-12-31",
        },
    ),
    "vat-06": (
        "swiss-vat",
        {
            "operation": "compare_methods",
            "turnover_incl_vat": 300000,
            "input_tax": 12000,
            "net_tax_rate": 0.021,
            "date": "2026-12-31",
        },
    ),
    "vat-07": (
        "swiss-vat",
        {
            "operation": "effective_method",
            "date": "2026-06-30",
            "input_tax": 2500,
            "sales": [
                {"amount": 50000, "includes_vat": False},
                {"amount": 8000, "category": "reduced", "includes_vat": False},
            ],
        },
    ),
    "vat-08": (
        "swiss-vat",
        {
            "operation": "registration_check",
            "annual_turnover": 180000,
            "nonprofit": True,
            "date": "2026-01-01",
        },
    ),
    "pay-01": ("swiss-payroll", {"gross_salary": 6500, "age": 38, "year": 2026}),
    "pay-02": ("swiss-payroll", {"gross_salary": 95000, "period": "year", "age": 47, "year": 2026}),
    "pay-03": ("swiss-payroll", {"gross_salary": 40000, "period": "year", "year": 2026}),
    "pay-04": ("swiss-payroll", {"gross_salary": 13500, "age": 58, "year": 2026}),
    "pay-05": ("swiss-payroll", {"gross_salary": 1800, "age": 30, "year": 2026}),
    "pay-06": (
        "swiss-payroll",
        {"gross_salary": 7000, "salaries_per_year": 13, "age": 29, "year": 2026},
    ),
    "qr-01": (
        "swiss-qr-bill",
        {"operation": "create_reference", "kind": "qrr", "base": "00000000000000000000012345"},
    ),
    "qr-02": (
        "swiss-qr-bill",
        {"operation": "create_reference", "kind": "qrr", "base": "11000000000000000000000452"},
    ),
    "qr-03": (
        "swiss-qr-bill",
        {"operation": "create_reference", "kind": "scor", "base": "INV2026001"},
    ),
}


async def test_benchmark_expectations_match_the_skills() -> None:
    """The independently derived answers agree with the skills given correct inputs."""
    from peritus.bench import is_correct, load_tasks, resolve

    tasks = load_tasks(ROOT / "benchmarks" / "tasks-accounting.jsonl")
    scored = [t for t in tasks if t.expected.value is not None]
    assert {t.id for t in scored} == set(TASK_INPUTS)
    for t in scored:
        skill, inputs = TASK_INPUTS[t.id]
        assert t.peritus.skill == skill
        result = await runtime().run_skill(skill, inputs)
        assert result.status == "success", (t.id, result.error)
        value = resolve(result.data, t.peritus.path)
        assert is_correct(t.expected, float(value)), (t.id, value, t.expected.value)
