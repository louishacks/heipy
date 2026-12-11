# Model providers

Heipy talks to models through `ModelAdapter`. Workflows only ask for plain text or for
structured output; they never rely on native function calling.

| `MODEL_PROVIDER` | Adapter | Notes |
|---|---|---|
| `none` (default) | — | deterministic steps only; `llm` steps are skipped |
| `mock` | `MockAdapter` | scripted replies, for tests |
| `infomaniak` | `OpenAICompatAdapter` | Infomaniak AI Services (Apertus) |
| `openai-compatible` | `OpenAICompatAdapter` | Public AI, Hugging Face router, local vLLM |
| `anthropic` | `AnthropicAdapter` | Claude, official SDK (`uv sync --extra anthropic`); benchmark reference |

Configuration lives in environment variables or a local `.env` file (see
[`.env.example`](../.env.example)). Real environment variables take precedence over `.env`.

## Infomaniak

```
MODEL_PROVIDER=infomaniak
MODEL_BASE_URL=https://api.infomaniak.com/2/ai/<PRODUCT_ID>/openai/v1
MODEL_API_KEY=<token with the AI Tools scope>
MODEL_ID=swiss-ai/Apertus-v1.5-70B
MODEL_PRICE_INPUT_PER_MTOK=0.70
MODEL_PRICE_OUTPUT_PER_MTOK=2.50
MODEL_BUDGET=5
```

The base URL, model id and prices come from the Phase 0 [ecosystem review](ecosystem-review.md),
which could not read Infomaniak's documentation directly. `heipy probe` checks them
against the live API.

## Anthropic (Claude)

See [`.env.claude.example`](../.env.claude.example). The adapter uses the official
`anthropic` SDK. Structured output uses the API's native JSON-schema format; keywords the
API does not accept (min/max, lengths, patterns) are removed from the schema sent, and the
reply is still validated locally against the full schema. If the native format is refused,
the adapter falls back to the prompt-based method. No temperature is sent (current Claude
models do not accept it); `MODEL_EFFORT` sets the effort (default `medium`). A refusal is
an error; there is no silent fallback to another model.

## Measure before configuring: `heipy probe`

```bash
uv run heipy probe --out probe-report.json
```

The probe makes five small requests (a few hundred tokens in total):

