# Heipy — working principles

- Never use an LLM for an operation a deterministic program can do more reliably.
- The LLM understands, selects and explains. Python computes and validates. APIs and MCP servers retrieve data.
- Do not depend on native function calling when the runtime already knows which operation to run.
- No `eval()`, no execution of model-generated code. Tools must be explicitly registered in the `heipy` package.
- MVP: skills do not ship their own Python. They reference registered tools only.
- Skills follow the Agent Skills spec: `SKILL.md` (`name` = directory slug; `metadata` is string→string). Runtime extensions go in an optional `skill.yaml` (inputs, outputs, permissions, tools, workflow).
- Workflows are sequential only: steps `tool`, `llm`, `validate`; `${inputs.x}` / `${step.output.y}` references; bounded timeouts and retries.
- Every result separates `retrieved`, `computed` and `generated` values and carries sources (URL, institution, dataset id, retrieval date, period, units, licence).
- Swiss data comes from pinned MCP servers (`swiss-statistics-mcp`, `swiss-snb-mcp`), with recorded responses for tests and benchmarks.
- Never hardcode model ids, endpoints or prices. Never put secrets in Git or in the frontend.
- Never invent data or benchmark results. Publish negative results.
- Add the minimum code, with tests, and run them. No premature abstractions. No dependency without a reason.
- The project is independent. Never imply affiliation with Swiss AI, Public AI, Infomaniak or the Apertus institutions.
- Repo docs are in English.

## Development

- `uv sync`, then `uv run pytest`, `uv run ruff check src tests`, `uv run ruff format src tests`, `uv run mypy` (strict). Accessibility in a browser: `scripts/ui_server.py` + `tests/browser/` (npm, axe-core), CI job `browser`.
- Code lives in `src/heipy/`: `skills.py` (loading/validation), `tools/` (registry, primitives; `formula.py` evaluates community formulas; `symbolic.py` runs SymPy in a time-limited worker behind its own parser, `physics.py` school formulas with units, `chem.py` molar mass (IUPAC weights), `lab.py` solutions and dilutions, `bio.py` DNA/protein sequences, `linalg.py` exact linear algebra, `measure.py` significant figures and uncertainty, `prob.py` probabilities and combinatorics, `kinetics.py` Michaelis-Menten and growth fits, `ode.py` differential equations (dsolve in a worker), `tables.py` CSV/Excel questions with DuckDB in a worker, `checks.py` invoice and payslip checks, `dossier.py` closing pre-review of a client file with bank reconciliation (page `/{lang}/prereview`, demo ZIP in `web/static/demo/`, built by `scripts/make_demo_dossier.py`; PDF/Excel export, reviewer ticks and client reminder email in `dossier_export.py`; dropped ZIP/folder sorted by client and year, VAT and AHV figures read from PDFs, in `dossier_files.py`), `conversion.py` unit conversion with Pint from a fixed unit catalog, `iban.py` IBAN/BIC checks with schwifty, `fx.py` daily CHF cross rates from the ECB), `sandbox.py` (worker processes with time and memory limits), `readers.py` (Excel and PDF parsed in a worker),
  `workflow.py` (references + executor), `rules.py` (dated rule tables), `verify.py`
  (independent-recomputation kit), `normalize.py` (values read in requests), `grounding.py`
  (figures of generated text), `phrases.py` (tool sentences in fr/de/it; templates in `data/phrases/`), `facts.py` (placeholder answers), `units.py` (units declared on tool fields), `repair.py` (identifiers and lexicons for routing), `catalog.py` (skill cards and forms), `pages.py` (server-rendered skill, journey and benchmark pages, catalogue, sitemap, embed page), `landing.py` (home page, manifesto, business, research, developers, support, roadmap, FAQ), `contact.py` (contact form forwarded by SMTP, nothing stored), `scoreboard.py` (benchmark results from committed summaries; sets in `benchmarks/sets.yaml`), `journeys.py` (life journeys; data in `data/journeys/`), `prefill.py` (drafts with provenance), `documents.py` (CSV/Excel/PDF to forms), `api.py` (FastAPI), `security.py` (API keys, rate limits, headers, privacy info), `encryption.py` (traces at rest; TLS checks in `config.py`), `web/` (Playground: static HTML/JS/CSS, i18n; `widget.js` for other sites), `letters.py` + `letter_templates.py` (PDF letters), `qr_pdf.py` (QR-bill as PDF), `community.py` (community skills as data: checks, build, trust levels; docs/community-skills.md), `ics.py` (calendar export), `share.py` (share tokens), `law.py` (CC, CO, CP text and citations; snapshots in `data/law/`, built by `scripts/fedlex_extract.py`), `territory.py` (cantons, communes, postal codes; data in `data/territory/`, built by `scripts/territory_build.py`), `models/` (adapters), `runtime.py`, `trace.py`, `result.py`, `log.py` (structured events, no request content), `cli.py`.
- Deployment: `Dockerfile`, `deploy/` (Compose, Caddy, OpenTofu, server setup, release scripts), `.github/workflows/deploy.yml`; guide `docs/deploy-infomaniak.md`.
- Architecture overview: `docs/architecture.md`; tutorial: `docs/writing-a-skill.md`.
- Skill format reference: `docs/skill-format.md`. Keep it in sync with `skills.py` and `workflow.py`.
- Update `ROADMAP.md` when a feature is done.
