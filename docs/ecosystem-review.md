# Ecosystem Review — Phase 0

Status: draft for review · Date: 2026-12-06 · Project name: **Peritus** (formerly *Apertus Skills*)

This document records what was verified about the ecosystem before any implementation.
Every claim carries a confidence level:

- **Verified** — read directly from a primary source (spec text, package registry, project README).
- **Secondary** — consistent across third-party sources (search results, aggregators, blogs), not read at the primary source.
- **Unverified** — could not be checked; must be confirmed before relying on it.

> **Research limits.** The research sandbox could reach PyPI, npm and raw GitHub files, but **not**
> huggingface.co, infomaniak.com / developer.infomaniak.com, admin.ch (BFS), data.snb.ch,
> opendata.swiss or agentskills.io. Everything about those sources is therefore *Secondary* at best.
> Each one is listed again in §8 as a check to run in Phase 1 (ideally with a real API call).

---

## 1. Existing repository

No repository exists yet (none attached to the project, none named `apertus*` on the account).
This review is written as a local draft and will become `docs/ecosystem-review.md` in the repo.

---

## 2. Apertus (the model)

| Item | Finding | Confidence |
|---|---|---|
| Developer | Swiss AI Initiative (EPFL, ETH Zurich, CSCS) | Secondary |
| First release | 2 Sept 2025, 8B and 70B (`swiss-ai/Apertus-8B-Instruct-2509`, `swiss-ai/Apertus-70B-Instruct-2509`) | Secondary |
| Current release | **Apertus 1.5**, July 2026, 8B and 70B. HF ids seen: `swiss-ai/Apertus-v1.5-70B`, `swiss-ai/Apertus-v1.5-8B`, plus `-SFT`, `-DPO`, `-RL` variants | Secondary (HF unreachable) |
| Other releases | A Ticino fine-tune (Mar 2026) and "Apertus Mini" small models (Jun 2026) are reported | Unverified |
| Context | Model cards show vLLM serving with `--max-model-len 262144`; Infomaniak lists ~100K context | Secondary |
| Tool calling | v1.5 model cards serve with `--enable-auto-tool-choice --tool-call-parser apertus` (vLLM) | Secondary |
| Thinking mode | **Tool calling is unsupported in thinking mode**; the card advises against combining them. Providers expose the two as mutually exclusive | Secondary |
| Function-calling quality | Apertus 1.5 tech report (arXiv 2610.15542), BFCL v3 single-turn only: 70B **70.1** (1.0: 58.0, Llama-3.3-70B: 71.6); 8B **61.2**, "remains weak on parallel calls" | Secondary |
| Structured output (native) | No model-level guarantee found. Depends on the serving stack (vLLM guided decoding / provider `json_schema`) | Unverified |
| Licence | **Conflicting sources**: Apache-2.0 per several listings; a custom *Apertus LLM Acceptable Use Policy* per others (OSI forum notes the AUP adds obligations beyond Apache-2.0) | **Unverified — must read the licence file on HF** |
| Training data | Public data only, retroactive robots.txt opt-out, PII filtering | Secondary |

**Implications for the project**

- Native function calling is *usable but not best-in-class*, and unavailable with thinking mode. This
  supports the master prompt's choice: workflows must not depend on native function calling.
- The 8B is clearly weaker at tool use; it is a good "weak model" test subject for the hypothesis.
- We will not redistribute weights, so the licence question mainly affects how we describe Apertus and
  whether benchmark outputs carry any AUP obligation. Still needs checking.

---

## 3. Inference providers

### 3.1 Infomaniak AI Services (priority provider)

