# Roadmap

## Done
- Phase 0 — Research and architecture ([ecosystem review](docs/ecosystem-review.md), [proposal](docs/phase-0-proposal.md))
- Phase 1 — Core runtime: skill loader (Agent Skills spec + `skill.yaml`), tool registry with permissions, sequential workflow executor (references, timeouts, retries, optional steps), structured results with provenance labels and sources, redacted JSON traces, `ModelAdapter` with prompt-based structured output and bounded repairs, Mock adapter, CLI (`list`, `inspect`, `validate`, `run`), 80 unit tests, CI.
- Phase 2 — Financial Calculator, end to end: `finance.calculate` (compound interest, future value, present value, inflation adjustment, growth rate / CAGR, via numpy-financial), `finance.verify` (independent closed-form recomputation), workflow with output-schema and consistency checks, optional grounded explanation, CLI examples, end-to-end tests.
- Phase 3 — Model integration (complete)
  - Done: OpenAI-compatible adapter (Infomaniak preset), native JSON-schema mode with fallback, budget cap with usage ledger, `.env` loading, `peritus probe`.
  - Done: live probe of Apertus v1.5 70B on Infomaniak (chat, json_schema and tool calling all work; see docs/models.md).
  - Done: automatic routing (word-overlap shortlist, enum selection with "none", schema-constrained extraction, deterministic grounding check, clarification), `peritus ask`.
  - Done: first live run with Apertus (explanation + 9 routed requests, 8/9 correct, all figures exact; see docs/models.md) and fixes for what it revealed.
  - Done: second and third live runs confirmed the fixes; skill selection now asks for the plain skill name (Apertus answered with the bare name even in json_schema mode).
  - Done: one-call selection confirmed live (~450 ms). Total live testing cost: CHF 0.061.

- Phase 4 — Swiss data and analysis skills
  - Done: `McpGateway` for pinned `swiss-statistics-mcp` 0.9.0 and `swiss-snb-mcp` 0.5.0 over stdio, with live, record and replay modes; real replies recorded on 2026-12-07 and replayed in tests ([docs/swiss-data.md](docs/swiss-data.md)).
  - Done: skills `swiss-demographics` (BFS population), `swiss-economic-indicators` v0.1 (annual inflation from the monthly CPI), `chf-exchange-rates` (SNB annual averages), `statistical-analysis`, `csv-data-analyzer`.
  - Found live: both servers report failures inside successful replies; BFS STAT-TAB often times out on the first query; `bfs_search_tables` finds nothing; swiss-snb-mcp truncates cube data at 8000 characters and rejects `lang` sent as a string. All handled and documented.
  - Done: GDP (real and nominal) and the SECO unemployment rate through the SNB data portal API (allow-listed direct calls), since the MCP servers cannot deliver them.

## In progress
- Phase 5 — Benchmark engine
  - Done: Anthropic adapter (Claude, official SDK, native JSON schema, budget), 36 tasks with independently derived expected values, `peritus bench run` (bare vs Peritus, deterministic grading, versioned JSON/Markdown results). See [docs/benchmarks.md](docs/benchmarks.md).
  - Done: first live run (Apertus 6→30/36 with Peritus, Claude Opus 5.5 32→33/36; CHF 0.78 total), results and failures in docs/benchmarks.md.
  - Done: fixes for what the run found: year ranges ("2020-2024") in the grounding check, longer BFS retry delays (`retry_delay_s`), a check that every number in the request is used (one corrected extraction, then clarification), extraction refusals graded as clarification.
  - Done: second live run after the fixes: Apertus 6→33/36 with Peritus, Claude 32→36/36, no wrong value returned (CHF 0.77).
  - Done: benchmark v2 written and frozen before any result (2026-12-08): 391 tasks, 28 skills, fr/de/it/en, 59 clarification or refusal tasks, expected values from the legal texts and from BFS/SNB/OFAS data downloaded directly; public dev split (98) and held-out split (293) kept outside Git, hashes in `benchmarks/v2/MANIFEST.json`; grading now separates silent errors, abstentions and failures ([docs/benchmark-v2.md](docs/benchmark-v2.md)).
  - Next: first live run of benchmark v2 (needs approval of the cost estimate).

- SME accounting pack (from [docs/use-cases.md](docs/use-cases.md))
  - Done: `swiss-vat` (rates by date 2018-2026+, effective and net tax rate methods, the ten net tax rates of SR 641.202.62, registration threshold), `swiss-payroll` (AHV/IV/EO, ALV with its ceiling, BVG legal minimum, family allowance minimums; 2025-2027 parameters), `swiss-qr-bill` (IG 2.3 checks, payload via `qrbill`, QRR/SCOR references). Rules are pinned tables with Fedlex sources, labelled `retrieved`; every result is recomputed independently.
  - Done: 19 accounting benchmark tasks written before any run (`benchmarks/tasks-accounting.jsonl`).
  - Next: live run of the accounting tasks (bare vs Peritus); yearly update of the pinned tables each January.

