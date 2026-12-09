"""Documents that fill a form: CSV and Excel read by Python, PDF reduced to its text layer.

A document never runs anything by itself. It becomes a `Document` (text, plus the cells
of a CSV or the pages of a PDF), then either fills a form deterministically or is given
to the extraction model as the text to read, and the result is a `prefill.Draft` the
person confirms.

Deterministic fills, tried first:
- a skill that declares `documents: {csv: text}` in `skill.yaml` receives the whole file
  in that input (e.g. `csv-data-analyzer`; `{xml: statement}` for camt.053 statements).
  An Excel sheet, or the tables of a PDF (a bank statement), reach the same input as CSV
  text when the skill declares no target of their own;
- a CSV whose headers name the columns of a `table` field (VAT sales: amount, category…)
  or the `number_list` fields of exactly one operation fills them cell by cell.

Otherwise the text goes to the model, bounded by `MAX_MODEL_CHARS`; a longer document is
refused rather than cut. Scanned PDFs (no text layer) are refused too: there is no OCR.

Uploads are untrusted. The bytes are only parsed in memory, never written, rendered or
executed. Excel and PDF files are parsed in a worker process with a time limit and a memory
cap (`heipy.readers`): a PDF is reduced to its text layer and ruled tables (scripts,
forms, attachments and links are ignored), an Excel sheet to the cached values of its
cells (formulas are not computed, macros not read). Any parser failure becomes an
`InputValidationError`, and sizes are bounded (bytes, pages, extracted text, rows,
columns). The file name is reduced to a short base
name, since it is echoed back to the person and given to the model.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import re
import unicodedata
from typing import Any, Literal

from pydantic import BaseModel, Field

from heipy import catalog, readers
from heipy.catalog import Form, FormField
from heipy.errors import InputValidationError, ToolError
from heipy.prefill import ColumnChoice, ColumnTarget, FieldSource
from heipy.skills import Skill
from heipy.tools import data as csvdata
from heipy.tools import payments

Kind = Literal["csv", "xlsx", "pdf", "text", "xml"]
MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 50
MAX_ROWS = 10_000
MAX_COLUMNS = 500
MAX_TEXT_CHARS = 2_000_000  # text extracted from one PDF
MAX_NAME = 120
MAX_MODEL_CHARS = 12_000  # text of a document the extraction model may read
SUFFIXES: dict[str, Kind] = {
    ".csv": "csv",
    ".tsv": "csv",
    ".xlsx": "xlsx",
    ".xlsm": "xlsx",  # macros are never read
    ".pdf": "pdf",
    ".txt": "text",
    ".md": "text",
    ".xml": "xml",  # e.g. camt.053 bank statements, passed whole to a skill
}
_POINT = re.compile(r"^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?%?$")  # 1,080.50 or 1080.50
_COMMA = re.compile(r"^[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?%?$")  # 1.080,50 or 1080,50
_TRUE = {"true", "yes", "oui", "ja", "si", "sì", "1", "x"}
_FALSE = {"false", "no", "non", "nein", "0", ""}


class QrCode(BaseModel):
    """A Swiss QR Code found on a PDF page (the payment part of a QR-bill)."""

    page: int
    text: str


class Document(BaseModel):
    name: str
    kind: Kind
    size: int
    sha256: str
    text: str
    pages: list[str] = Field(default_factory=list)  # PDF: text of each page
    header: list[str] = Field(default_factory=list)  # CSV, Excel
    rows: list[list[str]] = Field(default_factory=list)  # cells, without the header
    delimiter: str | None = None
    sheet: str | None = None  # Excel: the sheet read
    tables: list[list[list[str]]] = Field(default_factory=list)  # PDF: ruled tables
    qr_codes: list[QrCode] = Field(default_factory=list)  # PDF: Swiss QR Codes

    def table_text(self) -> str | None:
        """The document as CSV text: a CSV as uploaded, an Excel sheet, or the tables of a
        PDF that share the most common header (a statement continued over pages)."""
        if self.kind == "csv":
            return self.text
        if self.kind == "xlsx":
            return _to_csv(self.header, self.rows)
        if self.kind == "pdf" and self.tables:
            groups: dict[tuple[str, ...], list[list[str]]] = {}
            for table in self.tables:
                groups.setdefault(tuple(table[0]), []).extend(table[1:])
            header, rows = max(groups.items(), key=lambda kv: len(kv[1]))
            return _to_csv(list(header), [r for r in rows if r != list(header)])
        return None


class DocumentFill(BaseModel):
    """Values read from a document without a model."""

    form: Form
    values: dict[str, Any]
    fields: list[FieldSource]
    method: str  # how the values were read, for the trace


# --------------------------------------------------------------------------- reading


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise InputValidationError("Cannot decode the file (tried UTF-8 and Windows-1252)")


def safe_name(name: str | None) -> str:
    """A displayable base name: no directories, no control characters, bounded length."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = "".join(ch for ch in base if ch.isprintable()).strip().lstrip(".")
    if not base:
        return "upload"
    if len(base) > MAX_NAME:
        _, dot, suffix = base.rpartition(".")
        keep = suffix if dot and len(suffix) <= 8 else ""
        base = base[: MAX_NAME - len(keep) - 1] + ("." + keep if keep else "")
    return base


