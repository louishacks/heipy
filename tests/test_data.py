"""CSV profiling tool and the csv-data-analyzer skill."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.errors import ToolError
from peritus.tools import default_registry
from peritus.tools.data import CsvProfile, ProfileInput, csv_profile
from peritus.tools.tables import AnalyzeInput, TableResult

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "csv-data-analyzer"
DATA = Path(__file__).parent / "data"


def profile(**kwargs) -> CsvProfile:
    return csv_profile(ProfileInput(**kwargs))


def col(p: CsvProfile, name: str):
    return next(c for c in p.columns if c.name == name)


def test_swiss_format() -> None:
    p = profile(text="Ort;Betrag;Satz\nA;1'234.50;1,5\nB;2'000;2,5\nC;...;3,0\n")
    assert (p.delimiter, p.rows) == (";", 3)
    assert (col(p, "Betrag").decimal, col(p, "Satz").decimal) == (".", ",")
    betrag = col(p, "Betrag")
    assert betrag.type == "number" and betrag.missing == 1
    assert betrag.stats["sum"] == 3234.5
    assert col(p, "Satz").stats["mean"] == pytest.approx(7 / 3)
    assert col(p, "Ort").type == "text"


def test_file_profile_with_warnings(monkeypatch) -> None:
    monkeypatch.setenv("PERITUS_DATA_DIR", str(DATA))
    p = profile(path="sales.csv")
    assert p.rows == 5 and p.delimiter == ","
    assert col(p, "date").type == "date"
    assert (col(p, "date").first, col(p, "date").last) == ("2024-01-05", "2024-01-08")
    assert col(p, "amount").missing == 1
    assert col(p, "region").top_values[0] == ("Nord", 2)
    assert "1 duplicate rows." in p.warnings
    assert p.correlations["amount"]["units"] == pytest.approx(0.99, abs=0.01)


@pytest.mark.parametrize(
    ("path", "message"),
    [
        ("../pyproject.toml", "outside the data directory"),
        ("/etc/passwd", "outside the data directory"),
        ("missing.csv", "File not found"),
        ("notes.json", "Only .csv"),
    ],
)
def test_file_access_is_restricted(monkeypatch, path: str, message: str) -> None:
    monkeypatch.setenv("PERITUS_DATA_DIR", str(DATA))
    with pytest.raises(ToolError, match=message):
        profile(path=path)


def test_mixed_column_is_text_and_ragged_rows_are_reported() -> None:
    p = profile(text="a,b\n1,x\n2,y\n3\n")
    assert col(p, "b").type == "text"
    assert any("do not have 2 fields" in w for w in p.warnings)


def test_needs_exactly_one_source() -> None:
    with pytest.raises(ValueError):
        ProfileInput()
    with pytest.raises(ValueError):
        ProfileInput(path="a.csv", text="a\n1\n")


def test_empty_csv() -> None:
    with pytest.raises(ToolError, match="no data rows"):
        profile(text="a,b\n")


@pytest.mark.parametrize("name", ["input.json", "output.json"])
def test_schemas_match_the_tool_models(name: str) -> None:
    model = AnalyzeInput if name == "input.json" else TableResult
    assert json.loads((SKILL / "schemas" / name).read_text()) == model.model_json_schema()


async def test_skill_runs_on_the_example() -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    assert rt.validate_skill("csv-data-analyzer") == []
    inputs = json.loads((SKILL / "examples" / "inline.json").read_text())
    result = await rt.run_skill("csv-data-analyzer", inputs)
    assert result.status == "success", result.error
    assert result.data["rows"] == 4
