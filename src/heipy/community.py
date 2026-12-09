"""Community skills: skills written as data by anyone, checked by Python, reviewed by people.

A community skill is one YAML file, `skills/community/<name>.yaml`, written by hand or by
the Skill Creator page. It holds only data: display text in French, German, Italian and
English, the form's inputs, constants (each value with its validity period and an official
source), formulas in the grammar of the exact calculator, and test cases. It never holds
code: the computation is the registered tool `formula.evaluate` and its independent
recomputation `formula.verify` (`heipy.tools.formula`).

`check` lists every problem of a draft (schema, names, formulas, official sources, review
date, personal data and secrets in the text) and runs its test cases offline. `build`
turns a valid draft into a regular Agent Skill (`SKILL.md`, `skill.yaml`,
`translations.yaml`); the skill registry loads community files that way, and
`heipy community export` writes the directory for other agents.

Trust levels (`metadata.trust` of any skill):
- `community`: proposed by anyone, checked by CI; shown with a warning and never chosen by
  automatic routing, only opened on purpose.
- `verified`: reviewed by a maintainer or a domain expert.
- `official`: maintained by the Heipy team (the default of skills without the key).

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

from heipy.errors import HeipyError, SkillError
from heipy.skills import Skill, load_skill
from heipy.tools.calc import FUNCTIONS, parse
from heipy.tools.formula import (
    DATE_RESULT_OPS,
    MAX_CONSTANTS,
    MAX_FORMULAS,
    MAX_MESSAGES,
    BracketPeriod,
    Comparison,
    ConstantPeriod,
    DateOp,
    FormulaInput,
    FormulaSpec,
    Kind,
    LookupPeriod,
    Unit,
    VerifyInput,
    evaluate_on,
    names_in,
)
from heipy.tools.formula import (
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
CANTON_CODES = (
    "AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE",
    "NW", "OW", "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH",
)  # fmt: skip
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
DEFAULT_REPO = "louishacks/heipy"
DEFAULT_BRANCH = "main"
MAX_LINK = 8000  # longest "new file" link offered; longer drafts are downloaded instead


def _today() -> dt.date:
    return dt.date.today()


# --------------------------------------------------------------------------- the format


class Text(BaseModel):
    """A display text in the languages of the site. One language is enough to propose a
    skill; a maintainer adds the others at review (until then the written one is shown)."""

    model_config = ConfigDict(extra="forbid")
    fr: str | None = Field(default=None, min_length=1, max_length=300)
    de: str | None = Field(default=None, min_length=1, max_length=300)
    it: str | None = Field(default=None, min_length=1, max_length=300)
    en: str | None = Field(default=None, min_length=1, max_length=300)

    @model_validator(mode="after")
    def _one(self) -> Text:
        if not any(getattr(self, lang) for lang in LANGS):
            raise ValueError("write this text in at least one language (fr, de, it or en)")
        return self

    def items(self) -> Iterable[tuple[str, str]]:
        return ((lang, v) for lang in LANGS if (v := getattr(self, lang)))

    def get(self, lang: str) -> str:
        """The text in `lang`, otherwise in English, French, German or Italian."""
        for code in (lang, "en", "fr", "de", "it"):
            if value := getattr(self, code, None):
                return str(value)
        raise AssertionError("a text has at least one language")  # pragma: no cover

    def missing(self) -> list[str]:
        return [lang for lang in LANGS if not getattr(self, lang)]


class LongText(Text):
    fr: str | None = Field(default=None, min_length=10, max_length=600)
    de: str | None = Field(default=None, min_length=10, max_length=600)
    it: str | None = Field(default=None, min_length=10, max_length=600)
    en: str | None = Field(default=None, min_length=10, max_length=600)


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(pattern=SLUG, max_length=40)
    number: float  # value used in the formulas
    label: Text


class InputField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=NAME)
    # canton: one of the 26 cantons; postcode: a Swiss postal code (its canton is looked up)
    type: Literal["number", "integer", "choice", "boolean", "date", "canton", "postcode"]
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


class CommunityCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    when: list[Comparison] = Field(min_length=1, max_length=5)
    match: Literal["all", "any"] = "all"
    then: str = Field(min_length=1, max_length=500)


class CommunityFormula(BaseModel):
    """One step of the computation (`heipy.tools.formula`): calc, condition, brackets,
    lookup or date."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=NAME)
    label: Text
    kind: Kind = "calc"
    unit: Unit = "number"
    decimals: int | None = Field(default=None, ge=0, le=6)
    round_to: float | None = Field(default=None, gt=0, le=1000)
    expression: str | None = Field(default=None, min_length=1, max_length=500)
    cases: list[CommunityCase] = Field(default_factory=list, max_length=10)
    otherwise: str | None = Field(default=None, min_length=1, max_length=500)
    of: str | None = Field(default=None, min_length=1, max_length=500)
    mode: Literal["progressive", "step"] = "progressive"
    brackets: list[BracketPeriod] = Field(default_factory=list, max_length=20)
    by: str | None = Field(default=None, pattern=NAME)
    table: list[LookupPeriod] = Field(default_factory=list, max_length=20)
    fallback: float | None = None
    op: DateOp | None = None
    start: str | None = Field(default=None, pattern=NAME)
    end: str | None = Field(default=None, pattern=NAME)
    amount: str | None = Field(default=None, min_length=1, max_length=500)
    canton: str | None = Field(default=None, max_length=41)

    @model_validator(mode="after")
    def _kind(self) -> CommunityFormula:
        FormulaSpec.model_validate(self.spec())  # raises with the field the kind needs
        return self

    def spec(self, lang: str = "en") -> dict[str, Any]:
        """What `formula.evaluate` receives for this step."""
        data = self.model_dump(mode="json", exclude_none=True, exclude={"label"})
        for key in ("cases", "brackets", "table"):
            if not data.get(key):
                data.pop(key, None)
        return data | {"label": self.label.get(lang)}

    def exprs(self) -> list[tuple[str, str]]:
        """(place, formula) of every formula this step evaluates."""
        out: list[tuple[str, str]] = []
        for key in ("expression", "otherwise", "of", "amount"):
            if value := getattr(self, key):
                out.append((key, value))
        for i, case in enumerate(self.cases):
            out += _comparison_exprs(case.when, f"cases.{i}.when")
            out.append((f"cases.{i}.then", case.then))
        return out


