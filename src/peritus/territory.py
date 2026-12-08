"""Swiss territory reference: cantons, communes, postal codes and commune history.

A local, versioned copy of official data (built by `scripts/territory_build.py`, files in
`peritus/data/territory/`, sources and licences in its `manifest.json`):

- the 26 cantons with their BFS numbers and names in German, French, Italian and English;
- the communes of the BFS official commune register (BFS number, canton, district);
- the localities of the swisstopo official directory with postal codes (NPA/PLZ/NAP);
- the commune mutations since 1960 (mergers, renamings), to find today's commune of a
  former one.

Nothing is fetched at run time. Matching is deterministic: names are compared without
case, accents or punctuation (`key`), and close spellings by `difflib` ratio.

Used by skills through `skill.yaml` (`territory: {field: canton_code}`): the canton names,
main towns and "postal code + locality" written in a request fill a canton input (see
`lexicon`), and forms show canton names in the reader's language (`choice_label`).
"""

from __future__ import annotations

import csv
import datetime as dt
import difflib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from typing import Any, Literal

from peritus.repair import LexiconEntry
from peritus.result import Source

CantonCode = Literal[
    "AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE",
    "NW", "OW", "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH",
]  # fmt: skip
CANTONS: tuple[str, ...] = CantonCode.__args__  # type: ignore[attr-defined]
LANGUAGES = ("de", "fr", "it", "en")
# How a skill input names a canton: its code ("VD") or the BFS name ("Valais / Wallis").
FieldKind = Literal["canton_code", "canton_bfs_name"]
MatchKind = Literal["canton", "postal_code", "locality", "commune", "former_commune"]

# Usual names of towns in the other national languages and English (not in the register).
EXONYMS: dict[str, tuple[str, ...]] = {
    "Bern": ("Berne", "Berna"),
    "Genève": ("Genf", "Ginevra", "Geneva"),
    "Basel": ("Bâle", "Basilea", "Basle"),
    "Luzern": ("Lucerne", "Lucerna"),
    "Zürich": ("Zurigo",),
    "St. Gallen": ("Saint-Gall", "San Gallo"),
    "Neuchâtel": ("Neuenburg",),
    "Fribourg": ("Freiburg", "Friburgo"),
    "Solothurn": ("Soleure", "Soletta"),
    "Sion": ("Sitten",),
    "Chur": ("Coire", "Coira"),
    "Schaffhausen": ("Schaffhouse", "Sciaffusa"),
    "Sierre": ("Siders",),
    "Martigny": ("Martinach",),
    "Bellinzona": ("Bellenz",),
    "Delémont": ("Delsberg",),
    "Zug": ("Zoug", "Zugo"),
}

# Towns whose name in a request fixes the canton (a canton input set from a lexicon).
# Left out: names that are also common words or start other names (Zug: train; Basel
# starts Basel-Landschaft; Appenzell starts both half-cantons; Baden; Emmen/Emmental).
LEXICON_TOWNS = (
    "Zürich", "Winterthur", "Uster", "Bern", "Biel/Bienne", "Thun", "Köniz", "Luzern",
    "Altdorf (UR)", "Schwyz", "Sarnen", "Stans", "Glarus", "Fribourg", "Solothurn", "Olten",
    "Liestal", "Schaffhausen", "Herisau", "St. Gallen", "Chur", "Davos", "Aarau",
    "Frauenfeld", "Kreuzlingen", "Bellinzona", "Lugano", "Locarno", "Lausanne", "Montreux",
    "Yverdon-les-Bains", "Nyon", "Vevey", "Morges", "Renens (VD)", "Sion", "Sierre",
    "Martigny", "Monthey", "Neuchâtel", "La Chaux-de-Fonds", "Genève", "Carouge (GE)",
    "Meyrin", "Delémont",
)  # fmt: skip

# Adjectives of canton names (French), as written in requests ("employeur vaudois").
ADJECTIVES: dict[str, tuple[str, ...]] = {
    "VD": ("vaudois",),
    "GE": ("genevois",),
    "VS": ("valaisan",),
    "FR": ("fribourgeois",),
    "NE": ("neuchâtelois",),
    "JU": ("jurassien",),
    "TI": ("tessinois",),
}
# Canton names left out of lexicons: also a common word (Zug: train).
UNSAFE_TERMS = frozenset({"Zug"})

