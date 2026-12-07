# Benchmark run 20261207T212725Z-4a42c2

- Peritus 0.1.0.dev0, 31 tasks (sha256 344c6e184104), data mode live
- Started 2026-12-07T21:27:25.726269+00:00, finished 2026-12-07T21:37:17.369152+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | bare | 4/31 | 13% | n/a | 0.0171 CHF | 2031 ms |
| apertus | explained | 28/31 | 90% | 28/28 | 0.1639 CHF | 6190 ms |

## Number check of explanations

| Config | Answers kept | Rewritten once | Dropped | No answer (any cause) |
|---|---|---|---|---|
| apertus | 29 | 1 | 0 | 0 |

## By category

| Config | Mode | abstain | calculator | finance | payroll | qrbill | statistics | vat |
|---|---|---|---|---|---|---|---|---|
| apertus | bare | 3/3 | 0/2 | 0/8 | 0/5 | 0/3 | 0/3 | 1/7 |
| apertus | explained | 3/3 | 0/2 | 8/8 | 5/5 | 3/3 | 3/3 | 6/7 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
