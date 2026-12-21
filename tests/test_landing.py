"""Home page, pages about the project and the contact form."""

from __future__ import annotations

import re
import smtplib
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from heipy import Runtime, SkillRegistry, contact, landing, pages
from heipy.api import create_app
from heipy.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"
BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
RUNTIME = Runtime(SkillRegistry.discover(SKILLS), default_registry(), None, retry_delay_s=0)


def client(sender: Any = None) -> TestClient:
    app = create_app(RUNTIME, public_url="https://heipy.example", benchmarks_dir=BENCH,
                     contact_sender=sender)  # fmt: skip
    return TestClient(app, follow_redirects=False)


C = client()
SENT: list[contact.Message] = []
WITH_FORM = client(SENT.append)
GOOD = {"topic": "business", "name": "Anna Muster", "email": "anna@example.ch",
        "organisation": "Muster AG", "message": "Wir möchten private Kompetenzen."}  # fmt: skip


def test_home_has_nine_sections_in_order() -> None:
    html = C.get("/fr/").text
    ids = ["hero-title", "fid-title", "examples-title", "how-title", "skills-title", "mission-title",
           "commit-title", "who-title", "join-title"]  # fmt: skip
    order = [html.index(f'id="{i}"') for i in ids]
    assert order == sorted(order)
    assert html.count("<section") == 9
    # The question box sends to the Playground, which asks it in the page's language.
    assert '<form class="chat" action="/" method="get"' in html
    assert '<input type="hidden" name="lang" value="fr">' in html and 'name="q"' in html
    assert pages._e(pages.t("fr", "land.title")) in html and "200\u00a0%" in pages.t(
        "fr", "land.title"
    )
    for name in landing.EXAMPLES:
        assert f'href="/fr/skills/{name}"' in html
    for name in landing.COMMITMENT_NAMES.values():
        assert name in html
    for slug in ("business", "research", "developers", "support", "manifesto"):
        assert f'href="/fr/{slug}"' in html
    assert 'href="/fr/skills/"' in html and 'href="/fr/benchmarks"' in html
    assert pages.t("fr", "land.independent").replace("'", "&#x27;") in html


def test_home_figure_comes_from_the_committed_benchmark() -> None:
    from heipy import scoreboard

    board = scoreboard.cached(BENCH)
    task_set = board.headline()
    assert task_set is not None
    groups = {g.mode: g for g in board.latest(task_set.id) if "Apertus" in g.model}
    line = landing.bench_line(board, "en")
    assert f"On {task_set.tasks} questions" in line
    assert pages._pct(groups["bare"].rate("correct")) in line
    assert line.endswith(
        f"{pages._pct(groups['heipy'].rate('correct'))} correct answers with Heipy."
    )
    # Without any committed run there is no figure, rather than an invented one.
    assert landing.bench_line(scoreboard.Board(sets=[], runs=[], models={}), "en") == ""


@pytest.mark.parametrize("lang", pages.LANGS)
def test_every_info_page_in_every_language(lang: str) -> None:
    for slug in pages.INFO_PAGES:
        res = C.get(f"/{lang}/{slug}")
        assert res.status_code == 200, slug
        assert f'hreflang="x-default" href="https://heipy.example/en/{slug}"' in res.text
        assert f'href="/{lang}/{slug}"' in C.get(f"/{lang}/").text  # footer
    assert C.get(f"/{lang}/nope").status_code == 404
    assert C.get("/xx/manifesto").status_code == 404


def test_pages_show_the_plans_and_no_sponsor() -> None:
    html = C.get("/fr/business").text
    assert "CHF 18 par employé et par mois" in html and "CHF 0" in html
    assert "Infomaniak" not in html  # disclosed in the FAQ only
    assert "Infomaniak" in C.get("/fr/faq").text
    assert "sponsor" not in C.get("/fr/support").text.lower()


def test_developer_example_runs() -> None:
    res = C.post("/skills/swiss-vat/run",
                 json={"values": {"operation": "add_vat", "amount": 1200}, "explain": False})  # fmt: skip
    assert res.status_code == 200 and res.json()["result"]["status"] == "success"
    assert '"amount": 1200' in C.get("/en/developers").text.replace("&quot;", '"')


