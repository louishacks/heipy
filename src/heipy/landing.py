"""The home page and the pages about the project: manifesto, business, research,
developers, support, roadmap, FAQ, and the contact form they share.

Text comes from `web/static/i18n.json` (keys `land.*`, `man.*`, `biz.*`, `res.*`, `dev.*`,
`sup.*`, `road.*`, `faq.*`, `contact.*`). The only figure, the benchmark line of the home
page, is read from the committed benchmark summaries (`heipy.scoreboard`): no result is
written by hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

from heipy import catalog, scoreboard
from heipy.landing_art import (
    AUDIENCE_COLOURS,
    bars,
    donut,
    icon,
    network,
    pipeline,
    scene,
    steps_stairs,
    swiss_cube,
)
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
    prereview_path,
    skill_path,
    t,
)

if TYPE_CHECKING:
    from heipy.runtime import Runtime

GITHUB = "https://github.com/louishacks/heipy"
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
# Fiduciary work first (Louis, 2026-12-18): the chat suggestions and the band under the hero.
CHAT_SUGGESTIONS = (
    "swiss-vat-return",
    "swiss-payroll-batch",
    "swiss-closing-entries",
    "invoice-check",
    "swiss-shareholder-loan-interest",
)
FIDUCIARY_GROUPS = (
    ("vat", "vat", ("swiss-vat-return", "swiss-vat-reconciliation", "swiss-vat")),
    ("payroll", "payroll", ("swiss-payroll-batch", "swiss-payroll-reconciliation", "payslip-check")),
    ("closing", "company", (
        "swiss-closing-review", "swiss-closing-entries", "swiss-annual-accounts",
        "swiss-depreciation", "swiss-profit-allocation", "swiss-shareholder-loan-interest",
    )),
    ("checks", "reliable", (
        "invoice-check", "qr-payment-reconciliation", "audit-journal-tests",
        "audit-analytical-review", "audit-sample", "swiss-capital-loss",
    )),
)  # fmt: skip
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


# Inputs of the home page examples: run once by the API, deterministic, no model call.
# Twelve cases picked for reach and for what only Heipy does, one audience each.
EXAMPLE_INPUTS: dict[str, dict[str, Any]] = {
    "swiss-pension-estimate": {"average_income": 60000, "year": 2027},
    "swiss-payroll": {"gross_salary": 6500, "age": 40, "year": 2026},
    "swiss-rent-adjustment": {"net_rent": 1850, "basis_rate": 0.0175, "date": "2026-12-01"},
    "swiss-vat-return": {
        "period_start": "2026-01-01", "period_end": "2026-03-31", "turnover": 400000,
        "normal": 350000, "reduced": 50000, "input_materials": 14500,
    },
    "swiss-lamal-deductible": {
        "options": [{"deductible": 300, "premium": 5000}, {"deductible": 2500, "premium": 3700}],
        "expected_costs": 1000,
    },
    "lab-solutions": {
        "operation": "molarity", "formula": "NaCl",
        "concentration": {"value": 0.15, "unit": "M"}, "volume": {"value": 500, "unit": "mL"},
    },
    "swiss-family-allowances": {
        "canton": "VD", "year": 2026,
        "children": [{"age": 17, "in_training": True}, {"age": 9}, {"age": 4}],
    },
    "swiss-late-interest": {"amount": 12000, "start": "2026-03-01", "end": "2026-08-31"},
    "swiss-mortgage-affordability": {"price": 1000000, "equity": 250000, "gross_income": 180000},
    "swiss-notice-period": {"employment_start": "2022-03-01", "notice_received": "2027-01-15"},
    "swiss-pillar-3a": {"year": 2027, "has_pension_fund": True, "marginal_tax_rate": 0.25},
    "swiss-shareholder-loan-interest": {
        "year": 2026, "loan": "to_shareholder", "amount": 200000, "rate_charged": 0.0025,
    },
}  # fmt: skip
# Per example: icon, audience (colour) and the segment shown on the card.
EXAMPLE_LOOK = {
    "swiss-pension-estimate": ("pension", "people", "retirement"),
    "swiss-payroll": ("payroll", "business", "employers"),
    "swiss-rent-adjustment": ("rent", "people", "tenants"),
    "swiss-vat-return": ("vat", "business", "fiduciaries"),
    "swiss-lamal-deductible": ("health", "people", "health"),
    "lab-solutions": ("lab", "sciences", "science"),
    "swiss-family-allowances": ("family", "people", "families"),
    "swiss-late-interest": ("interest", "business", "smes"),
    "swiss-mortgage-affordability": ("house", "people", "buyers"),
    "swiss-notice-period": ("notice", "people", "employees"),
    "swiss-pillar-3a": ("savings", "people", "savings"),
    "swiss-shareholder-loan-interest": ("company", "business", "companies"),
}
# Business cases first: fiduciary work is put forward for now.
EXAMPLES = tuple(sorted(EXAMPLE_INPUTS, key=lambda n: EXAMPLE_LOOK[n][1] != "business"))


@dataclass(frozen=True)
class Answer:
    """What a home page example shows: the computed figure, and how many sources."""

    data: dict[str, Any]
    sources: int


def example_answers(runtime: Runtime) -> dict[str, Answer]:
    """Runs each example skill once, without any model. A failing example is left out
    (its card then shows the question alone)."""
    out = {}
    for name, inputs in EXAMPLE_INPUTS.items():
        try:
            result = runtime.run_skill_sync(name, inputs, explain=False)
        except Exception:  # noqa: S112 - a missing skill or tool must not take the home page down
            continue
        if result.status == "success" and isinstance(result.data, dict):
            out[name] = Answer(result.data, len(result.sources))
    return out


def _chf(value: float) -> str:
    return f"{value:,.2f}".replace(",", "'")


def _date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def answer_text(lang: str, name: str, answer: Answer) -> tuple[str, str] | None:
    """The big figure and the line under it, in the page's language."""
    d = answer.data
    key = f"land.ans.{name}"
    if name == "swiss-pension-estimate":
        return f"CHF {_chf(d['ahv_monthly'])}", t(lang, key)
    if name == "swiss-payroll":
        return f"CHF {_chf(d['net_per_salary'])}", t(lang, key)
    if name == "swiss-rent-adjustment":
        return f"CHF {_chf(d['new_rent'])}", t(lang, key, less=_chf(abs(d["change_amount"])))
    if name == "swiss-vat-return":
        return f"CHF {_chf(d['payable'])}", t(lang, key, date=_date(str(d["due_date"])))
    if name == "swiss-lamal-deductible":
        return f"CHF {d['best_deductible']:,}".replace(",", "'"), t(
            lang, key, total=_chf(d["best_total"])
        )
    if name == "lab-solutions":
        return f"{d['magnitude']:.2f} {d['unit']}", t(lang, key)
    if name == "swiss-family-allowances":
        return f"CHF {_chf(d['monthly_total'])}", t(lang, key)
    if name == "swiss-late-interest":
        return f"CHF {_chf(d['interest'])}", t(lang, key, days=d["days"])
    if name == "swiss-mortgage-affordability":
        ok = "ok" if d["affordable"] else "no"
        return _pct(d["burden_ratio"], 1), t(lang, f"{key}.{ok}")
    if name == "swiss-notice-period":
        return _date(str(d["result"])), t(lang, key)
    if name == "swiss-pillar-3a":
        return f"CHF {_chf(d['tax_saving'])}", t(lang, key, amount=_chf(d["deductible_amount"]))
    if name == "swiss-shareholder-loan-interest":
        return f"CHF {_chf(d['hidden_distribution'])}", t(
            lang, key, rate=_pct(d["rate"], 2), tax=_chf(d["withholding_tax"])
        )
    return None


