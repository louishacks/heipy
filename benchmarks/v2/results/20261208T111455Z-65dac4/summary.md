# Benchmark run 20261208T111455Z-65dac4

- Peritus 0.1.0.dev0, 293 tasks (sha256 dfc8c7784340), data mode record
- Started 2026-12-08T11:14:55.423290+00:00, finished 2026-12-08T14:28:41.194118+00:00

| Config | Mode | Correct | Accuracy | Silent errors | Abstained | Errors | Routing | Cost | Median latency | p90 latency |
|---|---|---|---|---|---|---|---|---|---|---|
| apertus | bare | 49/293 | 17% | 183 (62.5%) | 61 | 0 | n/a | 0.1819 CHF | 2382 ms | 5221 ms |
| apertus | peritus | 230/293 | 78% | 26 (8.9%) | 37 | 0 | 234/249 | 0.8465 CHF | 4204 ms | 10666 ms |
| claude | bare | 233/293 | 80% | 45 (15.4%) | 15 | 0 | n/a | 2.6162 CHF | 4484 ms | 7215 ms |
| claude | peritus | 255/293 | 87% | 11 (3.8%) | 27 | 0 | 245/249 | 6.1531 CHF | 3228 ms | 9113 ms |

## Tokens and cost per correct answer

| Config | Mode | Input tokens | Output tokens | Tokens / correct | Cost / correct |
|---|---|---|---|---|---|
| apertus | bare | 151308 | 30407 | 3708 | 0.0037 CHF |
| apertus | peritus | 1072603 | 38290 | 4830 | 0.0037 CHF |
| claude | bare | 158043 | 99203 | 1104 | 0.0112 CHF |
| claude | peritus | 1312799 | 45095 | 5325 | 0.0241 CHF |

## By expected outcome (correct / tasks, silent errors)

| Config | Mode | clarify | decline | value |
|---|---|---|---|---|
| apertus | bare | 18/23, 5 | 19/21, 2 | 12/249, 176 |
| apertus | peritus | 12/23, 11 | 18/21, 3 | 200/249, 12 |
| claude | bare | 16/23, 7 | 15/21, 6 | 202/249, 32 |
| claude | peritus | 13/23, 10 | 21/21, 0 | 221/249, 1 |

## By language (correct / tasks, silent errors)

| Config | Mode | de | en | fr | it |
|---|---|---|---|---|---|
| apertus | bare | 14/87, 60 | 16/67, 35 | 12/81, 51 | 7/58, 37 |
| apertus | peritus | 68/87, 10 | 55/67, 5 | 69/81, 4 | 38/58, 7 |
| claude | bare | 70/87, 15 | 51/67, 11 | 68/81, 9 | 44/58, 10 |
| claude | peritus | 78/87, 4 | 58/67, 4 | 73/81, 2 | 46/58, 1 |

Abstentions of the expected kind (clarify vs decline), Peritus modes: apertus/peritus 22/44, claude/peritus 28/44

## By category

| Config | Mode | abs | biz | calc | data | emp | fam | fin | house | lamal | p3a | pay | pen | qr | stats | vat |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| apertus | bare | 37/44 | 2/33 | 2/10 | 1/31 | 2/38 | 0/10 | 1/22 | 0/16 | 0/8 | 0/8 | 0/21 | 0/10 | 0/8 | 1/10 | 3/24 |
| apertus | peritus | 30/44 | 26/33 | 7/10 | 27/31 | 37/38 | 10/10 | 13/22 | 12/16 | 1/8 | 8/8 | 15/21 | 8/10 | 8/8 | 9/10 | 19/24 |
| claude | bare | 31/44 | 32/33 | 10/10 | 17/31 | 38/38 | 5/10 | 22/22 | 8/16 | 8/8 | 5/8 | 18/21 | 1/10 | 8/8 | 8/10 | 22/24 |
| claude | peritus | 34/44 | 26/33 | 8/10 | 27/31 | 38/38 | 9/10 | 21/22 | 12/16 | 7/8 | 8/8 | 18/21 | 8/10 | 8/8 | 9/10 | 22/24 |

## Parameters

- **apertus**: MODEL_PROVIDER=infomaniak, MODEL_ID=swiss-ai/Apertus-v1.5-70B, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=0.70, MODEL_PRICE_OUTPUT_PER_MTOK=2.50, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=4.20
- **claude**: MODEL_PROVIDER=anthropic, MODEL_ID=claude-opus-5-5, MODEL_EFFORT=medium, MODEL_STRUCTURED_OUTPUT=json_schema, MODEL_PRICE_INPUT_PER_MTOK=4, MODEL_PRICE_OUTPUT_PER_MTOK=20, MODEL_PRICE_CURRENCY=CHF, MODEL_BUDGET=24.97
