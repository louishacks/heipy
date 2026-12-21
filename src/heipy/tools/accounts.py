"""Trial balance of a Swiss company: annual accounts and closing checks.

A trial balance (Saldenliste, balance, bilancio di verifica) is read from a CSV export of the
bookkeeping software (Bexio, Abacus or any other): one row per account with its number, label
and balance (one signed column, or debit and credit columns), and optionally the prior year.
Accounts are grouped by number with the Swiss SME chart of accounts (classes 1 to 9), and the
annual accounts follow the minimum layout of the Code of Obligations (CO art. 959a, balance
sheet; art. 959b, income statement by nature). Nothing is classified by a model.

The closing review adds checks a fiduciary runs before closing: the balance must balance,
unusual balances, changes against the prior year, the bank account against the closing
balance of a camt.053 statement, and the alarms of CO art. 725a (capital loss) and 725b
(over-indebtedness). Every check is a row of `CHECKS` with its source; amounts use decimals.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from heipy.errors import ToolError
from heipy.result import Source, ValueKind
from heipy.rules import fedlex
from heipy.tools import bank
from heipy.tools.data import MAX_TEXT, _decimal_style, _sniff_delimiter
from heipy.tools.ledger import _amount
from heipy.tools.money import display, money
from heipy.tools.registry import ToolRegistry
from heipy.units import RATIO
from heipy.verify import HALF_CENTIME, Verification, check, verification

CHECKED_ON = dt.date(2026, 12, 8)
CO = fedlex(
    "27/317_321_377",
    "SR 220",
    "Code des obligations (CO), art. 725a, 725b, 957-960e",
    CHECKED_ON,
)
SME_CHART = Source(
    url="https://www.veb.ch",
    institution="veb.ch, Swiss association for accounting and controlling",
    title="Swiss SME chart of accounts (Kontenrahmen KMU): structure by account number only",
    retrieved_at=dt.datetime.combine(CHECKED_ON, dt.time(), tzinfo=dt.UTC),
)

MAX_ACCOUNTS = 5_000
ACCOUNT = re.compile(r"\s*(\d{4,6})(?:[.\-]\d+)?(?!\d)")
SUBTOTAL = re.compile(r"\s*\d{1,3}(?!\d)")

NAMES: dict[str, set[str]] = {
    "account": {"konto", "kontonummer", "konto nr", "konto nr.", "kto", "kto nr", "kontonr",
                "compte", "numéro de compte", "no compte", "n° compte", "n compte", "no",
                "conto", "numero conto", "n. conto", "nr. conto", "account", "account number",
                "account no", "nr", "nr.", "number"},
    "label": {"bezeichnung", "kontobezeichnung", "text", "beschreibung", "kontoname", "name",
              "libellé", "libelle", "désignation", "designation", "intitulé", "intitule",
              "descrizione", "denominazione", "description", "account name", "label"},
    "balance": {"saldo", "saldo chf", "solde", "solde chf", "balance", "balance chf",
                "closing balance", "schlusssaldo", "solde final", "saldo finale", "betrag",
                "montant", "importo", "amount"},
    "prior": {"saldo vorjahr", "vorjahr", "vorjahressaldo", "solde n-1", "solde précédent",
              "exercice précédent", "année précédente", "saldo anno precedente",
              "anno precedente", "prior year", "previous year", "prior year balance"},
    "debit": {"soll", "débit", "debit", "dare", "soll chf", "débit chf", "debit chf"},
    "credit": {"haben", "crédit", "credit", "avere", "haben chf", "crédit chf", "credit chf"},
}  # fmt: skip
# "Saldo 2026", "Solde 31.12.2026", "Saldo per 31/12/2025": the year ends the header.
YEAR_COLUMN = re.compile(r"(saldo|solde|balance)(?:\D|\d\d?[./])*((?:19|20)\d\d)$")

HEADER_SEARCH_ROWS = 20  # rows searched for the header below a title

# --------------------------------------------------------------------------- chart

# CO art. 959a: balance sheet items by the first three digits of the SME account number.
BALANCE_SHEET: list[tuple[str, int, int, str]] = [
    ("current_assets", 100, 109, "Cash and current assets with a quoted market price"),
    ("current_assets", 110, 113, "Trade receivables"),
    ("current_assets", 114, 119, "Other current receivables"),
    ("current_assets", 120, 129, "Inventories and non-invoiced services"),
    ("current_assets", 130, 139, "Prepaid expenses and accrued income"),
    ("fixed_assets", 140, 147, "Financial assets"),
    ("fixed_assets", 148, 149, "Participations"),
    ("fixed_assets", 150, 169, "Property, plant and equipment"),
    ("fixed_assets", 170, 179, "Intangible assets"),
    ("fixed_assets", 180, 199, "Unpaid share capital"),
    ("short_term_liabilities", 200, 209, "Trade payables"),
    ("short_term_liabilities", 210, 219, "Short-term interest-bearing liabilities"),
    ("short_term_liabilities", 220, 229, "Other short-term liabilities"),
    ("short_term_liabilities", 230, 239, "Accrued expenses, deferred income, short-term provisions"),
    ("long_term_liabilities", 240, 249, "Long-term interest-bearing liabilities"),
    ("long_term_liabilities", 250, 259, "Other long-term liabilities"),
    ("long_term_liabilities", 260, 279, "Long-term provisions"),
    ("equity", 280, 289, "Share capital or capital"),
    ("equity", 290, 294, "Statutory capital reserve"),
    ("equity", 295, 295, "Statutory retained earnings"),
    ("equity", 296, 296, "Voluntary retained earnings"),
    ("equity", 297, 297, "Profit or loss carried forward"),
    ("equity", 298, 298, "Own shares"),
    ("equity", 299, 299, "Profit or loss carried forward"),
]  # fmt: skip

# CO art. 959b al. 2: income statement by nature, by the first two digits.
INCOME_STATEMENT: list[tuple[int, int, str]] = [
    (30, 38, "Net revenue from sales and services"),
    (39, 39, "Change in inventories and non-invoiced services"),
    (40, 49, "Cost of materials, goods and services"),
    (50, 59, "Personnel expenses"),
    (60, 67, "Other operating expenses"),
    (68, 68, "Depreciation and value adjustments"),
    (69, 69, "Financial expenses and income"),
    (70, 79, "Income and expenses of side activities"),
    (80, 88, "Non-operating, extraordinary or prior-period items"),
    (89, 89, "Direct taxes"),
]

LegalForm = Literal["ag", "gmbh", "cooperative", "sole_proprietorship", "partnership"]
COMPANY_WORDS = {
    "ag": ("aktienkapital", "capital-actions", "capital actions", "capitale azionario",
           "share capital"),
    "gmbh": ("stammkapital", "capital social", "capitale sociale", "capital des associés"),
    "cooperative": ("genossenschaftskapital", "capital social coopératif"),
}  # fmt: skip


def _group(number: str) -> int:
    return int(number[:3])


def _section(number: str) -> tuple[str, str] | None:
    g = _group(number)
    for key, lo, hi, label in BALANCE_SHEET:
        if lo <= g <= hi:
            return key, label
    return None


def _is_contra(number: str) -> bool:
    """SME convention: an account ending in 9 inside an asset group is a value adjustment
    (1109 Delcredere, 1509 accumulated depreciation)."""
    return number[0] == "1" and number[3] == "9"


# --------------------------------------------------------------------------- reading


class TrialBalanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)] = Field(
        description="The trial balance export (CSV): one row per account."
    )
    account_column: str | None = None
    label_column: str | None = None
    balance_column: str | None = None
    prior_column: str | None = None
    debit_column: str | None = None
    credit_column: str | None = None
    sign: Literal["auto", "debit_positive", "natural"] = Field(
        default="auto",
        description="Signs of a single balance column: debit positive and credit negative, "
        "or every balance positive (natural); auto tries both.",
    )
    legal_form: LegalForm | None = Field(
        default=None, description="Read from the capital account's label when not given."
    )


class Account(BaseModel):
    account: str
    label: str
    balance: float = Field(description="Debit positive, credit negative.")
    prior: float | None = None


class Read(BaseModel):
    columns: dict[str, str]
    sign: str
    accounts: list[Account]
    skipped_rows: int
    subtotal_rows: int
    has_prior: bool


def _norm(name: str) -> str:
    return " ".join(name.strip().lower().replace("_", " ").replace(":", "").split())


def _columns(header: list[str], req: TrialBalanceRequest) -> dict[str, int]:
    given = {
        "account": req.account_column,
        "label": req.label_column,
        "balance": req.balance_column,
        "prior": req.prior_column,
        "debit": req.debit_column,
        "credit": req.credit_column,
    }
    found: dict[str, int] = {}
    for role, name in given.items():
        if name is not None:
            if name not in header:
                raise ToolError(f"Column '{name}' not found; columns: {', '.join(header)}")
            found[role] = header.index(name)
    norm = [_norm(h) for h in header]
    sides = [any(h in NAMES[side] for h in norm) for side in ("debit", "credit")]
    if (
        "balance" in found
        and all(sides)
        and norm[found["balance"]] in NAMES["debit"] | NAMES["credit"]
    ):
        # The balance column named is the debit or the credit column: with both there, the
        # balance is debit - credit (one of them alone would drop a side).
        del found["balance"]
    for role in NAMES:
        if role not in found:
            hits = [i for i, h in enumerate(norm) if h in NAMES[role] and i not in found.values()]
            if hits:
                found[role] = hits[0]
    # "Saldo 2026" and "Saldo 2025": the later year is the balance, the earlier the prior.
    years = sorted(
        ((int(m.group(2)), i) for i, h in enumerate(norm) if (m := YEAR_COLUMN.search(h))),
        reverse=True,
    )
    if "balance" not in found and years:
        found["balance"] = years[0][1]
    if "prior" not in found and len(years) > 1:
        found["prior"] = years[1][1]
    if "account" not in found:
        raise ToolError(
            f"No account number column found; give account_column ({', '.join(header)})"
        )
    if "balance" not in found and not ("debit" in found and "credit" in found):
        raise ToolError("No balance column (or debit and credit columns) found; give it")
    return found


def _signed(rows: list[tuple[str, Decimal]], sign: str) -> tuple[str, list[Decimal]]:
    """Balances debit positive: as given, or with liability, equity and revenue accounts
    (classes 2 and 3) negated when the export writes every balance as a positive amount."""
    raw = [v for _, v in rows]
    natural = [-v if n[0] in "23" else v for n, v in rows]
    if sign == "debit_positive":
        return sign, raw
    if sign == "natural":
        return sign, natural
    if sum(raw) == 0:
        return "debit_positive", raw
    if sum(natural) == 0:
        return "natural", natural
    return "debit_positive", raw  # unbalanced: reported by the checks


def read(req: TrialBalanceRequest) -> Read:
    delimiter = _sniff_delimiter(req.text[:20_000])
    lines = [r for r in csv.reader(io.StringIO(req.text.strip()), delimiter=delimiter)
             if any(c.strip() for c in r)]  # fmt: skip
    # A title above the header ("Saldenliste per 31.12.2026", the company) is skipped: the
    # header is the first row naming the account column.
    names = {req.account_column} if req.account_column else NAMES["account"]
    start = next(
        (i for i, r in enumerate(lines[:HEADER_SEARCH_ROWS])
         if any((c.strip() if req.account_column else _norm(c)) in names for c in r)),
        0,
    )  # fmt: skip
    header = [h.strip() for h in lines[start]] if lines else []
    rows = [(r + [""] * len(header))[: len(header)] for r in lines[start + 1 :]]
    if not header or not rows:
        raise ToolError("The trial balance has no rows")
    col = _columns(header, req)
    money_cols = [col[k] for k in ("balance", "prior", "debit", "credit") if k in col]
    decimal = _decimal_style([r[i] for r in rows for i in money_cols], delimiter)
    parsed: list[tuple[str, str, Decimal, Decimal | None]] = []
    skipped = subtotals = 0
    seen: set[str] = set()
    for r in rows:
        m = ACCOUNT.match(r[col["account"]])
        if m is None:
            if SUBTOTAL.match(r[col["account"]]):
                subtotals += 1
            else:
                skipped += 1
            continue
        if "balance" in col:
            value = _amount(r[col["balance"]], decimal)
        else:
            debit = _amount(r[col["debit"]], decimal)
            credit = _amount(r[col["credit"]], decimal)
            value = (
                None
                if debit is None and credit is None
                else (debit or Decimal(0)) - (credit or Decimal(0))
            )
        if value is None:
            value = Decimal(0)
        number = m.group(1)
        if number[0] == "9":  # closing accounts (class 9) repeat the result
            skipped += 1
            continue
        key = r[col["account"]].strip()
        if key in seen:
            raise ToolError(f"Account {key} appears twice in the trial balance")
        seen.add(key)
        prior = _amount(r[col["prior"]], decimal) if "prior" in col else None
        label = r[col["label"]].strip() if "label" in col else ""
        parsed.append((number, label, value, prior))
    if not parsed:
        raise ToolError("No row has an account number of 4 to 6 digits")
    if len(parsed) > MAX_ACCOUNTS:
        raise ToolError(f"At most {MAX_ACCOUNTS} accounts")
    sign, values = _signed([(n, v) for n, _, v, _ in parsed], req.sign)
    priors: list[Decimal | None] = [p for *_, p in parsed]
    if sign == "natural":
        priors = [
            (-p if n[0] in "23" else p) if p is not None else None
            for (n, *_), p in zip(parsed, priors, strict=True)
        ]
    used = {role: header[i] for role, i in col.items()}
    accounts = [
        Account(
            account=n,
            label=lab,
            balance=float(v),
            prior=float(p) if p is not None else None,
        )
        for (n, lab, _, _), v, p in zip(parsed, values, priors, strict=True)
    ]
    return Read(
        columns=used,
        sign=sign,
        accounts=accounts,
        skipped_rows=skipped,
        subtotal_rows=subtotals,
        has_prior="prior" in col,
    )


# --------------------------------------------------------------------------- figures


class Line(BaseModel):
    key: str
    label: str
    amount: float
    prior: float | None = None


class Figures(BaseModel):
    total_assets: float
    current_assets: float
    fixed_assets: float
    short_term_liabilities: float
    long_term_liabilities: float
    liabilities: float = Field(description="Debts: short- and long-term liabilities.")
    equity_before_result: float
    equity: float = Field(description="Equity at the end of the year, the year's result included.")
    net_revenue: float
    gross_profit: float = Field(
        description="Net revenue less cost of materials, goods and services."
    )
    gross_margin: float | None = Field(default=None, json_schema_extra=RATIO)
    profit: float = Field(description="The year's result; a loss is negative.")
    imbalance: float = Field(description="Sum of all balances, debit positive; 0 when it balances.")


def _sum(accounts: list[Account], pred: object, attr: str = "balance") -> Decimal:
    total = Decimal(0)
    for a in accounts:
        v = getattr(a, attr)
        if v is not None and pred(a.account):  # type: ignore[operator]
            total += Decimal(str(v))
    return total


def _figures(accounts: list[Account], attr: str = "balance") -> Figures:
    def sec(key: str) -> Decimal:
        return _sum(accounts, lambda n: (s := _section(n)) is not None and s[0] == key, attr)

    def cls2(lo: int, hi: int) -> Decimal:
        return _sum(accounts, lambda n: lo <= int(n[:2]) <= hi, attr)

    current, fixed = sec("current_assets"), sec("fixed_assets")
    short, long_ = -sec("short_term_liabilities"), -sec("long_term_liabilities")
    equity_open = -sec("equity")
    revenue = -cls2(30, 38)
    material = cls2(40, 49)
    profit = -cls2(30, 89)
    gross = revenue - material
    return Figures(
        total_assets=money(current + fixed),
        current_assets=money(current),
        fixed_assets=money(fixed),
        short_term_liabilities=money(short),
        long_term_liabilities=money(long_),
        liabilities=money(short + long_),
        equity_before_result=money(equity_open),
        equity=money(equity_open + profit),
        net_revenue=money(revenue),
        gross_profit=money(gross),
        gross_margin=float(gross / revenue) if revenue else None,
        profit=money(profit),
        imbalance=money(_sum(accounts, lambda n: True, attr)),
    )


def _statements(accounts: list[Account], has_prior: bool) -> tuple[list[Line], list[Line]]:
    def amount(pred: object, attr: str) -> Decimal:
        return _sum(accounts, pred, attr)

    balance: list[Line] = []
    for key, lo, hi, label in BALANCE_SHEET:

        def pred(n: str, lo: int = lo, hi: int = hi) -> bool:
            return lo <= _group(n) <= hi

        if not any(pred(a.account) for a in accounts):
            continue
        sign = 1 if key.endswith("assets") else -1
        cur = sign * amount(pred, "balance")
        pri = sign * amount(pred, "prior") if has_prior else None
        balance.append(
            Line(
                key=key,
                label=label,
                amount=money(cur),
                prior=money(pri) if pri is not None else None,
            )
        )
    income: list[Line] = []
    for lo, hi, label in INCOME_STATEMENT:

        def pred2(n: str, lo: int = lo, hi: int = hi) -> bool:
            return lo <= int(n[:2]) <= hi

        if not any(pred2(a.account) for a in accounts):
            continue
        cur = -amount(pred2, "balance")
        pri = -amount(pred2, "prior") if has_prior else None
        income.append(
            Line(key="income_statement", label=label, amount=money(cur),
                 prior=money(pri) if pri is not None else None)
        )  # fmt: skip
    return balance, income


def _unclassified(accounts: list[Account]) -> list[str]:
    return [a.account for a in accounts if a.account[0] in "12" and _section(a.account) is None]


# --------------------------------------------------------------------------- annual accounts


class AnnualAccountsResult(BaseModel):
    columns: dict[str, str]
    sign_convention: str
    accounts: int
    skipped_rows: int
    figures: Figures
    prior_figures: Figures | None = None
    balance_sheet: list[Line] = Field(
        description="CO art. 959a items; income statement items in `income_statement`."
    )
    income_statement: list[Line] = Field(
        description="CO art. 959b, by nature: effect on the result."
    )
    result: float = Field(description="The year's result; a loss is negative.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _notes(r: Read) -> list[str]:
    notes = [
        f"Columns used: {', '.join(f'{k} = {v!r}' for k, v in r.columns.items())}.",
        "Accounts grouped by number with the Swiss SME chart of accounts.",
        "Balances read with debit positive and credit negative."
        if r.sign == "debit_positive"
        else "Balances read as positive amounts; liabilities, equity and revenue turned to credit.",
    ]
    if r.skipped_rows:
        notes.append(
            f"{r.skipped_rows} row(s) without an account number of 4 to 6 digits or in class 9 were left out."
        )
    if r.subtotal_rows:
        notes.append(f"{r.subtotal_rows} group or subtotal row(s) were left out.")
    return notes


def annual_accounts(params: TrialBalanceRequest) -> AnnualAccountsResult:
    r = read(params)
    fig = _figures(r.accounts)
    if fig.imbalance != 0:
        raise ToolError(
            f"The trial balance does not balance: debit minus credit is {display(fig.imbalance)}. "
            "Check the export (all accounts, one balance column) or give the sign convention."
        )
    prior = _figures(r.accounts, "prior") if r.has_prior else None
    balance, income = _statements(r.accounts, r.has_prior)
    notes = _notes(r)
    unclassified = _unclassified(r.accounts)
    if unclassified:
        notes.append(f"Accounts outside the SME chart groups: {', '.join(unclassified)}.")
    if prior is not None and prior.imbalance != 0:
        notes.append(f"The prior-year column does not balance: {display(prior.imbalance)}.")
    word = "profit" if fig.profit >= 0 else "loss"
    return AnnualAccountsResult(
        columns=r.columns,
        sign_convention=r.sign,
        accounts=len(r.accounts),
        skipped_rows=r.skipped_rows,
        figures=fig,
        prior_figures=prior,
        balance_sheet=balance,
        income_statement=income,
        result=fig.profit,
        display=f"Result: {word} {display(abs(fig.profit))}; total assets "
        f"{display(fig.total_assets)}; equity {display(fig.equity)}",
        assumptions=notes,
        sources=[CO, SME_CHART],
    )


class AnnualAccountsVerifyInput(BaseModel):
    request: TrialBalanceRequest
    computed: AnnualAccountsResult


def _independent(accounts: list[Account]) -> dict[str, Fraction]:
    """Totals again, with fractions and by account class only: assets are class 1, debts
    and equity class 2, and the result is what balances them."""
    f = {n: Fraction(str(a.balance)) for a, n in ((a, a.account) for a in accounts)}
    assets = sum((v for n, v in f.items() if n[0] == "1"), Fraction(0))
    class2 = -sum((v for n, v in f.items() if n[0] == "2"), Fraction(0))
    equity = -sum((v for n, v in f.items() if n[:2] in {"28", "29"}), Fraction(0))
    return {"assets": assets, "result": assets - class2, "equity": equity + assets - class2}


def verify_annual_accounts(params: AnnualAccountsVerifyInput) -> Verification:
    c = params.computed
    ind = _independent(read(params.request).accounts)
    lines = sum(Decimal(str(x.amount)) for x in c.income_statement)
    return verification(
        [
            check("total_assets", ind["assets"], c.figures.total_assets, HALF_CENTIME),
            check("profit", ind["result"], c.figures.profit, HALF_CENTIME),
            check("equity", ind["equity"], c.figures.equity, HALF_CENTIME),
            check("income_statement_lines", lines, c.figures.profit, HALF_CENTIME),
        ],
        "balances read again; result as assets less debts and opening equity, with fractions",
    )


# --------------------------------------------------------------------------- closing review


class ReviewRequest(TrialBalanceRequest):
    bank_statement: Annotated[str, Field(max_length=bank.MAX_CHARS)] | None = Field(
        default=None, description="camt.053 bank statement (XML) at the closing date."
    )
    bank_account: str | None = Field(
        default=None, description="Account number of the bank in the trial balance."
    )
    change_threshold: Annotated[float, Field(gt=0, le=10, json_schema_extra=RATIO)] = Field(
        default=0.25, description="Changes against the prior year flagged above this share."
    )


class Finding(BaseModel):
    check: str
    severity: Literal["critical", "warning", "info"]
    accounts: list[str]
    amount: float
    message: str
    source: str


class Change(BaseModel):
    account: str
    label: str
    balance: float
    prior: float
    change: float
    change_ratio: float | None = Field(default=None, json_schema_extra=RATIO)


class BankCheck(BaseModel):
    account: str
    ledger_balance: float
    statement_closing: float
    statement_date: str | None
    difference: float = Field(description="Statement less ledger.")


class Capital(BaseModel):
    legal_form: str
    share_capital: float
    statutory_capital_reserve: float
    statutory_retained_earnings: float
    half_capital_and_legal_reserves: float
    equity: float
    capital_loss: bool
    capital_loss_shortfall: float = Field(
        description="Half of capital and legal reserves less equity, when positive."
    )
    over_indebted: bool
    over_indebtedness: float = Field(description="Debts not covered by the assets, when positive.")


class ReviewResult(BaseModel):
    columns: dict[str, str]
    sign_convention: str
    accounts: int
    figures: Figures
    capital: Capital | None
    bank: BankCheck | None
    changes: list[Change] = Field(
        description="Accounts with a prior-year balance, largest change first."
    )
    findings: list[Finding]
    critical: int
    warnings: int
    result: float = Field(description="Number of critical findings and warnings.")
    display: str
    assumptions: list[str]
    sources: list[Source]


# Unusual balances: (check, first digits, side that is unusual, label). Contra accounts
# (ending in 9 in an asset group) are left out.
UNUSUAL: list[tuple[str, tuple[str, ...], Literal["credit", "debit"], str]] = [
    ("cash_negative", ("100",), "credit", "Cash with a credit balance"),
    ("receivable_credit", ("110", "111", "112", "113"), "credit", "Receivables with a credit balance"),
    ("input_vat_credit", ("117",), "credit", "Input VAT with a credit balance"),
    ("inventory_negative", ("120", "121", "122", "123"), "credit", "Inventory with a credit balance"),
    ("fixed_asset_negative", ("150", "151", "152", "153", "154", "160"), "credit", "Fixed asset with a credit balance"),
    ("payable_debit", ("200",), "debit", "Trade payables with a debit balance"),
    ("revenue_debit", ("30", "31", "32", "33", "34", "35", "36", "37"), "debit", "Revenue with a debit balance"),
    ("expense_credit", ("40", "41", "42", "43", "44", "45", "46", "47", "50", "51", "52", "53", "54", "55", "56", "57", "60", "61", "62", "63", "64", "65", "66", "67", "68"), "credit", "Expense with a credit balance"),
]  # fmt: skip
PLAUSIBILITY = "Plausibility check of a closing review (no legal rule)"


def _legal_form(accounts: list[Account], given: str | None) -> str | None:
    if given is not None:
        return given
    labels = " ".join(a.label.lower() for a in accounts if a.account.startswith("28"))
    for form, words in COMPANY_WORDS.items():
        if any(w in labels for w in words):
            return form
    return None


def _capital(accounts: list[Account], form: str, fig: Figures) -> Capital:
    def credit(lo: int, hi: int) -> Decimal:
        return -_sum(accounts, lambda n: lo <= _group(n) <= hi)

    capital, cap_res, profit_res = credit(280, 289), credit(290, 294), credit(295, 295)
    half = (capital + cap_res + profit_res) / 2
    equity = Decimal(str(fig.equity))
    return Capital(
        legal_form=form,
        share_capital=money(capital),
        statutory_capital_reserve=money(cap_res),
        statutory_retained_earnings=money(profit_res),
        half_capital_and_legal_reserves=money(half),
        equity=money(equity),
        capital_loss=equity < half,
        capital_loss_shortfall=money(max(half - equity, Decimal(0))),
        over_indebted=equity < 0,
        over_indebtedness=money(max(-equity, Decimal(0))),
    )


def _bank(accounts: list[Account], req: ReviewRequest) -> BankCheck:
    stmt = bank.parse_statement(req.bank_statement or "")
    closing = bank._balance(stmt, "CLBD")
    if closing is None:
        raise ToolError("The bank statement has no closing balance (CLBD)")
    date = bank._text(stmt, "Bal", "Dt", "Dt")
    for bal in bank._children(stmt, "Bal"):
        if bank._text(bal, "Tp", "CdOrPrtry", "Cd") == "CLBD":
            date = bank._text(bal, "Dt", "Dt")
    if req.bank_account is not None:
        match = [a for a in accounts if a.account == req.bank_account.strip()]
        if not match:
            raise ToolError(f"Account {req.bank_account} is not in the trial balance")
    else:
        match = [a for a in accounts if a.account.startswith("102")]
        if len(match) != 1:
            names = ", ".join(a.account for a in match) or "none"
            raise ToolError(
                f"Which account is this bank? Bank accounts found: {names}; give bank_account"
            )
    acc = match[0]
    ledger = Decimal(str(acc.balance))
    return BankCheck(
        account=acc.account,
        ledger_balance=money(ledger),
        statement_closing=money(closing),
        statement_date=date,
        difference=money(closing - ledger),
    )


def _changes(accounts: list[Account]) -> list[Change]:
    rows = []
    for a in accounts:
        if a.prior is None:
            continue
        cur, pri = Decimal(str(a.balance)), Decimal(str(a.prior))
        rows.append(
            Change(
                account=a.account,
                label=a.label,
                balance=money(cur),
                prior=money(pri),
                change=money(cur - pri),
                change_ratio=float((cur - pri) / abs(pri)) if pri else None,
            )
        )
    return sorted(rows, key=lambda c: (-abs(c.change), c.account))


def review(params: ReviewRequest) -> ReviewResult:
    r = read(params)
    fig = _figures(r.accounts)
    findings: list[Finding] = []
    co = "CO art. 957a (bookkeeping)"
    if fig.imbalance != 0:
        findings.append(Finding(check="unbalanced", severity="critical", accounts=[],
                                amount=fig.imbalance, source=co,
                                message=f"The trial balance does not balance: debit minus credit is {display(fig.imbalance)}"))  # fmt: skip
    if r.has_prior:
        prior_imb = _figures(r.accounts, "prior").imbalance
        if prior_imb != 0:
            findings.append(Finding(check="prior_unbalanced", severity="warning", accounts=[],
                                    amount=prior_imb, source=co,
                                    message=f"The prior-year column does not balance: {display(prior_imb)}"))  # fmt: skip
    for name, prefixes, side, label in UNUSUAL:
        hits = [
            a
            for a in r.accounts
            if a.account.startswith(prefixes)
            and not _is_contra(a.account)
            and ((a.balance < 0) if side == "credit" else (a.balance > 0))
        ]
        for a in hits:
            findings.append(Finding(check=name, severity="warning", accounts=[a.account],
                                    amount=a.balance, source=PLAUSIBILITY,
                                    message=f"{label}: {a.account} {display(a.balance)}"))  # fmt: skip
    unclassified = _unclassified(r.accounts)
    if unclassified:
        findings.append(Finding(check="unclassified", severity="info", accounts=unclassified, amount=0,
                                source=PLAUSIBILITY,
                                message=f"Accounts outside the SME chart groups: {', '.join(unclassified)}"))  # fmt: skip
    form = _legal_form(r.accounts, params.legal_form)
    capital = None
    notes = _notes(r)
    if form in {"ag", "gmbh", "cooperative"}:
        capital = _capital(r.accounts, form, fig)
        if capital.over_indebted:
            findings.append(Finding(check="over_indebtedness", severity="critical", accounts=[],
                                    amount=capital.over_indebtedness, source="CO art. 725b",
                                    message=f"Debts exceed the assets by {display(capital.over_indebtedness)}: interim accounts at going-concern and liquidation values are required"))  # fmt: skip
        if capital.capital_loss:
            findings.append(Finding(check="capital_loss", severity="critical", accounts=[],
                                    amount=capital.capital_loss_shortfall, source="CO art. 725a",
                                    message=f"Capital loss: equity is {display(capital.capital_loss_shortfall)} below half of capital and legal reserves"))  # fmt: skip
        notes.append(
            "Capital loss: all statutory reserves counted as not repayable to the shareholders; subordinated loans are not taken into account."
        )
    elif form is None:
        notes.append(
            "Legal form not recognised from the capital account: capital loss and over-indebtedness not checked."
        )
    bank_check = None
    if params.bank_statement:
        bank_check = _bank(r.accounts, params)
        if bank_check.difference != 0:
            findings.append(Finding(check="bank_difference", severity="critical",
                                    accounts=[bank_check.account], amount=bank_check.difference,
                                    source="camt.053 closing balance (CLBD)",
                                    message=f"Bank account {bank_check.account} differs from the statement by {display(bank_check.difference)}"))  # fmt: skip
    changes = _changes(r.accounts)
    big = abs(Decimal(str(fig.total_assets))) / 100
    for c in changes:
        if (
            c.change_ratio is not None
            and abs(c.change_ratio) > params.change_threshold
            and abs(Decimal(str(c.change))) >= big
        ):
            findings.append(Finding(check="large_change", severity="info", accounts=[c.account],
                                    amount=c.change, source=PLAUSIBILITY,
                                    message=f"{c.account} changed by {display(c.change)} ({c.change_ratio * 100:.1f} %) against the prior year"))  # fmt: skip
    crit = sum(f.severity == "critical" for f in findings)
    warn = sum(f.severity == "warning" for f in findings)
    return ReviewResult(
        columns=r.columns,
        sign_convention=r.sign,
        accounts=len(r.accounts),
        figures=fig,
        capital=capital,
        bank=bank_check,
        changes=changes,
        findings=findings,
        critical=crit,
        warnings=warn,
        result=float(crit + warn),
        display=f"{crit} critical finding(s), {warn} warning(s), {len(findings) - crit - warn} note(s)",
        assumptions=notes,
        sources=[CO, SME_CHART],
    )


class ReviewVerifyInput(BaseModel):
    request: ReviewRequest
    computed: ReviewResult


def verify_review(params: ReviewVerifyInput) -> Verification:
    c = params.computed
    accounts = read(params.request).accounts
    ind = _independent(accounts)
    total = sum((Fraction(str(a.balance)) for a in accounts), Fraction(0))
    checks = [
        check("imbalance", total, c.figures.imbalance, HALF_CENTIME),
        check("profit", ind["result"], c.figures.profit, HALF_CENTIME),
        check("equity", ind["equity"], c.figures.equity, HALF_CENTIME),
    ]
    if c.capital is not None:
        cap = c.capital
        half = (
            Fraction(str(cap.share_capital))
            + Fraction(str(cap.statutory_capital_reserve))
            + Fraction(str(cap.statutory_retained_earnings))
        ) / 2
        checks.append(
            check("half_capital", half, cap.half_capital_and_legal_reserves, HALF_CENTIME)
        )
        checks.append(
            check("capital_loss", int(ind["equity"] < half), int(cap.capital_loss), HALF_CENTIME)
        )
    return verification(checks, "balances read again; totals by account class with fractions")


# --------------------------------------------------------------------------- capital check


def _positive(value: object) -> object:
    # Equity accounts have credit balances: a trial balance shows capital as -100000.
    return abs(value) if isinstance(value, int | float) and not isinstance(value, bool) else value


# An amount of the balance sheet, read without its sign.
Money = Annotated[float, BeforeValidator(_positive), Field(le=1e13)]


class CapitalCheckRequest(BaseModel):
    """Capital loss and over-indebtedness from a few figures, without a trial balance."""

    model_config = ConfigDict(extra="forbid")
    legal_form: Literal["ag", "gmbh", "cooperative"] = Field(
        default="ag", description="ag (SA/AG/SA), gmbh (Sàrl/GmbH/Sagl) or cooperative."
    )
    share_capital: Money = Field(
        description="Share capital (capital-actions, Aktienkapital, Stammkapital, capitale)."
    )
    statutory_capital_reserve: Money = Field(
        default=0, description="Statutory capital reserve (réserve légale issue du capital)."
    )
    statutory_retained_earnings: Money = Field(
        default=0,
        description="Statutory retained earnings (réserve légale issue du bénéfice).",
    )
    assets: Money = Field(description="Total assets of the balance sheet.")
    liabilities: Money = Field(
        description="Debts (fonds étrangers, Fremdkapital, capitale di terzi), provisions included."
    )

    @model_validator(mode="after")
    def _capital(self) -> CapitalCheckRequest:
        if self.share_capital <= 0:
            raise ValueError("give the share capital")
        return self


class CapitalCheckResult(Capital):
    result: float = Field(description="Shortfall below half of capital and legal reserves.")
    display: str
    assumptions: list[str]
    sources: list[Source]


def capital_check(params: CapitalCheckRequest) -> CapitalCheckResult:
    p = params
    capital = Decimal(str(p.share_capital))
    cap_res = Decimal(str(p.statutory_capital_reserve))
    profit_res = Decimal(str(p.statutory_retained_earnings))
    half = (capital + cap_res + profit_res) / 2
    equity = Decimal(str(p.assets)) - Decimal(str(p.liabilities))
    loss, over = equity < half, equity < 0
    shortfall = money(max(half - equity, Decimal(0)))
    if over:
        shown = (
            f"Over-indebted: debts exceed the assets by {display(money(-equity))} (CO art. 725b)"
        )
    elif loss:
        shown = (
            f"Capital loss: equity {display(money(equity))} is {display(shortfall)} below half "
            f"of capital and legal reserves ({display(money(half))}, CO art. 725a)"
        )
    else:
        shown = (
            f"No capital loss: equity {display(money(equity))} covers half of capital and "
            f"legal reserves ({display(money(half))})"
        )
    return CapitalCheckResult(
        legal_form=p.legal_form,
        share_capital=money(capital),
        statutory_capital_reserve=money(cap_res),
        statutory_retained_earnings=money(profit_res),
        half_capital_and_legal_reserves=money(half),
        equity=money(equity),
        capital_loss=loss,
        capital_loss_shortfall=shortfall,
        over_indebted=over,
        over_indebtedness=money(max(-equity, Decimal(0))),
        result=shortfall,
        display=shown,
        assumptions=[
            "Equity = assets - debts. Capital loss when equity is below half of share "
            "capital, statutory capital reserve and statutory retained earnings (CO art. 725a).",
            "Subordinated loans and hidden reserves are not taken into account.",
        ],
        sources=[CO],
    )


class CapitalCheckVerifyInput(BaseModel):
    request: CapitalCheckRequest
    computed: CapitalCheckResult


def verify_capital_check(params: CapitalCheckVerifyInput) -> Verification:
    p, c = params.request, params.computed

    def f(x: float) -> Fraction:
        return Fraction(str(x))

    half = (
        f(p.share_capital) + f(p.statutory_capital_reserve) + f(p.statutory_retained_earnings)
    ) / 2
    equity = f(p.assets) - f(p.liabilities)
    checks = [
        check("half_capital", half, c.half_capital_and_legal_reserves, HALF_CENTIME),
        check("equity", equity, c.equity, HALF_CENTIME),
        check("capital_loss", int(equity < half), int(c.capital_loss), HALF_CENTIME),
        check("over_indebted", int(equity < 0), int(c.over_indebted), HALF_CENTIME),
    ]
    return verification(checks, "capital and reserves added again with fractions")


# --------------------------------------------------------------------------- registry


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "accounts.annual",
        description="Balance sheet and income statement (CO 959a, 959b) from a trial balance export.",
    )(annual_accounts)
    registry.tool(
        "accounts.verify_annual",
        description="Recompute the annual accounts by account class.",
        kind=ValueKind.VALIDATED,
    )(verify_annual_accounts)
    registry.tool(
        "accounts.review",
        description="Closing checks of a trial balance: balance, unusual balances, prior-year "
        "changes, bank statement, capital loss and over-indebtedness (CO 725a, 725b).",
    )(review)
    registry.tool(
        "accounts.capital_check",
        description="Capital loss (CO 725a) and over-indebtedness (CO 725b) from share "
        "capital, statutory reserves, assets and debts.",
    )(capital_check)
    registry.tool(
        "accounts.verify_capital_check",
        description="Recompute the capital check with fractions.",
        kind=ValueKind.VALIDATED,
    )(verify_capital_check)
    registry.tool(
        "accounts.verify_review",
        description="Recompute the totals of a closing review.",
        kind=ValueKind.VALIDATED,
    )(verify_review)
