"""Trial balance, annual accounts and closing review (heipy.tools.accounts).

Expected values are summed by hand from the rows (debit positive, credit negative)."""

from __future__ import annotations

import pytest

from heipy.errors import ToolError
from heipy.tools import accounts as A

# Assets 1'200 + 55'300 + 30'000 - 1'500 + 50'000 - 20'000 = 115'000; debts 18'000;
# equity before the result 100'000 + 5'000 - 12'000 = 93'000; revenue 210'000, expenses
# 150'000 + 24'000 + 10'000 + 2'000 + 20'000 = 206'000, so a profit of 4'000.
AG = """Konto;Bezeichnung;Saldo
1000;Kasse;1'200.00
1020;Bank UBS;55'300.00
1100;Debitoren;30'000.00
1109;Delkredere;-1'500.00
1500;Maschinen;50'000.00
1509;WB Maschinen;-20'000.00
2000;Kreditoren;-18'000.00
2800;Aktienkapital;-100'000.00
2950;Gesetzliche Gewinnreserve;-5'000.00
2970;Verlustvortrag;12'000.00
3400;Dienstleistungserlöse;-210'000.00
5000;Lohnaufwand;150'000.00
6000;Raumaufwand;24'000.00
6800;Abschreibungen;10'000.00
6900;Finanzaufwand;2'000.00
8900;Direkte Steuern;20'000.00
"""


def test_annual_accounts_by_hand() -> None:
    r = A.annual_accounts(A.TrialBalanceRequest(text=AG))
    f = r.figures
    assert (f.total_assets, f.current_assets, f.fixed_assets) == (115_000, 85_000, 30_000)
    assert (f.liabilities, f.equity_before_result, f.equity, f.profit) == (
        18_000,
        93_000,
        97_000,
        4_000,
    )
    assert r.result == 4_000 and r.sign_convention == "debit_positive"
    items = {x.label: x.amount for x in r.balance_sheet}
    assert items["Trade receivables"] == 28_500  # Delcredere deducted
    assert items["Property, plant and equipment"] == 30_000
    assert sum(x.amount for x in r.income_statement) == 4_000
    v = A.verify_annual_accounts(
        A.AnnualAccountsVerifyInput(request=A.TrialBalanceRequest(text=AG), computed=r)
    )
    assert v.consistent


def test_debit_and_credit_columns_and_subtotals() -> None:
    text = (
        "Kontonummer;Kontobezeichnung;Soll;Haben\n10;Umlaufvermögen;;\n"
        "1020;Bank;5'000;0\n2800;Stammkapital;0;20'000\n3400;Erlös;0;10'000\n5000;Lohn;25'000;0\n"
        "Total;;30'000;30'000\n"
    )
    r = A.annual_accounts(A.TrialBalanceRequest(text=text))
    assert r.figures.profit == -15_000 and r.figures.equity == 5_000
    assert any("subtotal" in n for n in r.assumptions)


def test_all_positive_export_is_read_as_natural_signs() -> None:
    text = "Compte;Libellé;Solde\n1020;Banque;30000\n2000;Fournisseurs;5000\n2800;Capital;20000\n3400;Produits;9000\n6000;Loyer;4000"
    r = A.annual_accounts(A.TrialBalanceRequest(text=text))
    assert r.sign_convention == "natural" and r.figures.profit == 5_000  # 9000 - 4000


def test_unbalanced_trial_balance_is_refused() -> None:
    with pytest.raises(ToolError, match="does not balance"):
        A.annual_accounts(A.TrialBalanceRequest(text="Konto;Saldo\n1020;100\n2800;-90"))


def test_year_columns_pick_current_and_prior() -> None:
    text = "Conto;Descrizione;Saldo 2026;Saldo 2027\n1020;Banca;10;20\n2800;Capitale;-10;-20"
    r = A.annual_accounts(A.TrialBalanceRequest(text=text))
    assert r.columns["balance"] == "Saldo 2027" and r.columns["prior"] == "Saldo 2026"
    assert r.figures.total_assets == 20 and r.prior_figures and r.prior_figures.total_assets == 10


@pytest.mark.parametrize(
    ("current", "prior"),
    [("Solde 31.12.2026", "Solde 31.12.2025"), ("Saldo per 31/12/2026", "Saldo per 31/12/2025")],
)
def test_year_columns_with_a_closing_date(current: str, prior: str) -> None:
    # Exports often date the balance columns; the year ends the header.
    text = f"Compte;Libellé;{current};{prior}\n1020;Banque;20;10\n2800;Capital;-20;-10"
    r = A.annual_accounts(A.TrialBalanceRequest(text=text))
    assert (r.columns["balance"], r.columns["prior"]) == (current, prior)
    assert r.figures.total_assets == 20 and r.prior_figures and r.prior_figures.total_assets == 10


