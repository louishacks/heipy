# Threat model

Scope: the Peritus HTTP API (`peritus.api`) and the web Playground served by it, deployed
as a public, free service with no user accounts. The CLI run by a person on their own
machine is trusted by construction and only mentioned where it differs.

Last reviewed: 2026-12-08 (second pass: [security-review-2026-12.md](security-review-2026-12.md)).

## Assets

| Asset | Why it matters |
|---|---|
| Content sent by people: requests, form values, uploaded CSV/PDF (salaries, rents, invoices, bank details) | Personal data under the Swiss nFADP, sometimes about third parties (employees, tenants) |
| Model provider API key | Direct cost and abuse in the operator's name |
| Model budget (`MODEL_BUDGET`) | A free service can be drained by a few clients |
| Correctness of results | A wrong VAT or payroll figure presented as verified harms the person |
| Server and host | Pivot to other systems, data of other people |

## Trust boundaries

1. Browser to API: everything in a request is untrusted, including headers and file names.
2. API to model provider: the person's text leaves the server (pre-fill only).
3. API to MCP servers and public data APIs: responses are untrusted data, validated by
   the tools' schemas before use.
4. Model output to the runtime: untrusted. It selects a registered operation and fills
   values that Python validates; it is never executed.

## Threats and controls

| # | Threat | Control | Where |
|---|---|---|---|
| T1 | Anonymous abuse of model-backed routes to spend the budget | Lower per-client limit on `/prefill*` (default 10/min) and on runs and opened share links when a model is configured (30/min), budget cap that refuses calls once reached, optional API keys | `peritus.security`, `models/budget.py` |
| T2 | Flooding any route | Per-client sliding-window limit (default 120/min, public files 600/min), 429 + `Retry-After` | `peritus.security` |
| T3 | Huge bodies or uploads exhausting memory or disk | 413 above 11 MB, counted while receiving (not trusting Content-Length); file read capped at 10 MB | `peritus.security`, `api.py` |
| T4 | Malicious PDF or Excel file (decompression or zip bomb, deep nesting, parser crash, slow file) | Parsed only in a worker process killed after 30 s, address space capped at 1 GB (POSIX); PDF: text layer and ruled tables via pdfplumber, 50 pages, 2 M characters; Excel: zip size and ratio checked before parsing, cached values only (no formulas, macros or external links), 10,000 rows, 500 columns; any parser error becomes a 422, parsing off the event loop | `readers.py`, `sandbox.py`, `documents.py` |
| T5 | Malicious CSV (huge rows, binary, formula injection) | Row and column caps, NUL bytes refused, values parsed as data; Peritus never exports CSV, so formulas are never re-emitted | `documents.py` |
| T6 | Path traversal through file names or `path` inputs | File names reduced to a short base name; `path` inputs hidden from forms and refused with 403 | `documents.safe_name`, `api.py` |
| T7 | Prompt injection in an uploaded document or a request | The model only chooses among registered operations and fills a schema; Python validates every value, shows its provenance and computes; the person confirms before any computation; generated text goes through the number and citation check | `prefill.py`, `grounding.py` |
| T8 | Code execution from model output or skills | No `eval`, no model-generated code, skills cannot ship Python | `CLAUDE.md`, `tools/registry.py` |
| T9 | Leak of the model key | Key only in server environment, redacted from traces, never sent to the browser, `/privacy` reports the host only; gitleaks on every push | `runtime.py`, `security.privacy_info`, CI |
| T10 | Retention of personal data (logs, traces, caches) | Traces off in the API unless `PERITUS_API_KEEP_TRACES`; no content logging in the package; `Cache-Control: no-store`; run uvicorn with `--no-access-log` (query strings can hold search words) | `api.py`, `security.py`, deployment guide |
| T11 | Cross-site attacks on the Playground | CSP limited to the server's own origin, `frame-ancestors 'none'`, `nosniff`, `no-referrer`; CORS only for configured origins; API key kept in `sessionStorage` by the UI | `security.py` |
| T12 | Brute force of API keys | Keys of at least 24 characters, constant-time comparison, rate limit applies before routes | `security.py` |
| T13 | Vulnerable or compromised dependency | Lock file with hashes, pip-audit weekly and on lock changes, Dependabot, pinned and checksummed gitleaks in CI | `.github/` |
| T15 | Injection into exported files (`.ics` properties, PDF actions) | `.ics` values escaped with every line break and control character handled, `source_url` plain https; letters through fpdf2 (escaped strings), bounded text | `ics.py`, `letters.py`, [security-review-2026-12.md](security-review-2026-12.md) |
| T16 | Edited share links (values, skill, date) shown as a result on the operator's site | Values validated and recomputed, no explanation by default, the page says the values come from the link | `share.py`, `api.py`, Playground |
| T17 | Uploaded file sent whole to the model provider | Pre-fill sends only the header and a few rows of a file; explanations replace inputs declared in `documents` with a line count | `runtime.py`, `workflow._without_files` |
| T18 | Code or SQL injection through table questions or maths expressions | Python builds every SQL statement (synthetic column names, bound values, DuckDB without external access); maths text read by Peritus's own parser, never by `sympify` | `tools/tables.py`, `tools/symbolic.py` |
| T19 | A flood of slow computations (SymPy, DuckDB, PDF) blocking the server | Each runs in a worker with time and memory limits; a request waits at most one time limit for a busy worker | `sandbox.py` |
| T20 | XML attacks in bank statements (external entities, entity expansion) | Any DOCTYPE or entity declaration refused before parsing; Python's parser fetches nothing; size and entry caps | `tools/bank.py` |
| T21 | Malicious community skill | Data only (no code, no `llm` step), bounded formula grammar, sources on an allowlist, never routed automatically, reviewed pull request, withdrawn after `review_by` | `community.py` |
| T22 | Clickjacking or data capture through the widget | `/embed/*` framed only by `PERITUS_EMBED_ORIGINS` (none by default); the host page is another origin and only receives the frame's height | `security.py`, `web/static/widget.js` |
| T14 | Wrong result presented as verified | Independent recomputation (`verify.py`), dated and sourced rule tables, `retrieved`/`computed`/`generated` separation | `verify.py`, `rules.py`, `result.py` |

