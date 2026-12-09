"""The home page and the pages about the project: manifesto, business, research,
developers, support, roadmap, FAQ, and the contact form they share.

Text comes from `web/static/i18n.json` (keys `land.*`, `man.*`, `biz.*`, `res.*`, `dev.*`,
`sup.*`, `road.*`, `faq.*`, `contact.*`). The only figure, the benchmark line of the home
page, is read from the committed benchmark summaries (`heipy.scoreboard`): no result is
written by hand.
"""

from __future__ import annotations

from heipy import scoreboard
from heipy.pages import (
    AUDIENCE_OF,
    AUDIENCES,
    INFO_PAGES,
    LANGS,
    Site,
    _e,
    _page,
    _pct,
    benchmarks_path,
    catalog_path,
    category_label,
    creator_path,
    index_path,
    info_path,
    skill_path,
    t,
)

GITHUB = "https://github.com/louishacks/heipy"
EXAMPLES = (
    "swiss-payroll",
    "swiss-vat",
    "swiss-notice-period",
    "swiss-working-days",
    "lab-solutions",
    "iban-check",
)
COMMITMENTS = ("sovereign", "privacy", "open", "reliable", "inclusive", "swiss")
COMMITMENT_NAMES = {
    "sovereign": "Sovereign by Design",
    "privacy": "Privacy by Design",
    "open": "Open by Design",
    "reliable": "Reliable by Design",
    "inclusive": "Inclusive by Design",
    "swiss": "Swiss by Design",
}
BUSINESS_SKILLS = (
    "swiss-payroll-batch",
    "swiss-vat-return",
    "swiss-closing-entries",
    "audit-sample",
)
SCIENCE_SKILLS = (
    "equation-solver",
    "calculus",
    "physics-formulas",
    "lab-solutions",
    "dna-sequence",
    "statistical-analysis",
    "probability",
    "measurement-uncertainty",
)
# Which page each contact topic comes from, to link back after sending.
TOPIC_PAGE = {"business": "business", "research": "research", "support": "support"}


def _alternates(slug: str) -> dict[str, str]:
    return {lang: info_path(lang, slug) for lang in LANGS}


def _skill_links(site: Site, lang: str, names: tuple[str, ...]) -> str:
    items = []
    for name in names:
        entry = site.entry(lang, name)
        if entry is None:
            continue
        items.append(
            f'<li><a class="pick" href="{skill_path(lang, name)}"><span class="pick-title">'
            f'{_e(entry.card.title)}</span><span class="pick-desc">{_e(entry.card.description)}'
            "</span></a></li>"
        )
    return f'<ul class="picks related">{"".join(items)}</ul>'


def _commitments(lang: str, level: int = 2) -> str:
    h = f"h{level + 1}"
    items = "".join(
        f'<li class="commit"><{h}>{COMMITMENT_NAMES[c]}</{h}><p>{_e(t(lang, f"land.commit.{c}"))}</p></li>'
        for c in COMMITMENTS
    )
    return f'<ul class="commits">{items}</ul>'


def bench_line(board: scoreboard.Board, lang: str) -> str:
    """The headline result for Apertus: correct answers without and with Heipy on the
    headline task set. Empty when no such run is committed."""
    task_set = board.headline()
    if task_set is None:
        return ""
    groups = board.latest(task_set.id)
    for model in dict.fromkeys(g.model for g in groups):
        if "apertus" not in model.lower():
            continue
        bare = next((g for g in groups if g.model == model and g.mode == "bare"), None)
        tool = next((g for g in groups if g.model == model and g.mode != "bare"), None)
        if bare and tool:
            return t(
                lang,
                "land.how.figure",
                n=task_set.tasks,
                model=board.models.get(model, model),
                before=_pct(bare.rate("correct")),
                after=_pct(tool.rate("correct")),
            )
    return ""


