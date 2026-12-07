# Writing a skill

This guide builds a small skill end to end: `unit-price`, which says which of several
offers is cheapest per unit. It follows the order that keeps a skill honest: data and rules
first, Python second, the model last. [skill-format.md](skill-format.md) is the reference
for every key used here; [architecture.md](architecture.md) explains how a run works.

The example ran as written against the runtime on 2026-12-07; it is not shipped as a skill.

## 1. Decide what the model does, and what it must not do

Write down, before any code:

- **What Python computes.** Here: price ÷ quantity for each offer, and the minimum.
- **What is retrieved, and from where.** Here: nothing. A skill that needs Swiss data goes
  through `DataGateway` (pinned MCP servers or an allow-listed official API) and ships
  recordings for its tests ([swiss-data.md](swiss-data.md)). A rate or threshold that the
  law sets goes in a dated `RuleTable` with its Fedlex source (`peritus.rules`).
- **What the model does.** Here: read the offers from a sentence, and explain the result.
  It never computes a figure.

If an existing tool already does the computation (see `peritus.tools.default_registry()`),
skip step 2 and only write the skill directory.

## 2. Write the tool, with its independent check

Tools live in the `peritus` package (skills never ship Python). Add a module under
`src/peritus/tools/`, here `shop.py`, and register it in `default_registry()` in
`src/peritus/tools/__init__.py`. Inputs and outputs are Pydantic models; their bounds are
the first line of defence, so set them.

```python
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field

from peritus.tools.registry import ToolRegistry
from peritus.verify import Tolerance, Verification, check, exact, verification


class Offer(BaseModel):
    label: str = Field(max_length=80)
    price: float = Field(gt=0)
    quantity: float = Field(gt=0)


class UnitPriceInput(BaseModel):
    offers: list[Offer] = Field(min_length=2, max_length=10)


class UnitPriceResult(BaseModel):
    cheapest: str
    unit_prices: list[float]


def unit_price(params: UnitPriceInput) -> UnitPriceResult:
    """Price per unit of each offer, rounded to 0.0001 CHF."""
    prices = [
        float(
            (Decimal(str(o.price)) / Decimal(str(o.quantity))).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_UP
            )
        )
        for o in params.offers
    ]
    best = min(range(len(prices)), key=prices.__getitem__)
    return UnitPriceResult(cheapest=params.offers[best].label, unit_prices=prices)


class VerifyInput(BaseModel):
    request: UnitPriceInput
    computed: UnitPriceResult


def verify(params: VerifyInput) -> Verification:
    """Recompute each unit price another way: exact fractions."""
    checks = [
        check(o.label, exact(o.price) / exact(o.quantity), p, Tolerance(absolute=0.00005))
        for o, p in zip(params.request.offers, params.computed.unit_prices, strict=True)
    ]
    return verification(checks, method="exact fractions")


def register(registry: ToolRegistry) -> None:
    registry.tool("shop.unit_price", description="Price per unit of each offer.")(unit_price)
    registry.tool("shop.verify", description="Recompute unit prices.", kind="validated")(verify)
```

Rules for tools:

- The check recomputes by a different route (fractions instead of decimals, a closed form
  instead of a loop). Calling the same function twice proves nothing.
- Raise `ToolError` for a request the tool cannot answer, with a message a person can act
  on. Set `retryable=True` only for transient failures (timeouts, HTTP 5xx).
- Declare units on ratio outputs (`Field(json_schema_extra=RATIO)` from `peritus.units`),
  so the model can only quote them as percentages.
- A tool that retrieves data sets `kind=ValueKind.RETRIEVED, network=True` and returns
  `sources: list[Source]`.
- Strict typing applies: `uv run mypy` must pass.

## 3. Write the skill directory

```
skills/unit-price/
├── SKILL.md
├── skill.yaml
├── schemas/input.json
├── schemas/output.json
└── prompts/explain.md
```

`SKILL.md` follows the Agent Skills spec. The `description` is what routing reads to
choose the skill: say what it does and when to use it, in plain words.

```markdown
---
name: unit-price
description: Compare offers by price per unit (per kg, per litre, per piece). Use when someone asks which of several packs or offers is cheaper per unit.
license: Apache-2.0
metadata:
  title: Unit Price
  version: "0.1.0"
  category: household
  level: workflow
---

# Unit Price

Python computes the price per unit of each offer and recomputes it independently. When you
explain the result, quote the figures exactly as given, name the cheapest offer, and answer
in the language of the request.
```

