"""Community skills: skills written as data by anyone, checked by Python, reviewed by people.

A community skill is one YAML file, `skills/community/<name>.yaml`, written by hand or by
the Skill Creator page. It holds only data: display text in French, German, Italian and
English, the form's inputs, constants (each value with its validity period and an official
source), formulas in the grammar of the exact calculator, and test cases. It never holds
code: the computation is the registered tool `formula.evaluate` and its independent
recomputation `formula.verify` (`peritus.tools.formula`).

`check` lists every problem of a draft (schema, names, formulas, official sources, review
date, personal data and secrets in the text) and runs its test cases offline. `build`
turns a valid draft into a regular Agent Skill (`SKILL.md`, `skill.yaml`,
`translations.yaml`); the skill registry loads community files that way, and
`peritus community export` writes the directory for other agents.

Trust levels (`metadata.trust` of any skill):
- `community`: proposed by anyone, checked by CI; shown with a warning and never chosen by
  automatic routing, only opened on purpose.
- `verified`: reviewed by a maintainer or a domain expert.
- `official`: maintained by the Peritus team (the default of skills without the key).

A skill whose `metadata.review_by` date has passed is "due for review". A community skill
due for review is withdrawn from the catalogue and from routing until its constants are
checked again and the date moved.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal, get_args
from urllib.parse import quote, urlsplit

import yaml
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from peritus.errors import PeritusError, SkillError
from peritus.skills import Skill, load_skill
from peritus.tools.calc import FUNCTIONS, parse
from peritus.tools.formula import (
    MAX_CONSTANTS,
    MAX_FORMULAS,
    ConstantPeriod,
    FormulaInput,
    Unit,
    VerifyInput,
    evaluate_on,
    names_in,
)
from peritus.tools.formula import (
    verify as verify_formulas,
)

LANGS = ("fr", "de", "it", "en")
TRUST_LEVELS = ("community", "verified", "official")
Trust = Literal["community", "verified", "official"]
DEFAULT_TRUST: Trust = "official"  # skills of the repository without `metadata.trust`
COMMUNITY_DIR = "community"  # under the skills directory
FORMAT: Literal[1] = 1
MAX_INPUTS = 20
MAX_TESTS = 30
MAX_REVIEW_MONTHS = 18  # review_by at most this far after checked_on
Category = Literal[
    "accounting",
    "biology",
    "business",
    "chemistry",
    "dates",
    "family",
    "finance",
    "health",
    "household",
    "housing",
    "law",
    "math",
    "pensions",
    "physics",
    "statistics",
    "work",
]
CATEGORIES: tuple[str, ...] = get_args(Category)
SLUG = r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$"
NAME = r"^[a-z][a-z0-9_]{0,40}$"
GITHUB_HANDLE = r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$"
CANTONS = [
    "ag",
    "ai",
    "ar",
    "be",
    "bl",
    "bs",
    "fr",
    "ge",
    "gl",
    "gr",
    "ju",
    "lu",
    "ne",
    "nw",
    "ow",
    "sg",
    "sh",
    "so",
    "sz",
    "tg",
    "ti",
    "ur",
    "vd",
    "vs",
    "zg",
    "zh",
]
# Sources of constants must be official: federal, cantonal or institutional sites. Others
# are refused; a maintainer can add a domain here after review.
OFFICIAL_DOMAINS = (
    "admin.ch",
    "ch.ch",
    "snb.ch",
    "finma.ch",
    "ahv-iv.ch",
    "estv.admin.ch",
    "fedlex.admin.ch",
    "lexfind.ch",
    "bger.ch",
    "parlament.ch",
    *(f"{c}.ch" for c in CANTONS),
)
EXAMPLE = Path(__file__).parent / "data" / "community" / "ahv-employee-share.yaml"
DEFAULT_REPO = "louishacks/peritus"
DEFAULT_BRANCH = "main"
MAX_LINK = 8000  # longest "new file" link offered; longer drafts are downloaded instead


def _today() -> dt.date:
    return dt.date.today()


# --------------------------------------------------------------------------- the format


class Text(BaseModel):
    """The same text in the four languages of the site (all required)."""

    model_config = ConfigDict(extra="forbid")
    fr: str = Field(min_length=1, max_length=300)
    de: str = Field(min_length=1, max_length=300)
    it: str = Field(min_length=1, max_length=300)
    en: str = Field(min_length=1, max_length=300)

    def items(self) -> Iterable[tuple[str, str]]:
        return ((lang, getattr(self, lang)) for lang in LANGS)


class LongText(Text):
    fr: str = Field(min_length=10, max_length=600)
    de: str = Field(min_length=10, max_length=600)
    it: str = Field(min_length=10, max_length=600)
    en: str = Field(min_length=10, max_length=600)


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(pattern=SLUG, max_length=40)
    number: float  # value used in the formulas
    label: Text


class InputField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=NAME)
    type: Literal["number", "integer", "choice", "boolean", "date"]
    label: Text
    help: Text | None = None
    unit: Unit | None = None
    minimum: float | None = None
    maximum: float | None = None
    default: float | int | bool | str | None = None
    required: bool = True
    choices: list[Choice] = Field(default_factory=list, max_length=30)


class CommunityConstant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=NAME)
    label: Text
    unit: Unit = "number"
    periods: list[ConstantPeriod] = Field(min_length=1, max_length=20)


class CommunityFormula(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=NAME)
    label: Text
    expression: str = Field(min_length=1, max_length=500)
    unit: Unit = "number"
    decimals: int | None = Field(default=None, ge=0, le=6)


class TestCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    inputs: dict[str, Any] = Field(default_factory=dict)
    expect: dict[str, float] = Field(min_length=1)
    tolerance: float = Field(default=0.005, ge=0, le=1)


class CommunitySkill(BaseModel):
    """One community skill file."""

    model_config = ConfigDict(extra="forbid")
    format: Literal[1] = FORMAT
    name: str = Field(pattern=SLUG, min_length=3, max_length=64)
    version: str = Field(default="0.1.0", pattern=r"^\d+\.\d+\.\d+$")
    category: Category
    owner: str = Field(pattern=GITHUB_HANDLE, description="GitHub account of the maintainer")
    trust: Trust = "community"
    checked_on: dt.date = Field(description="When the constants were checked at their source")
    review_by: dt.date = Field(description="Date by which the constants must be checked again")
    title: Text
    description: LongText
    inputs: list[InputField] = Field(min_length=1, max_length=MAX_INPUTS)
    constants: list[CommunityConstant] = Field(default_factory=list, max_length=MAX_CONSTANTS)
    formulas: list[CommunityFormula] = Field(min_length=1, max_length=MAX_FORMULAS)
    tests: list[TestCase] = Field(min_length=1, max_length=MAX_TESTS)

    @model_validator(mode="after")
    def _field_names(self) -> CommunitySkill:
        seen: set[str] = set()
        for name in (
            [i.name for i in self.inputs]
            + [c.name for c in self.constants]
            + [f.name for f in self.formulas]
        ):
            if name in seen:
                raise ValueError(f"the name '{name}' is used twice")
            if name in FUNCTIONS:
                raise ValueError(f"'{name}' is a function name; choose another name")
            seen.add(name)
        return self

    @property
    def date_field(self) -> str | None:
        dates = [i.name for i in self.inputs if i.type == "date"]
        return dates[0] if dates else None


# --------------------------------------------------------------------------- checks


class Problem(BaseModel):
    where: str  # "inputs.0.label.de", "formulas.net", "" for the whole file
    message: str


class TestOutcome(BaseModel):
    name: str
    ok: bool
    got: dict[str, float] = Field(default_factory=dict)
    expected: dict[str, float] = Field(default_factory=dict)
    error: str | None = None


class Report(BaseModel):
    ok: bool
    errors: list[Problem] = Field(default_factory=list)
    warnings: list[Problem] = Field(default_factory=list)
    tests: list[TestOutcome] = Field(default_factory=list)


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}\b")
_AHV = re.compile(r"\b756[.\s]?\d{4}[.\s]?\d{4}[.\s]?\d{2}\b")
_PHONE = re.compile(
    r"(?:\+|00)\d{2}[\s.]?\d{2}[\s.]?\d{3}[\s.]?\d{2}[\s.]?\d{2}|\b0\d{2}[\s.]\d{3}[\s.]\d{2}[\s.]\d{2}\b"
)
_SECRET = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}"
    r"|xox[abpr]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[\w-]{10,}\.[\w-]{10,}\.)"
)
_URL = re.compile(r"(?:https?://|www\.)\S+", re.I)
_MARKUP = re.compile(r"[<>`{}]|\$\{|\]\(")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f‪-‮⁦-⁩]")


def scan_text(text: str) -> list[str]:
    """What a display text must not contain: personal data, secrets, links, markup."""
    found = []
    if _SECRET.search(text):
        found.append("looks like a secret (API key, token or private key)")
    if _EMAIL.search(text):
        found.append("contains an e-mail address")
    if _AHV.search(text):
        found.append("contains an AHV/AVS number")
    if _IBAN.search(text):
        found.append("contains an account number (IBAN)")
    if _PHONE.search(text):
        found.append("contains a phone number")
    if _URL.search(text):
        found.append("contains a link (links belong in the sources of constants)")
    if _MARKUP.search(text):
        found.append("contains markup characters (< > ` { } ${ ](): write plain text")
    if _CONTROL.search(text):
        found.append("contains control or direction characters")
    return found


def is_official(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(
        host == d or host.endswith("." + d) for d in OFFICIAL_DOMAINS
    )


def _texts(value: Any, path: str) -> Iterable[tuple[str, str]]:
    """Every display string of a draft with its path (sources excluded: they hold URLs)."""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ("source", "expression"):
                continue
            yield from _texts(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _texts(v, f"{path}.{i}")
    elif isinstance(value, str):
        yield path, value


def _add_months(day: dt.date, months: int) -> dt.date:
    y, m = divmod(day.month - 1 + months, 12)
    year, month = day.year + y, m + 1
    for d in (day.day, 30, 29, 28):
        try:
            return dt.date(year, month, d)
        except ValueError:
            continue
    raise AssertionError("unreachable")


def _schema_problems(exc: ValidationError) -> list[Problem]:
    return [
        Problem(where=".".join(str(p) for p in e["loc"]), message=e["msg"]) for e in exc.errors()
    ]


def parse_draft(data: Any) -> tuple[CommunitySkill | None, list[Problem]]:
    try:
        return CommunitySkill.model_validate(data), []
    except ValidationError as exc:
        return None, _schema_problems(exc)


def load_text(text: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SkillError(f"Invalid YAML: {exc}") from exc


def check(data: Any, *, today: dt.date | None = None, run_tests: bool = True) -> Report:
    """Every problem of a draft (dict, as read from YAML or JSON), and its test results."""
    today = today or _today()
    skill, errors = parse_draft(data)
    if skill is None:
        return Report(ok=False, errors=errors)
    warnings: list[Problem] = []

    # names and formulas
    known = {i.name for i in skill.inputs if i.type != "date"} | {c.name for c in skill.constants}
    used: set[str] = set()
    for i, f in enumerate(skill.formulas):
        try:
            names = names_in(parse(f.expression))
        except PeritusError as exc:
            errors.append(Problem(where=f"formulas.{i}.expression", message=str(exc)))
            continue
        unknown = names - known
        if unknown:
            errors.append(
                Problem(
                    where=f"formulas.{i}.expression",
                    message=f"unknown names: {', '.join(sorted(unknown))} (use inputs, constants "
                    "or earlier formulas)",
                )
            )
        used |= names
        known.add(f.name)
    declared = [("inputs", i, x.name) for i, x in enumerate(skill.inputs) if x.type != "date"]
    declared += [("constants", i, x.name) for i, x in enumerate(skill.constants)]
    for kind, i, name in declared:
        if name not in used:
            warnings.append(
                Problem(where=f"{kind}.{i}", message=f"'{name}' is not used by any formula")
            )

    # inputs
    if sum(i.type == "date" for i in skill.inputs) > 1:
        errors.append(Problem(where="inputs", message="at most one date input (reference date)"))
    choice_labels: dict[str, Text] = {}
    for i, field in enumerate(skill.inputs):
        where = f"inputs.{i}"
        if field.type == "choice":
            if len(field.choices) < 2:
                errors.append(Problem(where=where, message="a choice needs at least two options"))
            for opt in field.choices:
                if opt.value in choice_labels and choice_labels[opt.value] != opt.label:
                    errors.append(
                        Problem(
                            where=where,
                            message=f"option '{opt.value}' has another label in another input",
                        )
                    )
                choice_labels[opt.value] = opt.label
        elif field.choices:
            errors.append(Problem(where=where, message="only a choice input has options"))
        if (
            field.minimum is not None
            and field.maximum is not None
            and field.minimum > field.maximum
        ):
            errors.append(Problem(where=where, message="minimum is greater than maximum"))
    if any(i.type == "date" for i in skill.inputs) is False and any(
        len(c.periods) > 1 or c.periods[0].end is not None for c in skill.constants
    ):
        warnings.append(
            Problem(
                where="inputs",
                message="constants change over time but there is no date input: today's "
                "values are used",
            )
        )

    # sources and dates
    for i, c in enumerate(skill.constants):
        for j, p in enumerate(c.periods):
            if not is_official(str(p.source.url)):
                errors.append(
                    Problem(
                        where=f"constants.{i}.periods.{j}.source.url",
                        message="the source must be an official https site (admin.ch, a canton, "
                        "fedlex, SNB...); ask a maintainer to add another domain",
                    )
                )
    if skill.checked_on > today:
        errors.append(Problem(where="checked_on", message="the check date is in the future"))
    if skill.review_by <= skill.checked_on:
        errors.append(Problem(where="review_by", message="the review date must follow checked_on"))
    elif skill.review_by > _add_months(skill.checked_on, MAX_REVIEW_MONTHS):
        errors.append(
            Problem(
                where="review_by",
                message=f"review at most {MAX_REVIEW_MONTHS} months after checked_on",
            )
        )
    if skill.review_by < today:
        errors.append(
            Problem(
                where="review_by",
                message="the review date has passed: check the constants, then move checked_on "
                "and review_by",
            )
        )
    if skill.trust != "community":
        warnings.append(
            Problem(where="trust", message="only maintainers set 'verified' or 'official'")
        )

    # text
    for path, text in _texts(skill, ""):
        for issue in scan_text(text):
            errors.append(Problem(where=path, message=issue))
    for i, c in enumerate(skill.constants):
        for j, p in enumerate(c.periods):
            for issue in scan_text(
                f"{p.source.institution} {p.source.title} {p.source.licence or ''}"
            ):
                errors.append(Problem(where=f"constants.{i}.periods.{j}.source", message=issue))

    outcomes = run_tests_of(skill, today) if run_tests and not errors else []
    errors += [
        Problem(where=f"tests.{o.name}", message=o.error or "unexpected result")
        for o in outcomes
        if not o.ok
    ]
    return Report(ok=not errors, errors=errors, warnings=warnings, tests=outcomes)


# --------------------------------------------------------------------------- build


def input_schema(skill: CommunitySkill) -> dict[str, Any]:
    props: dict[str, Any] = {}
    required = []
    for f in skill.inputs:
        prop: dict[str, Any] = {"title": f.label.en}
        if f.help:
            prop["description"] = f.help.en
        if f.type in ("number", "integer", "boolean"):
            prop["type"] = f.type
        elif f.type == "choice":
            prop["type"] = "string"
            prop["enum"] = [c.value for c in f.choices]
        else:
            prop["type"] = "string"
            prop["format"] = "date"
        if f.type in ("number", "integer"):
            if f.minimum is not None:
                prop["minimum"] = f.minimum
            if f.maximum is not None:
                prop["maximum"] = f.maximum
            if f.unit:
                prop["unit"] = f.unit
        if f.default is not None:
            prop["default"] = f.default
        props[f.name] = prop
        if f.required and f.default is None:
            required.append(f.name)
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }


OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["result", "display", "results", "rules", "on"],
    "properties": {
        "result": {"type": "number"},
        "display": {"type": "string"},
        "results": {"type": "array", "minItems": 1},
        "rules": {"type": "array"},
        "on": {"type": "string", "format": "date"},
    },
}


def tool_input(skill: CommunitySkill, values: Any = "${inputs}") -> dict[str, Any]:
    """What the skill's workflow passes to `formula.evaluate`."""
    out: dict[str, Any] = {
        "values": values,
        "constants": [
            {
                "name": c.name,
                "label": c.label.en,
                "unit": c.unit,
                "periods": [p.model_dump(mode="json", exclude_none=True) for p in c.periods],
            }
            for c in skill.constants
        ],
        "formulas": [
            {"name": f.name, "label": f.label.en, "expression": f.expression, "unit": f.unit}
            | ({"decimals": f.decimals} if f.decimals is not None else {})
            for f in skill.formulas
        ],
        "checked_on": skill.checked_on.isoformat(),
    }
    choices = {
        i.name: {c.value: c.number for c in i.choices} for i in skill.inputs if i.type == "choice"
    }
    if choices:
        out["choices"] = choices
    defaults = {i.name: i.default for i in skill.inputs if i.default is not None}
    if defaults:
        out["defaults"] = defaults
    if skill.date_field:
        out["date_field"] = skill.date_field
    return out