1. `GET /models`: is `MODEL_ID` served?
2. plain chat;
3. native `response_format: json_schema`: accepted, and is the reply valid?
4. native tool calling (for information only);
5. prompt-based JSON with validation and repairs (the runtime's default path).

A reply that is almost JSON (trailing comma, single quotes, missing closing bracket) is
repaired locally with `json-repair` before asking the model again, which saves a paid round.
The repair is used only when the reply ended normally (not cut by the token limit) and only
if every number of the reply comes out unchanged; the result is then validated against the
schema as usual. Each local repair logs a `model.json_repaired` event (no content).

Set `MODEL_STRUCTURED_OUTPUT=json_schema` only if check 3 succeeds. Otherwise keep
`prompt`. In `json_schema` mode, the schema sent to the provider drops OpenAPI-only keywords
(`discriminator`); if the provider rejects the schema (HTTP 400/422) or the reply does not
validate, the adapter falls back to the prompt-based method.

## Automatic routing

`runtime.run(query)` (CLI: `heipy ask "..."`) needs a model:

1. If there are more than 12 skills, keep the 12 whose name and description share the most
   words with the request (no embeddings). The limit was 8 until the ninth skill: word
   overlap then dropped `financial-calculator` for "If I save 200 CHF per month...".
2. The model names one skill, or `none`, as plain text; the reply must match a listed
   name exactly (case-insensitive). Only if it does not is a structured reply (enum)
   requested. `none` returns status `no_match`; nothing runs.
3. The model fills the skill's input JSON Schema (structured output, validated).
4. Grounding check, deterministic: every number in the extracted inputs must appear in the
   request (a percentage may become a decimal; "monthly", "quarterly", "daily"… imply
   12, 4, 365…; schema defaults are allowed). Otherwise status `needs_clarification`,
   with the missing fields named, and nothing runs. "2020-2024" is read as a range.
5. Use check, deterministic: every number the user wrote must be used by some input
   (numbers attached to a letter, such as "n-1" or "Q4", are ignored). If one is left
   out, usually a sign of the wrong operation, extraction runs once more and is told
   which numbers it ignored; if one is still unused, status `needs_clarification`.

Routing steps (`route_select`, `route_extract`, `route_ground`, `route_extract_unused`) appear in the trace with
their tokens and duration. Prefer `run_skill` when the caller already knows the skill.

## Budget

With `MODEL_BUDGET` and/or `MODEL_BUDGET_DAILY` set (and prices configured), every paid
call is appended to `MODEL_USAGE_LEDGER` (default `.heipy/usage.jsonl`, created with mode
0600). Before each call the spending in the ledger is compared with both caps, and calls are
refused once one is reached: `MODEL_BUDGET` covers the whole ledger, `MODEL_BUDGET_DAILY`
the current UTC day. The check happens before a call, so the last call can exceed a cap by
its own cost. Totals are kept in memory and only new ledger lines are read at each check;
the API's worker processes append to the same file, so the caps hold across workers. Delete
or rename the ledger to start a new budget.

## Errors

HTTP 408/409/425/429/5xx, timeouts and network errors are retryable (workflow `retries`);
other HTTP errors are not. The API key is masked in errors and traces.

## Measured results

### Infomaniak, `swiss-ai/Apertus-v1.5-70B` — probe of 2026-12-07

One run of `heipy probe` (n = 1, so latencies are indicative only):

| Check | Result |
|---|---|
| `GET /models` | 10 models served; `swiss-ai/Apertus-v1.5-70B` listed (no Apertus 8B) |
| Plain chat | OK, 185 ms |
| Native `json_schema` | accepted, reply valid against the schema, 452 ms |
| Native tool calling | accepted, correct call `add(a=2, b=3)`, 576 ms |
| Prompt-based JSON | valid on the first attempt |
| Cost of the whole probe | 415 input + 83 output tokens, CHF 0.000498 |

Other models listed on that product: `Qwen/Qwen3.5-397B-A17B-FP8`, `Qwen/Qwen3.8-27B-FP8`,
`google/gemma-4-31B-it`, `mistralai/Ministral-3-14B-Instruct-2512`,
`mistralai/Mistral-Small-4-119B-2603`, `moonshotai/Kimi-K2.6`, plus embedding models.

Consequences: `MODEL_STRUCTURED_OUTPUT=json_schema` is recommended for Apertus on
Infomaniak. The base URL scheme `https://api.infomaniak.com/2/ai/<PRODUCT_ID>/openai/v1`
is confirmed. Prices are still the ones from the ecosystem review, not read from an
invoice.

### First live routing run — 2026-12-07 (before the fixes in the next commit)

`MODEL_STRUCTURED_OUTPUT=json_schema`, Apertus v1.5 70B on Infomaniak, one explanation run
and nine routed requests, each run once (n = 1, indicative only). Total cost CHF 0.0331.

| # | Request (short) | Expected | Status | Correct? |
|---|---|---|---|---|
| 1 | CHF 10'000, 20 y, 5 % | 26'532.98 | success, 26'532.98 | yes |
| 2 | FR: 10 000 fr., 3 %, 15 y, monthly | 15'674.32 | success, 15'674.32 | yes (explanation in English) |
| 3 | save 200/month, 10 y, 4 % | 29'449.96 | needs_clarification | **no**: implied initial amount 0 refused |
| 4 | PV of 50'000 in 8 y at 6 % | 31'370.62 | success, 31'370.62 | yes |
| 5 | 1000 CHF, 10 y, 2 % inflation | 820.35 | success, 820.35 | yes |
| 6 | population 8.0 M → 9.0 M in 13 y | 0.91 %/y | success, 0.0091014017 | yes (awkward wording) |
| 7 | CHF 10'000 at 5 %, no duration | clarification | needs_clarification (model had invented `years: 1`, grounding caught it) | yes |
| 8 | weather in Bern | no_match | no_match | yes |
| 9 | capital of Switzerland | no_match | no_match | yes |

Observations: 8/9 routed correctly; every computed figure was exact. Skill selection never
passed on its first structured attempt (2–3 attempts, up to 5.7 s); extraction always did
(~4,250 input tokens). Routed runs took 4.3–9.8 s and CHF 0.004–0.005 each; an explanation
alone took 2.4 s and ~1,200 tokens.

Fixes made after this run: future value starts from 0 by default; the explanation sees
the user's request and answers in its language; results carry a deterministic `display`
string; the selection schema no longer has a `maxLength` constraint, and rejected attempts
are now recorded in the trace (`rejected_attempts`) so the cause can be seen; schemas in
prompts are compacted.

### Second and third live runs — 2026-12-07

Second run (requests 1, 2, 3, 6, 8 after the fixes): all five correct. The savings plan
now succeeds (CHF 29'449.96), the French request gets a French explanation, and the
growth rate is shown as 0.91 % and described as population growth. Cost CHF 0.0170.

Skill selection still needed two attempts every time. The third run recorded why: in
`json_schema` mode the first reply was a short, complete non-JSON reply (finish_reason
`stop`, 20 characters for `financial-calculator`, 4 for `none`), i.e. the bare skill
name. Selection now asks for the plain name first and matches it exactly against the
candidates (one call instead of two). Extraction kept succeeding on the first attempt
(~3,600 input tokens after compacting the schema, down from ~4,250).

Fourth run (requests 1, 2, 8 after the change): selection succeeded on the first call
every time, in ~450 ms with 2–6 output tokens (previously 2–3.5 s and two calls).
A routed run without explanation took 1.7 s and CHF 0.0028; with a French explanation
3.4 s and CHF 0.0039; a no-match 1.1 s and CHF 0.0001.

Total spent on live tests so far (probe + four runs): CHF 0.061.

### Known limits (Phase 3)

- Every measurement above is a single run on one provider; latencies are indicative.
- Extraction sends the whole input schema (~3,600 input tokens per routed request);
  most of the cost of a routed request is this step.
- Grounding is strict by design: a value implied but not written (other than schema
  defaults and stated frequencies) leads to a clarification question.
- Explanations follow the language of a routed request; explicit `run_skill` calls are
  explained in English.
- Apertus 8B is not served by Infomaniak and has not been tested.
