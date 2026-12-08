# Benchmark run 20261208T084907Z-ddf72e

- Peritus 0.1.0.dev0, 16 tasks (sha256 9139cf23ff59), data mode live
- Started 2026-12-08T08:49:07.310798+00:00, finished 2026-12-08T08:58:33.968446+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | bare | 4/16 | 25% | n/a | 0.0079 CHF | 2064 ms |
| apertus | peritus | 15/16 | 94% | 12/12 | 0.0411 CHF | 3927 ms |
| claude | bare | 12/16 | 75% | n/a | 0.1211 CHF | 3724 ms |
| claude | peritus | 16/16 | 100% | 12/12 | 0.2976 CHF | 3434 ms |

## By category

| Config | Mode | abstain | payroll | qr-bill | vat | workdays |
|---|---|---|---|---|---|---|
| apertus | bare | 4/4 | 0/4 | 0/2 | 0/4 | 0/2 |
| apertus | peritus | 4/4 | 3/4 | 2/2 | 4/4 | 2/2 |
| claude | bare | 4/4 | 0/4 | 2/2 | 4/4 | 2/2 |
| claude | peritus | 4/4 | 4/4 | 2/2 | 4/4 | 2/2 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
- **claude**: MODEL_PROVIDER=anthropic, MODEL_ID=claude-opus-5-5, MODEL_EFFORT=medium, MODEL_PRICE_INPUT_PER_MTOK=4, MODEL_PRICE_OUTPUT_PER_MTOK=20, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
