# Prompt rules from Apertus failures

Heipy asks the model three things: which skill fits a request (`SELECT_SYSTEM`), which
inputs the request gives (`EXTRACT_SYSTEM` and the message built in `Router._extract`), and,
when a reply is refused, a correction (`ModelAdapter.generate_structured`). Python checks
every reply (schema, numbers and dates found in the request, routing rules), so a prompt
rule never replaces a check: it makes a refused reply, a repair round or a clarification
question less likely.

This page lists the failure patterns of Apertus 70B in Heipy mode and the rule written for
each. Where Python can guarantee the outcome, the fix went to Python instead
([benchmark-v2-fixes.md](benchmark-v2-fixes.md), [benchmark-newskills.md](benchmark-newskills.md)).

## Failure patterns

Run 1 of the new-skills and accounting sets (`20261209T101153Z-a9d107`,
`20261209T110650Z-545af3`): 75 of 163 tasks missed by Apertus in Heipy mode, sorted by a
script on the trace errors (approximate: a task counts once, under its first cause).

| Pattern | Tasks | Example | Where it is handled |
|---|---:|---|---|
| Wrong skill | 20 | a payslip given in a sentence sent to the payroll calculator | mostly Python (routing rules, second candidate); selection rules below |
| A field filled or left out wrongly | 11 | depreciation with both a category and a rate; `amount` left out of a prepaid expense | extraction rules 3 to 5; field descriptions |
| No JSON: the reply was cut | 11 | a whole trial balance copied into `text` | Python fills pasted documents |
| The answer given instead of the inputs | 9 | `{"operation": "iban", "valid": true}`, `{"result": 2000}`, an `answer` property, a `text` field holding a summary | extraction rules 1 and 2, examples, repair hint |
| Silent wrong value | 7 | a net salary put in `gross_salary`; a closing date used as the start of a period | extraction rule 4; Python checks where possible |
| Notation | 5 | `US-gallon`, `infty`, `PE`, `y' = 3y` | Python aliases; extraction rules 6 and 8 |
| Values left unused | 3 | a duplicate check that ignores the amounts asked about | extraction rule 5; repair listing |
| Other (tool or data) | 9 | | Python |

Benchmark v2 adds: invented dates and cantons when the request gave none (abs-31, abs-35,
abs-47), a yearly premium period for monthly premiums (lamal-10), and a rate left out
(pay-02). Dates and cantons are now checked by Python; the extraction rules say the same
thing to the model.

## Rules

### Selection (`SELECT_SYSTEM`)

- Prefer the skill made for the kind of thing the request is about (a payslip, an invoice,
  a bank export, a trial balance, a differential equation, a matrix) over a general
  calculator.
- When the user gives a document or its figures and asks whether it is right, choose the
  skill that checks that document, not one that computes it again.
- Choose `none` for what no calculation gives: an account holder, advice, a design, a
  forecast, a price or rate that is not in the request.

### Extraction (`EXTRACT_SYSTEM`)

1. Only the schema's field names; never a result, an answer, a total or a verdict.
2. Values copied from the request, nothing computed; a text field holds copied data, never
   an answer or a remark.
3. Fields the request does not state are left out: no null, 0, empty string or guess; a
   missing required value is left out too, and the user is asked.
4. A value goes only in the field that means the same thing (net is not gross, a closing
   date is not the start of a period).
5. The operation is the one asked for whose required fields the request gives; of
   alternatives (category, rate or useful life) only the one stated.
6. Enum values written exactly, never translated.
7. Plain JSON numbers, Swiss and Italian thousands read correctly, rates as decimals, ISO
   dates.
8. Formulas in ASCII (`*`, `**`, `-`, `oo`, `exp`, `sqrt`).
9. The JSON object only.

### Extraction message (`Router._extract`)

After the JSON Schema, the model now also sees:

- the operations of a union schema, one line each with their fields (`* = required`), the
  same listing the repair message already used;
- up to three of the skill's own `examples/*.json`, one per operation, introduced as replies
  to other requests whose values are not the user's. Examples that carry a document or run
  past 400 characters are left out (`routing.example_inputs`), and every example shown is
  checked against the skill's input schema (`tests/test_prompt_rules.py`).

### Repair (`shape_hint`)

When a reply has the wrong shape, the correction message names the fields that are not
inputs ("Remove valid: not inputs of this calculation...") and the fields of the operation
the model chose. Before, Apertus was told only "is not valid under any of the given
schemas" and sent the same answer-shaped object back three times.

### Field descriptions

- `probability`: "no event at all (aucun, kein, nessun, none) is equal with k = 0"
  (ns-prob-03: `less_than` with `k = 0`).
- `swiss-closing-entries`: the operation is decided by expense or income, not by the words
  active or passive, with interest owed on a loan as an accrued expense (cpt-clo-06);
  `amount` is the amount stated for the whole period (cpt-clo-05, -08).
- `swiss-closing-entries` names ducroire and Delkredere in its description (cpt-clo-09);
  `csv-data-analyzer` points to `accounting-export-summary` for the inflows and outflows of
  an export (ns-ledger-03).
- `swiss-vat-return`: input tax named in four languages (ns-vatr-03, "imposta precedente").

## What is measured

Offline, these changes are checked for what the model is shown, not for how it behaves:
the examples are valid inputs, the prompts carry the rules, the repair message names the
wrong fields. Whether Apertus makes fewer mistakes needs a live run. Prompt rules can also
make a task that passed fail, so a run must cover the tasks that passed as well as the
remaining failures.