## Runtime hardening
- Done: strict mypy in CI (and the latent bugs it found), an in-memory cache of live MCP/API answers (`PERITUS_CACHE_TTL_S`), a deadline on MCP calls, structured JSON log events without request content (`peritus.log`), a 200-run concurrency check, [architecture](docs/architecture.md) and [writing a skill](docs/writing-a-skill.md) docs.

## Generic primitives
- Done: `peritus.rules` (dated, sourced rule tables with staleness notes; VAT and payroll use them), `peritus.verify` (exact fractions, named tolerances, common `Verification`), built-in `verified` workflow schema replacing five identical copies.
- Done: primitives for request understanding and reliable answers (Louis's priorities 1, 4, 7): `peritus.normalize` (numbers, percentages, amounts, dates, quarters, year ranges, relative periods in fr/de/it/en; fed to extraction and grounding, no change on the 147 recorded extractions), `calc.evaluate` + skill `exact-calculator` (own parser, exact fractions, 50-digit check), `peritus.grounding` (every figure of a generated answer must be in the data or the request; one rewrite, then dropped).
- Done: placeholder answers (`peritus.facts`): the model writes figures as `{fact_id}` and Python fills them, with totals of lists precomputed. Built after the live run where the number check caught two arithmetic errors by Apertus (a wrong sum, a dropped digit). Not measured live yet.
- Done: units on tool outputs (`peritus.units`): rates, changes and CAGR are declared as ratios, shown only as percentages in facts, and refused by the number check when written as a bare decimal or as "0.0284 %". Built after live runs D/E where Apertus wrote both. Not measured live yet.
- Done: routing repairs (`peritus.repair`), from the 8 Apertus misses of runs D/E: identifiers copied by Python, skill lexicons (`lexicon` in `skill.yaml`, VAT from LTVA art. 25 and 10), answer-format instructions ignored by the unused-value check, and one guided re-extraction (listing the schema's operations) before any clarification. 32 held-out tasks frozen before this code. Not measured live yet.
- Done: run F on the held-out tasks (Apertus 21/32, bare 5/32), then fixes from its misses (date read from the request, retry without the failed operation, payroll lexicon, German compounds, typographic operators) and a third task set frozen before them. Not measured live yet.
- Done: run G on the third set (Apertus 28/31, bare 4/31); the calculator now reads decimal commas, comma thousands and "x % of y" (its 2 misses). Decision (Louis, 2026-12-07): stop case-by-case fixes; next is a confirmation card in the web playground, shown only when routing had a doubt.
- Not measured yet: the effect on Apertus. Needs a live run with explanations on (the published runs used `explain=False`).
- Later candidates: Swiss entities (cantons, OFS commune numbers, NPA, NOGA), other units and currencies, business days and cantonal holidays, table operations, sourced Fedlex citations, single-question clarification.
- Next: number types and named roundings (centime, 5 centimes), dates and periods (prorata, day counts), `peritus new` and `peritus test` for skill authors; move finance, stats and payments onto the verification kit.

## Quality
- Done: end-to-end tests of every skill in French, German, Italian and English (44 cases, offline, Swiss data replayed), required for each declared language. They found and fixed: frequencies "pro Monat", "al mese", "par semaine" not read as 12/52 payments; numbers of CSV data pasted in a request reported as unused; German compounds ("Hotelübernachtung", "Bruttojahreslohn") and Italian wordings ("stipendio annuo") missed by the lexicons. Extended to the 20 skills of 2026-12-07 (80 cases), it also found: with more than 12 skills the word shortlist dropped the right skill for Italian and German requests (fixed with `keywords` in SKILL.md metadata, and a test that keeps each case's skill in a shortlist of 8); "7 l aux 100 km" and "pilier 3a" stopped routing as unused numbers.
- Benchmark tasks in German and Italian (`benchmarks/tasks-languages.jsonl`, 24 tasks). Run L (2026-12-08, CHF 0.82): Apertus 7/24 alone, 23/24 with Peritus; Claude 19/24 alone, 24/24 with Peritus. See [docs/benchmarks.md](docs/benchmarks.md).

## Later
- Next skills: candidates and ranking in [docs/use-cases.md](docs/use-cases.md) (accounting first).
- Done: Swiss codes as a cited source (`peritus.law`, tool `law.article`, skill `swiss-law-lookup`): CC, CO and CP in French, German and Italian from a pinned Fedlex snapshot (2026-12-07), and a citation check in the number check of generated text. See [docs/swiss-law.md](docs/swiss-law.md). Next: search by topic over marginal notes, older versions by date, other laws (LTVA, LAVS, LACI).
- Showcase skills (30 everyday questions for a first use): plan and status in [docs/showcase-skills.md](docs/showcase-skills.md).
  - Done (wave 1): payroll 2027 parameters, `swiss-rent-adjustment` (reference rate, inflation, request letter), `swiss-pension-estimate` (AHV formula, 13th pension, BVG minimum, reference age), a shortlist that ignores function words; 16 benchmark tasks frozen before the code, not run live.
  - Done (wave 2, first part): `swiss-working-days` (count or add working days per canton, `holidays` package), `swiss-notice-period` (CO 335b-336c), `swiss-vacation-days` (CO 329a-b), `swiss-mortgage-affordability`, `swiss-lamal-deductible`, `swiss-pillar-3a`, `car-cost`; wave-2 tasks frozen before the code.
  - Done (wave 2, second part): `financial-calculator` operation `payment` (savings goal, loan instalment), `rent-or-buy`, `swiss-family-allowances` (OFAS 2026 table; 2027 to add when published), rent reduction letter as a shared `Letter`, fr/de/it translations, a shortlist that also reads translated titles.
  - Done (wave 3, first part): `swiss-late-interest` (CO 104), `swiss-audit-requirement` (CO 727, 727a), `swiss-depreciation` (ESTV A 1995 rates), `break-even`; tools in `peritus.tools.business`.
  - Done (wave 3, second part): `leasing-or-loan`, `cash-flow-forecast`, `swiss-legal-forms` (facts, no recommendation); tools in `peritus.tools.sme`. Lexicon values now count as found in the request.
  - Done (wave 3, third part): `swiss-payroll-batch` (payslips of a team from a CSV, `payroll.batch`), `accounting-export-summary` (`peritus.tools.ledger`).
  - Done: `swiss-parental-leave` (maternity and other-parent allowances), `swiss-purchasing-power` (CPI).
  - Next: wave 2 rest (communes), PDF payslips, then IBAN/bank lookup and calendar deadlines.
  - Done: `swiss-payment-order` (pain.001 credit transfers, domestic).
  - Done: `qr-payment-reconciliation` (camt.053 matched to QR-bill invoices by reference).
- Skill categories for citizens and companies: feasibility and first wave in [docs/skill-categories.md](docs/skill-categories.md) (housing, work, family, pensions, deadlines first; payroll tables need 2027 values before January).
- Phase 6 — Web Playground as a skill library ([docs/library.md](docs/library.md)).
  - Done (infrastructure, no UI): `peritus.catalog` (cards, one form per operation generated from the input schema, percentages converted exactly, per-field errors, `peritus form`), `peritus.prefill` (drafts: skill chosen and form filled without running, provenance of every value checked by Python, doubts), `peritus.documents` (CSV filled by Python, PDF text layer read by the model, row/page of each value, `documents` key in `skill.yaml`), `peritus.api` (FastAPI: catalog, forms, pre-fill from a sentence or a file, run on confirmed values with edits recorded).
  - Not measured live yet: pre-fill from PDFs with Apertus.
  - Done: free outputs for any skill ([docs/outputs.md](docs/outputs.md)): letters ready to send as PDF (`peritus.letters`, templates for payment reminders and lease termination in fr/de/it/en, CC/CO/CP citations checked), deadlines exported as `.ics`, stateless share links that recompute the result, and an "explain simply" style for explanations (not measured live yet).
  - Done: the Playground UI ([docs/playground.md](docs/playground.md)): static files served by the API at `/` (no build step, no outside asset, strict CSP), library by category with filter, search that pre-fills (or keyword search without a model), confirmation card with doubts and the provenance of each value, forms for every field type, CSV/PDF upload, result with verification, sources, trace and PDF export (print), interface in fr/de/it/en, light/dark, accessible.
  - Done: skill titles, descriptions, form labels, operations and choices in fr/de/it (`translations.yaml` per skill, `?lang=` on the catalog routes), for the 16 skills.
  - Done: letters and calendar in the Playground (letter templates as forms with preview and PDF, the letter drafted by a skill shown with copy/download, "add to my calendar" for date results).
  - Next: CSV column mapping by the person; browser tests in CI.
  - Done: API protection (`peritus.security`): optional API keys, per-client rate limits (lower on model routes), request size limit, strict headers, `GET /privacy`; no traces or content logs in the API by default; hardened upload reading; gitleaks and pip-audit in CI, Dependabot; `SECURITY.md`, threat model, nFADP notes and privacy notice template. Also done: privacy notice in de/it, optional Redis backend for shared rate limits, security review of letters, share links, `.ics` and the Playground ([docs/security-review-2026-12.md](docs/security-review-2026-12.md), 6 fixes). Next: per-request CPU timeout for PDF parsing, browser tests in CI.
- Phase 7 — Open-source release.

## Open inputs
- Name checks: GitHub, domains, Swissreg.
