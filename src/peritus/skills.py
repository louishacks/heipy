"""Loading and validating skills.

A skill is a directory with a `SKILL.md` that follows the Agent Skills specification
(https://agentskills.io/specification). Peritus adds one optional file, `skill.yaml`,
which declares typed inputs and outputs, permissions, tools and a workflow. Other agents
ignore `skill.yaml`, so every Peritus skill stays a valid Agent Skill.

Levels:
- knowledge: `SKILL.md` only.
- tool: `skill.yaml` declares tools but no workflow.
- workflow: `skill.yaml` declares a workflow.
"""

from __future__ import annotations

import json
import unicodedata
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from peritus import territory
from peritus.errors import SkillError, SkillNotFoundError
from peritus.repair import LexiconEntry
from peritus.territory import FieldKind
from peritus.workflow import Step

SKILL_FILE = "SKILL.md"
EXTENSION_FILE = "skill.yaml"
TRANSLATIONS_FILE = "translations.yaml"  # optional: titles and form labels in fr/de/it/en
UI_LANGUAGES = ("fr", "de", "it", "en")

# Agent Skills specification limits (mirrors the reference validator `skills-ref`).
ALLOWED_FRONTMATTER = {
    "name",
    "description",
    "license",
    "allowed-tools",
    "metadata",
    "compatibility",
}
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_COMPATIBILITY = 500


class SkillLevel(StrEnum):
    KNOWLEDGE = "knowledge"
    TOOL = "tool"
    WORKFLOW = "workflow"


class Permissions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    network: bool = False
    filesystem: bool = False


class RoutingRules(BaseModel):
    """Deterministic limits on automatic routing (`peritus.routing`). Terms are matched as
    whole words, case and accents ignored, with plural endings; a term ending in `*`
    matches any word that starts with it."""

    model_config = ConfigDict(extra="forbid")

    # The skill is offered only when the request contains one of these terms.
    require: list[str] = Field(default_factory=list)
    # The skill is never offered when the request contains one of these terms.
    exclude: list[str] = Field(default_factory=list)
    # Numbers the skill always uses without an input ("12" of a 12-month plan): a request
    # stating them is not asking for something the skill ignores.
    fixed: list[float] = Field(default_factory=list)
    # The skill is not offered when the request holds pasted data (a table or XML): it
    # takes figures written in a sentence, and another skill reads the whole export.
    sentences_only: bool = False


class SkillSpec(BaseModel):
    """Contents of the optional `skill.yaml` extension."""

    model_config = ConfigDict(extra="forbid")

    inputs: dict[str, Any] | str | None = None  # JSON Schema, inline or relative path
    outputs: dict[str, Any] | str | None = None
    languages: list[str] = Field(default_factory=list)
    permissions: Permissions = Field(default_factory=Permissions)
    tools: list[str] = Field(default_factory=list)
    workflow: list[Step] = Field(default_factory=list)
    result: str | None = None  # id of the step whose output becomes RunResult.data
    # Terms of a request that fix an input value (`peritus.repair`), e.g. books -> reduced.
    lexicon: list[LexiconEntry] = Field(default_factory=list)
    # Inputs that name a canton (`peritus.territory`): field -> canton_code | canton_bfs_name.
    # Canton names (and, for codes, main towns and "postal code + locality") in a request
    # set the field; forms show canton names in the reader's language.
    territory: dict[str, FieldKind] = Field(default_factory=dict)
    # Document kinds passed whole to one text input, e.g. {csv: text} (`peritus.documents`).
    documents: dict[Literal["csv", "xlsx", "pdf", "text", "xml"], str] = Field(default_factory=dict)
    routing: RoutingRules = Field(default_factory=RoutingRules)

    def lexicon_for(self, query: str | None = None) -> list[LexiconEntry]:
        """The skill's lexicon plus the canton terms of its `territory` fields (with the
        "postal code + locality" places written in `query`)."""
        out = list(self.lexicon)
        for name, kind in self.territory.items():
            out += territory.lexicon(name, kind, query)
        return out


class FieldText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = None
    description: str | None = None


