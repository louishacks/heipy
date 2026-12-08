# Skill categories: what is feasible in Peritus with Apertus

Research note, 2026-12-07. No code, no paid model runs. It assesses the categories proposed
in the project chat (Mathematics, Physics, Biology, Accounting, Finance, Administration,
Tax, plus Housing, Work, Pensions, Insurance and health, Family, Law and deadlines,
Mobility and energy, Swiss statistics, Trade and customs, Agriculture) against the way
Peritus works. It extends [use-cases.md](use-cases.md), which ranked accounting skills.

Figures quoted below were checked online on 2026-12-07 (sources at the end). They are
here to show what a rule looks like, not as pinned values: every value must still go into
a dated `RuleTable` with its official source before a skill ships.

## How a category is judged

A Peritus skill is a small sequential workflow: Apertus picks the skill and fills a form
(from the sentence, by hand, or from a document); Python computes with dated, sourced
rules and recomputes independently; Apertus explains with `{fact}` placeholders. So a
category fits when:

1. **Deterministic core.** The answer follows from a formula or a lookup in a public
   rule, not from judgement. Judgement (is this dismissal abusive? which origin rule
   applies?) stays outside the skill.
2. **Citable source.** The rule is in federal or cantonal law (Fedlex, cantonal
   collections) or in an official publication (OFAS, ESTV, OFL, BAG, ElCom).
3. **Reachable data.** Either a small pinned table, or open data reachable through a
   pinned MCP server or an official API that can be recorded for tests.
4. **Bounded maintenance.** Few tables, a known update calendar, little cantonal variance.
5. **Low legal risk.** The skill computes; it does not advise. Dates, sources and limits
   are shown with every result.