def _comparison_exprs(when: list[Comparison], where: str) -> list[tuple[str, str]]:
    out = []
    for j, c in enumerate(when):
        if c.op not in ("is", "is_not"):
            out += [(f"{where}.{j}.left", c.left), (f"{where}.{j}.right", c.right)]
    return out


class CommunityMessage(BaseModel):
    """A sentence shown with the result when its conditions hold."""

    model_config = ConfigDict(extra="forbid")
    when: list[Comparison] = Field(min_length=1, max_length=5)
    match: Literal["all", "any"] = "all"
    level: Literal["info", "warning"] = "info"
    text: Text


class TestCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    inputs: dict[str, Any] = Field(default_factory=dict)
    expect: dict[str, float | str] = Field(min_length=1)  # a date step expects YYYY-MM-DD
    tolerance: float = Field(default=0.005, ge=0, le=1)


class Computation(BaseModel):
    """The part of a community skill that computes: the form, the constants, the steps,
    the messages and the summary. The Skill Creator previews a draft with it before the
    rest of the file is written (`preview`)."""

    model_config = ConfigDict(extra="ignore")
    inputs: list[InputField] = Field(min_length=1, max_length=MAX_INPUTS)
    constants: list[CommunityConstant] = Field(default_factory=list, max_length=MAX_CONSTANTS)
    formulas: list[CommunityFormula] = Field(min_length=1, max_length=MAX_FORMULAS)
    messages: list[CommunityMessage] = Field(default_factory=list, max_length=MAX_MESSAGES)
    summary: Text | None = None  # one sentence; {name} is replaced by that value
    reference_date: str | None = Field(default=None, pattern=NAME)  # date input for constants
    main: str | None = Field(
        default=None, pattern=NAME
    )  # step shown as the result (default: first)

    @model_validator(mode="after")
    def _field_names(self) -> Computation:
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
        if self.main and self.main not in {f.name for f in self.formulas}:
            raise ValueError(f"the main result '{self.main}' is not a step")
        return self

    @property
    def date_field(self) -> str | None:
        """The input whose date chooses the constants (default: the first date input)."""
        if self.reference_date:
            return self.reference_date
        dates = [i.name for i in self.inputs if i.type == "date"]
        return dates[0] if dates else None

    def missing_languages(self) -> list[str]:
        missing: set[str] = set()
        for value in _models(self):
            if isinstance(value, Text):
                missing.update(value.missing())
        return [lang for lang in LANGS if lang in missing]


