# Skill format

A Heipy skill is a valid [Agent Skill](https://agentskills.io/specification): a directory
with a `SKILL.md`. Heipy adds one optional file, `skill.yaml`. Other agents (Claude Code,
Codex, Gemini CLI…) ignore it and can still use the skill as plain instructions.

```
skills/my-skill/
├── SKILL.md        # required
├── skill.yaml      # optional Heipy extension
├── schemas/        # optional JSON Schemas
├── prompts or *.md # optional prompt files for `llm` steps
└── references/     # optional documentation
```

## SKILL.md

Follows the Agent Skills spec exactly:

```markdown
---
name: my-skill                 # = directory name; lowercase letters, digits, hyphens
description: What it does and when to use it (max 1024 chars).
license: Apache-2.0            # optional
metadata:                      # optional, strings only
  title: My Skill
  version: "0.1.0"
  category: finance
---
Instructions for the model.
```

`metadata.trust` (optional): `community`, `verified` or `official` (default). With
`metadata.owner` and `metadata.review_by` (YYYY-MM-DD) it drives badges, routing and the
withdrawal of stale community skills; see [community-skills.md](community-skills.md). Community
skills are written as one data file in `skills/community/` and built into this format.

`metadata.keywords` (optional) lists words people use for the skill in French, German
and Italian. When there are more than 5 skills, the router offers the model the 5 whose
words (name, title, description, keywords, lexicon terms, translations) match the request
best: a word few skills share counts more, and a word of the name, title or keywords counts
double. A skill described in English needs keywords to be found from a request in another
language, and the words of short requests ("à la fin", "nach Jahren") belong there too.

Other frontmatter keys are rejected. `metadata` values must be strings (no lists or nesting);
the frontmatter is read with every scalar as a string, so `version: 1.10` stays `"1.10"`.

## skill.yaml

All keys are optional; unknown keys are rejected.

| Key | Meaning |
|---|---|
| `inputs` | JSON Schema (inline or relative path) that run inputs must satisfy |
| `outputs` | JSON Schema used by `validate: {schema: outputs}` steps |
| `languages` | languages the skill supports, e.g. `[en, fr, de, it]` |
| `permissions` | `{network: false, filesystem: false}`; a tool that needs more cannot run |
| `tools` | ids of registered tools the skill may call |
| `workflow` | list of steps (below) |
| `result` | id of the step whose output becomes `RunResult.data` (default: last computed or retrieved step) |
| `lexicon` | terms of a request that fix an input value (below) |
| `territory` | inputs that name a canton, filled from canton names, towns and postal codes (below) |
| `documents` | document kinds passed whole to one input, e.g. `{csv: text}`; kinds `csv`, `xlsx`, `pdf`, `text`, `xml`; an Excel sheet or the tables of a PDF reach a `csv` input when no `xlsx`/`pdf` input is declared ([library](library.md)) |
| `routing` | terms a request must or must not contain for the router to offer the skill, and numbers the skill always uses (below) |

### Lexicon

```yaml
lexicon:
  - field: category              # an input property (checked when the skill loads)
    value: reduced
    source: "LTVA art. 25 al. 2" # where the terms come from
    terms: [livre, Bücher, books, médicament]
```

Terms match whole words, case-insensitive, with common plural endings (`livre` matches
`livres`, not `livraison`). A capitalised term of 5 letters or more also starts a German
compound (`Zeitung` matches `Zeitungsabo`; `Buch` does not match `Buchhaltung`). Only
top-level fields are set, never fields inside lists. When a request has terms for exactly one value of a field, the
router shows that to the extraction model and then sets the field itself, at the top level
of the inputs, if the chosen operation has it. A value set this way counts as found in the request, so a number
fixed by a word (`alone` -> `founders: 1`) does not trigger a clarification.

The router also fills a date input the model left out: when the chosen operation has
exactly one date field and the request names exactly one date, month, quarter or year,
that date is used (a period gives its last day, a year its 31 December). Terms for two values of a field ("books and
a restaurant meal") leave the field to the model. Each change is in the `route_repair`
trace step.

### Territory

```yaml
territory:
  canton: canton_code        # input holding a two-letter code (VD, ZH...)
  region: canton_bfs_name    # input holding the BFS name ("Valais / Wallis")
```

Each listed input gets lexicon entries from the Swiss territory reference
(`heipy.territory`, see [territory.md](territory.md)): canton names in German, French,
Italian and English. For `canton_code`, also French adjectives (`vaudois`), main towns
(`Lausanne`, `Winterthur`) and any "postal code + locality" written in the request
(`1950 Sion`, `CH-8001 Zürich`). The usual lexicon rules apply: terms for two cantons
leave the field to the model. Forms show the canton choices in the reader's language;
`translations.yaml` need not list them (a label it gives wins). The field must be an input.

### Routing

```yaml
routing:
  require: [leasing*, lease*]                     # offered only if one of these is written
  exclude: [impôt à la source, Quellensteuer*]    # never offered if one of these is written
                                                  # outside pasted data (table rows, XML)
  fixed: [12]                                     # numbers the skill always uses (12-month plan)
  sentences_only: true                            # not offered when a table or XML is pasted
```

Terms match whole words, case and accents ignored, with plural endings; a term ending in
`*` matches any word that starts with it. `require` and `exclude` are applied before the
shortlist, so the model never sees a skill they rule out (a plain loan never reaches
`leasing-or-loan`, a withholding-tax question never reaches `swiss-payroll`). They do not
apply when the user picks the skill. `fixed` numbers count as used by the number check,
like schema defaults (defaults of fields inside lists count too). `sentences_only` keeps a
skill that takes a few figures from a sentence (`swiss-capital-loss`) away from requests
with a pasted export, which another skill reads whole (`swiss-closing-review`).

When the chosen skill leaves values of the request unused and the shortlist ranked other
candidates above it, the router extracts inputs for those (best first, at most two) without
another selection; one is kept only if it uses every value and finds every value in the
request (a payslip to check first sent to the payroll calculator). The best-ranked skill
never gives way: its unused values lead to a clarification.

### What the router checks

Before a skill runs, Python checks the model's extraction (`heipy.routing`):

- every number is written in the request (also as a percentage, as a frequency in words,
  "quarterly" giving 4 and 3, or a month name, "first payment in March" giving 3); a number
  with one dot and three decimals ("410.000") is read both ways, an amount with a currency
  as thousands;
- every date is a day the request names or implies (its dates and the days next to them,
  the first and last days of its months, periods and years, today); an optional date may
  fall anywhere in a period the request names when it names no day;
- every canton is named in the request (a canton name, main town, postal code with its
  place, or the code as a word): "Bâle" or "Appenzell" alone is asked about;
- every number of the request is used, except names ("3a", "art. 25", "Q4"), ordinals
  ("13. AHV-Rente", "13th"), unit sizes ("per 100 km", "pour 100 yuans") and answer formats.

When a check fails, the extraction is retried once with the problem stated; if it still
fails, the user is asked for the missing value instead of getting a guess.

## Forms

`heipy.catalog` turns the `inputs` schema into forms for the skill library, with no extra
file to write: one form per `operation` when the schema is a `oneOf` of branches that each fix
`operation` with `const`, otherwise one form. Field types: `number`, `integer`, `string`,
`boolean`, `date` (`format: date`), `choice` (`enum`), `number_list`, `table` (list of
objects), `group` (object with properties) and `map` (free-form object). A field declared
with `"unit": "ratio"` is shown as a percentage; `from_display` converts typed percentages
back with decimal arithmetic. `title`, `description`, `default` and bounds become the
label, help text, initial value and limits. `heipy form <skill>` prints the forms and
`heipy validate` refuses a schema that cannot become one (recursive `$ref`, lists of
lists). See [library.md](library.md) for drafts, documents and the HTTP API.

## translations.yaml (optional)

Display text of the skill in French, German, Italian or English, for the Playground and
`GET /skills?lang=`, `GET /skills/{name}?lang=`. It changes only what people read: names,
values, schemas, routing, prompts and results keep the skill's own text.

```yaml
fr:
  title: TVA suisse
  description: One or two sentences for the library card.
  operations: {add_vat: Ajouter la TVA}          # operation -> form title
  fields:
    amount: Montant                              # label only
    date: {label: Date, description: "Par défaut : aujourd'hui."}
    sales.amount: Montant                        # a column of a table or a sub-field
  choices: {normal: Taux normal}                 # choice value -> label
```

Top keys are languages (`fr`, `de`, `it`, `en`). A field is looked up by its path, then by
its name. Quote a description that contains a comma or a colon. A field description with no
translation is left out in that language rather than shown in English. The tests
(`tests/test_translations.py`) fail when a key names a field, operation or choice that the skill
does not have, or when a language leaves out the title, a field or an operation.

## Levels

- **Knowledge**: `SKILL.md` only. `run_skill(name, {"question": ...})` makes one model call
  with the instructions.
- **Tool**: declares `tools` but no workflow.
- **Workflow**: declares `workflow`.

## Workflow steps

Steps run in order. Each has an `id` (`a-z`, digits, `_`) and exactly one of:

```yaml
- id: compute
  tool: finance.future_value        # must be listed in `tools` and registered in the runtime
  input:
    principal: "${inputs.principal}"
    years: "${inputs.years}"
  timeout_s: 30                     # default 30
  retries: 1                        # 0-3, only for transient errors and timeouts
  retry_delay_s: 2                  # optional, 0-60: first wait before a retry, doubled each time

- id: check
  validate:
    schema: outputs                 # "outputs", "inputs", "verified" or a JSON file in the skill
    data: "${compute.output}"

- id: explain
  llm:
    prompt: explain.md              # prompt file in the skill directory
    context: [inputs, compute]      # only these values are sent to the model
    # schema: {...}                 # optional: ask for validated JSON instead of text
    # check_numbers: true           # default: every figure of a text answer must be in the
                                    # data or the request; one rewrite, then the step fails
    # facts: true                   # default: the model writes figures as {fact_id}
                                    # placeholders, filled by Python (see below)
  optional: true                    # if it fails, deterministic results are still returned
```

A tool step's `input` is either a mapping (as above) or one whole reference such as
`input: "${inputs}"`, which passes all run inputs to the tool.

References: `"${inputs.x}"` or `"${step_id.output.field}"`, with list indices as numbers
(`${rows.output.items.0}`). A value that is exactly one reference keeps its type; references
inside longer text are inserted as text. There are no expressions, conditions or loops, and
nothing is evaluated as code. A step can only read inputs and earlier steps.

## Tools

Tools are Python functions registered in the runtime, never shipped by skills (MVP rule):

```python
from pydantic import BaseModel
from heipy import ToolRegistry

tools = ToolRegistry()

class Pair(BaseModel):
    a: float
    b: float

class Number(BaseModel):
    value: float

@tools.tool("math.add", description="Add two numbers.")
def add(p: Pair) -> Number:
    return Number(value=p.a + p.b)
```

Options: `kind="computed" | "retrieved" | "validated"`, `network=True`, `filesystem=True`.
Built-in tools are registered in `heipy.tools.default_registry()`; `ToolRegistry.list()`
returns them with their descriptions and schemas.
A tool whose output model has a `sources: list[Source]` field contributes those sources to
the result.

## Primitives for tool authors

Two modules hold what computing tools share:

- `heipy.rules`: `RuleTable` holds values that change by law on known dates (rates,
  thresholds), one `Period` each with its sources. `table.at(day)` returns the value, its
  validity, the sources (with the period filled in) and notes; it refuses dates the table
  does not cover and notes dates after `checked_on`. `table.for_year(year)` refuses a year
  split across two periods. `fedlex(eli, sr, title, retrieved)` builds the `Source` of a
  federal text.
- `heipy.verify`: `exact(x)` (exact fraction of a number as written), `Tolerance`
  (`HALF_CENTIME`, `EXACT`, or absolute/relative), `check(name, expected, actual, tolerance)`
  and `verification(checks, method, conditions=...)`, which builds the common
  `Verification` output of `*.verify` tools.

Three primitives help the model where it is weakest (understanding the request, not
computing):

- `heipy.normalize.find(text, reference_date)` reads numbers (Swiss formats, "1,5 Mio"),
  percentages, amounts with a currency, dates, months, quarters, year ranges and relative
  periods ("fin du trimestre", "letztes Jahr") in French, German, Italian and English.
  Routing gives these readings to the extraction prompt and to its grounding checks.
- `calc.evaluate` / `calc.verify` (skill `exact-calculator`): arithmetic expressions read by
  a parser written in Heipy (no `eval`), evaluated with fractions and checked with
  50-digit decimals. It reads Swiss and typographic notation (1'250.40, ×, ÷, −), comma
  thousands (2,875.40), decimal commas outside function calls (17,5) and "x % of/de/von y". An input named `expression` is grounded like numeric inputs: its
  numbers must appear in the request (whole numbers 0-12 and 100 are allowed as structure).
- `symbolic.solve`, `symbolic.calculus` and their `verify` tools (skills `equation-solver`,
  `calculus`), `physics.formula` / `physics.verify` (skill `physics-formulas`): expressions
  read by the same kind of parser and turned into SymPy objects (SymPy never reads text),
  computed in a worker process with a time limit, and checked numerically with mpmath
  ([symbolic-maths.md](symbolic-maths.md)).
- Sciences ([sciences.md](sciences.md)): `chem.molar_mass`, `lab.compute`, `bio.sequence`,
  `linalg.compute`, `measure.compute`, each with a `verify` tool that recomputes another
  way (atoms recounted, equations with fractions, a codon table per amino acid, cofactor
  expansion, numerical derivatives); `prob.compute`, `kinetics.compute` and `ode.solve` (lots 2 and 3), checked
  with exact fractions, mpmath and a refit from another starting point.
- `heipy.grounding.unsupported_numbers(text, data, request)`: the figures of a generated
  text that neither the data nor the request supports, allowing rounding to the precision
  written and percent/decimal forms. `llm` steps use it by default (`check_numbers`).

- `heipy.facts`: the data of a text `llm` step becomes labelled facts (every number,
  totals of lists of amounts, percent forms of rates), formatted the Swiss way (42'560.00,
  8.1 %). The model is asked to write each figure as a placeholder such as
  `{calculate.net_annual}`; Python replaces it with the exact text. Unknown placeholders
  and typed figures not found in the data get one rewrite, then the step fails.
- `heipy.units`: tools declare units on their output fields, `Field(json_schema_extra=RATIO)`
  for a decimal ratio (0.0284 = 2.84 %), or `{"units": {"cagr": "ratio"}}` for the keys of a
  free-form map; a dict may also state `"unit": "ratio"` for its `result`/`value`. The units
  of each `llm` context entry come from the skill's input schema (`inputs`) and from the
  tool's output model (tool steps). A ratio fact is then rendered only as a percentage
  (`{annual.latest_change}` -> `2.84 %`), and the number check refuses a ratio written as a
  plain decimal ("grew by 0.0151") or with a percent sign it does not have ("0.0284 %").

- `heipy.law`: the text of the Civil Code, Code of Obligations and Criminal Code from a
  pinned Fedlex snapshot (`article(code, number, language)`, tool `law.article`), and the
  citations of a text (`citations`, `unknown_citations`). The number check accepts a
  citation of an existing article and refuses one of an article that does not exist or is
  repealed. See [swiss-law.md](swiss-law.md).

A workflow requires that the recomputation agreed with the built-in schema `verified`:

```yaml
- id: check_consistency
  validate:
    schema: verified                # {"consistent": true} required
    data: "${verify.output}"
```

## Example

[`skills/financial-calculator`](../skills/financial-calculator) is the reference
workflow skill: calculate, validate the output schema, recompute independently, require
agreement, then (optionally) explain with the model.

## Validate

```bash
heipy validate my-skill          # by name, from the skills directory
heipy validate path/to/my-skill  # any directory
```

## Test in every language

Each skill needs one end-to-end case per language listed in `languages` (default `[en]`)
in [`tests/data/e2e_cases.yaml`](../tests/data/e2e_cases.yaml): the request as a person
would write it, the model's scripted extraction and explanation, and the expected values,
derived independently of the tools. `tests/test_e2e_languages.py` runs the whole path
offline (routing repairs and grounding, the workflow, Swiss data from `recordings/`, the
number check of the explanation) and fails when a skill or a language has no case, or when
a request needs a second extraction.
