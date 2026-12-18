# Skill library: forms, drafts, documents and the API

The Playground is a library of skills. A person describes what they want, the model picks
the skill, and the skill appears as a form that the person fills by hand, from their
sentence or from a document. Nothing is computed before the person confirms the form.
Python computes and checks; the model explains with `{fact}` placeholders; sources are
shown. This page describes the engine behind that; the browser interface is described in
[playground.md](playground.md).

```
 sentence ──► Runtime.prefill ─────────┐
                                        ├─► Draft (values + provenance + doubts) ─► person confirms
 file ──► documents.read_document ──────┘                                                   │
          Runtime.prefill_document                                                           ▼
                                                     Runtime.run_skill(confirmed values) ─► RunResult
```

## 1. Catalog and forms (`heipy.catalog`, no model)

- `catalog(skills)`, `card(skill)`, `search(query, skills)`: one card per skill (title,
  description, category, version, languages, operations, network access). Search is word
  overlap, deterministic.
- `forms(skill)` / `form(skill, operation)`: one form per `operation` of the input schema.
  Each form has a flat list of fields (`number`, `integer`, `string`, `boolean`, `date`,
  `choice`, `number_list`, `table`, `group`, `map`) and a self-contained JSON Schema. Skill
  authors write nothing extra: the form comes from the schema they already declare.
- Ratios (`"unit": "ratio"`) are shown as percentages. `to_display` / `from_display`
  convert with decimal arithmetic (6.2 -> 0.062 exactly).
- `field_errors(schema, values)`: validation errors with the path of each field, following
  the chosen operation instead of a generic `oneOf` failure.
- CLI: `heipy form swiss-vat -o add_vat`.

## 2. Drafts (`heipy.prefill`)

`Runtime.prefill(query, skill=None)` runs the router (selection, unless the person already
chose the skill, then extraction and all its repairs and checks) and returns a `Draft`. No
tool runs and no explanation is written.

After the model answered, Python checks every value against the text:

| Origin | Meaning | Evidence |
|---|---|---|
| `request` | found in the person's sentence | the words, e.g. `"10'000 CHF"`, `"5 %"` |
| `document` | found in an uploaded file | the words, and `location` (`row 2, column 'amount'`, `page 1`) |
| `lexicon` | fixed by a skill lexicon term | the term as written, e.g. `livres` |
| `default` | left to the form's default | |
| `model` | chosen by the model with nothing in the text to show for it | |

Doubts list what deserves a second look; a draft with any doubt has status `review`:
`missing`, `invalid`, `unsupported` (origin `model`), `unused` numbers, `defaults`,
`repaired` (Python corrected the extraction), `retried`, `low_confidence`. This follows
the decision of 2026-12-07 to show the confirmation card only when routing had a doubt;
defaults count as a doubt, so a skill with many optional settings (payroll) will often ask
for review. The Playground shows only the doubts the person must act on (missing, invalid,
unsupported, unused, low confidence) and words them itself; `message` stays English for API
clients, and `unused` doubts carry their `numbers`. `prefill.edits(proposed, confirmed)` lists
the fields the person changed.

## 3. Documents (`heipy.documents`)

`read_document(name, bytes)` accepts CSV/TSV, Excel (.xlsx, .xlsm), PDF and plain text up
to 10 MB. CSV is read by Python (delimiter sniffing, Swiss numbers). Excel and PDF files are
parsed in a worker process with a time limit and a memory cap (`heipy.readers`): an Excel
sheet becomes a header and rows from the values Excel saved (openpyxl, extra `tables`;
formulas are not computed, macros not read), a PDF its text layer and ruled tables
(pdfplumber, extra `documents`). The first three pages are also rendered (pypdfium2) and
scanned for a Swiss QR Code (zxing-cpp), so a QR-bill fills `invoice-check` without a model:
payload, amount, IBAN and, from Swico billing information, invoice date and UID. A PDF
without text and without a Swiss QR Code (a scan) is refused because there is no OCR. See [tables-and-documents.md](tables-and-documents.md). `Runtime.prefill_document(doc, instruction=None, skill=None, operation=None)`:

1. Without a skill, the model chooses one from the instruction and the first 2,000
   characters of the document.
2. Python fills the form when it can: a skill that declares `documents: {csv: text}` (or
   `{xml: statement}` for a camt.053 file) gets the whole file in that input; an Excel
   sheet or the tables of a PDF reach a `csv` input as CSV text. When the person also asks
   a question and the skill has several operations (`csv-data-analyzer`), the model reads
   only the header and the first five rows to choose the operation and the columns; CSV headers that name the columns of a `table` field, or
   the `number_list` fields of exactly one operation, fill them cell by cell. A number
   whose notation does not fit its column (`540,50` in a column of `1'080.00`) is kept as
   typed and flagged `invalid`, never guessed.
3. A CSV or Excel file whose headers do not name the fields of a form that takes columns
   (a `table` or a `number_list`) returns a draft with `status: "columns"`: the header,
   the first three rows and the values to place (`employees/name`, required or not, and
   the column found by name if any). The person chooses; the same file is sent again with
   `columns` (form field, JSON `{"employees/name": "Nom", "employees/age": ""}`, `""` for
   none) and Python reads the cells. No model reads the rows.
4. Otherwise the model reads the instruction and the text (at most 12,000 characters; a
   longer document is refused, not cut). The unused-number check is off for documents: an
   invoice states many numbers that no calculation uses.

Not done yet: OCR, several documents at once (the second file of a comparison is pasted).

## 4. HTTP API (`heipy.api`, optional extra `api`)

```bash
uv sync --extra api --extra documents
uv run uvicorn heipy.api:app --no-access-log   # configured from .env, like the CLI
```

| Method | Path | Does |
|---|---|---|
| GET | `/health` | skills loaded, model id or null |
| GET | `/models` | `{default, choices: [{id, label}]}`: the models a request may pick (`MODEL_CHOICES`) |
| GET | `/privacy` | what the server keeps, where content goes (model host, declared locations) |
| GET | `/skills?category=&q=` | cards (q: keyword search) |
| GET | `/skills/{name}` | card and forms |
| GET | `/skills/{name}/form?operation=` | one form |
| POST | `/prefill` | `{query, skill?, model?}` -> draft (needs a model) |
| POST | `/prefill/document` | multipart `file`, `instruction?`, `skill?`, `operation?`, `model?` -> draft |
| POST | `/skills/{name}/run` | `{values, operation?, as_typed=true, explain=true, request?, proposed?, model?}` -> `{result, inputs, edits}` |

- Keys stay on the server. Each pre-fill costs model calls and is bound by the adapter's
  `MODEL_BUDGET`. Optional API keys (`HEIPY_API_KEYS`, 401 without one), per-client
  rate limits (429 with `Retry-After`), a request size limit (413) and strict headers come
  from `heipy.security`; see [deployment-security.md](deployment-security.md) before a
  public deployment.
- Skills that read files on the server (`permissions.filesystem`) do not show their `path`
  input, and a run that sends one is refused (403): files come in as uploads.
- `model` picks one of the ids that `GET /models` lists; any other id is refused (422), so a
  request can never name a model the operator did not offer. Without it, `MODEL_ID` is used.
  The Playground shows a model menu in its header when the server offers more than one.
- `HEIPY_API_CORS_ORIGINS` (comma-separated) allows a browser front end on another origin.
- Validation errors return 422 with `{"errors": [{path, message, validator}]}`.
