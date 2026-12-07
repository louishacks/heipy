# Benchmark run 20261207T195151Z-c8ac01

- Peritus 0.1.0.dev0, 19 tasks (sha256 87ad521cda70), data mode replay
- Started 2026-12-07T19:51:51.306346+00:00, finished 2026-12-07T19:53:30.244877+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | explained | 11/19 | 58% | 17/17 | 0.0872 CHF | 4856 ms |

## Number check of explanations

| Config | Answers kept | Rewritten once | Dropped | No answer (any cause) |
|---|---|---|---|---|
| apertus | 15 | 1 | 1 | 1 |

## By category

| Config | Mode | abstain | payroll | qrbill | vat |
|---|---|---|---|---|---|
| apertus | explained | 2/2 | 6/6 | 0/3 | 3/8 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