6. **What Apertus must do is within reach.** Benchmarks so far ([benchmarks.md](benchmarks.md)):
   routing is strong (32/32, 28/28 on fresh tasks), extraction is the weak point. Runs F
   and G showed the typical misses: an implicit date left out, the wrong operation in a
   skill with several operations (finance), a category not recognised (bread at the
   normal VAT rate), and notation (decimal commas, "x % de y"). With a confirmation card,
   20/28 and 27/28 numeric tasks needed no correction ([offline count](benchmarks.md#confirmation-card-measured-offline)).
   So the easiest skills have one or two operations, a few explicit numbers and dates,
   and categories that a lexicon can name; the hardest need many implicit inputs or a
   choice between many similar formulas.
7. **Licence.** Laws and official decisions are not protected by copyright (LDA art. 5).
   Open data on opendata.swiss comes under several licences: some federal datasets
   (for example some OFS and BAZG ones) need the owner's permission for commercial use,
   which matters because companies will use Peritus. Check each dataset.

Scale used in the tables: **High / Medium / Low**. "Apertus load" is how hard the
extraction is, given the findings above.

## Summary ranking

| Rank | Category | Deterministic core | Data | Cantonal variance | Legal risk | Apertus load | Verdict |
|---|---|---|---|---|---|---|---|
| 1 | Accounting (SME) | High | Pinned tables | Low | Low | Medium | Continue (3 skills built) |
| 2 | Housing | High (rent), Medium (mortgage) | Pinned + CPI via MCP | Low | Medium | Medium (dates) | **First wave** |
| 3 | Work and employment | High | Pinned + holidays | Medium (holidays, sick-pay scales) | Medium | Medium (dates) | **First wave** |
| 4 | Pensions | High (rules), Medium (personal data) | Pinned OFAS tables | Low | Medium | Low | **First wave** |
| 5 | Family | High | Pinned, one cantonal table | Medium (allowances) | Low | Low | **First wave** |
| 6 | Law and deadlines | High (date arithmetic) | Pinned + holidays | Medium (court holidays) | High (missed deadline) | Medium | First wave, narrow scope |
| 7 | Finance (personal) | High | Built-in + SNB | None | Medium (no advice) | High (operation choice) | Extend carefully |
| 8 | Swiss statistics | High (retrieval) | MCP servers (pinned) | None | Low | Low | Extend as data allows |
| 9 | Insurance and health | High (deductible), Low (subsidies) | Open premiums data | High (subsidies) | Medium | Low | Second wave (deductible only) |
| 10 | Mathematics | High | None | None | None | Medium (notation) | As primitives |
| 11 | Mobility and energy | Medium | ElCom open data | High (tax deductions) | Low | Medium | Second wave (electricity cost) |
| 12 | Tax | Medium (federal), Low (cantonal) | Unclear API or 26 tariffs | Very high | High | Medium | Federal part later; cantonal on hold |
| 13 | Administration | High (identifiers, lookups) | Registers via MCP | Medium | Low | Low | Split into primitives |
| 14 | Physics | High | Constants table | None | None | High (formula, units) | Units primitive only |
| 15 | Trade and customs | Medium (import VAT), Low (duties) | No documented open API found | None | Medium | High | Later |
| 16 | Agriculture | High (SAK/UMOS) | Pinned ordinances | Low | Low | Medium | Niche; later |
| 17 | Biology | Low (outside teaching) | — | None | High (health) | Medium | Teaching formulas only; no medical calculations |

## Category by category

### Accounting

Already the strongest category: `swiss-vat`, `swiss-payroll`, `swiss-qr-bill` exist, with
benchmark tasks. Next candidates from [use-cases.md](use-cases.md): tax depreciation (ESTV
Merkblatt A 1995), audit and bookkeeping obligations (CO 727, 957), safe-harbour interest
rates (ESTV circulars, yearly).

- **Maintenance:** January each year. **Urgent:** payroll tables only cover 2025-2026.
  2027 values are already published (for example the AHV minimum contribution for the
  self-employed rises from 530 to 541 francs; the BVG minimum interest rate from 1.25 %
  to 2 %). Without an update, 2027 requests will be refused by the rule table.
- **Apertus:** VAT categories need lexicons (run G missed bread); everything else is
  explicit numbers.

### Finance

`financial-calculator` covers compound interest, present and future value, inflation and
CAGR. Useful additions: loan and lease amortisation, a consumer-credit check (the maximum
interest rate is set by the Federal Council under the Consumer Credit Act; pin it from
the ordinance), the cost of a lump sum versus a pension.

- **Risk:** computing is fine; recommending a product is personal financial advice. The
  skill must not choose for the user.
- **Apertus:** the weakest area in the benchmarks (4 wrong operations in run F). More
  operations in the same skill make it worse. Prefer separate skills with one or two
  operations each, or rely on the confirmation card.

### Housing

- **Rent adjustment** (CO 269 ff., OBLF art. 13): reference rate (OFL, 1.25 % since
  September 2025), 40 % of the CPI change, general cost increase. CPI already comes from
  `swiss-statistics-mcp`. The reference-rate history is a small pinned table, updated
  quarterly. Best reuse of existing code; first choice.
- **Mortgage affordability:** the 1/3 rule, imputed interest rate, 20 % own funds,
  amortisation to two thirds are bank and SBA self-regulation, not law. Feasible, but
  label the parameters as "common bank practice" and let the user change them.
- **Imputed rental value:** abolition approved by vote on 2025-09-28; entry into force
  is not before 2028 (one bank page says 2029; no official date confirmed). A skill
  would need cantonal valuation rules and would soon be obsolete. Do not build.
- **Apertus:** dates (date of last adjustment, rate at that time) are the hard part. A
  form with explicit "last adjustment date" and "old reference rate" fields fixes it.

### Work and employment

- **Notice periods and protection periods** (CO 335b, 335c, 336c): pure date arithmetic.
  Protection periods (30/90/180 days by year of service) suspend notice; end of month rule.
- **Holiday entitlement** (CO 329a: 4 weeks, 5 until age 20), pro rata for part years;
  **overtime** (CO 321c, 25 % supplement unless agreed otherwise).
- **Salary during illness** (CO 324a): the law only sets "a limited time"; courts use the
  Bern, Basel and Zurich scales depending on the region. Feasible as a table of three
  scales, but the skill must say which scale applies where and that contracts or
  collective agreements can differ.
- **Unemployment benefit** (LACI): 70 % or 80 % of the insured salary, capped at the
  insured maximum (the same 148,200 as ALV contributions), number of daily allowances by
  age and contribution months. Feasible; estimate only (the fund decides).
- **Gross to net:** already `swiss-payroll`.
- **Data:** law articles (pinned), public holidays per canton (`swiss-holidays-mcp`, MIT,
  26 cantons) for working days.
- **Apertus:** start dates, notice dates, years of service, age: all explicit in a normal
  request, but date extraction failed in run F. Needs the dates primitive (already
  planned in the roadmap) and the confirmation card.

### Pensions

- **AHV pension estimate:** official scale 44 maps the average yearly income and the
  number of contribution years to a pension. 2026: minimum 1,260, maximum 2,520 francs a
  month; from 2027: 1,280 and 2,560 (adjusted every two years). 13th pension paid from
  December 2026. The exact average income needs the user's individual account, so the
  skill estimates from what the user gives and says so.
- **Pillar 3a cap** (7,258 / 36,288 in 2026), **BVG legal minimum projection** (age credits,
  minimum interest rate 1.25 % in 2026, 2 % in 2027, conversion rate 6.8 %), **buy-in**
  limit only from the fund's own certificate (the user types the figures, or a PDF
  certificate is read into the form).
- **Maintenance:** OFAS figures each January; AHV amounts every two years. Low variance
  (taxation of withdrawals is cantonal and belongs to Tax).
- **Apertus:** few numbers, clear words. Low load. A good candidate for PDF prefill
  (pension certificate).

### Insurance and health

- **LAMal deductible comparison:** cost per year = premium + min(costs, deductible) +
  10 % co-payment up to 700 francs (350 for children). Deterministic. Premiums: the user
  enters them, or later from the OFSP premium files published on opendata.swiss (yearly,
  late September; check the licence of that dataset). Minimum deductible 300 francs since
  2004; a rise to 400 is in consultation (2026), not decided: the rule table must be ready
  for a dated change.
- **Premium subsidies:** 26 cantonal systems with different incomes, scales and
  procedures. High maintenance; leave for later, one canton at a time if at all.
- **Apertus:** low load for deductibles.

### Family

- **Maternity and paternity allowance** (APG): 80 % of average income, at most 220 francs
  a day; 98 days for the mother, 14 days for the other parent. Deterministic, national.
- **Family allowances:** federal minimum (215 / 268 francs, LAFam art. 5) and higher
  cantonal amounts. The first skill that needs a 26-row cantonal table: a good test of
  the cantonal pattern (`RuleTable` keyed by canton) before Tax.
- **Child support (alimony):** the Federal Court method (two stages with surplus split)
  leaves the judge much discretion. An "indicative" figure would be read as legal advice.
  Do not build now.
- **Apertus:** low load (salary, dates, canton).

### Law and deadlines

- **Late-payment interest** (CO 104: 5 % a year unless agreed; a parliamentary reform to
  tie it to market rates is pending): simple, frequent.
- **Limitation periods** (CO 127, 128, 60): table of periods by claim type.
- **Procedural and debt-collection deadlines** (CPC art. 142-145: court holidays at Easter,
  15 July-15 August, 18 December-2 January; end on a Saturday, Sunday or holiday moves to the
  next working day; holidays of the canton of the court). Deterministic, but a wrong date
  can lose a case.
- **Risk:** high stakes. Show the computed date with every rule applied, the canton's
  holidays used, and a clear statement that it is a computation, not legal advice.
- **Data:** law articles (pinned, citable via `fedlex-mcp`), holidays via `swiss-holidays-mcp`.
- **Apertus:** must pick the right deadline type (operation choice) and the start date.
  Keep the list of deadline types short and lexicon-backed.

### Mobility and energy

- **Electricity cost:** ElCom publishes household and business tariffs per grid operator
  and commune, machine-readable on LINDAS (SPARQL), yearly (published by 31 August for
  the next year). `swiss-electricity-mcp` exists. Deterministic once the commune and the
  consumption profile are known. Good second-wave skill.
- **Vehicle cost:** common methods (TCS) are conventions, not law; acceptable if labelled.
- **Commuting tax deduction:** federal cap plus 26 cantonal rules: belongs to Tax.
- **Energy subsidies:** cantonal programmes, frequent changes. Not feasible to maintain.

### Tax

- **Federal direct tax (IFD):** one national tariff, indexed; capital withdrawals taxed at
  1/5 of the tariff. Feasible as pinned tables.
- **Cantonal and communal tax:** 26 tariffs and about 2,100 communal multipliers. Two
  routes, neither ready: pin everything (heavy yearly work), or use the ESTV calculator
  through `estv-mcp` (undocumented API, no stated licence; see [use-cases.md](use-cases.md)).
- **Risk:** high; users act on tax figures. Show which parts are federal and which are
  missing.
- **Verdict:** federal part in a later wave; cantonal only once a stable, licensed data
  route exists.

### Administration

Not one category but several useful primitives:
- identifier checks (AHV number EAN-13 check digit, UID, IBAN; the last two exist in
  `swiss-qr-bill`),
- company lookup in the commercial register (`register-mcp`),
- commune, postcode and canton resolution (needed by Family, Work, Energy, Tax),
- working days and holidays per canton.
Procedures themselves (which form, which office) vary by canton and are text, not
computation: an LLM explanation over retrieved pages, outside the Peritus core.

### Swiss statistics

Existing skills (population, inflation, GDP, unemployment, exchange rates). Extension is
limited by the data servers (STAT-TAB timeouts, empty search, 8 KB cut; see
[swiss-data.md](swiss-data.md)), not by Apertus. Also easy: federal vote results (OFS
open data). Check the licence of each dataset (commercial-use clause).

### Mathematics

`exact-calculator` and `statistical-analysis` exist. Add as primitives rather than a
catalogue category: percentages and rule of three, unit conversion, linear equations
with exact fractions. Bare Apertus got 0/2 calculator tasks in run G, so the value is
real for an open model. Note: symbolic libraries that parse strings (for example sympy's
`parse_expr`) use `eval`, which the project forbids; keep the own parser.
Update 2026-12-08: `equation-solver` and `calculus` now use SymPy behind the own parser
(SymPy builds objects from the parse tree, never from text), and `physics-formulas`
covers 15 school formulas with units; see [symbolic-maths.md](symbolic-maths.md).

### Physics

Value for an ordinary citizen is low on its own; it mostly appears inside Energy (kWh,
power, consumption). Constants (CODATA, public domain at NIST) and unit conversion are a
cheap primitive. A library of physics formulas would hit the weakest Apertus skill:
choosing the formula and the units. Not a first-wave category.

### Biology

Outside teaching formulas (Punnett squares, Hardy-Weinberg, dilution C1V1), the
deterministic candidates are medical: BMI, energy needs, drug doses. Software intended
for diagnosis or dosing can be a medical device under the Medical Devices Ordinance, and
the stakes are high. Recommendation: no medical calculations; teaching formulas only if
there is demand.

### Trade and customs

- Swiss duties are mostly per 100 kg gross weight by 8-digit tariff number (Tares). Tares
  is free online, but no documented open API was found (only e-dec master-data downloads,
  terms unchecked).
- Import VAT on the value including transport is simple and reuses `swiss-vat`.
- Origin rules depend on each free-trade agreement: judgement, not a formula.
- **Apertus:** choosing the tariff number from a product description is classification,
  which the benchmarks have not measured and which is error-prone.
- **Verdict:** import VAT only, later. Duties after the data route is clarified.

### Agriculture

SAK/UMOS factors (Agricultural Terminology Ordinance, art. 3) and direct payments
(Direct Payments Ordinance annexes) are deterministic and in law, updated each year in
the "agricultural ordinance package" (next on 2027-01-01). Audience is small and
specialised, and the payment rules are numerous. A UMOS calculator is feasible as a
niche skill; direct payments are a large project.

## Cross-cutting findings

1. **Four kinds of skills.** (a) national formula with a pinned table: cheapest and most
   reliable; (b) open-data lookup through a pinned MCP server or API: reliable when the
   server is; (c) cantonal tables: maintenance grows with 26 cantons; (d) judgement:
   outside the deterministic core, do not package as a skill.
2. **Primitives to build before the first wave.** Dates and periods with cantonal working
   days (Work, Law, Housing, Family); canton and commune resolution; `RuleTable` keyed by
   canton; quoted law articles through `fedlex-mcp`. All are in the roadmap's "later
   candidates" list.
3. **Update calendar.** January (social insurance, tax indexation, family allowances,
   agriculture), every two years (AHV pensions, next 2027-01-01), quarterly (reference
   rate: early March, June, September, December), late September (LAMal premiums),
   31 August (electricity tariffs). Each table should carry its next expected change so a
   stale table is flagged; `RuleTable` already has staleness notes.
4. **Legal wording.** Every result says: computed from the rules in force on a date, with
   sources; not legal, tax, financial or medical advice; contracts, collective agreements
   and cantonal rules can differ. The explanation stays within the `{fact}` placeholders.
5. **Apertus fit.** Prefer small skills (one or two operations) with explicit fields over
   broad skills. Every first-wave skill depends on dates or a canton, which is where
   extraction fails; the confirmation card planned for the Playground is the safeguard.
6. **Licences.** Law texts are free to reuse. MCP servers used so far are MIT. Datasets
   on opendata.swiss must be checked one by one for a commercial-use clause. `estv-mcp`
   has no licence.

## Proposed first wave

National rules, pinned tables, data the project already reaches, and benchmark tasks
that can be derived by hand (grade A). In order:

| # | Skill | Category | Needs |
|---|---|---|---|
| 0 | Update `swiss-payroll` for 2027 | Accounting | 2027 OFAS figures (before January) |
| 1 | `swiss-rent-adjustment` | Housing | reference-rate table; CPI via existing MCP |
| 2 | `swiss-employment-deadlines` (notice, protection periods, holiday entitlement) | Work | dates primitive; cantonal holidays |
| 3 | `swiss-family-benefits` (maternity/paternity APG, family allowances) | Family | first cantonal table |
| 4 | `swiss-pension-estimate` (AHV scale 44, 3a cap, BVG minimum) | Pensions | OFAS tables; PDF prefill later |
| 5 | `swiss-late-interest` (CO 104 interest, limitation periods) | Law | dates primitive |

Second wave: LAMal deductible comparison, unemployment benefit, mortgage affordability
(labelled bank practice), electricity cost (ElCom), tax depreciation and company
obligations (accounting), procedural deadlines (with the canton of the court), federal
direct tax.

Not now: cantonal tax, premium subsidies, energy subsidies, child support, customs
duties, direct payments, medical calculations.

For each new skill, as for the accounting pack: write the benchmark tasks before the
code, from the legal text, and publish the results either way.

## Sources (checked 2026-12-07)

- AHV pensions 2026 and 2027, minimum contribution 2027: [OFAS press release](https://www.bsv.admin.ch/fr/newnsb/BqB41FVYi5FB), [OFAS amounts 2026](https://www.bsv.admin.ch/dam/fr/sd-web/sAgdISSXenMT/f_Betr%C3%A4ge%202026.pdf).
- BVG minimum interest rate 2027: [Federal Council, 2026-11-04](https://www.admin.ch/fr/newnsb/0OLsO33MmzIC), [allnews.ch](https://www.allnews.ch/node/161261).
- APG maternity allowance: [AHV/IV memo 6.02](https://www.ahv-iv.ch/p/6.02.f).
- LAMal minimum deductible consultation: [BAG](https://www.bag.admin.ch/fr/modification-de-la-lamal-adaptation-de-la-franchise), [GDK position](https://www.gdk-cds.ch/fileadmin/docs/public/gdk/aktuelles/stellungn/SN_2026/SN_KVG-AE_Anpassung_Franchise_20260521_f.pdf). Premium files: [BAG](https://www.bag.admin.ch/fr/autres-donnees-et-informations-sur-lassurance-maladie).
- Imputed rental value: [Canton of Geneva](https://www.ge.ch/actualite/abandon-valeur-locative-29-09-2025), [Raiffeisen](https://www.raiffeisen.ch/bern/fr/wissen/wohnen/eigenmietwert-erklaert.html).
- Late-payment interest and reform 16.470: [Federal Court ruling quoting CO 104](https://servat.unibe.ch/dfr/bge/c3137453.html), [consultation](https://www.admin.ch/fr/nsb?id=34610).
- Copyright of official texts (LDA art. 5): [WIPO Lex](https://www.wipo.int/wipolex/fr/text/475863).
- Open-data licences: [opendata.swiss terms of use](https://opendata.swiss/en/terms-of-use), [BAZG terms](https://www.bazg.admin.ch/fr/statistique-du-commerce-exterieur-suisse-conditions-dutilisation-des-donnees).
- Electricity tariffs: [ElCom tariff data (LINDAS)](https://www.elcom.admin.ch/en/tariff-data-and-visualisations).
- Customs tariff: [Tares (BAZG)](https://www.bazg.admin.ch/fr/application-tares).
- Agriculture: [OFAG SAK guide 2025](https://www.blw.admin.ch/dam/fr/sd-web/Pb-4nksJmxWB/Vollzugshilfe_SAK_2025%20final%20FR%20PDF.pdf), [ordinance package 2026 report](https://www.blw.admin.ch/dam/fr/sd-web/RPcoVYzCaOhn/Rapport%20explicatif%20du%20train%20d%E2%80%99ordonnance%20agricoles%202026.pdf).
- Earlier sources (VAT, payroll, reference rate, MCP servers): [use-cases.md](use-cases.md).

Not verified online here and to be checked against the legal text before any skill:
CO 324a court scales, CPC court holidays, LACI daily allowance counts, the consumer
credit maximum rate, the IFD tariff, the 10 % / 700-franc LAMal co-payment cap.
