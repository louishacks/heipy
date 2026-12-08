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

## Not covered

- No automated browser test runs in CI yet (the Playground was checked by hand in
  Chromium: key dialog, 429 message, shared link, invalid link, no CSP violation).
- The model's own output in explanations is still checked only for figures and citations
  (`peritus.grounding`), not for instructions to the reader.
