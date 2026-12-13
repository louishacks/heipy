# Competitive landscape — Swiss-stack AI with deterministic, sourced tools

*Research date: 2026-12-08. Method: web searches only (no paid API calls, no vendor contact). Most
facts below are vendor self-descriptions or third-party listings, not independent checks. Several
vendor sites (swisscom.ch, liip.ch, netzwoche.ch) could not be opened from the research sandbox, so
their claims come from search-result summaries; verify before quoting them externally. "Not found"
means the searches did not show it, not that it does not exist.*

Peritus is an independent project. Naming a company here implies no relationship with it.

## What we compare against

Peritus's position, in one line: **an open-source runtime where a Swiss open model (Apertus, hosted in
Switzerland) understands a request in fr/de/it/en, and versioned, deterministic Python skills compute
the answer from dated, sourced rule tables and Swiss public data, with every figure labelled
`retrieved`, `computed` or `generated` and checked against its sources.**

Each entry is scored on five axes:

- **Swiss model**: is the language model Swiss (Apertus) or foreign (Mistral, Qwen, Llama, OpenAI…)?
- **Swiss hosting/data**: where inference runs and data is stored.
- **Deterministic**: are figures computed by code, or written by the model?
- **Sourced**: does the answer cite official sources (laws, tables, datasets)?
- **Openness and pricing**.

Overlap with Peritus: **high** (same job, same buyer), **medium** (same buyer or same layer, different
job), **low** (adjacent, potential partner or building block).

## Summary table

| Offering | Category | Swiss model | Swiss hosting | Deterministic figures | Sourced | Open | Price (as found) | Overlap |
|---|---|---|---|---|---|---|---|---|
| Infomaniak Euria | Swiss AI assistant | No (open models, reportedly Mistral/Qwen) | Yes (Geneva D4) | No | No (general chat) | Closed service, open models | Free | Medium |
| Infomaniak AI Tools (API) | Swiss inference | Yes, Apertus among others | Yes | n/a (model API) | n/a | API | ~USD 0.8–0.9 /M in, ~3 /M out for Apertus 70B (aggregators) | Low: Peritus's provider |
| Swisscom Swiss AI Assistant | Swiss enterprise chatbot (RAG) | No (open models; Apertus on the platform) | Yes | No | On company documents | Closed | From CHF 149/month (Essential, ≤10 users) | Medium |
| Swisscom myAI | Consumer assistant | No (Claude) | No (AWS) | No | No | Closed | n/a | Low |
| Phoenix Technologies / kvant | Sovereign AI cloud | Apertus available | Yes (Zurich, Basel) | n/a | n/a | Closed | On request | Low: possible provider |
| AlpineAI (ex SwissGPT) | Swiss enterprise AI platform | No (open models) | Yes (claimed) | Not found | Not found | Closed | On request | Medium |
| Swiss AI Hub (bbv) | Self-hosted AI platform | Any (local or Swiss LLM cloud) | Self-hosted | No (RAG/chat) | On own documents | Apache-2.0 core | Free (self-host) | Medium |
| Public AI Inference Utility | Apertus access for non-Swiss users | Yes | Partly (donated compute incl. CSCS, Exoscale, AWS) | No | No | Open model | Free, no SLA | Low |
| Abacus DeepAnalyze / Abacus Intelligence | Swiss ERP with AI | Swiss models from Artificialy (Ticino) | Yes (Ticino) | **Yes: generates Python for calculations** | On ERP data | Closed | Part of Abacus licences | **High (SME)** |
| bexio + Kontera | Swiss SME accounting AI | Not found | Not found | Bookkeeping rules, AI for documents | n/a | Closed | bexio plans | Medium |
| Fribourg fr.ch chatbot (Liip) | Public-sector RAG | No (Mistral) | Yes (Infomaniak) | No | **Yes, links to official sources** | Closed (LiipGPT) | CHF 62k build | Medium (citizen questions) |
| Silex (Ex Nunc Intelligence) | Swiss legal research AI | Not found | Data in Switzerland (claimed) | No | **Yes, Swiss legal sources** | Closed | CHF 120/month per licence | Medium (law lookup) |
| Weblaw Lawsearch AI | Swiss legal research AI | No (OpenAI API) | No (Azure) | No | Yes, linked passages | Closed | Subscription | Medium |
| Swisslex | Swiss legal database + AI search | Not found | Not found | No | Yes | Closed | Subscription | Low–medium |
| Lawcodex, snowLEX | Swiss legal AI | Not found | Not found | No | Yes (claimed) | Closed | Not found | Low |
| EY AI Tax & Legal Assistant | Tax/legal AI (advisory firm) | Not found | Not found | Not found | Yes, citations | Closed | Enterprise | Medium (tax) |
| ESTV tax calculator | Official calculator | n/a (no LLM) | Yes | **Yes** | Official | Free, closed code | Free | **High on tax**, but no NL interface |
| `estv-mcp` (community) | MCP wrapper of the ESTV calculator | Any | Calls ESTV | **Yes** (ESTV computes) | ESTV | Open source | Free | **High on tax; complementary** |
| Swiss Public Data MCP portfolio (malkreide: BFS, SNB, Fedlex, Zefix, courts, …) | MCP servers | Any | Public APIs | Retrieval only | Yes (official datasets) | Open source | Free | Low: Peritus already uses two |
| `fedlex-mcp` (two community servers) | Federal law via SPARQL | Any | admin.ch | Retrieval | Yes | Open source | Free | Medium vs `swiss-law-lookup` |
| Salary calculators (magicheidi.ch, worldsalaries…) | Web calculators | n/a | Varies | Yes | Rarely cited, non-binding | Closed | Free | Medium (payroll) |
| Comparis, moneyland | Comparison sites | n/a | Swiss | Yes (their own models) | Partly | Closed | Free (lead-gen) | Low–medium |
| Wolfram (Alpha API, MCP service) | Computation for LLMs | No | No (US) | **Yes** | Wolfram knowledgebase | Closed | Free Cloud MCP; API tiers (third-party figures) | Medium (generic computation) |
| ChatGPT / Claude with code interpreter | General LLM + sandbox | No | No | Partly (model-written code) | Web search only | Closed | Subscriptions | High in practice (what users do today) |

