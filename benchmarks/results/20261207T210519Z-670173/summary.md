# Benchmark run 20261207T210519Z-670173

- Peritus 0.1.0.dev0, 32 tasks (sha256 f98ee77e48d7), data mode live
- Started 2026-12-07T21:05:19.350578+00:00, finished 2026-12-07T21:14:17.461735+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | bare | 5/32 | 16% | n/a | 0.0168 CHF | 1821 ms |
| apertus | explained | 21/32 | 66% | 28/28 | 0.1599 CHF | 4800 ms |

## Number check of explanations

| Config | Answers kept | Rewritten once | Dropped | No answer (any cause) |
|---|---|---|---|---|
| apertus | 31 | 2 | 0 | 0 |

## By category

| Config | Mode | abstain | calculator | finance | payroll | qrbill | statistics | vat |
|---|---|---|---|---|---|---|---|---|
| apertus | bare | 3/4 | 0/2 | 0/8 | 0/5 | 0/3 | 0/3 | 2/7 |
| apertus | explained | 4/4 | 1/2 | 4/8 | 4/5 | 3/3 | 3/3 | 2/7 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
