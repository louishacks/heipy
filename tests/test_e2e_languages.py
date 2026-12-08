"""Every skill, end to end, in French, German, Italian and English (offline).

Cases are in `tests/data/e2e_cases.yaml`. The model is scripted (selection, extraction,
explanation); everything else is the real path: routing repairs and grounding, the
workflow with its tools and checks, Swiss data replayed from `recordings/`, and the number
check of the explanation.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from peritus import Runtime, SkillRegistry, phrases
from peritus.models import MockAdapter
from peritus.models.base import ModelRequest
from peritus.routing import EXTRACT_SYSTEM, SELECT_SYSTEM, shortlist
from peritus.tools import default_registry

ROOT = Path(__file__).resolve().parents[1]
CASES = yaml.safe_load((ROOT / "tests/data/e2e_cases.yaml").read_text(encoding="utf-8"))
LANGUAGES = ("fr", "de", "it", "en")


# Retrieved or proper names: they stay as the institution writes them.
KEPT = (
    re.compile(r"Ständige und nichtständige Wohnbevölkerung.*"),
    re.compile(r"Landesindex – .*"),
    re.compile(r"Caisse cantonale neuchâteloise de compensation"),
    re.compile(r"MIT"),
)
_WORDS = re.compile(r"[a-z]{3,}")


def _needs_text(s: str) -> bool:
    return bool(_WORDS.search(s.replace("CHF", ""))) and not any(k.fullmatch(s) for k in KEPT)


def untranslated(result: dict[str, Any]) -> list[str]:
    """Sentences people read in a dumped result (assumptions, caveats, the display line,
    sources) that have no template in one of the languages."""
    data = result.get("data") if isinstance(result.get("data"), dict) else {}
    texts = [*(data.get("assumptions") or []), *(data.get("caveats") or [])]
    if isinstance(data.get("display"), str):
        texts.append(data["display"])
    for s in result.get("sources") or []:
        texts += [s.get(k) for k in ("title", "institution", "period", "units", "licence")]
    return sorted(
        {
            f"{lang}: {t}"
            for t in texts
            if isinstance(t, str) and _needs_text(t)
            for lang in phrases.LANGS
            if phrases.translate(t, lang) is None
        }
    )


@pytest.fixture(autouse=True)
def _replay(monkeypatch: pytest.MonkeyPatch) -> None:
    """Swiss data from the recordings, never live."""
    monkeypatch.setenv("PERITUS_MCP_MODE", "replay")
    monkeypatch.setenv("PERITUS_RECORDINGS_DIR", str(ROOT / "recordings"))


def _model(case: dict[str, Any]) -> MockAdapter:
    def reply(request: ModelRequest) -> str:
        system = request.messages[0].content
        if system.startswith(SELECT_SYSTEM[:40]):
            return json.dumps({"skill": case["skill"], "confidence": "high", "reason": "test"})
        if system.startswith(EXTRACT_SYSTEM[:40]):
            return json.dumps(case["extract"], ensure_ascii=False)
        return case["answer"]

    return MockAdapter(reply)


def _get(value: Any, path: str) -> Any:
    for part in path.split("."):
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def _id(case: dict[str, Any]) -> str:
    return f"{case['skill']}-{case['lang']}"


def test_every_skill_has_a_case_in_each_of_its_languages() -> None:
    covered = {(c["skill"], c["lang"]) for c in CASES}
    missing = sorted(
        f"{s.name}/{lang}"
        for s in SkillRegistry.discover(ROOT / "skills").list()
        for lang in (s.spec.languages or ["en"])
        if (s.name, lang) not in covered
    )
    assert not missing, f"no end-to-end case in tests/data/e2e_cases.yaml for: {missing}"
    assert {c["lang"] for c in CASES} <= set(LANGUAGES)


@pytest.mark.parametrize("case", CASES, ids=_id)
def test_word_shortlist_keeps_the_skill_in_every_language(case: dict[str, Any]) -> None:
    """The router offers the model at most 12 skills, chosen by shared words. Kept to 8
    here so that the library can grow: a request in German or Italian must still find
    its skill (`keywords` in SKILL.md metadata hold words in the other languages)."""
    skills = SkillRegistry.discover(ROOT / "skills").list()
    assert case["skill"] in [s.name for s in shortlist(case["query"], skills, 8)]


@pytest.mark.parametrize("case", CASES, ids=_id)
async def test_end_to_end(case: dict[str, Any]) -> None:
    model = _model(case)
    runtime = Runtime(
        SkillRegistry.discover(ROOT / "skills"), default_registry(), model, retry_delay_s=0
    )
    result = await runtime.run(case["query"])

    assert result.status == "success", (result.status, result.error, result.answer)
    assert result.route["skill"] == case["skill"]
    extractions = [r for r in model.requests if r.messages[0].content.startswith(EXTRACT_SYSTEM)]
    assert len(extractions) == 1, "the request needed a second extraction"
    for key, value in (case.get("inputs") or {}).items():
        assert str(result.route["inputs"].get(key)) == str(value), key
    for path, expected in case["expect"].items():
        got = _get(result.data, path)
        if isinstance(expected, int | float) and not isinstance(expected, bool):
            assert got == pytest.approx(expected, rel=1e-9, abs=1e-9), path
        else:
            assert got == expected, path

    # the explanation passed the number check at the first attempt, placeholders filled
    assert result.answer and "{" not in result.answer, result.answer
    explain = next(s for s in result.trace.steps if s.id == "explain")
    assert explain.status == "success" and not explain.rejected, explain

    # the sentences the tools write in English have a template in French, German and Italian
    assert not untranslated(result.model_dump(mode="json")), "add them to data/phrases"


def test_untranslated_finds_a_new_sentence() -> None:
    result = {"data": {"assumptions": ["A brand new assumption."]}, "sources": []}
    assert untranslated(result) == [
        f"{lang}: A brand new assumption." for lang in ("de", "fr", "it")
    ]
