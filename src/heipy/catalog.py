"""The skill library: one card per skill and the forms generated from its input schema.

Everything here is deterministic. A form is read from the JSON Schema a skill already
declares (`inputs` in `skill.yaml`); a skill whose schema has one branch per `operation`
(`oneOf` + `discriminator`) gets one form per operation. Each form carries a
self-contained JSON Schema (no `$ref`) and a flat list of fields that a client can render
without understanding JSON Schema.

Ratios (`"unit": "ratio"`, 0.081 = 8.1 %) are shown as percentages: `to_display` and
`from_display` convert between the stored value and what a person types, exactly
(decimal arithmetic, no float drift: 8.1 -> 0.081).
"""

from __future__ import annotations

import copy
import re
from decimal import Decimal, InvalidOperation
from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml
from jsonschema import Draft202012Validator
from pydantic import BaseModel, Field

from heipy import community, territory
from heipy.skills import FieldText, Skill, SkillLevel

FieldType = Literal[
    "number",
    "integer",
    "string",
    "boolean",
    "date",
    "choice",
    "number_list",
    "text_list",
    "table",
    "group",
    "map",
]
OPERATION = "operation"
ASKS_FILE = Path(__file__).parent / "data" / "asks" / "asks.yaml"
_WORD = re.compile(r"[a-zà-ÿ0-9]+", re.I)


class FormField(BaseModel):
    name: str
    label: str
    type: FieldType
    required: bool = False
    nullable: bool = False
    description: str | None = None
    default: Any = None
    choices: list[Any] | None = None
    choice_labels: dict[str, str] | None = None  # translated label of each choice value
    unit: str | None = None  # declared unit of the stored value, e.g. "ratio"
    display: Literal["percent"] | None = None  # how a person reads and types it
    minimum: float | None = None
    maximum: float | None = None
    exclusive_minimum: float | None = None
    exclusive_maximum: float | None = None
    min_items: int | None = None
    max_items: int | None = None
    max_length: int | None = None
    fields: list[FormField] | None = None  # "table": its columns; "group": its sub-fields
    documents: list[str] | None = None  # file kinds read whole into this field (skill.yaml)


class Form(BaseModel):
    skill: str
    operation: str | None = None  # value of the `operation` field, when the skill has several
    title: str
    description: str | None = None
    fields: list[FormField]
    json_schema: dict[str, Any] = Field(alias="schema", serialization_alias="schema")

    model_config = {"populate_by_name": True}


class SkillCard(BaseModel):
    name: str
    title: str
    description: str
    category: str | None = None
    version: str | None = None
    level: SkillLevel
    languages: list[str] = Field(default_factory=list)
    operations: list[str] = Field(default_factory=list)
    network: bool = False  # retrieves data from an outside service
    has_form: bool = False
    trust: str = community.DEFAULT_TRUST  # community, verified or official
    owner: str | None = None  # GitHub account of a community skill's maintainer
    review_by: str | None = None  # date by which its rules must be checked again
    due_for_review: bool = False


class FieldError(BaseModel):
    path: str  # "amount", "sales/0/amount", or "" for the whole form
    message: str
    validator: str | None = None  # the JSON Schema keyword that failed ("required", "minimum")


# --------------------------------------------------------------------------- schemas