SKILL_BODY = """# {title}

A community skill (trust level: {trust}; maintainer: @{owner}; constants checked on
{checked_on}, to be reviewed by {review_by}). Python evaluates the declared formulas with
exact fractions and the dated constants valid on the reference date; a second evaluation
with 50-digit decimals checks it. When you answer:

1. Lead with the result (`display`) and quote every amount exactly as given; never
   recompute or round differently.
2. Name the constants used (`rules`) and cite their sources.
3. Say that this is a community skill, not reviewed by the Peritus team unless its trust
   level says so. Do not give tax, legal or financial advice.
4. Answer in the language of the user's request when it is provided; otherwise in English.
"""


def build(skill: CommunitySkill) -> dict[str, str]:
    """The Agent Skill files of a community skill (relative path -> text)."""
    keywords = " ".join(
        sorted({w for lang in ("fr", "de", "it") for w in getattr(skill.title, lang).split()})
    )
    frontmatter = {
        "name": skill.name,
        "description": skill.description.en,
        "license": "Apache-2.0",
        "metadata": {
            "title": skill.title.en,
            "version": skill.version,
            "category": skill.category,
            "level": "workflow",
            "trust": skill.trust,
            "owner": skill.owner,
            "checked_on": skill.checked_on.isoformat(),
            "review_by": skill.review_by.isoformat(),
            "keywords": keywords,
            "source_format": f"peritus-community/{FORMAT}",
        },
    }
    skill_md = (
        "---\n"
        + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True, width=1000)
        + "---\n\n"
        + SKILL_BODY.format(
            title=skill.title.en,
            trust=skill.trust,
            owner=skill.owner,
            checked_on=skill.checked_on,
            review_by=skill.review_by,
        )
    )
    spec = {
        "inputs": input_schema(skill),
        "outputs": OUTPUT_SCHEMA,
        "languages": ["en", "fr", "de", "it"],
        "permissions": {"network": False, "filesystem": False},
        "tools": ["formula.evaluate", "formula.verify"],
        "result": "compute",
        "workflow": [
            {
                "id": "compute",
                "tool": "formula.evaluate",
                "input": tool_input(skill),
                "timeout_s": 5,
            },
            {"id": "check_output", "validate": {"schema": "outputs", "data": "${compute.output}"}},
            {
                "id": "verify",
                "tool": "formula.verify",
                "input": {"request": tool_input(skill), "computed": "${compute.output}"},
                "timeout_s": 5,
            },
            {
                "id": "check_consistency",
                "validate": {"schema": "verified", "data": "${verify.output}"},
            },
        ],
    }
    translations: dict[str, Any] = {}
    for lang in LANGS:
        fields: dict[str, Any] = {}
        for f in skill.inputs:
            label = getattr(f.label, lang)
            fields[f.name] = (
                {"label": label, "description": getattr(f.help, lang)} if f.help else label
            )
        choices = {c.value: getattr(c.label, lang) for f in skill.inputs for c in f.choices}
        translations[lang] = {
            "title": getattr(skill.title, lang),
            "description": getattr(skill.description, lang),
            "fields": fields,
        } | ({"choices": choices} if choices else {})
    header = f"# Generated from community/{skill.name}.yaml by peritus.community. Do not edit.\n"
    return {
        "SKILL.md": skill_md,
        "skill.yaml": header + yaml.safe_dump(spec, sort_keys=False, allow_unicode=True),
        "translations.yaml": header
        + yaml.safe_dump(translations, sort_keys=False, allow_unicode=True),
    }


