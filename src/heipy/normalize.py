"""Deterministic reading of the values written in a request, in French, German, Italian and
English: numbers (Swiss formats, "1,5 Mio"), percentages, amounts with a currency, dates,
months, quarters, year ranges ("2020-2024", "de 2020 à 2024") and relative periods ("fin
du trimestre", "letztes Jahr") resolved against a reference date.

The model is weak at turning such text into parameters; this module does it with rules,
and its findings are handed to the model as hints and used by the grounding checks. It
only recognises the forms listed here and returns nothing for the rest.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from collections.abc import Callable, Iterator
from typing import Any, Literal

from pydantic import BaseModel, Field

Kind = Literal["number", "percent", "amount", "date", "period"]


class Mention(BaseModel):
    text: str
    start: int
    end: int
    kind: Kind
    value: float | None = Field(
        default=None, description="number or amount; a percent as a decimal (8.1 % -> 0.081)"
    )
    currency: str | None = None
    date: dt.date | None = None
    period_start: dt.date | None = None
    period_end: dt.date | None = None
    written: float | None = Field(
        default=None, description="The number as written, before a scale word (1,5 Mio -> 1.5)."
    )
    relative: bool = Field(
        default=False, description="Resolved against the reference date ('today', 'Q2')."
    )
    alt: float | None = Field(
        default=None,
        description="The other reading of a number with one dot and three decimals "
        "('8.000': 8 or 8000, as Italian and German write thousands).",
    )

    def describe(self) -> str:
        if self.kind == "percent":
            return f"{_fmt(self.value)} (percent as a decimal)"
        if self.kind == "amount":
            return f"{_fmt(self.value)} {self.currency}"
        if self.kind == "number":
            if self.alt is not None:
                return f"{_fmt(self.value)} (or {_fmt(self.alt)} if the dot separates thousands)"
            return _fmt(self.value)
        if self.kind == "date":
            return str(self.date)
        return f"period {self.period_start} to {self.period_end}"


def _fmt(x: float | None) -> str:
    """1500000.0 -> '1500000', 0.025 -> '0.025' (never scientific notation)."""
    if x is None:
        return "?"
    return str(int(x)) if x == int(x) else f"{x:.10f}".rstrip("0")


# --------------------------------------------------------------------------- vocabulary

MONTHS = {
    # fr
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "décembre": 12, "decembre": 12,
    # de
    "januar": 1, "jänner": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "juni": 6,
    "juli": 7, "august": 8, "oktober": 10, "dezember": 12,
    # it
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10, "dicembre": 12,
    # en
    "january": 1, "february": 2, "march": 3, "may": 5, "june": 6, "july": 7,
    "september": 9, "october": 10, "november": 11, "december": 12,
}  # fmt: skip
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
_ORDINALS = {
    "premier": 1, "1er": 1, "deuxième": 2, "deuxieme": 2, "second": 2, "troisième": 3,
    "troisieme": 3, "quatrième": 4, "quatrieme": 4, "erstes": 1, "ersten": 1, "zweites": 2,
    "zweiten": 2, "drittes": 3, "dritten": 3, "viertes": 4, "vierten": 4, "primo": 1,
    "secondo": 2, "terzo": 3, "quarto": 4, "first": 1, "third": 3, "fourth": 4,
}  # fmt: skip
_ORDINAL = "|".join(sorted(_ORDINALS, key=len, reverse=True))
_SCALES = {
    "k": 1e3, "mio": 1e6, "mio.": 1e6, "million": 1e6, "millions": 1e6, "millionen": 1e6,
    "milione": 1e6, "milioni": 1e6, "mrd": 1e9, "mrd.": 1e9, "milliard": 1e9,
    "milliards": 1e9, "milliarde": 1e9, "milliarden": 1e9, "miliardo": 1e9, "miliardi": 1e9,
    "billion": 1e9, "billions": 1e9,
}  # fmt: skip
_SCALE = "|".join(re.escape(s) for s in sorted(_SCALES, key=len, reverse=True))
_CURRENCIES = {
    "chf": "CHF", "fr.": "CHF", "sfr.": "CHF", "francs": "CHF", "franken": "CHF",
    "franchi": "CHF", "eur": "EUR", "€": "EUR", "euro": "EUR", "euros": "EUR",
    "usd": "USD", "$": "USD", "dollars": "USD", "dollar": "USD", "gbp": "GBP", "£": "GBP",
}  # fmt: skip
_CUR = "|".join(re.escape(c) for c in sorted(_CURRENCIES, key=len, reverse=True))

# A number: Swiss/English thousands groups (10'000, 10 000, 10,000) or plain, decimal
# point or comma. No sign after a digit or letter ("2020-2024" is a range).
_NUM = (
    r"(?:(?<![\w.,'])[-+])?(?<![\w.,'])"
    r"(?:\d{1,3}(?:[' ’ ]\d{3})+(?:[.,]\d+)?|[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?|"
    r"[1-9]\d{0,2}(?:(?:\.\d{3})+,\d+|(?:\.\d{3}){2,})|\d+(?:[.,]\d+)?)"
    r"(?![\d])"
)
_DASH = r"\s*[-–—]\s*"
_YEAR = r"(?:19|20)\d{2}"

_RELATIVE: list[tuple[str, str]] = [
    (r"fin du trimestre|fin de trimestre|ende (?:des|dieses) quartals|quartalsende|"
     r"fine (?:del|di) trimestre|end of (?:the )?quarter|quarter[- ]end", "quarter_end"),
    (r"fin du mois|fin de mois|ende (?:des|dieses) monats|monatsende|fine (?:del|di) mese|"
     r"end of (?:the )?month|month[- ]end", "month_end"),
    (r"fin de l'année|fin d'année|fin de l’année|fin d’année|jahresende|"
     r"ende (?:des|dieses) jahres|fine (?:dell'|dell’)anno|fine anno|"
     r"end of (?:the )?year|year[- ]end", "year_end"),
    (r"l'année dernière|l’année dernière|l'an dernier|l’an dernier|l'année passée|"
     r"letztes jahr|im letzten jahr|vorjahr|l'anno scorso|l’anno scorso|"
     r"anno scorso|last year|previous year", "last_year"),
    (r"cette année|dieses jahr|in diesem jahr|quest'anno|quest’anno|this year", "this_year"),
    (r"aujourd'hui|aujourd’hui|heute|oggi|today", "today"),
]  # fmt: skip


def parse_number(raw: str) -> float:
    """'10'000.50' -> 10000.5, '2,5' -> 2.5, '10,000' -> 10000, '1.414,89' -> 1414.89,
    '1.250.000' -> 1250000. A single dot is a decimal point ('8.000' -> 8): see
    `dot_thousands` for the other reading."""
    token = re.sub(r"[' ’ ]", "", raw)
    if re.fullmatch(r"[-+]?[1-9]\d{0,2}(,\d{3})+(\.\d+)?", token):  # 0,002 is a decimal
        token = token.replace(",", "")
    elif re.fullmatch(r"[-+]?[1-9]\d{0,2}((\.\d{3})+,\d+|(\.\d{3}){2,})", token):
        token = token.replace(".", "").replace(",", ".")
    else:
        token = token.replace(",", ".")
    return float(token)


def dot_thousands(raw: str) -> float | None:
    """'410.000' -> 410000: one dot followed by exactly three digits is how Italian and
    German write thousands, and a decimal point in English. None for other numbers."""
    token = raw.strip()
    if re.fullmatch(r"[-+]?[1-9]\d{0,2}\.\d{3}", token):
        return float(token.replace(".", ""))
    return None


def _quarter(year: int, q: int) -> tuple[dt.date, dt.date]:
    end_month = 3 * q
    return dt.date(year, end_month - 2, 1), dt.date(
        year, end_month, calendar.monthrange(year, end_month)[1]
    )


def _month(year: int, m: int) -> tuple[dt.date, dt.date]:
    return dt.date(year, m, 1), dt.date(year, m, calendar.monthrange(year, m)[1])


def _safe_date(y: int, m: int, d: int) -> dt.date | None:
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


# --------------------------------------------------------------------------- rules

Rule = tuple[re.Pattern[str], Callable[[re.Match[str], dt.date | None], dict[str, Any] | None]]


def _rule(pattern: str) -> Callable[[Callable[..., Any]], Rule]:
    def wrap(f: Callable[..., Any]) -> Rule:
        return re.compile(pattern, re.I), f

    return wrap


@_rule(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
def _iso(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    d = _safe_date(int(m[1]), int(m[2]), int(m[3]))
    return {"kind": "date", "date": d} if d else None


@_rule(r"(?<![\d.])(\d{1,2})[./](\d{1,2})[./](\d{4})(?![\d])")
def _dotted(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    # Day first, as written in Switzerland (31.12.2026, 31/12/2026).
    d = _safe_date(int(m[3]), int(m[2]), int(m[1]))
    return {"kind": "date", "date": d} if d else None


@_rule(rf"\b(\d{{1,2}})(?:er|\.|°|º)?\s+({_MONTH})\s+({_YEAR})\b")
def _day_month_year(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    d = _safe_date(int(m[3]), MONTHS[m[2].lower()], int(m[1]))
    return {"kind": "date", "date": d} if d else None


@_rule(rf"\b({_MONTH})\s+(\d{{1,2}}),?\s+({_YEAR})\b")
def _month_day_year(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    d = _safe_date(int(m[3]), MONTHS[m[1].lower()], int(m[2]))
    return {"kind": "date", "date": d} if d else None


@_rule(rf"\b(?:Q|T)([1-4])[ /]?({_YEAR})\b|\b({_YEAR})[ /-]?Q([1-4])\b")
def _q_short(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    q, y = (m[1], m[2]) if m[1] else (m[4], m[3])
    start, end = _quarter(int(y), int(q))
    return {"kind": "period", "period_start": start, "period_end": end}


@_rule(
    rf"\b(?:([1-4])(?:er|e|ème|eme|\.|°|st|nd|rd|th)?|({_ORDINAL}))\s+"
    rf"(?:trimestre|quartal|quarter)(?:\s+(?:de\s+|del\s+|of\s+)?({_YEAR}))?\b"
)
def _q_words(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    q = int(m[1]) if m[1] else _ORDINALS[m[2].lower()]
    year = int(m[3]) if m[3] else (ref.year if ref else None)
    if year is None:
        return None
    start, end = _quarter(year, q)
    return {"kind": "period", "period_start": start, "period_end": end, "relative": not m[3]}


@_rule(
    rf"\b(?:de|entre|von|zwischen|dal|tra|from|between)\s+({_YEAR})\s+"
    rf"(?:à|a|et|bis|und|al|e|to|and)\s+({_YEAR})\b|(?<![\d-])({_YEAR}){_DASH}({_YEAR})(?![\d-])"
)
def _year_range(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    a, b = (int(m[1]), int(m[2])) if m[1] else (int(m[3]), int(m[4]))
    if b < a:
        return None
    return {"kind": "period", "period_start": dt.date(a, 1, 1), "period_end": dt.date(b, 12, 31)}


@_rule(rf"\b({_MONTH})\s+({_YEAR})\b")
def _month_year(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    start, end = _month(int(m[2]), MONTHS[m[1].lower()])
    return {"kind": "period", "period_start": start, "period_end": end}


def _relative_rule(pattern: str, what: str) -> Rule:
    def f(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
        if ref is None:
            return None
        if what == "today":
            return {"kind": "date", "date": ref, "relative": True}
        if what == "month_end":
            return {"kind": "date", "date": _month(ref.year, ref.month)[1], "relative": True}
        if what == "quarter_end":
            end = _quarter(ref.year, (ref.month - 1) // 3 + 1)[1]
            return {"kind": "date", "date": end, "relative": True}
        if what == "year_end":
            return {"kind": "date", "date": dt.date(ref.year, 12, 31), "relative": True}
        year = ref.year - 1 if what == "last_year" else ref.year
        return {
            "kind": "period",
            "period_start": dt.date(year, 1, 1),
            "period_end": dt.date(year, 12, 31),
            "relative": True,
        }

    return re.compile(rf"\b(?:{pattern})\b", re.I), f


@_rule(
    rf"(?:(?<![\w])({_CUR})\s*({_NUM})(?:\s*({_SCALE})(?![\w]))?(?:\.[-–—]|[-–—](?!\d))?"
    rf"|({_NUM})(?:\s*({_SCALE})(?![\w]))?(?:\.[-–—])?\s*({_CUR})(?![\w]))"
)
def _amount(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    cur, num, scale = (m[1], m[2], m[3]) if m[1] else (m[6], m[4], m[5])
    written = parse_number(num)
    alt = None
    thousands = None if scale else dot_thousands(num)
    if thousands is not None:  # "CHF 410.000": an amount with three decimals is thousands
        written, alt = thousands, written
    value = written * (_SCALES[scale.lower()] if scale else 1)
    return {
        "kind": "amount",
        "value": value,
        "written": written,
        "currency": _CURRENCIES[cur.lower()],
        "alt": alt,
    }


@_rule(rf"({_NUM})\s*(?:%|pour\s?cent|pourcent|prozent|per\s?cento|percent|per\s?cent)(?![\w])")
def _percent(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    return {"kind": "percent", "value": parse_number(m[1]) / 100}


@_rule(rf"({_NUM})\s*({_SCALE})(?![\w])")
def _scaled(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    written = parse_number(m[1])
    return {"kind": "number", "value": written * _SCALES[m[2].lower()], "written": written}


@_rule(_NUM)
def _number(m: re.Match[str], ref: dt.date | None) -> dict[str, Any] | None:
    return {"kind": "number", "value": parse_number(m[0]), "alt": dot_thousands(m[0])}


# Earlier rules win where matches overlap.
RULES: list[Rule] = [
    _iso,
    _dotted,
    _day_month_year,
    _month_day_year,
    *(_relative_rule(p, w) for p, w in _RELATIVE),
    _q_short,
    _q_words,
    _year_range,
    _month_year,
    _amount,
    _percent,
    _scaled,
    _number,
]


def _matches(text: str, ref: dt.date | None) -> Iterator[Mention]:
    taken: list[tuple[int, int]] = []
    for pattern, build in RULES:
        for m in pattern.finditer(text):
            s, e = m.span()
            if any(s < te and ts < e for ts, te in taken):
                continue
            fields = build(m, ref)
            if fields is None:
                continue
            taken.append((s, e))
            yield Mention(text=m[0], start=s, end=e, **fields)


def find(text: str, reference: dt.date | None = None) -> list[Mention]:
    """Every value recognised in `text`, in reading order. Relative expressions ("fin du
    trimestre", "last year") are resolved only when a reference date is given."""
    return sorted(_matches(text, reference), key=lambda m: m.start)


def hints(mentions: list[Mention]) -> str:
    """One line per mention, for the extraction prompt."""
    return "\n".join(f'- "{m.text}" = {m.describe()}' for m in mentions)


def grounding_values(mentions: list[Mention]) -> list[float]:
    """Numbers a correct extraction may use: values, percent as written and as decimal,
    and the years, months and days of dates and periods."""
    out: list[float] = []
    for m in mentions:
        if m.alt is not None:
            out.append(m.alt)
        if m.value is not None:
            out.append(m.value)
            if m.kind == "percent":
                out.append(m.value * 100)
        for d in (m.date, m.period_start, m.period_end):
            if d is not None:
                out += [float(d.year), float(d.month), float(d.day)]
    return out


# Short words that mark a language: the interface answers in the language of the request.
_LANG_WORDS: dict[str, frozenset[str]] = {
    "fr": frozenset(
        [
            "le",
            "la",
            "les",
            "un",
            "une",
            "des",
            "du",
            "de",
            "et",
            "est",
            "pour",
            "sur",
            "avec",
            "dans",
            "mon",
            "ma",
            "mes",
            "mon",
            "quel",
            "quelle",
            "combien",
            "je",
            "j",
            "il",
            "elle",
            "nous",
            "vous",
            "au",
            "aux",
            "ce",
            "cette",
            "qui",
            "que",
            "ne",
            "pas",
            "par",
            "sont",
            "depuis",
            "à",
            "pendant",
            "ans",
            "mois",
            "francs",
        ]
    ),
    "de": frozenset(
        [
            "der",
            "die",
            "das",
            "ein",
            "eine",
            "einen",
            "und",
            "ist",
            "für",
            "auf",
            "mit",
            "im",
            "in",
            "mein",
            "meine",
            "wie",
            "viel",
            "ich",
            "er",
            "sie",
            "wir",
            "dem",
            "den",
            "des",
            "zu",
            "nicht",
            "von",
            "seit",
            "am",
            "beim",
            "wann",
            "welche",
            "wieviel",
            "hoch",
            "jahre",
            "monat",
            "franken",
        ]
    ),
    "it": frozenset(
        [
            "il",
            "lo",
            "la",
            "gli",
            "le",
            "un",
            "una",
            "dei",
            "della",
            "di",
            "e",
            "è",
            "per",
            "su",
            "con",
            "nel",
            "mio",
            "mia",
            "quanto",
            "quanti",
            "io",
            "lui",
            "lei",
            "noi",
            "del",
            "al",
            "che",
            "non",
            "sono",
            "dal",
            "da",
            "quale",
            "anno",
            "anni",
            "mese",
            "franchi",
        ]
    ),
    "en": frozenset(
        [
            "the",
            "a",
            "an",
            "and",
            "is",
            "for",
            "on",
            "with",
            "in",
            "my",
            "how",
            "much",
            "many",
            "i",
            "he",
            "she",
            "we",
            "of",
            "to",
            "not",
            "from",
            "since",
            "what",
            "which",
            "when",
            "does",
            "do",
            "at",
            "years",
            "months",
        ]
    ),
}
_LANG_WORD = re.compile(r"[a-zà-öø-ÿ]+", re.IGNORECASE)


def language_of(text: str) -> str | None:
    """fr, de, it or en, from the request's short words; None when unclear (too few words,
    or a tie)."""
    words = [w.lower() for w in _LANG_WORD.findall(text or "")]
    scores = {lang: sum(w in marks for w in words) for lang, marks in _LANG_WORDS.items()}
    best = sorted(scores.items(), key=lambda kv: -kv[1])
    if best[0][1] < 2 or best[0][1] == best[1][1]:
        return None
    return best[0][0]
