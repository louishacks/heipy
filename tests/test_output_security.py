"""Security review of the output layer: .ics injection, PDF content, share links, limits."""

from __future__ import annotations

import datetime as dt
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from peritus import Runtime, SkillRegistry, ics, letter_templates, letters, share
from peritus.api import create_app
from peritus.models import MockAdapter
from peritus.security import SecuritySettings
from peritus.tools import default_registry
from tests.test_outputs import REMINDER

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def _deadline(**kw: object) -> ics.Deadline:
    return ics.Deadline(**{"title": "TVA", "date": dt.date(2027, 3, 31), **kw})


@pytest.mark.parametrize("brk", ["\r\n", "\n", "\r", " ", "\x0b", "\x85"])
def test_ics_values_cannot_start_a_property(brk: str) -> None:
    evil = f"Pay{brk}ATTACH:https://evil.example/x{brk}BEGIN:VALARM"
    text = ics.to_ics([_deadline(title=evil, description=evil)], calendar=f"Cal{brk}X-EVIL:1")
    lines = text.split("\r\n")
    assert not any(line.startswith(("ATTACH", "X-EVIL")) for line in lines)
    assert lines.count("BEGIN:VALARM") == 2  # the two default reminders, nothing more
    assert "\r" not in text.replace("\r\n", "")


def test_ics_drops_control_characters() -> None:
    text = ics.to_ics([_deadline(title="A\x00B\x1bC")])
    assert "SUMMARY:ABC" in text


@pytest.mark.parametrize(
    "url", ["https://x.example/\r\nATTACH:y", "https://x.example/ a", "javascript:alert(1)"]
)
def test_ics_source_url_is_a_plain_https_url(url: str) -> None:
    with pytest.raises(ValidationError):
        _deadline(source_url=url)


def test_letter_text_is_bounded() -> None:
    base = letter_templates.build("payment-reminder", REMINDER).letter.model_dump()
    with pytest.raises(ValidationError):
        letters.Letter.model_validate({**base, "paragraphs": ["x" * 5000]})
    with pytest.raises(ValidationError):
        letters.Letter.model_validate({**base, "signatories": ["x" * 300]})


def test_letter_pdf_holds_no_active_content() -> None:
    from pypdf import PdfReader

    payload = ") /S /JavaScript /JS (app.alert(1)) >> << /OpenAction "
    letter = letter_templates.build("payment-reminder", REMINDER).letter
    letter = letter.model_copy(update={"subject": payload, "paragraphs": [payload]})
    pdf = letters.render_pdf(letter)
    reader = PdfReader(io.BytesIO(pdf))
    root = reader.trailer["/Root"]
    assert "/Names" not in root and "/AA" not in root
    assert isinstance(root.get("/OpenAction", []), list)  # a view destination, not an action
    # the payload stays an escaped string: it comes back whole as the title, nothing else
    assert reader.metadata is not None and reader.metadata.title == payload
    assert set(reader.trailer["/Info"]) <= {"/CreationDate", "/Creator", "/Title", "/Producer"}
    for page in reader.pages:
        assert "/Annots" not in page and "/AA" not in page
    assert payload.strip() in reader.pages[0].extract_text().replace("\n", " ")


def _client(model: bool, **settings: object) -> TestClient:
    adapter = MockAdapter([]) if model else None  # no replies: any model call would fail
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), adapter, retry_delay_s=0)
    return TestClient(create_app(rt, security=SecuritySettings(**settings)))  # type: ignore[arg-type]


def test_tampered_share_link_is_validated_and_not_explained() -> None:
    token = share.encode("swiss-vat", {"operation": "add_vat", "amount": 100, "date": "2026-06-30"})
    c = _client(model=True)
    opened = c.post("/share/open", json={"token": token})
    assert opened.status_code == 200, opened.text  # computed without calling the model
    assert opened.json()["phrases"]["fr"]  # the link's reader gets the sentences in fr/de/it
    bad = share.encode("swiss-vat", {"operation": "add_vat", "amount": "x", "date": "2026-06-30"})
    assert c.post("/share/open", json={"token": bad}).status_code == 422
    path = share.encode("csv-data-analyzer", {"path": "../.env"})
    assert c.post("/share/open", json={"token": path}).status_code in (403, 422)


def test_runs_have_their_own_limit_when_a_model_explains() -> None:
    body = {
        "operation": "add_vat",
        "values": {"amount": 100, "date": "2026-06-30"},
        "explain": False,
    }
    with_model = _client(model=True, run_rate_limit_per_minute=1)
    assert with_model.post("/skills/swiss-vat/run", json=body).status_code == 200
    assert with_model.post("/skills/swiss-vat/run", json=body).status_code == 429
    without = _client(model=False, run_rate_limit_per_minute=1)
    codes = {without.post("/skills/swiss-vat/run", json=body).status_code for _ in range(3)}
    assert codes == {200}
