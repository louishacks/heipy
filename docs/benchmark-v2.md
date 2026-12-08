# Benchmark v2: protocol

Benchmark v2 asks the project's research question on a set that was written before any
result and that no Peritus change was tuned on: does Peritus make a model more accurate on
Swiss professional tasks, and does it stop the model from giving wrong numbers with
confidence? The earlier sets ([benchmarks.md](benchmarks.md)) are small and were used to
fix Peritus, so they can no longer show that.

This page was written and committed together with the frozen tasks, before the first run.

## Tasks

- **391 tasks**, frozen on 2026-12-08: 332 with a value, 31 where the right outcome is a
  request for clarification and 28 where it is a refusal.
- **28 skills** (all skills that answer a question asked in one sentence), in **French,
  German, Italian and English** (116 / 114 / 80 / 81), with Swiss number formats
  (`12'500.50`, `12 500,50`, `fr. 12.500`), written and numeric dates, and everyday wording.
- **Abstention tasks** (59): forecasts, questions no skill covers (cantonal tax, customs,
  prices of shares or flats, unemployment benefits), false premises (a VAT rate that was
  voted down), impossible or incomplete periods, missing essential inputs, ambiguous ones
  (Basel or Appenzell without the half-canton, "the dollar", a salary without its period)
  and malformed inputs (30 February, data of unequal length, contradictory dates).
- **Left out**, and said so: skills that work on an uploaded document (camt.053
  reconciliation, payment orders, CSV summaries), the law lookup (it returns text, not a
  value), leasing comparisons and legal forms (no single standard definition of the
  figure), and GDP.

## Expected values

Expected values never come from Peritus code:

- closed-form formulas (finance, statistics, break-even, car cost, cash flow);
- the legal texts, with each constant cited in the task: LTVA art. 25 and the 2024 net tax
  rates, LAVS art. 34 and the 2026/2027 minimum pension, LPP art. 7, 8, 16, OPP 3 art. 7,
  OAMal art. 93 and 103, CO art. 104, 329a, 335b, 335c, 727, LAPG art. 16e-16k, OBLF art. 13
  with the OFL reference-rate table, the ESTV depreciation leaflet, the cantonal public
  holiday laws and the SIX QR-bill guidelines;
- official data downloaded on 2026-12-08 straight from the producers, not through the MCP
  servers Peritus uses: BFS STAT-TAB `px-x-0102010000_101` (population), SNB data portal
  cubes `devkua` (exchange rates), `plkopr` (CPI) and `amarbma` (unemployment), and the
  OFAS table of family allowances 2026. Each download was checked by count and sum.

Every task carries `truth` (how the value was obtained) and `sources`.

**Check before freezing.** Each value task was run through its skill with hand-written
inputs and no model. 288 agreed, 100 could not be checked offline (abstentions and live
data). One task family was wrong and fixed before freezing: it used a net tax rate valid
only until 2023. Three tasks disagree and were kept: they ask about a hypothetical
reference rate, which the rent skill cannot take. They will count against Peritus; the
skill is not changed before the held-out run.

## Splits

| Split | Tasks | Where | Use |
|---|---|---|---|
| dev | 98 | [`benchmarks/v2/dev.jsonl`](../benchmarks/v2/dev.jsonl) | public: format, runner checks, examples |
| held-out | 293 | [`benchmarks/v2/heldout.jsonl`](../benchmarks/v2/heldout.jsonl) (kept outside Git until its first run, published after it under rule 4) | the measurement |

The split is stratified (a quarter of each skill and outcome type goes to dev).
[`benchmarks/v2/MANIFEST.json`](../benchmarks/v2/MANIFEST.json) holds the SHA-256 of both
splits, of the generator, of the check script and of each official data file, with the
counts per skill, language and outcome. Every run writes the hash of its task file to
`summary.json`, so anyone can see that the measured file is the frozen one.

Rules:

1. No Peritus change is made on the basis of dev tasks before the first held-out run.
2. Developers (people or AI sessions) do not open the held-out file. Runs on it publish
   `summary.json` and `summary.md` only; per-task rows stay with the owner.
3. The first run reports dev and held-out separately, whatever the result.
4. After its first run the held-out split and its generator are published. It is then no
   longer blind: a later claim needs a new held-out set.
5. Dev and held-out come from the same generator: their phrasings are related, their
   numbers, dates, cantons and languages differ. Tuning on dev therefore leaks into
   held-out; rule 1 is what keeps the first run clean.

## Metrics

Per configuration (model) and mode (`bare`, `peritus`):

- **Accuracy**: correct values, plus abstentions where none was expected.
- **Silent error rate** (the key metric): a wrong value, or any value on a task that
  expects none, divided by all tasks. A refusal or a question back is safe; a confident
  wrong figure is what harms a user.
- **Abstained**: no value where one was expected (safe but not useful).
- **Errors**: model or API failures, never counted as abstentions.
- **Abstention kind** (Peritus modes): whether a clarification task got a question back
  and a decline task a refusal.
- Breakdowns by skill, language and expected outcome.

Differences of a few tasks are noise: with 293 tasks, one task is 0.34 points, and a 95 %
interval on an accuracy near 90 % is about ±3.5 points.

## Bare mode

The model answers alone, as JSON. Its system prompt (published in every `summary.json`)
was extended for this set so that bare answers can be graded fairly: dates as `YYYYMMDD`,
shares in percent, rates per 100 units when the question says so, audit type as 1, 2 or 3,
and `null` when the question is ambiguous.

## Running