| Item | Finding | Confidence |
|---|---|---|
| API style | OpenAI-compatible | Secondary (consistent across many sources) |
| Base URL (current, "v2") | `https://api.infomaniak.com/2/ai/{product_id}/openai/v1` → `/chat/completions`, `/models` | Secondary (developer portal page title seen in search, not read) |
| Older routes | `https://api.infomaniak.com/1/ai/{product_id}/openai/chat/completions` — marked deprecated; one integration got a 422 on it | Secondary |
| Product ID | `GET https://api.infomaniak.com/1/ai` with the token lists AI products and their IDs | Secondary |
| Auth | Bearer API token created in the Infomaniak profile, scoped to AI Tools | Secondary |
| Apertus model id | `swiss-ai/Apertus-v1.5-70B` (only Apertus size listed; no 8B) | Secondary — **confirm via `/models`** |
| Structured output | Docs describe `response_format: {type: "json_schema", ...}` as "preferred for models that support it" | Secondary; **per-model support unknown** |
| Function calling | "Available depending on the model"; `tool_choice` auto/forced, `parallel_tool_calls` toggle | Secondary; **per-model support unknown** |
| Beta models | `GET /1/ai/models` flags beta models that may change | Secondary |
| Price (Apertus v1.5 70B) | CHF 0.70 / 1M input, CHF 2.50 / 1M output (aggregators show ~USD 0.87 / 3.00) | Secondary — keep prices in config, never in code |
| Data location | Hosted in Switzerland | Secondary (marketing claim) |

### 3.2 Alternatives worth supporting through the same adapter

| Provider | Notes | Confidence |
|---|---|---|
| Public AI Inference Utility (`platform.publicai.co`) | vLLM, OpenAI-compatible; free access with no availability guarantee | Secondary |
| Hugging Face Inference Providers | `swiss-ai/Apertus-v1.5-70B:publicai` via HF router | Secondary |
| Local (vLLM, Ollama, LM Studio) | vLLM flags documented on model cards; 8B runs on a single GPU | Secondary |

**Conclusion:** one *OpenAI-compatible* adapter configured by `MODEL_BASE_URL` covers Infomaniak, Public AI,
HF router, local vLLM and most frontier models used for comparison. "Infomaniak" becomes a configuration
preset (base URL template + product id), not a separate code path.

---

## 4. Agent Skills open standard (SKILL.md)

Source: `agentskills/agentskills` repository, `docs/specification.mdx` (read in full). **Verified.**
Spec code under Apache-2.0, docs under CC-BY-4.0.

**Format**

```
skill-name/
├── SKILL.md      # required: YAML frontmatter + Markdown body
├── scripts/      # optional: executable code
├── references/   # optional: docs loaded on demand
├── assets/       # optional: templates, data, schemas
└── ...           # any other files allowed
```

| Frontmatter | Required | Constraints |
|---|---|---|
| `name` | yes | 1–64 chars, `a-z0-9-`, no leading/trailing/double hyphen, **must equal the directory name** |
| `description` | yes | 1–1024 chars; what it does *and when to use it* |
| `license` | no | short licence name or bundled file |
| `compatibility` | no | ≤ 500 chars; environment requirements |
| `metadata` | no | **map of string → string only** |
| `allowed-tools` | no | space-separated, experimental |

Other rules: progressive disclosure (name+description ≈ 100 tokens at startup; body < 5000 tokens recommended;
body < 500 lines); file references relative and one level deep. Validator: `skills-ref`
(PyPI `skills-ref` 0.1.1, Apache-2.0) — **"for demonstration purposes only, not for production"**.

**What the spec does not cover** (verified by absence): typed inputs/outputs, permissions, workflows,
tool registration, versioning (beyond free-form `metadata`), where skills live or how they are loaded.

**Consequences for the master prompt's skill format**

1. `id: swiss-demographics` + `name: Swiss Demographics` conflicts with the spec: the spec's `name` *is* the
   slug. A display name must go in `metadata` (e.g. `metadata.title`).
2. `version`, `category` fit in `metadata` as strings. **Lists and nested maps (`languages`, `permissions`,
   `workflow`) cannot**, because `metadata` is string→string. They need an extension file.
3. The spec's `scripts/` convention assumes the *agent* runs scripts. Our runtime instead calls
   **registered** Python functions; that is a runtime extension and should be documented as such.