def home_page(site: Site, board: scoreboard.Board, lang: str, base: str) -> str:
    entries = site.entries(lang)
    examples = []
    for name in EXAMPLES:
        entry = site.entry(lang, name)
        if entry is None:
            continue
        examples.append(
            f'<li><a class="card" href="{skill_path(lang, name)}"><span class="card-cat">'
            f'{_e(entry.card.title)}</span><span class="card-title">{_e(t(lang, f"land.ex.{name}"))}'
            "</span></a></li>"
        )
    counts: dict[str, int] = {a: 0 for a in AUDIENCES}
    cats: dict[str, set[str]] = {a: set() for a in AUDIENCES}
    for e in entries:
        cat = e.card.category or "other"
        audience = AUDIENCE_OF.get(cat, "tools")
        counts[audience] += 1
        cats[audience].add(category_label(lang, cat))
    audiences = "".join(
        f'<li><a class="card" href="{catalog_path(lang)}#aud-{a}"><span class="card-cat">'
        f'{_e(t(lang, "land.skills.count", n=counts[a]))}</span><span class="card-title">'
        f'{_e(t(lang, f"audience.{a}"))}</span><span class="card-desc">'
        f"{_e(', '.join(sorted(cats[a])))}</span></a></li>"
        for a in AUDIENCES
        if counts[a]
    )
    steps = "".join(
        f'<li><span class="step-n" aria-hidden="true">{i}</span><h3>{_e(t(lang, f"land.how.{i}.title"))}</h3>'
        f"<p>{_e(t(lang, f'land.how.{i}.text'))}</p></li>"
        for i in (1, 2, 3)
    )
    figure = bench_line(board, lang)
    figure_html = f'<p class="figure">{_e(figure)}</p>' if figure else ""
    who = "".join(
        f'<li><a class="card" href="{info_path(lang, slug)}"><span class="card-title">'
        f'{_e(t(lang, f"land.who.{slug}.title"))}</span><span class="card-desc">'
        f"{_e(t(lang, f'land.who.{slug}.text'))}</span></a></li>"
        for slug in ("business", "research", "developers")
    )
    join = "".join(
        f'<li><a class="card" href="{_e(href)}"><span class="card-title">'
        f'{_e(t(lang, f"land.join.{key}.title"))}</span><span class="card-desc">'
        f"{_e(t(lang, f'land.join.{key}.text'))}</span></a></li>"
        for key, href in (
            ("creator", creator_path(lang)),
            ("code", GITHUB),
            ("support", info_path(lang, "support")),
        )
    )
    pillars = "".join(
        f"<li>{_e(t(lang, f'land.pillar.{p}'))}</li>" for p in ("model", "hosting", "law")
    )
    title = t(lang, "land.title")
    main = f"""<section class="hero landing-hero" aria-labelledby="hero-title">
  <div class="hero-logo"><img src="/static/logo.webp" width="960" height="480" alt="{_e(t(lang, "land.logo_alt"))}" fetchpriority="high"></div>
  <div class="hero-text">
  <h1 id="hero-title">{_e(title)}</h1>
  <p class="lead">{_e(t(lang, "land.lead"))}</p>
  <ul class="pillars" aria-label="{_e(t(lang, "land.pillars"))}">{pillars}</ul>
  <form class="ask" action="/" method="get">
    <input type="hidden" name="lang" value="{lang}">
    <label for="ask-input" class="ask-label">{_e(t(lang, "page.ask_label"))}</label>
    <div class="ask-row">
      <textarea id="ask-input" name="q" rows="2" maxlength="4000" required aria-describedby="ask-hint" placeholder="{_e(t(lang, "home.placeholder"))}"></textarea>
      <button type="submit" class="primary">{_e(t(lang, "page.ask_button"))}</button>
    </div>
    <p id="ask-hint" class="hint">{_e(t(lang, "page.ask_hint"))}</p>
  </form>
  <p><a class="button" href="{catalog_path(lang)}">{_e(t(lang, "land.explore"))}</a></p>
  </div>
</section>
<section class="band" aria-labelledby="examples-title">
  <h2 id="examples-title">{_e(t(lang, "land.examples.title"))}</h2>
  <p class="hint">{_e(t(lang, "land.examples.lead"))}</p>
  <ul class="cards">{"".join(examples)}</ul>
</section>
<section class="band" aria-labelledby="how-title">
  <h2 id="how-title">{_e(t(lang, "land.how.title"))}</h2>
  <ol class="steps">{steps}</ol>
  {figure_html}
  <p><a href="{benchmarks_path(lang)}">{_e(t(lang, "land.how.link"))}</a></p>
</section>
<section class="band" aria-labelledby="skills-title">
  <h2 id="skills-title">{_e(t(lang, "land.skills.title"))}</h2>
  <p class="hint">{_e(t(lang, "land.skills.lead", n=len(entries)))}</p>
  <ul class="cards">{audiences}</ul>
  <p class="more-link"><a href="{catalog_path(lang)}">{_e(t(lang, "land.skills.all"))}</a></p>
</section>
<section class="band mission" aria-labelledby="mission-title">
  <h2 id="mission-title">{_e(t(lang, "land.mission.title"))}</h2>
  <p class="mission-lead">{_e(t(lang, "land.mission.lead"))}</p>
  <p>{_e(t(lang, "land.mission.p1"))}</p>
  <p>{_e(t(lang, "land.mission.p2"))}</p>
  <p>{_e(t(lang, "land.mission.p3"))}</p>
  <p><a href="{info_path(lang, "manifesto")}">{_e(t(lang, "land.mission.link"))}</a></p>
</section>
<section class="band" aria-labelledby="commit-title">
  <h2 id="commit-title">{_e(t(lang, "land.commit.title"))}</h2>
  {_commitments(lang)}
</section>
<section class="band" aria-labelledby="who-title">
  <h2 id="who-title">{_e(t(lang, "land.who.title"))}</h2>
  <ul class="cards">{who}</ul>
</section>
<section class="band" aria-labelledby="join-title">
  <h2 id="join-title">{_e(t(lang, "land.join.title"))}</h2>
  <ul class="cards">{join}</ul>
  <p class="hint">{_e(t(lang, "land.independent"))}</p>
</section>"""
    return _page(
        lang,
        title=f"Heipy · {title}",
        description=t(lang, "land.lead"),
        main=main,
        base=base,
        path=index_path(lang),
        alternates={lang_: index_path(lang_) for lang_ in LANGS},
        jsonld={
            "@context": "https://schema.org",
            "@type": "WebSite",
            "name": "Heipy",
            "url": base + index_path(lang),
            "inLanguage": lang,
            "description": t(lang, "land.lead"),
        },
    )


