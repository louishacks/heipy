# Accounting plan: from single calculations to a year-end closing

Peritus computes VAT, payroll and simple depreciation well, but it cannot keep or check a set
of books: it has no double entry, no chart of accounts and no closing entries. This plan adds
them as Python primitives, then skills built on them, in lots that are each measured offline
before they ship. Written 2026-12-08.

## Diagnosis (2026-12-08, offline)

Fifteen typical bookkeeping requests in French, German and Italian (book a supplier invoice,
a provision, prepaid rent, the legal reserve, a Delcredere, a stock reserve, the private use of
a company car, pro-rata depreciation, input VAT, withholding tax on a dividend, Swiss GAAP FER,
the ESTV safe-harbour interest rates) were run through the router. None had a fitting skill,
none was declined, and the model was offered unrelated skills: the physics formulas for a
provision, the pillar 3a for a Delcredere or a dividend. That is how silent errors happen.

Benchmark v2 held little bookkeeping (VAT, payroll, plain depreciation, audit thresholds).
On its held-out split, category `biz`: Claude alone 32/33, Claude with Peritus 26/33 with no
silent error (six more abstentions), Apertus with Peritus 26/33.

## Lot 0 (this change)

- Requests on bookkeeping and closing, IFRS, consolidation, business valuation and profit or
  capital tax are declined by Python before any model call (`routing.OUT_OF_SCOPE`,
  `tests/test_accounting_scope.py`). Each term leaves the list when its skill ships.
- An accounting task set of 49 tasks (39 values, 5 clarifications, 5 refusals; fr 16, de 13,
  it 11, en 9) was written before any code of the skills it measures. Fictitious trial
  balances imitate Bexio and Abacus exports and a camt.053 statement; the column layouts were
  not checked against real exports. Like the v2 held-out split, the set stays outside the
  repository until its first run. File `tasks-compta.jsonl`, SHA-256
  `9d8f48363437e26c4a60954905877fc77d35f18ee80095e966fba343b00ffbf6`.

## The work, in the order an accountant does it

An accounting firm starts from a client's trial balance exported from Bexio or Abacus, checks
it, books the closing entries, reconciles VAT and payroll, then prepares the profit
allocation. Peritus checks and proposes; the accountant books in their own software.

| Lot | Skills | Primitives |
| --- | --- | --- |
| 1 | closing review (balance, unusual balances, changes against the prior year, bank account against the camt.053 closing balance, capital loss and over-indebtedness, CO 725a and 725b); annual accounts (CO 959a, 959b, notes of 959c) | P0 trial balance import (Bexio, Abacus), P1 double-entry journal, P2 Swiss SME chart of accounts, P9 table-driven closing checks |
| 2 | closing entries (pro-rata depreciation, accruals, Delcredere, stock reserve, 13th salary, tax provision at a given rate); profit allocation (CO 671 to 675, withholding tax) | P3 booking templates, P4 depreciation v2, P6 closing rules |
| 3 | VAT reconciliation; periodic VAT return | P5 VAT return |
| 4 | payroll reconciliation; single booking entries from bank statements (camt.053/054) or a sentence; FER thresholds; safe-harbour rates | P7 bookkeeping and framework thresholds, P8 ESTV rates |

Every rule is a dated `RuleTable` with its official source (Fedlex for the CO, LTVA and LIA;
ESTV notices and circulars). A year missing from a table gives a question, not an
extrapolation. Values that differ by canton (flat Delcredere rates) are asked for, not assumed.