4. A skill with only `SKILL.md` remains loadable by Claude Code, Codex, Gemini CLI etc. as a knowledge
   skill. This is a cheap portability win worth preserving.

### 4.1 Existing skill / orchestration libraries

| Project | Licence | Relevance | Verdict |
|---|---|---|---|
| `skills-ref` | Apache-2.0 | reference parser/validator | reuse its rules in tests; do not depend on it at runtime (not production-grade) |
| `agent-skills-sdk` 0.1.1 | MIT | SKILL.md loader for any framework (Microsoft blog) | too young; watch |
| `skillkit` 0.4.0 | MIT | Agent Skills for any LLM | too young; watch |
| `agent-skills` (Pydantic AI) 1.6.0 | BSD-3 | skill discovery for Pydantic AI | ties us to an agent framework |
| Pydantic AI 2.x | MIT | agent framework, typed outputs | heavier than needed; core relies on native tool calling |
| LangGraph 1.x | MIT | graph orchestration | over-scoped for sequential workflows |
| smolagents | Apache-2.0 | agents write Python code | **opposite of our principle** (no generated code execution) |
| Instructor 1.x | MIT | structured outputs + retries | the pattern we need, ~100 lines to own; optional dependency |
| Outlines 1.x | Apache-2.0 | constrained decoding | only for local models; Phase 3+ option |
| DSPy 3.x | MIT | prompt optimisation | out of scope |
| Apache Burr | Apache-2.0 | state machines + tracing UI | interesting for traces; not needed for MVP |
| Inspect AI 0.3.x | MIT | LLM evaluation framework (UK AISI) | serious candidate for the benchmark engine (see §7) |
| Pydantic Evals 2.x | MIT | eval datasets/evaluators | lighter alternative |

None of these implement *declarative, typed, deterministic Workflow Skills on top of SKILL.md*. That gap is
real and is where this project can contribute — provided it stays small.

---

## 5. Model Context Protocol

- Python SDK: `mcp` 2.3.0, MIT (**Verified**, PyPI). Supports stdio and Streamable HTTP clients.
- Use: the runtime acts as an **MCP client** to call tools from existing servers. We do not build a server
  in the MVP (an MCP *server* exposing our skills is a possible later deliverable).

---

## 6. Swiss public data

### 6.1 Official APIs

| Source | Access | Auth | Confidence |
|---|---|---|---|
| BFS / OFS STAT-TAB (PxWeb) | `https://www.pxweb.bfs.admin.ch/api/v1/{lang}/{table}/{table}.px` (GET = metadata, POST = query; JSON / CSV / JSON-stat) | none | Secondary (README of swiss-statistics-mcp + opendata.swiss records) |
| BFS population table candidates | `px-x-0102010000_101` (permanent & non-permanent resident population by canton/district/commune, since 2010); `px-x-0102010000_102` (by canton, sex, marital status, age) | — | Secondary — **ids to confirm live** |
| SNB data portal | `https://data.snb.ch/api/cube/{cube}/data/csv/{lang}` (+ dimensions, last-update); warehouse API for banking stats | none | Secondary |
| opendata.swiss | CKAN catalogue (search API) over federal/cantonal datasets | none | Secondary |
| GDP, CPI, unemployment | BFS (CPI, national accounts), SECO (unemployment, quarterly GDP). Exact series ids **not yet identified** | — | Unverified |

### 6.2 Existing MCP servers

