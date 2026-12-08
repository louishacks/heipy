# Benchmark v2: fixes after the first run

The first run of benchmark v2 ([benchmark-v2.md](benchmark-v2.md)) showed three
weaknesses. This page lists what was changed and what was measured **offline**, without
any model call. The v2 held-out split was published after its first run, so it is no longer
blind: nothing here is a held-out result, and a new claim needs a new held-out set.

## What changed

1. **Missing data is asked for, not guessed.** Numbers were already checked against the
   request; dates and cantons were not, so a model could invent them (v2-abs-31, -35, -47,
   -48, -55). Now every date input must be a day the request names or implies, and every
   canton input must be named in the request. "Bâle" or "Appenzell" alone, which are two
   cantons each, and "30 février" are asked about.
2. **The number check no longer refuses correct extractions** for:
   - Italian and German thousands: `CHF 410.000`, `fr. 4.000`, `1.414,89`, `1.250.000`;
   - ordinals: `13. AHV-Rente`, `13th pension`;
   - values in words: "chaque trimestre" (every 3 months, 4 a year), "premier paiement en
     mars" (month 3), "Monatsraten" (12 a year);
   - unit sizes: "pour 100 yuans", "pour 1 dollar canadien";
   - numbers a skill always uses (`routing.fixed`, the 12 months of a cash plan) and
     defaults of fields inside lists (12 salaries of each employee);
   - months named "September" and "November", which the date reader did not know.

   One hole was closed on the way: a request number could ground itself divided by 100
   ("6'200" grounding an invented 62); only numbers up to 100 are read that way now.
3. **Finance routing.** New `routing` rules in `skill.yaml` ([skill-format.md](skill-format.md)):
   `leasing-or-loan` is only offered when the request speaks of leasing, `cash-flow-forecast`
   only for a cash plan or a balance, `csv-data-analyzer` only for a file or a table, and the
   payroll skills never for withholding or income tax (v2-abs-11, a silent error). The
   descriptions of `financial-calculator` (any compounding, loan instalments),
   `statistical-analysis` (slope of the least-squares line) and `exact-calculator` (not for
   statistics) were sharpened, with shortlist keywords in four languages.
4. **LAMal premiums.** "prime mensuelle", "Monatsprämie", "premio mensile", "monthly premium"
   now set the premium period to monthly (v2-lamal-10, a silent error).

## Offline measurements

Replay: each value task's hand-written inputs are given as the model's extraction, and the
router's checks run as in production (`tests/test_routing_checks.py`). A correct extraction
should pass; an invented one should not.

| Check | Before | After |
|---|---|---|
| Correct extractions refused, dev split (83 value tasks) | 9 (6) | 3 (0) |
| Correct extractions refused, all 332 value tasks | 44 (34) | 14 (4) |
| Invented numbers accepted (each numeric input × 1.37), dev | 0 / 247 | 0 / 247 |
| Invented numbers accepted, all tasks | 1 / 949 | 1 / 949 |
| Invented dates accepted (each date + 40 days), all tasks | not checked | 5 / 130 |
| Clarification traps of the first run's failures, invented inputs accepted | 5 / 5 | 0 / 5 |

Notes:

- The 4 remaining refusals ask for a hypothetical reference rate the rent skill cannot take
  (known before the first run): asking is the right answer.
- In brackets: without ten hand-written inputs that state more than their request (an age
  the coordinated salary does not need, a year the minimum holidays do not depend on). A
  correct extraction leaves them out, and the skill gives the expected value without them.
- The 5 shifted dates still accepted are four VAT dates inside a year the request names
  (the date only picks the VAT rate of that year) and one shift that landed on the other
  date of the request.
- The invented number still accepted (v2-emp-23, 7 working days a week) is older than these
  fixes.

These counts say the checks are less strict where they should be and not looser where
they must not be. They do not say how often a model now asks instead of guessing: that
needs a live run on a new held-out set.

## Round 2: routing, scope and data cache

Still offline, still on tasks that are no longer blind. Measured on every committed request
that names a reference skill: the 332 v2 value tasks, plus 321 requests of the older task
sets and of the end-to-end cases (`tests/test_shortlist.py`).

1. **The model picks among 5 skills, not 12.** The shortlist used to count shared words, so
   skills with long descriptions and many translations came first ("CHF" alone pulled up the
   exchange-rate skill). It now weighs each word by how few skills have it, counts the words
   of a skill's name, title and keywords double, reads German compounds ("Jahresteuerung"
   holds "Teuerung") and ignores currency words. Keywords were added to five skills
   (sums and shares, "Durchschnitt", "tredicesima", "LIK", present value and short
   compound-interest requests).
2. **Subjects no skill covers are declined by Python**, before any model call: income,
   wealth and property taxes (withholding tax included), customs, share prices, weather,
   unemployment benefits, minimum wages (`routing.OUT_OF_SCOPE`). A model offered the
   closest skill tends to answer with it (v2-abs-11, a silent error).
3. **`PERITUS_MCP_MODE=cache`** answers from a recording when there is one and records
   what is missing, so a rerun no longer waits on BFS STAT-TAB for data it already has
   (v2-data-19 failed on a 25 s timeout).

| Check | Before | After |
|---|---|---|
| Reference skill not shortlisted, v2 (332), 12 candidates | 5 | 0 |
| Reference skill not shortlisted, v2 (332), 5 candidates | 18 | 0 |
| Reference skill not shortlisted, v2 (332), 3 candidates | 30 | 0 |
| Reference skill not shortlisted, other requests (321), 12 candidates | 2 | 0 |
| Reference skill not shortlisted, other requests (321), 5 candidates | 12 | 0 |
| Decline tasks declined by Python, all sets | 0 / 50 | 9 / 50 |
| Requests with an answer declined by Python, all sets | 0 | 0 |

Notes:

- The keywords were chosen after looking at the misses, on the v2 set and on the older
  sets, so these counts are not independent. What they show is that the shortlist is no
  longer the bottleneck: a skill the model never sees cannot be chosen, and before, 7 of
  653 requests (12 candidates) were lost that way whatever the model did.
- Fewer candidates should make Apertus's choice easier and its prompt shorter; whether it
  does is a live question for the next held-out run.
- The other 41 decline tasks are mostly forecasts, missing data and advice (cheapest health
  insurer, unfair dismissal). They are left to the model and
  to the existing checks (a year the request names and the data lacks makes the tool fail,
  a year left out leaves a number unused).
- The cross-check of units and periods (monthly or yearly LAMal premium and salary) was
  already done by the lexicons and the guided re-extraction of round 1; nothing was added.