def _kind(name: str, data: bytes) -> Kind:
    if data.startswith(b"%PDF-"):
        return "pdf"
    suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suffix not in SUFFIXES:
        raise InputValidationError(
            f"Unsupported file type '{suffix or name}' (CSV, Excel, PDF, XML or text)"
        )
    kind = SUFFIXES[suffix]
    if kind == "pdf":
        raise InputValidationError("The file is named .pdf but is not a PDF")
    if kind == "xlsx" and not data.startswith(b"PK"):
        raise InputValidationError("The file is named .xlsx but is not an Excel workbook")
    return kind


def _to_csv(header: list[str], rows: list[list[str]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def _read_pdf(data: bytes) -> tuple[list[str], list[list[list[str]]], list[QrCode]]:
    try:
        read = readers.read_pdf(data, max_pages=MAX_PAGES, max_chars=MAX_TEXT_CHARS)
    except ToolError as exc:  # untrusted input: any parser failure is a refused file
        raise InputValidationError(str(exc)) from exc
    pages: list[str] = read["pages"]
    codes = [QrCode(**c) for c in read.get("qr_codes", [])]
    if not any(pages) and not codes:
        raise InputValidationError(
            "The PDF has no text layer (a scan?). Text recognition (OCR) is not supported."
        )
    return pages, [t["rows"] for t in read["tables"]], codes


def _read_xlsx(data: bytes) -> tuple[str, list[str], list[list[str]]]:
    try:
        read = readers.read_xlsx(data, max_rows=MAX_ROWS, max_columns=MAX_COLUMNS)
    except ToolError as exc:
        raise InputValidationError(str(exc)) from exc
    if read["truncated"]:
        raise InputValidationError(f"The sheet has more than {MAX_ROWS} rows")
    if not read["rows"]:
        raise InputValidationError(f"The sheet '{read['sheet']}' has a header but no rows")
    return read["sheet"], read["header"], read["rows"]


def _read_csv(text: str) -> tuple[str, list[str], list[list[str]]]:
    if not text.strip():
        raise InputValidationError("The CSV is empty")
    delimiter = csvdata._sniff_delimiter(text[:20_000])
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = [h.strip() for h in next(reader, [])]
    except csv.Error as exc:
        raise InputValidationError(f"Cannot read the CSV: {exc}") from exc
    if len(header) > MAX_COLUMNS:
        raise InputValidationError(f"The CSV has more than {MAX_COLUMNS} columns")
    rows: list[list[str]] = []
    try:
        read = list(_bounded(reader))
    except csv.Error as exc:
        raise InputValidationError(f"Cannot read the CSV: {exc}") from exc
    for row in read:
        if not any(cell.strip() for cell in row):
            continue
        if len(rows) >= MAX_ROWS:
            raise InputValidationError(f"The CSV has more than {MAX_ROWS} rows")
        rows.append((row + [""] * len(header))[: len(header)])
    return delimiter, header, rows


def _bounded(reader: Any) -> Any:
    # Blank lines do not count towards MAX_ROWS, so stop the reader itself well past it.
    for i, row in enumerate(reader):
        if i > 4 * MAX_ROWS:
            raise InputValidationError(f"The CSV has more than {MAX_ROWS} rows")
        yield row


def read_document(name: str, data: bytes) -> Document:
    """Read an uploaded file. Raises InputValidationError for what cannot be read."""
    name = safe_name(name)
    if not data:
        raise InputValidationError("The file is empty")
    if len(data) > MAX_BYTES:
        raise InputValidationError(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB")
    kind = _kind(name, data)
    base: dict[str, Any] = {
        "name": name,
        "kind": kind,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    if kind == "pdf":
        pages, tables, codes = _read_pdf(data)
        text = "\n\n".join(f"[page {i}]\n{p}" for i, p in enumerate(pages, 1))
        return Document(**base, text=text, pages=pages, tables=tables, qr_codes=codes)
    if kind == "xlsx":
        sheet, header, rows = _read_xlsx(data)
        text = _to_csv(header, rows)
        return Document(**base, text=text, header=header, rows=rows, delimiter=",", sheet=sheet)
    text = _decode(data)
    if "\x00" in text:
        raise InputValidationError("The file contains binary data: not a CSV or text file")
    if kind == "csv":
        delimiter, header, rows = _read_csv(text)
        return Document(**base, text=text, header=header, rows=rows, delimiter=delimiter)
    return Document(**base, text=text)


def locate(doc: Document, evidence: str | None) -> str | None:
    """Where the words `evidence` first appear: "page 2" in a PDF, "line 4" otherwise."""
    if not evidence:
        return None
    needle = evidence.lower()
    if doc.pages:
        for i, page in enumerate(doc.pages, 1):
            if needle in page.lower():
                return f"page {i}"
        return None
    for i, line in enumerate(doc.text.splitlines(), 1):
        if needle in line.lower():
            return f"line {i}"
    return None


# --------------------------------------------------------------------------- deterministic


def _key(text: str) -> str:
    """Header and field names compared without case, accents or separators: "Âge" = "age"."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[\s_\-]+", "_", plain.strip().lower())


# Columns chosen by the person: value path ("employees/name", "values") -> file column header,
# "" for none. A path left out is found by name.
Columns = dict[str, str]


def _column(
    header: list[str], field: FormField, path: str, chosen: Columns | None = None
) -> int | None:
    if chosen is not None and path in chosen:
        hits = [i for i, h in enumerate(header) if h == chosen[path]] if chosen[path] else []
        return hits[0] if hits else None
    names = {_key(field.name), _key(field.label)}
    hits = [i for i, h in enumerate(header) if _key(h) in names]
    return hits[0] if len(hits) == 1 else None


def _cell(raw: str, field: FormField, decimal: str) -> tuple[bool, Any]:
    """(ok, value) for one cell; an empty cell is (False, None) and leaves the default."""
    v = raw.strip()
    if v.lower() in csvdata.MISSING and field.type != "boolean":
        return False, None
    if field.type in ("number", "integer"):
        clean = csvdata._clean_number(v)
        pattern = _COMMA if decimal == "," else _POINT
        x = csvdata._to_number(clean.rstrip("%"), decimal) if pattern.match(clean) else None
        if x is None:
            return True, v  # kept as typed: validation will show it to the person
        if field.display == "percent" and clean.endswith("%"):
            x = x / 100
        return True, int(x) if field.type == "integer" and x == int(x) else x
    if field.type == "boolean":
        low = v.lower()
        return (True, True) if low in _TRUE else (True, False) if low in _FALSE else (True, v)
    if field.type == "choice" and field.choices:
        match = [c for c in field.choices if str(c).lower() == v.lower()]
        return True, match[0] if match else v
    if field.type == "date":
        d = csvdata._to_date(v)
        return True, d.isoformat() if d else v
    return True, v


def _decimal(doc: Document, col: int) -> str:
    return csvdata._decimal_style([r[col] for r in doc.rows], doc.delimiter or ",")


def _table_fill(
    doc: Document, form: Form, field: FormField, chosen: Columns | None = None
) -> tuple[list[Any], list[Any]] | None:
    columns = {
        c.name: _column(doc.header, c, f"{field.name}/{c.name}", chosen) for c in field.fields or []
    }
    required = [c.name for c in field.fields or [] if c.required]
    if not all(columns.get(name) is not None for name in required):
        return None
    if not any(i is not None for i in columns.values()):
        return None
    rows, sources = [], []
    for r, row in enumerate(doc.rows):
        out = {}
        for c in field.fields or []:
            i = columns[c.name]
            if i is None:
                continue
            ok, value = _cell(row[i], c, _decimal(doc, i))
            if ok:
                out[c.name] = value
                sources.append(
                    FieldSource(
                        path=f"{field.name}/{r}/{c.name}",
                        value=value,
                        origin="document",
                        evidence=row[i].strip(),
                        location=f"row {r + 1}, column '{doc.header[i]}'",
                    )
                )
        rows.append(out)
    return rows, sources


def _list_fill(
    doc: Document, field: FormField, chosen: Columns | None = None
) -> tuple[list[Any], FieldSource] | None:
    i = _column(doc.header, field, field.name, chosen)
    if i is None:
        return None
    decimal = _decimal(doc, i)
    values = []
    for row in doc.rows:
        ok, value = _cell(row[i], FormField(name=field.name, label="", type="number"), decimal)
        if ok:
            values.append(value)
    source = FieldSource(
        path=field.name,
        value=values,
        origin="document",
        evidence=f"{len(values)} values",
        location=f"column '{doc.header[i]}'",
    )
    return values, source


def _form_fill(doc: Document, form: Form, chosen: Columns | None = None) -> DocumentFill | None:
    values: dict[str, Any] = {}
    sources: list[FieldSource] = []
    for f in form.fields:
        if f.type == "table":
            filled = _table_fill(doc, form, f, chosen)
            if filled is None:
                if f.required:
                    return None
                continue
            values[f.name], more = filled
            sources += more
        elif f.type == "number_list":
            listed = _list_fill(doc, f, chosen)
            if listed is None:
                if f.required:
                    return None
                continue
            values[f.name], source = listed
            sources.append(source)
    if not values:
        return None
    if form.operation is not None:
        values = {"operation": form.operation, **values}
    for f in form.fields:
        if f.name not in values and not f.required:
            sources.append(FieldSource(path=f.name, value=f.default, origin="default"))
    return DocumentFill(form=form, values=values, fields=sources, method="csv columns")


def column_choice(
    skill: Skill, doc: Document, operation: str | None = None
) -> tuple[Form, ColumnChoice] | None:
    """For a table file whose headers do not name the fields: the first form that takes
    columns (a table or a list of numbers) and what the person must match."""
    if doc.kind not in ("csv", "xlsx") or not doc.header:
        return None
    for form in catalog.forms(skill):
        if operation is not None and form.operation != operation:
            continue
        targets: list[ColumnTarget] = []
        for f in form.fields:
            if f.type == "table":
                for c in f.fields or []:
                    i = _column(doc.header, c, f"{f.name}/{c.name}")
                    found = doc.header[i] if i is not None else None
                    targets.append(
                        ColumnTarget(path=f"{f.name}/{c.name}", required=c.required, found=found)
                    )
            elif f.type == "number_list":
                i = _column(doc.header, f, f.name)
                found = doc.header[i] if i is not None else None
                targets.append(ColumnTarget(path=f.name, required=f.required, found=found))
        if targets:
            return form, ColumnChoice(header=doc.header, preview=doc.rows[:3], targets=targets)
    return None


def deterministic_fill(
    skill: Skill, doc: Document, operation: str | None = None, columns: Columns | None = None
) -> DocumentFill | None:
    """Values read from the document by Python alone, or None when it takes a model."""
    available = catalog.forms(skill)
    if operation is not None:
        available = [f for f in available if f.operation == operation]
    target = skill.spec.documents.get(doc.kind)
    content: str | None = doc.text
    if target is None and doc.kind in ("xlsx", "pdf"):
        target, content = skill.spec.documents.get("csv"), doc.table_text()
    if target is not None and content is not None:
        what = (
            f"sheet '{doc.sheet}'"
            if doc.kind == "xlsx"
            else "the tables of the PDF"
            if doc.kind == "pdf" and content is not doc.text
            else "the whole file"
        )
        for form in available:
            if any(f.name == target for f in form.fields):
                values: dict[str, Any] = {target: content}
                if form.operation is not None:
                    values = {"operation": form.operation, **values}
                source = FieldSource(
                    path=target,
                    value=doc.name,
                    origin="document",
                    evidence=f"{what} ({doc.size} bytes)",
                )
                return DocumentFill(
                    form=form, values=values, fields=[source], method="whole document"
                )
    if doc.kind not in ("csv", "xlsx"):
        return None
    fills = [fill for form in available if (fill := _form_fill(doc, form, columns)) is not None]
    return fills[0] if len(fills) == 1 else None


PREVIEW_ROWS = 5


def preview_text(doc: Document, content: str, target: str, instruction: str) -> str:
    """What the model reads to answer a question about a whole file: the request, the
    header and the first rows. Python puts the whole file into `target` itself."""
    lines = content.splitlines()
    shown = "\n".join(line[:500] for line in lines[: PREVIEW_ROWS + 1])
    where = f", sheet '{doc.sheet}'" if doc.sheet else ""
    return (
        f"{instruction.strip()}\n\n"
        f"Document '{doc.name}'{where}: a table of {max(len(lines) - 1, 0)} rows. Its header "
        f"and first rows follow; the whole table is passed in '{target}' by the program, so "
        f"leave '{target}' empty and copy column names exactly as written.\n{shown}"
    )


QR_TARGETS = {"total": "amount", "iban": "account", "date": "invoice_date", "uid": "uid"}


def qr_fill(skill: Skill, doc: Document, operation: str | None = None) -> DocumentFill | None:
    """Values read by Python from the Swiss QR Code of a PDF, for a form with `qr_payload`.

    The payload is decoded from the image of the code (not from the text layer); the amount,
    the account and, when the bill carries Swico S1 billing information, the invoice date
    and the UID are read from it."""
    if not doc.qr_codes:
        return None
    forms = [
        f
        for f in catalog.forms(skill)
        if (operation is None or f.operation == operation)
        and any(x.name == "qr_payload" for x in f.fields)
    ]
    if len(forms) != 1:
        return None
    form, code = forms[0], doc.qr_codes[0]
    try:
        bill = payments.read_payload(code.text)
    except ToolError:
        return None
    read: dict[str, Any] = {"amount": bill.amount, "account": bill.account}
    if bill.billing_info is not None:
        read["invoice_date"] = bill.billing_info.invoice_date
        read["uid"] = bill.billing_info.uid
    names = {f.name for f in form.fields}
    values: dict[str, Any] = {"qr_payload": code.text}
    for target, key in QR_TARGETS.items():
        if target in names and read.get(key) is not None:
            value = read[key]
            values[target] = value.isoformat() if isinstance(value, dt.date) else value
    where = f"page {code.page}"
    fields = [
        FieldSource(path=k, value=v, origin="document", evidence="Swiss QR Code", location=where)
        for k, v in values.items()
    ]
    if form.operation is not None:
        values = {"operation": form.operation, **values}
    return DocumentFill(form=form, values=values, fields=fields, method="Swiss QR Code")


def model_text(doc: Document, instruction: str | None = None) -> str:
    """The text the extraction model reads: the person's instruction, then the document."""
    if len(doc.text) > MAX_MODEL_CHARS:
        raise InputValidationError(
            f"The document has {len(doc.text):,} characters; the model reads at most "
            f"{MAX_MODEL_CHARS:,}. Fill the form by hand or upload a shorter extract."
        )
    head = f"{instruction.strip()}\n\n" if instruction and instruction.strip() else ""
    return f"{head}Document '{doc.name}':\n{doc.text}"