class CommunitySkill(Computation):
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
    tests: list[TestCase] = Field(min_length=1, max_length=MAX_TESTS)


def _models(value: Any) -> Iterator[BaseModel]:
    if isinstance(value, BaseModel):
        yield value
        for name in type(value).model_fields:
            yield from _models(getattr(value, name))
    elif isinstance(value, list):
        for item in value:
            yield from _models(item)


# --------------------------------------------------------------------------- checks


class Problem(BaseModel):
    where: str  # "inputs.0.label.de", "formulas.net", "" for the whole file
    message: str


class TestOutcome(BaseModel):
    name: str
    ok: bool
    got: dict[str, float | str] = Field(default_factory=dict)
    expected: dict[str, float | str] = Field(default_factory=dict)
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
_PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]{0,40})\}")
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
            if k in ("source", "expression", "when", "then", "otherwise", "of", "amount"):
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

    # names and steps
    numbers = {i.name for i in skill.inputs if i.type not in ("date", "canton")}
    numbers |= {c.name for c in skill.constants}
    dates = {i.name for i in skill.inputs if i.type == "date"}
    keys = {i.name: i for i in skill.inputs if i.type in ("choice", "canton", "postcode")}
    used: set[str] = set()

    def formula(where: str, text: str) -> None:
        try:
            names = names_in(parse(text))
        except HeipyError as exc:
            errors.append(Problem(where=where, message=str(exc)))
            return
        if unknown := names - numbers:
            hint = " (a date is used in a date step)" if unknown & dates else ""
            errors.append(
                Problem(
                    where=where,
                    message=f"unknown names: {', '.join(sorted(unknown))} (use inputs, "
                    f"constants or earlier steps){hint}",
                )
            )
        used.update(names)

    def option(where: str, name: str, value: str) -> None:
        field = keys.get(name)
        if field is None:
            errors.append(
                Problem(where=where, message=f"'{name}' is not a choice, canton or postal code")
            )
            return
        used.add(name)
        allowed = [c.value for c in field.choices] if field.type == "choice" else list(CANTON_CODES)
        if value not in allowed:
            errors.append(Problem(where=where, message=f"'{value}' is not an option of '{name}'"))

    def conditions(where: str, when: list[Comparison]) -> None:
        for j, c in enumerate(when):
            if c.op in ("is", "is_not"):
                option(f"{where}.{j}", c.left, c.right)
            else:
                formula(f"{where}.{j}.left", c.left)
                formula(f"{where}.{j}.right", c.right)

    for i, f in enumerate(skill.formulas):
        at = f"formulas.{i}"
        for place, text in f.exprs():
            if ".when." not in place:
                formula(f"{at}.{place}", text)
        for k, case in enumerate(f.cases):
            conditions(f"{at}.cases.{k}.when", case.when)
        if f.kind == "lookup" and f.by is not None:
            for j, period in enumerate(f.table):
                for value in period.values:
                    option(f"{at}.table.{j}.values", f.by, value)
            if f.by not in keys:
                option(f"{at}.by", f.by, "")
        if f.kind == "date":
            for place in ("start", "end"):
                ref = getattr(f, place)
                if ref is not None:
                    if ref not in dates:
                        errors.append(
                            Problem(
                                where=f"{at}.{place}",
                                message=f"'{ref}' is not a date input or an earlier date step",
                            )
                        )
                    used.add(ref)
            if f.canton is not None:
                if f.canton in keys and keys[f.canton].type in ("canton", "postcode"):
                    used.add(f.canton)
                elif f.canton.upper() not in CANTON_CODES:
                    errors.append(
                        Problem(
                            where=f"{at}.canton",
                            message="give a canton code (VD, ZH...) or a canton or postal "
                            "code input",
                        )
                    )
        (dates if f.kind == "date" and f.op in DATE_RESULT_OPS else numbers).add(f.name)
    for i, m in enumerate(skill.messages):
        conditions(f"messages.{i}.when", m.when)
    shown = {i.name for i in skill.inputs} | {f.name for f in skill.formulas}
    if skill.summary:
        for lang, text in skill.summary.items():
            for name in _PLACEHOLDER.findall(text):
                if name not in shown:
                    errors.append(
                        Problem(where=f"summary.{lang}", message=f"unknown value {{{name}}}")
                    )
                used.add(name)
    if skill.reference_date:
        used.add(skill.reference_date)
        if skill.reference_date not in {i.name for i in skill.inputs if i.type == "date"}:
            errors.append(
                Problem(where="reference_date", message="the reference date must be a date input")
            )
    elif len([i for i in skill.inputs if i.type == "date"]) == 1:
        used.add(str(skill.date_field))
    declared = [("inputs", i, x.name) for i, x in enumerate(skill.inputs)]
    declared += [("constants", i, x.name) for i, x in enumerate(skill.constants)]
    for kind, i, name in declared:
        if name not in used:
            warnings.append(
                Problem(where=f"{kind}.{i}", message=f"'{name}' is not used by any step")
            )
    if missing := skill.missing_languages():
        warnings.append(
            Problem(
                where="",
                message=f"not yet written in {', '.join(missing)}: a maintainer adds the "
                "translations at review",
            )
        )

    # inputs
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
    dated: list[list[Any]] = [c.periods for c in skill.constants]
    dated += [f.brackets for f in skill.formulas] + [f.table for f in skill.formulas]
    if skill.date_field is None and any(
        len(periods) > 1 or (periods and periods[0].end is not None) for periods in dated
    ):
        warnings.append(
            Problem(
                where="inputs",
                message="constants change over time but there is no date input: today's "
                "values are used",
            )
        )

    # sources and dates
    sourced: list[tuple[str, Any]] = [
        (f"constants.{i}.periods.{j}", p)
        for i, c in enumerate(skill.constants)
        for j, p in enumerate(c.periods)
    ]
    for i, f in enumerate(skill.formulas):
        sourced += [(f"formulas.{i}.brackets.{j}", p) for j, p in enumerate(f.brackets)]
        sourced += [(f"formulas.{i}.table.{j}", p) for j, p in enumerate(f.table)]
    for where, p in sourced:
        if not is_official(str(p.source.url)):
            errors.append(
                Problem(
                    where=f"{where}.source.url",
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
        if path.startswith("summary."):
            text = _PLACEHOLDER.sub("", text)
        for issue in scan_text(text):
            errors.append(Problem(where=path, message=issue))
    for where, p in sourced:
        for issue in scan_text(f"{p.source.institution} {p.source.title} {p.source.licence or ''}"):
            errors.append(Problem(where=f"{where}.source", message=issue))

    outcomes = run_tests_of(skill, today) if run_tests and not errors else []
    errors += [
        Problem(where=f"tests.{o.name}", message=o.error or "unexpected result")
        for o in outcomes
        if not o.ok
    ]
    return Report(ok=not errors, errors=errors, warnings=warnings, tests=outcomes)


# --------------------------------------------------------------------------- build


def input_schema(skill: Computation) -> dict[str, Any]:
    props: dict[str, Any] = {}
    required = []
    for f in skill.inputs:
        prop: dict[str, Any] = {"title": f.label.get("en")}
        if f.help:
            prop["description"] = f.help.get("en")
        if f.type in ("number", "integer", "boolean"):
            prop["type"] = f.type
        elif f.type == "choice":
            prop["type"] = "string"
            prop["enum"] = [c.value for c in f.choices]
        elif f.type == "canton":
            prop["type"] = "string"
            prop["enum"] = list(CANTON_CODES)
        elif f.type == "postcode":
            prop["type"] = "integer"
            prop["minimum"] = 1000
            prop["maximum"] = 9999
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
        "result": {"type": ["number", "null"]},
        "display": {"type": "string"},
        "results": {"type": "array", "minItems": 1},
        "rules": {"type": "array"},
        "on": {"type": "string", "format": "date"},
    },
}


