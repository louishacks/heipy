# Heipy

**The Capability Layer for Swiss AI.** Skills for Apertus and other open models.

Heipy is a free, open-source (Apache-2.0) toolkit that lets a language model answer everyday
Swiss questions for people and small companies with figures it did not make up. The model
understands the request, picks a skill and explains the answer. Deterministic Python computes
the result, checks it a second, independent way, and records where every input came from:
federal law, official statistics, published rates.

It runs with Apertus, the open Swiss model, and with any OpenAI-compatible or Anthropic model.
Heipy improves the environment the model runs in, not the model itself.

> Heipy is an independent project. It is **not** affiliated with or endorsed by the Swiss AI
> Initiative, Public AI, Infomaniak or the institutions behind Apertus.

## How it works

1. **The model understands.** It chooses a skill from the catalogue and fills its form from a
   sentence or a document (CSV, PDF). Python checks that every value it extracted appears in
   the request, or asks a question instead of guessing.
2. **The person confirms.** In the Playground, the pre-filled form is shown as a card, with the
   origin of each value and any doubt. The person corrects it if needed.
3. **Python computes.** Registered tools compute the result from pinned, dated rule tables (VAT,
   payroll, pensions, ...), Swiss public data (BFS, SNB) or the request itself. No `eval()`, no
   model-generated code.
4. **Python verifies.** Each result is recomputed independently, and every figure of the
   model's explanation must be in the data or the request.
5. **Every result is traceable.** It separates `retrieved`, `computed` and `generated` values
   and lists its sources (institution, URL, dataset, retrieval date, period, units, licence).

## Quickstart

Requirements: Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
uv run heipy list
uv run heipy run financial-calculator --input examples/compound-interest.json --no-llm
```

Playground and API (no account, no build step), then open `http://127.0.0.1:8000/`:

```bash
uv sync --extra api --extra documents
uv run uvicorn heipy.api:app --no-access-log
```

With a model: copy [.env.example](.env.example) to `.env` and set `MODEL_PROVIDER` and its key,
then ask in plain language (French, German, Italian or English):

```bash
uv run heipy ask "Combien coûte un employé à 6'500 francs par mois en 2027 ?"
```

Swiss data skills need `uv sync --extra swissdata` for live calls; tests replay real recorded
replies offline ([docs/swiss-data.md](docs/swiss-data.md)).

From Python:

```python
import asyncio
from heipy import Runtime

runtime = Runtime.from_env()          # reads HEIPY_SKILLS_DIR, MODEL_PROVIDER, ...
result = asyncio.run(runtime.run_skill(
    "financial-calculator",
    inputs={"operation": "compound_interest", "principal": 10000, "annual_rate": 0.05, "years": 20},
))
print(result.data["result"])           # 26532.98, computed by Python and verified independently
print(result.answer)                   # model explanation (None without a model)
print(result.trace.steps)              # every step, duration, tokens, errors
```

CLI: `heipy list`, `heipy inspect <skill>`, `heipy validate <skill|path>`,
`heipy run <skill> --input inputs.json [--no-llm] [--trace trace.json]`, `heipy ask "..."`
(automatic routing), `heipy form <skill>`, `heipy letter`, `heipy probe` (measure the configured model),
`heipy bench run` (benchmarks).

## Skill catalogue

64 skills, each with tests, end-to-end cases in every language it declares, and its sources.
Display text is translated into French, German and Italian.

**Work and payroll**

| Skill | What it does | Source |
|---|---|---|
| `swiss-payroll` | Net salary, employee deductions, employer cost (AHV/IV/EO, ALV, BVG minimum), 2025-2027 | Federal laws, pinned per year |
| `swiss-payroll-batch` | Payslips of a whole team, e.g. from a CSV | Same tables |
| `payslip-check` | Check a payslip PDF: AHV/IV/EO, ALV and the net salary | Same tables |
| `swiss-notice-period` | Last day of employment after notice, probation, suspension by illness | CO 335b-336c |
| `swiss-vacation-days` | Holiday entitlement, pro rata, reductions for absence | CO 329a-329b |
| `swiss-working-days` | Working days between two dates, or N working days after a date, per canton | Cantonal public holidays |