# --------------------------------------------------------------------------- info pages


def contact_form(lang: str, topic: str, enabled: bool) -> str:
    if not enabled:
        return f'<p class="notice">{_e(t(lang, "contact.off"))}</p>'

    def field(name: str, label: str, kind: str, auto: str, required: bool = True) -> str:
        req = " required" if required else ""
        return (
            f'<label for="c-{name}">{_e(t(lang, f"contact.{label}"))}</label>'
            f'<input id="c-{name}" name="{name}" type="{kind}" autocomplete="{auto}"{req}>'
        )

    return f"""<form class="panel contact" action="/{lang}/contact" method="post">
  <input type="hidden" name="topic" value="{_e(topic)}">
  {field("name", "name", "text", "name")}
  {field("email", "email", "email", "email")}
  {field("organisation", "org", "text", "organization", required=False)}
  <label for="c-message">{_e(t(lang, "contact.message"))}</label>
  <textarea id="c-message" name="message" rows="6" minlength="10" maxlength="5000" required></textarea>
  <div class="trap" aria-hidden="true"><label for="c-website">{_e(t(lang, "contact.trap"))}</label><input id="c-website" name="website" type="text" tabindex="-1" autocomplete="off"></div>
  <p class="hint">{_e(t(lang, "contact.privacy"))}</p>
  <button type="submit" class="primary">{_e(t(lang, "contact.send"))}</button>
</form>"""


def _info(lang: str, slug: str, base: str, title: str, lead: str, body: str) -> str:
    main = f"""<header class="skill-head">
  <p class="crumbs"><a href="{index_path(lang)}">{_e(t(lang, "land.nav.home"))}</a></p>
  <h1>{_e(title)}</h1>
  <p class="lead">{_e(lead)}</p>
</header>
{body}"""
    return _page(
        lang,
        title=f"{title} · Heipy",
        description=lead,
        main=main,
        base=base,
        path=info_path(lang, slug),
        alternates=_alternates(slug),
    )