def _inline(node: Any, defs: dict[str, Any], seen: tuple[str, ...] = ()) -> Any:
    """Replace local `$ref`s by their definitions (cycles are refused)."""
    if isinstance(node, list):
        return [_inline(x, defs, seen) for x in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        name = ref.removeprefix("#/$defs/")
        if name in seen:
            raise ValueError(f"Recursive schema reference '{name}' cannot become a form")
        if name not in defs:
            raise ValueError(f"Unknown schema reference '{ref}'")
        merged = {**copy.deepcopy(defs[name]), **{k: v for k, v in node.items() if k != "$ref"}}
        return _inline(merged, defs, (*seen, name))
    return {k: _inline(v, defs, seen) for k, v in node.items() if k != "$defs"}


def _branches(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """The object schemas a value may match: one per operation, or the schema itself."""
    defs = schema.get("$defs", {})
    root = _inline(schema, defs)
    options = root.get("oneOf") or root.get("anyOf")
    if isinstance(options, list) and options and all(isinstance(o, dict) for o in options):
        return options
    return [root]


def _operation_of(branch: dict[str, Any]) -> str | None:
    prop = branch.get("properties", {}).get(OPERATION)
    if isinstance(prop, dict):
        if "const" in prop:
            return str(prop["const"])
        enum = prop.get("enum")
        if isinstance(enum, list) and len(enum) == 1:
            return str(enum[0])
    return None


def _label(name: str, prop: dict[str, Any]) -> str:
    title = prop.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    return name.replace("_", " ").capitalize()


def _unwrap_nullable(prop: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """`anyOf: [X, {type: null}]` -> (X with the outer keys, True)."""
    options = prop.get("anyOf")
    if not isinstance(options, list):
        types = prop.get("type")
        if isinstance(types, list) and "null" in types:
            rest = [t for t in types if t != "null"]
            return {**prop, "type": rest[0] if len(rest) == 1 else rest}, True
        return prop, False
    rest = [o for o in options if not (isinstance(o, dict) and o.get("type") == "null")]
    outer = {k: v for k, v in prop.items() if k != "anyOf"}
    if len(rest) == 1 and len(rest) < len(options):
        return {**rest[0], **outer}, True
    if len(rest) > 1 and all(isinstance(o, dict) and "type" in o for o in rest):
        # A value of several types (number or text): the form shows the first one; the
        # schema still accepts all of them.
        return {**rest[0], **outer}, len(rest) < len(options)
    return prop, False


def _field(name: str, prop: dict[str, Any], required: bool) -> FormField:
    inner, nullable = _unwrap_nullable(prop)
    kind = inner.get("type")
    sub = None
    if "enum" in inner:
        ftype: FieldType = "choice"
    elif kind == "string" and inner.get("format") == "date":
        ftype = "date"
    elif kind in ("number", "integer", "string", "boolean"):
        ftype = kind
    elif kind == "array":
        items = inner.get("items") or {}
        if items.get("type") in ("number", "integer"):
            ftype = "number_list"
        elif items.get("type") == "object" or "properties" in items:
            ftype = "table"
            sub = _fields_of(items)
        elif items.get("type") == "string":
            ftype = "text_list"  # one line per item, e.g. the lines of an address
        else:
            raise ValueError(f"Field '{name}': unsupported list items {items}")
    elif kind == "object" and inner.get("properties"):
        ftype, sub = "group", _fields_of(inner)
    elif kind == "object":
        ftype = "map"
    else:
        raise ValueError(f"Field '{name}': unsupported schema {inner}")
    unit = inner.get("unit") if isinstance(inner.get("unit"), str) else None
    return FormField(
        name=name,
        label=_label(name, inner),
        type=ftype,
        required=required,
        nullable=nullable,
        description=inner.get("description"),
        default=inner.get("default"),
        choices=list(inner["enum"]) if "enum" in inner else None,
        unit=unit,
        display="percent" if unit == "ratio" else None,
        minimum=inner.get("minimum"),
        maximum=inner.get("maximum"),
        exclusive_minimum=inner.get("exclusiveMinimum"),
        exclusive_maximum=inner.get("exclusiveMaximum"),
        min_items=inner.get("minItems"),
        max_items=inner.get("maxItems"),
        max_length=inner.get("maxLength"),
        fields=sub,
    )


def _fields_of(obj: dict[str, Any]) -> list[FormField]:
    req = set(obj.get("required", []))
    return [_field(n, p, n in req) for n, p in (obj.get("properties") or {}).items()]


def forms(skill: Skill) -> list[Form]:
    """One form per operation of the skill's input schema (none if it has no schema)."""
    schema = skill.input_schema
    if schema is None:
        return []
    out = []
    for branch in _branches(schema):
        operation = _operation_of(branch)
        required = set(branch.get("required", []))
        fields = [
            _field(name, prop, name in required)
            for name, prop in (branch.get("properties") or {}).items()
            if name != OPERATION or operation is None
        ]
        for f in fields:
            kinds: list[str] = [
                kind for kind, target in skill.spec.documents.items() if target == f.name
            ]
            if "csv" in kinds:  # an Excel sheet or the tables of a PDF arrive as CSV
                kinds += ["xlsx", "pdf"]
            f.documents = kinds or None
        own = {k: v for k, v in branch.items() if k not in ("title", "description")}
        own["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        out.append(
            Form(
                skill=skill.name,
                operation=operation,
                title=_label(operation or skill.name, {}) if operation else skill.title,
                description=branch.get("description") or schema.get("description"),
                fields=fields,
                schema=own,
            )
        )
    return out


def form_from_schema(name: str, title: str, schema: dict[str, Any]) -> Form:
    """A form for a JSON Schema that belongs to no skill (letter templates)."""
    branch = _branches(schema)[0]
    own = {k: v for k, v in branch.items() if k not in ("title", "description")}
    own["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return Form(
        skill=name,
        title=title,
        description=branch.get("description"),
        fields=_fields_of(branch),
        schema=own,
    )


def form(skill: Skill, operation: str | None = None) -> Form:
    """The form of one operation (or the only form of a skill without operations)."""
    available = forms(skill)
    if not available:
        raise KeyError(f"Skill '{skill.name}' has no input form")
    if operation is None and len(available) == 1:
        return available[0]
    for f in available:
        if f.operation == operation:
            return f
    names = ", ".join(str(f.operation) for f in available)
    raise KeyError(f"Skill '{skill.name}' has no operation '{operation}' (available: {names})")


def card(skill: Skill) -> SkillCard:
    available = forms(skill)
    return SkillCard(
        name=skill.name,
        title=skill.title,
        description=skill.description,
        category=skill.metadata.get("category"),
        version=skill.version,
        level=skill.level,
        languages=list(skill.spec.languages),
        operations=[f.operation for f in available if f.operation],
        network=skill.spec.permissions.network,
        has_form=bool(available),
        trust=community.trust(skill),
        owner=skill.metadata.get("owner"),
        review_by=skill.metadata.get("review_by"),
        due_for_review=community.due_for_review(skill),
    )


def catalog(skills: list[Skill], *, category: str | None = None) -> list[SkillCard]:
    cards = [card(s) for s in sorted(skills, key=lambda s: s.name)]
    return [c for c in cards if category is None or c.category == category]


def search(query: str, skills: list[Skill], limit: int = 10) -> list[SkillCard]:
    """Keyword search over names, titles, descriptions and categories (no model).

    Skills sharing no word with the query are left out; a word of a title (in any language)
    counts twice ("MWST" finds swiss-vat before invoice-check); ties keep alphabetical order."""
    words = {w.lower() for w in _WORD.findall(query)}
    scored = []
    for s in skills:
        translated = " ".join(
            f"{t.title or ''} {t.description or ''}" for t in s.translations.values()
        )
        text = (
            f"{s.name.replace('-', ' ')} {s.title} {s.description} {s.metadata.get('category', '')}"
            f" {translated}"
        )
        hits = len(words & {w.lower() for w in _WORD.findall(text)})
        titles = " ".join([s.title, *(t.title or "" for t in s.translations.values())])
        hits += len(words & {w.lower() for w in _WORD.findall(titles)})
        if hits:
            scored.append((-hits, s.name, s))
    return [card(s) for _, _, s in sorted(scored)[:limit]]


# --------------------------------------------------------------------------- languages


def localize_card(skill: Skill, value: SkillCard, lang: str | None) -> SkillCard:
    """The card with the skill's title and description in `lang`, when translated."""
    tr = skill.translations.get(lang or "")
    if tr is None:
        return value
    update = {k: v for k, v in (("title", tr.title), ("description", tr.description)) if v}
    return value.model_copy(update=update)


@cache
def _asks() -> dict[str, dict[str, str]]:
    return yaml.safe_load(ASKS_FILE.read_text(encoding="utf-8")) or {}


def ask_example(name: str, lang: str | None) -> str | None:
    """A complete request for the skill in `lang` (`data/asks/asks.yaml`), shown as an example
    of what to write so that the form is filled. None when the skill has none."""
    return _asks().get(name, {}).get(lang or "en")


def localize_form(skill: Skill, value: Form, lang: str | None) -> Form:
    """The form with titles, labels, descriptions and choice labels in `lang`.

    Only display text changes: names, values and the JSON Schema stay as the skill declares
    them. A field is looked up by its path ("sales.amount"), then by its name ("amount")."""
    tr = skill.translations.get(lang or "")
    if tr is None:
        return value

    def text(path: str, name: str) -> FieldText:
        found = tr.fields.get(path, tr.fields.get(name))
        return FieldText(label=found) if isinstance(found, str) else found or FieldText()

    def fields(items: list[FormField], prefix: str) -> list[FormField]:
        out = []
        for f in items:
            path = f"{prefix}{f.name}"
            t = text(path, f.name)
            update: dict[str, Any] = {}
            if t.label:
                update["label"] = t.label
            # An English description in a translated form is left out, like the form's own.
            update["description"] = t.description or None
            if f.choices:
                labels = {str(c): tr.choices[str(c)] for c in f.choices if str(c) in tr.choices}
                kind = skill.spec.territory.get(path)
                if kind:  # canton names from the territory reference, unless translated
                    for c in f.choices:
                        name = territory.choice_label(kind, str(c), lang or "")
                        if name and str(c) not in labels:
                            labels[str(c)] = name
                if labels:
                    update["choice_labels"] = labels
            if f.fields:
                update["fields"] = fields(f.fields, f"{path}.")
            out.append(f.model_copy(update=update))
        return out

    title = value.title
    if value.operation and value.operation in tr.operations:
        title = tr.operations[value.operation]
    elif value.operation is None and tr.title:
        title = tr.title
    # The form's own description is written in English and has no translation: left out.
    return value.model_copy(
        update={"title": title, "description": None, "fields": fields(value.fields, "")}
    )


def translation_problems(skill: Skill) -> list[str]:
    """Names in `translations.yaml` that the skill does not have (checked by the tests)."""
    paths: set[str] = set()
    choices: set[str] = set()
    ops: set[str] = set()

    def walk(items: list[FormField], prefix: str) -> None:
        for f in items:
            paths.update({f"{prefix}{f.name}", f.name})
            choices.update(str(c) for c in f.choices or [])
            if f.fields:
                walk(f.fields, f"{prefix}{f.name}.")

    for f in forms(skill):
        if f.operation:
            ops.add(f.operation)
        walk(f.fields, "")
    problems = []
    for lang, tr in skill.translations.items():
        problems += [f"{lang}: unknown field '{k}'" for k in tr.fields if k not in paths]
        problems += [f"{lang}: unknown choice '{k}'" for k in tr.choices if k not in choices]
        problems += [f"{lang}: unknown operation '{k}'" for k in tr.operations if k not in ops]
    return problems


# --------------------------------------------------------------------------- values


def field_errors(schema: dict[str, Any] | None, values: Any) -> list[FieldError]:
    """Every schema violation, with the path of the field it concerns."""
    if schema is None:
        return []
    validator = Draft202012Validator(schema)
    errors = []
    for e in sorted(validator.iter_errors(values), key=lambda e: list(map(str, e.path))):
        # A failed oneOf says little: report the errors of the branch named by `operation`.
        if e.validator == "oneOf" and isinstance(values, dict) and e.context:
            op = values.get(OPERATION)
            branch = [c for c in e.context if _branch_matches_operation(schema, c, op)]
            if branch:
                errors += [
                    FieldError(
                        path="/".join(map(str, c.absolute_path)),
                        message=c.message,
                        validator=str(c.validator),
                    )
                    for c in branch
                ]
                continue
        errors.append(
            FieldError(
                path="/".join(map(str, e.absolute_path)),
                message=e.message,
                validator=str(e.validator),
            )
        )
    return errors


def _branch_matches_operation(schema: dict[str, Any], error: Any, operation: Any) -> bool:
    branch = error.schema_path[0] if error.schema_path else None
    if not isinstance(branch, int):
        return False
    options = _branches(schema)
    return branch < len(options) and _operation_of(options[branch]) == operation


def _scale(value: Any, factor: Decimal, divide: bool) -> Any:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return value
    try:
        d = Decimal(str(value).strip())
    except InvalidOperation:
        return value
    if not d.is_finite():
        return value
    scaled = d / factor if divide else d * factor
    return float(scaled.normalize())


def _convert(form: Form, values: dict[str, Any], divide: bool) -> dict[str, Any]:
    out = dict(values)
    hundred = Decimal(100)
    for f in form.fields:
        if f.display == "percent" and out.get(f.name) is not None:
            out[f.name] = _scale(out[f.name], hundred, divide)
        if f.type == "table" and f.fields and isinstance(out.get(f.name), list):
            pct = [c.name for c in f.fields if c.display == "percent"]
            if pct:
                out[f.name] = [
                    {k: (_scale(v, hundred, divide) if k in pct else v) for k, v in row.items()}
                    if isinstance(row, dict)
                    else row
                    for row in out[f.name]
                ]
    return out


def to_display(form: Form, values: dict[str, Any]) -> dict[str, Any]:
    """Stored values -> values as a person reads them (ratios as percentages)."""
    return _convert(form, values, divide=False)


def from_display(form: Form, values: dict[str, Any]) -> dict[str, Any]:
    """Values as typed in the form -> stored values (percentages back to ratios)."""
    out = _convert(form, values, divide=True)
    if form.operation is not None:
        out[OPERATION] = form.operation
    return out
