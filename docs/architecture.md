# Architecture

Peritus is a Python library with a CLI and an HTTP API on top. A request goes through
three layers, each doing only what it does reliably:

| Layer | Does | Never does |
|---|---|---|
| Model (Apertus, Claude, ...) | chooses a skill, reads values from a sentence or a PDF, explains a result | compute, retrieve data, run code |
| Python (registered tools) | computes, checks, recomputes independently | guess what the person meant |
| MCP servers and official APIs | retrieve Swiss public data | anything else |

## One run

```
request ──► routing ──► inputs (validated) ──► workflow ──► RunResult
            (model)      (JSON Schema)          tool → validate → verify → llm
```

1. **Routing** (`routing.py`, only for `Runtime.run` / `peritus ask`). Requests on a
   subject no skill covers (income tax, customs, weather, ...) are declined by Python. A
   weighted word shortlist of 5 skills, then one model call to pick a skill (or none), then a schema-constrained
   extraction of its inputs. Python checks every extracted value against the request
   (`normalize.py`, `repair.py`); a value it cannot find means a clarification, not a run.
   `Runtime.prefill` stops here and returns a `Draft` (form values with their provenance
   and doubts) for the person to confirm.
2. **Inputs** are validated against the skill's input schema (`Runtime._check_inputs`).
3. **Workflow** (`workflow.py`). Sequential steps from `skill.yaml`: `tool` (a registered
   Python function), `validate` (JSON Schema, including the built-in `verified`), `llm`
   (an explanation, with number and citation checks from `grounding.py` and placeholder
   facts from `facts.py`). Each step has a timeout and a retry budget; optional steps
   that fail make the result `partial`, required ones make it `failed`.
4. **Result** (`result.py`). `RunResult` keeps `retrieved`, `computed`, `validated` and
   `generated` values apart, with their sources, and a `RunTrace` (`trace.py`) of every
   step: duration, attempts, tokens, cost, errors, secrets redacted.

## Modules

| Module | Role |
|---|---|
| `skills.py` | Load and validate `SKILL.md` + `skill.yaml`; `SkillRegistry` |
| `tools/registry.py` | `ToolRegistry`: typed tools (Pydantic in, Pydantic out) with permissions |
| `tools/*.py` | Built-in tools: `calc`, `finance`, `stats`, `data`, `swiss`, `vat`, `payroll`, `payments`, `law`, `rent`, `pension`, `workdays`, `employment`, `places` (`money.py`: decimal amounts, rounding to centimes, Swiss format) |
| `tools/gateway.py` | `DataGateway`: pinned MCP servers and allow-listed APIs; live, record, replay; cache |
| `workflow.py` | `${...}` references, step executor, timeouts and retries |
| `runtime.py` | `Runtime`: the entry point (`run_skill`, `run`, `prefill`, `prefill_document`) |
| `routing.py`, `normalize.py`, `repair.py` | Skill choice and input extraction, checked by Python |
| `rules.py`, `verify.py`, `units.py` | Dated rule tables, independent recomputation, units of tool outputs |
| `territory.py` | Swiss cantons, communes, postal codes and commune history (local copy in `data/territory/`) |
| `grounding.py`, `facts.py`, `law.py` | Checks on generated text: figures, placeholders, citations |
| `phrases.py` | Tool sentences (assumptions, sources) in French, German and Italian, from templates in `data/phrases/` |
| `catalog.py`, `prefill.py`, `documents.py` | Skill cards and forms, drafts with provenance, CSV/Excel/PDF reading |
| `sandbox.py`, `readers.py` | Worker processes with time and memory limits; Excel and PDF parsed there |
| `models/` | `ModelAdapter`: OpenAI-compatible (Infomaniak), Anthropic, Mock; budget ledger |
| `api.py`, `cli.py`, `web/` | FastAPI app, Typer CLI and the static Playground on top of `Runtime` |
| `pages.py`, `journeys.py`, `web/static/widget.js` | Server-rendered page per skill and language, life journeys, embeddable widget ([web-pages.md](web-pages.md)) |
| `letters.py`, `letter_templates.py`, `ics.py`, `share.py` | Outputs of a result: PDF letters, calendar files, share links |
| `bench.py`, `probe.py` | Benchmark runner (bare model vs Peritus), model capability probe |
| `log.py` | Structured log events |
| `security.py`, `encryption.py`, `config.py` | API protection and headers; encrypted traces at rest; TLS-only URLs ([encryption.md](encryption.md)) |

## Swiss data

`DataGateway` is the only way a tool reaches the network. It starts the pinned MCP servers
(`swiss-statistics-mcp`, `swiss-snb-mcp`) as stdio subprocesses with the current Python,
or GETs an allow-listed official API (`data.snb.ch`). Three modes (`PERITUS_MCP_MODE`):
`live`, `record` (live + save each reply under `recordings/`) and `replay` (answer only
from recordings; tests and benchmarks use it). See [swiss-data.md](swiss-data.md).

In `live` mode, answers are kept in an in-memory cache shared by the process
(`PERITUS_CACHE_TTL_S`, default 3600 s, `0` turns it off; at most 512 entries). Error
replies are never cached. A cached answer keeps its original `recorded_at`, so sources
still say when the data was retrieved.

## Time limits

| Where | Limit | Setting |
|---|---|---|
| Workflow step | `timeout_s` (default 30 s, max 600), `retries` (default 0, max 3) | `skill.yaml` |
| MCP call (server start and all calls of one batch) | 90 s | `DataGateway(mcp_timeout_s=...)` |
| Official API GET | 30 s, 5 MB | `HTTP_TIMEOUT_S`, `MAX_RESPONSE_BYTES` |
| Model HTTP call | 120 s (OpenAI-compatible), 300 s (Anthropic) | `MODEL_TIMEOUT_S` |
| HTTP 429 from the model | up to 3 waits, then a retryable error | adapter `rate_limit_retries` |

Timeouts and transient errors (`ToolError(retryable=True)`, HTTP 408/429/5xx) are retried
within the step's budget; other errors fail the step at once.

## Logs

`peritus.log` emits one event per run (`run`), per routed request (`route`) and per data
call (`gateway.call`, `gateway.fetch`). Events carry ids, skill, status, durations, token
counts and cost, never inputs, outputs, prompts or documents. The library only writes to
the `peritus` logger; the CLI and the API print it on stderr:

```bash
PERITUS_LOG_LEVEL=INFO uv run peritus run exact-calculator \
  --input skills/exact-calculator/examples/margin.json --no-llm
{"ts": "2026-12-07T23:03:51.854+00:00", "level": "info", "event": "run", "run_id": "97b7016d…", "skill": "exact-calculator", "status": "success", "route": null, "ms": 2.0, "steps": 6, "failed_step": null, "input_tokens": null, "output_tokens": null, "cost": null}
```

The default level is WARNING, so nothing is printed unless asked. Full step-by-step
traces (with redacted inputs) are written only when `PERITUS_TRACES_DIR` is set.

## Quality gates

CI runs on Python 3.11 and 3.13: `ruff check`, `ruff format --check`, `mypy` (strict, on
`src/peritus`) and `pytest`. Tests are offline: models are mocked, Swiss data is replayed.
