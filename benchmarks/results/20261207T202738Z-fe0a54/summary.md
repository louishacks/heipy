# Benchmark run 20261207T202738Z-fe0a54

- Peritus 0.1.0.dev0, 19 tasks (sha256 87ad521cda70), data mode live
- Started 2026-12-07T20:27:38.146181+00:00, finished 2026-12-07T20:31:14.634724+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | explained | 14/19 | 74% | 17/17 | 0.1060 CHF | 6181 ms |

## Number check of explanations

| Config | Answers kept | Rewritten once | Dropped | No answer (any cause) |
|---|---|---|---|---|
| apertus | 18 | 4 | 0 | 0 |

## By category

| Config | Mode | abstain | payroll | qrbill | vat |
|---|---|---|---|---|---|
| apertus | explained | 2/2 | 6/6 | 1/3 | 5/8 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
