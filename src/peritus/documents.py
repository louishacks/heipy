"""Documents that fill a form: CSV read by Python, PDF reduced to its text layer.

A document never runs anything by itself. It becomes a `Document` (text, plus the cells
of a CSV or the pages of a PDF), then either fills a form deterministically or is given
to the extraction model as the text to read, and the result is a `prefill.Draft` the
person confirms.

Deterministic fills, tried first:
- a skill that declares `documents: {csv: text}` in `skill.yaml` receives the whole file
  in that input (e.g. `csv-data-analyzer`; `{xml: statement}` for camt.053 statements);
- a CSV whose headers name the columns of a `table` field (VAT sales: amount, category…)
  or the `number_list` fields of exactly one operation fills them cell by cell.

Otherwise the text goes to the model, bounded by `MAX_MODEL_CHARS`; a longer document is
refused rather than cut. Scanned PDFs (no text layer) are refused too: there is no OCR.

Uploads are untrusted. The bytes are only parsed in memory, never written, rendered or
executed: a PDF is reduced to its text layer (scripts, forms, attachments and links are
ignored), any parser failure becomes an `InputValidationError`, and sizes are bounded
(bytes, pages, extracted text, rows, columns). The file name is reduced to a short base
name, since it is echoed back to the person and given to the model.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from peritus import catalog
from peritus.catalog import Form, FormField
from peritus.errors import InputValidationError
from peritus.prefill import FieldSource
from peritus.skills import Skill
from peritus.tools import data as csvdata

Kind = Literal["csv", "pdf", "text", "xml"]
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
    ".pdf": "pdf",
    ".txt": "text",
    ".md": "text",
    ".xml": "xml",  # e.g. camt.053 bank statements, passed whole to a skill
}
_POINT = re.compile(r"^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?%?$")  # 1,080.50 or 1080.50
_COMMA = re.compile(r"^[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?%?$")  # 1.080,50 or 1080,50
_TRUE = {"true", "yes", "oui", "ja", "si", "sì", "1", "x"}
_FALSE = {"false", "no", "non", "nein", "0", ""}


class Document(BaseModel):
    name: str
    kind: Kind
    size: int
    sha256: str
    text: str
    pages: list[str] = Field(default_factory=list)  # PDF: text of each page
    header: list[str] = Field(default_factory=list)  # CSV
    rows: list[list[str]] = Field(default_factory=list)  # CSV cells, without the header
    delimiter: str | None = None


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
            f"Unsupported file type '{suffix or name}' (CSV, PDF, XML or text)"
        )
    kind = SUFFIXES[suffix]
    if kind == "pdf":
        raise InputValidationError("The file is named .pdf but is not a PDF")
    return kind


def _read_pdf(data: bytes) -> list[str]:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # optional dependency
        raise InputValidationError(
            "Reading PDF needs the 'documents' extra (uv sync --extra documents)"
        ) from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise InputValidationError("The PDF is encrypted")
        if len(reader.pages) > MAX_PAGES:
            raise InputValidationError(f"The PDF has more than {MAX_PAGES} pages")
        pages: list[str] = []
        total = 0
        for page in reader.pages:
            text = (page.extract_text() or "").strip()
            total += len(text)
            if total > MAX_TEXT_CHARS:
                raise InputValidationError(
                    f"The PDF has more than {MAX_TEXT_CHARS:,} characters of text"
                )
            pages.append(text)
    except InputValidationError:
        raise
    except PdfReadError as exc:
        raise InputValidationError(f"Cannot read the PDF: {exc}") from exc
    except Exception as exc:  # untrusted input: any parser failure is a refused file
        raise InputValidationError("Cannot read the PDF (damaged or unsupported)") from exc
    if not any(pages):
        raise InputValidationError(
            "The PDF has no text layer (a scan?). Text recognition (OCR) is not supported."
        )
    return pages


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
        pages = _read_pdf(data)
        text = "\n\n".join(f"[page {i}]\n{p}" for i, p in enumerate(pages, 1))
        return Document(**base, text=text, pages=pages)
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
    return re.sub(r"[\s_\-]+", "_", text.strip().lower())


def _column(header: list[str], field: FormField) -> int | None:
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


def _table_fill(doc: Document, form: Form, field: FormField) -> tuple[list[Any], list[Any]] | None:
    columns = {c.name: _column(doc.header, c) for c in field.fields or []}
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


def _list_fill(doc: Document, field: FormField) -> tuple[list[Any], FieldSource] | None:
    i = _column(doc.header, field)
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


def _form_fill(doc: Document, form: Form) -> DocumentFill | None:
    values: dict[str, Any] = {}
    sources: list[FieldSource] = []
    for f in form.fields:
        if f.type == "table":
            filled = _table_fill(doc, form, f)
            if filled is None:
                if f.required:
                    return None
                continue
            values[f.name], more = filled
            sources += more
        elif f.type == "number_list":
            listed = _list_fill(doc, f)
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


def deterministic_fill(
    skill: Skill, doc: Document, operation: str | None = None
) -> DocumentFill | None:
    """Values read from the document by Python alone, or None when it takes a model."""
    available = catalog.forms(skill)
    if operation is not None:
        available = [f for f in available if f.operation == operation]
    target = skill.spec.documents.get(doc.kind)
    if target is not None:
        for form in available:
            if any(f.name == target for f in form.fields):
                values: dict[str, Any] = {target: doc.text}
                if form.operation is not None:
                    values = {"operation": form.operation, **values}
                source = FieldSource(
                    path=target,
                    value=doc.name,
                    origin="document",
                    evidence=f"the whole file ({doc.size} bytes)",
                )
                return DocumentFill(
                    form=form, values=values, fields=[source], method="whole document"
                )
    if doc.kind != "csv":
        return None
    fills = [fill for form in available if (fill := _form_fill(doc, form)) is not None]
    return fills[0] if len(fills) == 1 else None


def model_text(doc: Document, instruction: str | None = None) -> str:
    """The text the extraction model reads: the person's instruction, then the document."""
    if len(doc.text) > MAX_MODEL_CHARS:
        raise InputValidationError(
            f"The document has {len(doc.text):,} characters; the model reads at most "
            f"{MAX_MODEL_CHARS:,}. Fill the form by hand or upload a shorter extract."
        )
    head = f"{instruction.strip()}\n\n" if instruction and instruction.strip() else ""
    return f"{head}Document '{doc.name}':\n{doc.text}"