`schemas/input.json` is also the form of the skill library: titles, descriptions,
defaults and bounds become labels, help texts and limits (`peritus form unit-price`).

```json
{
  "type": "object",
  "properties": {
    "offers": {
      "type": "array", "minItems": 2, "maxItems": 10,
      "items": {
        "type": "object",
        "properties": {
          "label": {"type": "string", "maxLength": 80},
          "price": {"type": "number", "exclusiveMinimum": 0, "description": "Price in CHF"},
          "quantity": {"type": "number", "exclusiveMinimum": 0, "description": "Units in the pack"}
        },
        "required": ["label", "price", "quantity"],
        "additionalProperties": false
      }
    }
  },
  "required": ["offers"],
  "additionalProperties": false
}
```

`schemas/output.json` describes what the tool must return:

```json
{
  "type": "object",
  "properties": {
    "cheapest": {"type": "string"},
    "unit_prices": {"type": "array", "items": {"type": "number", "exclusiveMinimum": 0}}
  },
  "required": ["cheapest", "unit_prices"]
}
```

`skill.yaml` is the workflow: compute, validate the output, recompute, require agreement,
then (optionally) explain.

```yaml
inputs: schemas/input.json
outputs: schemas/output.json
languages: [en, fr, de, it]
permissions:
  network: false
  filesystem: false
tools:
  - shop.unit_price
  - shop.verify
result: compute
workflow:
  - id: compute
    tool: shop.unit_price
    input: "${inputs}"
    timeout_s: 5

  - id: check_output
    validate:
      schema: outputs
      data: "${compute.output}"

  - id: verify
    tool: shop.verify
    input:
      request: "${inputs}"
      computed: "${compute.output}"
    timeout_s: 5

  - id: check_consistency
    validate:
      schema: verified
      data: "${verify.output}"

  - id: explain
    llm:
      prompt: prompts/explain.md
      context: [inputs, compute]
      temperature: 0
      max_tokens: 200
    timeout_s: 60
    retries: 1
    optional: true
```

`prompts/explain.md`:

```markdown
Say which offer is cheapest per unit and by how much, using only the data below.
```

The `explain` step is optional: without a model, or if the model fails the number check,
the person still gets the computed and verified values. Every figure the model writes must
come from the data or the request (`check_numbers`, on by default), and figures are
written as `{fact_id}` placeholders filled by Python (`facts`, on by default).

If words of a request fix an input value (a product category, a canton), add a `lexicon`
with the legal source of the terms instead of hoping the model reads them right.

## 4. Check it

```bash
uv run peritus validate unit-price      # frontmatter, schemas, tools registered, permissions
uv run peritus form unit-price          # the generated form
uv run peritus run unit-price --input in.json --no-llm
```

With the inputs `{"offers": [{"label": "500 g", "price": 3.95, "quantity": 0.5},
{"label": "1 kg", "price": 7.20, "quantity": 1}]}` the run returns `success`,
`{"cheapest": "1 kg", "unit_prices": [7.9, 7.2]}`, and the trace shows
`compute`, `check_output`, `verify`, `check_consistency` succeeded and `explain` skipped.

## 5. Test it

Tests are offline and free: the model is `MockAdapter`, Swiss data is replayed.

- **Tool tests**: values derived independently (by hand, from an official calculator or a
  published table), never copied from the tool's own output. Include edge cases and the
  errors a person can trigger.
- **Skill test**: `Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry())`,
  then `run_skill(...)` with `explain=False`; assert the status, `result.data` and that
  `check_consistency` succeeded.
- **Routing tests** (if the skill should be reachable from a sentence): a `MockAdapter`
  scripted with the selection and extraction replies, one request per language you claim.
- **Data skills**: record real replies once (`PERITUS_MCP_MODE=record`), commit them under
  `recordings/`, and test in replay.

## 6. Benchmark tasks (optional, before measuring)

If the skill will be measured, write its tasks in `benchmarks/` and commit them **before**
any live run, with expected values derived independently and the derivation in `truth`.
Live runs cost money and need the project owner's agreement; publish the results, misses
included.

## 7. Finish

- Add the skill to the table in `README.md` and to `ROADMAP.md`.
- `uv run ruff check src tests`, `uv run ruff format src tests`, `uv run mypy`,
  `uv run pytest`.
