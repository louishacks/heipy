"""Questions about CSV and Excel tables (DuckDB in a worker) and file readers (Excel, PDF)."""

from __future__ import annotations

import datetime as dt
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from heipy import Runtime, SkillRegistry, readers
from heipy.documents import deterministic_fill, read_document
from heipy.errors import InputValidationError, ToolError
from heipy.models import MockAdapter
from heipy.tools import default_registry
from heipy.tools.tables import AnalyzeInput, TableResult, VerifyInput, analyze, verify

openpyxl = pytest.importorskip("openpyxl")
pytest.importorskip("duckdb")

SKILLS = Path(__file__).resolve().parents[1] / "skills"

SALES = """Client;Date;Montant;Statut
Migros;05.01.2026;1'250.50;payé
Coop;15.01.2026;300.00;ouvert
Migros;02.02.2026;99.95;payé
Migros;02.02.2026;99.95;payé
Denner;03.03.2026;abc;payé
"""


def run(**request: Any) -> TableResult:
    result = analyze(AnalyzeInput.model_validate(request))
    check = verify(VerifyInput.model_validate({"request": request, "computed": result}))
    assert check.consistent, check
    return result


def xlsx(*rows: list[Any], title: str = "Ventes") -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# --------------------------------------------------------------------------- totals


def test_totals_per_client_with_exact_decimals() -> None:
    r = run(operation="totals", text=SALES, value_column="montant", group_by=["client"])
    assert {g.label: g.value for g in r.groups} == {
        "Migros": 1450.40,  # 1'250.50 + 99.95 + 99.95
        "Coop": 300.0,
        "Denner": None,
    }
    assert [g.count for g in r.groups] == [3, 1, 1]
    assert r.total == 1750.40 and r.rows_used == 5 and r.rows_without_value == 1
    assert "Rows without a number in 'Montant', left out: 1." in r.warnings
    assert r.method.startswith("Sum of 'Montant'; per 'Client'; ")


def test_totals_per_month_with_a_filter() -> None:
    r = run(
        operation="totals",
        text=SALES,
        value_column="Montant",
        period="month",
        filters=[{"column": "Statut", "op": "equals", "value": "PAYÉ"}],
    )
    assert [(g.period, g.value, g.count) for g in r.groups] == [
        ("2026-01", 1250.5, 1),
        ("2026-02", 199.9, 2),
        ("2026-03", None, 1),
    ]
    assert r.rows_used == 4  # Coop is "ouvert"
    assert "; per month of 'Date'; where 'Statut' equals 'PAYÉ'" in r.method  # found by name


def test_count_mean_and_numeric_filters() -> None:
    count = run(
        operation="totals",
        text=SALES,
        aggregate="count",
        filters=[{"column": "Montant", "op": "greater", "value": "100"}],
    )
    assert count.rows_used == 2 and count.total is None  # 1'250.50 and 300.00
    mean = run(operation="totals", text=SALES, value_column="Montant", aggregate="mean")
    assert mean.total == pytest.approx((1250.50 + 300 + 99.95 * 2) / 4)
    since = run(
        operation="totals",
        text=SALES,
        value_column="Montant",
        filters=[{"column": "Date", "op": "from", "value": "01.02.2026"}],
    )
    assert since.total == pytest.approx(199.90) and since.rows_used == 3


def test_top_groups_and_quarters() -> None:
    r = run(operation="totals", text=SALES, value_column="Montant", group_by=["Client"], top=1)
    assert [g.label for g in r.groups] == ["Migros"]
    q = run(operation="totals", text=SALES, value_column="Montant", period="quarter")
    assert [g.label for g in q.groups] == ["2026-Q1"] and q.groups[0].value == 1750.40


def test_mixed_decimal_conventions_never_inflate_a_value() -> None:
    # "300,00" among 1'250.50: not read as 30000.
    text = "Client;Montant\nA;1'250.50\nB;300,00\nC;10.00\nD;5.25\n"
    r = run(operation="totals", text=text, value_column="Montant")
    assert r.total == 1265.75 and r.rows_without_value == 1


def test_bank_export_trailing_minus() -> None:
    r = run(operation="totals", text="Date;Betrag\n01.01.2026;120.00-\n02.01.2026;50.00\n",
            value_column="Betrag")  # fmt: skip
    assert r.total == -70.0


def test_case_variants_are_reported_not_merged() -> None:
    text = "Client,Amount\nMigros,10\nmigros,5\n"
    r = run(operation="totals", text=text, value_column="Amount", group_by=["Client"])
    assert len(r.groups) == 2 and any("differ only by case" in w for w in r.warnings)