## 1. Direct competitors (Swiss stack + Swiss business computations)

No offering found does exactly what Peritus does: **Swiss open model + open-source, versioned rule
tables for Swiss payroll, VAT, rent, pensions, QR-bill, with sourced and independently recomputed
figures**. The closest are:

### Abacus (DeepAnalyze, Abacus Intelligence)
- **What**: AI features of the Swiss ERP Abacus for version 2026. DeepAnalyze answers analysis
  questions by generating Python scripts, so that calculations are deterministic and traceable;
  Abacus contrasts this with LLM calculations that vary between runs. Customer availability
  announced for mid-February 2026. Abacus Intelligence assists HR, presented as support only.
- **How Swiss**: processing and hosting on Abacus servers in Ticino (partner Tinext); models from
  Artificialy (Ticino, Abacus holds a stake); Abacus says it avoids OpenAI, Microsoft and Google
  models. Strongest sovereignty claim found among SME vendors.
- **Deterministic and sourced**: deterministic over the customer's ERP data, but the code is
  **generated by the model** at run time. Peritus forbids that: its tools are written, reviewed and
  tested in advance. Legal rule sources (AHV rates, VAT tables) are inside the ERP, not cited to users
  as far as found.
- **Openness and price**: closed, part of Abacus licences.
- **Overlap**: high for SMEs that already run Abacus; it is the most credible "Swiss + deterministic"
  message on the market. Difference: closed, tied to the ERP, generated code vs pre-tested skills.

