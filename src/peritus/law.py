"""Swiss federal codes as cited sources: the Civil Code (CC, SR 210), the Code of
Obligations (CO, SR 220) and the Criminal Code (CP, SR 311.0), in French, German and
Italian.

The text comes from a pinned snapshot of the consolidated versions published on Fedlex
(Akoma Ntoso XML, converted by `scripts/fedlex_extract.py` into one compressed JSON file per
code and language under `peritus/data/law/`). Nothing is fetched at run time: an article is
looked up by number and returned word for word, with its consolidation date and URL.

Two uses:

- `article()` / the tool `law.article`: the exact text of an article (labelled `retrieved`).
- `citations()` / `unknown_citations()`: references such as "art. 335c CO", "Art. 8 ZGB" or
  "art. 260bis CP" found in a text, and those that name an article the code does not have.
  The number check of generated answers uses them: an existing citation is not a figure, a
  citation of an article that does not exist is refused.
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import re
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any, Literal

from peritus.errors import ToolError

Code = Literal["CC", "CO", "CP"]
Language = Literal["fr", "de", "it"]

CODES: dict[str, dict[str, str]] = {
    "CC": {"sr": "210", "fr": "Code civil suisse", "de": "Schweizerisches Zivilgesetzbuch",
           "it": "Codice civile svizzero"},
    "CO": {"sr": "220", "fr": "Code des obligations", "de": "Obligationenrecht",
           "it": "Codice delle obbligazioni"},
    "CP": {"sr": "311.0", "fr": "Code pénal suisse", "de": "Schweizerisches Strafgesetzbuch",
           "it": "Codice penale svizzero"},
}  # fmt: skip

# Abbreviations used in the three languages (and English), mapped to the code.
ABBREVIATIONS: dict[str, Code] = {
    "CC": "CC", "ZGB": "CC", "SCC": "CC",
    "CO": "CO", "OR": "CO",
    "CP": "CP", "StGB": "CP",
}  # fmt: skip

SUFFIXES = ("bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "novies",
            "decies")  # fmt: skip

# "art. 335c", "Art. 8", "article 260bis", "art. 268a bis", "art. 41 al. 1", "Art. 97 Abs. 1 lit. a"
_LATIN = "|".join(SUFFIXES)
_NUMBER = r"(\d{1,4})\s?((?:[a-z](?![a-z]))?\s?(?:" + _LATIN + r")?)"
_DETAIL = (
    r"(?:\s*,?\s*(?:al\.|alinéa|Abs\.|cpv\.|para\.|ch\.|Ziff\.|n\.|let\.|lit\.|Bst\.|"
    r"lett\.)\s*\d*[a-z]?)*"
)
CITATION = re.compile(
    r"\b(?:art(?:icle|ikel|icolo)?s?|Art(?:ikel|icle|icolo)?s?)\.?\s*"
    + _NUMBER
    + _DETAIL
    + r"\s+(?:du\s+|des\s+|de\s+l'|del\s+|dello\s+)?("
    + "|".join(sorted(ABBREVIATIONS, key=len, reverse=True))
    + r")\b"
)


@dataclass(frozen=True)
class Citation:
    code: Code
    article: str  # normalised: "335c", "260bis", "8"
    text: str  # as written
    start: int
    end: int


@dataclass(frozen=True)
class Article:
    code: Code
    sr: str
    article: str
    language: Language
    title: str | None  # marginal note, when the text has one
    text: str  # the whole article, paragraphs joined by newlines
    paragraphs: list[dict[str, str]]  # [{"num": "1", "text": "..."}]
    url: str
    consolidation: dt.date  # date from which this consolidated version applies
    retrieved_at: str
    repealed: bool = False


def normalise_number(number: str) -> str:
    """'335 c' -> '335c', '260 bis' -> '260bis', 'Art. 8' -> '8'."""
    cleaned = re.sub(r"(?i)^art(?:icle|ikel|icolo)?s?\.?\s*", "", number.strip())
    cleaned = re.sub(r"\s+", "", cleaned).lower()
    if not re.fullmatch(r"\d{1,4}[a-z]?(?:" + _LATIN + r")?", cleaned):
        raise ToolError(f"'{number}' is not an article number (expected e.g. 335c or 260bis)")
    return cleaned


def citations(text: str) -> list[Citation]:
    """References to an article of the CC, CO or CP written in `text`."""
    found = []
    for m in CITATION.finditer(text):
        number, suffix, abbr = m.group(1), re.sub(r"\s", "", m.group(2) or ""), m.group(3)
        found.append(Citation(ABBREVIATIONS[abbr], f"{number}{suffix}", m.group(0), *m.span()))
    return found


# --------------------------------------------------------------------------- snapshot


def snapshot_info(code: str, language: str = "fr") -> dict[str, Any] | None:
    """Metadata of the installed snapshot (title, consolidation date, URLs, SHA-256)."""
    snap = _snapshot(code, language)
    return {k: v for k, v in snap.items() if k not in ("articles", "_index")} if snap else None


@cache
def _snapshot(code: str, language: str) -> dict[str, Any] | None:
    sr = CODES[code]["sr"].replace(".", "_")
    path = resources.files("peritus") / "data" / "law" / f"{sr}_{language}.json.gz"
    if not path.is_file():
        return None
    with path.open("rb") as raw, gzip.open(raw, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    data["_index"] = {a["number"]: a for a in data["articles"]}
    return data


def available(code: str, language: str = "fr") -> bool:
    return code in CODES and _snapshot(code, language) is not None


def article_numbers(code: str, language: str = "fr", *, in_force: bool = False) -> set[str]:
    """Article numbers of the code; with `in_force`, without repealed articles."""
    snap = _snapshot(code, language)
    if not snap:
        return set()
    return {n for n, a in snap["_index"].items() if not (in_force and a.get("repealed"))}


def article(code: str, number: str, language: str = "fr") -> Article:
    """The text of one article, word for word, from the pinned snapshot."""
    code = ABBREVIATIONS.get(code, code)  # type: ignore[assignment]
    if code not in CODES:
        raise ToolError(f"Unknown code '{code}' (expected CC, CO or CP)")
    snap = _snapshot(code, language)
    if snap is None:
        raise ToolError(f"No snapshot of the {code} in '{language}' is installed")
    key = normalise_number(number)
    entry = snap["_index"].get(key)
    if entry is None:
        raise ToolError(
            f"The {code} (consolidated version of {snap['consolidation']}) has no article {key}"
        )
    return Article(
        code=code,  # type: ignore[arg-type]
        sr=CODES[code]["sr"],
        article=key,
        language=language,  # type: ignore[arg-type]
        title=entry.get("title"),
        text=entry["text"],
        paragraphs=entry.get("paragraphs", []),
        url=f"{snap['url']}#{entry['eid']}",
        consolidation=dt.date.fromisoformat(snap["consolidation"]),
        retrieved_at=snap["retrieved_at"],
        repealed=bool(entry.get("repealed")),
    )


def unknown_citations(text: str) -> list[str]:
    """Citations in `text` of an article that the code does not have or that was repealed.
    Codes without an installed snapshot are not checked."""
    unknown = []
    for c in citations(text):
        numbers = article_numbers(c.code, in_force=True)
        if numbers and c.article not in numbers:
            unknown.append(c.text)
    return unknown


def cited_spans(text: str) -> list[tuple[int, int]]:
    """Spans of citations of an installed code, so that the number check does not read
    article numbers as figures (`unknown_citations` reports the wrong ones)."""
    return [(c.start, c.end) for c in citations(text) if available(c.code)]
