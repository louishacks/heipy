"""Closing pre-review as files: a PDF note to sign and an Excel workbook.

The findings are computed again from the documents (`heipy.tools.dossier.prereview`, no
model), so the files hold Python's figures, not what a browser sent back. Only the review
note is taken as given: it was written by the model, and the files say so. Sentences are
put in the reader's language with `heipy.phrases`, labels with the page's i18n strings.
Nothing is written to disk: the bytes go straight back to the person.
"""

from __future__ import annotations

import datetime as dt
import io
from typing import Any, Literal

from pydantic import BaseModel, Field

from heipy import phrases
from heipy.pages import t
from heipy.tools import dossier

Lang = Literal["fr", "de", "it", "en"]
ENCODING = "windows-1252"  # core PDF fonts
MAX_NOTE = 20_000


class ExportRequest(BaseModel):
    values: dossier.DossierRequest
    lang: Lang = "fr"
    note: str | None = Field(default=None, max_length=MAX_NOTE, description="The model's note.")
    client: str | None = Field(default=None, max_length=200)


def _say(text: str, lang: str) -> str:
    return phrases.translate(text, lang) or text


def _date(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        return dt.date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso


def _money(value: float) -> str:
    sign = "-" if value < 0 else ""
    whole, cents = f"{abs(value):,.2f}".split(".")
    whole = whole.replace(",", "'")
    return f"CHF {sign}{whole}.{cents}"


def _amount(f: dossier.Item) -> str:
    return str(f.count) if f.count is not None else _money(f.amount)


def _printable(text: str) -> str:
    """Text the core PDF fonts can print: other characters become '?'."""
    out = []
    for ch in text:
        try:
            ch.encode(ENCODING)
            out.append(ch)
        except UnicodeEncodeError:
            out.append({"‑": "-", " ": " ", " ": " "}.get(ch, "?"))
    return "".join(out)


def compute(req: ExportRequest) -> dossier.DossierResult:
    return dossier.prereview(req.values)


def pdf(req: ExportRequest, result: dossier.DossierResult | None = None) -> bytes:
    from fpdf import FPDF

    r = result or compute(req)
    lang = req.lang
    p = FPDF(format="A4", unit="mm")
    p.core_fonts_encoding = ENCODING
    p.set_creator("Heipy")
    p.set_title(_printable(t(lang, "pr.title")))
    p.set_margins(18, 18, 18)
    p.set_auto_page_break(auto=True, margin=18)
    p.add_page()
    width = p.w - 36

    def text(s: str, size: float = 10, style: str = "", h: float = 5) -> None:
        p.set_font("Helvetica", style=style, size=size)
        p.multi_cell(width, h, _printable(s), new_x="LMARGIN", new_y="NEXT")

    def heading(s: str) -> None:
        p.ln(3)
        text(s, 12, "B", 6)
        p.ln(1)

    text(t(lang, "pr.title"), 16, "B", 8)
    meta = [f"{t(lang, 'pr.year_end')}: {_date(r.year_end.isoformat())}"]
    if req.client:
        meta.insert(0, f"{t(lang, 'pr.pdf.client')}: {req.client}")
    text(" · ".join(meta), 10)
    p.ln(2)
    text(_say(r.display, lang), 11, "B")
    text(f"{t(lang, 'pr.checks_run')}: " + ", ".join(t(lang, f"pr.area.{a}") for a in r.checks_run))
    if r.checks_skipped:
        text(
            f"{t(lang, 'pr.checks_skipped')}: "
            + ", ".join(t(lang, f"pr.area.{a}") for a in r.checks_skipped)
        )

    heading(t(lang, "pr.findings"))
    for f in r.findings:
        head = f"{f.id} · {t(lang, f'pr.sev.{f.severity}')} · {t(lang, f'pr.area.{f.area}')} · {_amount(f)}"
        text(head, 10, "B")
        text(_say(f.message, lang))
        for lead in f.leads:
            text("   " + t(lang, "pr.lead_line", voucher=lead.voucher or "-", date=_date(str(lead.date or "")),
                             account=lead.account, amount=_money(lead.amount), text=lead.text), 9)  # fmt: skip
        text(f"{t(lang, 'pr.col_source')}: {_say(f.source, lang)}", 8)
        p.ln(1)

    heading(t(lang, "pr.questions"))
    if r.questions:
        for n, q in enumerate(r.questions, 1):
            text(f"{n}. ({q.finding}) {_say(q.text, lang)}")
            p.ln(1)
    else:
        text(t(lang, "pr.no_questions"))

    heading(t(lang, "pr.note"))
    if req.note:
        text(t(lang, "pr.pdf.generated"), 8, "I")
        p.ln(1)
        text(req.note)
    else:
        text(t(lang, "pr.pdf.no_note"), 9, "I")

    heading(t(lang, "pr.assumptions"))
    disclaimer = t(lang, "pr.disclaimer")
    for a in r.assumptions:
        if _say(a, lang) != disclaimer:
            text(f"- {_say(a, lang)}", 8, h=4)
    text(disclaimer, 8, "I", 4)

    if p.get_y() > p.h - 50:
        p.add_page()
    p.ln(16)
    col = width / 2
    y = p.get_y()
    for i, key in enumerate(("pr.pdf.prepared", "pr.pdf.reviewed")):
        x = 18 + i * col
        p.line(x, y, x + col - 10, y)
        p.set_xy(x, y + 1)
        p.set_font("Helvetica", size=9)
        p.cell(col - 10, 5, _printable(t(lang, key)))
    return bytes(p.output())


def xlsx(req: ExportRequest, result: dossier.DossierResult | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    r = result or compute(req)
    lang = req.lang
    wb = Workbook()
    bold = Font(bold=True)
    money = t(lang, "pr.col_amount")

    def sheet(title: str, header: list[str], rows: list[list[Any]], first: bool = False) -> None:
        ws = wb.active if first else wb.create_sheet()
        assert ws is not None
        ws.title = title[:31]
        ws.append(header)
        for cell in ws[1]:
            cell.font = bold
        for row in rows:
            ws.append([_cell(v) for v in row])
        for line in ws.iter_rows(min_row=2):
            for cell in line:
                if isinstance(cell.value, dt.date):
                    cell.number_format = "DD.MM.YYYY"
                elif isinstance(cell.value, float | int) and header[cell.column - 1] == money:
                    cell.number_format = "#,##0.00"
        for i, _ in enumerate(header, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = 18 if i != 4 else 70

    sheet(
        t(lang, "pr.findings"),
        [
            t(lang, k)
            for k in (
                "pr.col_id",
                "pr.col_area",
                "pr.xlsx.severity",
                "pr.col_finding",
                "pr.col_amount",
                "pr.xlsx.count",
                "pr.xlsx.accounts",
                "pr.col_source",
            )
        ],  # fmt: skip
        [
            [
                f.id,
                t(lang, f"pr.area.{f.area}"),
                t(lang, f"pr.sev.{f.severity}"),
                _say(f.message, lang),
                None if f.count is not None else f.amount,
                f.count,
                ", ".join(f.accounts),
                _say(f.source, lang),
            ]
            for f in r.findings
        ],  # fmt: skip
        first=True,
    )
    sheet(
        t(lang, "pr.questions"),
        [t(lang, "pr.col_id"), t(lang, "pr.xlsx.question"), t(lang, "pr.xlsx.answer")],
        [[q.finding, _say(q.text, lang), ""] for q in r.questions],
    )
    leads = [[f.id, lead.voucher, lead.date, lead.account, lead.amount, lead.text]
             for f in r.findings for lead in f.leads]  # fmt: skip
    sheet(
        t(lang, "pr.xlsx.leads"),
        [
            t(lang, k)
            for k in (
                "pr.col_id",
                "pr.xlsx.voucher",
                "pr.xlsx.date",
                "pr.xlsx.accounts",
                "pr.col_amount",
                "pr.xlsx.text",
            )
        ],  # fmt: skip
        leads,
    )
    b = r.bank_reconciliation
    if b is not None:
        rows = [
            [t(lang, "pr.xlsx.unbooked"), x.date, x.amount, x.text, x.voucher] for x in b.unbooked
        ]
        rows += [[t(lang, "pr.xlsx.not_on_statement"), x.date, x.amount, x.text, x.voucher]
                 for x in b.not_on_statement]  # fmt: skip
        rows += [[t(lang, "pr.xlsx.date_gap"), g.statement.date, g.statement.amount, g.ledger.text,
                  g.ledger.voucher] for g in b.date_gaps]  # fmt: skip
        sheet(
            t(lang, "pr.area.bank"),
            [
                t(lang, k)
                for k in (
                    "pr.xlsx.kind",
                    "pr.xlsx.date",
                    "pr.col_amount",
                    "pr.xlsx.text",
                    "pr.xlsx.voucher",
                )
            ],  # fmt: skip
            rows,
        )
    sheet(
        t(lang, "pr.assumptions"),
        [t(lang, "pr.assumptions")],
        [[_say(a, lang)] for a in r.assumptions],
    )
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _cell(v: Any) -> Any:
    if isinstance(v, str) and len(v) == 10 and v[4:5] == "-" and v[7:8] == "-":
        try:
            return dt.date.fromisoformat(v)
        except ValueError:
            pass
    # A text cell starting with = + - @ would be read as a formula by a spreadsheet.
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v
