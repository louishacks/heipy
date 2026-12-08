# Playground (web app)

The Playground is the skill library in a browser. A person describes what they need or picks a
skill, checks a form that the model may have pre-filled, and gets a result computed and verified
by Python, with its sources and the trace of the computation. No account, no build step, no
outside asset: four static files served by the Peritus API.

## Run it locally

```bash
uv sync --extra api --extra documents
uv run uvicorn peritus.api:app            # then open http://127.0.0.1:8000/
```

Without a model (`MODEL_PROVIDER=none`, the default) everything works except what needs one:
the search box matches keywords instead of choosing a skill, and documents can fill a form only
from CSV files whose column headers name its fields. With a model configured in `.env`
(see `.env.example`), the search box pre-fills the form from a sentence and PDF files can be read.
Every pre-fill and every explanation is a paid model call bound by `MODEL_BUDGET`.

`create_app(runtime, web=False)` serves the API without the Playground.

## What it does

| Part | Behaviour |
|---|---|
| Home | The home page is the server-rendered `/{lang}/` page: a question box, the life journeys, every calculator grouped by audience (individuals, companies, tools and data) then by category, and the letters. A plain visit to `/` goes there; `/?q=...&lang=..` (the home page's question box) asks the question in the Playground. |
| Search | With a model: `POST /prefill` chooses the skill and fills its form, nothing is computed. Without: `GET /skills?q=`. The answer replaces the home page; if no calculator fits, a link leads back to all of them. |
| Ask on a calculator | With a model, each calculator (Playground and `/{lang}/skills/{name}`, not the widget) offers "Describe your situation in your own words": `POST /prefill` with that skill, then the same confirmation card. |
| Confirmation card | Shown above a pre-filled form, in plain words. It lists only what the person must look at (a missing or invalid value, a value guessed by the model, numbers of the text that no value uses, an uncertain choice of calculator), says which fields were understood from the person's words, and that the other values keep their usual setting. Doubted fields are highlighted, and each value taken from the text or a document shows where it came from ("From your text: «2'500 Franken»", "From the document (row 2, column 'amount')", "Guessed by the model, please check"); defaults carry no badge. |
| Form | Generated from the skill's input schema (`GET /skills/{name}`): one tab per operation; numbers typed the Swiss way (`1'250.50`, `8,1`); percentages shown as %; lists, tables with rows, groups and variables. Optional numbers, dates and lists that nobody filled in are folded under "Advanced options" when there are at least three of them (choices stay visible). Errors from the server (422) are shown next to each field and in a summary, and open the folded part when needed. |
| Documents | `POST /prefill/document` with the skill and operation; CSV/TSV, PDF with a text layer, up to 10 MB. |
| Result | Headline figure with its label (the result key holding the same value, e.g. "Net pay per salary"), independent-verification badge, explanation (labelled generated, figures checked), details and formula; assumptions, values used (with the fields the person changed) and sources are folded, with their count (institution, dataset, period, units, retrieval date, licence, link), and the trace: each step, what ran it, its time, and every output labelled retrieved, computed, validated or generated. |
| Export | "Save as PDF / print" uses the browser's print dialog with a print stylesheet that keeps only the result (trace expanded). "Download the data" saves the result as JSON. |
| Share | "Share a link" calls `POST /share` and copies `/#share=<token>`; the token stays in the URL fragment. Opening it calls `POST /share/open`, fills the form with the shared values and shows the result recomputed with today's rules ([outputs.md](outputs.md)). |
| Calendar | A result whose value is a date (a last working day, a deadline) offers "Add to my calendar": `POST /calendar` returns an `.ics` with reminders 7 days and 1 day before. |
| Letters | A result that drafts a letter (rent reduction request) shows it with copy and download. "Letters ready to send" on the home page opens the letter templates (`GET /letters`, form from their schema): preview with the cited articles checked (`?format=json`) and PDF download. |
| Explain simply | With a model, runs the same confirmed values again with `style: "simple"` and shows the plain-language explanation. |

## Languages

Interface text is in French, German, Italian and English (`static/i18n.json`, checked by
`tests/test_web.py`: same keys and placeholders in every language, every key used by the app
exists). The language follows the browser, can be changed in the header and is remembered in
`localStorage`. When the person has not chosen one, a question asked in another language
switches the interface to it (`Draft.lang`, read from the request's short words by
`normalize.language_of`). Result keys are labelled by a shared glossary (`out.<key>`, or
`out.<skill>.<key>` where a skill needs its own word) and rates are shown as percentages.
Sentences written by Python (assumptions, the result line, table rows, check messages and
sources) stay in English in the result, which is what traces, grounding and the JSON download
keep; `POST /skills/{name}/run` and `/share/open` add `phrases`, each sentence in French,
German and Italian, and the page shows them in its language (switching language needs no new
run). `peritus.phrases` finds them in a catalogue of templates,
`data/phrases/phrases.yaml`: a lookup, not machine translation, so a sentence without a
template stays in English. `tests/test_e2e_languages.py` fails when a skill's case produces an
assumption, caveat, result line or source without a template; titles of official documents and
retrieved dataset titles keep their original wording. A new tool sentence needs a template
(`{name}` for a value, `{name:d}` for a date, `{name:t}` for a part translated again). Skill titles, descriptions, form labels, operations and choices come from each
skill's `translations.yaml` (see [skill-format.md](skill-format.md)) through `?lang=`; a skill
without one is shown in English.

## Privacy and security

- Nothing is stored in the browser except the chosen language (`localStorage`) and, when the
  server asks for one, the access key (`sessionStorage`, gone when the tab closes).
- The page has a strict Content Security Policy (`'self'` only, no inline script or style), no
  third-party font, script, image or analytics, and sends no referrer.
- Text from the server is always inserted as text, never as HTML.
- The footer reads `GET /privacy` when the server offers it. On `401` the page asks for an access
  key and sends it as `Authorization: Bearer`; `429` shows how long to wait (`Retry-After`);
  `413` says the file is too large.

## Files

```
src/peritus/web/
  index.html          shell: header, language menu, key dialog, footer
  static/app.js       the app (ES module, no dependency): routing, library, forms, results
  static/style.css    light and dark themes, print stylesheet
  static/i18n.json    interface text in fr, de, it, en
  static/favicon.svg
  static/widget.js    the embeddable widget for other sites (docs/web-pages.md)
```

Accessibility: semantic landmarks and headings, a skip link, a label for every control,
descriptions and errors tied with `aria-describedby`, an error summary that takes focus, a live
region for status, focus moved to the page title on navigation, visible focus, 44 px targets,
reduced-motion support and contrast checked in both themes. An axe-core 4 audit (WCAG 2.1 A/AA
and best practices) found no violation on the home page, a pre-filled draft, a result with its
trace, a form with errors and a letter, in light and dark themes (2026-12-08, by hand with
Playwright). The page title follows the page, and values typed in a form are kept when the
language changes.

The same audit now runs in CI (job `browser`): `tests/browser/a11y.mjs` opens every kind of page
(home, calculator, file calculator, journey, benchmark, Skill Creator, widget) and the main flows
(question, draft, result; CSV upload, draft, result) in the four languages, at 1280 px and 390 px,
and fails on any axe violation or script error. It runs against `scripts/ui_server.py`, the app
with a scripted model (answers from `tests/data/e2e_cases.yaml`) and recorded Swiss data, so no
model is called. Locally:

```bash
uv run python scripts/ui_server.py 8765 &
cd tests/browser && npm ci && npx playwright install chromium && npm run a11y
```

## Not done yet

- Choosing CSV columns by hand when headers do not match field names.
