"""Peritus: the capability layer for Swiss AI.

Skills, deterministic tools and reproducible workflows for open models such as Apertus.
Independent project, not affiliated with the Swiss AI Initiative, Public AI or Infomaniak.
"""

from peritus.errors import PeritusError
from peritus.result import RunResult, Source, ValueKind
from peritus.runtime import Runtime
from peritus.skills import Skill, SkillRegistry, load_skill
from peritus.tools import ToolRegistry, default_registry

__version__ = "0.1.0.dev0"

__all__ = [
    "PeritusError",
    "RunResult",
    "Runtime",
    "Skill",
    "SkillRegistry",
    "Source",
    "ToolRegistry",
    "ValueKind",
    "default_registry",
    "load_skill",
]
