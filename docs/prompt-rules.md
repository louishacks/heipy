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
3. Every field whose value the request states is filled, in any wording or format (a date
   written 01.03.2027 or 1er mars 2027 goes in its date field); a value the request does
   not state is left out, never null, 0 or a default.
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

After the JSON Schema, the model also sees the operations of a union schema, one line each
with their fields (`* = required`), the same listing the repair message already used.

Up to three of the skill's own `examples/*.json` were shown as well in the first version.
Run 1 below showed Apertus copying them: the shape (a vacation request without its start
date, like an example) and even values (the QR reference base `539007547034` of an
example, in three tasks). They were removed.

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

## Run 1 with these prompts (2026-12-09)

Apertus 70B, Heipy mode, commit 2dd7147 (examples still shown, rule 3 in its first
wording), CHF 1.31 by task (the spending ledger counted CHF 1.71). MCP data mode `cache`;
11 `swiss-demographics` tasks failed because the BFS API did not answer within 25 s.

| Set | Correct | Silent errors |
|---|---:|---:|
| New skills (114) | 101 | 3 |
| Accounting v1 (49) | 44 | 2 |
| v2 dev (98) | 87 | 5 |
| v2 held-out (293) | 250 | 24 |

- 7 of the 12 tasks Apertus still missed after the new-skills fixes now pass (IBAN twice,
  Poisson "none", the extra `answer`, two closing entries, the delcredere).
- Regression: silent errors on v2 tasks that passed before. Rule 3 ("leave out every field
  the request does not state") and the examples led Apertus to leave out stated dates
  (vacation days from a start date: 20 days instead of the pro rata, six tasks), to copy an
  example's QR reference base, and to fill `notice_months: 3` from the digits of
  "01.03.2019". Python then answered with its defaults, without asking.

Fixes, checked offline on Apertus's own extractions from this run and on the hand-written
extractions of all 462 value tasks of the four sets (`benchmarks/newskills/replay_routing.py`):

- examples removed; rule 3 reworded to "fill every field the request states";
- `routing.unused_days`: a day the request names that no date input holds counts as a value
  left unused (the model is asked again, then the user); a due date and the next day count
  as the same day;
- "1° luglio 2027" read as a date;
- the day and month of a written date no longer ground a number (`notice_months: 3` from
  "01.03.2019").

Of the run's silent errors replayed, the six vacation tasks, the working-day count and the
two notice periods are now stopped; the hand-written extractions are all still accepted
(no new refusal), and invented numbers are still refused (`tests/test_routing_checks.py`).
The VAT category errors (normal rate for food), the cash plan (`every_months: 12` for a
quarterly payment) and the depreciation left without its `years` are not caught.

## What is measured

Offline, these changes are checked for what the model is shown, not for how it behaves:
the examples are valid inputs, the prompts carry the rules, the repair message names the
wrong fields. Whether Apertus makes fewer mistakes needs a live run. Prompt rules can also
make a task that passed fail, so a run must cover the tasks that passed as well as the
remaining failures.
