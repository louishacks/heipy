"""Look up Swiss cantons, communes and postal codes in the territory reference.

Tool `territory.lookup`: one row per place found for a name, a postal code (NPA/PLZ/NAP,
with or without its locality), a BFS commune number or a former commune, with the canton,
commune, BFS number, district and postal codes. Data and matching: `peritus.territory`.
"""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from peritus import territory
from peritus.errors import ToolError
from peritus.result import Source
from peritus.tools.registry import ToolRegistry


class LookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(
        min_length=1,
        max_length=100,
        description="A commune, locality or canton name, a postal code ('1003' or "
        "'1003 Lausanne'), or a BFS commune number ('BFS 5586'), as written by the user.",
    )
    language: Literal["en", "fr", "de", "it"] = Field(
        default="en", description="Language of the canton names in the result."
    )


class Place(BaseModel):
    kind: territory.MatchKind = Field(
        description="canton, postal_code, commune, locality (a place within a commune) or "
        "former_commune (merged or renamed; the commune fields give today's commune)."
    )
    score: float = Field(description="1 for an exact name, lower for a close spelling.")
    matched: str = Field(description="The name or postal code that matched.")
    canton: str | None = Field(description="Two-letter canton code; None for Liechtenstein.")
    canton_name: str | None
    commune: str | None = None
    commune_bfs: int | None = Field(default=None, description="BFS commune number.")
    district: str | None = None
    postal_code: int | None = None
    locality: str | None = None
    language: str | None = Field(default=None, description="Main language of the locality.")
    commune_postal_codes: list[int] = Field(default_factory=list)
    former_commune: str | None = None
    former_bfs: int | None = None
    former_until: dt.date | None = Field(
        default=None, description="Date of the mutation that ended the former commune."
    )


class LookupResult(BaseModel):
    query: str
    count: int
    places: list[Place]
    exact: bool = Field(description="Whether the places match exactly (not a close spelling).")
    display: str
    assumptions: list[str]
    sources: list[Source]


def _place(m: territory.Match, lang: str, commune: territory.Commune | None = None) -> Place:
    c = commune or m.commune
    code = c.canton if c else m.canton
    ct = territory.data().cantons.get(code or "")
    loc = m.locality
    s = m.succession
    return Place(
        kind=m.kind,
        score=m.score,
        matched=m.matched,
        canton=code,
        canton_name=ct.name(lang) if ct else ("Liechtenstein" if loc else None),
        commune=c.name if c else (loc.commune if loc else None),
        commune_bfs=c.bfs if c else (loc.commune_bfs if loc else None),
        district=c.district if c else None,
        postal_code=loc.postal_code if loc else None,
        locality=loc.name if loc else None,
        language=loc.language if loc else None,
        commune_postal_codes=territory.postal_codes_of(c.bfs) if c else [],
        former_commune=s.former_name if s else None,
        former_bfs=s.former_bfs if s else None,
        former_until=s.date if s else None,
    )


def _line(p: Place) -> str:
    if p.kind == "canton":
        return f"canton {p.canton_name} ({p.canton})"
    where = f"{p.commune} (BFS {p.commune_bfs}, {p.canton})"
    if p.kind == "postal_code":
        return f"{p.postal_code} {p.locality}: commune {where}"
    if p.kind == "former_commune":
        return f"former commune {p.former_commune} (until {p.former_until}): today {where}"
    if p.kind == "locality":
        return f"locality {p.locality} in the commune {where}"
    return f"commune {where}"


def lookup(params: LookupInput) -> LookupResult:
    found = territory.search(params.query, limit=10)
    places: list[Place] = []
    for m in found:
        if m.kind == "former_commune" and m.succession:
            places += [_place(m, params.language, c) for c in m.succession.current]
        else:
            places.append(_place(m, params.language))
    if not places:
        raise ToolError(
            f"No Swiss canton, commune, locality or postal code matches {params.query!r}. "
            "Check the spelling or give the postal code."
        )
    exact = all(p.score == 1.0 for p in places)
    notes = [
        f"Communes as on {territory.data().manifest['retrieved']} (BFS official commune "
        "register); postal codes from the swisstopo directory of localities.",
        "A postal code can cover several communes, and a commune several postal codes.",
    ]
    if not exact:
        notes.append("No exact match: these are close spellings; check the name.")
    if len({p.commune_bfs for p in places if p.kind != "canton"}) > 1:
        notes.append("Several places match: ask which one is meant if it matters.")
    return LookupResult(
        query=params.query,
        count=len(places),
        places=places,
        exact=exact,
        display="; ".join(_line(p) for p in places),
        assumptions=notes,
        sources=territory.sources(),
    )


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "territory.lookup",
        description="Find a Swiss canton, commune, locality or postal code (NPA/PLZ) in "
        "the official registers: canton, commune, BFS number, district and postal codes; "
        "former communes give today's commune.",
    )(lookup)