def test_unknown_columns_and_text_values_are_refused() -> None:
    with pytest.raises(ToolError, match="No column 'Prix'.*'Montant'"):
        analyze(AnalyzeInput.model_validate(
            {"operation": "totals", "text": SALES, "value_column": "Prix"}))  # fmt: skip
    with pytest.raises(ToolError, match="does not hold numbers"):
        analyze(AnalyzeInput.model_validate(
            {"operation": "totals", "text": SALES, "value_column": "Client"}))  # fmt: skip
    with pytest.raises(ToolError, match="Name the column"):
        analyze(AnalyzeInput.model_validate({"operation": "totals", "text": SALES}))


def test_names_and_values_never_reach_the_sql() -> None:
    hostile = "x'); DROP TABLE t; --"
    text = f'"{hostile}",Amount\n"{hostile}",1\nb,2\n'
    r = run(
        operation="totals",
        text=text,
        value_column="Amount",
        group_by=[hostile],
        filters=[{"column": hostile, "op": "contains", "value": "'); DROP TABLE"}],
    )
    assert r.total == 1.0 and r.groups[0].keys == {hostile: hostile}
    # The worker cannot reach the file system either.
    from heipy.tools import tables

    with pytest.raises(ToolError):
        tables._query("SELECT * FROM read_csv('/etc/hostname')", [], {"t": {"a": [1]}})


# --------------------------------------------------------------------------- duplicates


def test_duplicates_on_columns_and_whole_rows() -> None:
    r = run(operation="duplicates", text=SALES, columns=["Client", "Montant"])
    assert r.duplicate_groups == 1 and r.duplicate_rows == 1
    assert r.duplicates[0].lines == [4, 5] and r.duplicates[0].label == "Migros · 99.95"
    whole = run(operation="duplicates", text="a,b\n1,x\n1.0,X \n2,y\n")
    assert whole.duplicate_rows == 1  # 1 = 1.0 and "x" = "X "


# --------------------------------------------------------------------------- compare


def test_compare_two_files_by_key() -> None:
    other = (
        "Client,Date,Montant\nMigros,2026-01-05,1250.5\nCoop,2026-01-15,310\nVolg,2026-03-01,5\n"
    )
    r = run(operation="compare", text=SALES, other_text=other, key_columns=["Client", "Date"])
    c = r.comparison
    assert c is not None
    assert (c.matched, c.unchanged, c.changed_rows) == (2, 1, 1)  # 1'250.50 = 1250.5
    assert c.changes[0].model_dump() == {
        "key": "Coop · 15.01.2026", "column": "Montant", "first": "300.00", "second": "310"
    }  # fmt: skip
    assert c.only_in_first_keys == ["Migros · 02.02.2026", "Denner · 03.03.2026"]
    assert c.only_in_second_keys == ["Volg · 2026-03-01"]
    assert any("repeat a key" in w for w in r.warnings)


# --------------------------------------------------------------------------- Excel


def test_excel_sheet_becomes_a_table() -> None:
    data = xlsx([None], ["Client", "Date", "Montant"],
                ["Migros", dt.datetime(2026, 1, 5), 1250.5], ["Coop", dt.date(2026, 2, 1), 99],
                ["X", "=1+1", None])  # fmt: skip
    read = readers.read_xlsx(data, max_rows=100, max_columns=50)
    assert read["sheet"] == "Ventes" and read["header"] == ["Client", "Date", "Montant"]
    # Formulas are never computed: a formula without a saved value is empty.
    assert read["rows"] == [["Migros", "2026-01-05", "1250.5"], ["Coop", "2026-02-01", "99"],
                            ["X", "", ""]]  # fmt: skip
    doc = read_document("ventes.xlsx", data)
    assert doc.kind == "xlsx" and doc.sheet == "Ventes" and doc.header[2] == "Montant"


def test_excel_title_rows_before_the_header_are_skipped() -> None:
    # An export with a title and the company above the header: the header is the first row
    # filling more than half as many cells as the widest (here 4), so 1 or 2 cells is a title.
    data = xlsx(["Saldenliste per 31.12.2026"], ["Muster AG", "Bern"], [None],
                ["Konto", "Bezeichnung", "Saldo 2026", "Saldo 2025"],
                [1020, "Bank", 10000, 35000], [2800, "Aktienkapital", -10000, -35000])  # fmt: skip
    read = readers.read_xlsx(data, max_rows=100, max_columns=50)
    assert read["header"] == ["Konto", "Bezeichnung", "Saldo 2026", "Saldo 2025"]
    assert read["rows"] == [["1020", "Bank", "10000", "35000"],
                            ["2800", "Aktienkapital", "-10000", "-35000"]]  # fmt: skip