def materialize(skill: CommunitySkill, parent: Path) -> Path:
    """Write the Agent Skill directory of `skill` under `parent` and return it."""
    target = Path(parent) / skill.name
    target.mkdir(parents=True, exist_ok=True)
    for rel, text in build(skill).items():
        (target / rel).write_text(text, encoding="utf-8")
    return target


def compile_file(path: Path, build_root: Path) -> Skill:
    """Load a community YAML file as a skill (built into `build_root`). Raises SkillError.

    The structure is checked; tests and dates are left to `check` (CI), so a skill whose
    review date passed still loads and is shown as withdrawn."""
    data = load_text(Path(path).read_text(encoding="utf-8"))
    draft, problems = parse_draft(data)
    if draft is None:
        raise SkillError(
            f"Invalid community skill '{Path(path).name}'",
            [f"{p.where}: {p.message}" for p in problems],
        )
    if draft.name != Path(path).stem:
        raise SkillError(
            f"Invalid community skill '{Path(path).name}'",
            [f"file name must be {draft.name}.yaml"],
        )
    return load_skill(materialize(draft, build_root))


def build_root() -> Path:
    return Path(tempfile.mkdtemp(prefix="peritus-community-"))


# --------------------------------------------------------------------------- tests


def _defaults(skill: CommunitySkill, values: dict[str, Any]) -> dict[str, Any]:
    out = {f.name: f.default for f in skill.inputs if f.default is not None}
    return out | values