**Family, health and pensions**

| Skill | What it does | Source |
|---|---|---|
| `swiss-family-allowances` | Child, training and birth allowances of a canton | OFAS table 2026 |
| `swiss-parental-leave` | Maternity and other-parent allowance (APG/EO) | LAPG, AHV/IV information centre |
| `swiss-lamal-deductible` | Yearly cost of each LAMal deductible, break-even | OAMal art. 93 and 103 |
| `swiss-pension-estimate` | AHV pension (LAVS art. 34, 13th pension), BVG minimum projection, reference age | OFAS amounts, BVG minimum interest |
| `swiss-pillar-3a` | Maximum pillar 3a deduction and the tax saving at a given marginal rate | OPP 3 limits 2025-2027 |

**Housing and household**

| Skill | What it does | Source |
|---|---|---|
| `swiss-rent-adjustment` | Rent change allowed by the reference rate and inflation, with a request letter | BWO/OFL reference rate history |
| `swiss-mortgage-affordability` | Yearly costs of a purchase, share of income, highest affordable price | Swiss Bankers Association rules |
| `rent-or-buy` | Owning against renting over a horizon | Computed |
| `car-cost` | Monthly cost of owning a car | Computed |

**Small companies and accounting**

| Skill | What it does | Source |
|---|---|---|
| `swiss-vat` | VAT by date, effective and net tax rate methods, registration threshold | LTVA and ESTV ordinance |
| `swiss-qr-bill` | Check QR-bill data, build its payload, create QR / RF references; payment part as a PDF (`POST /qr-bill/pdf`) | Swiss Payment Standards |
| `iban-check` | Check an IBAN, a BIC or a Swiss clearing number (IID): check digits, country format, bank from the SIX bank master | ISO 13616, SIX bank master |
| `swiss-payment-order` | pain.001 file to pay several invoices from the e-banking | Swiss Payment Standards, ISO 20022 |
| `qr-payment-reconciliation` | Which QR-bill invoices a camt.053 statement shows as paid | Swiss Payment Standards |
| `accounting-export-summary` | Inflows, outflows and net per month and category of a CSV or Excel export, or the tables of a PDF statement | Computed |
| `invoice-check` | Check an invoice PDF: VAT rates in force, VAT amounts, totals, UID and IBAN; reads its Swiss QR Code and compares it with the invoice | LTVA art. 25 and 26, Swiss Payment Standards |
| `swiss-annual-accounts` | Balance sheet and income statement (CO 959a, 959b) from a trial balance export | CO, SME chart structure |
| `swiss-closing-review` | Closing checks of a trial balance: balance, unusual balances, prior year, camt.053 bank balance, CO 725a and 725b | CO |
| `swiss-capital-loss` | Capital loss (CO 725a) and over-indebtedness (CO 725b) from capital, statutory reserves, assets and debts in a sentence | CO |
| `swiss-closing-entries` | Closing entries: accruals and deferrals (30/360), delcredere at given rates, tax provision | CO |
| `swiss-profit-allocation` | Legal reserve (CO 672), distributable profit, 35 % withholding tax on dividends | CO, LIA |
| `swiss-depreciation` | Depreciation schedule with the ESTV normal rates or a useful life, first year pro rata | ESTV notice A 1995 |
| `swiss-vat-return` | VAT return with the effective method by the ESTV figures, 200 to 510 | ESTV form 0535, LTVA |
| `swiss-vat-reconciliation` | Turnover, output and input tax in the books against the year's VAT returns | LTVA art. 72 |
| `swiss-shareholder-loan-interest` | Minimum or maximum interest on shareholder loans, hidden distribution and withholding tax | ESTV circular 2-218-DV-2026 |
| `swiss-gaap-fer-size` | Core FER or the other FER standards too, by the size criteria | Swiss GAAP FER foundation |
| `swiss-payroll-reconciliation` | Booked wages and contributions against the AHV wage declaration | AHVG, payroll rates |
| `audit-analytical-review` | Ratios of two years and the accounts whose change reaches the auditor's threshold | Computed |
| `audit-journal-tests` | Journal export: duplicates, round amounts, weekends, after year end, voucher gaps, Benford | Nigrini (2012) |
| `audit-sample` | Monetary unit sample with a repeatable seeded selection | Computed |
| `swiss-late-interest` | Late interest on an unpaid amount | CO 104 |
| `swiss-audit-requirement` | Ordinary or limited audit, opting out | CO 727, 727a |
| `swiss-legal-forms` | Facts of sole proprietorship, partnership, GmbH and AG (no recommendation) | CO |
| `break-even` | Break-even units and revenue | Computed |
| `leasing-or-loan` | Effective leasing rate, leasing against a loan | Computed |
| `cash-flow-forecast` | 12-month cash-flow plan and lowest balance | Computed |

