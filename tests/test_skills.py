from __future__ import annotations

from pathlib import Path

import pytest

from peritus.errors import SkillError, SkillNotFoundError
from peritus.skills import SkillLevel, SkillRegistry, load_skill, parse_frontmatter

from .conftest import workflow_skill, write_skill


def test_minimal_knowledge_skill(tmp_path: Path) -> None:
    skill = load_skill(write_skill(tmp_path, "swiss-federalism"))
    assert skill.name == "swiss-federalism"
    assert skill.level is SkillLevel.KNOWLEDGE
    assert skill.body == "Instructions for the model."
    assert skill.title == "swiss-federalism"


def test_metadata_values_stay_strings(tmp_path: Path) -> None:
    d = write_skill(
        tmp_path,
        "versioned",
        frontmatter_extra="license: Apache-2.0\nmetadata:\n  version: 1.10\n  title: Versioned\n",
    )
    skill = load_skill(d)
    assert skill.version == "1.10"  # not the float 1.1
    assert skill.title == "Versioned"
    assert skill.license == "Apache-2.0"


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("PDF-Tools", "lowercase"),
        ("-pdf", "start or end"),
        ("pdf--tools", "consecutive"),
        ("pdf_tools", "letters, digits and hyphens"),
        ("x" * 65, "exceeds 64"),
    ],
)
def test_invalid_names(tmp_path: Path, name: str, message: str) -> None:
    d = tmp_path / "dir"
    d.mkdir()
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: d\n---\nbody")
    with pytest.raises(SkillError) as exc:
        load_skill(d)
    assert any(message in e for e in exc.value.errors)


def test_name_must_match_directory(tmp_path: Path) -> None:
    d = tmp_path / "other"
    d.mkdir()
    (d / "SKILL.md").write_text("---\nname: my-skill\ndescription: d\n---\n")
    with pytest.raises(SkillError, match="must match skill name"):
        load_skill(d)


def test_unknown_frontmatter_and_nested_metadata_rejected(tmp_path: Path) -> None:
    d = write_skill(
        tmp_path,
        "bad-meta",
        frontmatter_extra="version: 0.1.0\nmetadata:\n  languages:\n    - en\n",
    )
    with pytest.raises(SkillError) as exc:
        load_skill(d)
    joined = " ".join(exc.value.errors)
    assert "Unexpected frontmatter fields: version" in joined
    assert "strings to strings" in joined


def test_missing_frontmatter(tmp_path: Path) -> None:
    d = tmp_path / "nofm"
    d.mkdir()
    (d / "SKILL.md").write_text("# Just markdown")
    with pytest.raises(SkillError, match="must start with YAML frontmatter"):
        load_skill(d)


def test_description_limits(tmp_path: Path) -> None:
    with pytest.raises(SkillError, match="1024"):
        load_skill(write_skill(tmp_path, "long", description="x" * 1025))


def test_workflow_skill_loads_with_schemas(tmp_path: Path) -> None:
    skill = load_skill(workflow_skill(tmp_path))
    assert skill.level is SkillLevel.WORKFLOW
    assert skill.input_schema and skill.input_schema["required"] == ["a", "b"]
    assert [s.id for s in skill.spec.workflow] == ["total", "double", "check", "explain"]


def test_tool_level(tmp_path: Path) -> None:
    skill = load_skill(write_skill(tmp_path, "tooly", spec={"tools": ["math.add"]}))
    assert skill.level is SkillLevel.TOOL


def test_schema_file_reference(tmp_path: Path) -> None:
    d = write_skill(
        tmp_path,
        "filed",
        spec={"inputs": "schemas/input.json"},
        files={"schemas/input.json": '{"type": "object"}'},
    )
    assert load_skill(d).input_schema == {"type": "object"}


def test_schema_file_must_hold_an_object(tmp_path: Path) -> None:
    d = write_skill(
        tmp_path,
        "boolean",
        spec={"inputs": "schemas/input.json"},
        files={"schemas/input.json": "true"},
    )
    with pytest.raises(SkillError, match="must be a JSON object"):
        load_skill(d)