FUZZY_CUTOFF = 0.82
_SAINT = {"st", "ste", "saint", "sainte", "sankt", "san", "santa", "sta"}
_CANTON_SUFFIX = re.compile(r"\s*\(([A-Z]{2})\)$")
_NPA_TEXT = re.compile(r"(?<![\d'’.,])(?:CH[- ]?)?([1-9]\d{3})(?![\d'’.,]\d)\s+(?=[^\W\d])", re.I)


def _bare(locality: str) -> str:
    """Locality name without its delivery number: "Lausanne 25" -> "Lausanne"."""
    return re.sub(r"\s+\d+$", "", locality)


def key(text: str) -> str:
    """Comparison form of a name: lower case, no accents, punctuation as spaces, and
    `St.`, `Saint`, `Sankt`, `San` as one word."""
    t = unicodedata.normalize("NFKD", text.casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    words = re.sub(r"[\W_]+", " ", t).split()
    return " ".join("st" if w in _SAINT else w for w in words)


# --------------------------------------------------------------------------- data


@dataclass(frozen=True)
class Canton:
    code: str
    bfs: int
    bfs_name: str  # as in the BFS register and STAT-TAB ("Bern / Berne")
    names: dict[str, str]  # de, fr, it, en

    def name(self, lang: str | None = None) -> str:
        return self.names.get(lang or "en", self.names["en"])


@dataclass(frozen=True)
class Commune:
    bfs: int
    name: str
    canton: str
    district_bfs: int | None
    district: str | None
    historical_code: int


@dataclass(frozen=True)
class Locality:
    """One row of the directory of localities: a locality (with postal code) in a commune.
    A postal code can span several communes; `share_pct` is the share of its addresses."""

    postal_code: int
    suffix: str  # Zusatzziffer: tells apart localities sharing a postal code
    name: str
    commune_bfs: int
    commune: str
    canton: str | None  # None: Liechtenstein
    language: str
    share_pct: float


@dataclass(frozen=True)
class Mutation:
    number: int
    date: dt.date
    from_code: int
    from_bfs: int
    from_name: str
    to_code: int
    to_bfs: int
    to_name: str


@dataclass(frozen=True)
class Data:
    cantons: dict[str, Canton]
    communes: dict[int, Commune]
    localities: list[Locality]
    mutations: list[Mutation]
    manifest: dict[str, Any]
    by_postal_code: dict[int, list[Locality]] = field(default_factory=dict)
    commune_by_code: dict[int, Commune] = field(default_factory=dict)


def _file(name: str) -> str:
    return (resources.files("peritus") / "data" / "territory" / name).read_text(encoding="utf-8")


def _rows(name: str) -> list[dict[str, str]]:
    return list(csv.DictReader(_file(name).splitlines()))


@cache
def data() -> Data:
    cantons = {c["code"]: Canton(**c) for c in json.loads(_file("cantons.json"))}
    communes = {
        int(r["bfs"]): Commune(
            bfs=int(r["bfs"]),
            name=r["name"],
            canton=r["canton"],
            district_bfs=int(r["district_bfs"]) if r["district_bfs"] else None,
            district=r["district"] or None,
            historical_code=int(r["historical_code"]),
        )
        for r in _rows("communes.csv")
    }
    localities = [
        Locality(
            postal_code=int(r["npa"]),
            suffix=r["suffix"],
            name=r["name"],
            commune_bfs=int(r["commune_bfs"]),
            commune=r["commune"],
            canton=r["canton"] or None,
            language=r["language"],
            share_pct=float(r["share_pct"]),
        )
        for r in _rows("localities.csv")
    ]
    mutations = [
        Mutation(
            number=int(r["mutation"]),
            date=dt.date.fromisoformat(r["date"]),
            from_code=int(r["from_historical_code"]),
            from_bfs=int(r["from_bfs"]),
            from_name=r["from_name"],
            to_code=int(r["to_historical_code"]),
            to_bfs=int(r["to_bfs"]),
            to_name=r["to_name"],
        )
        for r in _rows("mutations.csv")
    ]
    by_npa: dict[int, list[Locality]] = {}
    for loc in localities:
        by_npa.setdefault(loc.postal_code, []).append(loc)
    return Data(
        cantons=cantons,
        communes=communes,
        localities=localities,
        mutations=mutations,
        manifest=json.loads(_file("manifest.json")),
        by_postal_code=by_npa,
        commune_by_code={c.historical_code: c for c in communes.values()},
    )


def sources() -> list[Source]:
    """The sources of the reference, for results."""
    m = data().manifest
    retrieved = dt.datetime.fromisoformat(m["retrieved"]).replace(tzinfo=dt.UTC)
    return [
        Source(
            url=s["url"],
            institution=s["institution"],
            dataset_id=s["dataset_id"],
            title=s["title"],
            retrieved_at=retrieved,
            period=m["state"],
            licence=s["licence"],
        )
        for s in m["sources"].values()
    ]


# --------------------------------------------------------------------------- lookups


def _variants(name: str) -> list[str]:
    """A register name and its parts: "Biel/Bienne" -> Biel, Bienne; "Muri (AG)" -> Muri;
    "Bern / Berne" -> Bern, Berne."""
    out = [name]
    bare = _CANTON_SUFFIX.sub("", name)
    out += [bare] + [p.strip() for p in bare.split("/") if p.strip()]
    out += list(EXONYMS.get(bare, ()))
    return list(dict.fromkeys(out))


@cache
def _canton_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for c in data().cantons.values():
        for n in [c.code, *c.names.values(), *_variants(c.bfs_name)]:
            index[key(n)] = c.code
    return index


def canton(text: str) -> Canton | None:
    """The canton named exactly (any case or accents) by a code, a name in de/fr/it/en or
    its BFS name. "VD", "Waadt", "Valais / Wallis", "geneve" all resolve."""
    code = _canton_index().get(key(text))
    return data().cantons[code] if code else None


def commune(bfs: int) -> Commune | None:
    """Today's commune with this BFS number."""
    return data().communes.get(bfs)


def postal_code(npa: int) -> list[Locality]:
    """The localities with this postal code, largest share of addresses first."""
    return sorted(data().by_postal_code.get(npa, []), key=lambda x: -x.share_pct)


def postal_codes_of(bfs: int) -> list[int]:
    """The postal codes of a commune's localities."""
    return sorted({x.postal_code for x in data().localities if x.commune_bfs == bfs})


@dataclass(frozen=True)
class Succession:
    """A former commune and the commune(s) that hold its territory today."""

    former_bfs: int
    former_name: str
    date: dt.date  # date of the mutation that ended the former commune
    current: tuple[Commune, ...]


def successors(name_or_bfs: str | int) -> list[Succession]:
    """Today's communes of a former commune, given by its name or former BFS number, by
    following the BFS mutations (mergers, renamings, divisions) to the present."""
    d = data()
    nexts: dict[int, set[int]] = {}
    for m in d.mutations:
        nexts.setdefault(m.from_code, set()).add(m.to_code)
    if isinstance(name_or_bfs, int):
        starts = [m for m in d.mutations if m.from_bfs == name_or_bfs]
    else:
        k = key(name_or_bfs)
        starts = [m for m in d.mutations if k in {key(v) for v in _variants(m.from_name)}]
    out: dict[tuple[int, str], Succession] = {}
    for m in starts:
        if m.from_code in d.commune_by_code:
            continue  # still exists under this code
        seen, todo, found = {m.from_code}, [m.from_code], set()
        while todo:
            code = todo.pop()
            if code in d.commune_by_code:
                found.add(code)
                continue
            for n in nexts.get(code, ()):
                if n not in seen:
                    seen.add(n)
                    todo.append(n)
        current = tuple(sorted((d.commune_by_code[c] for c in found), key=lambda c: c.bfs))
        if not current:
            continue
        ident = (m.from_bfs, m.from_name)
        last = max(x.date for x in d.mutations if x.from_code == m.from_code)
        if ident not in out or out[ident].date < last:
            out[ident] = Succession(m.from_bfs, m.from_name, last, current)
    return sorted(out.values(), key=lambda s: (s.former_name, s.date))


@dataclass(frozen=True)
class Match:
    """A place found for a query. `score` is 1 for an exact match (case and accents
    aside), lower for a close spelling."""

    kind: MatchKind
    score: float
    canton: str | None
    commune: Commune | None = None
    locality: Locality | None = None
    succession: Succession | None = None
    matched: str = ""


@cache
def _name_index() -> dict[str, list[tuple[MatchKind, Any]]]:
    """Comparison key -> communes and localities with that name."""
    d = data()
    index: dict[str, list[tuple[MatchKind, Any]]] = {}
    for c in d.communes.values():
        for v in _variants(c.name):
            index.setdefault(key(v), []).append(("commune", c))
    for loc in d.localities:
        bare = _bare(loc.name)  # "Lausanne 25" -> Lausanne
        for v in {loc.name, bare}:
            entries = index.setdefault(key(v), [])
            # one entry per locality name and commune (Lausanne 1000..1018 are one place)
            if not any(k == "locality" and x.name == loc.name and x.commune_bfs ==
                       loc.commune_bfs for k, x in entries):  # fmt: skip
                entries.append(("locality", loc))
    return index


@cache
def _former_keys() -> frozenset[str]:
    return frozenset(key(v) for m in data().mutations for v in _variants(m.from_name))


def _by_name(text: str, score: float) -> list[Match]:
    out: list[Match] = []
    for kind, item in _name_index().get(key(text), []):
        if kind == "commune":
            out.append(Match("commune", score, item.canton, commune=item, matched=item.name))
        else:
            out.append(
                Match(
                    "locality",
                    score,
                    item.canton,
                    commune=commune(item.commune_bfs),
                    locality=item,
                    matched=item.name,
                )
            )
    return out


def search(text: str, limit: int = 10) -> list[Match]:
    """Places named by `text`: a canton, a postal code (with or without its locality), a
    commune or locality, a BFS number ("BFS 5586"), or a former commune. Exact matches
    first; close spellings only when nothing matches exactly."""
    text = text.strip()
    out: list[Match] = []
    c = canton(text)
    if c:
        out.append(Match("canton", 1.0, c.code, matched=c.name()))
    m = re.fullmatch(r"(?:CH[- ]?)?([1-9]\d{3})(?:\s+(.+))?", text, re.I)
    if m:
        locs = postal_code(int(m.group(1)))
        if m.group(2):
            wanted = key(m.group(2))
            named = [x for x in locs if key(x.name).startswith(wanted) or wanted in key(x.commune)]
            locs = named or locs
        out += [
            Match(
                "postal_code",
                1.0,
                x.canton,
                commune=commune(x.commune_bfs),
                locality=x,
                matched=f"{x.postal_code} {x.name}",
            )
            for x in locs
        ]
        return out[:limit]
    b = re.fullmatch(r"(?:BFS|OFS|UST)[- ]?(?:n[or]\.?\s*)?(\d{1,4})", text, re.I)
    if b:
        found = commune(int(b.group(1)))
        if found:
            return [Match("commune", 1.0, found.canton, commune=found, matched=found.name)]
        return [
            Match("former_commune", 1.0, None, succession=s, matched=s.former_name)
            for s in successors(int(b.group(1)))
        ][:limit]
    out += _by_name(text, 1.0)
    if not any(x.kind == "commune" for x in out):
        out += [
            Match("former_commune", 1.0, None, succession=s, matched=s.former_name)
            for s in successors(text)
        ]
    if not out:
        k = key(text)
        keys = list(_name_index()) + list(_canton_index()) + list(_former_keys())
        for close in difflib.get_close_matches(k, keys, n=limit, cutoff=FUZZY_CUTOFF):
            score = round(difflib.SequenceMatcher(None, k, close).ratio(), 3)
            if close in _canton_index():
                cc = data().cantons[_canton_index()[close]]
                out.append(Match("canton", score, cc.code, matched=cc.name()))
            out += _by_name(close, score)
            if close in _former_keys() and close not in _name_index():
                out += [
                    Match("former_commune", score, None, succession=s, matched=s.former_name)
                    for s in successors(close)
                ]
        out.sort(key=lambda x: -x.score)
    return _dedupe(out)[:limit]


def _dedupe(matches: list[Match]) -> list[Match]:
    """A locality named like a commune found (the locality Lausanne, which also covers
    parts of Ecublens) is shown once, as the commune; other localities stay (Villnachern,
    a locality of Brugg since the merger)."""
    names = {key(_CANTON_SUFFIX.sub("", x.commune.name)) for x in matches
             if x.kind == "commune" and x.commune}  # fmt: skip
    out = []
    for x in matches:
        if x.kind == "locality" and x.locality and key(_bare(x.locality.name)) in names:
            continue
        if x not in out:
            out.append(x)
    return out


# --------------------------------------------------------------------------- requests


def postal_places_in(text: str) -> list[tuple[str, str]]:
    """(canton code, text found) for each "postal code + locality" written in `text`, such
    as "1003 Lausanne" or "CH-8001 Zürich". A number followed by a word that is not a
    locality of that postal code ("1200 francs") is not a place."""
    found: list[tuple[str, str]] = []
    for m in _NPA_TEXT.finditer(text):
        rest = text[m.end() :]
        rest_key = key(rest[:60])
        best: Locality | None = None
        best_key = ""
        for loc in postal_code(int(m.group(1))):
            for v in {loc.name, _bare(loc.name), loc.commune}:
                k = key(v)
                fits = rest_key == k or rest_key.startswith(k + " ")
                if fits and loc.canton and len(k) > len(best_key):
                    best, best_key = loc, k
        if best and best.canton:
            words = rest.split()
            n = next(i for i in range(1, len(words) + 1) if key(" ".join(words[:i])) == best_key)
            place = " ".join(words[:n]).rstrip(".,;:!?)»\"'")
            found.append((best.canton, f"{m.group(0)}{place}".strip()))
    return found


@cache
def _static_lexicon(field_name: str, kind: FieldKind) -> tuple[LexiconEntry, ...]:
    d = data()
    entries = []
    for c in d.cantons.values():
        terms = [c.names[lang] for lang in LANGUAGES]
        terms += [v for v in _variants(c.bfs_name) if "/" not in v]
        if kind == "canton_code":
            terms += list(ADJECTIVES.get(c.code, ()))
            towns = [x for x in d.communes.values() if x.canton == c.code and x.name in
                     LEXICON_TOWNS]  # fmt: skip
            for town in towns:
                terms += [v for v in _variants(town.name) if "(" not in v]
        terms = [t for t in dict.fromkeys(terms) if t not in UNSAFE_TERMS]
        value = c.code if kind == "canton_code" else c.bfs_name
        entries.append(
            LexiconEntry(
                field=field_name,
                value=value,
                terms=terms,
                source="peritus.territory: canton names"
                + (" and main towns" if kind == "canton_code" else ""),  # fmt: skip
            )
        )
    return tuple(entries)


def lexicon(field_name: str, kind: FieldKind, query: str | None = None) -> list[LexiconEntry]:
    """Lexicon entries that set a canton input from a request: canton names in de/fr/it/en
    (and, for codes, French adjectives, main towns and "postal code + locality" found in
    `query`). Matching and conflicts follow `peritus.repair.lexicon_matches`."""
    entries = list(_static_lexicon(field_name, kind))
    if kind == "canton_code" and query:
        for code, found in postal_places_in(query):
            entries.append(
                LexiconEntry(
                    field=field_name,
                    value=code,
                    terms=[found],
                    source="peritus.territory: swisstopo directory of localities",
                )
            )
    return entries


def choice_label(kind: FieldKind, value: str, lang: str) -> str | None:
    """Display name of a canton choice ("VD", "Valais / Wallis") in `lang`."""
    c = canton(value)
    return c.name(lang) if c else None
