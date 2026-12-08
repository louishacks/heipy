# Peritus

**The Capability Layer for Swiss AI.** Skills for Apertus and other open models.

Peritus is an open-source runtime that makes open-weight language models more useful on specialised
tasks. It does this by improving the environment the model runs in, not the model itself. The runtime
combines domain knowledge, deterministic Python tools, Swiss public data and structured workflows.

> **Status:** Phase 5 complete, plus an SME accounting pack (VAT, payroll, QR-bill). Eleven skills, Swiss data from BFS and SNB through pinned MCP
> servers with recorded replies, Apertus via Infomaniak, automatic routing. Measured results:
> [docs/models.md](docs/models.md). Benchmark (36 tasks): Apertus 6/36 alone, 33/36 with Peritus;
> Claude Opus 5.5 32/36 alone, 36/36 with Peritus ([docs/benchmarks.md](docs/benchmarks.md)).
>
> Peritus is an independent project. It is **not** affiliated with or endorsed by the Swiss AI Initiative,
> Public AI, Infomaniak or the institutions behind Apertus.

## Research question

*To what extent can deterministic skill orchestration compensate for the limitations of open-weight
language models on specialised tasks?* This is a hypothesis to test. Negative results will be published.

## Principles

1. The LLM understands, interprets, selects and explains.
2. Python computes, transforms, aggregates and validates.
3. APIs and MCP servers retrieve information.
4. Workflows orchestrate; tests verify; sources make results traceable.

## Skills

| Skill | What it does | Data |
|---|---|---|
| `exact-calculator` | Arithmetic expressions evaluated with exact fractions (percentages, powers, rounding), so the model never computes in its head | none (computed) |
| `financial-calculator` | Compound interest, future/present value, inflation adjustment, CAGR | none (computed) |
| `statistical-analysis` | Descriptive statistics, correlation, regression, Welch t-test | numbers in the request |
| `csv-data-analyzer` | Profile a CSV file (types, statistics, missing values, correlations) | local file |
| `swiss-demographics` | Population of Switzerland or a canton by year, change and CAGR | BFS via `swiss-statistics-mcp` |
| `swiss-economic-indicators` | Inflation, unemployment rate, real GDP growth, nominal GDP by year | BFS and SECO via the SNB data portal |
| `chf-exchange-rates` | Annual average CHF exchange rates and their change | SNB via `swiss-snb-mcp` |
| `swiss-vat` | VAT by date: add/extract VAT, effective vs net tax rate method, registration threshold | pinned table of LTVA and ESTV ordinance |
| `swiss-payroll` | Net salary, employee deductions and employer cost (AHV/IV/EO, ALV, BVG minimum) | pinned table of the federal laws, per year |
| `swiss-qr-bill` | Check QR-bill data and build its payload; create QR / RF references | none (check digits computed) |
| `swiss-law-lookup` | Exact text of an article of the CC, CO or CP (fr/de/it), with its citation | pinned Fedlex snapshot |
| `swiss-rent-adjustment` | Rent change allowed by the reference mortgage rate (and 40 % of inflation), with a reduction request letter in fr/de/it/en | pinned BWO/OFL reference rate history |
| `swiss-working-days` | Working days between two dates or N working days after a date, by canton | public holidays of the 26 cantons (`holidays` package) |
| `swiss-notice-period` | Last day of an employment after notice: probation, legal or agreed notice, suspension by illness (CO 335b-336c) | Code of Obligations |
| `swiss-vacation-days` | Holiday entitlement, pro rata, reductions for absence, days left (CO 329a-329b) | Code of Obligations |
| `swiss-mortgage-affordability` | Yearly costs of a home purchase, their share of income, highest affordable price | Swiss Bankers Association rules and stated bank practice |
| `swiss-lamal-deductible` | Yearly cost of each LAMal deductible for expected medical costs, break-even | OAMal art. 93 and 103; premiums given by the person |
| `swiss-pillar-3a` | Pillar 3a maximum deduction of the year and the tax saving at a given marginal rate | pinned OPP 3 limits (2025-2027) |
| `car-cost` | Monthly cost of owning a car (depreciation, energy, fixed costs, interest) | none (computed) |
| `rent-or-buy` | Cost of owning a home against renting a similar one over a horizon | none (computed) |
| `swiss-family-allowances` | Child, training and birth allowances of a canton | OFAS table 2026 (pinned) |
| `swiss-parental-leave` | Maternity and paternity allowance (APG/EO) | AHV/IV information centre, LAPG |
| `swiss-purchasing-power` | What an amount from a past year is worth today | BFS CPI via the SNB data portal |
| `swiss-late-interest` | Late interest on an unpaid amount (CO 104) | none (computed) |
| `swiss-audit-requirement` | Ordinary or limited audit, opting out (CO 727, 727a) | none (computed) |
| `swiss-depreciation` | Depreciation schedule with the ESTV normal rates | ESTV notice A 1995 (pinned) |
| `break-even` | Break-even units and revenue | none (computed) |
| `leasing-or-loan` | Effective leasing rate and leasing against a loan | none (computed) |
| `cash-flow-forecast` | 12-month cash-flow plan, lowest balance | none (computed) |
| `swiss-legal-forms` | Facts of sole proprietorship, partnership, GmbH and AG (no recommendation) | Code of Obligations |
| `swiss-payroll-batch` | Payslips of a whole team, e.g. from a CSV | pinned payroll parameters |
| `accounting-export-summary` | Inflows, outflows and net per month and category of a CSV export | none (computed) |
| `swiss-payment-order` | A pain.001 file to pay several invoices from the e-banking | Swiss Payment Standards (SIX), ISO 20022 |
| `qr-payment-reconciliation` | Which QR-bill invoices a camt.053 bank statement shows as paid | Swiss Payment Standards (SIX) |
| `swiss-pension-estimate` | AHV pension (formula of LAVS art. 34, 13th pension), BVG legal-minimum projection, reference age | pinned OFAS amounts and BVG minimum interest |

