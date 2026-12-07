# Benchmark run 20261207T140950Z-6efced

- Peritus 0.1.0.dev0, 36 tasks (sha256 2fc8d12970dc), data mode record
- Started 2026-12-07T14:09:50.916674+00:00, finished 2026-12-07T14:23:06.334573+00:00

| Config | Mode | Correct | Accuracy | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|
| apertus | bare | 6/36 | 17% | n/a | 0.0114 CHF | 1229 ms |
| apertus | peritus | 30/36 | 83% | 32/32 | 0.0527 CHF | 2327 ms |
| claude | bare | 32/36 | 89% | n/a | 0.2647 CHF | 4034 ms |
| claude | peritus | 33/36 | 92% | 32/32 | 0.4534 CHF | 3453 ms |

## By category

| Config | Mode | abstain | demographics | exchange_rates | finance | gdp | inflation | statistics | unemployment |
|---|---|---|---|---|---|---|---|---|---|
| apertus | bare | 4/4 | 0/6 | 0/3 | 1/8 | 0/2 | 0/4 | 1/6 | 0/3 |
| apertus | peritus | 4/4 | 4/6 | 3/3 | 5/8 | 2/2 | 3/4 | 6/6 | 3/3 |
| claude | bare | 4/4 | 4/6 | 3/3 | 8/8 | 0/2 | 4/4 | 6/6 | 3/3 |
| claude | peritus | 3/4 | 5/6 | 3/3 | 8/8 | 2/2 | 3/4 | 6/6 | 3/3 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=prompt, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
- **claude**: MODEL_PROVIDER=anthropic, MODEL_ID=claude-opus-5-5, MODEL_EFFORT=medium, MODEL_PRICE_INPUT_PER_MTOK=4, MODEL_PRICE_OUTPUT_PER_MTOK=20, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=5
