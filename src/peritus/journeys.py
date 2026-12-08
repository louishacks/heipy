"""Life journeys: predefined, ordered chains of existing skills ("I am moving house").

A journey is data, not code: `data/journeys/journeys.yaml` lists its steps (a skill, an
optional operation, why the step matters, in fr/de/it/en). Nothing is orchestrated: the
web pages show each step's own calculator one after the other. `carry` names fields that
the browser fills from the same fields of earlier steps, for the person to confirm.

`check` returns the problems of a journey list against the loaded skills; the tests
require none.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from peritus import catalog
from peritus.skills import Skill

LANGS = ("fr", "de", "it", "en")
JOURNEYS_FILE = Path(__file__).parent / "data" / "journeys" / "journeys.yaml"
ID = r"^[a-z0-9]+(-[a-z0-9]+)*$"


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill: str
    operation: str | None = None
    why: dict[str, str]
    carry: list[str] = Field(default_factory=list)


class Journey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=ID)
    title: dict[str, str]
    intro: dict[str, str]
    steps: list[Step] = Field(min_length=2, max_length=8)

    def step_of(self, skill: str) -> int | None:
        """Index of the step that uses `skill`, or None."""
        return next((i for i, s in enumerate(self.steps) if s.skill == skill), None)


def text(values: dict[str, str], lang: str) -> str:
    return values.get(lang) or values["en"]


def load(path: Path = JOURNEYS_FILE) -> list[Journey]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    return [Journey.model_validate(item) for item in raw]


@lru_cache(maxsize=1)
def default() -> tuple[Journey, ...]:
    return tuple(load())


def _field_names(skill: Skill, operation: str | None) -> set[str]:
    return {f.name for f in catalog.form(skill, operation).fields}


def check(journeys: list[Journey] | tuple[Journey, ...], skills: dict[str, Skill]) -> list[str]:
    """Problems of `journeys` against `skills`: unknown skills, operations or fields,
    missing languages, duplicate ids or steps."""
    problems: list[str] = []
    ids = [j.id for j in journeys]
    problems += [
        f"duplicate journey id '{i}'" for i in sorted({i for i in ids if ids.count(i) > 1})
    ]
    for j in journeys:
        texts = [("title", j.title), ("intro", j.intro)] + [
            (f"step {n + 1} why", s.why) for n, s in enumerate(j.steps)
        ]
        for name, values in texts:
            missing = [lang for lang in LANGS if not values.get(lang, "").strip()]
            if missing:
                problems.append(f"{j.id}: {name} lacks {', '.join(missing)}")
        names = [s.skill for s in j.steps]
        if len(set(names)) != len(names):
            problems.append(f"{j.id}: a skill appears twice")
        seen: set[str] = set()
        for n, step in enumerate(j.steps, start=1):
            skill = skills.get(step.skill)
            if skill is None:
                problems.append(f"{j.id}: step {n} uses unknown skill '{step.skill}'")
                continue
            try:
                fields = _field_names(skill, step.operation)
            except KeyError:
                problems.append(f"{j.id}: step {n} has unknown operation '{step.operation}'")
                continue
            for name in step.carry:
                if name not in fields:
                    problems.append(f"{j.id}: step {n} carries '{name}', not a field of it")
                elif name not in seen:
                    problems.append(f"{j.id}: step {n} carries '{name}', no earlier step has it")
            seen |= fields
    return problems


__all__ = ["Journey", "Step", "check", "default", "load", "text"]
