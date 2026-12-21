"""Server-rendered web pages: one page per skill and language, life journeys, the
embeddable calculator, the sitemap.

Everything is generated from what already exists: the skill catalogue (`catalog.py`,
translated by each skill's `translations.yaml`), the journeys (`journeys.py`) and the
interface strings of the Playground (`web/static/i18n.json`). A page carries its text in
plain HTML (readable by search engines and without JavaScript), and the Playground script
(`app.js`) mounts the skill's calculator in `#app`. No content of a request is used: the
only inputs are the skill, the language and a journey id, each checked against known values.

URLs: `/{lang}/` (index), `/{lang}/skills/{name}`, `/{lang}/journeys/{id}`,
`/embed/{name}?lang=` (calculator alone, for an iframe), `/sitemap.xml`, `/robots.txt`.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any

from heipy import catalog, community, journeys, letter_templates, scoreboard
from heipy.journeys import Journey
from heipy.skills import Skill

LANGS = ("fr", "de", "it", "en")
DEFAULT_LANG = "en"  # x-default of hreflang
I18N_FILE = Path(__file__).parent / "web" / "static" / "i18n.json"
LANG_NAMES = {"fr": "Français", "de": "Deutsch", "it": "Italiano", "en": "English"}
DESCRIPTION_MAX = 160


@lru_cache(maxsize=1)
def _strings() -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = json.loads(I18N_FILE.read_text(encoding="utf-8"))
    return data


def t(lang: str, key: str, **values: Any) -> str:
    strings = _strings()
    text = strings.get(lang, {}).get(key) or strings["en"].get(key) or key
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text


def _e(value: Any) -> str:
    return escape(str(value), quote=True)


def category_label(lang: str, category: str | None) -> str:
    name = category or "other"
    key = f"category.{name}"
    found = t(lang, key)
    return found if found != key else name.replace("-", " ").replace("_", " ").capitalize()


def _short(text: str, limit: int = DESCRIPTION_MAX) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


@dataclass(frozen=True)
class Entry:
    """One skill in one language: its card and the forms a person sees."""

    skill: Skill
    card: catalog.SkillCard
    forms: list[catalog.Form]


@dataclass
class Site:
    """What the pages are built from. `public_form` hides inputs a browser may not send
    (the API's own rule); `base_url` makes absolute links (canonical, hreflang, sitemap)."""

    skills: list[Skill]
    public_form: Callable[[Skill, catalog.Form], catalog.Form] = lambda _s, f: f
    journeys: tuple[Journey, ...] = field(default_factory=journeys.default)
    embed_enabled: bool = False
    _entries: dict[str, list[Entry]] = field(default_factory=dict, repr=False)

    def entries(self, lang: str) -> list[Entry]:
        if lang not in self._entries:
            out = []
            for skill in self.skills:
                forms = catalog.forms(skill)
                if not forms or not community.listed(skill):
                    continue
                card = catalog.localize_card(skill, catalog.card(skill), lang)
                local = [
                    self.public_form(skill, catalog.localize_form(skill, f, lang)) for f in forms
                ]
                out.append(Entry(skill, card, local))
            self._entries[lang] = out
        return self._entries[lang]

    def entry(self, lang: str, name: str) -> Entry | None:
        return next((e for e in self.entries(lang) if e.skill.name == name), None)

    def journey(self, journey_id: str | None) -> Journey | None:
        return next((j for j in self.journeys if j.id == journey_id), None)


# --------------------------------------------------------------------------- urls


def index_path(lang: str) -> str:
    return f"/{lang}/"


def catalog_path(lang: str) -> str:
    return f"/{lang}/skills/"


# Pages of text about the project (heipy.landing), same slug in every language.
INFO_PAGES = ("manifesto", "business", "research", "developers", "support", "roadmap", "faq")


def info_path(lang: str, slug: str) -> str:
    return f"/{lang}/{slug}"


def skill_path(lang: str, name: str) -> str:
    return f"/{lang}/skills/{name}"


def journey_path(lang: str, journey_id: str) -> str:
    return f"/{lang}/journeys/{journey_id}"


def creator_path(lang: str) -> str:
    return f"/{lang}/create"


def prereview_path(lang: str) -> str:
    return f"/{lang}/prereview"


def benchmarks_path(lang: str) -> str:
    return f"/{lang}/benchmarks"


def embed_path(lang: str, name: str) -> str:
    return f"/embed/{name}?lang={lang}"


# --------------------------------------------------------------------------- shell


def _jsonld(data: dict[str, Any]) -> str:
    # A data block, not a script: CSP does not run it. "<" is escaped so no text in it
    # can close the element.
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return f'<script type="application/ld+json">{text}</script>'


def _key_dialog(lang: str) -> str:
    return f"""<dialog id="key-dialog" aria-labelledby="key-title">
    <form method="dialog" id="key-form">
      <h2 id="key-title">{_e(t(lang, "key.title"))}</h2>
      <p>{_e(t(lang, "key.text"))}</p>
      <label for="key-input">{_e(t(lang, "key.label"))}</label>
      <input id="key-input" type="password" autocomplete="off" spellcheck="false">
      <div class="actions">
        <button type="submit" value="save" class="primary">{_e(t(lang, "key.save"))}</button>
        <button type="submit" value="clear">{_e(t(lang, "key.clear"))}</button>
        <button type="submit" value="cancel">{_e(t(lang, "common.cancel"))}</button>
      </div>
    </form>
  </dialog>"""


def _page(
    lang: str,
    *,
    title: str,
    description: str,
    main: str,
    base: str,
    path: str,
    alternates: dict[str, str] | None = None,
    jsonld: dict[str, Any] | None = None,
    script: bool = False,
    script_src: str = "/static/app.js",
    stylesheet: str | None = None,
) -> str:
    """A whole page: head (title, description, canonical, hreflang), header with the
    language links, `main`, footer. `alternates` maps each language to its path."""
    alternates = alternates or {}
    links = [f'<link rel="canonical" href="{_e(base + path)}">']
    for other, other_path in alternates.items():
        links.append(f'<link rel="alternate" hreflang="{other}" href="{_e(base + other_path)}">')
    if DEFAULT_LANG in alternates:
        links.append(
            f'<link rel="alternate" hreflang="x-default" href="{_e(base + alternates[DEFAULT_LANG])}">'
        )
    langs = "".join(
        f'<li><a href="{_e(p)}" hreflang="{o}" lang="{o}"'
        + (' aria-current="true"' if o == lang else "")
        + f'>{o.upper()}<span class="visually-hidden"> {LANG_NAMES[o]}</span></a></li>'
        for o, p in alternates.items()
    )
    nav = (
        f'<nav class="langs" aria-label="{_e(t(lang, "lang.label"))}"><ul>{langs}</ul></nav>'
        if langs
        else ""
    )
    head_script = f'\n  <script type="module" src="{script_src}"></script>' if script else ""
    head_links = "\n  ".join(links)
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <title>{_e(title)}</title>
  <meta name="description" content="{_e(_short(description))}">
  {head_links}
  <meta property="og:type" content="website">
  <meta property="og:title" content="{_e(title)}">
  <meta property="og:description" content="{_e(_short(description))}">
  <meta property="og:url" content="{_e(base + path)}">
  <meta property="og:locale" content="{lang}_CH">
  <link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="/static/style.css">{f'<link rel="stylesheet" href="{stylesheet}">' if stylesheet else ""}{head_script}
  {_jsonld(jsonld) if jsonld else ""}
</head>
<body>
  <a class="skip" href="#main">{_e(t(lang, "a11y.skip"))}</a>
  <header class="top">
    <div class="wrap top-row">
      <a class="brand" href="{index_path(lang)}">
        <img class="brand-mascot" src="/static/mascot.webp" alt="" width="36" height="36">
        <span class="brand-name">Heipy</span>
        <span class="brand-tag">{_e(t(lang, "brand.tagline"))}</span>
      </a>
      <div class="top-tools">
        <button type="button" class="link-button" id="key-button" hidden>{_e(t(lang, "key.button"))}</button>
        {nav}
      </div>
    </div>
  </header>
  <div id="status" class="visually-hidden" role="status" aria-live="polite"></div>
  <main id="main" class="wrap" tabindex="-1">
{main}
  </main>
  <footer class="foot">
    <div class="wrap">
      <p id="privacy">{_e(t(lang, "privacy.default"))}</p>
      <p>{_e(t(lang, "foot.independent"))}</p>
      <nav class="foot-nav" aria-label="{_e(t(lang, "land.nav.label"))}"><ul>{"".join(f'<li><a href="{info_path(lang, slug)}">{_e(t(lang, "land.nav." + slug))}</a></li>' for slug in INFO_PAGES)}</ul></nav>
      <p class="foot-links"><a href="{catalog_path(lang)}">{_e(t(lang, "foot.pages"))}</a> · <a href="/">{_e(t(lang, "foot.playground"))}</a> · <a href="{creator_path(lang)}">{_e(t(lang, "creator.link"))}</a> · <a href="{benchmarks_path(lang)}">{_e(t(lang, "bench.link"))}</a> · <a href="/docs">{_e(t(lang, "foot.api"))}</a></p>
    </div>
  </footer>
  {_key_dialog(lang) if script and script_src.endswith("/app.js") else ""}
</body>
</html>
"""


def _same_in_every_lang(make: Callable[[str], str]) -> dict[str, str]:
    return {lang: make(lang) for lang in LANGS}


def trust_badge(lang: str, card: catalog.SkillCard) -> str:
    """A visible label for skills that are not maintained by the Heipy team, or whose
    rules are due for review. Official, up-to-date skills carry none."""
    badges = []
    if card.trust != "official":
        badges.append(
            f'<span class="badge trust-{_e(card.trust)}">{_e(t(lang, "trust." + card.trust))}</span>'
        )
    if card.due_for_review:
        badges.append(f'<span class="badge trust-due">{_e(t(lang, "trust.due"))}</span>')
    return f'<span class="badges">{"".join(badges)}</span>' if badges else ""


def _trust_notice(lang: str, card: catalog.SkillCard) -> str:
    parts = []
    if card.trust == "community":
        parts.append(
            t(lang, "trust.community_note", owner=card.owner or "?", review=card.review_by or "?")
        )
    elif card.trust == "verified":
        parts.append(t(lang, "trust.verified_note"))
    if card.due_for_review:
        parts.append(t(lang, "trust.due_note", review=card.review_by or "?"))
    if not parts:
        return ""
    return f'<p class="notice warn trust-notice">{_e(" ".join(parts))}</p>'


def _card(href: str, kicker: str, title: str, text: str, badge: str = "") -> str:
    return (
        f'<li><a class="card" href="{_e(href)}"><span class="card-cat">{_e(kicker)}</span>'
        f'<span class="card-title">{_e(title)}</span>{badge}'
        f'<span class="card-desc">{_e(_short(text, 220))}</span></a></li>'
    )


# --------------------------------------------------------------------------- pages


# The home page groups categories by who they are for; unknown categories go to "tools".
AUDIENCES = ("people", "business", "sciences", "tools")
AUDIENCE_OF = {
    "household": "people",
    "family": "people",
    "housing": "people",
    "pensions": "people",
    "health": "people",
    "work": "people",
    "dates": "people",
    "accounting": "business",
    "business": "business",
    "law": "business",
    "payroll": "business",
    "math": "sciences",
    "physics": "sciences",
    "chemistry": "sciences",
    "biology": "sciences",
    "statistics": "sciences",
}


def _link(href: str, title: str, text: str, badge: str = "") -> str:
    """One calculator in the home page list: a title and two lines of description."""
    return (
        f'<li><a class="pick" href="{_e(href)}"><span class="pick-title">{_e(title)}</span>{badge}'
        f'<span class="pick-desc">{_e(_short(text, 160))}</span></a></li>'
    )


def catalog_page(site: Site, lang: str, base: str) -> str:
    """Every skill by audience and category, the journeys and the letters."""
    entries = site.entries(lang)
    journey_cards = "".join(
        _card(
            journey_path(lang, j.id),
            t(lang, "journey.steps", n=len(j.steps)),
            journeys.text(j.title, lang),
            journeys.text(j.intro, lang),
        )
        for j in site.journeys
    )
    groups: dict[str, list[Entry]] = {}
    for e in entries:
        groups.setdefault(e.card.category or "other", []).append(e)
    by_audience: dict[str, list[str]] = {a: [] for a in AUDIENCES}
    for cat in groups:
        by_audience[AUDIENCE_OF.get(cat, "tools")].append(cat)
    sections, jumps = [], []
    for audience, cats in by_audience.items():
        if not cats:
            continue
        parts = []
        for cat in sorted(cats, key=lambda c: category_label(lang, c)):
            links = "".join(
                _link(skill_path(lang, e.skill.name), e.card.title, e.card.description,
                      trust_badge(lang, e.card))
                for e in sorted(groups[cat], key=lambda e: e.card.title)
            )  # fmt: skip
            parts.append(
                f'<section class="group" aria-labelledby="cat-{_e(cat)}"><h4 id="cat-{_e(cat)}">'
                f'{_e(category_label(lang, cat))}</h4><ul class="picks">{links}</ul></section>'
            )
        n = sum(len(groups[c]) for c in cats)
        jumps.append(f'<li><a href="#aud-{audience}">{_e(t(lang, f"audience.{audience}"))}'
                     f' <span class="count">{n}</span></a></li>')  # fmt: skip
        sections.append(
            f'<section class="audience" aria-labelledby="aud-{audience}">'
            f'<h3 id="aud-{audience}">{_e(t(lang, f"audience.{audience}"))}</h3>'
            f'<div class="groups">{"".join(parts)}</div></section>'
        )
    letters = "".join(
        _card(f"/#/letter/{_e(name)}", t(lang, "letters.kind"), t(lang, f"letters.{name}.title"),
              t(lang, f"letters.{name}.desc"))
        for name in letter_templates.TEMPLATES
    )  # fmt: skip
    title = t(lang, "page.all_skills")
    main = f"""<header class="skill-head">
  <p class="crumbs"><a href="{index_path(lang)}">{_e(t(lang, "land.nav.home"))}</a></p>
  <h1>{_e(title)} <span class="count">({len(entries)})</span></h1>
  <p class="lead">{_e(t(lang, "land.catalog.lead"))}</p>
</header>
<section class="library" aria-labelledby="journeys-title">
  <h2 id="journeys-title">{_e(t(lang, "journey.title"))}</h2>
  <p class="hint">{_e(t(lang, "journey.lead"))}</p>
  <ul class="cards">{journey_cards}</ul>
</section>
<section class="library" aria-labelledby="library-title">
  <h2 id="library-title">{_e(t(lang, "land.nav.skills"))}</h2>
  <nav class="jumps" aria-label="{_e(t(lang, "page.jump_label"))}"><ul>{"".join(jumps)}</ul></nav>
  <div class="filter" hidden>
    <label for="filter-input">{_e(t(lang, "page.filter_label"))}</label>
    <input id="filter-input" type="search" autocomplete="off" spellcheck="false" placeholder="{_e(t(lang, "page.filter_placeholder"))}">
    <p class="hint" id="filter-none" role="status" hidden>{_e(t(lang, "page.filter_none"))}</p>
  </div>
  {"".join(sections)}
</section>
<section class="library letters" aria-labelledby="letters-title">
  <h2 id="letters-title">{_e(t(lang, "letters.title"))}</h2>
  <p class="hint">{_e(t(lang, "letters.lead"))}</p>
  <ul class="cards">{letters}</ul>
</section>
<p class="more-link"><a href="{creator_path(lang)}">{_e(t(lang, "creator.link"))}</a></p>"""
    return _page(
        lang,
        title=f"{title} · Heipy",
        description=t(lang, "land.catalog.lead"),
        main=main,
        base=base,
        script=True,
        script_src="/static/filter.js",
        path=catalog_path(lang),
        alternates=_same_in_every_lang(catalog_path),
        jsonld={
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "name": title,
            "url": base + catalog_path(lang),
            "inLanguage": lang,
            "description": t(lang, "land.catalog.lead"),
        },
    )


def _fields_list(lang: str, entry: Entry) -> str:
    parts = []
    for form in entry.forms:
        items = []
        for f in form.fields:
            optional = (
                "" if f.required else f' <span class="opt">({_e(t(lang, "page.optional"))})</span>'
            )
            desc = (
                f'<br><span class="hint">{_e(_short(f.description, 200))}</span>'
                if f.description
                else ""
            )
            items.append(f"<li><strong>{_e(f.label)}</strong>{optional}{desc}</li>")
        heading = f"<h3>{_e(form.title)}</h3>" if len(entry.forms) > 1 else ""
        parts.append(f'{heading}<ul class="needs">{"".join(items)}</ul>')
    return "".join(parts)


def _verified(skill: Skill) -> bool:
    return any(
        s.validate_ is not None and s.validate_.schema_ref == "verified"
        for s in skill.spec.workflow
    )


def _journey_bar(lang: str, journey: Journey, index: int) -> str:
    step = journey.steps[index]
    total = len(journey.steps)
    prev_link = next_link = ""
    if index > 0:
        prev = journey.steps[index - 1]
        prev_link = f'<a href="{_e(skill_path(lang, prev.skill))}?journey={journey.id}" rel="prev">← {_e(t(lang, "journey.previous"))}</a>'
    if index + 1 < total:
        nxt = journey.steps[index + 1]
        next_link = f'<a class="button primary" href="{_e(skill_path(lang, nxt.skill))}?journey={journey.id}" rel="next">{_e(t(lang, "journey.next"))} →</a>'
    else:
        next_link = f'<span class="hint">{_e(t(lang, "journey.last"))}</span>'
    return f"""<nav class="journey-bar" aria-label="{_e(journeys.text(journey.title, lang))}">
  <p class="crumbs"><a href="{_e(journey_path(lang, journey.id))}">{_e(journeys.text(journey.title, lang))}</a> · {_e(t(lang, "journey.step", n=index + 1, total=total))}</p>
  <p>{_e(journeys.text(step.why, lang))}</p>
  <p class="journey-links">{prev_link} {next_link}</p>
</nav>"""


def _embed_snippets(lang: str, entry: Entry, base: str) -> str:
    name = entry.skill.name
    script = f'<script src="{base}/static/widget.js" data-skill="{name}" data-lang="{lang}" async></script>'
    iframe = (
        f'<iframe src="{base}{embed_path(lang, name)}" title="{_e(entry.card.title)}" '
        f'width="100%" height="760" style="border:0" loading="lazy"></iframe>'
    )
    return f"""<details class="panel embed-code">
  <summary>{_e(t(lang, "page.embed_title"))}</summary>
  <p>{_e(t(lang, "page.embed_text"))}</p>
  <pre><code>{_e(script)}</code></pre>
  <p>{_e(t(lang, "page.embed_iframe"))}</p>
  <pre><code>{_e(iframe)}</code></pre>
</details>"""


def skill_page(
    site: Site, lang: str, name: str, base: str, journey_id: str | None = None
) -> str | None:
    entry = site.entry(lang, name)
    if entry is None:
        return None
    card, skill = entry.card, entry.skill
    journey = site.journey(journey_id)
    index = journey.step_of(name) if journey else None
    bar = _journey_bar(lang, journey, index) if journey is not None and index is not None else ""
    step = journey.steps[index] if journey is not None and index is not None else None
    in_journeys = [j for j in site.journeys if j.step_of(name) is not None]
    related = [
        e for e in site.entries(lang) if e.card.category == card.category and e.skill.name != name
    ]

    how = [t(lang, "page.how_text")]
    if _verified(skill):
        how.append(t(lang, "page.how_verified"))
    if card.network:
        how.append(t(lang, "page.how_online"))
    how.append(t(lang, "page.how_sources"))
    # Only what tells the reader something: official data read online, community status.
    tags = " ".join(
        x
        for x in (
            f'<span class="tag">{_e(t(lang, "skill.online_data"))}</span>' if card.network else "",
            trust_badge(lang, card),
        )
        if x
    )
    data = {
        "data-skill": name,
        "data-lang": lang,
        "data-share": skill_path(lang, name),
        "data-op": step.operation if step and step.operation else None,
        "data-journey": journey.id if journey is not None and step is not None else None,
        "data-carry": ",".join(step.carry) if step and step.carry else None,
    }
    attrs = " ".join(f'{k}="{_e(v)}"' for k, v in data.items() if v)
    journeys_html = (
        f'<section class="panel"><h2>{_e(t(lang, "page.in_journeys"))}</h2><ul class="cards">'
        + "".join(
            _card(
                journey_path(lang, j.id),
                t(lang, "journey.steps", n=len(j.steps)),
                journeys.text(j.title, lang),
                journeys.text(j.intro, lang),
            )
            for j in in_journeys
        )
        + "</ul></section>"
        if in_journeys
        else ""
    )
    related_html = (
        f'<section class="library"><h2>{_e(t(lang, "page.related"))}</h2><ul class="picks related">'
        + "".join(
            _link(skill_path(lang, e.skill.name), e.card.title, e.card.description)
            for e in sorted(related, key=lambda e: e.card.title)
        )
        + "</ul></section>"
        if related
        else ""
    )
    main = f"""{bar}
<header class="skill-head">
  <p class="crumbs"><a href="{catalog_path(lang)}">{_e(t(lang, "page.all_skills"))}</a> / {_e(category_label(lang, card.category))}</p>
  <h1>{_e(card.title)}</h1>
  <p class="lead">{_e(card.description)}</p>
  {f'<p class="tags">{tags}</p>' if tags else ""}
  {_trust_notice(lang, card)}
</header>
<div id="app" {attrs}>
  <noscript><p class="notice">{_e(t(lang, "page.noscript"))}</p></noscript>
</div>
<details class="panel">
  <summary><h2 id="needs-title">{_e(t(lang, "page.what_you_need"))}</h2></summary>
  {_fields_list(lang, entry)}
</details>
<section class="panel" aria-labelledby="how-title">
  <h2 id="how-title">{_e(t(lang, "page.how"))}</h2>
  {"".join(f"<p>{_e(p)}</p>" for p in how)}
</section>
{journeys_html}
{_embed_snippets(lang, entry, base) if site.embed_enabled else ""}
{related_html}"""
    return _page(
        lang,
        title=f"{card.title} · Heipy",
        description=card.description,
        main=main,
        base=base,
        path=skill_path(lang, name),
        alternates=_same_in_every_lang(lambda other: skill_path(other, name)),
        jsonld={
            "@context": "https://schema.org",
            "@type": "WebApplication",
            "name": card.title,
            "description": _short(card.description, 300),
            "url": base + skill_path(lang, name),
            "inLanguage": lang,
            "applicationCategory": "UtilitiesApplication",
            "operatingSystem": "Any",
            "isAccessibleForFree": True,
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "CHF"},
        },
        script=True,
    )


def creator_page(lang: str, base: str) -> str:
    """The Skill Creator: a form that writes a community skill file (`heipy.community`),
    checks it on the server, runs its tests and opens a GitHub pull request."""
    title = t(lang, "creator.title")
    promises = "".join(f"<li>{_e(t(lang, f'creator.promise{i}'))}</li>" for i in range(1, 4))
    main = f"""<div class="cr-page">
<header class="skill-head cr-hero">
  <p class="crumbs"><a href="{catalog_path(lang)}">{_e(t(lang, "page.all_skills"))}</a></p>
  <h1>{_e(title)}</h1>
  <p class="lead">{_e(t(lang, "creator.lead"))}</p>
  <ul class="cr-promises">{promises}</ul>
</header>
<div id="creator" data-lang="{lang}">
  <noscript><p class="notice">{_e(t(lang, "creator.noscript"))}</p></noscript>
</div>
</div>"""
    return _page(
        lang,
        title=f"{title} · Heipy",
        description=t(lang, "creator.lead"),
        main=main,
        base=base,
        path=creator_path(lang),
        alternates=_same_in_every_lang(creator_path),
        script=True,
        script_src="/static/creator.js",
        stylesheet="/static/creator.css",
    )


PREREVIEW_FORMS = ("ag", "gmbh", "cooperative", "sole_proprietorship", "partnership")


PREREVIEW_DEMO = "menuiserie-exemple-sa.zip"  # built by scripts/make_demo_dossier.py


def prereview_page(lang: str, base: str) -> str:
    """Closing pre-review of a client file for fiduciaries: the documents are read in the
    browser and sent to the `swiss-closing-prereview` skill (`static/prereview.js`)."""
    title = t(lang, "pr.title")
    promises = "".join(f"<li>{_e(t(lang, f'pr.promise{i}'))}</li>" for i in range(1, 4))
    forms = "".join(
        f'<option value="{f}">{_e(t(lang, "pr.form." + f))}</option>' for f in PREREVIEW_FORMS
    )

    def file_field(key: str, accept: str) -> str:
        return f"""<div class="pr-field">
    <label for="pr-{key}">{_e(t(lang, "pr." + key))}</label>
    <input id="pr-{key}" name="{key}" type="file" accept="{accept}" aria-describedby="pr-{key}-hint">
    <p class="hint" id="pr-{key}-hint">{_e(t(lang, "pr." + key + "_hint"))}</p>
    <p class="pr-loaded" id="pr-{key}-loaded" aria-live="polite"></p>
  </div>"""

    main = f"""<div class="pr-page" id="prereview" data-lang="{lang}">
<header class="skill-head">
  <p class="crumbs"><a href="{catalog_path(lang)}">{_e(t(lang, "page.all_skills"))}</a></p>
  <h1>{_e(title)}</h1>
  <p class="lead">{_e(t(lang, "pr.lead"))}</p>
</header>
<section id="pr-drop" class="pr-drop" aria-labelledby="pr-drop-title">
  <h2 id="pr-drop-title">{_e(t(lang, "pr.drop_title"))}</h2>
  <p>{_e(t(lang, "pr.drop_hint"))}</p>
  <div class="pr-export-buttons">
    <input id="pr-drop-zip" class="pr-file-hidden" type="file" accept=".zip,application/zip">
    <label class="button primary" for="pr-drop-zip">{_e(t(lang, "pr.drop_zip"))}</label>
    <input id="pr-drop-folder" class="pr-file-hidden" type="file" webkitdirectory multiple>
    <label class="button" for="pr-drop-folder">{_e(t(lang, "pr.drop_folder"))}</label>
    <button type="button" id="pr-demo">{_e(t(lang, "pr.demo"))}</button>
  </div>
  <p class="hint">{_e(t(lang, "pr.demo_note"))}
    <a href="/static/demo/{PREREVIEW_DEMO}" download>{_e(t(lang, "pr.demo_download"))}</a></p>
</section>
<ul class="pr-promises">{promises}</ul>
<div id="pr-drop-result" aria-live="polite"></div>
<p class="pr-error" id="pr-error" role="alert"></p>
<details class="pr-manual" id="pr-manual">
<summary>{_e(t(lang, "pr.manual"))}</summary>
<form id="pr-form" class="pr-form" novalidate>
  <div class="pr-row">
    <div class="pr-field">
      <label for="pr-year_end">{_e(t(lang, "pr.year_end"))}</label>
      <input id="pr-year_end" name="year_end" type="date" required value="2026-12-31">
    </div>
    <div class="pr-field">
      <label for="pr-legal_form">{_e(t(lang, "pr.legal_form"))}</label>
      <select id="pr-legal_form" name="legal_form"><option value="">{_e(t(lang, "pr.legal_auto"))}</option>{forms}</select>
    </div>
  </div>
  {file_field("balance", ".xlsx,.csv,.tsv,.txt,text/csv")}
  {file_field("journal", ".xlsx,.csv,.tsv,.txt,text/csv")}
  {file_field("bank", ".xml,application/xml,text/xml")}
  {file_field("dossier", ".json,application/json")}
  <div class="pr-field">
    <label for="pr-vat">{_e(t(lang, "pr.vat"))}</label>
    <input id="pr-vat" name="vat" type="text" inputmode="decimal" autocomplete="off" aria-describedby="pr-vat-hint">
    <p class="hint" id="pr-vat-hint">{_e(t(lang, "pr.vat_hint"))}</p>
  </div>
  <div class="pr-field">
    <label for="pr-ahv">{_e(t(lang, "pr.ahv"))}</label>
    <input id="pr-ahv" name="ahv" type="text" inputmode="decimal" autocomplete="off" aria-describedby="pr-ahv-hint">
    <p class="hint" id="pr-ahv-hint">{_e(t(lang, "pr.ahv_hint"))}</p>
  </div>
  <button type="submit" class="primary" id="pr-run">{_e(t(lang, "pr.run"))}</button>
</form>
</details>
<section id="pr-result" class="pr-result" aria-live="polite" hidden></section>
<p class="hint">{_e(t(lang, "pr.disclaimer"))}</p>
</div>"""
    return _page(
        lang,
        title=f"{title} · Heipy",
        description=t(lang, "pr.lead"),
        main=main,
        base=base,
        path=prereview_path(lang),
        alternates=_same_in_every_lang(prereview_path),
        script=True,
        script_src="/static/prereview.js",
        stylesheet="/static/prereview.css",
    )


def _skill_title(site: Site, lang: str, name: str) -> str:
    entry = site.entry(lang, name)
    return entry.card.title if entry else name


def journey_page(site: Site, lang: str, journey_id: str, base: str) -> str | None:
    journey = site.journey(journey_id)
    if journey is None:
        return None
    title = journeys.text(journey.title, lang)
    steps = []
    for n, step in enumerate(journey.steps, start=1):
        name = _skill_title(site, lang, step.skill)
        steps.append(
            f'<li><a class="card" href="{_e(skill_path(lang, step.skill))}?journey={journey.id}">'
            f'<span class="card-cat">{_e(t(lang, "journey.step", n=n, total=len(journey.steps)))}</span>'
            f'<span class="card-title">{_e(name)}</span>'
            f'<span class="card-desc">{_e(journeys.text(step.why, lang))}</span></a></li>'
        )
    first = journey.steps[0].skill
    main = f"""<header class="skill-head">
  <p class="crumbs"><a href="{catalog_path(lang)}#journeys-title">{_e(t(lang, "journey.title"))}</a></p>
  <h1>{_e(title)}</h1>
  <p class="lead">{_e(journeys.text(journey.intro, lang))}</p>
  <p><a class="button primary" href="{_e(skill_path(lang, first))}?journey={journey.id}">{_e(t(lang, "journey.start"))} →</a></p>
</header>
<section aria-labelledby="steps-title">
  <h2 id="steps-title">{_e(t(lang, "journey.overview"))}</h2>
  <ol class="cards steps">{"".join(steps)}</ol>
</section>"""
    return _page(
        lang,
        title=f"{title} · Heipy",
        description=journeys.text(journey.intro, lang),
        main=main,
        base=base,
        path=journey_path(lang, journey.id),
        alternates=_same_in_every_lang(lambda other: journey_path(other, journey.id)),
        jsonld={
            "@context": "https://schema.org",
            "@type": "HowTo",
            "name": title,
            "description": journeys.text(journey.intro, lang),
            "inLanguage": lang,
            "step": [
                {
                    "@type": "HowToStep",
                    "position": n,
                    "name": _skill_title(site, lang, s.skill),
                    "text": journeys.text(s.why, lang),
                    "url": base + skill_path(lang, s.skill),
                }
                for n, s in enumerate(journey.steps, start=1)
            ],
        },
    )


def embed_page(site: Site, lang: str, name: str) -> str | None:
    """The calculator alone, for an iframe on another site. Not indexed."""
    entry = site.entry(lang, name)
    if entry is None:
        return None
    return f"""<!DOCTYPE html>
<html lang="{lang}" class="embedded">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <meta name="robots" content="noindex">
  <title>{_e(entry.card.title)} · Heipy</title>
  <link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="/static/style.css">
  <script type="module" src="/static/app.js"></script>
</head>
<body class="embed">
  <div id="status" class="visually-hidden" role="status" aria-live="polite"></div>
  <main id="main" tabindex="-1">
    <h1 class="embed-title">{_e(entry.card.title)}</h1>
    <div id="app" data-skill="{_e(name)}" data-lang="{lang}" data-embed="1" data-share="{_e(skill_path(lang, name))}">
      <noscript><p class="notice">{_e(t(lang, "page.noscript"))}</p></noscript>
    </div>
  </main>
  <footer class="embed-foot">
    <p id="privacy">{_e(t(lang, "privacy.default"))}</p>
    <p>{_e(t(lang, "embed.by"))} · <a href="{_e(skill_path(lang, name))}" target="_blank" rel="noopener">{_e(t(lang, "embed.more"))}</a></p>
  </footer>
  <button type="button" id="key-button" hidden>{_e(t(lang, "key.button"))}</button>
  {_key_dialog(lang)}
</body>
</html>
"""


def not_found_page(lang: str, base: str) -> str:
    lang = lang if lang in LANGS else DEFAULT_LANG
    main = (
        f"<h1>{_e(t(lang, 'page.not_found'))}</h1>"
        f'<p><a href="{index_path(lang)}">{_e(t(lang, "land.nav.home"))}</a> · '
        f'<a href="{catalog_path(lang)}">{_e(t(lang, "page.all_skills"))}</a></p>'
    )
    return _page(
        lang,
        title="Heipy",
        description=t(lang, "page.home_lead"),
        main=main,
        base=base,
        path=index_path(lang),
    )


# --------------------------------------------------------------------------- benchmark

BENCH_SEGMENTS = (
    ("correct", "bench.correct"),
    ("abstained", "bench.abstained"),
    ("silent_error", "bench.silent"),
    ("error", "bench.errors"),
)


def _pct(value: float, digits: int = 0) -> str:
    return f"{value * 100:.{digits}f} %"


def _money(value: float, currency: str | None, digits: int = 2) -> str:
    return f"{currency or ''} {value:.{digits}f}".strip()


def _bench_label(lang: str, key: str, value: str) -> str:
    found = t(lang, f"bench.{key}.{value}")
    return found if found != f"bench.{key}.{value}" else value.replace("-", " ").replace("_", " ")


def _mode_label(lang: str, mode: str) -> str:
    return t(lang, {"bare": "bench.without", "heipy": "bench.with"}.get(mode, "bench.explained"))


def _group_label(board: scoreboard.Board, lang: str, g: scoreboard.Group) -> str:
    return f"{board.models.get(g.model, g.model)}, {_mode_label(lang, g.mode)}"


def _bar_text(lang: str, g: scoreboard.Group) -> str:
    if not g.known:
        return t(lang, "bench.bar_correct", correct=_pct(g.rate("correct")))
    return t(
        lang, "bench.bar", correct=_pct(g.rate("correct")), silent=_pct(g.rate("silent_error"), 1)
    )


def _bench_chart(board: scoreboard.Board, lang: str, groups: list[scoreboard.Group]) -> str:
    """Stacked bars, one per model and mode. Decorative for screen readers: the table that
    follows has the same figures. Widths are SVG attributes, so the strict CSP holds."""
    rows = []
    for g in groups:
        x = 0.0
        rects = []
        for outcome, _ in BENCH_SEGMENTS:
            if not g.known and outcome != "correct":
                continue
            width = g.rate(outcome) * 100
            if width > 0:
                rects.append(
                    f'<rect class="seg-{outcome}" x="{x:.2f}" y="0" width="{width:.2f}" height="10"/>'
                )
            x += width
        rows.append(
            f'<li><span class="bench-bar-label">{_e(_group_label(board, lang, g))}'
            f" <strong>{_e(t(lang, 'bench.bar', correct=_pct(g.rate('correct')), silent=_pct(g.rate('silent_error'), 1)))}</strong></span>"
            f'<svg class="bench-bar" viewBox="0 0 100 10" preserveAspectRatio="none" '
            f'focusable="false">{"".join(rects)}</svg></li>'
        )
    legend = "".join(
        f'<li><svg class="swatch" viewBox="0 0 10 10" focusable="false">'
        f'<rect class="seg-{o}" width="10" height="10"/></svg>{_e(t(lang, key))}</li>'
        for o, key in BENCH_SEGMENTS
    )
    return (
        f'<figure class="bench-chart" aria-hidden="true"><ul class="bench-bars">{"".join(rows)}</ul>'
        f'<ul class="bench-legend">{legend}</ul></figure>'
    )


def _set_size(board: scoreboard.Board, g: scoreboard.Group) -> int | None:
    run = board.run(g.run_id)
    task_set = board.set(run.set_id) if run and run.set_id else None
    return task_set.tasks if task_set else None


def _bench_table(
    board: scoreboard.Board, lang: str, groups: list[scoreboard.Group], where: str
) -> str:
    head = "".join(
        f'<th scope="col">{_e(t(lang, k))}</th>'
        for k in (
            "bench.model",
            "bench.correct",
            "bench.silent",
            "bench.abstained",
            "bench.errors",
            "bench.routing",
            "bench.cost",
        )
    )
    body = []
    for g in groups:
        low, high = g.interval
        routing = f"{g.routing['ok']}/{g.routing['checked']}" if g.routing else "–"
        per_task = g.cost / g.tasks if g.tasks else 0.0
        total = _set_size(board, g)
        partial = (
            f'<br><span class="hint">{_e(t(lang, "bench.partial", n=g.tasks, total=total))}</span>'
            if total and g.tasks < total
            else ""
        )
        run = board.run(g.run_id)
        if run is not None and run.independent is False:
            partial += f'<br><span class="hint">{_e(t(lang, "bench.not_independent_short"))}</span>'
        body.append(
            f'<tr><th scope="row">{_e(_group_label(board, lang, g))}{partial}</th>'
            f"<td><strong>{g.correct}/{g.tasks}</strong> ({_e(_pct(g.rate('correct')))})"
            f'<br><span class="hint">{_e(t(lang, "bench.interval", low=_pct(low), high=_pct(high)))}</span></td>'
            + (
                f"<td>{g.outcomes.get('silent_error', 0)} ({_e(_pct(g.rate('silent_error'), 1))})</td>"
                f"<td>{g.outcomes.get('abstained', 0)}</td>"
                if g.known
                else f'<td colspan="2">{_e(t(lang, "bench.not_counted"))}</td>'
            )
            + f"<td>{g.outcomes.get('error', 0)}</td>"
            f"<td>{_e(routing)}</td>"
            f"<td>{_e(_money(g.cost, g.currency))}"
            f'<br><span class="hint">{_e(t(lang, "bench.per_task", cost=_money(per_task, g.currency, 4)))}</span></td></tr>'
        )
    return (
        f'<div class="table-scroll" tabindex="0" role="region" aria-label="{_e(t(lang, "bench.results"))}, {_e(where)}"><table class="data bench-table"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _bench_breakdown(
    board: scoreboard.Board,
    lang: str,
    groups: list[scoreboard.Group],
    attr: str,
    key: str,
    where: str,
) -> str:
    names = sorted({n for g in groups for n in getattr(g, attr)})
    if not names:
        return ""
    head = "".join(f'<th scope="col">{_e(_group_label(board, lang, g))}</th>' for g in groups)
    rows = []
    for name in names:
        cells = []
        for g in groups:
            c = getattr(g, attr).get(name)
            if c is None:
                text = "–"
            elif "silent_errors" in c:
                text = t(
                    lang,
                    "bench.cell",
                    correct=c["correct"],
                    tasks=c["tasks"],
                    silent=c["silent_errors"],
                )
            else:
                text = t(lang, "bench.cell_correct", correct=c["correct"], tasks=c["tasks"])
            cells.append(f"<td>{_e(text)}</td>")
        label = LANG_NAMES.get(name, name) if attr == "by_lang" else _bench_label(lang, key, name)
        rows.append(f'<tr><th scope="row">{_e(label)}</th>{"".join(cells)}</tr>')
    title = t(lang, f"bench.by_{key}")
    return (
        f'<details class="panel bench-detail"><summary>{_e(title)}</summary>'
        f'<div class="table-scroll" tabindex="0" role="region" aria-label="{_e(title)}, {_e(where)}"><table class="data"><caption class="visually-hidden">{_e(title)}</caption>'
        f'<thead><tr><th scope="col">{_e(t(lang, "bench.group"))}</th>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div></details>"
    )


def _bench_worse(board: scoreboard.Board, lang: str, groups: list[scoreboard.Group]) -> str:
    """Negative results, computed: every category, language or task type where a model
    with Heipy got fewer tasks right than the same model alone."""
    lines = []
    for model in dict.fromkeys(g.model for g in groups):
        bare = next((g for g in groups if g.model == model and g.mode == "bare"), None)
        for tool in (g for g in groups if g.model == model and g.mode != "bare"):
            if bare is None or bare.tasks != tool.tasks:
                continue
            pairs = [("all", "", bare.correct, tool.correct, bare.tasks)]
            for attr, key in (
                ("by_category", "category"),
                ("by_lang", "lang"),
                ("by_expect", "expect"),
            ):
                for name, cell in getattr(tool, attr).items():
                    other = getattr(bare, attr).get(name)
                    if other and other["tasks"] == cell["tasks"]:
                        label = (
                            LANG_NAMES.get(name, name)
                            if attr == "by_lang"
                            else _bench_label(lang, key, name)
                        )
                        pairs.append(
                            (attr, label, other["correct"], cell["correct"], cell["tasks"])
                        )
            for _, label, without, with_, tasks in pairs:
                if with_ < without:
                    lines.append(
                        t(
                            lang,
                            "bench.worse_line",
                            model=_group_label(board, lang, tool),
                            what=label or t(lang, "bench.all_tasks"),
                            with_=f"{with_}/{tasks}",
                            without=f"{without}/{tasks}",
                        )
                    )
    if not lines:
        return ""
    items = "".join(f"<li>{_e(line)}</li>" for line in lines)
    return f'<div class="notice warn"><p><strong>{_e(t(lang, "bench.worse_title"))}</strong></p><ul>{items}</ul></div>'


def _bench_set(
    board: scoreboard.Board, lang: str, task_set: scoreboard.TaskSet, *, open_: bool = False
) -> str:
    """One task set, folded unless it is the headline (the page stays short for readers)."""
    groups = board.latest(task_set.id)
    anchor = f"set-{task_set.id}"
    title = scoreboard.text(task_set.title, lang)
    if not groups:
        return (
            f'<section class="bench-set" aria-labelledby="{anchor}"><h2 id="{anchor}">{_e(title)}</h2>'
            f"<p>{_e(scoreboard.text(task_set.note, lang))}</p>"
            f'<p class="notice">{_e(t(lang, "bench.no_results"))}</p></section>'
        )
    runs = [r for rid in dict.fromkeys(g.run_id for g in groups) if (r := board.run(rid))]
    flags = {bool(r.independent) for r in runs}
    badge_key = (
        "bench.mixed"
        if len(flags) > 1
        else "bench.independent"
        if True in flags
        else "bench.not_independent"
    )
    badge = f'<p class="notice {"ok" if badge_key == "bench.independent" else "warn"}">{_e(t(lang, badge_key))}</p>'
    meta = "".join(
        "<li>"
        + _e(
            t(
                lang,
                "bench.run_meta",
                id=r.run_id,
                date=r.started_at.date().isoformat(),
                version=r.heipy_version or "?",
                data=r.data_mode or "?",
                hash=r.sha256[:12],
            )
        )
        + "</li>"
        for r in runs
    )
    return f"""<details class="bench-set" id="{anchor}"{" open" if open_ else ""}>
  <summary><h2>{_e(title)}</h2></summary>
  <p>{_e(scoreboard.text(task_set.note, lang))}</p>
  {badge}
  {_bench_chart(board, lang, groups)}
  {_bench_table(board, lang, groups, title)}
  {_bench_worse(board, lang, groups)}
  {_bench_breakdown(board, lang, groups, "by_category", "category", title)}
  {_bench_breakdown(board, lang, groups, "by_lang", "lang", title)}
  {_bench_breakdown(board, lang, groups, "by_expect", "expect", title)}
  <ul class="hint bench-meta">{meta}</ul>
</details>"""


def _bench_history(board: scoreboard.Board, lang: str) -> str:
    rows = []
    for r in board.runs:
        task_set = board.set(r.set_id) if r.set_id else None
        name = scoreboard.text(task_set.title, lang) if task_set else t(lang, "bench.unknown_set")
        what = ", ".join(_group_label(board, lang, g) for g in r.groups)
        if r.excluded:
            status = t(lang, "bench.excluded", reason=scoreboard.text(r.excluded, lang))
        elif r.independent:
            status = t(lang, "bench.independent_short")
        elif r.independent is False:
            status = t(lang, "bench.not_independent_short")
        else:
            status = "–"
        rows.append(
            f"<tr><td>{_e(r.started_at.date().isoformat())}</td><td><code>{_e(r.run_id)}</code></td>"
            f"<td>{_e(name)}</td><td>{_e(what)}</td><td>{_e(status)}</td></tr>"
        )
    head = "".join(
        f'<th scope="col">{_e(t(lang, k))}</th>'
        for k in ("bench.date", "bench.run", "bench.set", "bench.group", "bench.status")
    )
    return (
        f'<div class="table-scroll" tabindex="0" role="region" aria-label="{_e(t(lang, "bench.results"))}, {_e(t(lang, "bench.history"))}"><table class="data"><thead><tr>{head}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _bench_key_figures(board: scoreboard.Board, lang: str, task_set: scoreboard.TaskSet) -> str:
    """The headline in one sentence per model: without and with Heipy."""
    groups = board.latest(task_set.id)
    lines = []
    for model in dict.fromkeys(g.model for g in groups):
        bare = next((g for g in groups if g.model == model and g.mode == "bare"), None)
        tool = next((g for g in groups if g.model == model and g.mode != "bare"), None)
        if bare is None or tool is None:
            continue
        lines.append(
            "<li>"
            + _e(
                t(
                    lang,
                    "bench.key_line",
                    model=board.models.get(model, model),
                    before=_pct(bare.rate("correct")),
                    after=_pct(tool.rate("correct")),
                    sbefore=_pct(bare.rate("silent_error"), 1),
                    safter=_pct(tool.rate("silent_error"), 1),
                )
            )
            + "</li>"
        )
    if not lines:
        return ""
    return (
        f'<section class="panel bench-key" aria-labelledby="bench-key">'
        f'<h2 id="bench-key">{_e(t(lang, "bench.key_title", set=scoreboard.text(task_set.title, lang)))}</h2>'
        f'<ul>{"".join(lines)}</ul><p><a href="#set-{_e(task_set.id)}">{_e(t(lang, "bench.details"))}</a></p></section>'
    )


def benchmarks_page(board: scoreboard.Board, lang: str, base: str) -> str:
    """Benchmark results by task set, model and mode, from the committed run summaries
    (`heipy.scoreboard`): accuracy with its interval, silent errors, abstentions, cost,
    breakdowns by category, language and task type, caveats and every run."""
    title = t(lang, "bench.title")
    updated = board.updated
    headline = board.headline()
    sets_with_runs = [s for s in board.sets if board.runs_of(s.id)]
    shown = [s for s in board.sets if s in sets_with_runs or s.order <= 2]
    toc = "".join(
        f'<li><a href="#set-{_e(s.id)}">{_e(scoreboard.text(s.title, lang))}</a></li>'
        for s in shown
    )
    caveats = "".join(f"<li>{_e(t(lang, f'bench.caveat{i}'))}</li>" for i in range(1, 7))
    terms = "".join(
        f"<dt>{_e(t(lang, k))}</dt><dd>{_e(t(lang, k + '_hint'))}</dd>"
        for k in ("bench.correct", "bench.silent", "bench.abstained", "bench.errors")
    )
    head_note = (
        f'<p class="hint">{_e(t(lang, "bench.updated", date=updated.date().isoformat()))}'
        + (
            f" · {_e(t(lang, 'bench.headline', set=scoreboard.text(headline.title, lang)))}"
            if headline
            else ""
        )
        + "</p>"
        if updated
        else f'<p class="notice">{_e(t(lang, "bench.no_results"))}</p>'
    )
    main = f"""<header class="skill-head">
  <p class="crumbs"><a href="{catalog_path(lang)}">{_e(t(lang, "page.all_skills"))}</a></p>
  <h1>{_e(title)}</h1>
  <p class="lead">{_e(t(lang, "bench.lead"))}</p>
  {head_note}
</header>
{_bench_key_figures(board, lang, headline) if headline else ""}
<details class="panel">
  <summary><h2 id="bench-terms">{_e(t(lang, "bench.terms"))}</h2></summary>
  <dl class="bench-terms">{terms}</dl>
</details>
<nav class="panel" aria-labelledby="bench-toc"><h2 id="bench-toc">{_e(t(lang, "bench.sets"))}</h2><ul>{toc}</ul></nav>
{"".join(_bench_set(board, lang, s, open_=headline is not None and s.id == headline.id) for s in shown)}
<section class="panel" aria-labelledby="bench-caveats">
  <h2 id="bench-caveats">{_e(t(lang, "bench.caveats"))}</h2>
  <ul>{caveats}</ul>
</section>
<section aria-labelledby="bench-history">
  <h2 id="bench-history">{_e(t(lang, "bench.history"))}</h2>
  {_bench_history(board, lang)}
</section>"""
    return _page(
        lang,
        title=f"{title} · Heipy",
        description=t(lang, "bench.lead"),
        main=main,
        base=base,
        path=benchmarks_path(lang),
        alternates=_same_in_every_lang(benchmarks_path),
        jsonld={
            "@context": "https://schema.org",
            "@type": "Dataset",
            "name": title,
            "description": t(lang, "bench.lead"),
            "url": base + benchmarks_path(lang),
            "inLanguage": lang,
            "isAccessibleForFree": True,
            **({"dateModified": updated.date().isoformat()} if updated else {}),
        },
    )


# --------------------------------------------------------------------------- crawlers


def sitemap(site: Site, base: str) -> str:
    """Every page in every language, with its translations (xhtml:link alternates)."""

    def url(make: Callable[[str], str]) -> Iterable[str]:
        alts = "".join(
            f'<xhtml:link rel="alternate" hreflang="{o}" href="{_e(base + make(o))}"/>'
            for o in LANGS
        )
        for lang in LANGS:
            yield f"<url><loc>{_e(base + make(lang))}</loc>{alts}</url>"

    urls: list[str] = [*url(index_path), *url(catalog_path), *url(creator_path)]
    urls += url(benchmarks_path)
    urls += url(prereview_path)
    for slug in INFO_PAGES:
        urls += url(lambda lang, slug=slug: info_path(lang, slug))  # type: ignore[misc]
    for j in site.journeys:
        urls += url(lambda lang, j=j: journey_path(lang, j.id))  # type: ignore[misc]
    for e in site.entries(DEFAULT_LANG):
        urls += url(lambda lang, n=e.skill.name: skill_path(lang, n))  # type: ignore[misc]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(urls) + "\n</urlset>\n"
    )


def robots(base: str) -> str:
    return f"User-agent: *\nAllow: /\nDisallow: /embed/\nSitemap: {base}/sitemap.xml\n"


__all__ = [
    "LANGS",
    "Entry",
    "benchmarks_page",
    "Site",
    "creator_page",
    "embed_page",
    "catalog_page",
    "journey_page",
    "not_found_page",
    "robots",
    "sitemap",
    "skill_page",
    "t",
]
