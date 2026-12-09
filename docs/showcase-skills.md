# Showcase skills: 30 questions for a first use

The goal: a person or a small company asks an everyday question and gets, in seconds, an
exact figure with its source. This page tracks the 30 questions chosen for that first
impression, what each one reuses, and what is built, reduced or left out, and why.

Rules for every skill (see `CLAUDE.md`): Python computes from pinned, dated and sourced rule
tables; an independent second computation checks the result; benchmark tasks are written
before the code and before any live run; no advice, and every assumption is repeated.

Status: **done** (merged or in the open wave PR), **wave 2/3** (planned), **reduced** (a
deterministic part only, with the limit stated), **skipped** (with the reason).

## Citizens

| # | Question | Skill | Status | Notes |
|---|---|---|---|---|
| 1 | Can my rent go down? | `swiss-rent-adjustment` | done (wave 1) | BWO/OFL reference rate history since 2008, OBLF art. 13 and 16, letter in fr/de/it/en |
| 2 | What does my car really cost a month? | `car-cost` | done (wave 2) | depreciation, financing, fuel or power use; insurance and cantonal tax entered by the person |
| 3 | Which LAMal deductible should I choose? | `swiss-lamal-deductible` | done (wave 2), reduced | break-even between deductibles from premiums the person reads on priminfo.admin.ch; the yearly BAG premium open data can come later |
| 4 | How much will I get at retirement? | `swiss-pension-estimate` | done (wave 1) | LAVS art. 34 formula, 13th pension, BVG legal minimum, AVS 21 reference ages; an estimate, said so |
| 5 | How much tax does a 3rd pillar save? | `swiss-pillar-3a` | done (wave 2), reduced | 3a maxima pinned (7,373 / 36,864 in 2027); the saving needs the person's marginal rate, since cantonal tax needs ESTV permission |
| 6 | My net salary from my gross | `swiss-payroll` | done | 2027 parameters added in wave 1 |
| 7 | Can I afford this home? | `swiss-mortgage-affordability` | done (wave 2) | equity, imputed rate, amortisation and one-third rule of bank practice, sources named as practice, not law |
| 8 | Rent or buy over 20 years? | `rent-or-buy` | done (wave 2) | user cost: interest, maintenance, lost return on equity, purchase costs and value change against the rent; taxes and imputed rental value left out, said so |
| 9 | Notice period: until when? | `swiss-notice-period` | done (wave 2) | CO art. 335b, 335c, 336c; counted back from the term (BGE 134 III 354); void notice and suspension by illness |
| 10 | How many holiday days are left? | `swiss-vacation-days` | done (wave 2) | CO art. 329a (4 weeks, 5 up to 20), pro rata by months, reductions of art. 329b |
| 11 | Family allowances and parental leave in my canton | `swiss-family-allowances` | done (wave 2), reduced | 26 cantons from the OFAS 2026 table (state 2025-12-12): age and third-child amounts, birth allowances. The 2027 table was not published on 2026-12-07: 2027 is refused until added. Maternity and other-parent allowances (APG/EO: 80 %, CHF 220 a day, 98 / 14 days) in `swiss-parental-leave` |
| 12 | Has my purchasing power fallen? | `swiss-purchasing-power` | done (wave 2) | BFS CPI (cube `plkopr`, SNB data portal) by year; annual mean of the 12 months, ratio of two years, checked by chaining the yearly changes. Recorded replies cover 2019-2025 |
| 13 | What does the law say about...? | `swiss-law-lookup` | done | next: search by topic over marginal notes |
| 14 | How many working days until...? | `swiss-working-days` | done (wave 2) | `holidays` package (MIT), public holidays of the 26 cantons; helpers in `heipy.tools.workdays` for other deadline tools |
| 15 | How much to save a month for a goal? | `financial-calculator` | done (wave 2) | operation `payment`: savings goal or loan instalment, checked by a closed form |
| 16 | Convert and compare prices in CHF | `chf-exchange-rates` + `chf-daily-rate` | done | annual SNB averages; daily rates as cross rates of the ECB euro reference rates (the SNB has no daily series, the BAZG daily rates may not be reused) |
| 17 | Read and explain a bill or statement PDF | `invoice-check` 0.2 | done, reduced | figures extracted with their page, sums rechecked by Python; the Swiss QR Code is decoded from the page image (amount, IBAN, reference, Swico billing information) and compared with the invoice; the explanation is labelled generated |
| 18 | My commune in figures | `swiss-demographics` | wave 2 | cantons today; communes through BFS STAT-TAB |

## Small companies