def test_paths_cannot_escape_skill_dir(tmp_path: Path) -> None:
    (tmp_path / "secret.json").write_text("{}")
    d = write_skill(tmp_path, "escape", spec={"inputs": "../secret.json"})
    with pytest.raises(SkillError, match="escapes the skill directory"):
        load_skill(d)


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"tools": ["math.add"]}, "not listed in `tools`"),
        ({"result": "nope"}, "unknown step 'nope'"),
        ({"extra_key": 1}, "Extra inputs are not permitted"),
        ({"outputs": None}, "none is declared"),
    ],
)
def test_invalid_extension(tmp_path: Path, override: dict, message: str) -> None:
    with pytest.raises(SkillError) as exc:
        load_skill(workflow_skill(tmp_path, **override))
    assert any(message in e for e in exc.value.errors), exc.value.errors


def test_forward_reference_rejected(tmp_path: Path) -> None:
    d = write_skill(
        tmp_path,
        "fwd",
        spec={
            "tools": ["math.add"],
            "workflow": [
                {
                    "id": "first",
                    "tool": "math.add",
                    "input": {"a": "${second.output.value}", "b": 1},
                },
                {"id": "second", "tool": "math.add", "input": {"a": 1, "b": 1}},
            ],
        },
    )
    with pytest.raises(SkillError, match="references 'second' before it runs"):
        load_skill(d)


def test_step_needs_exactly_one_kind(tmp_path: Path) -> None:
    d = write_skill(
        tmp_path,
        "twokinds",
        spec={
            "tools": ["math.add"],
            "workflow": [
                {"id": "x", "tool": "math.add", "validate": {"schema": "outputs", "data": 1}}
            ],
        },
    )
    with pytest.raises(SkillError, match="exactly one of"):
        load_skill(d)


def test_missing_prompt_file(tmp_path: Path) -> None:
    d = write_skill(
        tmp_path,
        "noprompt",
        spec={
            "workflow": [{"id": "say", "llm": {"prompt": "missing.md"}}],
        },
    )
    with pytest.raises(SkillError, match="prompt file not found"):
        load_skill(d)


def test_registry_discovery_collects_errors(tmp_path: Path) -> None:
    write_skill(tmp_path, "good-one")
    bad = tmp_path / "bad-one"
    bad.mkdir()
    (bad / "SKILL.md").write_text("---\nname: wrong\ndescription: d\n---\n")
    (tmp_path / "not-a-skill").mkdir()

    reg = SkillRegistry.discover(tmp_path)
    assert [s.name for s in reg.list()] == ["good-one"]
    assert "bad-one" in reg.errors
    with pytest.raises(SkillError):
        reg.get("bad-one")
    with pytest.raises(SkillNotFoundError):
        reg.get("missing")


def test_registry_on_missing_directory(tmp_path: Path) -> None:
    assert len(SkillRegistry.discover(tmp_path / "nope")) == 0


def test_parse_frontmatter_never_builds_objects() -> None:
    data, _ = parse_frontmatter("---\nname: !!python/object:os.system x\ndescription: d\n---\n")
    assert data["name"] == "x"  # BaseLoader ignores tags: no code is constructed


def test_string_input_must_be_one_reference(tmp_path: Path) -> None:
    ok = write_skill(
        tmp_path,
        "whole",
        spec={
            "tools": ["math.add"],
            "workflow": [{"id": "x", "tool": "math.add", "input": "${inputs}"}],
        },
    )
    assert load_skill(ok).spec.workflow[0].input == "${inputs}"
    bad = write_skill(
        tmp_path,
        "partial",
        spec={
            "tools": ["math.add"],
            "workflow": [{"id": "x", "tool": "math.add", "input": "a ${inputs}"}],
        },
    )
    with pytest.raises(SkillError, match="must be one reference"):
        load_skill(bad)
