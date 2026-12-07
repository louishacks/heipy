# Model providers

Peritus talks to models through `ModelAdapter`. Workflows only ask for plain text or for
structured output; they never rely on native function calling.

| `MODEL_PROVIDER` | Adapter | Notes |
|---|---|---|
| `none` (default) | — | deterministic steps only; `llm` steps are skipped |
| `mock` | `MockAdapter` | scripted replies, for tests |
| `infomaniak` | `OpenAICompatAdapter` | Infomaniak AI Services (Apertus) |
| `openai-compatible` | `OpenAICompatAdapter` | Public AI, Hugging Face router, local vLLM, frontier APIs |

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
which could not read Infomaniak's documentation directly. `peritus probe` checks them
against the live API.

## Measure before configuring: `peritus probe`

```bash
uv run peritus probe --out probe-report.json
```

The probe makes five small requests (a few hundred tokens in total):

1. `GET /models`: is `MODEL_ID` served?
2. plain chat;
3. native `response_format: json_schema`: accepted, and is the reply valid?
4. native tool calling (for information only);
5. prompt-based JSON with validation and repairs (the runtime's default path).

Set `MODEL_STRUCTURED_OUTPUT=json_schema` only if check 3 succeeds. Otherwise keep
`prompt`. In `json_schema` mode, the schema sent to the provider drops OpenAPI-only keywords
(`discriminator`); if the provider rejects the schema (HTTP 400/422) or the reply does not
validate, the adapter falls back to the prompt-based method.

## Automatic routing

`runtime.run(query)` (CLI: `peritus ask "..."`) needs a model:

1. If there are more than 8 skills, keep the 8 whose name and description share the most
   words with the request (no embeddings).
2. The model picks one skill name from an enum, or `none`. `none` returns status
   `no_match`; nothing runs.
3. The model fills the skill's input JSON Schema (structured output, validated).
4. Grounding check, deterministic: every number in the extracted inputs must appear in the
   request (a percentage may become a decimal; "monthly", "quarterly", "daily"… imply
   12, 4, 365…; schema defaults are allowed). Otherwise status `needs_clarification`,
   with the missing fields named, and nothing runs.

Routing steps (`route_select`, `route_extract`, `route_ground`) appear in the trace with
their tokens and duration. Prefer `run_skill` when the caller already knows the skill.

## Budget

With `MODEL_BUDGET` set (and prices configured), every paid call is appended to
`MODEL_USAGE_LEDGER` (default `.peritus/usage.jsonl`). Before each call the ledger total is
compared with the budget, and calls are refused once it is reached. The check happens
before a call, so the last call can exceed the cap by its own cost. Delete or rename the
ledger to start a new budget.

## Errors

HTTP 408/409/425/429/5xx, timeouts and network errors are retryable (workflow `retries`);
other HTTP errors are not. The API key is masked in errors and traces.

## Measured results

### Infomaniak, `swiss-ai/Apertus-v1.5-70B` — probe of 2026-12-07

One run of `peritus probe` (n = 1, so latencies are indicative only):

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
