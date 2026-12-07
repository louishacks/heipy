# Swiss use cases: candidate skills

Research note, 2026-12-07. It proposes the next skills for Peritus, with accounting first.
No code. Rates and rules were checked online on 2026-12-07 (sources below each section);
every rate must still be pinned in a dated table with its official source before a skill
ships, and re-checked each January.

For each case: **value** for the user, **deterministic part** Python can guarantee,
**data** (official source, existing MCP server), **benchmark** ease (A = exact expected
values easy to derive by hand, B = needs recorded replies, C = hard to grade).

## Existing Swiss MCP servers worth reusing

Most are by the same author as the two servers Peritus already pins
([`malkreide/swiss-public-data-mcp`](https://github.com/malkreide/swiss-public-data-mcp),
MIT, on PyPI). Versions as of 2026-12-07.

| Server | Version | Data | Useful for |
|---|---|---|---|
| `register-mcp` | 0.7.0 | Zefix commercial register + SHAB/cantonal gazettes, UID | company checks |
| `fedlex-mcp` | 2.1.0 | Federal law (SR, AS, BBl) via SPARQL, TERMDAT | citing CO, LTVA, LAVS articles |
| `swiss-courts-mcp` | 0.5.0 | Federal and cantonal decisions (entscheidsuche.ch) | legal research |
| `swiss-holidays-mcp` | 0.7.0 | Public and school holidays, 26 cantons | working days, deadlines |
| `swiss-housing-mcp` | 0.2.0 | GWR/RegBL buildings and dwellings | real estate |
| `swisstopo-mcp` | 0.5.1 | Geocoding, OEREB cadastre | real estate |
| `seco-labor-mcp` | 0.5.0 | SECO unemployment, vacancies, UVG accidents | HR context |
| `bag-epl-mcp` | 1.0.4 | BAG Spezialitätenliste (drug prices), MiGeL | health |
| `swiss-procurement-mcp` | 0.19.0 | simap.ch tenders and awards | public procurement |
| `swiss-efv-mcp` | 0.4.0 | Federal budget, debt | public finance |
| `swiss-electricity-mcp` | 0.3.0 | ElCom tariffs, consumption | energy costs |
| `lindas-mcp` | 0.3.0 | LINDAS linked-data cubes | generic federal data |

Others: [`noaahh/estv-mcp`](https://github.com/noaahh/estv-mcp) wraps the Federal Tax
Administration's online tax calculator (income/wealth, company, capital withdrawal,
inheritance; all communes; 2010–2026). It is not on PyPI, its licence is not stated, and it
uses an **undocumented** ESTV API that can change. `vikramgorla/mcp-swiss` (npm 0.14.0)
bundles many sources in one server. `@promptpartner/bexio-mcp-server` reaches a user's own
bexio accounting (early release). **No MCP server exists for VAT rates, social-insurance
rates or the QR-bill**: these are small, stable rule sets that belong in pinned Python
tables anyway.

## 1. Accounting

### 1.1 VAT calculator (`swiss-vat`)
- **Value:** every VAT-registered SME; net/gross conversions, VAT due per period, choice
  between effective method and net tax rate (TDFN/Saldosteuersatz).
- **Deterministic:** rates 8.1 % / 3.8 % (accommodation) / 2.6 % (reduced), unchanged in 2026;
  net↔gross, input tax, VAT due, TDFN on gross turnover, rounding to 5 centimes,
  registration threshold CHF 100,000, eligibility for annual reporting (turnover ≤ CHF 5 m,
  since 2025). Rate tables keyed by date so past periods use past rates (7.7 % before 2024).
- **Data:** pinned table from the ESTV and the TDFN ordinance (SR 641.202.62, ~15 % of
  sectors changed on 2025-01-01). No MCP needed; `fedlex-mcp` can cite LTVA articles.
- **Benchmark:** A. Note: the 8.5 % increase for the 13th AHV pension was **rejected** in the
  vote of 2026-11-29 (55.2 % no), a good "current rate" test for a bare model.

### 1.2 Payroll and social charges (`swiss-payroll`)
- **Value:** payslips, employer cost of a hire, gross↔net.
- **Deterministic:** AHV/IV/EO 10.6 % (5.3 % each side: 8.7 + 1.4 + 0.5); ALV 1.1 % each up to
  CHF 148,200; BVG entry threshold 22,680, coordination deduction 26,460, coordinated salary
  3,780–64,260, age credits 7/10/15/18 %; pillar 3a cap 7,258 / 36,288; self-employed
  sliding scale (10,100–60,500, min 530, max 26,500). UVG and family allowances (federal
  minimum CHF 215 / 268 since 2025, higher in many cantons) come from a canton table.
- **Data:** OFAS/BSV yearly figures; cantonal family-allowance table (federal minimum CHF 215 / 268, LAFam art. 5, checked on Fedlex). No MCP; pinned table.
- **Benchmark:** A.

### 1.3 QR-bill and payment identifiers (`swiss-qr-bill`)
- **Value:** create or check a QR-bill; validate IBAN, QR-IBAN, QR reference, Creditor
  Reference, UID and VAT numbers before paying or invoicing.
- **Deterministic:** everything. Mod-10 recursive check digit (QRR), ISO 11649 (SCOR),
  IBAN mod-97, QR-IID range for QR-IBAN, UID mod-11; structured address only (type S) since
  Implementation Guidelines 2.3 (2025-11-21), banks stop processing type K during 2026.
- **Data:** SIX Swiss Payment Standards. Libraries: `qrbill` 1.3.0 (uses `python-stdnum`,
  which already validates CH UID/VAT and IBAN). One dependency, justified.
- **Benchmark:** A (valid/invalid inputs, exact payload).

### 1.4 Tax depreciation schedule (`swiss-depreciation`)
- **Value:** year-end closing; how much an asset can be written off for tax.
- **Deterministic:** ESTV Merkblatt A 1995 normal rates (e.g. office buildings 4 % building
  only / 3 % with land, tools 45 %), declining-balance vs straight-line (straight-line = half
  the rate), 50 % in years 1–2 for energy-saving installations, schedule and book values.
- **Data:** ESTV Merkblatt A 1995 (and cantonal practice, e.g. Thurgau StP 30 Nr. 6). Pinned table.
- **Benchmark:** A.

### 1.5 Reporting and audit obligations (`swiss-company-obligations`)
- **Value:** "does my company need an ordinary audit / full accounts / Swiss GAAP FER?"
- **Deterministic:** CO 727 ordinary audit when 2 of 3 thresholds (balance sheet CHF 20 m,
  turnover 40 m, 250 FTE) are exceeded in two consecutive years; opting-out under 10 FTE;
  simple income/expense bookkeeping for sole proprietors and partnerships with turnover
  under CHF 500,000 in the last financial year (CO 957 al. 2, checked on Fedlex 2026-12-07); retention 10 years.
- **Data:** `fedlex-mcp` for the article text (quoted, labelled `retrieved`); thresholds in a table.
- **Benchmark:** A for the decision, B for the citation.

### 1.6 Shareholder loan interest (`swiss-safe-harbour-rates`)
- **Value:** interest on loans between a company and its shareholders that the tax
  authority accepts.
- **Deterministic:** lookup by year, currency, loan type and amount; interest computation.
- **Data:** ESTV circulars of 2026-01-29 (CHF) and 2026-01-30 (foreign currencies). Pinned table.
- **Benchmark:** A. Small, but a frequent question at closing.

Also possible later: closing ratios and legal reserve allocation from a CSV trial balance
(reuses `csv-data-analyzer`), Swiss SME chart of accounts mapping (C: classification is an
LLM task, totals are not).

## 2. Tax

### 2.1 Tax burden estimate (`swiss-tax-estimate`)
- **Value:** very high: income/wealth tax by commune, moving comparisons, company tax,
  tax on pillar 2/3a capital withdrawals, inheritance.
- **Deterministic:** delegated to the official ESTV calculator through `estv-mcp`; Python
  validates inputs, compares communes and staggers withdrawals.
- **Data:** ESTV. Risk: undocumented API and unlicensed wrapper; pin a commit, record
  replies, and ask the author for a licence before depending on it.
- **Benchmark:** B (recorded replies; expected values from the ESTV web calculator).

## 3. Real estate

### 3.1 Rent adjustment (`swiss-rent-adjustment`)
- **Value:** tenants and landlords: is a rent increase or a claim for a reduction justified?
- **Deterministic:** reference rate change (OFL, 1.25 % since September 2025, held on
  2026-12-01) → 3 % per 0.25 point (below 5 %), reductions 2.91 %; 40 % of CPI change;
  general cost increase. Cumulative calculation from the date of the last adjustment.
- **Data:** CPI via `swiss-statistics-mcp` (already pinned and recorded); reference rate
  history in a pinned table (OFL, quarterly). Law (CO 269 ff., OBLF) via `fedlex-mcp`.
- **Benchmark:** A. Reuses existing Peritus code best of all candidates.

Also: building facts via `swiss-housing-mcp` + `swisstopo-mcp` (B), mortgage affordability
(A, rules of thumb of banks, not law: label as such).

## 4. HR and labour law

- **Notice periods and deadlines** (CO 335c, 336c protection periods, sick-pay scales):
  date arithmetic with `swiss-holidays-mcp` for working days. A. High value, low risk.
- **Holiday entitlement and overtime** (CO 329a, 321c): A.

## 5. Health

- **LAMal cost sharing** (deductible, 10 % co-payment capped per year): A. Premiums come from
  Priminfo (no MCP found).
- **Drug price and reimbursement lookup** via `bag-epl-mcp`: B.

## 6. Public administration and law

- **Public tenders** via `swiss-procurement-mcp`: search and summarise (B/C).
- **Law lookup** via `fedlex-mcp` / `swiss-courts-mcp`: retrieval is deterministic, the
  answer is LLM-generated (C). Better as a supporting tool for the skills above than as a skill.
- **Company due diligence** via `register-mcp` + UID check: B.

## Ranking: next skills to build

Criteria: user value, share of the answer Python can guarantee, reuse of pinned data or
existing MCP servers, ease of benchmarking, and how often a bare model gets it wrong.

| # | Skill | Why | Data | Bench |
|---|---|---|---|---|
| 1 | `swiss-vat` | Most frequent SME question; rates changed in 2024 and a rise was just rejected, so stale answers are likely (untested) | pinned ESTV table | A |
| 2 | `swiss-payroll` | Many rates and caps, easy for a model to mix up | pinned OFAS table | A |
| 3 | `swiss-qr-bill` | 100 % deterministic, practical, check digits are where LLMs fail | `qrbill`, `python-stdnum` | A |
| 4 | `swiss-rent-adjustment` | Reuses `swiss-statistics-mcp` CPI; clear legal formula | BFS + OFL table | A |
| 5 | `swiss-depreciation` | Closing, simple tables | ESTV A 1995 | A |
| 6 | `swiss-company-obligations` | Threshold logic + exact law quotes | `fedlex-mcp` | A/B |
| 7 | `swiss-tax-estimate` | Highest value, but rests on an undocumented API | `estv-mcp` | B |
| 8 | `swiss-notice-periods` | Date logic with cantonal holidays | `swiss-holidays-mcp` | A |

Status: 1–3 are built (`swiss-vat`, `swiss-payroll`, `swiss-qr-bill`; see ROADMAP).

Suggested order: 1–3 together as an "SME accounting" pack (no new MCP server, only pinned
tables and one library), then 4 (shows reuse of the existing data layer), then 6 and 7
once `fedlex-mcp` and `estv-mcp` are pinned and recorded.

## Sources (checked 2026-12-07)

- Social insurance 2026: [Swissmem](https://www.swissmem.ch/fr/competences/ressources-humaines/droit-du-travail/assurances-sociales-2026.html), [CNCI](https://www.cnci.ch/sites/default/files/CNCI/Modifications-fiscalite-assurances-sociales-2026-WebVersion.pdf), [PwC](https://www.pwc.ch/fr/publications/2025/Sozialversicherungen_FR_2026.pdf), [Abacus](https://downloads.abacus.ch/fileadmin/ablage/dokumente/06_weitere_applikationsdokumente/lohnbuchhaltung/fr/Abacus-Lohnbuchhaltung-Jahresendinfo-2026-fr.pdf), [BSV](https://www.bsv.admin.ch/dam/de/sd-web/p1k1Z4DTI902/Entwicklung_Beitragss%C3%A4tze_2026.pdf). Family allowances: [PwC](https://www.pwc.ch/fr/publications/2025/Familienzulage_FR_2026.pdf) (federal minimum confirmed in LAFam art. 5 on Fedlex).
- VAT: [vote of 2026-11-29 (RTS)](https://www.rts.ch/info/suisse/2026/article/13e-rente-avs-le-peuple-rejette-la-hausse-de-tva-a-55-2-29431778.html), [TDFN 2025 (ESTV)](https://www.estv.admin.ch/de/mwst-saldosteuersatzmethode-2025), [LTVA revision 2025 (BDO)](https://www.bdo.ch/fr-ch/publications/conseil-fiscal-n-38-revision-partielle-de-la-loi-sur-la-tva-(ltva)).
- QR-bill: [PostFinance](https://www.postfinance.ch/fr/entreprises/connaissance-des-affaires/actualites/adaptations-adresses.html), [SIX](https://www.six-group.com/fr/products-services/banking-services/payment-standardization/swiss-payments.html).
- Depreciation: [ESTV Merkblatt A 1995 (copy, SZ)](https://www.sz.ch/public/upload/assets/58667/Merkblatt%20A_1995%20Gesch%C3%A4ftliche%20Betriebe.pdf?fp=1), [Thurgau StP 30 Nr. 6](https://steuerpraxis.tg.ch/steuerpraxis/2026-09/stp-30-nr-6-abschreibungen).
- Safe-harbour rates 2026: [ESTV CHF](https://www.estv.admin.ch/dam/fr/sd-web/xY4pH-Qc2lrL/2-218-DV-2026-f.pdf), [ESTV FX](https://www.estv.admin.ch/dam/fr/sd-web/04KIslBDT-PZ/2-219-DV-2026-f.pdf).
- Audit thresholds: [KMU portal](https://www.kmu.admin.ch/fr/principes-du-nouveau-droit-de-la-revision-112012).
- Reference rate: [allnews.ch (OFL, 2026-12-01)](https://www.allnews.ch/tags/ofl).
- MCP servers: [swiss-public-data-mcp](https://github.com/malkreide/swiss-public-data-mcp), [estv-mcp](https://github.com/noaahh/estv-mcp), [mcp-swiss](https://github.com/vikramgorla/mcp-swiss), [bexio-mcp-server](https://mcpservers.org/servers/promptpartner/bexio-mcp-server); versions from PyPI/npm.
