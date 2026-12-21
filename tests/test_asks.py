"""Example requests shown on skill pages (`data/asks/asks.yaml`) and the home page chat."""

from __future__ import annotations

from pathlib import Path

import yaml

from heipy import catalog
from heipy.skills import UI_LANGUAGES, SkillRegistry

ROOT = Path(__file__).resolve().parents[1]
CASES = yaml.safe_load((ROOT / "tests/data/e2e_cases.yaml").read_text(encoding="utf-8"))
ASKS = yaml.safe_load(catalog.ASKS_FILE.read_text(encoding="utf-8"))


def test_every_example_is_an_end_to_end_case() -> None:
    """An example is shown as a request that fills the form: it must be one the end-to-end
    tests route and extract for that skill and language."""
    tested = {(c["skill"], c["lang"], c["query"].strip()) for c in CASES}
    shown = {(s, lang, q) for s, by_lang in ASKS.items() for lang, q in by_lang.items()}
    assert shown - tested == set()


def test_examples_name_known_skills_and_languages() -> None:
    names = {s.name for s in SkillRegistry.discover(ROOT / "skills").list()}
    assert set(ASKS) <= names
    assert all(set(by_lang) <= set(UI_LANGUAGES) for by_lang in ASKS.values())


def test_fiduciary_skills_have_an_example_in_every_language() -> None:
    from heipy.landing import CHAT_SUGGESTIONS

    for name in CHAT_SUGGESTIONS:
        assert all(catalog.ask_example(name, lang) for lang in UI_LANGUAGES), name