class SkillTranslation(BaseModel):
    """Display text of a skill in one language (`translations.yaml`). Shown to people; the
    model and results keep the skill's own (English) text. The routing shortlist also
    matches words of the titles, descriptions and operation names."""

    model_config = ConfigDict(extra="forbid")
    title: str | None = None
    description: str | None = None
    operations: dict[str, str] = Field(default_factory=dict)  # operation -> title
    # field name ("amount") or path in a table/group ("sales.amount") -> label, or text
    fields: dict[str, FieldText | str] = Field(default_factory=dict)
    choices: dict[str, str] = Field(default_factory=dict)  # choice value -> label


class Skill(BaseModel):
    """A loaded, validated skill."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    name: str
    description: str
    path: Path
    body: str
    license: str | None = None
    compatibility: str | None = None
    allowed_tools: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
    spec: SkillSpec = Field(default_factory=SkillSpec)
    input_schema: dict[str, Any] | None = None
    output_schema: dict[str, Any] | None = None
    translations: dict[str, SkillTranslation] = Field(default_factory=dict)

    @property
    def level(self) -> SkillLevel:
        if self.spec.workflow:
            return SkillLevel.WORKFLOW
        if self.spec.tools:
            return SkillLevel.TOOL
        return SkillLevel.KNOWLEDGE

    @property
    def title(self) -> str:
        return self.metadata.get("title", self.name)

    @property
    def version(self) -> str | None:
        return self.metadata.get("version")

    def read_file(self, relative: str) -> str:
        """Read a file inside the skill directory. Paths may not escape it."""
        return _resolve_inside(self.path, relative).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- parsing


def parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """Split SKILL.md into frontmatter and body.

    YAML is read with BaseLoader, which keeps every scalar as a string (as the reference
    validator does) and never constructs Python objects.
    """
    if not content.startswith("---"):
        raise SkillError("SKILL.md must start with YAML frontmatter (---)")
    parts = content.split("---", 2)
    if len(parts) < 3:
        raise SkillError("SKILL.md frontmatter is not closed with ---")
    try:
        data = yaml.load(parts[1], Loader=yaml.BaseLoader)  # noqa: S506 - BaseLoader is safe
    except yaml.YAMLError as exc:
        raise SkillError(f"Invalid YAML in SKILL.md frontmatter: {exc}") from exc
    if not isinstance(data, dict):
        raise SkillError("SKILL.md frontmatter must be a YAML mapping")
    return data, parts[2].strip()


def validate_frontmatter(data: dict[str, Any], skill_dir: Path | None) -> list[str]:
    """Return a list of Agent Skills spec violations (empty when valid)."""
    errors: list[str] = []
    extra = set(data) - ALLOWED_FRONTMATTER
    if extra:
        errors.append(
            f"Unexpected frontmatter fields: {', '.join(sorted(extra))}. "
            "Put Peritus-specific settings in skill.yaml or under `metadata`."
        )

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("Field 'name' must be a non-empty string")
    else:
        name = unicodedata.normalize("NFKC", name.strip())
        if len(name) > MAX_NAME:
            errors.append(f"Skill name '{name}' exceeds {MAX_NAME} characters")
        if name != name.lower():
            errors.append(f"Skill name '{name}' must be lowercase")
        if name.startswith("-") or name.endswith("-"):
            errors.append("Skill name cannot start or end with a hyphen")
        if "--" in name:
            errors.append("Skill name cannot contain consecutive hyphens")
        if not all(c.isalnum() or c == "-" for c in name):
            errors.append(f"Skill name '{name}' may only contain letters, digits and hyphens")
        if skill_dir is not None and unicodedata.normalize("NFKC", skill_dir.name) != name:
            errors.append(f"Directory name '{skill_dir.name}' must match skill name '{name}'")

    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        errors.append("Field 'description' must be a non-empty string")
    elif len(description) > MAX_DESCRIPTION:
        errors.append(f"Description exceeds {MAX_DESCRIPTION} characters")

    if "compatibility" in data:
        compat = data["compatibility"]
        if not isinstance(compat, str):
            errors.append("Field 'compatibility' must be a string")
        elif not 1 <= len(compat) <= MAX_COMPATIBILITY:
            errors.append(f"Compatibility must be 1-{MAX_COMPATIBILITY} characters")

    for key in ("license", "allowed-tools"):
        if key in data and not isinstance(data[key], str):
            errors.append(f"Field '{key}' must be a string")

    if "metadata" in data:
        meta = data["metadata"]
        if not isinstance(meta, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in meta.items()
        ):
            errors.append("Field 'metadata' must map strings to strings (no lists or nesting)")
    return errors


def _resolve_inside(root: Path, relative: str) -> Path:
    root = root.resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise SkillError(f"Path '{relative}' escapes the skill directory")
    return target


def _load_schema(
    skill_dir: Path, ref: dict[str, Any] | str | None, label: str
) -> dict[str, Any] | None:
    if ref is None:
        return None
    if isinstance(ref, str):
        path = _resolve_inside(skill_dir, ref)
        if not path.is_file():
            raise SkillError(f"{label} schema file not found: {ref}")
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SkillError(f"{label} schema is not valid JSON: {exc}") from exc
        if not isinstance(loaded, dict):
            raise SkillError(f"{label} schema must be a JSON object")
        ref = loaded
    try:
        Draft202012Validator.check_schema(ref)
    except SchemaError as exc:
        raise SkillError(f"{label} schema is not a valid JSON Schema: {exc.message}") from exc
    return ref


def _check_workflow(spec: SkillSpec) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for step in spec.workflow:
        if step.id in seen:
            errors.append(f"Duplicate step id '{step.id}'")
        if step.id == "inputs":
            errors.append("Step id 'inputs' is reserved")
        seen.add(step.id)
        if step.tool and step.tool not in spec.tools:
            errors.append(f"Step '{step.id}' uses tool '{step.tool}' not listed in `tools`")
        for ref in step.references():
            if ref != "inputs" and ref not in seen - {step.id}:
                errors.append(f"Step '{step.id}' references '{ref}' before it runs")
        if step.validate_ and step.validate_.schema_ref == "outputs" and spec.outputs is None:
            errors.append(f"Step '{step.id}' validates against `outputs` but none is declared")
    if spec.result and spec.result not in seen:
        errors.append(f"`result` names unknown step '{spec.result}'")
    return errors


def _property_names(schema: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(schema, dict):
        names |= set((schema.get("properties") or {}).keys())
        for value in schema.values():
            names |= _property_names(value)
    elif isinstance(schema, list):
        for value in schema:
            names |= _property_names(value)
    return names


def load_skill(skill_dir: Path) -> Skill:
    """Load and validate one skill directory. Raises SkillError listing every problem."""
    skill_dir = Path(skill_dir)
    skill_md = skill_dir / SKILL_FILE
    if not skill_md.is_file():
        raise SkillError(f"{SKILL_FILE} not found in {skill_dir}")

    frontmatter, body = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    errors = validate_frontmatter(frontmatter, skill_dir)

    spec = SkillSpec()
    ext = skill_dir / EXTENSION_FILE
    if ext.is_file():
        try:
            raw = yaml.safe_load(ext.read_text(encoding="utf-8")) or {}
            spec = SkillSpec.model_validate(raw)
        except yaml.YAMLError as exc:
            errors.append(f"Invalid YAML in {EXTENSION_FILE}: {exc}")
        except ValidationError as exc:
            errors.extend(
                f"{EXTENSION_FILE}: {'.'.join(map(str, e['loc']))}: {e['msg']}"
                for e in exc.errors()
            )
        else:
            errors.extend(_check_workflow(spec))

    translations: dict[str, SkillTranslation] = {}
    tr_file = skill_dir / TRANSLATIONS_FILE
    if tr_file.is_file():
        try:
            raw_tr = yaml.safe_load(tr_file.read_text(encoding="utf-8")) or {}
            if not isinstance(raw_tr, dict):
                raise ValueError("expected a mapping of languages")
            for lang, text in raw_tr.items():
                if lang not in UI_LANGUAGES:
                    raise ValueError(f"unknown language '{lang}' (use {', '.join(UI_LANGUAGES)})")
                translations[lang] = SkillTranslation.model_validate(text or {})
        except (yaml.YAMLError, ValueError, ValidationError) as exc:
            errors.append(f"Invalid {TRANSLATIONS_FILE}: {exc}")

    input_schema = output_schema = None
    try:
        input_schema = _load_schema(skill_dir, spec.inputs, "inputs")
        output_schema = _load_schema(skill_dir, spec.outputs, "outputs")
    except SkillError as exc:
        errors.append(str(exc))

    if spec.lexicon:
        fields = _property_names(input_schema)
        for entry in spec.lexicon:
            if entry.field not in fields:
                errors.append(f"lexicon: field '{entry.field}' is not an input")
    for field in spec.territory:
        if field not in _property_names(input_schema):
            errors.append(f"territory: field '{field}' is not an input")
    for kind, field in spec.documents.items():
        if field not in _property_names(input_schema):
            errors.append(f"documents: {kind} -> field '{field}' is not an input")

    for step in spec.workflow:
        if step.llm:
            try:
                if not _resolve_inside(skill_dir, step.llm.prompt).is_file():
                    errors.append(f"Step '{step.id}': prompt file not found: {step.llm.prompt}")
            except SkillError as exc:
                errors.append(f"Step '{step.id}': {exc}")

    if errors:
        raise SkillError(f"Invalid skill '{skill_dir.name}'", errors)

    return Skill(
        name=frontmatter["name"].strip(),
        description=frontmatter["description"].strip(),
        path=skill_dir.resolve(),
        body=body,
        license=frontmatter.get("license"),
        compatibility=frontmatter.get("compatibility"),
        allowed_tools=frontmatter.get("allowed-tools"),
        metadata=frontmatter.get("metadata") or {},
        spec=spec,
        input_schema=input_schema,
        output_schema=output_schema,
        translations=translations,
    )


# --------------------------------------------------------------------------- registry


class SkillRegistry:
    """Skills found in a local directory. No remote registry, by design."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._skills: dict[str, Skill] = {}
        self.errors: dict[str, list[str]] = {}
        self._build_root: Path | None = None  # where community skills are built

    @classmethod
    def discover(cls, root: Path) -> SkillRegistry:
        registry = cls(root)
        registry.reload()
        return registry

    def reload(self) -> None:
        self._skills.clear()
        self.errors.clear()
        if not self.root.is_dir():
            return
        for child in sorted(self.root.iterdir()):
            if not (child / SKILL_FILE).is_file():
                continue
            try:
                skill = load_skill(child)
            except SkillError as exc:
                self.errors[child.name] = exc.errors
            else:
                self._skills[skill.name] = skill
        self._load_community()

    def _load_community(self) -> None:
        """Community skills: one data file each in `<root>/community/*.yaml`, built into
        Agent Skill directories outside the repository (`peritus.community`)."""
        from peritus import community

        folder = self.root / community.COMMUNITY_DIR
        if not folder.is_dir():
            return
        for path in sorted(folder.glob("*.yaml")):
            key = f"{community.COMMUNITY_DIR}/{path.name}"
            if path.is_symlink():
                self.errors[key] = ["symbolic links are not allowed"]
                continue
            if self._build_root is None:
                self._build_root = community.build_root()
            try:
                skill = community.compile_file(path, self._build_root)
            except SkillError as exc:
                self.errors[key] = exc.errors or [str(exc)]
                continue
            if skill.name in self._skills:
                self.errors[key] = [f"a skill named '{skill.name}' already exists"]
                continue
            self._skills[skill.name] = skill

    def add(self, skill: Skill) -> None:
        """Register an already-loaded skill (used to validate a directory outside root)."""
        self._skills[skill.name] = skill

    def get(self, name: str) -> Skill:
        try:
            return self._skills[name]
        except KeyError:
            if name in self.errors:
                raise SkillError(f"Skill '{name}' is invalid", self.errors[name]) from None
            raise SkillNotFoundError(f"No skill named '{name}' in {self.root}") from None

    def list(self) -> list[Skill]:
        return list(self._skills.values())

    def __contains__(self, name: str) -> bool:
        return name in self._skills

    def __len__(self) -> int:
        return len(self._skills)
