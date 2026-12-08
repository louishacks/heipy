"""The Playground: static files served by the API, and its translations."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from peritus import Runtime, SkillRegistry
from peritus.api import WEB_DIR, create_app
from peritus.catalog import FieldType
from peritus.prefill import DoubtKind, Origin
from peritus.result import ValueKind
from peritus.tools import default_registry
from peritus.trace import StepStatus, StepType

SKILLS = Path(__file__).resolve().parents[1] / "skills"
STATIC = WEB_DIR / "static"
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
I18N = json.loads((STATIC / "i18n.json").read_text(encoding="utf-8"))
LANGS = ["fr", "de", "it", "en"]


def client(*, web: bool = True) -> TestClient:
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), None)
    return TestClient(create_app(rt, web=web))


def test_playground_is_served_with_its_assets() -> None:
    c = client()
    page = c.get("/")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert "Content-Security-Policy" in page.text and "/static/app.js" in page.text
    for name in ["app.js", "style.css", "i18n.json", "favicon.svg"]:
        assert c.get(f"/static/{name}").status_code == 200, name
    assert c.get("/static/missing.js").status_code == 404
    # The API routes are unchanged by the mount.
    assert c.get("/health").json()["status"] == "ok"


def test_playground_can_be_turned_off() -> None:
    c = client(web=False)
    assert c.get("/").status_code == 404
    assert c.get("/static/app.js").status_code == 404


def test_no_outside_asset() -> None:
    # Self-hostable and nLPD-friendly: no CDN, font or tracker; everything comes from 'self'.
    for path in [WEB_DIR / "index.html", STATIC / "style.css", STATIC / "app.js"]:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"""(src|href)=["']https?://""", text), path.name
        assert "@import" not in text and "fonts.googleapis" not in text
    assert "innerHTML" not in APP_JS  # server text is always inserted as text


def test_every_language_has_every_key() -> None:
    assert sorted(I18N) == sorted(LANGS)
    keys = set(I18N["en"])
    for lang in LANGS:
        assert set(I18N[lang]) == keys, lang
        empty = [k for k, v in I18N[lang].items() if not v.strip()]
        assert not empty, (lang, empty)
        # Placeholders survive translation.
        for k, v in I18N[lang].items():
            assert set(re.findall(r"\{\w+\}", v)) == set(re.findall(r"\{\w+\}", I18N["en"][k]))


def test_every_key_used_by_the_app_exists() -> None:
    used = set(re.findall(r"""\bt\("([a-z_]+\.[a-z0-9_.]+)"\)""", APP_JS))
    used |= set(re.findall(r"""\bt\("([a-z_]+\.[a-z0-9_.]+)",""", APP_JS))
    used |= set(re.findall(r"""data-i18n="([a-z_.]+)\"""", (WEB_DIR / "index.html").read_text()))
    assert len(used) > 100
    assert sorted(used - set(I18N["en"])) == []


@pytest.mark.parametrize(
    ("prefix", "values"),
    [
        ("doubt", get_args(DoubtKind)),
        ("origin", get_args(Origin)),
        ("kind", [k.value for k in ValueKind]),
        ("step", get_args(StepType)),
        ("status", get_args(StepStatus)),
    ],
)
def test_labels_cover_every_value_the_api_returns(
    prefix: str, values: tuple[str, ...] | list[str]
) -> None:
    missing = [v for v in values if f"{prefix}.{v}" not in I18N["en"]]
    assert missing == []


def test_the_form_renders_every_field_type() -> None:
    for ftype in get_args(FieldType):
        assert f'"{ftype}"' in APP_JS, ftype


def test_letter_templates_have_forms_and_interface_text() -> None:
    letters = client().get("/letters").json()
    assert letters
    for letter in letters:
        form = letter["form"]
        assert form["fields"] and form["schema"]["properties"]
        for key in ("title", "desc"):
            assert f"letters.{letter['name']}.{key}" in I18N["fr"]
        names: list[str] = []
        stack = list(form["fields"])
        while stack:
            f = stack.pop()
            names.append(str(f["name"]))
            stack.extend(f.get("fields") or [])
        missing = sorted({n for n in names if f"letterfield.{n}" not in I18N["fr"]})
        assert missing == [], letter["name"]
        for f in letter["form"]["fields"]:
            if f["name"] not in ("language", "currency") and any(
                isinstance(v, str) for v in f.get("choices") or []
            ):
                for lang in I18N:
                    for v in f["choices"]:
                        assert f"letterchoice.{f['name']}.{v}" in I18N[lang], (lang, v)
    lines = [f for x in letters for f in x["form"]["fields"] if f["type"] == "text_list"]
    assert lines  # address lines and tenants are typed one per line


def test_header_and_footer_match_the_server_pages() -> None:
    html = (WEB_DIR / "index.html").read_text()
    for lang in LANGS:
        assert f'data-lang="{lang}"' in html, lang  # FR DE IT EN, as on /{lang}/ pages
    for link in ("pages-link", "creator-link", "bench-link"):
        assert f'id="{link}"' in html
    # A plain visit to the Playground goes to the home page; ?q= asks the question there.
    assert "location.replace(`/${state.lang}/`)" in APP_JS and "homeQuery()" in APP_JS
