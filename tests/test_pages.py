"""Server-rendered pages: one per skill and language, journeys, the embeddable widget."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from heipy import Runtime, SkillRegistry, journeys, pages
from heipy.api import WEB_DIR, create_app
from heipy.models import MockAdapter
from heipy.security import SecuritySettings
from heipy.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"
LANGS = pages.LANGS
KEY = "k" * 32
REGISTRY = SkillRegistry.discover(SKILLS)
NAMES = sorted(s.name for s in REGISTRY.list())


def client(
    settings: SecuritySettings | None = None, model: MockAdapter | None = None
) -> TestClient:
    rt = Runtime(REGISTRY, default_registry(), model, retry_delay_s=0)
    return TestClient(
        create_app(rt, security=settings, public_url="https://heipy.example"),
        follow_redirects=False,
    )


C = client()


def ld(html: str) -> dict:
    found = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    assert found
    return json.loads(found.group(1))


# ------------------------------------------------------------------ skill pages


@pytest.mark.parametrize("lang", LANGS)
def test_every_skill_has_a_page_in_every_language(lang: str) -> None:
    for name in NAMES:
        page = C.get(f"/{lang}/skills/{name}")
        assert page.status_code == 200, name
        html = page.text
        assert f'<html lang="{lang}">' in html
        assert f'<link rel="canonical" href="https://heipy.example/{lang}/skills/{name}">' in html
        for other in LANGS:
            assert f'hreflang="{other}" href="https://heipy.example/{other}/skills/{name}"' in html
        assert 'hreflang="x-default"' in html
        assert f'<div id="app" data-skill="{name}" data-lang="{lang}"' in html
        data = ld(html)
        assert data["@type"] == "WebApplication" and data["inLanguage"] == lang
        assert len(re.findall(r"<h1[ >]", html)) == 1


def test_skill_page_is_translated_and_explains_how_it_computes() -> None:
    skill = REGISTRY.get("swiss-family-allowances")
    html = C.get("/de/skills/swiss-family-allowances").text
    assert f"<h1>{skill.translations['de'].title}</h1>" in html
    assert "Kanton" in html  # the field list, in German
    assert pages.t("de", "page.how_verified") in html  # it has an independent recomputation
    assert pages.t("de", "page.how_online") not in html  # no network
    # Nothing for developers in the page's head: no version, no "computed on the server".
    assert f"v{skill.version}" not in html and pages.t("de", "skill.offline") not in html
    # The field list repeats the form: folded, still in the page for crawlers.
    assert '<summary><h2 id="needs-title">' in html


def test_hidden_inputs_are_not_listed() -> None:
    # A skill that reads server files: its `path` input is not part of the public form.
    html = C.get("/en/skills/csv-data-analyzer").text
    assert ">Path<" not in html and "<strong>path" not in html.lower()


def test_unknown_pages_are_404() -> None:
    assert C.get("/xx/").status_code == 404
    assert C.get("/xx/skills/swiss-vat").status_code == 404
    missing = C.get("/fr/skills/nope")
    assert missing.status_code == 404 and pages.t("fr", "page.not_found") in missing.text
    assert C.get("/fr/journeys/nope").status_code == 404
    assert C.get("/fr").headers["location"] == "/fr/"


def test_catalog_lists_every_skill_and_journey() -> None:
    assert C.get("/it/skills").headers["location"] == "/it/skills/"
    html = C.get("/it/skills/").text
    for name in NAMES:
        assert f'href="/it/skills/{name}"' in html, name
    for j in journeys.default():
        assert f'href="/it/journeys/{j.id}"' in html
    assert ld(html)["@type"] == "CollectionPage"
    # Skill pages lead back to the catalogue.
    assert 'class="crumbs"><a href="/it/skills/"' in C.get("/it/skills/swiss-vat").text


def test_catalog_groups_skills_by_audience() -> None:
    html = C.get("/fr/skills/").text
    # Journeys first, then calculators by audience, then the letters.
    order = [html.index(x) for x in ('id="journeys-title"', 'id="aud-people"', 'id="aud-business"',
                                      'id="aud-sciences"', 'id="aud-tools"', 'id="letters-title"')]  # fmt: skip
    assert order == sorted(order)
    assert 'href="/#/letter/payment-reminder"' in html
    assert pages.AUDIENCE_OF["family"] == "people" and pages.AUDIENCE_OF["accounting"] == "business"
    assert pages.AUDIENCE_OF["math"] == "sciences" and pages.AUDIENCE_OF["physics"] == "sciences"
    # Links to each audience, and a filter box shown by a small script (the list works without).
    assert 'href="#aud-sciences"' in html and '<div class="filter" hidden>' in html
    assert '<script type="module" src="/static/filter.js"></script>' in html


def test_text_is_escaped() -> None:
    page = C.get('/fr/skills/swiss-vat?journey="><script>alert(1)</script>')
    assert page.status_code == 200 and "<script>alert" not in page.text


# ------------------------------------------------------------------ journeys


def test_journeys_match_the_skills() -> None:
    skills = {s.name: s for s in REGISTRY.list()}
    assert journeys.check(journeys.default(), skills) == []
    assert len(journeys.default()) >= 4


def test_journey_check_finds_problems() -> None:
    skills = {s.name: s for s in REGISTRY.list()}
    bad = journeys.Journey.model_validate(
        {
            "id": "bad",
            "title": {"en": "Bad"},
            "intro": {"en": "x", "fr": "x", "de": "x", "it": "x"},
            "steps": [
                {"skill": "nope", "why": {"en": "x", "fr": "x", "de": "x", "it": "x"}},
                {
                    "skill": "swiss-vat",
                    "operation": "add_vat",
                    "carry": ["amount"],
                    "why": {"en": "x", "fr": "x", "de": "x", "it": "x"},
                },
            ],
        }
    )
    problems = journeys.check([bad], skills)
    assert any("title lacks fr" in p for p in problems)
    assert any("unknown skill 'nope'" in p for p in problems)
    assert any("no earlier step" in p for p in problems)


@pytest.mark.parametrize("lang", LANGS)
def test_journey_pages(lang: str) -> None:
    for j in journeys.default():
        html = C.get(f"/{lang}/journeys/{j.id}").text
        assert journeys.text(j.title, lang) in html
        for step in j.steps:
            assert f'href="/{lang}/skills/{step.skill}?journey={j.id}"' in html
        assert ld(html)["@type"] == "HowTo" and len(ld(html)["step"]) == len(j.steps)


def test_skill_page_in_a_journey_shows_the_step() -> None:
    html = C.get("/fr/skills/swiss-mortgage-affordability?journey=moving").text
    assert pages.t("fr", "journey.step", n=4, total=4) in html
    assert 'href="/fr/skills/rent-or-buy?journey=moving" rel="prev"' in html
    assert 'data-journey="moving" data-carry="price,equity"' in html
    # The canonical page stays the one without the journey.
    assert (
        'rel="canonical" href="https://heipy.example/fr/skills/swiss-mortgage-affordability"'
        in html
    )
    first = C.get("/en/skills/swiss-legal-forms?journey=new-company").text
    assert 'href="/en/skills/break-even?journey=new-company" rel="next"' in first
    vat = C.get("/en/skills/swiss-vat?journey=new-company").text
    assert 'data-op="registration_check"' in vat
    # A journey the skill is not part of is ignored.
    assert "journey-bar" not in C.get("/en/skills/swiss-vat?journey=moving").text


# ------------------------------------------------------------------ crawlers


def test_sitemap_and_robots() -> None:
    res = C.get("/sitemap.xml")
    assert res.headers["content-type"].startswith("application/xml")
    root = ET.fromstring(res.text)
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "x": "http://www.w3.org/1999/xhtml"}
    urls = root.findall("s:url", ns)
    # home, catalogue, creator, benchmarks, pre-review, pages about the project
    fixed = 5 + len(pages.INFO_PAGES)
    assert len(urls) == len(LANGS) * (fixed + len(journeys.default()) + len(NAMES))
    first = urls[0]
    assert first.find("s:loc", ns).text == "https://heipy.example/fr/"  # type: ignore[union-attr]
    assert len(first.findall("x:link", ns)) == len(LANGS)
    robots = C.get("/robots.txt").text
    assert "Sitemap: https://heipy.example/sitemap.xml" in robots and "Disallow: /embed/" in robots


# ------------------------------------------------------------------ embedding


def test_embed_page_is_not_framable_by_default() -> None:
    res = C.get("/embed/swiss-vat?lang=de")
    assert res.status_code == 200 and 'name="robots" content="noindex"' in res.text
    assert 'data-embed="1"' in res.text and '<html lang="de"' in res.text
    assert res.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in res.headers["content-security-policy"]
    # No snippet to copy while embedding is off.
    assert pages.t("en", "page.embed_title") not in C.get("/en/skills/swiss-vat").text
    assert C.get("/embed/nope").status_code == 404
    assert C.get("/embed/swiss-vat?lang=xx").status_code == 200  # falls back to French


def test_embed_origins_allow_framing() -> None:
    c = client(SecuritySettings(embed_origins=("https://fiduciaire.example",)))
    res = c.get("/embed/swiss-payroll?lang=fr")
    assert "x-frame-options" not in res.headers
    assert "frame-ancestors https://fiduciaire.example" in res.headers["content-security-policy"]
    # Other pages keep refusing frames.
    assert c.get("/fr/skills/swiss-payroll").headers["x-frame-options"] == "DENY"
    page = c.get("/fr/skills/swiss-payroll").text
    assert pages.t("fr", "page.embed_title") in page
    assert "https://heipy.example/static/widget.js&quot; data-skill=&quot;swiss-payroll" in page


def test_widget_script_can_be_loaded_by_other_sites() -> None:
    res = C.get("/static/widget.js")
    assert res.status_code == 200
    assert res.headers["cross-origin-resource-policy"] == "cross-origin"
    assert C.get("/static/app.js").headers["cross-origin-resource-policy"] == "same-origin"
    text = (WEB_DIR / "static" / "widget.js").read_text(encoding="utf-8")
    assert "innerHTML" not in text and "event.origin !== origin" in text


@pytest.mark.parametrize(
    ("raw", "ok"),
    [
        ("*", True),
        ("https://a.example, http://localhost:8080", True),
        ("https://*.example.ch", True),
        ("https://a.example/path", False),
        ("https://a.example; script-src *", False),
        ("'self'", False),
    ],
)
def test_embed_origins_are_checked(raw: str, ok: bool) -> None:
    if ok:
        assert SecuritySettings.from_env({"HEIPY_EMBED_ORIGINS": raw}).embed_origins
    else:
        with pytest.raises(ValueError):
            SecuritySettings.from_env({"HEIPY_EMBED_ORIGINS": raw})


# ------------------------------------------------------------------ keys and public runs

RUN = {"operation": "add_vat", "values": {"amount": 100, "date": "2026-05-01"}, "explain": True}


def test_pages_are_public_but_runs_need_a_key() -> None:
    c = client(SecuritySettings(api_keys=(KEY,)))
    assert c.get("/fr/skills/swiss-vat").status_code == 200
    assert c.get("/embed/swiss-vat").status_code == 200
    assert c.get("/sitemap.xml").status_code == 200
    assert c.get("/skills/swiss-vat").status_code == 401
    assert c.post("/skills/swiss-vat/run", json=RUN).status_code == 401


def test_public_runs_never_call_the_model() -> None:
    model = MockAdapter(["An explanation."])
    c = client(SecuritySettings(api_keys=(KEY,), public_runs=True), model=model)
    assert c.get("/skills/swiss-vat").status_code == 200
    res = c.post("/skills/swiss-vat/run", json=RUN)
    assert res.status_code == 200 and res.json()["result"]["status"] == "success"
    assert model.requests == []  # explanation skipped without a key
    assert c.post("/prefill", json={"query": "TVA sur 100 francs"}).status_code == 401
    assert c.get("/letters").status_code == 401
    keyed = c.post("/skills/swiss-vat/run", json=RUN, headers={"Authorization": f"Bearer {KEY}"})
    assert keyed.status_code == 200 and len(model.requests) == 1


def test_made_up_keys_do_not_get_around_rate_limits() -> None:
    c = client(SecuritySettings(api_keys=(KEY,), public_runs=True, rate_limit_per_minute=2))
    codes = [
        c.get("/skills/swiss-vat", headers={"X-API-Key": f"fake-{i}"}).status_code for i in range(3)
    ]
    assert codes == [200, 200, 429]


def test_settings_from_env_for_pages() -> None:
    s = SecuritySettings.from_env({"HEIPY_API_PUBLIC_RUNS": "1", "HEIPY_EMBED_ORIGINS": "*"})
    assert s.public_runs and s.embed_origins == ("*",)
