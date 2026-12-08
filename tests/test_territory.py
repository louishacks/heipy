"""Swiss territory reference (`peritus.territory`) and its use by skills.

Expected values were read by hand in the BFS commune register (state 8 December 2026) and
the swisstopo directory of localities, not taken from the module.
"""

from __future__ import annotations

import datetime as dt
import typing
from pathlib import Path

import pytest

from peritus import SkillRegistry, repair, territory
from peritus.catalog import forms, localize_form
from peritus.errors import ToolError
from peritus.tools import family, swiss
from peritus.tools.places import LookupInput, lookup

ROOT = Path(__file__).resolve().parents[1]
SKILLS = SkillRegistry.discover(ROOT / "skills")


def test_counts_and_manifest() -> None:
    d = territory.data()
    assert len(d.cantons) == 26
    assert len(d.communes) == 2110  # 1 January 2026 mergers included
    assert d.manifest["retrieved"] == "2026-12-08"
    assert d.manifest["counts"]["localities"] == len(d.localities)
    assert all(s.licence and "terms_open" in s.licence for s in territory.sources())
    assert {s.institution for s in territory.sources()} == {
        "Federal Statistical Office (BFS/OFS)",
        "Federal Office of Topography (swisstopo)",
    }


def test_every_commune_and_locality_is_consistent() -> None:
    d = territory.data()
    assert {c.canton for c in d.communes.values()} == set(territory.CANTONS)
    for loc in d.localities:
        if loc.canton is None:  # Liechtenstein
            assert 7001 <= loc.commune_bfs <= 7011
            continue
        c = d.communes.get(loc.commune_bfs)
        if c:  # else a commune-free area (Staatswald Galm, a Comunanza)
            assert (c.name, c.canton) == (loc.commune, loc.canton)
        assert 1000 <= loc.postal_code <= 9699


def test_canton_literal_matches_the_register() -> None:
    assert sorted(territory.CANTONS) == sorted(territory.data().cantons)
    assert sorted(family.RATES_2026) == sorted(territory.CANTONS)


def test_bfs_region_names_match_swiss_statistics_names() -> None:
    regions = [r for r in typing.get_args(swiss.Region) if r != "Schweiz"]
    assert regions == [c.bfs_name for c in territory.data().cantons.values()]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("VD", "VD"),
        ("vd", "VD"),
        ("Waadt", "VD"),
        ("Genf", "GE"),
        ("Ginevra", "GE"),
        ("geneve", "GE"),
        ("Valais / Wallis", "VS"),
        ("Saint-Gall", "SG"),
        ("St. Gallen", "SG"),
        ("San Gallo", "SG"),
        ("Grischun", "GR"),
        ("Bâle-Campagne", "BL"),
        ("Appenzello Interno", "AI"),
    ],
)
def test_canton_names_in_every_language(text: str, code: str) -> None:
    found = territory.canton(text)
    assert found is not None and found.code == code


def test_canton_unknown() -> None:
    assert territory.canton("Bodensee") is None
    assert territory.canton("Appenzell") is None  # two half-cantons


def test_postal_code_lookup() -> None:
    first = territory.postal_code(1003)[0]
    assert (first.name, first.commune, first.commune_bfs, first.canton) == (
        "Lausanne",
        "Lausanne",
        5586,
        "VD",
    )
    assert territory.postal_code(999) == []
    assert 3007 in territory.postal_codes_of(351)  # Bern


@pytest.mark.parametrize(
    ("query", "kind", "commune", "canton"),
    [
        ("1003 Lausanne", "postal_code", "Lausanne", "VD"),
        ("CH-8001 Zürich", "postal_code", "Zürich", "ZH"),
        ("Bienne", "commune", "Biel/Bienne", "BE"),
        ("Sitten", "commune", "Sion", "VS"),
        ("BFS 5586", "commune", "Lausanne", "VD"),
        ("Lausane", "commune", "Lausanne", "VD"),  # close spelling
        ("Gruyeres", "commune", "Gruyères", "FR"),
    ],
)
def test_search(query: str, kind: str, commune: str, canton: str) -> None:
    m = territory.search(query)[0]
    assert (m.kind, m.commune and m.commune.name, m.canton) == (kind, commune, canton)


def test_search_keeps_homonyms_apart() -> None:
    found = {(m.commune.name, m.canton) for m in territory.search("Kilchberg") if m.commune}
    assert found == {("Kilchberg (ZH)", "ZH"), ("Kilchberg (BL)", "BL")}


def test_close_spelling_has_lower_score() -> None:
    assert territory.search("Lausanne")[0].score == 1.0
    assert 0.8 < territory.search("Lausane")[0].score < 1.0
    assert territory.search("Xyzzyplatz") == []


