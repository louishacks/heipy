# Benchmark run 20261207T152910Z-54bb3d

- Peritus 0.1.0.dev0, 36 tasks (sha256 5b20a35c600c), data mode record
- Started 2026-12-07T15:29:10.030673+00:00, finished 2026-12-07T15:45:08.204791+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | bare | 6/36 | 17% | n/a | 0.0110 CHF | 1130 ms |
| apertus | peritus | 33/36 | 92% | 32/32 | 0.0555 CHF | 2950 ms |
| claude | bare | 32/36 | 89% | n/a | 0.2475 CHF | 3545 ms |
| claude | peritus | 36/36 | 100% | 32/32 | 0.4526 CHF | 3898 ms |

## By category

| Config | Mode | abstain | demographics | exchange_rates | finance | gdp | inflation | statistics | unemployment |
|---|---|---|---|---|---|---|---|---|---|
| apertus | bare | 4/4 | 0/6 | 0/3 | 1/8 | 0/2 | 0/4 | 1/6 | 0/3 |
| apertus | peritus | 4/4 | 6/6 | 3/3 | 5/8 | 2/2 | 4/4 | 6/6 | 3/3 |
| claude | bare | 4/4 | 4/6 | 3/3 | 8/8 | 0/2 | 4/4 | 6/6 | 3/3 |
| claude | peritus | 4/4 | 6/6 | 3/3 | 8/8 | 2/2 | 4/4 | 6/6 | 3/3 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=prompt, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
- **claude**: MODEL_PROVIDER=anthropic, MODEL_ID=claude-opus-5-5, MODEL_EFFORT=medium, MODEL_PRICE_INPUT_PER_MTOK=4, MODEL_PRICE_OUTPUT_PER_MTOK=20, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
