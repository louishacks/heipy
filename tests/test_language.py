"""The language of a request, read from its short words (the Playground answers in it)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
import yaml

from peritus.normalize import language_of

CASES = yaml.safe_load(
    (Path(__file__).resolve().parent / "data/e2e_cases.yaml").read_text(encoding="utf-8")
)


def test_never_names_the_wrong_language() -> None:
    wrong = [
        (c["lang"], c["query"]) for c in CASES if language_of(c["query"]) not in (None, c["lang"])
    ]
    assert wrong == []


def test_finds_the_language_of_most_requests() -> None:
    found = Counter(c["lang"] for c in CASES if language_of(c["query"]) == c["lang"])
    for lang in ("fr", "de", "it", "en"):
        assert found[lang] >= 28, (lang, found)


@pytest.mark.parametrize("text", ["", "2^10 - 24", "CHF 1'250.50", "la la"])
def test_says_nothing_when_unclear(text: str) -> None:
    assert language_of(text) is None