def run_tests_of(skill: CommunitySkill, today: dt.date) -> list[TestOutcome]:
    """Run each test case through the same two evaluations as the skill's workflow."""
    validator = Draft202012Validator(input_schema(skill))
    outcomes = []
    for case in skill.tests:
        values = _defaults(skill, case.inputs)
        problems = [e.message for e in validator.iter_errors(values)]
        unknown = set(case.expect) - {f.name for f in skill.formulas}
        if problems or unknown:
            msg = "; ".join(problems) or f"unknown results: {', '.join(sorted(unknown))}"
            outcomes.append(TestOutcome(name=case.name, ok=False, error=msg))
            continue
        try:
            params = FormulaInput.model_validate(tool_input(skill, values))
            result = evaluate_on(params, today)
            verification = verify_formulas(VerifyInput(request=params, computed=result))
        except (PeritusError, ValidationError, ValueError) as exc:
            outcomes.append(TestOutcome(name=case.name, ok=False, error=str(exc)[:300]))
            continue
        got = {line.name: line.value for line in result.results}
        wrong = [
            n
            for n, v in case.expect.items()
            if abs(Fraction(str(got[n])) - Fraction(str(v))) > Fraction(str(case.tolerance))
        ]
        error = None
        if wrong:
            error = "; ".join(f"{n}: expected {case.expect[n]}, got {got[n]}" for n in wrong)
        elif not verification.consistent:
            error = "the decimal recomputation disagrees"
        outcomes.append(
            TestOutcome(
                name=case.name,
                ok=error is None,
                got={n: got[n] for n in case.expect},
                expected=case.expect,
                error=error,
            )
        )
    return outcomes


