# Benchmark run 20261207T202124Z-b82efd

- Peritus 0.1.0.dev0, 36 tasks (sha256 5b20a35c600c), data mode replay
- Started 2026-12-07T20:21:24.711980+00:00, finished 2026-12-07T20:27:00.980158+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | explained | 33/36 | 92% | 32/32 | 0.1103 CHF | 4420 ms |

## Number check of explanations

| Config | Answers kept | Rewritten once | Dropped | No answer (any cause) |
|---|---|---|---|---|
| apertus | 32 | 10 | 3 | 3 |

## By category

| Config | Mode | abstain | demographics | exchange_rates | finance | gdp | inflation | statistics | unemployment |
|---|---|---|---|---|---|---|---|---|---|
| apertus | explained | 4/4 | 6/6 | 3/3 | 5/8 | 2/2 | 4/4 | 6/6 | 3/3 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
