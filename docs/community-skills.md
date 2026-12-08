# Community skills and the Skill Creator

Anyone can propose a calculator without programming. A community skill is **data, never
code**: one YAML file in `skills/community/<name>.yaml`, written with the Skill Creator page
(`/fr/create`, `/de/create`, `/it/create`, `/en/create`) or by hand. Python checks it,
computes it with registered primitives and verifies it; people review it.

## What a community skill can do (V1)

A form (numbers, whole numbers, choices, yes/no, one reference date), **constants** (rates,
amounts, thresholds) each with validity periods and an **official source**, and up to ten
**formulas** in the grammar of the exact calculator: numbers, `+ - * / ^`, parentheses, `x%`,
`round(x, digits)`, `abs`, `min`, `max`, `sqrt` and names. A formula may use the inputs, the
constants and the formulas before it; the first formula is the main result.

The workflow is always the same and is generated, not written by the author:

1. `formula.evaluate` (`peritus.tools.formula`): picks the constants valid on the reference
   date, evaluates with exact fractions, returns each constant used as a source;
2. output schema check;
3. `formula.verify`: evaluates again with 50-digit decimals;
4. agreement required (`verified`).

There is **no model step**: author text never reaches a prompt. Community skills have no
network or file access. Python in community skills (a WebAssembly sandbox) is a possible V2.

## The file

```yaml
format: 1
name: ahv-employee-share          # = file name; lowercase, digits, hyphens
version: 0.1.0
category: work                    # accounting, biology, business, chemistry, dates, family,
                                  # finance, health, household, housing, law, math, pensions,
                                  # physics, statistics, work
owner: octocat                    # GitHub account responsible for the skill
trust: community                  # only maintainers set verified or official
checked_on: 2026-12-07            # when the constants were read at their source
review_by: 2027-06-30             # at most 18 months later
title:       {fr: …, de: …, it: …, en: …}   # every text in the four languages
description: {fr: …, de: …, it: …, en: …}
inputs:
  - {name: monthly_salary, type: number, unit: CHF, minimum: 0, label: {…}}
  - {name: reference_date, type: date, required: false, label: {…}}
constants:
  - name: ahv_rate
    unit: ratio                   # 0.0435 = 4.35 %
    label: {…}
    periods:
      - start: 2026-01-01
        end: 2026-12-31           # omit while in force
        value: 0.0435
        source: {url: https://www.fedlex.admin.ch/…, institution: …, title: "LAVS art. 5"}
formulas:
  - {name: employee_share, unit: CHF, decimals: 2,
     expression: "monthly_salary * (ahv_rate + iv_rate + eo_rate)", label: {…}}
tests:
  - name: CHF 6'000 in June 2026
    inputs: {monthly_salary: 6000, reference_date: "2026-06-30"}
    expect: {employee_share: 318.00}  # computed by the author, not by Peritus
```

The complete example is [`src/peritus/data/community/ahv-employee-share.yaml`](../src/peritus/data/community/ahv-employee-share.yaml)
(also served at `GET /community/example`). Units: `CHF`, `ratio`, `number`, `days`, `months`,
`years`, `hours`, `km`, `kg`. Avoid YAML 1.1 words as names (`on`, `yes`, `no`).

## Checks (`peritus.community.check`)

Every problem is listed at once, with its place in the file:

- schema: unknown keys refused, the four languages required, sizes bounded (20 inputs,
  30 constants, 10 formulas, 30 tests);
- names unique, not a function name; each formula parses and uses only known names;
  unused inputs or constants are warnings;
- constant periods sorted without overlap; sources on **official https sites**
  (`admin.ch` and subdomains, `ch.ch`, the 26 cantonal domains, Fedlex, SNB, FINMA,
  `ahv-iv.ch`, LexFind, the Federal Supreme Court, Parliament); a maintainer adds others in
  `OFFICIAL_DOMAINS` after review;
- `checked_on` not in the future, `review_by` after it, at most 18 months later, not passed;
- display text: no e-mail address, phone, AHV number, IBAN, secret or token, link, markup
  (`< > \` { } ${ ](`) or direction-control characters;
- every test case: inputs valid for the form, results equal to the expected values (default
  tolerance 0.005), and the decimal recomputation agreeing.

## Proposing

The Skill Creator checks the draft as the person types (`POST /community/check`, no model,
no network) and shows the test results. When the draft is valid, "Propose on GitHub" opens
`https://github.com/<repo>/new/main?filename=skills/community/<name>.yaml&value=<file>`:
GitHub shows its editor with the file filled in; a person without write access gets a fork
and a pull request. No GitHub token is stored on the Peritus server. When the link would be
longer than 8,000 characters, the person downloads the file and uploads it on GitHub instead.
`PERITUS_COMMUNITY_REPO` (default `louishacks/peritus`) sets the repository.

The repository must be public for people outside it to open pull requests.

## CI (`.github/workflows/community.yml`)

On pull requests touching `skills/community/`, with a read-only token and no secrets
(`pull_request`, never `pull_request_target`):

- warning when the pull request also changes files outside `skills/community/` (review those
  as code);
- `peritus community check`: the folder holds only `*.yaml` and a README (no links,
  subfolders or other files), then every file is checked and its tests run, inside a network
  namespace without network when the runner allows it, and always with a Python audit hook
  that blocks sockets and new processes;
- `peritus community links`: opens each source link; reported for the reviewer, not blocking
  (official sites sometimes refuse robots).

The same workflow runs every Monday, so a skill whose review date has passed fails and is
noticed. `.github/CODEOWNERS` requires the maintainer's review when branch protection asks for it.

## Trust levels

`metadata.trust` of any skill (community files write it in the generated `SKILL.md`):

| Level | Meaning | Routing | Shown |
|---|---|---|---|
| `community` | proposed by anyone, checked by CI, merged after a maintainer's look | never chosen automatically; opened on purpose | badge and a warning with the owner and review date |
| `verified` | reviewed by a maintainer or a domain expert (e.g. a fiduciary) | yes | badge |
| `official` | maintained by the Peritus team (default when the key is absent) | yes | no badge |

`metadata.review_by` past: the skill shows "Due for review". A **community** skill past its
review date is withdrawn: hidden from the catalogue, pages and sitemap, and its runs return
404, until its constants are checked again and the dates moved. `GET /skills?trust=` filters
by level; cards carry `trust`, `owner`, `review_by` and `due_for_review`.

## Commands

```bash
peritus community check [FILES]          # all of skills/community by default; --json
peritus community export FILE OUT_DIR    # a regular Agent Skill directory for other agents
peritus community links [FILES]          # open the source links (network)
```

The skill registry builds each community file into an Agent Skill directory in a temporary
folder at start-up, so the runtime, forms, pages and API treat it like any other skill.
