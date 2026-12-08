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

## Lot 1 (done)

- `tools/accounts.py`: reads a trial balance export (account, label, one signed balance
  column or debit and credit, optional prior year; headers in four languages, "Saldo 2027"
  and "Saldo 2026" read as year and prior year; group and subtotal rows left out), groups
  accounts by the first digits of the Swiss SME chart and lays out CO art. 959a and 959b.
  An unbalanced trial balance is refused by the annual accounts and reported by the review.
- `swiss-annual-accounts`: totals, balance sheet and income statement by nature.
- `swiss-closing-review`: unusual balances (contra accounts ending in 9 left out), changes
  against the prior year, bank account against a camt.053 closing balance, capital loss
  (CO 725a: half of share capital and statutory reserves, all reserves counted as not
  repayable) and over-indebtedness (CO 725b: equity below zero). The legal form is read from
  the capital account's label, or given.
- Routing: the two skills split on words of checking (`routing.require` and `exclude`).
  The out-of-scope list and `exclude` now read only the prose of a request: account labels
  in pasted data ("Rückstellungen", "Delkredere") no longer decline a request. These word
  lists were written after the accounting task set, by the same author: for routing, that
  set is not blind.
- Known limits: column layouts of real Bexio and Abacus exports not checked yet; an export
  with every balance positive is read only when it then balances.

## Lot 2 (done)

- `tools/closing.py`, skill `swiss-closing-entries`: prepaid and accrued expenses, deferred
  and accrued income by days with 30-day months (an end on the last day of a month closes a
  whole month, 28 February too), the delcredere at the rates the person gives (cantonal
  practice differs: no default rate), and the tax provision at the effective rate the person
  gives (no profit tax computed). Each result gives the booking with SME chart accounts.
- Skill `swiss-profit-allocation`: CO art. 672 (5 % after offsetting a loss carried forward,
  until the statutory reserves reach 50 % of the capital, 20 % for a holding; checked on the
  CO text in `data/law`), distributable profit, withholding tax 35 % (LIA art. 13 al. 1 let.
  a, due 30 days after the claim, art. 16 al. 1 let. c; checked on Fedlex 2026-12-08), and the
  gross-up at 35/65 when the company bears it. A dividend above the distributable amount is
  flagged. Capital contribution reserves are not handled.
- `swiss-depreciation`: first year pro rata from the acquisition date, useful life
  (straight-line 1/N), and the depreciation of a given financial year.
- The out-of-scope list no longer holds accruals, delcredere, provisions, legal reserve,
  profit allocation and withholding tax. Still declined: booking a transaction, hidden
  reserves, chart of accounts questions, ESTV safe-harbour rates and private shares (lot 4).
- Known limits: provisions other than tax (warranty, litigation) reach the closing entries
  skill, which has no operation for them and asks for the missing fields.

## Lot 3 (done)

- `tools/vatreturn.py`, skill `swiss-vat-return`: the return with the effective method by
  the ESTV form figures (200, 220 to 280, 289, 299, 303, 313, 343, 383, 399, 400, 405, 410,
  415, 420, 479, 500, 510), checked on form 0535, edition 2024, on 2026-12-08 (the ESTV
  forms page now links to estv2.admin.ch). Rates from the pinned table of `tools/vat.py`; a
  period across a rate change is refused; amounts with or without VAT; a taxable turnover
  (299) that differs from the split by rate is reported; payment due 60 days after the
  period (LTVA art. 86).
- Skill `swiss-vat-reconciliation`: turnover, output tax and input tax in the books against
  the sum of figures 200, 399 and 479 of the year's returns, with a tolerance; the date that
  decides which return carries the corrections (180 days after the year end, LTVA art. 72,
  checked on Fedlex 2026-12-08; form 550).
- The unused-number check reads a number after "chiffre", "Ziffer", "cifra" or "figure" as
  a form figure, not a value.