def bench_rows(board: scoreboard.Board) -> tuple[scoreboard.TaskSet, str, float, float] | None:
    """Apertus without and with Heipy on the headline task set, from committed runs."""
    task_set = board.headline()
    if task_set is None:
        return None
    groups = board.latest(task_set.id)
    for model in dict.fromkeys(g.model for g in groups):
        if "apertus" not in model.lower():
            continue
        bare = next((g for g in groups if g.model == model and g.mode == "bare"), None)
        tool = next((g for g in groups if g.model == model and g.mode != "bare"), None)
        if bare and tool:
            name = board.models.get(model, model)
            return task_set, name, bare.rate("correct"), tool.rate("correct")
    return None


def bench_line(board: scoreboard.Board, lang: str) -> str:
    """The headline result for Apertus in one sentence. Empty when no such run is committed."""
    rows = bench_rows(board)
    if rows is None:
        return ""
    task_set, model, before, after = rows
    return t(lang, "land.how.figure", n=task_set.tasks, model=model,
             before=_pct(before), after=_pct(after))  # fmt: skip


def _example_card(site: Site, lang: str, name: str, answer: Answer | None, i: int) -> str:
    entry = site.entry(lang, name)
    if entry is None:
        return ""
    ico, audience, segment = EXAMPLE_LOOK[name]
    shown = answer_text(lang, name, answer) if answer else None
    if shown:
        big, line = shown
        n = answer.sources if answer else 0
        src = (
            (t(lang, "land.ans.source") if n == 1 else t(lang, "land.ans.sources", n=n))
            if n
            else ""
        )
        checked = t(lang, "land.ans.checked") + (f" · {src}" if src else "")
        reply = (
            f'<div class="ex-answer"><span class="ex-big">{_e(big)}</span>'
            f'<span class="ex-line">{_e(line)}</span>'
            f'<span class="ex-check">{icon("reliable", "ico ico-s")}{_e(checked)}</span></div>'
        )
    else:
        reply = f'<div class="ex-answer"><span class="ex-line">{_e(t(lang, "land.ans.open"))}</span></div>'
    return (
        f'<li class="ex ex{i} ex-{audience}"><a class="ex-card" href="{skill_path(lang, name)}">'
        f'<span class="ex-head"><span class="ex-ico">{icon(ico)}</span>'
        f'<span class="ex-tags"><span class="card-cat">{_e(t(lang, f"land.seg.{segment}"))}</span>'
        f'<span class="ex-skill">{_e(entry.card.title)}</span></span></span>'
        f'<span class="ex-q">{_e(t(lang, f"land.ex.{name}"))}</span>{reply}</a></li>'
    )


