# Roadmap

## Done
- Phase 0 — Research and architecture ([ecosystem review](docs/ecosystem-review.md), [proposal](docs/phase-0-proposal.md))
- Phase 1 — Core runtime: skill loader (Agent Skills spec + `skill.yaml`), tool registry with permissions, sequential workflow executor (references, timeouts, retries, optional steps), structured results with provenance labels and sources, redacted JSON traces, `ModelAdapter` with prompt-based structured output and bounded repairs, Mock adapter, CLI (`list`, `inspect`, `validate`, `run`), 80 unit tests, CI.
- Phase 2 — Financial Calculator, end to end: `finance.calculate` (compound interest, future value, present value, inflation adjustment, growth rate / CAGR, via numpy-financial), `finance.verify` (independent closed-form recomputation), workflow with output-schema and consistency checks, optional grounded explanation, CLI examples, end-to-end tests.

## Next
- Phase 3 — Model integration
  - Done: OpenAI-compatible adapter (Infomaniak preset), native JSON-schema mode with fallback, budget cap with usage ledger, `.env` loading, `peritus probe`.
  - Done: live probe of Apertus v1.5 70B on Infomaniak (chat, json_schema and tool calling all work; see docs/models.md).
  - Done: automatic routing (word-overlap shortlist, enum selection with "none", schema-constrained extraction, deterministic grounding check, clarification), `peritus ask`.
  - Done: first live run with Apertus (explanation + 9 routed requests, 8/9 correct, all figures exact; see docs/models.md) and fixes for what it revealed.
  - Done: second and third live runs confirmed the fixes; skill selection now asks for the plain skill name (Apertus answered with the bare name even in json_schema mode).
  - Next: confirm one-call selection live, then Phase 4.

## Later
- Phase 4 — MCP client tools; Swiss Demographics, Swiss Economic Indicators, CSV Data Analyzer, Statistical Analysis.
- Phase 5 — Benchmark engine.
- Phase 6 — FastAPI API and web Playground.
- Phase 7 — Open-source release.

## Open inputs
- Infomaniak product id and API token, and a budget (needed for Phase 3).
- Frontier model and budget for comparisons (needed for Phase 5).
- Name checks: GitHub, domains, Swissreg.