def _checked_on(skill: Computation) -> dt.date:
    return skill.checked_on if isinstance(skill, CommunitySkill) else _today()


def tool_input(
    skill: Computation, values: Any = "${inputs}", checked_on: dt.date | None = None
) -> dict[str, Any]:
    """What the skill's workflow passes to `formula.evaluate`."""
    out: dict[str, Any] = {
        "values": values,
        "constants": [
            {
                "name": c.name,
                "label": c.label.get("en"),
                "unit": c.unit,
                "periods": [p.model_dump(mode="json", exclude_none=True) for p in c.periods],
            }
            for c in skill.constants
        ],
        "formulas": [f.spec() for f in skill.formulas],
        "checked_on": (checked_on or _checked_on(skill)).isoformat(),
    }
    keys = {i.name: i.type for i in skill.inputs if i.type in ("choice", "canton", "postcode")}
    if keys:
        out["keys"] = keys
    dates = [i.name for i in skill.inputs if i.type == "date"]
    if dates:
        out["dates"] = dates
    if skill.messages:
        out["messages"] = [
            m.model_dump(mode="json", exclude={"text"}) | {"text": dict(m.text.items())}
            for m in skill.messages
        ]
    if skill.summary:
        out["summary"] = dict(skill.summary.items())
    if skill.main:
        out["main"] = skill.main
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
3. Say that this is a community skill, not reviewed by the Heipy team unless its trust
   level says so. Do not give tax, legal or financial advice.