def _chat(site: Site, lang: str) -> str:
    """The home page question box, drawn as a chat with Heipy. Without JavaScript it is a
    plain form, and each suggestion is a link that sends its request."""
    chips = []
    for name in CHAT_SUGGESTIONS:
        entry, text = site.entry(lang, name), catalog.ask_example(name, lang)
        if entry is None or not text:
            continue
        href = "/?" + urlencode({"lang": lang, "q": text})
        chips.append(
            f'<li><a class="chat-chip" href="{_e(href)}" data-ask="{_e(text)}">{_e(entry.card.title)}</a></li>'
        )
    try_ = (
        f'<div class="chat-try"><p id="chat-try">{_e(t(lang, "land.chat.try"))}</p>'
        f'<ul class="chat-chips" aria-labelledby="chat-try">{"".join(chips)}</ul></div>'
        if chips
        else ""
    )
    send = icon("send", "ico ico-s")
    return f"""<form class="chat" action="/" method="get" aria-labelledby="chat-title">
    <input type="hidden" name="lang" value="{lang}">
    <div class="chat-head">
      <img class="chat-avatar" src="/static/mascot.webp" alt="" width="40" height="40">
      <div><h2 id="chat-title" class="chat-title">{_e(t(lang, "land.chat.title"))}</h2>
      <p class="chat-status">{_e(t(lang, "land.chat.status"))}</p></div>
      <label class="model-pick chat-model" id="model-pick" hidden><span>{_e(t(lang, "model.label"))}</span>
        <select id="model-select"></select></label>
    </div>
    <div class="chat-log">
      <p class="msg msg-bot">{_e(t(lang, "land.chat.hello"))}</p>
      <p class="msg msg-bot">{_e(t(lang, "land.chat.tip"))}</p>
    </div>
    {try_}
    <div class="chat-compose">
      <label for="ask-input" class="visually-hidden">{_e(t(lang, "land.chat.label"))}</label>
      <textarea id="ask-input" name="q" rows="2" maxlength="4000" required aria-describedby="ask-hint" placeholder="{_e(t(lang, "land.chat.placeholder"))}"></textarea>
      <button type="submit" class="primary chat-send">{send}<span>{_e(t(lang, "land.chat.send"))}</span></button>
    </div>
    <p id="ask-hint" class="hint">{_e(t(lang, "land.chat.hint"))}</p>
  </form>"""


