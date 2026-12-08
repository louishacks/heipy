"""Letters ready to send: a `Letter` model, rendered to an A4 PDF by Python.

Skills and templates fill a `Letter`; `render_pdf()` lays it out for a Swiss right-window
envelope (sender top left, recipient block on the right, place and date, subject, text,
signature lines, enclosures). The text is never written by a model here: templates are fixed
sentences per language, filled with values the person confirmed or a tool computed.

Before rendering, every citation of the Civil Code, the Code of Obligations or the Criminal
Code ("art. 266l al. 1 CO", "Art. 102 OR") is checked against the pinned Fedlex snapshot
(`peritus.law`): a letter that cites an article the code does not have is refused.

PDF rendering uses fpdf2 (pure Python, no system libraries, works the same on Windows) with
its built-in Helvetica in the Windows-1252 encoding, which covers French, German and Italian
letters and Swiss typography (’ « » – €). A character outside it is refused with its name.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from peritus import law

Language = Literal["fr", "de", "it", "en"]

MONTHS: dict[str, list[str]] = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
           "septembre", "octobre", "novembre", "décembre"],
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
           "September", "Oktober", "November", "Dezember"],
    "it": ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
           "settembre", "ottobre", "novembre", "dicembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
}  # fmt: skip


def long_date(day: dt.date, language: Language) -> str:
    """7 décembre 2026 / 7. Dezember 2026 / 7 dicembre 2026 / 7 December 2026"""
    month = MONTHS[language][day.month - 1]
    if language == "de":
        return f"{day.day}. {month} {day.year}"
    if day.day == 1 and language in ("fr", "it"):
        return f"{'1er' if language == 'fr' else '1º'} {month} {day.year}"
    return f"{day.day} {month} {day.year}"


def amount(value: Decimal | float | int, currency: str = "CHF") -> str:
    """CHF 1’250.00 (Swiss apostrophe for thousands, two decimals, in every language)."""
    text = f"{Decimal(str(value)):,.2f}".replace(",", "’")
    return f"{currency} {text}"


# Bounds on free text, so a request cannot ask for a PDF of thousands of pages.
Paragraph = Annotated[str, Field(max_length=4000)]
Line = Annotated[str, Field(max_length=200)]


class Party(BaseModel):
    """A person or company with its postal address, one line per entry."""

    name: str = Field(min_length=1, max_length=120)
    address: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("address")
    @classmethod
    def _lines(cls, v: list[str]) -> list[str]:
        if any(len(line) > 120 for line in v):
            raise ValueError("address lines are limited to 120 characters")
        return [line for line in (s.strip() for s in v) if line]


class Letter(BaseModel):
    """Everything printed on the letter, already in its language."""

    language: Language
    sender: Party
    recipient: Party
    place: str = Field(min_length=1, max_length=80)
    date: dt.date
    delivery: str | None = Field(default=None, max_length=80)  # "Recommandé", "Einschreiben"
    subject: str = Field(min_length=1, max_length=300)
    salutation: str = Field(max_length=200)
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=30)
    closing: str = Field(max_length=200)
    signatories: list[Line] = Field(min_length=1, max_length=4)
    enclosures: list[Line] = Field(default_factory=list, max_length=10)
    enclosures_label: str = Field(default="Annexes", max_length=40)
    # A form the recipient fills in and returns (heading first), printed on its own page.
    reply_form: list[Paragraph] = Field(default_factory=list, max_length=10)

    def text(self) -> str:
        """The letter as plain text (also what the citation check reads)."""
        lines = [self.sender.name, *self.sender.address, "", self.recipient.name,
                 *self.recipient.address, "", f"{self.place}, {long_date(self.date, self.language)}"]  # fmt: skip
        if self.delivery:
            lines.append(self.delivery)
        lines += ["", self.subject, "", self.salutation, "", *self.paragraphs, "", self.closing]
        lines += ["", *self.signatories]
        if self.enclosures:
            lines += ["", f"{self.enclosures_label}:", *(f"- {e}" for e in self.enclosures)]
        if self.reply_form:
            lines += ["", "-" * 60, *self.reply_form]
        return "\n".join(lines)


class CitedArticle(BaseModel):
    code: str
    article: str
    title: str | None = None
    url: str  # Fedlex, consolidated version of the pinned snapshot


class LetterCheck(BaseModel):
    citations: list[CitedArticle]  # articles cited and found in the pinned snapshot
    unknown_citations: list[str]  # articles cited that the code does not have
    unsupported_characters: list[str]


ENCODING = "windows-1252"


def _unsupported(text: str) -> list[str]:
    bad: list[str] = []
    for ch in text:
        if ch in "\n\t":
            continue
        try:
            ch.encode(ENCODING)
        except UnicodeEncodeError:
            if ch not in bad:
                bad.append(ch)
    return bad


def check(letter: Letter) -> LetterCheck:
    text = letter.text()
    unknown = law.unknown_citations(text)
    lang = letter.language if letter.language != "en" else "fr"
    found: dict[tuple[str, str], CitedArticle] = {}
    for c in law.citations(text):
        if c.text in unknown or (c.code, c.article) in found or not law.available(c.code, lang):
            continue
        art = law.article(c.code, c.article, lang)
        found[(c.code, c.article)] = CitedArticle(
            code=c.code, article=c.article, title=art.title, url=art.url
        )
    return LetterCheck(
        citations=list(found.values()),
        unknown_citations=unknown,
        unsupported_characters=_unsupported(text),
    )


class LetterError(ValueError):
    pass


# Layout in millimetres. The recipient block sits in the window of a right-window C5/C6/5
# envelope (folded A4); the fold mark is at 105 mm.
MARGIN_LEFT = 25
MARGIN_RIGHT = 20
ADDRESS_X = 118
ADDRESS_Y = 50
FONT_SIZE = 11
LINE = 5.2


def render_pdf(letter: Letter) -> bytes:
    """A4 PDF of the letter. Raises LetterError if a citation is unknown or a character
    cannot be printed."""
    from fpdf import FPDF

    result = check(letter)
    if result.unknown_citations:
        raise LetterError("Unknown legal citations: " + ", ".join(result.unknown_citations))
    if result.unsupported_characters:
        names = ", ".join(f"U+{ord(c):04X}" for c in result.unsupported_characters)
        raise LetterError(f"Characters that cannot be printed: {names}")

    pdf = FPDF(format="A4", unit="mm")
    pdf.core_fonts_encoding = ENCODING
    pdf.set_creator("Peritus")
    pdf.set_title(letter.subject)
    pdf.set_margins(MARGIN_LEFT, 20, MARGIN_RIGHT)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    width = pdf.w - MARGIN_LEFT - MARGIN_RIGHT

    # Fold marks (A4 folded in three for C5/6 envelopes).
    pdf.set_draw_color(160)
    for fold in (105, 210):
        pdf.line(4, fold, 8, fold)

    pdf.set_font("Helvetica", size=9)
    pdf.set_xy(MARGIN_LEFT, 20)
    for line in [letter.sender.name, *letter.sender.address]:
        pdf.cell(80, 4.2, line, new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", size=FONT_SIZE)
    y = float(ADDRESS_Y)
    if letter.delivery:
        pdf.set_font("Helvetica", style="B", size=9)
        pdf.set_xy(ADDRESS_X, y)
        pdf.cell(80, 4.5, letter.delivery)
        pdf.set_font("Helvetica", size=FONT_SIZE)
        y += 6
    for line in [letter.recipient.name, *letter.recipient.address]:
        pdf.set_xy(ADDRESS_X, y)
        pdf.cell(80, LINE, line)
        y += LINE

    pdf.set_xy(MARGIN_LEFT, 95)
    pdf.cell(width, LINE, f"{letter.place}, {long_date(letter.date, letter.language)}",
             new_x="LMARGIN", new_y="NEXT")  # fmt: skip
    pdf.ln(8)
    pdf.set_font("Helvetica", style="B", size=FONT_SIZE)
    pdf.multi_cell(width, LINE, align="L", text=letter.subject, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=FONT_SIZE)
    pdf.ln(6)
    if letter.salutation:
        pdf.multi_cell(
            width, LINE, align="L", text=letter.salutation, new_x="LMARGIN", new_y="NEXT"
        )
        pdf.ln(3)
    for paragraph in letter.paragraphs:
        pdf.multi_cell(width, LINE, align="L", text=paragraph, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
    if letter.closing:
        pdf.ln(1)
        pdf.multi_cell(width, LINE, align="L", text=letter.closing, new_x="LMARGIN", new_y="NEXT")

    # Signature lines, side by side (two per row).
    if pdf.get_y() > pdf.h - 60:
        pdf.add_page()
    pdf.ln(18)
    col = width / 2
    for i in range(0, len(letter.signatories), 2):
        y = pdf.get_y()
        for j, name in enumerate(letter.signatories[i : i + 2]):
            x: float = MARGIN_LEFT + j * col
            pdf.line(x, y, x + col - 10, y)
            pdf.set_xy(x, y + 1)
            pdf.cell(col - 10, LINE, name)
        pdf.set_xy(MARGIN_LEFT, y + LINE + 16)

    if letter.enclosures:
        pdf.set_font("Helvetica", size=9)
        pdf.set_x(MARGIN_LEFT)
        pdf.cell(width, 4.5, f"{letter.enclosures_label}:", new_x="LMARGIN", new_y="NEXT")
        for e in letter.enclosures:
            pdf.multi_cell(width, 4.5, align="L", text=f"– {e}", new_x="LMARGIN", new_y="NEXT")

    if letter.reply_form:
        pdf.add_page()
        pdf.set_font("Helvetica", size=9)
        for line in [letter.sender.name, *letter.sender.address]:
            pdf.cell(80, 4.2, line, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(10)
        heading, *rest = letter.reply_form
        pdf.set_font("Helvetica", style="B", size=FONT_SIZE)
        pdf.multi_cell(width, LINE, align="L", text=heading, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=FONT_SIZE)
        for paragraph in rest:
            pdf.ln(6)
            pdf.multi_cell(width, LINE, align="L", text=paragraph, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