def _section(id_: str, title: str, body: str) -> str:
    return f'<section class="band" aria-labelledby="{id_}"><h2 id="{id_}">{_e(title)}</h2>{body}</section>'


def _contact_section(lang: str, topic: str, enabled: bool, title_key: str = "contact.title") -> str:
    return _section("contact-title", t(lang, title_key), contact_form(lang, topic, enabled))


def manifesto_page(lang: str, base: str) -> str:
    principles = "".join(
        f"<li><h3>{_e(t(lang, f'man.pr{i}.title'))}</h3><p>{_e(t(lang, f'man.pr{i}.text'))}</p></li>"
        for i in range(1, 6)
    )
    body = (
        '<article class="prose">'
        + "".join(f"<p>{_e(t(lang, f'man.p{i}'))}</p>" for i in (1, 2, 3))
        + _section(
            "principles-title",
            t(lang, "man.principles"),
            f'<p>{_e(t(lang, "man.principles.lead"))}</p><ol class="principles">{principles}</ol>',
        )
        + _section("commit-title", t(lang, "land.commit.title"), _commitments(lang))
        + f"<p>{_e(t(lang, 'man.p4'))}</p><p>{_e(t(lang, 'man.p5'))}</p>"
        + f'<p class="sign">{_e(t(lang, "man.sign"))}</p>'
        + f'<p class="hint">{_e(t(lang, "land.independent"))}</p></article>'
    )
    return _info(lang, "manifesto", base, t(lang, "man.title"), t(lang, "man.h1"), body)


def business_page(site: Site, lang: str, base: str, contact: bool) -> str:
    def plan(key: str, n: int) -> str:
        items = "".join(f"<li>{_e(t(lang, f'biz.{key}.{i}'))}</li>" for i in range(1, n + 1))
        return (
            f'<li class="plan"><h3>{_e(t(lang, f"biz.{key}.name"))}</h3>'
            f'<p class="price">{_e(t(lang, f"biz.{key}.price"))}</p><ul>{items}</ul></li>'
        )

    body = (
        _section("uses-title", t(lang, "biz.uses"), _skill_links(site, lang, BUSINESS_SKILLS))
        + _section("plans-title", t(lang, "biz.plans"),
                   f'<ul class="plans">{plan("free", 3)}{plan("pro", 4)}</ul>')
        + _contact_section(lang, "business", contact, "biz.contact")
    )  # fmt: skip
    return _info(lang, "business", base, t(lang, "biz.title"), t(lang, "biz.lead"), body)


def research_page(site: Site, lang: str, base: str, contact: bool) -> str:
    cite = f"Heipy, open-source software (Apache-2.0), {GITHUB}, version …, accessed …"
    body = (
        _section("sci-title", t(lang, "res.skills"), _skill_links(site, lang, SCIENCE_SKILLS))
        + _section("method-title", t(lang, "res.method.title"),
                   f'<p>{_e(t(lang, "res.method.text"))}</p>'
                   f'<p><a href="{benchmarks_path(lang)}">{_e(t(lang, "land.how.link"))}</a></p>')
        + _section("cite-title", t(lang, "res.cite.title"),
                   f'<p>{_e(t(lang, "res.cite.text"))}</p><pre class="code" tabindex="0"><code>{_e(cite)}</code></pre>')
        + _section("partner-title", t(lang, "res.partner.title"),
                   f'<p>{_e(t(lang, "res.partner.text"))}</p>{contact_form(lang, "research", contact)}')
    )  # fmt: skip
    return _info(lang, "research", base, t(lang, "res.title"), t(lang, "res.lead"), body)