def _fiduciary_band(site: Site, lang: str) -> str:
    """Fiduciary work first: the closing pre-review, then the skills a fiduciary uses most."""
    groups = []
    for key, ico, names in FIDUCIARY_GROUPS:
        links = "".join(
            f'<li><a href="{skill_path(lang, n)}">{_e(e.card.title)}</a></li>'
            for n in names
            if (e := site.entry(lang, n)) is not None
        )
        groups.append(
            f'<li class="fid-group"><h3><span class="fid-ico">{icon(ico)}</span>'
            f"{_e(t(lang, f'land.fid.{key}'))}</h3><ul>{links}</ul></li>"
        )
    return f"""<section class="band fiduciary" aria-labelledby="fid-title">
  <h2 id="fid-title">{_e(t(lang, "land.fid.title"))}</h2>
  <p class="band-lead">{_e(t(lang, "land.fid.lead"))}</p>
  <a class="fid-flagship" href="{prereview_path(lang)}">
    <span class="card-cat">{_e(t(lang, "land.fid.new"))}</span>
    <span class="card-title">{_e(t(lang, "land.fid.prereview.title"))}</span>
    <span class="card-desc">{_e(t(lang, "land.fid.prereview.text"))}</span>
    <span class="button primary">{_e(t(lang, "land.fid.prereview.cta"))}</span>
  </a>
  <ul class="fid-grid">{"".join(groups)}</ul>
  <p class="more-link"><a href="{catalog_path(lang)}#aud-business">{_e(t(lang, "land.fid.all"))}</a></p>
</section>"""


