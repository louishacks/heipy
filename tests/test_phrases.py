"""Sentences written by Python, in French, German and Italian (peritus.phrases)."""

from __future__ import annotations

from pathlib import Path

import pytest

from peritus import phrases


def test_catalogue_has_every_language_with_the_same_slots() -> None:
    items = phrases.load()
    assert len(items) > 300
    ens = [p.en for p in items]
    assert len(ens) == len(set(ens)), "a sentence is in the catalogue twice"
    for p in items:
        assert all(p.texts[lang].strip() for lang in phrases.LANGS), p.en


def test_a_template_with_other_slots_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "p.yaml"
    path.write_text('- {en: "{a} days", fr: "{b} jours", de: "{a} Tage", it: "{a} giorni"}\n')
    with pytest.raises(ValueError, match="fr of"):
        phrases.load(path)


@pytest.mark.parametrize(
    ("text", "lang", "expected"),
    [
        ("Late interest CHF 62.33 for 91 days", "fr", "Intérêt moratoire CHF 62.33 pour 91 jours"),
        (
            "Audit: limited, opting out possible",
            "de",
            "Revision: eingeschränkt, Opting-out möglich",
        ),
        # a :t slot holding a list is translated item by item
        (
            "2 of 4 forms possible: sole_proprietorship, gmbh",
            "it",
            "2 forme possibili su 4: ditta individuale, Sagl",
        ),
        # full dates are written as in Switzerland, other values as the tool wrote them
        ("2024-01-01 onwards", "de", "ab 01.01.2024"),
        ("2022-Q1 to 2025-Q4", "fr", "2022-Q1 au 2025-Q4"),
        # sentences joined by "; " are translated one by one
        (
            "commune Köniz (BFS 355, BE); commune Bulle (BFS 2125, FR)",
            "de",
            "Gemeinde Köniz (BFS 355, BE); Gemeinde Bulle (BFS 2125, FR)",
        ),
    ],
)
def test_translate(text: str, lang: str, expected: str) -> None:
    assert phrases.translate(text, lang) == expected


def test_the_most_specific_template_wins() -> None:
    # "{a} days" also matches the whole sentence; the template with more fixed text wins
    assert phrases.translate("Last day: 31.03.2027", "it") == "Ultimo giorno: 31.03.2027"
    assert phrases.translate("15 days", "it") == "15 giorni"


def test_unknown_text_and_english_stay_untouched() -> None:
    assert phrases.translate("Something no tool writes.", "fr") is None
    assert phrases.translate("Late interest CHF 1.00 for 1 days", "en") is None
    assert phrases.translate("Late interest CHF 1.00 for 1 days", None) is None


def test_for_result_maps_the_sentences_of_data_and_sources() -> None:
    result = {
        "data": {"display": "CHF 465.00 a month", "rows": [{"kind": "child"}], "n": 3},
        "sources": [{"institution": "Federal Council", "url": "https://example.org"}],
    }
    assert phrases.for_result(result, "fr") == {
        "CHF 465.00 a month": "CHF 465.00 par mois",
        "child": "enfant",
        "Federal Council": "Conseil fédéral",
    }
    assert set(phrases.by_language(result)) == {"fr", "de", "it"}
    assert phrases.for_result(result, "en") == {}