4. Answer in the language of the user's request when it is provided; otherwise in English.
"""


def build(skill: CommunitySkill) -> dict[str, str]:
    """The Agent Skill files of a community skill (relative path -> text)."""
    keywords = " ".join(sorted({w for _, text in skill.title.items() for w in text.split()}))
    frontmatter = {
        "name": skill.name,
        "description": skill.description.get("en"),
        "license": "Apache-2.0",
        "metadata": {
            "title": skill.title.get("en"),
            "version": skill.version,
            "category": skill.category,
            "level": "workflow",
            "trust": skill.trust,
            "owner": skill.owner,
            "checked_on": skill.checked_on.isoformat(),
            "review_by": skill.review_by.isoformat(),
            "keywords": keywords,
            "source_format": f"heipy-community/{FORMAT}",
        },
    }
    skill_md = (
        "---\n"
        + yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True, width=1000)
        + "---\n\n"
        + SKILL_BODY.format(
            title=skill.title.get("en"),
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
            label = f.label.get(lang)
            fields[f.name] = {"label": label, "description": f.help.get(lang)} if f.help else label
        choices = {c.value: c.label.get(lang) for f in skill.inputs for c in f.choices}
        if any(f.type == "canton" for f in skill.inputs):
            choices |= _canton_names(lang)
        translations[lang] = {
            "title": skill.title.get(lang),
            "description": skill.description.get(lang),
            "fields": fields,
        } | ({"choices": choices} if choices else {})
    header = f"# Generated from community/{skill.name}.yaml by heipy.community. Do not edit.\n"
    return {
        "SKILL.md": skill_md,
        "skill.yaml": header + yaml.safe_dump(spec, sort_keys=False, allow_unicode=True),
        "translations.yaml": header
        + yaml.safe_dump(translations, sort_keys=False, allow_unicode=True),
    }


def _canton_names(lang: str) -> dict[str, str]:
    from heipy import territory

    cantons = territory.data().cantons
    return {code: cantons[code].name(lang) if code in cantons else code for code in CANTON_CODES}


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
    return Path(tempfile.mkdtemp(prefix="heipy-community-"))


# --------------------------------------------------------------------------- tests


def _defaults(skill: Computation, values: dict[str, Any]) -> dict[str, Any]:
    out = {f.name: f.default for f in skill.inputs if f.default is not None}
    return out | values


def _same(got: float | str, expected: float | str, tolerance: float) -> bool:
    if isinstance(got, str) or isinstance(expected, str):
        return str(got) == str(expected)[:10]
    return abs(Fraction(str(got)) - Fraction(str(expected))) <= Fraction(str(tolerance))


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
        except (HeipyError, ValidationError, ValueError) as exc:
            outcomes.append(TestOutcome(name=case.name, ok=False, error=str(exc)[:300]))
            continue
        got: dict[str, float | str] = {
            line.name: line.date.isoformat() if line.date else float(line.value or 0)
            for line in result.results
        }
        wrong = [n for n, v in case.expect.items() if not _same(got[n], v, case.tolerance)]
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


_PREVIEW_SOURCE = {"url": "https://www.admin.ch/"}


def _filled(text: Any) -> str:
    return str(text) if isinstance(text, str) and len(text.strip()) >= 2 else "(source)"


def _lenient(value: Any) -> Any:
    """A copy of a draft that a preview can run while it is being written: missing labels
    and sources are filled with placeholders (the check still requires the real ones)."""
    if isinstance(value, list):
        return [_lenient(v) for v in value]
    if not isinstance(value, dict):
        return value
    out = {k: _lenient(v) for k, v in value.items()}
    if "name" in out and "label" in out:
        label = out["label"] if isinstance(out["label"], dict) else {}
        if not any(isinstance(v, str) and v.strip() for v in label.values()):
            out["label"] = {"en": str(out["name"])}
    if "source" in out and isinstance(out["source"], dict):
        src = out["source"]
        url = str(src.get("url") or "")
        out["source"] = {
            "url": url if url.startswith("https://") else _PREVIEW_SOURCE["url"],
            "institution": _filled(src.get("institution")),
            "title": _filled(src.get("title")),
        }
    return out


def preview(data: Any, values: Any, *, today: dt.date | None = None) -> dict[str, Any]:
    """Run the computing part of a draft on one set of values, as the Skill Creator's
    "Try it" does: the result of every step, the messages and the summary, or what is
    missing. No model, no network; the same two evaluations as the skill's workflow."""
    today = today or _today()
    try:
        comp = Computation.model_validate(_lenient(data))
    except ValidationError as exc:
        return {"ok": False, "errors": [p.model_dump() for p in _schema_problems(exc)]}
    if not isinstance(values, dict):
        values = {}
    values = _defaults(comp, {k: v for k, v in values.items() if v not in (None, "")})
    validator = Draft202012Validator(input_schema(comp))
    problems = [
        Problem(where=".".join(str(p) for p in e.absolute_path) or "inputs", message=e.message)
        for e in validator.iter_errors(values)
    ]
    if problems:
        return {"ok": False, "errors": [p.model_dump() for p in problems]}
    try:
        params = FormulaInput.model_validate(tool_input(comp, values, today))
        result = evaluate_on(params, today)
        verification = verify_formulas(VerifyInput(request=params, computed=result))
    except (HeipyError, ValidationError, ValueError, ArithmeticError) as exc:
        return {"ok": False, "errors": [{"where": "", "message": str(exc)[:300]}]}
    return {
        "ok": True,
        "result": result.model_dump(mode="json"),
        "verified": verification.consistent,
    }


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
        "# Heipy community skill. Written with the Skill Creator; see docs/community-skills.md\n"
        + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)
    )


def proposal(
    skill: CommunitySkill, *, repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH
) -> dict[str, Any]:
    """Where to send a draft: the file path and a GitHub "new file" link with the content.

    GitHub opens its editor with the file filled in; people without write access get a fork
    and a pull request. Nothing passes through a Heipy server or token."""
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