def developers_page(lang: str, base: str) -> str:
    server = base or "https://heipy.ch"
    api = (
        f"curl -X POST {server}/skills/swiss-vat/run \\\n"
        "  -H 'Content-Type: application/json' \\\n"
        '  -d \'{"values": {"operation": "add_vat", "amount": 1200}, "explain": false}\''
    )
    widget = (
        f'<script src="{server}/static/widget.js"\n'
        f'        data-skill="swiss-payroll" data-lang="{lang}" async></script>'
    )
    sdk = (
        "from heipy import Runtime\n\n"
        "runtime = Runtime.from_env()\n"
        'result = runtime.run_skill_sync("financial-calculator", {\n'
        '    "operation": "compound_interest", "principal": 10000,\n'
        '    "annual_rate": 0.05, "years": 20}, explain=False)\n'
        "print(result.data, result.sources)"
    )

    def code(text: str) -> str:
        return f'<pre class="code" tabindex="0"><code>{_e(text)}</code></pre>'

    body = (
        _section("api-title", t(lang, "dev.api.title"),
                 f'<p>{_e(t(lang, "dev.api.text"))}</p>{code(api)}'
                 f'<p><a href="/docs">{_e(t(lang, "dev.api.link"))}</a></p>')
        + _section("widget-title", t(lang, "dev.widget.title"),
                   f'<p>{_e(t(lang, "dev.widget.text"))}</p>{code(widget)}')
        + _section("sdk-title", t(lang, "dev.sdk.title"), f'<p>{_e(t(lang, "dev.sdk.text"))}</p>{code(sdk)}')
        + _section("limits-title", t(lang, "dev.limits.title"), f'<p>{_e(t(lang, "dev.limits.text"))}</p>')
        + f'<p class="more-link"><a href="{GITHUB}">{_e(t(lang, "dev.github"))}</a></p>'
    )  # fmt: skip
    return _info(lang, "developers", base, t(lang, "dev.title"), t(lang, "dev.lead"), body)


def support_page(lang: str, base: str, contact: bool) -> str:
    body = _contact_section(lang, "support", contact)
    return _info(lang, "support", base, t(lang, "sup.title"), t(lang, "sup.lead"), body)


ROADMAP = {"done": 4, "now": 2, "next": 2}


def roadmap_page(lang: str, base: str) -> str:
    body = "".join(
        _section(
            f"road-{part}",
            t(lang, f"road.{part}"),
            "<ul>"
            + "".join(f"<li>{_e(t(lang, f'road.{part}.{i}'))}</li>" for i in range(1, n + 1))
            + "</ul>",
        )
        for part, n in ROADMAP.items()
    )
    return _info(lang, "roadmap", base, t(lang, "road.title"), t(lang, "road.lead"), body)


FAQ_COUNT = 7


def faq_page(lang: str, base: str) -> str:
    items = "".join(
        f'<details class="panel faq"><summary><h2>{_e(t(lang, f"faq.q{i}"))}</h2></summary>'
        f"<p>{_e(t(lang, f'faq.a{i}'))}</p></details>"
        for i in range(1, FAQ_COUNT + 1)
    )
    return _info(lang, "faq", base, t(lang, "faq.title"), t(lang, "land.lead"), items)


def contact_result_page(lang: str, base: str, topic: str, outcome: str) -> str:
    """After a form post: `sent`, `invalid` or `failed`."""
    page = TOPIC_PAGE.get(topic, "support")
    title = t(lang, "contact.sent.title" if outcome == "sent" else "contact.error.title")
    text = t(lang, "contact.sent.text" if outcome == "sent" else f"contact.error.{outcome}")
    main = (
        f'<h1>{_e(title)}</h1><p role="status">{_e(text)}</p>'
        f'<p><a href="{info_path(lang, page)}">{_e(t(lang, "contact.back"))}</a></p>'
    )
    return _page(lang, title=f"{title} · Heipy", description=text, main=main, base=base,
                 path=f"/{lang}/contact")  # fmt: skip


def info_page(site: Site, lang: str, slug: str, base: str, contact: bool) -> str | None:
    if slug not in INFO_PAGES:
        return None
    if slug == "manifesto":
        return manifesto_page(lang, base)
    if slug == "business":
        return business_page(site, lang, base, contact)
    if slug == "research":
        return research_page(site, lang, base, contact)
    if slug == "developers":
        return developers_page(lang, base)
    if slug == "support":
        return support_page(lang, base, contact)
    if slug == "roadmap":
        return roadmap_page(lang, base)
    return faq_page(lang, base)
