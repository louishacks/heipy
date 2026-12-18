"""Excel and PDF files read in a worker process (`heipy.sandbox`).

Both formats are untrusted containers: an .xlsx is a zip of XML parts, a PDF a tree of
compressed streams. They are parsed only in a worker with a time limit and a memory cap,
and reduced to plain data before anything else sees them:

- Excel (openpyxl, read-only, cached values only): one sheet becomes a header and rows of
  text. Formulas are never computed, macros and external links never read; the zip is
  checked for its size and compression ratio before the XML is parsed.
- PDF (pdfplumber): the text layer of each page and the tables drawn with ruling lines.
  Scripts, forms and attachments are ignored. When `zxing-cpp` is installed (extra
  `documents`), the last pages are also rendered (pypdfium2, used by pdfplumber) and
  scanned for Swiss QR Codes, the payment part of a QR-bill: only their text is kept.

Python's XML parser (expat >= 2.4) refuses entity expansion attacks; the memory cap covers
what remains.
"""

from __future__ import annotations

import datetime as dt
import io
import math
import zipfile
from typing import Any

from heipy.errors import ToolError
from heipy.sandbox import Worker

TIME_LIMIT_S = 30.0
MEMORY_LIMIT = 1 << 30  # bytes, POSIX only
MAX_UNZIPPED = 200 * 1024 * 1024  # all parts of an .xlsx
MAX_RATIO = 200  # uncompressed / compressed, per part
MAX_PARTS = 10_000
MAX_CELL = 1_000  # characters kept per cell


# --------------------------------------------------------------------------- Excel


def _check_zip(data: bytes) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ToolError("Not an Excel file (.xlsx): the file is not a zip archive") from None
    parts = archive.infolist()
    if len(parts) > MAX_PARTS:
        raise ToolError("The Excel file has too many parts")
    if sum(p.file_size for p in parts) > MAX_UNZIPPED:
        raise ToolError(f"The Excel file unpacks to more than {MAX_UNZIPPED // 2**20} MB")
    for p in parts:
        if p.file_size > 1_000_000 and p.file_size > MAX_RATIO * max(p.compress_size, 1):
            raise ToolError("The Excel file is compressed suspiciously well (zip bomb?)")
    if "xl/workbook.xml" not in {p.filename for p in parts}:
        raise ToolError("Not an Excel workbook (.xlsx); old .xls files are not supported")


