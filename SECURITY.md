# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's private
vulnerability reporting on this repository (Security tab, "Report a vulnerability"), or
contact the maintainers privately through the address given in the repository profile.

Include what you found, how to reproduce it, and what an attacker could do with it. We aim
to acknowledge a report within 5 working days and to agree a disclosure date with you.
Please give us a reasonable time to fix the issue before publishing.

## Supported versions

Peritus is pre-1.0. Only the latest commit of `main` receives security fixes.

## Scope

In scope: the `peritus` package (runtime, workflow executor, registered tools, document
reading, HTTP API in `peritus.api` and `peritus.security`), the CI configuration, and the
skills in `skills/`.

Out of scope: vulnerabilities in a model provider, in a pinned MCP server, or in a
deployment that disables the protections described in
[docs/deployment-security.md](docs/deployment-security.md).

## What the project does to stay secure

- No execution of model output: no `eval()`, tools are registered Python functions,
  skills reference tools and cannot ship code (see `CLAUDE.md`).
- Untrusted uploads are parsed in memory with bounded sizes and never stored
  (`peritus.documents`).
- The HTTP API supports API keys, per-client rate limits, a request size limit and strict
  response headers, and keeps no content by default (`peritus.security`).
- Secrets: `.env` is git-ignored; model keys are redacted from traces; every push and pull
  request is scanned for secrets with gitleaks (`.github/workflows/security.yml`).
- Dependencies are locked (`uv.lock`) and audited for known vulnerabilities with
  pip-audit (`.github/workflows/audit.yml`), and kept current by Dependabot.

The threat model is in [docs/threat-model.md](docs/threat-model.md); reviews are in
`docs/security-review-*.md`.
