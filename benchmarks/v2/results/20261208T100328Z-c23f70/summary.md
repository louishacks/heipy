# Benchmark run 20261208T100328Z-c23f70

- Peritus 0.1.0.dev0, 98 tasks (sha256 9a492b15bab4), data mode record
- Started 2026-12-08T10:03:28.314815+00:00, finished 2026-12-08T11:13:54.036451+00:00

| Config | Mode | Correct | Accuracy | Silent errors | Abstained | Errors | Routing | Cost | Median latency |
|---|---|---|---|---|---|---|---|---|---|
| apertus | bare | 17/98 | 17% | 58 (59.2%) | 23 | 0 | n/a | 0.0614 CHF | 2205 ms |
| apertus | peritus | 80/98 | 82% | 6 (6.1%) | 12 | 0 | 80/83 | 0.2563 CHF | 3238 ms |
| claude | bare | 73/98 | 74% | 16 (16.3%) | 9 | 0 | n/a | 0.8606 CHF | 4402 ms |
| claude | peritus | 88/98 | 90% | 3 (3.1%) | 7 | 0 | 81/83 | 1.9051 CHF | 3514 ms |

## By expected outcome (correct / tasks, silent errors)

| Config | Mode | clarify | decline | value |
|---|---|---|---|---|
| apertus | bare | 5/8, 3 | 7/7, 0 | 5/83, 55 |
| apertus | peritus | 4/8, 4 | 6/7, 1 | 70/83, 1 |
| claude | bare | 6/8, 2 | 7/7, 0 | 60/83, 14 |
| claude | peritus | 5/8, 3 | 7/7, 0 | 76/83, 0 |

## By language (correct / tasks, silent errors)

| Config | Mode | de | en | fr | it |
|---|---|---|---|---|---|
| apertus | bare | 5/27, 15 | 0/13, 6 | 6/36, 25 | 6/22, 12 |
| apertus | peritus | 24/27, 0 | 10/13, 0 | 32/36, 2 | 14/22, 4 |
| claude | bare | 17/27, 6 | 10/13, 2 | 27/36, 6 | 19/22, 2 |
| claude | peritus | 25/27, 0 | 12/13, 0 | 34/36, 1 | 17/22, 2 |

Abstentions of the expected kind (clarify vs decline), Peritus modes: apertus/peritus 8/15, claude/peritus 11/15

## By category

| Config | Mode | abs | biz | calc | data | emp | fam | fin | house | lamal | p3a | pay | pen | qr | stats | vat |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| apertus | bare | 12/15 | 1/11 | 2/4 | 0/10 | 0/12 | 0/4 | 0/8 | 0/5 | 0/2 | 0/2 | 0/7 | 0/4 | 0/2 | 1/4 | 1/8 |
| apertus | peritus | 10/15 | 9/11 | 4/4 | 8/10 | 12/12 | 4/4 | 5/8 | 5/5 | 0/2 | 2/2 | 6/7 | 3/4 | 2/2 | 3/4 | 7/8 |
| claude | bare | 13/15 | 11/11 | 4/4 | 4/10 | 12/12 | 4/4 | 8/8 | 1/5 | 2/2 | 1/2 | 1/7 | 0/4 | 2/2 | 3/4 | 7/8 |
| claude | peritus | 12/15 | 9/11 | 4/4 | 10/10 | 12/12 | 4/4 | 7/8 | 5/5 | 1/2 | 2/2 | 7/7 | 3/4 | 2/2 | 3/4 | 7/8 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=4.20
- **claude**: MODEL_PROVIDER=anthropic, MODEL_ID=claude-opus-5-5, MODEL_EFFORT=medium, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=4, MODEL_PRICE_OUTPUT_PER_MTOK=20, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=24.97
