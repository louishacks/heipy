from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from heipy import Runtime, SkillRegistry
from heipy.api import create_app
from heipy.models import MockAdapter
from heipy.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def client(replies: list | None = None) -> tuple[TestClient, MockAdapter | None]:
    model = MockAdapter(replies) if replies is not None else None
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0)
    return TestClient(create_app(rt)), model


def test_health_and_catalog() -> None:
    c, _ = client()
    health = c.get("/health").json()
    assert health["status"] == "ok" and health["skills"] >= 10 and health["model"] is None
    cards = c.get("/skills").json()
    assert "swiss-vat" in [x["name"] for x in cards]
    accounting = c.get("/skills", params={"category": "accounting"}).json()
    assert {x["name"] for x in accounting} == {
        "swiss-vat",
        "swiss-payroll",
        "swiss-qr-bill",
        "iban-check",
        "payslip-check",
    }
    assert c.get("/skills", params={"q": "MWST"}).json()[0]["name"] == "swiss-vat"


def test_skill_and_form() -> None:
    c, _ = client()
    vat = c.get("/skills/swiss-vat").json()
    assert vat["card"]["operations"][0] == "add_vat" and len(vat["forms"]) == 6
    form = c.get("/skills/swiss-vat/form", params={"operation": "net_tax_rate_method"}).json()
    rate = next(f for f in form["fields"] if f["name"] == "net_tax_rate")
    assert rate["display"] == "percent" and "schema" in form
    assert c.get("/skills/nope").status_code == 404
    assert c.get("/skills/swiss-vat/form", params={"operation": "x"}).status_code == 404


def test_file_paths_are_hidden_and_refused() -> None:
    c, _ = client()
    for operation in ("profile", "compare"):
        form = c.get(f"/skills/csv-data-analyzer/form?operation={operation}").json()
        names = [f["name"] for f in form["fields"]]
        assert "path" not in names and "other_path" not in names
        assert not {"path", "other_path"} & set(form["schema"]["properties"])
    for field in ("path", "other_path"):
        values = {"operation": "compare", "text": "a\n1", field: "../.env"}
        r = c.post("/skills/csv-data-analyzer/run", json={"values": values})
        assert r.status_code == 403