Swiss data skills need `uv sync --extra swissdata` for live calls. Tests replay real recorded
replies offline: see [docs/swiss-data.md](docs/swiss-data.md).

## Skill library API

Every skill is also a form, generated from its input schema. The model chooses the skill and
pre-fills the form from a sentence or a document (CSV, PDF); the person confirms, then Python
computes. See [docs/library.md](docs/library.md) (`uv run --extra api uvicorn peritus.api:app`).

## Playground

The same server shows the library in the browser at `http://127.0.0.1:8000/`: search or pick a
skill, check the pre-filled form, get the verified result with its sources, trace and a PDF
export, in French, German, Italian or English. No account and no build step. See
[docs/playground.md](docs/playground.md).

```bash
uv sync --extra api --extra documents
uv run uvicorn peritus.api:app
```

## Quickstart (development)

```bash
uv sync
uv run pytest
uv run peritus --help
```

```bash
uv run peritus list
uv run peritus run financial-calculator --input examples/compound-interest.json
```

```python
import asyncio
from peritus import Runtime

runtime = Runtime.from_env()          # reads PERITUS_SKILLS_DIR, MODEL_PROVIDER, ...
result = asyncio.run(runtime.run_skill(
    "financial-calculator",
    inputs={"operation": "compound_interest", "principal": 10000, "annual_rate": 0.05, "years": 20},
))
print(result.data["result"])           # 26532.98, computed by Python and verified independently
print(result.answer)                   # model explanation (None without a model)
print(result.trace.steps)              # every step, duration, tokens, errors
```

CLI: `peritus list`, `peritus inspect <skill>`, `peritus validate <skill|path>`,
`peritus run <skill> --input inputs.json [--no-llm] [--trace trace.json]`,
`peritus ask "How much is CHF 10'000 after 20 years at 5 %?"` (automatic routing, needs a
model), `peritus probe` (measure the configured model, see [docs/models.md](docs/models.md)).

Settings live in `.env` (template: [.env.example](.env.example)). `PERITUS_LOG_LEVEL=INFO`
prints one JSON line per run on stderr, without the content of requests;
`PERITUS_CACHE_TTL_S` sets how long live Swiss data answers are reused (default one hour).

## Documentation

- [Architecture](docs/architecture.md): layers, one run step by step, time limits, cache, logs
- [Writing a skill](docs/writing-a-skill.md): a worked example, from tool to tests
- [Skill format](docs/skill-format.md)
- [Model providers](docs/models.md)
- [Swiss data through MCP](docs/swiss-data.md)
- [Security policy](SECURITY.md), [threat model](docs/threat-model.md), [secure deployment](docs/deployment-security.md)
- [Data protection (nFADP)](docs/privacy.md) and a [privacy notice template](docs/privacy-notice.md)
- [Ecosystem review](docs/ecosystem-review.md)
- [Phase 0 proposal (FR)](docs/phase-0-proposal.md)
- [Roadmap](ROADMAP.md)

## Licence

Apache-2.0. Data retrieved from Swiss public sources keeps its own terms of use, which every result
records.