def test_contact_form_only_when_configured() -> None:
    assert '<form class="panel contact"' not in C.get("/fr/support").text
    assert pages.t("fr", "contact.off").replace("'", "&#x27;") in C.get("/fr/support").text
    assert C.post("/fr/contact", data=GOOD).status_code == 404
    for slug, topic in (("business", "business"), ("research", "research"), ("support", "support")):
        html = WITH_FORM.get(f"/de/{slug}").text
        assert 'action="/de/contact" method="post"' in html
        assert f'name="topic" value="{topic}"' in html


def test_contact_sends_checked_messages_only() -> None:
    SENT.clear()
    res = WITH_FORM.post("/de/contact", data=GOOD)
    assert res.status_code == 200 and pages.t("de", "contact.sent.title") in res.text
    assert [contact.Message(**GOOD)] == SENT
    # A bot fills the hidden field: same answer, nothing sent.
    assert WITH_FORM.post("/de/contact", data={**GOOD, "website": "x"}).status_code == 200
    bad = [{**GOOD, "email": "nope"}, {**GOOD, "topic": "other"}, {**GOOD, "message": "hi"},
           {**GOOD, "name": "A\nBcc: x@y.ch"}, {**GOOD, "name": ""}]  # fmt: skip
    for data in bad:
        assert WITH_FORM.post("/de/contact", data=data).status_code == 422, data
    assert len(SENT) == 1


def test_contact_failure_is_reported() -> None:
    def broken(_msg: contact.Message) -> None:
        raise smtplib.SMTPException("down")

    res = client(broken).post("/it/contact", data=GOOD)
    assert res.status_code == 502 and pages._e(pages.t("it", "contact.error.failed")) in res.text
    assert 'href="/it/business"' in res.text


def test_smtp_settings_and_mail() -> None:
    assert contact.SmtpSettings.from_env({}) is None
    assert contact.SmtpSettings.from_env({"HEIPY_SMTP_HOST": "mail.example"}) is None
    s = contact.SmtpSettings.from_env({"HEIPY_CONTACT_TO": "hello@heipy.example",
                                       "HEIPY_SMTP_HOST": "mail.example",
                                       "HEIPY_SMTP_USER": "bot@heipy.example"})  # fmt: skip
    assert s is not None and s.port == 465 and s.sender == "bot@heipy.example"
    msg = contact.parse(GOOD)
    assert msg is not None
    mail = contact.email(s, msg)
    assert mail["Reply-To"] == "anna@example.ch" and mail["To"] == "hello@heipy.example"
    assert "Muster AG" in mail.get_content() and re.search(r"\[Heipy · business\]", mail["Subject"])


def test_examples_are_computed_by_the_skills() -> None:
    answers = landing.example_answers(RUNTIME)
    assert set(answers) == set(landing.EXAMPLES)
    for lang in pages.LANGS:
        for name, answer in answers.items():
            text = landing.answer_text(lang, name, answer)
            assert text is not None and text[0]
    assert len(answers) == 12
    shown = {name: landing.answer_text("fr", name, a) for name, a in answers.items()}
    assert shown["swiss-vat-return"] == (
        "CHF 15'150.00",
        "à verser à l'AFC (chiffre 500) d'ici le 30.05.2026",
    )
    assert shown["swiss-rent-adjustment"][0] == "CHF 1'745.28"
    assert shown["swiss-mortgage-affordability"][0] == "29.5\u00a0%"
    html = C.get("/de/").text
    assert pages._e("CHF 15'150.00") in html and html.count('class="ex ex') == 12
    assert "/static/home.js" in html


def test_home_question_box_is_a_chat_with_fiduciary_examples() -> None:
    html = C.get("/fr/").text
    assert 'class="chat"' in html and "Discutez avec Heipy" in html
    # Without JavaScript each suggestion is a link that sends its whole request.
    assert 'href="/?lang=fr&amp;q=D%C3%A9compte+TVA' in html
    assert 'data-ask="Décompte TVA du 1er trimestre 2026' in html
    assert html.index('id="fid-title"') < html.index('id="examples-title"')
    assert "/fr/prereview" in html
    # The model menu waits, hidden, for home.js to fill it from GET /models.
    assert '<label class="model-pick chat-model" id="model-pick" hidden><span>Modèle IA' in html


def test_skill_api_gives_an_example_request() -> None:
    body = C.get("/skills/swiss-vat-return?lang=de").json()
    assert body["example"].startswith("MWST-Abrechnung")
    assert C.get("/skills/swiss-vat-return?lang=xx").json()["example"] is None