def test_run_typed_values_and_record_edits() -> None:
    c, _ = client()
    body = {
        "operation": "net_tax_rate_method",
        "values": {"turnover_incl_vat": 100000, "net_tax_rate": 6.2, "date": "2026-06-30"},
        "proposed": {
            "operation": "net_tax_rate_method",
            "turnover_incl_vat": 10000,
            "net_tax_rate": 0.062,
            "date": "2026-06-30",
        },
        "explain": False,
    }
    r = c.post("/skills/swiss-vat/run", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["inputs"]["net_tax_rate"] == 0.062
    assert out["edits"] == ["turnover_incl_vat"]
    assert out["result"]["status"] == "success"
    assert out["result"]["data"]["result"] == 6200.0
    assert out["result"]["sources"]
    # the tools' English sentences come with their French, German and Italian text
    assumptions = out["result"]["data"]["assumptions"]
    assert set(out["phrases"]) == {"fr", "de", "it"}
    assert all(a in out["phrases"]["de"] for a in assumptions), assumptions


def test_run_reports_field_errors() -> None:
    c, _ = client()
    r = c.post(
        "/skills/swiss-vat/run",
        json={"operation": "add_vat", "values": {"amount": -5}, "explain": False},
    )
    assert r.status_code == 422
    assert r.json()["detail"]["errors"][0]["path"] == "amount"


def test_prefill_needs_a_model() -> None:
    c, _ = client()
    assert c.post("/prefill", json={"query": "TVA sur 100"}).status_code == 503


def test_prefill_returns_a_draft_and_runs_nothing() -> None:
    c, model = client(
        ["swiss-vat", json.dumps({"operation": "add_vat", "amount": 100, "date": "2026-01-01"})]
    )
    r = c.post("/prefill", json={"query": "TVA sur 100 francs le 1.1.2026"})
    assert r.status_code == 200, r.text
    draft = r.json()
    assert draft["skill"] == "swiss-vat" and draft["values"]["amount"] == 100
    assert {f["path"]: f["origin"] for f in draft["fields"]}["amount"] == "request"
    assert model is not None and len(model.requests) == 2


@pytest.mark.parametrize("skill", [None, "swiss-vat"])
def test_prefill_document(skill: str | None) -> None:
    c, model = client(["swiss-vat"] if skill is None else [])
    csv = b"amount;category\n1080;normal\n540;reduced\n"
    data = {"skill": skill} if skill else {}
    r = c.post("/prefill/document", files={"file": ("ventes.csv", csv, "text/csv")}, data=data)
    assert r.status_code == 200, r.text
    draft = r.json()
    assert draft["operation"] == "effective_method" and len(draft["values"]["sales"]) == 2
    assert draft["document"]["name"] == "ventes.csv"


def test_prefill_document_with_columns_chosen_by_the_person() -> None:
    c, _ = client()
    csv = b"Nom;Brut\nAnna;6500\n"
    files = {"file": ("team.csv", csv, "text/csv")}
    r = c.post("/prefill/document", files=files, data={"skill": "swiss-payroll-batch"})
    assert r.status_code == 200 and r.json()["status"] == "columns"
    columns = json.dumps({"employees/name": "Nom", "employees/gross_salary": "Brut"})
    data = {"skill": "swiss-payroll-batch", "columns": columns}
    r = c.post("/prefill/document", files=files, data=data)
    assert r.status_code == 200, r.text
    assert r.json()["values"]["employees"] == [{"name": "Anna", "gross_salary": 6500.0}]
    for bad in ("[1]", "{", '{"a": 1}'):
        r = c.post(
            "/prefill/document", files=files, data={"skill": "swiss-payroll-batch", "columns": bad}
        )
        assert r.status_code == 422


def test_prefill_document_errors() -> None:
    c, _ = client()
    r = c.post("/prefill/document", files={"file": ("a.docx", b"PK", "application/zip")})
    assert r.status_code == 422
    r = c.post(
        "/prefill/document",
        files={"file": ("notes.txt", b"TVA sur 100", "text/plain")},
        data={"skill": "swiss-vat"},
    )
    assert r.status_code == 503  # Python cannot read free text and no model is set


def test_models_lists_choices_and_prefill_uses_the_picked_one() -> None:
    reply = ["swiss-vat", json.dumps({"operation": "add_vat", "amount": 100, "date": "2026-01-01"})]
    default, qwen = (
        MockAdapter(list(reply), model_id="apertus"),
        MockAdapter(list(reply), model_id="org/qwen"),
    )
    rt = Runtime(
        SkillRegistry.discover(SKILLS),
        default_registry(),
        default,
        retry_delay_s=0,
        model_choices={"apertus": default, "org/qwen": qwen},
    )
    c = TestClient(create_app(rt))
    assert c.get("/models").json() == {
        "default": "apertus",
        "choices": [{"id": "apertus", "label": "apertus"}, {"id": "org/qwen", "label": "qwen"}],
    }
    r = c.post("/prefill", json={"query": "TVA sur 100 francs le 1.1.2026", "model": "org/qwen"})
    assert r.status_code == 200 and r.json()["skill"] == "swiss-vat"
    assert qwen.requests and not default.requests
    # A request can only name a model the server offers.
    bad = c.post("/prefill", json={"query": "TVA sur 100", "model": "other/model"})
    assert bad.status_code == 422
    bad = c.post("/skills/swiss-vat/run", json={"values": {"amount": 1}, "model": "x"})
    assert bad.status_code == 422
    assert rt.model is default  # the shared runtime keeps its default


def test_models_without_choices_lists_the_default_only() -> None:
    c, _ = client([])
    assert c.get("/models").json() == {
        "default": "mock",
        "choices": [{"id": "mock", "label": "mock"}],
    }
    c, _ = client()
    assert c.get("/models").json() == {"default": None, "choices": []}
