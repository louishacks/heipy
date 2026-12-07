# Roadmap

## Done
- Phase 0 — Research and architecture ([ecosystem review](docs/ecosystem-review.md), [proposal](docs/phase-0-proposal.md))
- Phase 1 — Core runtime: skill loader (Agent Skills spec + `skill.yaml`), tool registry with permissions, sequential workflow executor (references, timeouts, retries, optional steps), structured results with provenance labels and sources, redacted JSON traces, `ModelAdapter` with prompt-based structured output and bounded repairs, Mock adapter, CLI (`list`, `inspect`, `validate`, `run`), 80 unit tests, CI.
- Phase 2 — Financial Calculator, end to end: `finance.calculate` (compound interest, future value, present value, inflation adjustment, growth rate / CAGR, via numpy-financial), `finance.verify` (independent closed-form recomputation), workflow with output-schema and consistency checks, optional grounded explanation, CLI examples, end-to-end tests.

## Next
- Phase 3 — OpenAI-compatible adapter (Infomaniak preset), `probe` command, automatic routing.

## Later
- Phase 4 — MCP client tools; Swiss Demographics, Swiss Economic Indicators, CSV Data Analyzer, Statistical Analysis.
- Phase 5 — Benchmark engine.
- Phase 6 — FastAPI API and web Playground.
- Phase 7 — Open-source release.

## Open inputs
- Infomaniak product id and API token, and a budget (needed for Phase 3).
- Frontier model and budget for comparisons (needed for Phase 5).
- Name checks: GitHub, domains, Swissreg.
