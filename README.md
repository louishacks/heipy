# Peritus

**The Capability Layer for Swiss AI.** Skills for Apertus and other open models.

Peritus is an open-source runtime that makes open-weight language models more useful on specialised
tasks. It does this by improving the environment the model runs in, not the model itself. The runtime
combines domain knowledge, deterministic Python tools, Swiss public data and structured workflows.

> **Status:** Phase 1 (core runtime) complete. No built-in skills or tools yet; the first
> skill, Financial Calculator, arrives in Phase 2.
>
> Peritus is an independent project. It is **not** affiliated with or endorsed by the Swiss AI Initiative,
> Public AI, Infomaniak or the institutions behind Apertus.

## Research question

*To what extent can deterministic skill orchestration compensate for the limitations of open-weight
language models on specialised tasks?* This is a hypothesis to test. Negative results will be published.

## Principles

1. The LLM understands, interprets, selects and explains.
2. Python computes, transforms, aggregates and validates.
3. APIs and MCP servers retrieve information.
4. Workflows orchestrate; tests verify; sources make results traceable.

## Quickstart (development)

```bash
uv sync
uv run pytest
uv run peritus --help
```

```python
from peritus import Runtime

runtime = Runtime.from_env()          # reads PERITUS_SKILLS_DIR, MODEL_PROVIDER, ...
result = await runtime.run_skill("my-skill", inputs={...}, explain=False)
print(result.data)                     # deterministic result
print(result.answer)                   # model explanation, if any
print(result.sources)                  # where retrieved data comes from
print(result.trace)                    # every step, duration, tokens, errors
```

CLI: `peritus list`, `peritus inspect <skill>`, `peritus validate <skill|path>`,
`peritus run <skill> --input inputs.json [--no-llm] [--trace trace.json]`.

## Documentation

- [Skill format](docs/skill-format.md)
- [Ecosystem review](docs/ecosystem-review.md)
- [Phase 0 proposal (FR)](docs/phase-0-proposal.md)
- [Roadmap](ROADMAP.md)

## Licence

Apache-2.0. Data retrieved from Swiss public sources keeps its own terms of use, which every result
records.