**Law**

| Skill | What it does | Source |
|---|---|---|
| `swiss-law-lookup` | Exact text of an article of the CC, CO or CP (fr/de/it), with its citation | Pinned Fedlex snapshot |

**Swiss data**

| Skill | What it does | Source |
|---|---|---|
| `swiss-demographics` | Population of Switzerland or a canton by year, change and CAGR | BFS via `swiss-statistics-mcp` |
| `swiss-economic-indicators` | Inflation, unemployment, real GDP growth, nominal GDP | BFS and SECO via the SNB data portal |
| `chf-exchange-rates` | Annual average CHF exchange rates and their change | SNB via `swiss-snb-mcp` |
| `chf-daily-rate` | CHF rate of a currency on a given day, and an amount converted | ECB euro reference rates (cross rate by Python) |
| `swiss-purchasing-power` | What an amount from a past year is worth today | BFS CPI |
| `swiss-commune-lookup` | Canton, commune, BFS number and postal codes of a place, today's commune of a former one | BFS commune register, swisstopo (local copy) |

**Calculation and data**

| Skill | What it does | Source |
|---|---|---|
| `exact-calculator` | Arithmetic with exact fractions, so the model never computes in its head | Computed |
| `unit-converter` | Unit conversion from a fixed catalogue (length, area, volume, mass, energy, fuel consumption, recipes), exact factors with Pint | SI, NIST definitions |
| `equation-solver` | Equations and systems solved exactly (SymPy), with steps and every solution substituted back | Computed |
| `calculus` | Derivatives, integrals and limits (SymPy), checked numerically | Computed |
| `physics-formulas` | 26 school physics formulas (mechanics, electricity, ideal gas, waves, photons, gravitation, Coulomb) solved for any unknown, with unit conversion | Computed |
| `linear-algebra` | Determinant, inverse, rank, row echelon form, A x = b, product and eigenvalues with exact fractions | Computed |
| `measurement-uncertainty` | Significant figures, mean ± standard error and t interval, propagation of uncertainty through a formula | Computed |
| `lab-solutions` | Molar mass, molarity, dilutions, buffers (Henderson-Hasselbalch), PCR master mix, DNA/RNA from A260 | IUPAC atomic weights |
| `probability` | Binomial, Poisson, normal, Student t and chi-square probabilities and quantiles, factorials, combinations and permutations | Computed |
| `differential-equations` | Ordinary differential equations of order 1 to 3 with initial conditions (SymPy `dsolve`), characteristic equation, value at a point, checked numerically | Computed |
| `enzyme-kinetics` | Michaelis-Menten Km and Vmax (non-linear fit, Lineweaver-Burk shown), growth rate and doubling time | Computed |
| `dna-sequence` | GC content, reverse complement, transcription, translation, ORFs, molecular weight, primer Tm (SantaLucia 1998) | NCBI genetic code, published parameters |
| `financial-calculator` | Compound interest, future/present value, payments, inflation, CAGR | Computed |
| `statistical-analysis` | Descriptive statistics, correlation, regression, Welch t-test | Numbers in the request |
| `csv-data-analyzer` | Questions about a CSV or Excel table: profile, totals per group and month, duplicates, comparison of two files (DuckDB) | Your file |

