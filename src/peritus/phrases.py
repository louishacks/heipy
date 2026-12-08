"""Sentences written by Python, in French, German and Italian.

Tools write their assumptions, table rows, source titles and result sentences in English:
results, traces and the model's grounding keep that text. For people, this module finds the
same sentence in a catalogue of templates (`data/phrases/phrases.yaml`) and gives it in their
language. It is a lookup, not a translation engine: a sentence that matches no template stays
in English.

A template is the English sentence with `{name}` for each part that varies (a number, a date,
a name). `{name:t}` translates that part again, for lists of items that have their own
template, and `{name:d}` matches only a date, month, year or quarter ("2026-12-07",
"2026-Q4"; a full date is written 07.12.2026). Other values are copied as written: numbers
keep the tool's formatting. Of the templates that match the whole sentence, the one with the
most fixed text wins; a text
of sentences joined by "; " is translated part by part, and a `{name:t}` part that is a list
joined by ", " item by item.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

PHRASES_FILE = Path(__file__).parent / "data" / "phrases" / "phrases.yaml"
LANGS = ("fr", "de", "it")
MAX_STRINGS = 2000  # distinct strings looked up per result (large tables repeat their words)
_SLOT = re.compile(r"\{(\w+)(:[td])?\}")
_DATE = r"\d{4}(?:-\d{2}(?:-\d{2})?|-Q\d)?"  # {name:d}: a date, a month, a year or a quarter
_VALUE = r"(?:(?!; ).)+?"  # a part that varies never spans two sentences joined by "; "
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_LETTERS = re.compile(r"[A-Za-z]{2,}")


@dataclass(frozen=True)
class Phrase:
    en: str
    pattern: re.Pattern[str]
    texts: dict[str, str]
    nested: frozenset[str]  # slots translated again
    dates: frozenset[str] = frozenset()  # slots holding a date
    literal: str = ""  # the longest fixed part: a quick test before the pattern
    fixed: int = 0  # characters outside the slots: the most specific template wins


def _compile(en: str) -> re.Pattern[str]:
    parts, last = [], 0
    for m in _SLOT.finditer(en):
        parts.append(re.escape(en[last : m.start()]))
        parts.append(f"(?P<{m.group(1)}>{_DATE if m.group(2) == ':d' else _VALUE})")
        last = m.end()
    parts.append(re.escape(en[last:]))
    return re.compile("".join(parts), re.DOTALL)


def load(path: Path = PHRASES_FILE) -> list[Phrase]:
    """The catalogue; every template has a text in each language with the same slots."""
    items = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    out = []
    for item in items:
        en = item["en"]
        slots = {m.group(1) for m in _SLOT.finditer(en)}
        texts = {lang: item[lang] for lang in LANGS}
        for lang, text in texts.items():
            found = {m.group(1) for m in _SLOT.finditer(text)}
            if found != slots:
                raise ValueError(f"{lang} of {en!r} has slots {sorted(found)}, not {sorted(slots)}")
        nested = frozenset(m.group(1) for m in _SLOT.finditer(en) if m.group(2) == ":t")
        dates = frozenset(m.group(1) for m in _SLOT.finditer(en) if m.group(2) == ":d")
        literal = max(_SLOT.split(en)[::3], key=len)  # split keeps 2 groups per slot
        fixed = len(_SLOT.sub("", en))
        out.append(Phrase(en, _compile(en), texts, nested, dates, literal, fixed))
    return out


@cache
def catalogue() -> tuple[Phrase, ...]:
    return tuple(load())


def _parts(text: str, sep: str, lang: str, phrases: tuple[Phrase, ...] | None) -> str | None:
    """A list joined by `sep` whose every item has a template."""
    if sep not in text:
        return None
    out = [translate(part, lang, phrases) for part in text.split(sep)]
    return None if any(t is None for t in out) else sep.join(t for t in out if t is not None)


def _date(value: str) -> str:
    """A full ISO date as people write it in Switzerland (07.12.2026); months stay as they are."""
    if _ISO_DAY.fullmatch(value):
        year, month, day = value.split("-")
        return f"{day}.{month}.{year}"
    return value


def translate(text: str, lang: str | None, phrases: tuple[Phrase, ...] | None = None) -> str | None:
    """`text` in `lang`, or None when no template matches (or `lang` is English).

    Sentences joined by "; " are translated part by part when every part has a template.
    """
    if lang not in LANGS or not text:
        return None
    best: tuple[Phrase, re.Match[str]] | None = None
    for p in phrases if phrases is not None else catalogue():
        if p.literal not in text or (best and best[0].fixed >= p.fixed):
            continue
        m = p.pattern.fullmatch(text)
        if m:
            best = (p, m)
    if best:
        p, m = best
        values = {}
        for name, value in m.groupdict().items():
            if name in p.nested:
                value = (
                    translate(value, lang, phrases) or _parts(value, ", ", lang, phrases) or value
                )
            elif name in p.dates:
                value = _date(value)
            values[name] = value
        return _SLOT.sub(lambda s: values[s.group(1)], p.texts[lang])
    return _parts(text, "; ", lang, phrases)


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        if _LETTERS.search(value):
            yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def for_result(result: dict[str, Any], lang: str | None) -> dict[str, str]:
    """English sentence -> its text in `lang`, for every sentence of a dumped result that
    the catalogue knows: data, assumptions and sources. The result itself is unchanged."""
    if lang not in LANGS:
        return {}
    found: dict[str, str] = {}
    seen: set[str] = set()
    for s in _strings([result.get("data"), result.get("sources")]):
        if s not in seen and len(seen) < MAX_STRINGS:
            seen.add(s)
            text = translate(s, lang)
            if text is not None:
                found[s] = text
    return found


def by_language(result: dict[str, Any]) -> dict[str, dict[str, str]]:
    """`for_result` in each language, so a page can switch language without a new run."""
    return {lang: for_result(result, lang) for lang in LANGS}