### bexio (+ Kontera)
- **What**: Swiss SME accounting SaaS; acquired Kontera, whose AI agent processes accounting
  documents (2,500+ companies and fiduciaries monthly, per Startupticker).
- **How Swiss / deterministic**: model and hosting not found. Bookkeeping logic is deterministic
  software; AI is used for document capture.
- **Overlap**: medium. Same buyers (SMEs, fiduciaries); bexio owns the ledger, Peritus does not.

### Official and web calculators (ESTV, salary calculators, comparison sites)
- **What**: the ESTV tax calculator (income, wealth, corporate, inheritance tax for every commune);
  free gross-to-net salary calculators (e.g. magicheidi.ch itemises AHV/IV/EO, ALV, BVG, NBU);
  comparison sites (Comparis, moneyland) with their own calculators.
- **How Swiss / deterministic**: deterministic and Swiss-run, but no natural-language interface,
  often no cited legal source, and stated as non-binding (the ESTV calculator itself is provisional).
- **Overlap**: high on the *answer* (a correct figure), none on the *interface*. These are the
  incumbents Peritus must match on correctness. They are also references for Peritus's tests.

## 2. Indirect competitors

### 2.1 Swiss AI assistants and platforms (Swiss hosting, general chat or RAG)

- **Infomaniak Euria**: free assistant, web and mobile, hosted only on Infomaniak servers in
  Geneva, interactions not used for training. Models are open-source; press reports (citing
  commenters, not Infomaniak) name Mistral and Qwen3. 2026 update: projects, custom instructions,
  knowledge base, 20 files per message. No deterministic Swiss calculators found. Overlap: medium;
  it is the default free "Swiss ChatGPT" a Peritus user would compare with.
- **Swisscom Swiss AI Assistant** (Feb 2026): business chatbot for internal knowledge, data stored and
  processed in Swisscom's Swiss data centres, several open-source models used unchanged; Essential
  Edition flat rate CHF 149/month for up to ten users. Swisscom's Swiss AI Platform also offers Apertus
  through managed endpoints. **Swisscom myAI** (consumer) runs Claude on AWS, so it is not a Swiss
  stack. Overlap: medium (same SME buyer, no computation layer).
- **AlpineAI** (ex SwissGPT): enterprise platform, open models, Swiss-only hosting (claimed), agents
  and document assistants, price on request. Overlap: medium.
- **Swiss AI Hub** (bbv Software Services): open-source (Apache-2.0 core) self-hosted platform of
  ~30 containers (LiteLLM, Milvus, Dagster, Keycloak, Langfuse, Open-WebUI, vLLM), routes to a Swiss
  LLM cloud or any OpenAI-compatible endpoint, exposes itself as an MCP server. The closest *open*
  Swiss platform, but focused on RAG and chat, with no Swiss rule tables. Overlap: medium; also a
  possible host for Peritus skills.
- **Other Swiss-hosted chatbots** listed by Swiss Made Software: Odeo (Sidora, Winterthur, RAG),
  EagleGPT (BE BRAVE, from CHF 99/month), Netsafe. RAG over company content; no computation layer.
- **Unique AI** (Zurich): agentic AI for banks and insurers (Pictet, Julius Baer, SIX, Helvetia),
  USD 30M Series A, FINMA-aligned assessment blueprint with LatticeFlow (Feb 2026). An earlier
  deployment ran on Azure OpenAI; current hosting not found. Overlap: low (finance enterprise).

### 2.2 Swiss inference providers (building blocks)