- Not covered: the net tax rate method return, the old and new rate columns of a period
  across a rate change, the reconciliation by rate.

## Lot 4 (done, except bookings from camt)

- `tools/company.py`, skill `swiss-shareholder-loan-interest`: ESTV circular 2-218-DV-2026
  (29 January 2026, checked 2026-12-08): minimum on loans to shareholders (3/4 %, or own
  cost plus 1/2 % up to CHF 10 m and 1/4 % above), maximum on loans from shareholders (real
  estate: 1 1/4 % or 1 3/4 % up to 2/3 of the market value, 2 % or 2 1/2 % on the rest;
  operating loans: 3 1/2 % or 3 % up to CHF 1 m, 1 1/2 % or 1 1/4 % above). The circular
  lists the operating loan rates "up to" and "from" CHF 1 m; applying them by tier like the
  real estate loans is our reading, stated in the result. Only 2026 is pinned: each
  January the new circular must be added. Hidden distribution and 35 % withholding tax
  when an agreed rate falls outside. Hidden equity (circular 6a) is not checked.
- Skill `swiss-gaap-fer-size`: fer.ch size criteria (10 m, 20 m, 50 jobs, two of three
  not exceeded in two successive years; read literally: two criteria exceeded in either
  year rule out the core FER), FER 30 for groups, FER 31 for listed companies.
- Skill `swiss-payroll-reconciliation`: booked wages against declared AHV wages, booked
  contributions against AHV/IV/EO and ALV at the pinned rates of `tools/payroll.py`.
- Out of the out-of-scope list: safe harbour and core FER terms, "Swiss GAAP FER".
- Still to do: booking proposals from a camt.053 statement (needs the client's account
  mapping; waiting for a real export).

## Audit procedures (asked by Louis on 2026-12-08, after lots 1 to 4)

A fiduciary that audits many SMEs (mostly limited audits) spends its time on the same
procedures. `tools/audit.py` and three skills cover the first ones; none of them gives an
opinion, each points at what the auditor looks at, and every threshold comes from the
auditor:

- `audit-analytical-review`: ratios of both years (current ratio, equity ratio, gross and
  net margin, personnel expenses, days of sales outstanding on 365 days) and the accounts
  whose change reaches the auditor's threshold (and share of the prior balance).
- `audit-journal-tests`: duplicates, round amounts, weekend entries, entries after the
  year end, voucher gaps, amounts just below an approval limit (10 % band), Benford's law on
  first digits with the mean absolute deviation and Nigrini's ranges.
- `audit-sample`: monetary unit sampling without expected error (Poisson factors 2.31 and
  3.00), systematic selection from a seeded random start, so the sample can be repeated.
- Already there: `swiss-audit-requirement` (CO 727, 727a), `swiss-closing-review` (CO 725a,
  725b, bank against camt.053).
- Letters (`peritus.letter_templates`): `balance-confirmation` (a customer or supplier
  confirms its balance directly to the auditor, stated or blank, with a reply form on its
  own page) and `limited-audit-report` (draft of the report to the general meeting with the
  CO 729b elements: nature of the audit, opinion chosen by the auditor, independence and
  any bookkeeping or other services under CO 729 al. 2, auditor in charge and licence).
- Next: one confirmation letter per sampled item in a single PDF, and journal column
  layouts checked on real Bexio and Abacus exports.

## Corrections to the frozen task set (before any run)

- The `peritus.path` of most review and annual-accounts tasks points at `result`; the
  values they ask for are in `figures`, `capital`, `bank` or `changes`. Paths will be set
  before the first run; queries and expected values stay as frozen.
- The prior-year column of one fictitious balance (company D) does not balance (difference
  CHF 42,000). The review reports it as a warning; the tasks on it ask for other figures.
- Tasks clo-01 to clo-04 name `swiss-closing-entries` as reference skill, but depreciation
  stays in `swiss-depreciation`: their reference skill will be set to it before the run.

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