def home_page(
    site: Site,
    board: scoreboard.Board,
    lang: str,
    base: str,
    answers: dict[str, Answer] | None = None,
) -> str:
    answers = answers or {}
    entries = site.entries(lang)
    examples = "".join(
        _example_card(site, lang, name, answers.get(name), i) for i, name in enumerate(EXAMPLES, 1)
    )
    counts: dict[str, int] = {a: 0 for a in AUDIENCES}
    cats: dict[str, set[str]] = {a: set() for a in AUDIENCES}
    for e in entries:
        cat = e.card.category or "other"
        audience = AUDIENCE_OF.get(cat, "tools")
        counts[audience] += 1
        cats[audience].add(category_label(lang, cat))
    shown = [a for a in AUDIENCES if counts[a]]
    ring = donut([(counts[a], AUDIENCE_COLOURS[a]) for a in shown], len(entries),
                 t(lang, "land.skills.donut"))  # fmt: skip
    audiences = "".join(
        f'<li><a class="aud-tile aud-{a}" href="{catalog_path(lang)}#aud-{a}">'
        f'<span class="aud-ico">{icon(a)}</span><span class="aud-n">{counts[a]}</span>'
        f'<span class="aud-name">{_e(t(lang, f"audience.{a}"))}</span>'
        f'<span class="aud-cats">{_e(", ".join(sorted(cats[a])))}</span></a></li>'
        for a in shown
    )
    steps = "".join(
        f'<li class="st st{i}"><h3>{_e(t(lang, f"land.how.{i}.title"))}</h3>'
        f"<p>{_e(t(lang, f'land.how.{i}.text'))}</p></li>"
        for i in (0, 1, 2, 3)
    )
    rows = bench_rows(board)
    if rows:
        task_set, model, before, after = rows
        chart = bars([(t(lang, "land.how.bare", model=model), before, "#9aa4b3"),
                      (t(lang, "land.how.with", model=model), after, "#d7141a")])  # fmt: skip
        figure_html = f'<figure class="bench-viz">{chart}<figcaption>{_e(bench_line(board, lang))}</figcaption></figure>'
    else:
        figure_html = ""
    half = len(COMMITMENTS) // 2

    def commit(c: str) -> str:
        return (
            f'<li class="commit cm-{c}"><span class="cm-ico">{icon(c)}</span>'
            f"<h3>{COMMITMENT_NAMES[c]}</h3><p>{_e(t(lang, f'land.commit.{c}'))}</p></li>"
        )

    commits = (
        f'<ul class="orbit-col">{"".join(commit(c) for c in COMMITMENTS[:half])}</ul>'
        f'<div class="orbit-core">{swiss_cube()}<p>{_e(t(lang, "land.commit.core"))}</p></div>'
        f'<ul class="orbit-col">{"".join(commit(c) for c in COMMITMENTS[half:])}</ul>'
    )
    who = "".join(
        f'<li><a class="who-card" href="{info_path(lang, slug)}">{scene(slug)}'
        f'<span class="card-title">{_e(t(lang, f"land.who.{slug}.title"))}</span>'
        f'<span class="card-desc">{_e(t(lang, f"land.who.{slug}.text"))}</span></a></li>'
        for slug in ("business", "research", "developers")
    )
    join = "".join(
        f'<li class="jn jn{i}"><a class="join-card" href="{_e(href)}"><span class="jn-ico">{icon(ico)}</span>'
        f'<span class="card-title">{_e(t(lang, f"land.join.{key}.title"))}</span>'
        f'<span class="card-desc">{_e(t(lang, f"land.join.{key}.text"))}</span></a></li>'
        for i, (key, ico, href) in enumerate(
            (
                ("creator", "creator", creator_path(lang)),
                ("code", "code", GITHUB),
                ("support", "support", info_path(lang, "support")),
            ),
            1,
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
  {_chat(site, lang)}
  <ul class="pillars" aria-label="{_e(t(lang, "land.pillars"))}">{pillars}</ul>
  <p><a class="button" href="{catalog_path(lang)}">{_e(t(lang, "land.explore"))}</a></p>
  </div>
</section>
{_fiduciary_band(site, lang)}
<section class="band" aria-labelledby="examples-title">
  <h2 id="examples-title">{_e(t(lang, "land.examples.title"))}</h2>
  <p class="band-lead">{_e(t(lang, "land.examples.lead"))}</p>
  <div class="ex-slider">
    <ul class="ex-grid" tabindex="0" aria-label="{_e(t(lang, "land.examples.title"))}">{examples}</ul>
    <div class="ex-nav" hidden>
      <button type="button" class="ex-prev" aria-label="{_e(t(lang, "land.examples.prev"))}">‹</button>
      <button type="button" class="ex-next" aria-label="{_e(t(lang, "land.examples.next"))}">›</button>
    </div>
  </div>
</section>
<section class="band how" aria-labelledby="how-title">
  <h2 id="how-title">{_e(t(lang, "land.how.title"))}</h2>
  <div class="pipe">{pipeline()}<ol class="pipe-steps">{steps}</ol></div>
  {figure_html}
  <p class="more-link"><a href="{benchmarks_path(lang)}">{_e(t(lang, "land.how.link"))}</a></p>
</section>
<section class="band skills-band" aria-labelledby="skills-title">
  <h2 id="skills-title">{_e(t(lang, "land.skills.title"))}</h2>
  <p class="band-lead">{_e(t(lang, "land.skills.lead", n=len(entries)))}</p>
  <div class="skills-viz">{ring}<ul class="aud-grid">{audiences}</ul></div>
  <p class="more-link"><a href="{catalog_path(lang)}">{_e(t(lang, "land.skills.all"))}</a></p>
</section>
<section class="band mission" aria-labelledby="mission-title">
  <div class="mission-text">
  <h2 id="mission-title">{_e(t(lang, "land.mission.title"))}</h2>
  <p class="mission-lead">{_e(t(lang, "land.mission.lead"))}</p>
  <p>{_e(t(lang, "land.mission.p1"))}</p>
  <p>{_e(t(lang, "land.mission.p2"))}</p>
  <p class="mission-quote">{_e(t(lang, "land.mission.p3"))}</p>
  <p><a class="button" href="{info_path(lang, "manifesto")}">{_e(t(lang, "land.mission.link"))}</a></p>
  </div>
  <div class="mission-art">{network()}</div>
</section>
<section class="band" aria-labelledby="commit-title">
  <h2 id="commit-title">{_e(t(lang, "land.commit.title"))}</h2>
  <div class="orbit">{commits}</div>
</section>
<section class="band" aria-labelledby="who-title">
  <h2 id="who-title">{_e(t(lang, "land.who.title"))}</h2>
  <ul class="who-grid">{who}</ul>
</section>
<section class="band join" aria-labelledby="join-title">
  <h2 id="join-title">{_e(t(lang, "land.join.title"))}</h2>
  <div class="join-viz">{steps_stairs()}<ol class="join-grid">{join}</ol></div>
  <p class="hint independent">{_e(t(lang, "land.independent"))}</p>
</section>"""
    return _page(
        lang,
        title=f"Heipy · {title}",
        description=t(lang, "land.lead"),
        main=main,
        base=base,
        path=index_path(lang),
        alternates={lang_: index_path(lang_) for lang_ in LANGS},
        script=True,
        script_src="/static/home.js",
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
        _section("prereview-title", t(lang, "pr.link"),
                 f'<p>{_e(t(lang, "pr.link_text"))}</p>'
                 f'<p><a class="button" href="{prereview_path(lang)}">{_e(t(lang, "pr.demo"))}</a></p>')
        + _section("uses-title", t(lang, "biz.uses"), _skill_links(site, lang, BUSINESS_SKILLS))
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