def test_former_commune_leads_to_todays_commune() -> None:
    # Villnachern (BFS 4122) merged into Brugg (BFS 4095) on 1 January 2026.
    [s] = territory.successors("Villnachern")
    assert (s.former_bfs, s.date, [c.bfs for c in s.current]) == (
        4122,
        dt.date(2026, 1, 1),
        [4095],
    )
    assert territory.successors(4122) == [s]
    # Several mergers in a row: Bussy-sur-Morges -> Bussy-Chardonney (1961) -> Hautemorges.
    [chain] = territory.successors("Bussy-sur-Morges")
    assert [c.name for c in chain.current] == ["Hautemorges"]


def test_postal_places_in_text() -> None:
    text = "Employeur à 1003 Lausanne, loyer 1200 francs, succursale CH-8001 Zürich."
    assert territory.postal_places_in(text) == [("VD", "1003 Lausanne"), ("ZH", "CH-8001 Zürich")]
    assert territory.postal_places_in("2502 Biel/Bienne") == [("BE", "2502 Biel/Bienne")]
    assert territory.postal_places_in("Total 3000 CHF") == []


def _canton_from(query: str) -> object:
    skill = SKILLS.get("swiss-working-days")
    return repair.lexicon_matches(skill.spec.lexicon_for(query), query).get("canton", (None,))[0]


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("Jours ouvrables à Genève en mars", "GE"),
        ("Arbeitstage im Kanton Waadt", "VD"),
        ("giorni lavorativi in Ticino", "TI"),
        ("working days in Lucerne", "LU"),
        ("employeur vaudois", "VD"),
        ("Bureau à 1950 Sion", "VS"),
        ("Firma in 8400 Winterthur", "ZH"),
        ("Arbeitstage in Basel-Landschaft", "BL"),
        ("Appenzell Ausserrhoden", "AR"),
        ("Grischun", "GR"),
        ("Bureau à 2900 Porrentruy", "JU"),  # not a listed town: found by its postal code
    ],
)
def test_requests_fix_the_canton(query: str, code: str) -> None:
    assert _canton_from(query) == code


@pytest.mark.parametrize(
    "query",
    [
        "mit dem Zug nach Hause",  # Zug: train
        "de Lausanne à Genève",  # two cantons: left to the model
        "Basel",  # city or half-canton: left to the model
        "1200 francs",
    ],
)
def test_requests_without_one_canton(query: str) -> None:
    assert _canton_from(query) is None


def test_demographics_lexicon_gives_bfs_names_and_no_towns() -> None:
    skill = SKILLS.get("swiss-demographics")

    def region(q: str) -> object:
        return repair.lexicon_matches(skill.spec.lexicon_for(q), q).get("region", (None,))[0]

    assert region("Population du canton de Berne") == "Bern / Berne"
    assert region("Bevölkerung des Kantons Wallis") == "Valais / Wallis"
    assert region("population de Lausanne") is None  # a commune, not its canton


@pytest.mark.parametrize(
    ("skill", "field", "value", "lang", "label"),
    [
        ("swiss-working-days", "canton", "VD", "de", "Waadt"),
        ("swiss-working-days", "canton", "GE", "it", "Ginevra"),
        ("swiss-family-allowances", "canton", "BS", "fr", "Bâle-Ville"),
        ("swiss-demographics", "region", "Valais / Wallis", "de", "Wallis"),
        ("swiss-demographics", "region", "Schweiz", "fr", "Suisse"),  # translations.yaml
    ],
)
def test_forms_show_canton_names_in_the_readers_language(
    skill: str, field: str, value: str, lang: str, label: str
) -> None:
    s = SKILLS.get(skill)
    for form in forms(s):
        f = next((x for x in localize_form(s, form, lang).fields if x.name == field), None)
        if f is not None:
            assert f.choice_labels and f.choice_labels[value] == label
            return
    raise AssertionError(f"no field {field}")


def test_skill_rejects_territory_on_unknown_input(tmp_path: Path) -> None:
    from peritus.skills import load_skill

    d = tmp_path / "demo"
    d.mkdir()
    (d / "SKILL.md").write_text("---\nname: demo\ndescription: Demo.\n---\nBody\n")
    (d / "skill.yaml").write_text(
        "inputs: {type: object, properties: {x: {type: string}}}\nterritory: {canton: canton_code}\n"
    )
    with pytest.raises(Exception, match="territory: field 'canton' is not an input"):
        load_skill(d)


def test_lookup_tool() -> None:
    r = lookup(LookupInput(query="1630", language="fr"))
    assert r.exact and r.places[0].commune == "Bulle" and r.places[0].commune_bfs == 2125
    assert r.places[0].canton_name == "Fribourg"
    assert {p.commune for p in r.places} >= {"Bulle", "Vuadens"}
    former = lookup(LookupInput(query="BFS 4122"))
    assert [(p.kind, p.commune, p.former_commune) for p in former.places] == [
        ("former_commune", "Brugg", "Villnachern")
    ]
    fl = lookup(LookupInput(query="9485")).places[0]
    assert (fl.canton, fl.canton_name, fl.locality) == (None, "Liechtenstein", "Nendeln")
    with pytest.raises(ToolError, match="No Swiss canton"):
        lookup(LookupInput(query="Xyzzyplatz"))