def test_title_lines_above_the_header_are_skipped() -> None:
    text = "Saldenliste per 31.12.2026;;\nMuster AG;;\n\nKonto;Bezeichnung;Saldo\n1020;Bank;20\n2800;AK;-20"
    r = A.annual_accounts(A.TrialBalanceRequest(text=text))
    assert r.columns["account"] == "Konto" and r.figures.total_assets == 20


def test_capital_loss_and_over_indebtedness() -> None:
    # equity 100'000 - 60'000 - 19'000 = 21'000 < (100'000 + 0) / 2: shortfall 29'000
    text = "Compte;Libellé;Solde\n1020;Banque;18000\n1100;Créances;7000\n2000;Dettes;-4000\n2800;Capital-actions;-100000\n2970;Perte reportée;60000\n3400;Produits;-30000\n5000;Personnel;49000"
    r = A.review(A.ReviewRequest(text=text))
    assert r.capital and r.capital.legal_form == "ag"
    assert r.capital.capital_loss and r.capital.capital_loss_shortfall == 29_000
    assert not r.capital.over_indebted
    assert [f.check for f in r.findings if f.severity == "critical"] == ["capital_loss"]
    # GmbH with equity 20'000 - 30'000 - 15'000 = -25'000
    gmbh = "Konto;Bezeichnung;Saldo\n1020;Bank;5000\n2000;Kreditoren;-30000\n2800;Stammkapital;-20000\n2970;Verlustvortrag;30000\n3400;Erlöse;-50000\n5000;Lohn;65000"
    g = A.review(A.ReviewRequest(text=gmbh))
    assert g.capital and g.capital.over_indebted and g.capital.over_indebtedness == 25_000
    assert {f.check for f in g.findings} >= {"capital_loss", "over_indebtedness"}


def test_sole_proprietorship_has_no_capital_check() -> None:
    text = "Konto;Bezeichnung;Saldo\n1020;Bank;100\n2800;Eigenkapital;-100"
    r = A.review(A.ReviewRequest(text=text))
    assert r.capital is None and any("Legal form not recognised" in n for n in r.assumptions)
    assert A.review(A.ReviewRequest(text=text, legal_form="sole_proprietorship")).capital is None


def test_unusual_balances_skip_contra_accounts() -> None:
    text = "Konto;Bezeichnung;Saldo\n1000;Kasse;-200\n1020;Bank;10200\n1509;WB Maschinen;-500\n1500;Maschinen;500\n2800;Aktienkapital;-10000"
    r = A.review(A.ReviewRequest(text=text))
    assert [(f.check, f.accounts) for f in r.findings if f.severity == "warning"] == [
        ("cash_negative", ["1000"])
    ]


CAMT = (
    '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"><BkToCstmrStmt><Stmt>'
    '<Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp><Amt Ccy="CHF">55550.00</Amt>'
    "<CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2027-12-31</Dt></Dt></Bal></Stmt></BkToCstmrStmt></Document>"
)


def test_bank_account_against_camt_closing_balance() -> None:
    r = A.review(A.ReviewRequest(text=AG, bank_statement=CAMT))
    assert r.bank and (r.bank.account, r.bank.difference) == ("1020", 250)
    assert r.bank.statement_date == "2027-12-31"
    assert "bank_difference" in [f.check for f in r.findings]
    two = AG.replace("2000;Kreditoren", "1021;PostFinance;0\n2000;Kreditoren")
    with pytest.raises(ToolError, match="Which account"):
        A.review(A.ReviewRequest(text=two, bank_statement=CAMT))
    assert A.review(A.ReviewRequest(text=two, bank_statement=CAMT, bank_account="1020")).bank


def test_changes_against_prior_year() -> None:
    text = "account;label;balance 2027;balance 2026\n1020;Bank;20000;30000\n1100;Receivables;40000;10000\n2800;Share capital;-60000;-40000"
    r = A.review(A.ReviewRequest(text=text))
    assert (r.changes[0].account, r.changes[0].change, r.changes[0].change_ratio) == (
        "1100",
        30_000,
        3.0,
    )
    v = A.verify_review(A.ReviewVerifyInput(request=A.ReviewRequest(text=text), computed=r))
    assert v.consistent


def test_duplicate_account_is_refused() -> None:
    with pytest.raises(ToolError, match="twice"):
        A.annual_accounts(A.TrialBalanceRequest(text="Konto;Saldo\n1020;100\n1020;-100"))
