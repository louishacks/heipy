"""Audit procedures: analytical review, journal tests, monetary unit sample. Expected values
are worked out by hand in the comments."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from heipy import Runtime, SkillRegistry
from heipy.errors import ToolError
from heipy.tools import audit, default_registry

ROOT = Path(__file__).resolve().parents[1]
TB = (
    "Konto;Bezeichnung;Saldo;Vorjahr\n1020;Bank;50000;40000\n1100;Debitoren;30000;10000\n"
    "2000;Kreditoren;-20000;-15000\n2800;Aktienkapital;-50000;-50000\n"
    "3400;Erlös;-200000;-180000\n4000;Material;80000;70000\n5000;Personal;90000;100000\n"
    "6000;Raum;20000;25000\n"
)
JOURNAL = (
    "Datum;Beleg;Konto;Betrag;Text\n2026-03-02;1;3400;1250.40;Rechnung A\n"
    "2026-03-07;2;6000;5000.00;Miete\n2026-03-09;3;6000;5000.00;Miete\n"
    "2026-03-09;3;6000;5000.00;Miete\n2026-03-10;5;4000;980.00;Material\n"
    "2027-01-05;6;6000;300.00;Nachtrag\n2026-03-11;7;4000;9500.00;Material\n"
)
ITEMS = "Debitor;Saldo\nA;50000\nB;30000\nC;15000\nD;5000\n"


def test_analytical_review_by_hand() -> None:
    req = audit.AnalyticalRequest(text=TB, threshold=10000)
    r = audit.analytical_review(req)
    # changes of at least 10,000, largest first
    assert [v.account for v in r.variations] == ["1100", "3400", "1020", "4000", "5000"]
    # current ratio 80,000 / 20,000; equity (50,000 + 10,000 profit) / 80,000;
    # gross margin 120,000 / 200,000; DSO 30,000 x 365 / 200,000
    assert (r.ratios.current_ratio, r.ratios.equity_ratio) == (4.0, 0.75)
    assert (r.ratios.gross_margin, r.ratios.net_margin) == (0.6, 0.05)
    assert r.ratios.days_sales_outstanding == 54.75
    # prior: loss 15,000 -> equity 35,000 / 50,000
    assert r.prior_ratios.equity_ratio == 0.7
    assert audit.verify_analytical_review(
        audit.AnalyticalVerifyInput(request=req, computed=r)
    ).consistent
    # with 25 % of the prior balance: only 1020 (25 %) and 1100 (200 %)
    shares = audit.analytical_review(
        audit.AnalyticalRequest(text=TB, threshold=10000, threshold_share=0.25)
    )
    assert sorted(v.account for v in shares.variations) == ["1020", "1100"]


def test_analytical_review_needs_a_prior_year() -> None:
    with pytest.raises(ToolError, match="prior"):
        audit.analytical_review(audit.AnalyticalRequest(text="Konto;Saldo\n1020;1\n2000;-1\n",
                                                        threshold=1))  # fmt: skip


def test_journal_tests_by_hand() -> None:
    req = audit.JournalRequest(text=JOURNAL, year_end="2026-12-31", approval_limit=10000)
    r = audit.journal_tests(req)
    counts = {t.test: t.count for t in r.tests}
    # 7.3.2026 is a Saturday; rows 4 and 5 repeat; 5,000 three times; 5.1.2027 after;
    # 9,500 in [9,000, 10,000); voucher 4 missing
    assert counts == {"duplicates": 2, "round_amounts": 3, "weekend": 1, "no_date": 0,
                      "after_year_end": 1, "below_approval_limit": 1, "voucher_gaps": 1}  # fmt: skip
    assert (r.entries, r.result) == (7, 5)
    assert r.benford and r.benford.entries == 7
    assert any(n == "Missing voucher numbers: 4." for n in r.assumptions)
    assert audit.verify_journal_tests(audit.JournalVerifyInput(request=req, computed=r)).consistent


def test_benford_conforms_on_a_benford_sequence() -> None:
    # powers of 2 follow Benford's law closely
    rows = "\n".join(f"2026-01-05;{n};1000;{2**n};x" for n in range(4, 504))
    r = audit.journal_tests(audit.JournalRequest(text="Datum;Beleg;Konto;Betrag;Text\n" + rows))
    assert r.benford and r.benford.conformity == "close"


def test_monetary_unit_sample_by_hand() -> None:
    # 100,000 x 3 / 30,000 = 10 > 4 items -> 4; interval 25,000; seed 1 start 3,359.11:
    # points 3,359 and 28,359 in A, 53,359 and 78,359 in B
    req = audit.SampleRequest(text=ITEMS, tolerable_misstatement=30000)
    r = audit.monetary_unit_sample(req)
    assert (r.population, r.sample_size, r.interval) == (100000, 4, 25000)
    assert [p.row for p in r.sample] == [2, 3]
    assert audit.verify_monetary_unit_sample(
        audit.SampleVerifyInput(request=req, computed=r)
    ).consistent
    # same seed, same sample; 90 %: ceil(100,000 x 2.31 / 80,000) = 3
    again = audit.monetary_unit_sample(req)
    assert [p.row for p in again.sample] == [2, 3]
    r90 = audit.monetary_unit_sample(
        audit.SampleRequest(text=ITEMS, tolerable_misstatement=80000, confidence=90)
    )
    assert r90.sample_size == 3


async def test_skills_run_on_their_examples() -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    for skill, name, value in (
        ("audit-analytical-review", "two-years.json", 5),
        ("audit-journal-tests", "march.json", 5),
        ("audit-sample", "receivables.json", 2),
    ):
        example = ROOT / "skills" / skill / "examples" / name
        result = await rt.run_skill(skill, json.loads(example.read_text()))
        assert result.status == "success", result.error
        assert result.data and result.data["result"] == value


def test_schemas_match_the_models() -> None:
    for skill, inp, out in (
        ("audit-analytical-review", audit.AnalyticalRequest, audit.AnalyticalResult),
        ("audit-journal-tests", audit.JournalRequest, audit.JournalResult),
        ("audit-sample", audit.SampleRequest, audit.SampleResult),
    ):
        folder = ROOT / "skills" / skill / "schemas"
        assert json.loads((folder / "input.json").read_text()) == inp.model_json_schema()
        assert json.loads((folder / "output.json").read_text()) == out.model_json_schema()


@pytest.mark.parametrize(
    "header",
    ["Pièce;Date;Compte débit;Compte crédit;Montant;Libellé", "Beleg;Datum;Soll;Haben;Betrag;Text"],
)
def test_journal_with_a_debit_and_a_credit_account(header: str) -> None:
    """One row per entry: both sides are read, the debit positive."""
    text = f"{header}\n1;05.01.2026;6000;1020;1'800.00;Loyer\n2;06.01.2026;6500;;50.00;Divers"
    got = [
        (e.row, e.account, e.amount) for e in audit.read_journal(audit.JournalRequest(text=text))
    ]
    assert got == [(2, "6000", 1800), (2, "1020", -1800), (3, "6500", 50)]