| # | Question | Skill | Status | Notes |
|---|---|---|---|---|
| 19 | Create a QR-bill in 30 seconds | `swiss-qr-bill` | done | payload, references, and an A4 PDF with the payment part (`POST /qr-bill/pdf`, Playground button), its QR code decoded again in tests |
| 20 | VAT: effective or net tax rate method? | `swiss-vat` | done | comparison already built |
| 21 | Total cost of an employee | `swiss-payroll` | done | employer cost; 2027 parameters |
| 22 | Monthly payslips from a CSV | `swiss-payroll-batch` | done (wave 3) | one CSV row per employee fills the table without a model; net and employer cost per employee and totals, each recomputed. PDF payslips not yet |
| 23 | Must I register for VAT? Do I need an audit? | `swiss-vat` + `swiss-audit-requirement` | done (wave 3) | VAT threshold in `swiss-vat`; audit thresholds of CO art. 727 and opting-out art. 727a, text checked against the CO snapshot |
| 24 | Late interest on an unpaid invoice and a reminder | `swiss-late-interest` | done (wave 3) | CO art. 104 (5 % or a higher agreed rate), actual/365 or 30/360; the amount goes into the payment reminder letter template |
| 25 | Tax depreciation of my equipment | `swiss-depreciation` | done (wave 3) | ESTV notice A 1995 normal rates (26 categories), declining or straight-line at half the rate |
| 26 | Break-even and selling price | `break-even` | done (wave 3) | units and revenue, target profit, safety margin |
| 27 | Loan or leasing: the real cost? | `leasing-or-loan` | done (wave 3) | effective leasing rate from price, down payment, instalments and residual value; cost against a loan; checked by discounting |
| 28 | Analyse my accounting CSV export | `accounting-export-summary` | done (wave 3) | inflows, outflows and net per month and per category, amount or debit/credit columns found by name in four languages, decimal sums. DuckDB not needed so far |
| 29 | Sole proprietorship, GmbH or AG? | `swiss-legal-forms` | done (wave 3), reduced | facts of four forms (capital, liability, register, public deed, taxation; CO articles checked against the snapshot), which forms the figures allow, no recommendation |
| 30 | 12-month cash-flow forecast | `cash-flow-forecast` | done (wave 3) | monthly, quarterly or yearly items, lowest balance, months in the red; no statistical forecast |

Also approved (Louis, 2026-12-07), after the showcase waves: bank statements (camt.053)
reconciled with QR-bills, PDF reminders for unpaid invoices, pain.001 payment orders, IBAN
and bank lookup, Word letters, VAT and AHV deadlines exported to a calendar. Libraries are
added as optional extras when a skill needs them (Jinja2 and a PDF writer, `holidays`,
DuckDB, SymPy, ...). `beancount` is GPL-2.0: not a dependency of this Apache-2.0 project.

Done: `qr-payment-reconciliation` (camt.053 credits matched to invoices by QR or RF
reference only; partial, overpaid and open invoices; credits without a known reference
listed for a manual check; balance check; uploads of `.xml` files) and `swiss-payment-order`
(pain.001.001.09 file for domestic CHF/EUR transfers, validated against the ISO 20022
schema in the tests; the bank's SPS validation decides). PDF payment reminders exist as
the `payment-reminder` letter template.

## Wave 2

Benchmark tasks: `benchmarks/tasks-wave2.jsonl` (20 tasks, frozen in commit 23233c2 before the code).
Dates are graded as numbers written YYYYMMDD.

## Wave 1 (PR 13, merged)

- `swiss-payroll`: 2027 parameters (pensions +1.59 %, so BVG entry 23,040, coordination
  26,880, upper limit 92,160, minimum coordinated 3,840; contribution rates unchanged).
  Sources: Federal Council press release of 2026-10-02 and the OFAS fact sheet; key figures
  of the Neuchâtel compensation office for the unchanged rates and the upper limit.
- `swiss-rent-adjustment`: reference rate table (BWO/OFL, published 2026-12-01: 1.25 % since
  2025-09-02), increase +3 % per quarter point, reduction 1 - 1/(1 + 0.03 n) (2.91 %, 5.66 %,
  8.26 %, 10.71 %), optional 40 % of the CPI change and general cost increases, letter
  template filled by Python (no model).
- `swiss-pension-estimate`: AHV formula with the 2026 and 2027 minimum pensions, partial
  pension approximated by years/44, 13th pension, BVG legal minimum with the minimum
  interest of the year (1.25 % to 2026, 2 % in 2027), conversion 6.8 %, AVS 21 reference ages.
- Routing: with more than 12 skills, the word-overlap shortlist dropped the financial
  calculator for a savings question (it counted "how", "much", "for"). It now ignores
  function words in four languages, compares five-letter stems and also reads each skill's
  title and lexicon.
- Benchmark: `benchmarks/tasks-wave1.jsonl` (16 tasks, frozen in its own commit before the
  code). Not run live: a live run needs Louis's approval.

Known limits: the official AHV tables use income brackets, so the formula can differ from
the real pension by a few francs; the BVG estimate is the legal minimum, which most
pension funds exceed; the rent result does not judge local usual rents or the landlord's
return.