- **Infomaniak AI Tools**: OpenAI-compatible API hosted in Switzerland; Peritus's current provider for
  Apertus v1.5 70B (verified live, see [models.md](models.md)). Aggregator prices: ~USD 0.8–0.9 per
  million input tokens, ~USD 2.8–3.1 per million output tokens (not from Infomaniak's own price list).
- **Phoenix Technologies / kvant**: sovereign AI cloud in Zurich and Basel, Apertus 70B available,
  confidential computing; IBM watsonx partnership.
- **Swisscom Swiss AI Platform**, **AWS SageMaker JumpStart (Zurich region)**, and partners such as
  NorthC and ITNB also host Apertus.
- **Public AI Inference Utility**: free Apertus access aimed at users outside Switzerland, on donated
  compute (CSCS, Exoscale, AWS, AI Singapore and others), no availability guarantee.

These are not competitors: they are where Peritus runs. They become competitors only if they add a
Swiss skills layer.

### 2.3 Swiss legal and tax AI

- **Silex** (Ex Nunc Intelligence, Lausanne): legal research answers with citations to Swiss sources,
  data stored in Switzerland and not used for training (claimed); CHF 120/month or CHF 1,200/year per
  licence. Model not found.
- **Weblaw Lawsearch AI**: natural-language questions, answers linked to source passages, Swiss law plus
  EU, DE, LI, US; runs on Microsoft Azure with the OpenAI API, so not a Swiss stack.
- **Swisslex**: Zurich legal database with AI-assisted search and document analysis.
- **Lawcodex** (Grandvaux), **snowLEX**: Swiss legal AI search and drafting.
- **EY AI Tax and Legal Assistant**: Swiss and international tax and law databases, agentic AI,
  answers with citations. Enterprise, closed.
- **fragmeisterjuristen.ch** (HSG): free, non-commercial, cites early 20th-century authors only.
- **iqtax**: AI tax-return app, Zurich only for now.
- **Canton of Fribourg fr.ch chatbot** (launched 13 March 2026, built by Liip for CHF 62,000):
  answers from fr.ch and the cantonal legislation database, always with links to official sources;
  Mistral model hosted in Switzerland at Infomaniak. A strong public-sector reference for "Swiss
  hosting + sourced answers", without deterministic computation.

Overlap: medium. They retrieve and cite law; none found computes Swiss figures with tested code. Peritus's
`swiss-law-lookup` competes with them only on citing CC/CO/CP articles, where they are far deeper.

### 2.4 Tool-calling and computation layers

- **Wolfram** (Alpha API, Cloud MCP service free, local and enterprise MCP): the best-known
  "deterministic computation for LLMs", with its own curated knowledgebase. Not Swiss (US), no Swiss
  rule tables (payroll, VAT by date, rent reference rate).
- **Code interpreters** (ChatGPT, Claude, Gemini): the model writes and runs Python. Deterministic
  execution, but the code and the rule values (rates, ceilings) come from the model, so errors in
  the rules are not caught. Foreign hosting. In practice this is what most Swiss users try first
  (Comparis survey: 76.1% of people in Switzerland used AI chatbots in 2026).
- **Swiss MCP ecosystem** (open source): the malkreide "Swiss Public Data MCP Portfolio" (44 projects
  on PyPI: BFS, SNB, Fedlex, Zefix, courts via entscheidsuche.ch, EFV, Parliament, MeteoSwiss,
  electricity, Zurich open data…); two `fedlex-mcp` servers; `estv-mcp` wrapping the ESTV calculator's
  undocumented JSON API (tax years 2010–2026, all communes); community Infomaniak MCP servers. These
  give any LLM Swiss *data*; they are not curated, versioned *rules* with verification and grounding.
  Peritus already uses two of them (`swiss-statistics-mcp`, `swiss-snb-mcp`).

Overlap: medium. A user with Claude + `estv-mcp` + Fedlex MCP gets part of Peritus's value, on a
foreign model, without grounding checks.

## 3. Peritus's real differentiators

Only where the research found no offering doing the same thing:

1. **Full Swiss and open stack in one package**: Apertus (Swiss, open weights and data) served in
   Switzerland, plus an Apache-2.0 runtime and skills. Abacus is Swiss but closed; Swiss AI Hub is
   open but has no Swiss rules; Euria and Swisscom are Swiss-hosted but not Swiss models and closed.
2. **Pre-written, tested, versioned rules instead of generated code**: rule tables are dated and cite
   Fedlex; every result is recomputed independently (`peritus.verify`). Abacus DeepAnalyze generates
   code at run time; code interpreters take rule values from the model.
3. **Figures the model cannot invent**: provenance labels (`retrieved`/`computed`/`generated`),
   placeholder answers filled by Python, and a number check that refuses unsourced figures. No
   competitor found publishes such a guarantee.
4. **Measured and published**: benchmarks with frozen task sets and negative results (Apertus 6/36
   alone, 33/36 with Peritus; holdout 21/32, third set 28/31). No competitor found publishes accuracy
   on Swiss computations.
5. **Breadth of Swiss business rules in four languages**: payroll 2027, VAT by date, rent adjustment,
   pensions, family allowances, QR-bill and camt.053 reconciliation, pain.001, letters, with
   end-to-end tests in fr/de/it/en.
6. **Confirmation card**: the user corrects the extracted inputs before Python computes. Calculators
   have forms but no language understanding; chatbots understand but do not show their inputs.
7. **Free**: no licence; the only cost is inference (a few centimes per request on Apertus).

## 4. Gaps and risks

1. **No distribution or brand**: Euria is free and already installed; Swisscom and Abacus own the SME
   relationship. Peritus has no users yet and no hosted public instance.
2. **Rule maintenance**: tables must be updated every January (payroll stops at the last pinned year;
   family allowances 2027 pending). Incumbents (ESTV, Abacus, bexio) maintain rules with paid teams.
3. **No tax calculation**: cantonal/communal income tax is the most asked Swiss computation; ESTV and
   `estv-mcp` cover it, Peritus does not (deferred in [skill-categories.md](skill-categories.md)).
   Integrating `estv-mcp` (or the ESTV API) as a pinned, recorded source would close it cheaply, with
   the undocumented-API risk noted.
4. **No ledger/ERP integration**: Peritus computes but does not book. bexio and Abacus do both.
5. **Shallow legal coverage**: CC, CO and CP only; Silex, Swisslex and Weblaw cover case law,
   commentaries and cantonal law.
6. **Model quality**: Apertus alone is weak on these tasks (6/36); Peritus's results depend on the
   runtime compensating, and on Infomaniak's rate limits (HTTP 429 seen at level 1).
7. **No security certification or SLA** (ISO 27001, FINMA outsourcing), which enterprise buyers of
   Swisscom, Phoenix or Unique expect.
8. **Not a legal or tax advisor**: like the ESTV calculator, results are non-binding; liability and
   disclaimers need the same care as the calculators.

## 5. Possible partners rather than competitors

- Swiss inference hosts (Infomaniak, Phoenix/kvant, Swisscom) for a hosted Peritus.
- Swiss AI Hub and Euria-style assistants, which could call Peritus skills as tools (Peritus as an
  MCP server would fit both).
- The malkreide MCP portfolio, `estv-mcp` and `fedlex-mcp` as pinned, recorded data sources.
- Public-sector chatbots (Fribourg/Liip) that cite sources but do not compute.

## Sources (retrieved 2026-12-08)

- Infomaniak Euria guide: https://www.infomaniak.com/fr/support/faq/1369 ; Next.ink on Euria models:
  https://next.ink/213674/infomaniak-nouvel-acteur-sur-la-scene-des-chatbots-avec-euria/
- Infomaniak AI Tools guide: https://infomaniak.com/fr/support/faq/2845/guide-de-demarrage-ai-tools-services-ia-souverains ;
  price aggregators: https://modelcompare.dev/models/infomaniak/apertus-v1-5-70b , https://www.edenai.co/models/apertus-v1-5-70b
- Swisscom Swiss AI Assistant: https://www.swisscom.ch/en/about/news/2026/02/18-swiss-ai-assistant.html ,
  https://www.swisscom.ch/en/business/sme/it-cloud/new-way-of-working/swiss-ai-assistant.html ;
  myAI: https://www.swisscom.ch/en/about/news/2025/09/24-myai.html ; Swiss AI Platform:
  https://www.swisscom.ch/en/business/enterprise/offer/platforms-applications/data-driven-business/swiss-ai-platform.html ;
  Apertus release: https://www.swisscom.ch/en/about/news/2025/09/02-apertus.html
- Phoenix / kvant: https://kvant.cloud , https://www.organisator.ch/en/?p=40449
- AWS Apertus: https://aws.amazon.com/blogs/alps/switzerlands-open-source-apertus-llms-now-available-on-amazon-sagemaker-ai
- AlpineAI: https://www.swissmadesoftware.org/en/companies/alpineai-ag/home.html
- Swiss AI Hub: https://bbvch-ai.github.io/aihub-core/ , https://bbvch-ai.github.io/aihub-core/docs/2_platform/19_mcp/
- Swiss ChatGPT alternatives list: https://www.swissmadesoftware.org/en/schweizer-alternativen/bad51a0c-6ef4-41a9-b381-8ae43fb73faf/alternatives/schweizer-chatgpt-alternativen.html
- Unique AI: https://www.businesswire.com/news/home/20260210905211/en/ , https://techcrunch.com/?p=2972531
- Abacus 2026 AI: https://www.netzwoche.ch/news/2025-12-04/abacus-stellt-ki-neuheiten-fuer-die-software-version-2026-vor ,
  https://www.itreseller.ch/Artikel/103348/Abacus_baut_lokale_Partnerschaften_im_KI-Bereich_aus.html
- bexio / Kontera: https://fintechnews.ch/aifintech/bexio-acquires-kontera/78975/
- Fribourg chatbot: https://www.fr.ch/cha/actualites/nouveau-chatbot-ia-de-frch-faciliter-lacces-a-linformation-publique ,
  https://www.liip.ch/en/blog/a-sovereign-ai-chatbot-for-the-canton-of-fribourg
- Silex: https://techindex.law.stanford.edu/companies/silex-legal-ai , https://www.g2.com/products/silex-legal-ai/pricing
- Weblaw Lawsearch AI: https://www.legaltechnologyhub.com/vendors/lawsearch-ai-by-weblaw/
- Swisslex: https://techindex.law.stanford.edu/companies/swisslex ; Lawcodex: https://techindex.law.stanford.edu/companies/lawcodex
- EY AI Legal Assistant: https://www.ey.com/en_ch/digital-solution-store/ey-ai-legal-assistant
- fragmeisterjuristen.ch: https://www.unisg.ch/en/newsdetail/news/fragmeisterjuristench-hsg-law-school-opens-up-new-access-to-old-masters-of-swiss-law-with-ai-platform/
- ESTV tax calculator: https://www.estv.admin.ch/de/steuerrechner-steuern-berechnen ; `estv-mcp`: https://glama.ai/mcp/servers/vz22hup89f ;
  iqtax: https://intercom.help/iqtax/en/articles/13761448-frequently-asked-questions-faq
- Swiss MCP portfolio: https://pypi.org/user/malkreide/ ; fedlex-mcp: https://pypi.org/project/fedlex-mcp/ ,
  https://mcpservers.org/servers/loicvuilliomenet-boop/fedlex-mcp
- Salary calculator example: https://magicheidi.ch/en/tools/salary-calculator-switzerland
- Comparis AI survey 2026: https://res.cloudinary.com/comparis-cms/image/upload/v1775072903/press/de/2026/04/20260204_MM_KI_Umfrage_DE_gegn22.pdf ;
  moneyland chatbot test: https://moneyland.ch/en/chatbot-artificial-intelligence-swiss-banks-test-2024
- Wolfram MCP: https://www.wolfram.com/artificial-intelligence/mcp-service/ , https://www.wolfram.com/artificial-intelligence/mcp-server
- Public AI Inference Utility / Apertus: https://robohub.org/apertus-a-fully-open-transparent-multilingual-language-model/
