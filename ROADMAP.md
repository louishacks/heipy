# Roadmap

Heipy is a free, open-source toolkit: the model understands, deterministic and sourced Python
skills compute. It grows by adding skills and the shared primitives they need. Detailed history
of each phase is in the git log and in the linked docs.

## Next

- **Heipy for fiduciaries.** Move from single calculators to whole client files: the model
  links computed findings, explains them and words what goes to the client. First journey done
  as a prototype: `swiss-closing-prereview` and the page `/{lang}/prereview` (every closing
  check of a client at once, journal lines with the same amount as each difference, questions
  for the client, review note; fictitious demo file), with the bank reconciliation camt.053 ↔
  ledger and an export as a PDF note to sign and an Excel workbook (computed again, nothing
  kept); findings ticked and commented by the reviewer go into both files, and a
  reminder email to the client lists the missing documents and the open questions. A dropped
  ZIP or folder is sorted by client and year; findings show at once (the note follows), open
  the document lines they come from, and can be explained in one click (recomputed, kept in a
  client file on the reviewer's side). Next: test on real anonymised Bexio and
  Abacus exports, one live run with Apertus, then answering a client's question end to end and
  the annual client meeting brief.
- **Accounting for accounting firms.** Trial balance import (Bexio, Abacus), double entry,
  closing checks and entries, profit allocation, VAT and payroll reconciliation, in four lots;
  [docs/accounting-plan.md](docs/accounting-plan.md). Lot 0 done: uncovered bookkeeping
  requests are declined, and a 49-task accounting set is frozen outside the repository.
  Lot 1 done: `swiss-annual-accounts` and `swiss-closing-review` read a Bexio, Abacus or other
  trial balance export (formats still to be checked on real exports). Lot 2 done:
  `swiss-closing-entries` (accruals, delcredere, tax provision), `swiss-profit-allocation`
  (CO 672, withholding tax) and depreciation pro rata. Lot 3 done: `swiss-vat-return` (ESTV
  figures 200 to 510) and `swiss-vat-reconciliation` (books against returns, LTVA art. 72).
  Lot 4: `swiss-shareholder-loan-interest` (ESTV safe harbour 2026), `swiss-gaap-fer-size`
  and `swiss-payroll-reconciliation`; bookings from camt still to do. Audit procedures:
  `audit-analytical-review`, `audit-journal-tests` (Benford), `audit-sample` (MUS), and
  letters `balance-confirmation` (reply goes to the auditor) and `limited-audit-report`
  (draft, CO 729b).
- **Benchmark v2 follow-up.** First run done 2026-12-08 on 293 unseen tasks: Apertus 17 % to 78 %
  correct with Heipy (silent errors 62.5 % to 8.9 %), Claude 80 % to 87 % (15.4 % to 3.8 %);
  [docs/benchmark-v2.md](docs/benchmark-v2.md). Fixes since (missing dates and cantons asked
  for, number check, finance routing; [docs/benchmark-v2-fixes.md](docs/benchmark-v2-fixes.md))
  were measured offline only. Next: a new held-out set written before any result; the goal is a
  silent error rate under 3 %.
- **Tax.** Income and wealth tax, pension capital and pillar 3a savings per commune, from the ESTV
  tax calculator and its basic data. Waiting for ESTV's permission to use them; see
  [docs/cantonal-sources.md](docs/cantonal-sources.md).
- **Shared Swiss references** that every skill can cite:
  - legal search: find articles by topic over marginal notes, older versions by date, more laws
    (LTVA, LAVS, LACI) besides the CC, CO and CP;
  - institutions: which office, fund or court is competent, with its official address;
  - terminology: official terms in French, German, Italian and English, for routing and
    for answers.

## Then

- Skills: remaining candidates in [docs/showcase-skills.md](docs/showcase-skills.md),
  [docs/skill-categories.md](docs/skill-categories.md) and [docs/use-cases.md](docs/use-cases.md)
  (calendar deadlines, commune in figures). Done 2026-12-08: `unit-converter` (Pint) and
  `iban-check` (schwifty, SIX bank master).
- Primitives: number types and named roundings (centime, 5 centimes), dates and periods
  (pro rata, day counts), `heipy new` and `heipy test` for skill authors; move finance,
  statistics and payments onto the verification kit.
- Playground: CSV column mapping by the person, browser tests in CI, a second upload for the
  file comparison.
- Live measures not yet made: placeholder answers, units check and "explain simply" with
  explanations on; pre-fill from PDFs with Apertus; re-run of the accounting set after its fixes.
- Upkeep each January: payroll, pension, pillar 3a and family allowance tables for the new year
  (2027 family allowances when OFAS publishes them).
- Open-source release (Phase 7); name checks (GitHub, domains, Swissreg).

## Done

- **Model menu** (2026-12-18): the operator lists other models of the same provider in
  `MODEL_CHOICES` (each with its own prices when a budget is set); `GET /models` lists them,
  requests may pick one (`model`, refused unless listed), and the Playground header shows a
  menu when there is more than one, and so does the chat box of the home page.
- **Client file in one drop** (2026-12-21): the pre-review page takes the ZIP or folder as it is,
  Excel and PDF included (`POST /prereview/read`), reads figure 200 of the VAT returns and the
  total of the AHV wage statement, and runs at once. Findings are cards with the documents as
  tables side by side; journals with a debit and a credit account per row are read. The demo
  is one full fictitious year (`scripts/make_demo_dossier.py`) whose planted errors must all
  be found (`tests/test_demo_dossier.py`).
- **Clearer for fiduciaries** (2026-12-18): the home page question box is drawn as a chat with
  Heipy, with fiduciary example requests; a "For fiduciaries" band (closing pre-review, VAT,
  payroll, closing, checks) comes right after it, and business examples come first. Skill pages
  say what to write so that the form gets filled: required fields, other fields, and a complete
  example request (`data/asks/asks.yaml`).
- **Runtime hardening** ([docs/models.md](docs/models.md)): JSON replies with small syntax
  slips are repaired locally (`json-repair`, only for complete replies and only if no number
  changes) instead of a paid correction round; daily spending cap `MODEL_BUDGET_DAILY` next to
  `MODEL_BUDGET`, with a ledger read incrementally and shared by the API workers; ruff's
  security (`S`) and async (`ASYNC`) rules in CI.
- **Home page and pages about the project** (`landing.py`, `contact.py`): the home page in eight
  sections around "The 200% Swiss AI" (examples, how it works with the benchmark headline read
  from committed results, skill families, mission and vision, six "by Design" commitments,
  audiences, how to join, independence note); the full catalogue moves to `/{lang}/skills/`;
  manifesto, business (free and Business plans), research and education, developers, support,
  roadmap and FAQ pages in four languages; a contact form forwarded by SMTP, nothing stored.
- **Deployment on Infomaniak** ([docs/deploy-infomaniak.md](docs/deploy-infomaniak.md)):
  Docker image, Compose stack (Caddy TLS, Heipy, Redis on a unix socket, no ports but 80/443,
  read-only containers), OpenTofu for the Public Cloud instance, a Debian setup script
  (automatic security updates, SSH by key, fail2ban, restic backups encrypted before upload),
  and a GitHub Actions release to staging then production with approval. Infrastructure not
  created yet: waiting for the Public Cloud project and the domain.

- **Files: Excel, CSV and PDF** ([docs/tables-and-documents.md](docs/tables-and-documents.md)):
  `csv-data-analyzer` 0.2 answers questions about a CSV or Excel table with DuckDB (totals per
  group and per month, quarter or year, filters, duplicates, comparison of two files), the
  query built by Python and recomputed without DuckDB; `invoice-check` and `payslip-check`
  recompute a PDF invoice (VAT rates in force, VAT, totals, UID, IBAN) or payslip (AHV/IV/EO,
  ALV, net); Excel and PDF parsed in a time- and memory-limited worker (openpyxl,
  pdfplumber), which also gives PDF parsing its CPU time limit.

- **QR-bills and daily rates**: `invoice-check` 0.2 decodes the Swiss QR Code of an invoice
  PDF and compares it with the invoice; `POST /qr-bill/pdf` and a Playground button produce
  the QR-bill as an A4 PDF; `chf-daily-rate` gives the CHF rate of a day as a cross rate of
  the ECB euro reference rates, recomputed in Decimal.

- **Routing after benchmark v2, round 2** ([docs/benchmark-v2-fixes.md](docs/benchmark-v2-fixes.md#round-2-routing-scope-and-data-cache)):
  the model picks among 5 skills chosen by a weighted word shortlist (reference skill
  shortlisted for all 653 benchmark requests, 7 missed before with 12 candidates); subjects
  no skill covers are declined before any model call; `HEIPY_MCP_MODE=cache` for data.

- **Benchmark of the new skills** ([docs/benchmark-newskills.md](docs/benchmark-newskills.md)):
  114 tasks on 24 skills (6 with files) and the frozen accounting set; free offline checks
  (expected values, shortlist, scripted routing); fixes after the first run, including
  pasted tables filled by Python and the new skill `swiss-capital-loss`.

- **Benchmark page** (`/{lang}/benchmarks`): results by task set, model and mode, with silent
  errors, intervals, cost, breakdowns and caveats, built from the committed run summaries
  ([docs/benchmarks.md](docs/benchmarks.md#the-benchmark-page)).

- **Symbolic maths** ([docs/symbolic-maths.md](docs/symbolic-maths.md)): skills
  `equation-solver`, `calculus` and `physics-formulas` on SymPy, with an own parser (SymPy
  never reads text), a time- and memory-limited worker process and numerical checks with
  mpmath. Next candidates: geometry, percentages and rule of three, inequalities.

- **Sciences, lot 1** ([docs/sciences.md](docs/sciences.md)): primitives `chem.molar_mass`
  (IUPAC atomic weights), `lab.compute`, `bio.sequence`, `linalg.compute`, `measure.compute`,
  each with an independent check; skills `lab-solutions`, `dna-sequence`, `linear-algebra`
  and `measurement-uncertainty`, offered only when the request names their subject
  (`routing.require`).
- **Sciences, lot 2**: primitives `prob.compute` (binomial, Poisson, normal, combinatorics;
  checked with exact fractions and 40-digit mpmath) and `kinetics.compute` (Michaelis-Menten
  fit, growth curves; checked by a refit from another start and a fraction regression);
  skills `probability` and `enzyme-kinetics`; 11 more physics formulas with exact SI 2019
  constants filled in and named.
- **Sciences, lot 3**: Student t and chi-square in `prob.compute` (critical values, two-sided
  p-values; checked with the incomplete beta and gamma functions in mpmath); primitive
  `ode.solve` and skill `differential-equations` (SymPy `dsolve` behind the `symbolic`
  parser, derivatives rewritten to reserved names first; each solution differentiated
  numerically and put back into the equation and the initial conditions).

- **Community skills and the Skill Creator** ([docs/community-skills.md](docs/community-skills.md)):
  a page in four languages that writes a skill as data (inputs, dated constants with official
  sources, formulas, test cases), checks it and runs its tests live, then opens a GitHub pull
  request; primitive `formula.evaluate`/`formula.verify`; CI without network for
  `skills/community/`; trust levels (community, verified, official) with badges, owner and
  review date, automatic withdrawal of stale community skills.
  Skill Creator 2: step kinds `condition` (if/then/otherwise), `brackets` (progressive or
  step scales), `lookup` (value per option, canton or postcode), `date` (days, months,
  years, working days, adding to a date), rounding to 5 centimes, conditional messages, a
  result sentence and a chosen main result; one language is enough to propose (translations
  at review); a guided no-code editor in eight steps with templates, a formula builder and a
  live "Try it" panel (`POST /community/preview`); accessibility check of the whole flow in
  CI. Next: Python in a WebAssembly sandbox (V2), ratings and reports on the catalogue.

- **Phase 0, research and architecture**: [ecosystem review](docs/ecosystem-review.md),
  [proposal](docs/phase-0-proposal.md).
- **Phase 1, core runtime**: skill loader (Agent Skills spec + `skill.yaml`), tool registry with
  permissions, sequential workflows with timeouts and retries, results that separate retrieved,
  computed and generated values with sources, redacted traces, model adapter, CLI, CI.
- **Phase 2, first skill end to end**: `financial-calculator` with independent recomputation.
- **Phase 3, models**: OpenAI-compatible adapter (Infomaniak preset for Apertus), Anthropic
  adapter, budget ledger, `heipy probe`, automatic routing with grounding and clarification
  ([docs/models.md](docs/models.md)).
- **Phase 4, Swiss data**: pinned `swiss-statistics-mcp` and `swiss-snb-mcp` with recorded replies,
  SNB data portal for GDP and unemployment ([docs/swiss-data.md](docs/swiss-data.md)).
- **Phase 5, benchmark engine**: `heipy bench run`, eight task sets (main, accounting, held-out,
  third, three showcase waves, German and Italian), runs with Apertus and Claude, misses and costs published
  ([docs/benchmarks.md](docs/benchmarks.md)).
- **Skills**: 41 skills for work and payroll, family and pensions, housing, small companies and
  accounting, law, Swiss data and calculation (catalogue in the [README](README.md#skill-catalogue)).
- **Swiss territory reference** (`heipy.territory`): 26 cantons, 2,110 communes with BFS
  numbers, 5,719 localities with postal codes and commune mutations since 1960, from the BFS
  commune register and swisstopo (2026-12-08); the `territory` key of `skill.yaml` fills canton
  inputs from names, towns and postal codes and translates canton choices; skill
  `swiss-commune-lookup` ([docs/territory.md](docs/territory.md)).
- **Swiss law**: CC, CO and CP in French, German and Italian from a pinned Fedlex snapshot, with
  citations checked in generated text ([docs/swiss-law.md](docs/swiss-law.md)).
- **Primitives**: dated rule tables (`heipy.rules`), verification kit (`heipy.verify`),
  normalisation of numbers, dates and periods in four languages, grounding of every figure in
  generated text, placeholder answers, units on tool outputs, routing repairs and lexicons.
- **Phase 6, Playground and library API**: skill cards and forms generated from schemas, pre-fill
  from a sentence, CSV or PDF with the provenance of each value, confirmation card, PDF letters,
  `.ics` export, share links, interface and skill text in fr/de/it/en
  ([docs/playground.md](docs/playground.md), [docs/library.md](docs/library.md),
  [docs/outputs.md](docs/outputs.md)).
- **Web pages, journeys and widget**: one indexable page per skill and language (hreflang,
  sitemap, JSON-LD) with the skill's calculator, five life journeys (moving house, expecting a
  child, losing a job, retiring, starting a company) and an embeddable widget for partner sites
  ([docs/web-pages.md](docs/web-pages.md)).
- **UX review, lot 1** (2026-12-08): confirmation card in plain words (only what to check),
  advanced options folded, labelled headline figure, result keys and rates in the reader's
  language, interface in the language of the question, "calculator" instead of "skill".
- **UX review, lot 2** (2026-12-08): one home page (`/{lang}/`) with a question box, journeys
  first and calculators grouped by audience; same header and footer in the Playground; "describe
  it in your own words" on every calculator page; secondary parts of a result folded.
- **UX review, lot 3** (2026-12-08): Benchmark page folded around its headline set; Skill
  Creator asks one language first and the GitHub account last, with no problem list before the
  first word; widget without its "Form" heading; the field list of calculator pages folded.
- **UX polish, night of 2026-12-08**: home page about half as long (compact lists per category,
  links to each audience, a filter box), a "Science and study" audience for maths, physics,
  statistics, chemistry and biology; result tables with right-aligned numbers and amounts in
  cents, rates per period in %, no repeated "Details"; a file field (`documents` in
  `skill.yaml`) takes its file where it is, by button or drag and drop; axe 0 violations.
- **Accessibility check in CI** (2026-12-08): axe-core in Chromium on every kind of page and the
  main flows, four languages, desktop and phone, against an offline server with a scripted model
  (`scripts/ui_server.py`, `tests/browser/`).
- **CSV columns chosen by the person** (2026-12-08): when the headers of a CSV or Excel file do
  not name the fields, the person picks the column of each value from a preview, then Python
  reads the cells (`status: "columns"` drafts, `columns` on `/prefill/document`); no model.
- **Small UX fixes** (2026-12-08): large amounts grouped in form inputs (25'000), operations in
  two even columns on phones, full-width title and description in the Skill Creator, and the
  categories physics, chemistry and biology for community skills.
- **Tool sentences in fr/de/it** (2026-12-08): assumptions, result lines, table rows, check
  messages and sources written by Python shown in the reader's language from a catalogue of
  templates (`heipy.phrases`, `data/phrases/phrases.yaml`, about 480 templates); results keep
  the English text.
- **Quality**: strict mypy, end-to-end tests of every skill in each declared language, structured
  logs without request content, cache of live data ([docs/architecture.md](docs/architecture.md)).
- **Security and privacy**: API keys, rate limits, size limits, strict headers, no retention by
  default, secret and dependency scans in CI, threat model, security review, nFADP notes and a
  privacy notice template ([SECURITY.md](SECURITY.md), [docs/privacy.md](docs/privacy.md)).
  Encryption in transit (TLS-only model, Redis and data links, HSTS) and at rest (encrypted
  run traces) ([docs/encryption.md](docs/encryption.md)).