def test_excel_from_the_data_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEIPY_DATA_DIR", str(tmp_path))
    (tmp_path / "v.xlsx").write_bytes(xlsx(["Client", "Montant"], ["A", 10], ["A", 2.5]))
    r = run(operation="totals", path="v.xlsx", value_column="Montant", group_by=["Client"])
    assert r.groups[0].value == 12.5
    with pytest.raises(ToolError, match="No sheet 'Autre'"):
        analyze(AnalyzeInput.model_validate(
            {"operation": "profile", "path": "v.xlsx", "sheet": "Autre"}))  # fmt: skip


def test_bad_excel_files_are_refused() -> None:
    with pytest.raises(InputValidationError, match="not an Excel"):
        read_document("a.xlsx", b"hello")
    with pytest.raises(InputValidationError, match="zip"):
        read_document("a.xlsx", b"PK\x03\x04garbage")
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", "<x/>")
        z.writestr("xl/worksheets/sheet1.xml", "0" * (50 * 1024 * 1024))
    with pytest.raises(InputValidationError, match="compressed suspiciously"):
        read_document("bomb.xlsx", bomb.getvalue())


# --------------------------------------------------------------------------- documents


def runtime(replies: list[str] | None = None) -> tuple[Runtime, MockAdapter | None]:
    model = MockAdapter(replies) if replies is not None else None
    skills = SkillRegistry.discover(SKILLS)
    return Runtime(skills, default_registry(), model, retry_delay_s=0), model


def test_excel_and_pdf_tables_fill_csv_skills() -> None:
    rt, _ = runtime()
    data = xlsx(["Date", "Montant"], [dt.date(2026, 1, 5), 100], [dt.date(2026, 2, 5), -40.5])
    fill = deterministic_fill(
        rt.get_skill("accounting-export-summary"), read_document("x.xlsx", data)
    )
    assert fill is not None
    assert fill.values["text"] == "Date,Montant\n2026-01-05,100\n2026-02-05,-40.5\n"
    assert "sheet 'Ventes'" in (fill.fields[0].evidence or "")
    pdf = read_document.__globals__["Document"](
        name="r.pdf", kind="pdf", size=1, sha256="x", text="t", pages=["t"],
        tables=[[["Date", "Amount"], ["2026-01-01", "5"]], [["Date", "Amount"], ["2026-01-02", "7"]]],
    )  # fmt: skip
    assert pdf.table_text() == "Date,Amount\n2026-01-01,5\n2026-01-02,7\n"


async def test_question_about_an_uploaded_file_sends_only_the_header() -> None:
    reply = {"operation": "totals", "value_column": "Montant", "group_by": ["Client"],
             "text": "Client;Date;Montant"}  # fmt: skip
    rt, model = runtime([json.dumps(reply)])
    rows = "".join(f"Client{i % 7};05.01.2026;{i}.50\n" for i in range(200))
    doc = read_document("ventes.csv", ("Client;Date;Montant\n" + rows).encode())
    draft = await rt.prefill_document(
        doc, instruction="Total par client ?", skill="csv-data-analyzer"
    )
    assert model is not None and len(model.requests) == 1
    sent = "\n".join(m.content for m in model.requests[0].messages)
    assert "Client0;05.01.2026;0.50" in sent and "Client6;05.01.2026;199.50" not in sent
    assert draft.operation == "totals" and draft.values["text"] == doc.text  # the whole file
    source = next(f for f in draft.fields if f.path == "text")
    assert source.origin == "document"
    result = await rt.run_skill("csv-data-analyzer", draft.values, explain=False)
    assert result.status == "success", result.error
    assert result.data["total"] == sum(i + 0.5 for i in range(200))
    # Without a question, Python alone profiles the file.
    plain = await rt.prefill_document(doc, skill="csv-data-analyzer")
    assert plain.operation == "profile" and len(model.requests) == 1


async def test_explanation_does_not_send_the_uploaded_file() -> None:
    rt, model = runtime(["Le total est de 20 100."])
    rows = "".join(f"Client{i};05.01.2026;{i}.50\n" for i in range(200))
    doc = read_document("ventes.csv", ("Client;Date;Montant\n" + rows).encode())
    draft = await rt.prefill_document(doc, skill="csv-data-analyzer")
    result = await rt.run_skill("csv-data-analyzer", draft.values, explain=True)
    assert result.status == "success", result.error
    assert model is not None and len(model.requests) == 1
    sent = "\n".join(m.content for m in model.requests[0].messages)
    assert "Client199;05.01.2026" not in sent and "Client0;05.01.2026" not in sent
    assert "file content, 201 lines, not sent to the model" in sent
