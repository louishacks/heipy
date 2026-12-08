# Skill pages, life journeys and the widget

Three ways to reach people with the skills that already exist, without writing new business
logic. Everything is generated from the skill catalogue (`catalog.py`, translated by each
skill's `translations.yaml`), the journeys file and the interface strings of the Playground
(`web/static/i18n.json`). Code: `src/peritus/pages.py`, `src/peritus/journeys.py`,
`src/peritus/web/static/widget.js`; routes in `api.py`.

## One page per skill and language

| URL | Page |
|---|---|
| `/{lang}/` | every skill by category, and the journeys |
| `/{lang}/skills/{name}` | one skill: title, description, the calculator, what you need, how it is computed, journeys, related skills |
| `/{lang}/journeys/{id}` | one journey and its steps |
| `/{lang}/benchmarks` | benchmark results by task set, model and mode (see [benchmarks.md](benchmarks.md#the-benchmark-page)) |
| `/sitemap.xml`, `/robots.txt` | for search engines (`/embed/` is disallowed) |

`lang` is `fr`, `de`, `it` or `en`. Pages are rendered on the server as plain HTML, so search
engines and people without JavaScript read the text; each page has a canonical URL, `hreflang`
links to its three translations (`x-default`: English), Open Graph tags and JSON-LD
(`WebApplication`, `HowTo` for journeys, `WebSite` for the index). The calculator itself is the
Playground's: `app.js` sees `<div id="app" data-skill=...>` and mounts the skill's form and result
there (no second form renderer). Share links made on a skill page point to that page.

Set `PERITUS_PUBLIC_URL` (e.g. `https://peritus.example`) so canonical links and the sitemap
use the public address; without it they use the address of the request.

## Life journeys

`src/peritus/data/journeys/journeys.yaml` lists predefined chains of skills: moving house,
expecting a child, losing a job, retiring, starting a company. A step names a skill, an
optional `operation`, why it matters (fr/de/it/en) and an optional `carry` list. Nothing is
orchestrated: each step opens the skill page with `?journey={id}`, which shows "step n of N",
the reason, and links to the previous and next steps.

`carry` names fields filled from the same fields typed in earlier steps (for example `price`
and `equity` from rent-or-buy to mortgage affordability). The values stay in the tab
(`sessionStorage`), only the fields listed are filled, and a notice asks the person to check
them before computing. `journeys.check` verifies skills, operations, carried fields and the
four languages; `tests/test_pages.py` requires no problem.

To add a journey: add an entry to the YAML file and run `uv run pytest tests/test_pages.py`.

## The widget

A fiduciary, a commune or a property manager shows one calculator on its own site:

```html
<script src="https://YOUR-SERVER/static/widget.js" data-skill="swiss-payroll" data-lang="fr" async></script>
```

or, for several calculators on one page, `<div data-peritus-skill="swiss-vat" data-lang="de"></div>`
elements and the script once. Without a script: `<iframe src="https://YOUR-SERVER/embed/swiss-vat?lang=fr" ...>`.
Each skill page shows both snippets when embedding is on.

The calculator runs in an iframe served by Peritus (`/embed/{name}?lang=`): the host page never
sees what a person types, and Peritus never sees the host page. The script creates the frame
(sandboxed, `referrerpolicy=no-referrer`, lazy) and sets its height from a message the frame
sends (a number only, accepted only from the Peritus origin). No cookie, no tracking, no
dependency.

## Security and privacy settings

| Variable | Default | Effect |
|---|---|---|
| `PERITUS_EMBED_ORIGINS` | empty | Sites allowed to frame `/embed/*` (`frame-ancestors`), comma-separated origins such as `https://fiduciaire.example`, or `*` for any site. Empty: no site may, and no snippet is shown. Every other page keeps `frame-ancestors 'none'` and `X-Frame-Options: DENY`. |
| `PERITUS_API_PUBLIC_RUNS` | off | With `PERITUS_API_KEYS` set: the catalogue (`/skills*`), runs, share links and calendar files work without a key, so public pages and widgets can compute. Runs without a key never call the model (no explanation, no cost); `/prefill*` and letters still need a key. Rate limits apply as usual. |
| `PERITUS_PUBLIC_URL` | empty | Public address used in canonical links, `hreflang`, the sitemap and the snippets. |

Pages, `/embed/*`, `/sitemap.xml` and `/robots.txt` are public routes (public rate limit): they
are built from the catalogue and use no request content besides the language, the skill name
and a journey id, each checked against known values. `/static/widget.js` is served with
`Cross-Origin-Resource-Policy: cross-origin` so other sites can load it; every other file keeps
`same-origin`. Nothing new is stored: the API keeps no content, as before
([privacy.md](privacy.md)). A site that embeds the widget should mention it in its own privacy
notice (values typed in the frame go to the Peritus operator, for the computation only).

## Skill Creator

`/{lang}/create` (fr, de, it, en) is the Skill Creator (`static/creator.js`): it writes a community skill file, checks it with `POST /community/check` and opens a GitHub pull request. Titles and descriptions show the page's language first, the other three folded (all four are required before proposing); the GitHub account is asked in the last step; the status line stays empty until the person has written something. `PERITUS_COMMUNITY_REPO` sets the repository (default `louishacks/peritus`). With `PERITUS_API_PUBLIC_RUNS`, `/community/*` works without a key. See [community-skills.md](community-skills.md).