# --------------------------------------------------------------------------- trust


def trust(skill: Skill) -> str:
    value = skill.metadata.get("trust", DEFAULT_TRUST)
    return value if value in TRUST_LEVELS else "community"


def review_by(skill: Skill) -> dt.date | None:
    try:
        return dt.date.fromisoformat(skill.metadata["review_by"])
    except (KeyError, ValueError):
        return None


def due_for_review(skill: Skill, today: dt.date | None = None) -> bool:
    day = review_by(skill)
    return day is not None and day < (today or _today())


def listed(skill: Skill, today: dt.date | None = None) -> bool:
    """Shown in the catalogue: a community skill due for review is withdrawn."""
    return not (trust(skill) == "community" and due_for_review(skill, today))


def routable(skill: Skill, today: dt.date | None = None) -> bool:
    """May be chosen by automatic routing: reviewed skills that are not withdrawn."""
    return trust(skill) != "community" and listed(skill, today)


# --------------------------------------------------------------------------- proposing


def to_yaml(skill: CommunitySkill) -> str:
    data = skill.model_dump(mode="json", exclude_none=True, exclude_defaults=False)
    return (
        "# Peritus community skill. Written with the Skill Creator; see docs/community-skills.md\n"
        + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)
    )


def proposal(
    skill: CommunitySkill, *, repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH
) -> dict[str, Any]:
    """Where to send a draft: the file path and a GitHub "new file" link with the content.

    GitHub opens its editor with the file filled in; people without write access get a fork
    and a pull request. Nothing passes through a Peritus server or token."""
    path = f"skills/{COMMUNITY_DIR}/{skill.name}.yaml"
    text = to_yaml(skill)
    link = f"https://github.com/{repo}/new/{branch}?filename={quote(path)}&value={quote(text)}"
    return {
        "path": path,
        "yaml": text,
        "new_file_url": link if len(link) <= MAX_LINK else None,
        "upload_url": f"https://github.com/{repo}/upload/{branch}/skills/{COMMUNITY_DIR}",
    }


