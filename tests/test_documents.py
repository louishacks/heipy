from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.documents import MAX_MODEL_CHARS, deterministic_fill, locate, read_document
from peritus.errors import InputValidationError
from peritus.models import MockAdapter
from peritus.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def pdf_bytes(*pages: str) -> bytes:
    """A minimal PDF with one text line per page (Helvetica), built by hand."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", ""]
    kids = []
    font_id = 3
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        content_id = len(objects)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out


def runtime(replies: list | None = None) -> tuple[Runtime, MockAdapter | None]:
    model = MockAdapter(replies) if replies is not None else None
    return Runtime(
        SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0
    ), model


SALES_CSV = b"amount;category;includes_vat\n1'080,00;normal;oui\n540,50;reduced;non\n\n"


def test_read_csv_and_locate() -> None:
    doc = read_document("ventes.csv", SALES_CSV)
    assert doc.kind == "csv" and doc.delimiter == ";"
    assert doc.header == ["amount", "category", "includes_vat"] and len(doc.rows) == 2
    assert locate(doc, "540,50") == "line 3"
    assert len(doc.sha256) == 64


def test_read_pdf_pages() -> None:
    doc = read_document("facture.pdf", pdf_bytes("Facture 2026-014", "Total CHF 1250.40"))
    assert doc.kind == "pdf" and len(doc.pages) == 2
    assert "1250.40" in doc.pages[1]
    assert locate(doc, "1250.40") == "page 2"


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("a.csv", b"", "empty"),
        ("a.docx", b"PK..", "Unsupported"),
        ("a.pdf", b"not a pdf", "not a PDF"),
        ("scan.pdf", pdf_bytes(""), "no text layer"),
    ],
)
def test_unreadable_documents(name: str, data: bytes, message: str) -> None:
    with pytest.raises(InputValidationError, match=message):
        read_document(name, data)


def test_csv_columns_fill_a_table_without_a_model() -> None:
    rt, _ = runtime()
    doc = read_document("ventes.csv", SALES_CSV)
    fill = deterministic_fill(rt.get_skill("swiss-vat"), doc)
    assert fill is not None and fill.form.operation == "effective_method"
    assert fill.values == {
        "operation": "effective_method",
        "sales": [
            {"amount": 1080.0, "category": "normal", "includes_vat": True},
            {"amount": 540.5, "category": "reduced", "includes_vat": False},
        ],
    }
    by = {f.path: f for f in fill.fields}
    assert by["sales/1/amount"].location == "row 2, column 'amount'"
    assert by["sales/1/amount"].evidence == "540,50"


async def test_prefill_document_without_model_then_run() -> None:
    rt, _ = runtime()
    doc = read_document("ventes.csv", SALES_CSV)
    draft = await rt.prefill_document(doc, skill="swiss-vat")
    assert draft.skill == "swiss-vat" and draft.document["name"] == "ventes.csv"
    assert draft.steps[-1].id == "document_fill"
    assert {d.kind for d in draft.doubts} == {"defaults"}  # date and input tax
    result = await rt.run_skill("swiss-vat", draft.values, explain=False)
    assert result.status == "success"


def test_ambiguous_number_is_kept_as_typed_and_flagged() -> None:
    rt, _ = runtime()
    doc = read_document("v.csv", b"amount;category\n1'080.00;normal\n540,50;normal\n")
    fill = deterministic_fill(rt.get_skill("swiss-vat"), doc)
    assert fill is not None
    assert [r["amount"] for r in fill.values["sales"]] == [1080.0, "540,50"]
    from peritus.prefill import doubts_of

    invalid = [d for d in doubts_of(fill.form, fill.values, fill.fields) if d.kind == "invalid"]
    assert invalid and invalid[0].fields == ["sales/1/amount"]


def test_whole_document_skill() -> None:
    rt, _ = runtime()
    doc = read_document("data.csv", b"a,b\n1,2\n3,4\n")
    fill = deterministic_fill(rt.get_skill("csv-data-analyzer"), doc)
    assert fill is not None
    assert fill.values == {"operation": "profile", "text": "a,b\n1,2\n3,4\n"}
    assert fill.method == "whole document"


def test_number_lists_need_one_matching_operation() -> None:
    rt, _ = runtime()
    stats = rt.get_skill("statistical-analysis")
    fill = deterministic_fill(stats, read_document("v.csv", b"values\n1\n2\n3.5\n"))
    assert fill is not None and fill.values == {"operation": "describe", "values": [1, 2, 3.5]}
    # x and y match both correlation and regression: Python does not guess.
    assert deterministic_fill(stats, read_document("xy.csv", b"x;y\n1;2\n2;4\n")) is None
    fill = deterministic_fill(stats, read_document("xy.csv", b"x;y\n1;2\n2;4\n"), "regression")
    assert fill is not None and fill.values["x"] == [1, 2]


async def test_pdf_goes_to_the_model_with_locations() -> None:
    rt, model = runtime(
        [json.dumps({"operation": "extract_vat", "amount": 1250.40, "date": "2026-03-31"})]
    )
    doc = read_document(
        "facture.pdf",
        pdf_bytes(
            "Facture du 31.03.2026, IBAN CH93 0076 2011 6238 5295 7", "Total TTC CHF 1250.40"
        ),
    )
    draft = await rt.prefill_document(
        doc, instruction="Quelle TVA contient ce total ?", skill="swiss-vat"
    )
    assert model is not None and len(model.requests) == 1
    assert "facture.pdf" in model.requests[0].messages[1].content
    by = {f.path: f for f in draft.fields}
    assert by["amount"].origin == "document" and by["amount"].location == "page 2"
    assert by["date"].location == "page 1"
    assert draft.query == "Quelle TVA contient ce total ?"
    # The IBAN's digits are not "unused numbers": that check is off for documents.
    assert not any(d.kind in ("unused", "retried") for d in draft.doubts)


async def test_model_chooses_the_skill_for_a_document() -> None:
    rt, model = runtime(["swiss-vat"])
    draft = await rt.prefill_document(read_document("ventes.csv", SALES_CSV))
    assert draft.skill == "swiss-vat" and draft.operation == "effective_method"
    assert model is not None and len(model.requests) == 1  # selection only, Python read the CSV


async def test_long_document_is_refused_not_cut() -> None:
    rt, _ = runtime([])
    doc = read_document("long.txt", ("x" * 100 + "\n").encode() * (MAX_MODEL_CHARS // 100 + 5))
    with pytest.raises(InputValidationError, match="at most"):
        await rt.prefill_document(doc, skill="swiss-vat")


TEAM_CSV = "Nom;Salaire mensuel brut;Âge\nAnna Muster;6500;34\nLuca Rossi;5200,50;28\n".encode()


async def test_headers_that_name_no_field_ask_the_person_for_the_columns() -> None:
    rt, model = runtime([])  # a model is set but never asked: the person chooses the columns
    doc = read_document("team.csv", TEAM_CSV)
    draft = await rt.prefill_document(doc, skill="swiss-payroll-batch")
    assert draft.status == "columns" and not draft.values and model is not None
    assert not model.requests
    choice = draft.columns
    assert choice is not None and choice.header == ["Nom", "Salaire mensuel brut", "Âge"]
    assert choice.preview[0] == ["Anna Muster", "6500", "34"]
    targets = {c.path: c for c in choice.targets}
    assert targets["employees/name"].required and targets["employees/gross_salary"].required
    assert not targets["employees/age"].required and targets["employees/age"].found == "Âge"
    assert targets["employees/name"].found is None  # "Nom" is not "name"

    columns = {"employees/name": "Nom", "employees/gross_salary": "Salaire mensuel brut",
               "employees/age": "Âge", "employees/salaries_per_year": ""}  # fmt: skip
    draft = await rt.prefill_document(doc, skill="swiss-payroll-batch", columns=columns)
    assert draft.status in ("ready", "review")
    assert draft.values["employees"] == [
        {"name": "Anna Muster", "gross_salary": 6500.0, "age": 34},
        {"name": "Luca Rossi", "gross_salary": 5200.5, "age": 28},
    ]
    by = {f.path: f for f in draft.fields}
    assert by["employees/1/gross_salary"].location == "row 2, column 'Salaire mensuel brut'"


async def test_a_required_column_left_out_asks_again() -> None:
    rt, _ = runtime()
    doc = read_document("team.csv", TEAM_CSV)
    draft = await rt.prefill_document(
        doc, skill="swiss-payroll-batch", columns={"employees/name": "Nom"}
    )
    assert draft.status == "columns"
