# Cantonal data sources: APIs, open data and MCP servers for the 26 cantons

Research note, 2026-12-07. No code, no paid model runs. It answers the blocker raised in
[skill-categories.md](https://github.com/louishacks/peritus/pull/11): taxes, family
allowances, holidays and subsidies differ by canton. What can Peritus read for all 26
cantons, through which interface, under which licence, and where must it pin its own tables?

How the facts were checked:

- **Checked live** (marked ✔): called from a browser on 2026-12-07. This covers the
  opendata.swiss catalogue API, the Opendatasoft (Huwise) Explore API of the cantonal
  portals, the ESTV tax calculator API, LexFind, one LexWork collection (Bern), the
  OpenHolidays API, the Amtsblattportal tenant list and geodienste.ch.
- **Read from the source code or README** of each MCP server (GitHub, PyPI, the official
  MCP registry). These servers were not installed or run.
- **Desk research** for the rest. Where this is the only source, the text says so. The
  curated list [awesome-ogd-switzerland](https://github.com/rnckp/awesome-ogd-switzerland)
  (updated November 2026) was used to find the cantonal portals and geoportals.

The Peritus cloud sandbox cannot reach `admin.ch`, `opendata.swiss` or most cantonal
hosts, so recordings of these sources must be made from a machine that can reach them
(as for the SNB recordings).

## Summary

1. **Intercantonal sources already cover the four blockers better than the cantons do.**
   One federal or intercantonal source exists for each: ESTV for taxes (26 cantons, every
   municipality, 2010–2026), the BSV yearly table for family allowances, OpenHolidays for
   holidays, the GDK synopsis for premium subsidies. Only the first and third are
   machine-readable. The BSV and GDK tables are PDFs and must become pinned `RuleTable`s.
2. **Cantonal open-data portals are very uneven.** On opendata.swiss, 6,903 datasets come
   from cantonal publishers. Five cantons (GE, BS, AG, ZH, ZG) account for more than half.
   AR, AI, NW, OW, NE and VD publish no cantonal dataset there. TI publishes 30. Most
   cantonal datasets are geodata or statistics, not the rules Peritus computes with. Only
   ZH, BL, TG, ZG and FR publish municipal tax multipliers as open data.
3. **Seven cantonal portals share one API.** BS, BL, SG, GR, TG, SZ and FR run Opendatasoft
   (Huwise) portals with the same Explore v2.1 API. One generic tool reaches all seven.
4. **Cantonal law is reachable for all 26 cantons.** LexFind indexes every collection.
   19 cantons use the same publishing software (LexWork), which serves each act as JSON
   with versions (✔ for Bern). GE and NE use SIL, and ZH, TI, VD, JU and SZ have their own.
5. **No canton runs a production MCP server.** The only MCP servers published by a
   cantonal administration come from Basel-Stadt's Data Competence Center: a generic
   Opendatasoft server and one for statistik.bs.ch. Neither has a licence file. Everything
   else is community work. The useful ones are `opencaselaw` (laws of all 26 cantons and
   court decisions; MIT code, CC0 data), `swiss-holidays-mcp`, `amtsblatt-mcp`,
   `swiss-courts-mcp` and `openlex-mcp` (ZH law). Several tax MCP servers wrap the
   undocumented ESTV API, and the most complete one (`noaahh/estv-mcp`) has no licence.
6. **Recommendation, in short:** do not add 26 cantonal integrations. Use five
   intercantonal channels (ESTV, LexFind/LexWork, OpenHolidays, geo.admin/geodienste,
   opendata.swiss) plus three pinned yearly tables (family allowances, legal holidays per
   canton, premium-subsidy parameters if that skill is ever built). Details in
   [Recommendations](#recommendations).

## Intercantonal sources (all 26 cantons)

| Source | Data | Interface | Auth | Licence / terms | Reliability | Peritus categories |
|---|---|---|---|---|---|---|
| [ESTV tax calculator](https://swisstaxcalculator.estv.admin.ch/) ✔ | Income and wealth tax, capital payments from pensions, inheritance and gift tax, profit and capital tax, for every municipality | Undocumented JSON over POST (`/delegate/ost-integration/v1/lg-proxy/operation/c3b67379_ESTV/API_*`); reports itself as `api 1.7.2 (22.09.2021)` | None | No published API terms. The calculator is an official public service | High uptime, but the interface can change without notice. Community wrappers say they have seen no rate limit | Tax, Pensions (lump sums), Housing (owner), Finance |
| [ESTV basic data](https://swisstaxcalculator.estv.admin.ch/#/taxdata/tax-scales) ✔ | Tax multipliers, deductions, other deductions and tariffs (income, wealth, pension capital, inheritance, profit, capital), per canton and federal, 2010–2026 | Same SPA. Excel export per the [ESTV notes](https://www.estv.admin.ch/dam/de/sd-web/WYrUrWnQl92B/Erlaeuterungen-Grunddaten.pdf) | None | As above | Yearly, published by ESTV | Tax (source for pinned tariff tables) |
| [LexFind](https://www.lexfind.ch/) ✔ | Index of all federal and cantonal collections. Active acts on 2026-12-07: CH 5,342; ZH 945 … BS 1,066 (full list below) | Frontend JSON (`/api/frontend/v1/{lang}/...`), undocumented | None | Laws are not protected by copyright (LDA art. 5). LexFind terms not checked | Operated for the cantons; changes feed per canton | Law and deadlines, all rule-based skills (citations) |
| LexWork collections (19 cantons) ✔ BE | Consolidated acts with past and future versions, PDF links | `/api/{lang}/texts_of_law/{number}/show_as_json` (checked on BE 661.11) | None | LDA art. 5 | Official collections. The API is undocumented but the same across the 19 sites | Law and deadlines, Tax, Family |
| [opendata.swiss](https://opendata.swiss/) ✔ | Catalogue of 16,291 datasets, 6,903 of them from cantonal publishers | CKAN action API (`/api/3/action/package_search`), DCAT | None | Per dataset: `terms_open`, `terms_by` (attribution), `terms_by_ask` (commercial use needs permission). Cantonal resources: 4,342 open, 2,518 attribution, 18 ask | Catalogue only; data stays with the publisher | All (discovery) |
| [BFS STAT-TAB / stats.swiss](https://stats.swiss/) | Federal statistics broken down by canton and commune | PxWeb, SDMX | None | Mostly open, some datasets need permission for commercial use | Already used via `swiss-statistics-mcp` | Swiss statistics |
| [geo.admin.ch](https://docs.geo.admin.ch/) | Federal geodata, cantonal boundaries, addresses, buildings | REST, WMS/WMTS, STAC | None | Free use with attribution (swisstopo OGD) | High | Housing, Administration, Mobility and energy |
| [geodienste.ch](https://geodienste.ch/) ✔ | Intercantonal geodata services (cadastral survey, land-use plans, contaminated sites, forest limits…), some marked complete for all cantons | WMS/WFS, downloads | Some datasets need registration with the canton | Per canton | Operated by the cantonal geoinformation conference (KGK) | Housing, Agriculture |
| ÖREB cadastre ([cadastre.ch](https://www.cadastre.ch/de/oereb-kataster)) | Public-law restrictions per parcel | One federal web-service specification, one endpoint per canton | None for extracts | Official | Legally defined service | Housing |
| [OpenHolidays API](https://www.openholidaysapi.org/) ✔ | Public and school holidays, 26 cantons plus communal subdivisions, from 2020 | REST JSON or iCal | None | Data ODbL (share-alike on a derived database), server AGPL | Community project. 39 entries for CH in 2027, including local customs such as Sechseläuten | Work, Law and deadlines, Family |
| BSV family allowance table | Child and training allowances, contribution rates and other benefits per canton | PDF each January ([2026 notice, BSV Mitteilung 60, 15.12.2025](https://sozialversicherungen.admin.ch/de/d/21765/download)). The 2025 edition was corrected after publication | None | Official | Yearly, sometimes corrected | Family, Accounting (payroll) |
| [GDK premium-subsidy synopsis](https://www.gdk-cds.ch/fileadmin/docs/public/gdk/themen/krankenversicherung/praemienverbilligung/TB_IPV_Synopsis_2026.pdf) | Each canton's subsidy system: legal basis, income definition, reference premiums, thresholds | PDF, yearly | None | Published "without guarantee" | Yearly | Insurance and health |
| [Priminfo / BAG premiums](https://opendata.swiss/en/dataset/health-insurance-premiums) | Approved health-insurance premiums per insurer, canton and premium region | CSV/XLSX | None | Open | Yearly (autumn) | Insurance and health |
| [Amtsblattportal](https://amtsblattportal.ch/docs/api/) ✔ | SHAB and cantonal gazettes. 13 cantons publish on the platform (AR, BE, BL, BS, NW, OW, SH, SO, SZ, TI, VS, ZG, ZH). The other 13 are listed as external tenants | REST (export and import) | Export: "freely accessible" per the docs | Official, but only the signed PDF is binding | Production API | Administration, Accounting |
| [entscheidsuche.ch](https://entscheidsuche.ch/) | Federal and cantonal court decisions | Search and bulk files | None | Decisions are public | Community-run, nightly | Law and deadlines |
| [OpenParlData](https://openparldata.ch/) | Cantonal and communal parliaments | REST | None | Check per source | Community-run | Administration (later) |

Not used: each canton's own tax calculator. The ESTV calculator covers all 26 with one
interface, and none of the cantonal ones has a documented API.

### ESTV calculator coverage by tax type (✔ `API_getTaxYearRangeCanton`)

| Calculator | Years | Cantons |
|---|---|---|
| 1 Income and wealth | 2010–2026 | all 26 and federal |
| 2 Capital payment from pensions | 2010–2026 | all 26 and federal |
| 3 Inheritance and gift | 2010–2026; 2010–2025 for AR, LU, NE, VD, VS | all 26 |
| 4 Profit and capital (companies) | 2010–2026 for AG, AI, AR, BE, BL, BS, GL, VS, ZG, ZH; 2017–2026 for 12 others; FR to 2024, TI to 2024, GE and SG to 2023 | all 26 |
| 5 (not shown in the interface; purpose unknown) | 2020–2026 (ZG 2010–2026) | all 26 and federal |

The 2027 year is not available yet (checked 2026-12-07).

## Canton by canton

Columns: **OGD** is the canton's own open-data portal (✔ = Opendatasoft Explore v2.1 API
answered, with the number of public datasets). **opendata.swiss** is the number of
datasets from that canton's publishers (all cantonal organisations, communes excluded),
✔ 2026-12-07. **Law** is the official collection and its platform. **Gazette** says
whether the cantonal gazette is on Amtsblattportal (API) or external. **MCP** lists
servers specific to that canton.

| Canton | OGD portal | opendata.swiss | Statistics | Law (platform) | Geoportal | Gazette | Canton-specific MCP |
|---|---|---|---|---|---|---|---|
| AG | [ag.ch datenportal](https://www.ag.ch/de/themen/datenportal) | 772 (AGIS) | Statistik Aargau | [gesetzessammlungen.ag.ch](https://gesetzessammlungen.ag.ch) (LexWork) | [ag.ch geoportal](https://www.ag.ch/de/verwaltung/dfr/geoportal) | external | none |
| AI | none | 0 | none found | [ai.clex.ch](https://ai.clex.ch) (LexWork) | [ai.ch geoportal](https://www.ai.ch/themen/planen-und-bauen/geodaten-und-plaene/geoportal) | external | none |
| AR | none | 0 | none found | [bgs.ar.ch](https://bgs.ar.ch) (LexWork) | [geoportal.ch/ktar](https://www.geoportal.ch/ktar) | Amtsblattportal | none |
| BE | none (statistics portal) | 234 (geo 212) | [FIN statistics portal](https://www.fin.be.ch/de/start/themen/OeffentlicheStatistik/statistikportal.html) | [belex.sites.be.ch](https://www.belex.sites.be.ch) (LexWork, JSON ✔) | [agi.dij.be.ch](https://www.agi.dij.be.ch/de/start.html) | Amtsblattportal | `treno-solutions/mutz-mcp` (Bern laws via a scraper + SME chart of accounts, MIT) |
| BL | ✔ [data.bl.ch](https://data.bl.ch/explore/) (188) | 134 | Statistisches Amt BL | [bl.clex.ch](https://bl.clex.ch) (LexWork) | [geoview.bl.ch](https://geoview.bl.ch/) | Amtsblattportal | none (the BS server works) |
| BS | ✔ [data.bs.ch](https://data.bs.ch/explore/) (373) | 801 | Statistisches Amt BS (statistik.bs.ch) | [gesetzessammlung.bs.ch](https://www.gesetzessammlung.bs.ch) (LexWork); the collection is also an open dataset | [bs.ch geodaten](https://www.bs.ch/bvd/grundbuch-und-vermessungsamt/geo/geodaten) | Amtsblattportal | `DCC-BS/mcp-data-bs` (any Opendatasoft portal) and `DCC-BS/mcp-statistikportal`, by the canton's Data Competence Center; no licence file |
| FR | ✔ [opendata.fr.ch](https://opendata.fr.ch/) (134) | 351 | SStat | [bdlf.fr.ch](https://bdlf.fr.ch) (LexWork) | [map.geo.fr.ch](https://map.geo.fr.ch/) | external | none |
| GE | none of its own (publishes on opendata.swiss) | 1,086 (incl. SITG) | [OCSTAT](https://statistique.ge.ch/) | [silgeneve.ch](https://silgeneve.ch/legis/) (SIL) | [SITG](https://sitg.ge.ch/) | external | `cyrusgch/geneva-tax-mcp`, `nisheetpatel/taxpresso` (personal tax returns; not for Peritus) |
| GL | none | 130 | none found | [gesetze.gl.ch](https://gesetze.gl.ch) (LexWork) | [gl.ch geoportal](https://www.gl.ch/verwaltung/bau-und-umwelt/hochbau/raumentwicklung-und-geoinformation/geoportal-kanton-glarus.html/808) | external | none |
| GR | ✔ [data.gr.ch](https://data.gr.ch/explore/) (58) | 255 | AWT Statistik | [gr-lex.gr.ch](https://www.gr-lex.gr.ch) (LexWork) | [geo.gr.ch](https://geo.gr.ch/) | external | none |
| JU | none | 121 | [stat.jura.ch](https://stat.jura.ch/) | [rsju.jura.ch](https://rsju.jura.ch) (own; LexFind PDFs used by opencaselaw) | [jura.ch geoportail](https://www.jura.ch/fr/Autorites/Administration/DEC/SDT/GeoPortail/GeoPortail-du-Canton-du-Jura.html) | external | none |
| LU | [opendata.lu.ch](https://opendata.lu.ch/) (entry page) | 289 | [LUSTAT](https://www.lustat.ch) | [srl.lu.ch](https://srl.lu.ch) (LexWork) | [geoportal.lu.ch](https://geoportal.lu.ch/karten) | external | `domwoe/luzern-etax-mcp` (fills eSteuern.LU returns with the user's credentials; not for Peritus) |
| NE | none | 0 | [STAT](https://www.ne.ch/autorites/DFS/STAT/Pages/accueil.aspx) | [rsn.ne.ch](https://rsn.ne.ch) (SIL) | [SITN](https://www.ne.ch/autorites/DDTE/SGRF/SITN/geoportail/Pages/accueil.aspx) | external | none |
| NW | none | 0 | none found | [gesetze.nw.ch](https://gesetze.nw.ch) (LexWork) | [gis-daten.ch](https://www.gis-daten.ch/geodaten/geodatenkatalog/) (with OW) | Amtsblattportal | none |
| OW | none | 0 | none found | [gdb.ow.ch](https://gdb.ow.ch) (LexWork) | [gis-daten.ch](https://www.gis-daten.ch/geodaten/geodatenkatalog/) (with NW) | Amtsblattportal | none |
| SG | ✔ [daten.sg.ch](https://daten.sg.ch/explore/) (240) | 207 | [Fachstelle Statistik](https://stada2.sg.ch/) | [gesetzessammlung.sg.ch](https://www.gesetzessammlung.sg.ch) (LexWork) | [sg.ch geodaten](https://www.sg.ch/bauen/geoinformation/gi/geodaten.html) | external | none |
| SH | none | 112 (geo) | Wirtschaft und Statistik | [rechtsbuch.sh.ch](https://rechtsbuch.sh.ch) (LexWork) | Amt für Geoinformation | Amtsblattportal | none |
| SO | none (statistics portal) | 154 | [Statistikportal](https://so.ch/verwaltung/finanzdepartement/amt-fuer-finanzen/statistikportal/) | [bgs.so.ch](https://bgs.so.ch) (LexWork) | [so.ch geoportal](https://so.ch/verwaltung/bau-und-justizdepartement/amt-fuer-geoinformation/geoportal/) | Amtsblattportal | none |
| SZ | ✔ [data.sz.ch](https://data.sz.ch/explore/) (370) | 253 (geo) | none found | sz.ch (own; LexFind PDFs used by opencaselaw) | [sz.ch WebGIS](https://www.sz.ch/behoerden/verwaltung/umweltdepartement/amt-fuer-geoinformation/geoportal-webgis.html/8756-8758-8802-9447-9448-9462) | Amtsblattportal | none |
| TG | ✔ [data.tg.ch](https://data.tg.ch/explore) (475) | 452 | [statistik.tg.ch](https://statistik.tg.ch/) | [rechtsbuch.tg.ch](https://www.rechtsbuch.tg.ch) (LexWork) | [map.geo.tg.ch](https://map.geo.tg.ch) | external | none |
| TI | none | 30 (Ustat) | [Ustat](https://www3.ti.ch/DFE/DR/USTAT/) | Raccolta delle leggi, m3.ti.ch (own) | [map.geo.ti.ch](https://map.geo.ti.ch/) | Amtsblattportal | none (one hobby agent, `lugano-scout`) |
| UR | none | 196 (geo 192) | [statistik-uri.ch](https://www.statistik-uri.ch/daten) | [rechtsbuch.ur.ch](https://rechtsbuch.ur.ch) (LexWork) | [geo.ur.ch](https://geo.ur.ch) | external | none |
| VD | none | 0 | [Statistique Vaud](https://www.vd.ch/etat-droit-finances/statistique) | BLV, prestations.vd.ch (own) | [geo.vd.ch](https://www.geo.vd.ch/) | external | none |
| VS | none | 68 (geo) | SSTP | [lex.vs.ch](https://lex.vs.ch) (LexWork) | [vs.ch egeo](https://www.vs.ch/de/web/egeo) | Amtsblattportal | none |
| ZG | [data.zg.ch](https://data.zg.ch/) (EntryScape) | 512 | Fachstelle Daten und Statistik | [bgs.zg.ch](https://bgs.zg.ch) (LexWork) | [zg.ch geoinformation](https://zg.ch/de/planen-bauen/geoinformation/geoinformationen-nutzen) | Amtsblattportal | none |
| ZH | [zh.ch data catalogue](https://www.zh.ch/de/politik-staat/opendata.html) (DCAT JSON via opendata.swiss) | 746 | [Statistisches Amt](https://www.zh.ch/de/direktion-der-justiz-und-des-innern/statistisches-amt.html), [Gemeinden in Zahlen](https://zgz.statistik.zh.ch/) | ZH-Lex on zh.ch (own; the collection since 1803 is also an open dataset) | [geo.zh.ch](https://geo.zh.ch/data) | Amtsblattportal | `malkreide/openlex-mcp` (ZH law), `malkreide/zh-education-mcp` (BISTA), `malkreide/zurich-opendata-mcp` (city of Zurich); all MIT |

Law collections: the LexWork, SIL and platform attributions come from the opencaselaw
documentation; every host above answered on 2026-12-07; the LexWork JSON API was checked
on Bern only. Statistics and geoportal links for cantons not checked live come from
awesome-ogd-switzerland.

LexFind active acts per collection (✔ 2026-12-07; changes in the last 30 days in
brackets): CH 5,342 (133), ZH 945 (4), BE 712 (7), LU 630 (8), UR 379 (5), SZ 430 (28),
OW 517 (2), NW 401 (0), GL 489 (1), ZG 690 (1), FR 813 (6), SO 540 (1), BS 1,066 (56),
BL 860 (3), SH 432 (4), AR 332 (2), AI 421 (2), SG 731 (9), GR 419 (254), AG 463 (3),
TG 461 (0), TI 623 (15), VD 901 (18), VS 693 (2), NE 823 (14), GE 862 (57), JU 855 (5).

### Cantonal open data that matters for the blockers

Found by searching opendata.swiss (✔ 2026-12-07):

| Topic | Cantons with open data | Comment |
|---|---|---|
| Municipal tax multipliers | ZH (natural and legal persons; municipal taxes), BL (multipliers and rates since 1975), TG (political, school and church communes; cantonal multiplier), ZG, FR (communal coefficients and rates since 2023, parish coefficients) | The other 21 cantons: only through the ESTV basic data |
| Premium subsidies | FR (since 1996, statistics), BS (household income distributions) | Statistics, not the rules |
| Holidays | BS (days off for cantonal staff, school holidays), BL (school holidays to 2031/32) | Plus cities (St. Gallen, Zurich) |
| Law collections | BS (systematic collection, changes), ZH (acts since 1803) | Other cantons via LexWork/LexFind |
| Family allowances | none | Only the BSV table |

## Existing MCP servers

Ranked by usefulness for Peritus. "Licence" is what the repository declares.

| Server | Scope | Licence | Cantons | Assessment |
|---|---|---|---|---|
| [`jonashertner/opencaselaw`](https://github.com/jonashertner/opencaselaw) (also `ch.opencaselaw/swiss-caselaw` in the MCP registry) | 1M+ court decisions, 5,548 federal and 18,806 cantonal laws with article-level text, citation graph, 47 tools, remote or local | MIT code, CC0 data | all 26 | Best existing source for cantonal law text. Monthly law refresh. A private project, so pin a version and record |
| [`malkreide/swiss-holidays-mcp`](https://github.com/malkreide/swiss-holidays-mcp) 0.7.0 | OpenHolidays wrapper: public and school holidays, long weekends | MIT (data ODbL) | all 26 | Use for school holidays and working days, with a legal-holiday table (see below) |
| [`malkreide/swiss-courts-mcp`](https://github.com/malkreide/swiss-courts-mcp) 0.5.0 | entscheidsuche.ch | MIT | all 26 | Research only |
| [`malkreide/amtsblatt-mcp`](https://github.com/malkreide/amtsblatt-mcp) | SHAB and cantonal gazettes, no personal data | MIT | 13 on the platform | Administration (company notices) |
| [`malkreide/register-mcp`](https://pypi.org/project/register-mcp/) 0.7.0 | Zefix with gazette join | MIT | all | Already listed in use-cases.md |
| [`malkreide/openlex-mcp`](https://github.com/malkreide/openlex-mcp) 0.3.0 | ZH-Lex search and article extraction | MIT | ZH | Only canton-specific law server of good quality |
| [`DCC-BS/mcp-data-bs`](https://github.com/DCC-BS/mcp-data-bs) | Any Opendatasoft portal (one domain per instance) | none declared | BS, BL, SG, GR, TG, SZ, FR | Built by Basel-Stadt's administration. Ask for a licence before use |
| [`DCC-BS/mcp-statistikportal`](https://github.com/DCC-BS/mcp-statistikportal) | statistik.bs.ch | none declared | BS | Same |
| [`noaahh/estv-mcp`](https://github.com/noaahh/estv-mcp) | ESTV calculator: income, wealth, lump sum, inheritance, corporate; golden-value tests against the live API | no licence file | all 26 | Most complete, but cannot be reused legally without a licence |
| [`Aiyatullah/swiss-tax-calculator-mcp`](https://github.com/Aiyatullah/swiss-tax-calculator-mcp) | Same API, also a Python client | MIT | all 26 | Reusable alternative; young, 0 stars |
| [`ParetoLabsCH/grundheim-mcp`](https://github.com/ParetoLabsCH/grundheim-mcp) | Real-estate taxes, purchase costs per canton, municipal profiles | no licence file | all | Commercial origin; not usable as a source |
| [`malkreide/swisstopo-mcp`](https://pypi.org/project/swisstopo-mcp/), `swiss-geodata-mcp` | geo.admin.ch, ÖREB | MIT | all | Housing |
| [`treno-solutions/mutz-mcp`](https://github.com/treno-solutions/mutz-mcp) | Bern laws (local scrape) + SME chart of accounts | MIT | BE | Superseded by LexWork JSON / opencaselaw |
| [`janmanuelwinkler/hf_lexfind_mcp`](https://github.com/janmanuelwinkler/hf_lexfind_mcp) | Offline FTS over a Hugging Face snapshot of LexFind | MIT | all 26 | Snapshot, not current law |
| Aggregators: [`vikramgorla/mcp-swiss`](https://github.com/vikramgorla/mcp-swiss) (97 tools, MIT), `swissyphus`, `swiss-living-index`, `dantevier/swiss-ai-week-mcp` (no licence) | Many sources behind one server | varies | varies | Convenient, but add a layer between Peritus and the official source. Do not use as a source of record |
| `luzern-etax-mcp`, `geneva-tax-mcp`, `taxpresso` | Fill or read a person's own tax return | MIT / AGPL | LU, GE | Out of scope (credentials, personal data) |

Searches that found nothing: an MCP server for family allowances, social insurance,
premium subsidies, LexWork, geodienste.ch, or for the cantons not listed above.
Searched on GitHub, PyPI and the official MCP registry on 2026-12-07.

## Gaps

| Need | What exists | Gap |
|---|---|---|
| Cantonal and communal income tax | ESTV calculator (API) and basic data (tables), 26 cantons | Undocumented API with no terms; 26 different tariff formulas if Peritus wants to recompute; 2027 not yet published |
| Family allowances | BSV PDF table | No machine-readable source; some cantons pay more than the table's minimum by sector or fund |
| Legal public holidays | OpenHolidays (mixed legal and customary days) | No official per-canton list of days that count as Sunday for deadlines and labour law |
| Court holidays and deadline rules | Federal procedure (CPC) is uniform; cantonal administrative procedure is in each canton's law | Must be read from 26 laws |
| Premium subsidies | GDK synopsis PDF, each canton's office | 26 systems, yearly changes, no API |
| Social assistance | SKOS guidelines, cantonal law | Not researched in depth here |
| Open data for small cantons | AR, AI, NW, OW, NE, VD: no cantonal datasets on opendata.swiss; TI: 30 | Only federal sources for these cantons |
| Official MCP servers | Basel-Stadt only, no licence | Everything else is community-maintained |

## Recommendations

1. **Tax (`swiss-tax-estimate`).** Add one registered tool that calls the ESTV calculator
   directly (POST, host allowlist, record and replay), like the SNB API decision. Label its
   figures `retrieved` with ESTV as the source and the tax year. Do not depend on
   `estv-mcp` (no licence). For independent recomputation, pin the ESTV basic data
   (multipliers, deductions, tariffs) as yearly `RuleTable`s, starting with a few cantons,
   and let `verify.py` recompute the simple-tariff cases. Before building, ask ESTV whether
   reuse of the calculator API is allowed; record the answer in the repo.
2. **Family allowances.** One pinned `RuleTable` per year from the BSV PDF, 26 rows,
   updated each January; re-check in February because the 2025 edition was corrected.
   Small, deterministic, low risk: the best first cantonal skill.
3. **Holidays and deadlines.** Use `swiss-holidays-mcp` for school holidays and to
   cross-check. For deadlines and working days, pin a table of legal public holidays per
   canton, each row citing the cantonal law (found through LexFind/LexWork), because the
   API also lists customary days such as Sechseläuten. Mind the ODbL if a derived table
   copies the API data.
4. **Law citations.** For citing a cantonal article, read the official collection: the
   LexWork JSON for 19 cantons, SIL for GE and NE, the own portals for ZH, TI, VD, JU, SZ.
   One registered tool per platform (five in total) is enough. `opencaselaw` is the
   fallback for search and for cantons without structured access; pin its version.
5. **Cantonal statistics.** Keep BFS (`swiss-statistics-mcp`) as the default because it
   covers all cantons in one schema. Add one generic Opendatasoft tool (Explore v2.1) when
   a skill needs data from BS, BL, SG, GR, TG, SZ or FR; ask Basel-Stadt's DCC about a
   licence for `mcp-data-bs` first.
6. **Geodata and housing.** `swisstopo-mcp` for geo.admin and ÖREB; geodienste.ch only if
   a skill needs cadastral or zoning data.
7. **Premium subsidies.** Stay on hold, as skill-categories.md already says. If built,
   start with one canton and a pinned table from the GDK synopsis and the cantonal law.
8. **Licences.** Check each opendata.swiss dataset's terms before pinning it:
   `terms_by_ask` and some SITG (GE) geodata need permission for commercial use, which
   matters because companies will use Peritus.

## Sources

- opendata.swiss CKAN API: `package_search` facets by `political_level`, `organization`,
  `res_format`, `res_license`, called 2026-12-07.
- ESTV: `API_searchLocation`, `API_getTaxYearRangeCanton`, `API_getTaxVersion`, and the
  basic-data page, called 2026-12-07. [ESTV notes on basic data](https://www.estv.admin.ch/dam/de/sd-web/WYrUrWnQl92B/Erlaeuterungen-Grunddaten.pdf).
- LexFind `api/frontend/v1/de/entities/extended`; Bern LexWork
  `api/de/texts_of_law/661.11/show_as_json`, 2026-12-07.
- OpenHolidays `Subdivisions`, `PublicHolidays`, `SchoolHolidays` for CH, 2027;
  [data licence](https://github.com/openpotato/openholidaysapi.data) (ODbL).
- Amtsblattportal `api/v1/tenants` and [API documentation](https://amtsblattportal.ch/docs/api/).
- [opencaselaw README](https://github.com/jonashertner/opencaselaw) (platform per canton).
- [awesome-ogd-switzerland](https://github.com/rnckp/awesome-ogd-switzerland).
- [BSV family allowances 2026](https://sozialversicherungen.admin.ch/de/d/21765/download)
  (PDF, not opened); [GDK synopsis 2026](https://www.gdk-cds.ch/fileadmin/docs/public/gdk/themen/krankenversicherung/praemienverbilligung/TB_IPV_Synopsis_2026.pdf) (PDF, not opened).
- GitHub repository search, PyPI and the [MCP registry](https://registry.modelcontextprotocol.io/)
  for MCP servers, 2026-12-07.