## Known limits (accepted for now)

- By default rate limits live in one process's memory: several workers or replicas each
  count on their own, and a restart resets them. Set `PERITUS_API_RATE_LIMIT_REDIS_URL`
  to share them; the Redis limiter fails open when Redis is down (the budget cap still
  bounds model spending) and its fixed window can let up to twice the limit through
  around a minute boundary.
- Behind a reverse proxy, the client address is the proxy's unless uvicorn runs with
  `--proxy-headers --forwarded-allow-ips=<proxy address>`. Without it, all visitors share
  one rate-limit bucket.
- Starlette may spool a multipart upload larger than 1 MB to a temporary file while the
  request runs; it is deleted when the request ends. Use a host whose temporary
  directory is not persisted or backed up (for example a tmpfs).
- PDF and Excel files are read by one worker process at a time: a slow file holds the
  next upload until it is stopped (30 s); a third waiting upload is refused as busy.
- Worker processes bound time and memory, not privileges: they run as the server's user
  with its environment. A code-execution bug in a parser (pdfplumber, openpyxl, DuckDB)
  would reach the model key. Run the server in a container that holds no other secrets.
- One client can keep a worker busy within its rate limit; others then get "busy, try
  again" for SymPy, table questions or uploads until it stops.
- API keys are shared secrets with no expiry or scopes. Rotate them by changing
  `PERITUS_API_KEYS`.
- The model provider receives the text of pre-fill requests and documents. Where it
  processes data, and whether it keeps it, depends on the provider's terms.
