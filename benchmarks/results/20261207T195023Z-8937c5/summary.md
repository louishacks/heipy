# Benchmark run 20261207T195023Z-8937c5

- Peritus 0.1.0.dev0, 36 tasks (sha256 5b20a35c600c), data mode replay
- Started 2026-12-07T19:50:23.354415+00:00, finished 2026-12-07T19:51:39.654515+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | explained | 19/36 | 53% | 22/32 | 0.0681 CHF | 2272 ms |

## Number check of explanations

| Config | Answers kept | Rewritten once | Dropped | No answer (any cause) |
|---|---|---|---|---|
| apertus | 35 | 0 | 0 | 1 |

## By category

| Config | Mode | abstain | demographics | exchange_rates | finance | gdp | inflation | statistics | unemployment |
|---|---|---|---|---|---|---|---|---|---|
| apertus | explained | 0/4 | 6/6 | 0/3 | 5/8 | 0/2 | 2/4 | 6/6 | 0/3 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
