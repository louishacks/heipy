# Security review: letters, share links, calendar export and the Playground

Date: 2026-12-07. Scope: `peritus.letters`, `peritus.letter_templates`, `peritus.share`,
`peritus.ics`, their routes in `peritus.api`, and the Playground (`peritus/web`). Method:
code reading, then a test for each finding (`tests/test_output_security.py`) and a check in
Chromium against a running server. Findings are listed with what was changed.

## Findings

| # | Area | Finding | Severity | Status |
|---|---|---|---|---|
| R1 | `.ics` | `_escape` turned CRLF and LF into `\n` but kept a lone CR, other Unicode line breaks and control characters. A calendar name or title holding one could start a new property (`ATTACH`, `BEGIN:VALARM`) in some calendar clients. | Medium | Fixed: every line break becomes the escaped `\n`, other control characters are dropped. |
| R2 | `.ics` | `source_url` was only checked for the `https://` prefix and written unescaped, so a URL holding CRLF could inject properties. | Medium | Fixed: spaces and control characters are refused. |
| R3 | Letters | Paragraphs, signatories and enclosures had no length limit: one request could ask for a PDF of thousands of pages (CPU and memory). | Medium | Fixed: 4,000 characters per paragraph, 200 per line, 40 for the enclosures label (30 paragraphs at most, as before). |
| R4 | Letters | PDF injection through the subject or the text. | None found | fpdf2 writes text as escaped strings in compressed content streams and the title as an escaped literal; the test checks no action, annotation or name tree appears. Letters are written with the core Helvetica font in Windows-1252, and characters outside it are refused (existing check). |
| R5 | Share links | A link is not signed: anyone can edit the values, the skill or the date shown. | Low (by design) | Kept: the server validates the values against the skill's schema, refuses skills that read files and the `path` input, and recomputes the result. The page now says the values come from the link and should be checked. Signing would tie links to one server's secret and add no protection against someone who writes their own link. |
| R6 | Share links | Opening a link asked for a model explanation by default. Edited values could then make the model write misleading text on the operator's site, and every open of a widely shared link cost a model call. | Medium | Fixed: `/share/open` defaults to `explain: false` and the Playground opens links without one. The recipient can still ask for "explain simply". |
| R7 | Rate limits | `/skills/{name}/run` and `/share/open` call the model for explanations but were only under the general limit (120/min). | Medium | Fixed: when a model is configured they also count against `PERITUS_API_RUN_RATE_LIMIT` (30/min per client). |
| R8 | Playground | XSS through results, sources, letter citations or share values. | None found | All content goes through `document.createElement` and text nodes; no `innerHTML`, `eval` or inline handlers; CSP `script-src 'self'`. |
| R9 | Playground | Links were made clickable for any string starting with `http(s)://` and for any source URL without a scheme check. A `javascript:` source URL would have been blocked by the CSP, but not by the code. | Low | Fixed: one `isWebUrl` check (http or https, no spaces) before any `href`. |
| R10 | Playground | The access key is kept in `sessionStorage` and sent only to the same origin. | Info | OK. A script injected into the page could read it; the CSP and R8 make that unlikely. |
| R11 | Downloads | `Content-Disposition` file names come from the template registry or fixed strings, not from the request. | None found | OK. |

## Second pass (2026-12-08): Skill Creator, widget, uploads, accounting, SymPy

Surfaces added since the first pass: community skills and the Skill Creator, the
embeddable widget, Excel/CSV/PDF uploads with table questions (DuckDB), camt.053 bank
statements, and the SymPy worker.

| # | Area | Finding | Severity | Outcome |
|---|---|---|---|---|
| R12 | Uploads, explanations | The explanation step put every input in the model's prompt, including the whole uploaded file held by a skill's `documents` input (up to 1 MB: every row of a CSV, every entry of a bank statement). Pre-fill already sent only a header and a few rows. | Medium (data minimisation, cost) | Fixed: inputs declared in `documents` reach the model as "[file content, N lines, not sent to the model]". The explanation works from the computed result. Test in `test_tables.py`. |
| R13 | Worker processes | Requests for one worker (SymPy, DuckDB, Excel/PDF readers) waited for it without limit. A flood of slow requests could hold every thread of the server's pool, stalling all tools for everyone. | Medium (availability) | Fixed: a request waits at most one time limit for a busy worker, then gets "busy, try again". Test in `test_sandbox.py`. |
| R14 | camt.053 | The DOCTYPE check looked only at the first 4 KB, so a DOCTYPE after a long comment passed it. Python's parser does not fetch external entities and entity declarations were already refused anywhere, so nothing was exploitable. | Low | Fixed: the whole text is checked. |
| R15 | Table questions | SQL injection through column names, filter values or the question. | None found | Python builds every statement; columns get synthetic names (`g0`, `v`, `f1`), values are bound parameters, DuckDB runs in memory with external access and extension loading off and its configuration locked, in a worker. |
| R16 | SymPy | Code execution through an expression. | None found | Peritus's own parser builds SymPy objects; `sympify`/`parse_expr` never see the text. Length, token, depth, exponent and digit limits, then a worker with time and memory limits. |
| R17 | Skill Creator, community skills | Code or prompt injection through a draft; denial of service through formulas. | None found | Drafts are JSON data (no YAML from the API, so no alias bombs), formulas use the bounded calc grammar, community skills have no `llm` step and are never routed automatically, source URLs must be on an allowlist, and proposals go through a reviewed pull request. |
| R18 | Widget and `/embed/*` | Clickjacking, or the host page reading what a person types. | None found | `/embed/*` may be framed only by `PERITUS_EMBED_ORIGINS` (none by default); every other page keeps `frame-ancestors 'none'`. The frame is another origin, so the host cannot read it; the only message is the page height, and `widget.js` checks its origin and source. |
| R19 | Worker processes | A worker limits time and memory, but it runs as the same user and inherits the server's environment (model key). Code execution inside a parser (pdfplumber, openpyxl, DuckDB) would not be contained. | Info (accepted) | Documented in the threat model. Deploy in a container that holds no other secrets; keep the lock file current (pip-audit). |

## Not covered

- No automated browser test runs in CI yet (the Playground was checked by hand in
  Chromium: key dialog, 429 message, shared link, invalid link, no CSP violation).
- The model's own output in explanations is still checked only for figures and citations
  (`peritus.grounding`), not for instructions to the reader.