Results can also become documents: letters as PDF (payment reminders, lease termination, rent
reduction, balance confirmations, limited audit report drafts), deadlines as `.ics`, and share links that recompute the result
([docs/outputs.md](docs/outputs.md)). To add a skill, see
[docs/writing-a-skill.md](docs/writing-a-skill.md).

## Benchmarks

Each task is answered by the model alone (`bare`) and with Heipy, graded deterministically
against values derived independently of the Heipy tools. A task is correct with Heipy only
if the right skill gave the right value; declining a question that cannot be answered counts as
correct. Full results, misses and costs: [docs/benchmarks.md](docs/benchmarks.md).

| Task set | Apertus v1.5 70B alone | Apertus + Heipy | Claude Opus 5.5 alone | Claude + Heipy |
|---|---|---|---|---|
| Main set, 36 tasks (run 2) | 6/36 | 33/36 | 32/36 | 36/36 |
| German and Italian, 24 tasks (run L) | 7/24 | 23/24 | 19/24 | 24/24 |
| Held-out, 32 tasks (run F) | 5/32 | 21/32 | not run | not run |
| Third set, 31 tasks (run G) | 4/31 | 28/31 | not run | not run |
| Accounting, 19 tasks (run A) | 3/19 | 12/19 | 19/19 | 16/19 |

Read these with care:

- **Small and not independent.** About 140 tasks in all, written by the same project that wrote
  the skills. The main and language sets were run after fixes drawn from earlier runs on the
  same tasks. The held-out and third sets were frozen before the fixes they measured, which
  makes them the fairest figures here.
- **Heipy can lose.** On the accounting set Claude did better alone (19/19) than with Heipy
  (16/19): the routing checks sent three QR-reference questions back for clarification. Fixed
  since, not re-run.
- **Narrow scope.** Heipy only answers what its skills cover; the gain on open questions
  outside the catalogue is not measured.
- **In progress:** a larger set of tasks that no one working on the code has seen, to check
  whether the gains generalise.

## Documentation

- Using Heipy: [Playground](docs/playground.md), [skill pages, journeys and widget](docs/web-pages.md), [skill library API](docs/library.md),
  [outputs: letters, calendar, share links](docs/outputs.md), [model providers](docs/models.md)
- Building skills: [architecture](docs/architecture.md), [writing a skill](docs/writing-a-skill.md),
  [skill format](docs/skill-format.md), [skill categories](docs/skill-categories.md),
  [showcase skills](docs/showcase-skills.md), [use cases](docs/use-cases.md),
  [community skills and the Skill Creator](docs/community-skills.md)
- Sources: [Swiss data through MCP](docs/swiss-data.md), [Swiss law (CC, CO, CP)](docs/swiss-law.md),
  [cantonal and federal sources](docs/cantonal-sources.md)
- Evaluation: [benchmarks](docs/benchmarks.md)
- Security and privacy: [security policy](SECURITY.md), [threat model](docs/threat-model.md),
  [secure deployment](docs/deployment-security.md), [security review 2026-12](docs/security-review-2026-12.md),
  [data protection (nFADP)](docs/privacy.md), [privacy notice template](docs/privacy-notice.md)
- Background: [ecosystem review](docs/ecosystem-review.md), [Phase 0 proposal (FR)](docs/phase-0-proposal.md),
  [roadmap](ROADMAP.md)

## Development

```bash
uv sync
uv run pytest
uv run ruff check src tests && uv run ruff format src tests
uv run mypy
```

Settings live in `.env` (template: [.env.example](.env.example)). `HEIPY_LOG_LEVEL=INFO`
prints one JSON line per run on stderr, without the content of requests; `HEIPY_CACHE_TTL_S`
sets how long live Swiss data answers are reused (default one hour). Working principles for
contributors are in [CLAUDE.md](CLAUDE.md).

## Licence

Apache-2.0. Data retrieved from Swiss public sources keeps its own terms of use, which every result
records.
