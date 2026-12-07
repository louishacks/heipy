"""Swiss codes (CC, CO, CP) from the pinned Fedlex snapshot: lookup, citations, and the
number check of generated text. Expected texts are those of the Fedlex XML downloaded on
2026-12-07."""

from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry, ValueKind, law
from peritus.errors import ToolError
from peritus.grounding import unsupported_numbers
from peritus.tools import default_registry
from peritus.tools.law import ArticleInput, ArticleOutput, get_article

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "src" / "peritus" / "data" / "law"
SKILL = ROOT / "skills" / "swiss-law-lookup"


def _extractor():
    spec = importlib.util.spec_from_file_location(
        "fedlex_extract", ROOT / "scripts" / "fedlex_extract.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


# --------------------------------------------------------------------------- snapshot


@pytest.mark.parametrize(
    ("code", "count", "consolidation"),
    [("CC", 1160, "2026-07-01"), ("CO", 1644, "2026-10-01"), ("CP", 514, "2026-11-01")],
)
def test_snapshots_have_the_same_articles_in_three_languages(
    code: str, count: int, consolidation: str
) -> None:
    numbers = [law.article_numbers(code, lang) for lang in ("fr", "de", "it")]
    assert len(numbers[0]) == count
    assert numbers[0] == numbers[1] == numbers[2]
    for lang in ("fr", "de", "it"):
        info = law.snapshot_info(code, lang)
        assert info is not None
        assert info["consolidation"] == consolidation
        assert info["language"] == lang
        assert len(info["sha256"]) == 64
        assert info["download_url"].startswith("https://fedlex.data.admin.ch/filestore/")


def test_snapshot_files_are_reproducible_bytes() -> None:
    # gzip without a timestamp: re-running the extractor on the same XML gives the same files
    for path in DATA.glob("*.json.gz"):
        assert path.read_bytes()[4:8] == b"\x00\x00\x00\x00"
        json.loads(gzip.decompress(path.read_bytes()))


def test_article_text_word_for_word() -> None:
    a = law.article("CO", "335c")
    assert a.title == "Après le temps d’essai"
    assert a.paragraphs[0]["num"] == "1"
    assert a.paragraphs[0]["text"].startswith(
        "Le contrat peut être résilié pour la fin d’un mois moyennant un délai de congé "
        "d’un mois pendant la première année de service"
    )
    assert "Introduit par" not in a.text  # footnotes are dropped
    assert a.url == "https://www.fedlex.admin.ch/eli/cc/27/317_321_377/fr#art_335_c"


def test_article_numbers_with_letters_and_latin_suffixes() -> None:
    assert law.article("StGB", "260 bis", "de").title == "Strafbare Vorbereitungshandlungen"
    assert law.article("CO", "329gbis").text.startswith("1 En cas de décès de la mère")
    assert law.article("ZGB", "Art. 8", "de").text.startswith("Wo das Gesetz es nicht anders")
    assert law.article("CC", "1", "it").language == "it"


def test_lists_inside_an_article_keep_their_items_apart() -> None:
    text = law.article("CP", "97").text
    assert "à vie; b. par quinze ans" in text


def test_repealed_articles_are_marked() -> None:
    assert law.article("CO", "274a").repealed  # art. 274-274g, moved to the CPC in 2011
    assert law.article("CC", "140").repealed  # range art. 135-149
    assert not law.article("CO", "41").repealed


def test_unknown_article_or_code_is_an_error() -> None:
    with pytest.raises(ToolError, match="has no article 1500"):
        law.article("CO", "1500")
    with pytest.raises(ToolError, match="Unknown code"):
        law.article("LTVA", "25")
    with pytest.raises(ToolError, match="not an article number"):
        law.article("CO", "drei")


# --------------------------------------------------------------------------- citations


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Selon l'art. 335c CO, le délai", [("CO", "335c")]),
        ("Art. 8 ZGB und Art. 97 Abs. 1 lit. a StGB", [("CC", "8"), ("CP", "97")]),
        ("art. 260bis CP et art. 268a bis CC", [("CP", "260bis"), ("CC", "268abis")]),
        ("vgl. Artikel 41 OR", [("CO", "41")]),
        ("art. 336c al. 1 let. b CO", [("CO", "336c")]),
        ("this or that, art. 5 or 6", []),
        ("art. 25 LTVA", []),
    ],
)
def test_citations(text: str, expected: list[tuple[str, str]]) -> None:
    assert [(c.code, c.article) for c in law.citations(text)] == expected


def test_unknown_and_repealed_citations() -> None:
    text = "art. 1500 CO, art. 274a CO, art. 1 CO, art. 25 LTVA"
    assert law.unknown_citations(text) == ["art. 1500 CO", "art. 274a CO"]


def test_number_check_accepts_real_citations_and_refuses_invented_ones() -> None:
    data = {"rent": 1200}
    ok = "Selon l'art. 269d CO et l'art. 335c al. 2 CO, le loyer est de CHF 1200."
    assert unsupported_numbers(ok, data) == []
    bad = "Le loyer est de CHF 1200 (art. 1500 CO)."
    assert unsupported_numbers(bad, data) == ["art. 1500 CO"]
    # other laws are not in the snapshot: their numbers are still figures to justify
    assert unsupported_numbers("art. 25 LTVA", data) == ["25"]


# --------------------------------------------------------------------------- tool and skill


def test_tool_output_and_source() -> None:
    out = get_article(ArticleInput(code="CO", article="335c", language="de"))
    assert out.citation == "Art. 335c OR"
    assert out.code_title == "Obligationenrecht"
    assert out.sources[0].dataset_id == "SR 220"
    assert out.sources[0].licence.startswith("Official text")
    assert str(out.consolidation) == "2026-10-01"


@pytest.mark.parametrize(
    ("name", "model"), [("input.json", ArticleInput), ("output.json", ArticleOutput)]
)
def test_schemas_match_the_tool_models(name: str, model: type) -> None:
    on_disk = json.loads((SKILL / "schemas" / name).read_text())
    assert on_disk == model.model_json_schema()


@pytest.mark.parametrize("example", sorted((SKILL / "examples").glob("*.json")))
async def test_skill_runs_without_a_model(example: Path) -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    result = await rt.run_skill("swiss-law-lookup", json.loads(example.read_text()))
    assert result.status == "success"
    assert result.outputs["article"].kind == ValueKind.RETRIEVED
    assert result.data["url"].startswith("https://www.fedlex.admin.ch/eli/cc/")
    assert result.sources[0].institution


# --------------------------------------------------------------------------- extractor


@pytest.mark.parametrize(
    ("eid", "numbers"),
    [
        ("art_335_c", ["335c"]),
        ("art_50_51", ["50", "51"]),
        ("art_226_a_226_d", ["226a", "226b", "226c", "226d"]),
        ("art_268_a_bis", ["268abis"]),
        ("art_275_bis_275_ter", ["275bis", "275ter"]),
        ("art_274_274_g", ["274", "274a", "274b", "274c", "274d", "274e", "274f", "274g"]),
        ("disp_u1/art_1", ["1"]),
    ],
)
def test_extractor_reads_article_ids(eid: str, numbers: list[str]) -> None:
    assert _extractor().numbers_of(eid) == numbers