def cell_text(value: Any) -> str:
    """A cell as text: numbers with a decimal point, dates in ISO form, no thousands mark."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)
    if isinstance(value, dt.datetime):
        if value.time() == dt.time(0, 0):
            return value.date().isoformat()
        return value.isoformat(sep=" ")
    if isinstance(value, dt.date | dt.time):
        return value.isoformat()
    return " ".join(str(value).split())[:MAX_CELL]


def _xlsx(payload: dict[str, Any]) -> dict[str, Any]:
    data: bytes = payload["data"]
    wanted: str | None = payload.get("sheet")
    max_rows: int = payload["max_rows"]
    max_columns: int = payload["max_columns"]
    _check_zip(data)
    import openpyxl

    try:
        book = openpyxl.load_workbook(
            io.BytesIO(data), read_only=True, data_only=True, keep_links=False
        )
    except Exception as exc:
        raise ToolError(f"Cannot read the Excel file ({type(exc).__name__})") from None
    try:
        names = list(book.sheetnames)
        if wanted is not None:
            match = [n for n in names if n.strip().lower() == wanted.strip().lower()]
            if not match:
                raise ToolError(f"No sheet '{wanted}' (sheets: {', '.join(names)})")
            order = match
        else:
            visible = [n for n in names if book[n].sheet_state == "visible"]
            order = visible or names
        for name in order:
            header, rows, truncated = _sheet(book[name], max_rows, max_columns)
            if header or wanted is not None:
                return {
                    "sheet": name,
                    "sheets": names,
                    "header": header,
                    "rows": rows,
                    "truncated": truncated,
                }
        raise ToolError("The Excel file has no data")
    finally:
        book.close()


# Exports often start with a title ("Saldenliste per 31.12.2026", the company): the header
# is the first of the leading rows that fills more than half as many cells as the widest.
HEADER_SEARCH_ROWS = 30


def _header_index(lead: list[list[str]]) -> int:
    filled = [sum(1 for c in cells if c) for cells in lead]
    widest = max(filled, default=0)
    return next((i for i, n in enumerate(filled) if 2 * n > widest), 0)


def _sheet(ws: Any, max_rows: int, max_columns: int) -> tuple[list[str], list[list[str]], bool]:
    header: list[str] = []
    rows: list[list[str]] = []
    lead: list[list[str]] = []  # the first non-empty rows, until the header is known
    truncated = False
    blank_run = 0

    def add(cells: list[str]) -> bool:
        nonlocal truncated
        if len(rows) >= max_rows:
            truncated = True
            return False
        rows.append((cells + [""] * len(header))[: len(header)])
        return True

    def settle() -> bool:
        nonlocal header
        start = _header_index(lead)
        cells = lead[start]
        while cells and not cells[-1]:
            cells.pop()
        if len(cells) > max_columns:
            raise ToolError(f"The sheet has more than {max_columns} columns")
        header = cells
        return all(add(c) for c in lead[start + 1 :])

    for raw in ws.iter_rows(values_only=True):
        cells = [cell_text(v) for v in raw[: max_columns + 1]]
        if not any(cells):
            blank_run += 1
            if header and blank_run > 1000:  # a formatted but empty tail
                break
            continue
        blank_run = 0
        if not header:
            lead.append(cells)
            if len(lead) < HEADER_SEARCH_ROWS:
                continue
            if not settle():
                break
            continue
        if not add(cells):
            break
    if not header and lead:
        settle()
    return header, rows, truncated


# --------------------------------------------------------------------------- PDF


def _pdf(payload: dict[str, Any]) -> dict[str, Any]:
    data: bytes = payload["data"]
    max_pages: int = payload["max_pages"]
    max_chars: int = payload["max_chars"]
    import pdfplumber

    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:
        name = type(exc).__name__
        if "Password" in name or "Encrypt" in name:
            raise ToolError("The PDF is encrypted") from None
        raise ToolError("Cannot read the PDF (damaged or unsupported)") from None
    with pdf:
        if len(pdf.pages) > max_pages:
            raise ToolError(f"The PDF has more than {max_pages} pages")
        pages: list[str] = []
        tables: list[dict[str, Any]] = []
        total = 0
        for number, page in enumerate(pdf.pages, 1):
            try:
                text = (page.extract_text() or "").strip()
                found = page.extract_tables()
            except Exception:
                raise ToolError("Cannot read the PDF (damaged or unsupported)") from None
            total += len(text)
            if total > max_chars:
                raise ToolError(f"The PDF has more than {max_chars:,} characters of text")
            pages.append(text)
            for table in found:
                rows = [[cell_text(c) for c in row] for row in table]
                rows = [r for r in rows if any(r)]
                if len(rows) >= 2 and len(rows[0]) >= 2:
                    tables.append({"page": number, "rows": rows})
            page.close()
    return {"pages": pages, "tables": tables, "qr_codes": _swiss_qr_codes(data, len(pages))}


QR_PAGES = 3  # a QR-bill's payment part is on the last pages
QR_DPI = 200


def _swiss_qr_codes(data: bytes, count: int) -> list[dict[str, Any]]:
    """Text of the Swiss QR Codes ("SPC" payloads) on the last pages, if zxing-cpp is there."""
    try:
        import pypdfium2
        import zxingcpp
    except ImportError:
        return []
    found: list[dict[str, Any]] = []
    doc = pypdfium2.PdfDocument(data)
    try:
        for index in range(max(0, count - QR_PAGES), count):
            image = doc[index].render(scale=QR_DPI / 72).to_pil()
            for code in zxingcpp.read_barcodes(
                image, formats=zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode)
            ):
                if code.text.startswith("SPC"):
                    found.append({"page": index + 1, "text": code.text})
    except Exception:
        raise ToolError("Cannot read the PDF (damaged or unsupported)") from None
    finally:
        doc.close()
    return found


OPERATIONS = {"xlsx": _xlsx, "pdf": _pdf}

WORKER = Worker(
    "heipy.readers",
    time_limit=TIME_LIMIT_S,
    memory_limit=MEMORY_LIMIT,
    what="file reading",
)


def read_xlsx(
    data: bytes, *, sheet: str | None = None, max_rows: int, max_columns: int
) -> dict[str, Any]:
    """{sheet, sheets, header, rows, truncated} of one sheet (the first with data)."""
    _need("openpyxl", "tables")
    payload = {"data": data, "sheet": sheet, "max_rows": max_rows, "max_columns": max_columns}
    result: dict[str, Any] = WORKER.run("xlsx", payload)
    return result


def read_pdf(data: bytes, *, max_pages: int, max_chars: int) -> dict[str, Any]:
    """{pages: [text], tables: [{page, rows}], qr_codes: [{page, text}]} of a PDF."""
    _need("pdfplumber", "documents")
    payload = {"data": data, "max_pages": max_pages, "max_chars": max_chars}
    result: dict[str, Any] = WORKER.run("pdf", payload)
    return result


def _need(module: str, extra: str) -> None:
    import importlib.util

    if importlib.util.find_spec(module) is None:
        raise ToolError(f"Reading this file needs the '{extra}' extra (uv sync --extra {extra})")
