# Benchmark run 20261207T194521Z-89b438

- Peritus 0.1.0.dev0, 19 tasks (sha256 87ad521cda70), data mode live
- Started 2026-12-07T19:45:21.638068+00:00, finished 2026-12-07T19:49:57.787612+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | bare | 3/19 | 16% | n/a | 0.0099 CHF | 1693 ms |
| apertus | peritus | 12/19 | 63% | 17/17 | 0.0629 CHF | 2848 ms |
| claude | bare | 19/19 | 100% | n/a | 0.1612 CHF | 4074 ms |
| claude | peritus | 16/19 | 84% | 17/17 | 0.5006 CHF | 4079 ms |

## By category

| Config | Mode | abstain | payroll | qrbill | vat |
|---|---|---|---|---|---|
| apertus | bare | 2/2 | 0/6 | 0/3 | 1/8 |
| apertus | peritus | 2/2 | 6/6 | 0/3 | 4/8 |
| claude | bare | 2/2 | 6/6 | 3/3 | 8/8 |
| claude | peritus | 2/2 | 6/6 | 0/3 | 8/8 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
- **claude**: MODEL_PROVIDER=anthropic, MODEL_ID=claude-opus-5-5, MODEL_EFFORT=medium, MODEL_PRICE_INPUT_PER_MTOK=4, MODEL_PRICE_OUTPUT_PER_MTOK=20, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