| Server | Scope | Version / licence | Maturity | Confidence |
|---|---|---|---|---|
| **swiss-statistics-mcp** (malkreide, part of the "Swiss Public Data MCP Portfolio") | BFS STAT-TAB: 682 tables / 21 themes, cross-canton comparison, population & price-index tools, 15 tools | 0.9.0, MIT, Python ≥ 3.11 | **Alpha**: tool names/schemas may change before 1.0; pin a git tag | Verified (README + PyPI) |
| **swiss-snb-mcp** (same portfolio) | SNB exchange rates, balance sheet, policy rate/SARON, M1–M3, banking stats, balance of payments | 0.5.0, MIT | Alpha | Verified (README + PyPI) |
| swiss-democracy-mcp (same portfolio) | Swissvotes, BFS votes, Polis | 0.3.0, MIT | Alpha | Verified (PyPI) |
| Other portfolio servers | energy, electricity, food safety, meteo, parliament, federal finance | various | — | Secondary |
| **mcp-swiss** (vikramgorla) | transport, weather, hydrology, geodata, companies — 95 tools / 27 modules | 0.13.0, MIT, TypeScript (npm), last publish 2026-11-30 | young, single maintainer | Verified (npm) |
| osmcp ("Open Swiss MCP") | opendata.swiss + weather/transport | 0.1.8, licence not declared | early | Verified (PyPI) — licence unknown |

Note: the "Swiss Public Data MCP" named in the brief appears to be the *portfolio* label of malkreide's
servers, not a single server. "MCP Swiss" matches `vikramgorla/mcp-swiss`. Both identifications are
reasonable but **should be confirmed by Louis**.

Observations: all are single-maintainer projects in 0.x, with schemas that may change. They are useful for
discovery and for a "reuse MCP" demo, but a benchmark that must be reproducible should not depend on a moving
tool schema without pinning and recorded fixtures.

### 6.3 Data licences

- BFS datasets on opendata.swiss consistently carry: **"Open use. Must provide the source. Use for commercial
  purposes requires permission of the data owner."** (Secondary, many records)
- SNB cubes: "Non-commercial allowed / commercial with permission / reference required" — terms may differ by
  cube (Secondary).
- Consequence: an open-source, non-commercial research project is fine with attribution. Embedding small
  reference values in benchmark datasets is likely acceptable with attribution, but **redistributing bulk data
  or any commercial use (e.g. a commercial hosted service) needs checking**. The runtime must carry licence
  metadata in every source record.

---

## 7. Supporting libraries (dependency licences, PyPI, verified)

| Package | Version | Licence | Use |
|---|---|---|---|
| pydantic | 2.14 | MIT | models, validation |
| httpx | 0.29 | BSD-3 | HTTP (model + data APIs) |
| PyYAML | 6.0 | MIT | `yaml.safe_load` only |
| jsonschema | 4.26 | MIT | validate skill schemas |
| typer | 0.29 | MIT | CLI |
| numpy / scipy / pandas | 2.5 / 1.18 / 3.1 | BSD-3 | primitives |
| statsmodels | 0.15 | BSD-3 | regression, CIs |
| numpy-financial | 1.1 | BSD-3 | NPV, IRR, PV, FV |
| mcp | 2.3 | MIT | MCP client |
| fastapi / sse-starlette | 0.165 / 3.7 | MIT / BSD-3 | API (Phase 6) |
| inspect-ai | 0.3.x | MIT | benchmark candidate |

All are compatible with an **Apache-2.0** project licence.

---

## 8. Open verifications (to close at the start of Phase 1/3)

**Update 2026-12-07 — closed by a live `peritus probe`** (see [models.md](models.md#measured-results)):
item 2 (base URL, model id `swiss-ai/Apertus-v1.5-70B`, `json_schema` and `tools` both work with
Apertus on Infomaniak). Infomaniak serves 10 models on that product, and no Apertus 8B.
Still open: 1, 3 (whether thinking mode is on is not observable from the probe), 4–7.


1. Apertus licence text and AUP on the HF model card.
2. Infomaniak: real `GET /models` output, exact Apertus id, whether `json_schema` and `tools` work with Apertus
   (a 20-line probe script, run with Louis's token).
3. Whether Infomaniak runs Apertus in thinking mode (affects tool calling and latency).
4. BFS PxWeb table ids for cantonal population; CPI, GDP, unemployment series and their owners (BFS vs SECO).
5. SNB cube ids and their licence wording.
6. Confirmation of which projects "Swiss Public Data MCP" and "MCP Swiss" refer to.
7. Trademark / naming usage of "Apertus" in a third-party project name.