```
uv sync --extra swissdata --extra anthropic
# dev (public)
uv run peritus bench run --tasks benchmarks/v2/dev.jsonl --config apertus=.env --config claude=.env.claude --pause 5
# held-out (file outside the repository)
uv run peritus bench run --tasks <path>/heldout.jsonl --config apertus=.env --config claude=.env.claude --pause 5
```

Data tasks need live data (`PERITUS_MCP_MODE=record` or `live`); BFS STAT-TAB can take
about two minutes to answer. With `PERITUS_MCP_MODE=cache`, answers already recorded are read from
`recordings/` and only the missing ones are fetched (and saved), so a run started again after
a timeout does not wait for the same server twice.

## Cost estimate (to be approved before any paid run)

From the run of 2026-12-08 (24 tasks, both models, bare and Peritus: CHF 0.82, about
CHF 0.034 per task, almost all of it Claude):

| Part | Per task | 391 tasks |
|---|---|---|
| Apertus, bare + Peritus | about CHF 0.004 | about CHF 1.5 |
| Claude, bare | about CHF 0.008 | about CHF 3 |
| Claude with Peritus | about CHF 0.026 | about CHF 10 |
| **Total** | | **about CHF 15, up to CHF 20** |

The upper bound allows for longer questions and for clarification retries. A budget cap of
CHF 25 (`MODEL_BUDGET`) stops the run before anything above that. The earlier estimate for
the language set was four times too low because it ignored that the routing prompt grows
with every skill; this one starts from the measured cost per task with 35 skills. Running
time with `--pause 5`: about three to four hours.

## First run results (2026-12-08)

Both splits were run once, with both models, in bare mode and with Peritus, through
`peritus bench run` on the owner's machine (Apertus 70B on Infomaniak with
`MODEL_STRUCTURED_OUTPUT=json_schema`; Claude Opus 5.5, effort medium). The task file hashes in
both `summary.json` files match the manifest. No Peritus change was made between the freeze and
the held-out run. Total spend: about CHF 14 (Apertus CHF 1.5, Claude CHF 12.5), within the
estimate above.

### Held-out (293 tasks, run `20261208T111455Z-65dac4`)

| Model | Mode | Correct | Silent errors | Abstained | Cost |
|---|---|---|---|---|---|
| Apertus | bare | 49 (17 %) | 183 (62.5 %) | 61 | CHF 0.18 |
| Apertus | Peritus | 230 (78 %) | 26 (8.9 %) | 37 | CHF 0.85 |
| Claude | bare | 233 (80 %) | 45 (15.4 %) | 15 | CHF 2.62 |
| Claude | Peritus | 255 (87 %) | 11 (3.8 %) | 27 | CHF 6.15 |

By expected outcome, with Peritus:

| Expected | Tasks | Apertus correct / silent | Claude correct / silent |
|---|---|---|---|
| value | 249 | 200 / 12 | 221 / 1 |
| clarify | 23 | 12 / 11 | 13 / 10 |
| decline | 21 | 18 / 3 | 21 / 0 |

Routing picked the right skill on 234/249 value tasks for Apertus and 245/249 for Claude.
By language, with Peritus (correct / tasks): Apertus de 68/87, en 55/67, fr 69/81, it 38/58;
Claude de 78/87, en 58/67, fr 73/81, it 46/58.

### Dev (98 tasks, run `20261208T100328Z-c23f70`)

| Model | Mode | Correct | Silent errors |
|---|---|---|---|
| Apertus | bare | 17 % | 59.2 % |
| Apertus | Peritus | 82 % | 6.1 % |
| Claude | bare | 74 % | 16.3 % |
| Claude | Peritus | 90 % | 3.1 % |

### What the results say

- The main claim holds on unseen tasks: with Peritus, Apertus goes from 17 % to 78 % correct and
  its silent error rate from 62.5 % to 8.9 %. Claude goes from 80 % to 87 %, and its silent
  errors from 15.4 % to 3.8 %. On value tasks, Claude with Peritus made one silent error in 249.
- Dev and held-out agree within a few points, so the dev results were not a lucky draw.
- Negative results:
  - **Clarification traps are the weak spot.** With Peritus, about half of the questions that
    lack a needed fact still get an answer (11 of 23 for Apertus, 10 of 23 for Claude). Claude
    bare did better here (16 of 23 correct): the workflow fills a default or a guessed value
    where the bare model asks.
  - Claude bare beat Claude with Peritus in three categories: business calculations (32 vs 26),
    the calculator (10 vs 8) and health insurance (8 vs 7).
  - Italian is the weakest language for both models with Peritus (Apertus 66 %, Claude 79 %).
  - Peritus costs more with Claude (CHF 6.15 against 2.62), because of routing and checks.
- Causes found in the dev failures (fixes follow this publication, measured on a new set):
  the number check rejects Italian dot thousands, implied values ("quarterly" as 3), ordinals
  and a rate without a field; invented dates and cantons pass the check; "Bâle" is mapped to
  Basel-Stadt without asking; Apertus sometimes picks the wrong skill and then produces JSON
  that fails the schema.
- 13 BFS requests timed out during the run; they are logged as warnings.

Per-task rows stay with the owner; the summaries are in the owner's results folder. Under rule 4
the held-out split, its generator ([`make_v2.py`](../benchmarks/v2/make_v2.py)), its check script
([`check_truth.py`](../benchmarks/v2/check_truth.py)) and its data
([`data/`](../benchmarks/v2/data/)) are now public, so the set is no longer blind: the next claim
needs a new held-out set.