# --------------------------------------------------------------------------- CI


def check_folder(folder: Path) -> list[Problem]:
    """The community folder holds data files only: `*.yaml` and a README, no links, no
    subfolders, nothing executable."""
    problems = []
    for path in sorted(Path(folder).iterdir()):
        where = f"{COMMUNITY_DIR}/{path.name}"
        if path.is_symlink():
            problems.append(Problem(where=where, message="symbolic links are not allowed"))
        elif path.is_dir():
            problems.append(Problem(where=where, message="subfolders are not allowed"))
        elif path.suffix != ".yaml" and path.name != "README.md":
            problems.append(Problem(where=where, message="only .yaml skill files are allowed"))
    return problems


def check_file(path: Path, today: dt.date | None = None) -> Report:
    """`check` of one file, plus its name and the folder rules."""
    path = Path(path)
    try:
        data = load_text(path.read_text(encoding="utf-8"))
    except (SkillError, UnicodeDecodeError) as exc:
        return Report(ok=False, errors=[Problem(where=path.name, message=str(exc))])
    report = check(data, today=today)
    name = data.get("name") if isinstance(data, dict) else None
    if name != path.stem:
        report.errors.append(Problem(where="name", message=f"the file must be named {name}.yaml"))
        report.ok = False
    return report


_offline = False
_hooked = False
_BLOCKED = (
    "socket.connect",
    "socket.getaddrinfo",
    "socket.gethostbyname",
    "subprocess.Popen",
    "os.system",
    "os.exec",
    "os.posix_spawn",
    "os.fork",
)


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if _offline and event in _BLOCKED:
        raise RuntimeError(f"blocked while checking community skills: {event}")


@contextmanager
def offline() -> Iterator[None]:
    """No network and no new process while community skills are checked (CI also runs the
    check in a network namespace when it can). Uses a Python audit hook."""
    global _offline, _hooked
    if not _hooked:
        sys.addaudithook(_audit)
        _hooked = True
    _offline = True
    try:
        yield
    finally:
        _offline = False


def source_urls(skill: CommunitySkill) -> list[str]:
    return sorted({str(p.source.url) for c in skill.constants for p in c.periods})


def dump_json(report: Report) -> str:
    return json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2)
