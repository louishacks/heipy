"""Benchmark v2: the public dev split is frozen, well formed, and agrees with the skills.

The held-out split was kept outside Git until its first run (2026-12-08) and published after it,
as docs/benchmark-v2.md requires; its hash had been committed before the run.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from peritus import Runtime, SkillRegistry
from peritus.bench import load_tasks, resolve
from peritus.tools import default_registry

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "benchmarks" / "v2"
DEV = V2 / "dev.jsonl"
MANIFEST = json.loads((V2 / "MANIFEST.json").read_text(encoding="utf-8"))
ROWS = {r["id"]: r for r in map(json.loads, DEV.open(encoding="utf-8"))}
# Values come straight from the BFS and SNB APIs; the skills need live data to compare.
DATA_SKILLS = {
    "chf-exchange-rates",
    "swiss-demographics",
    "swiss-economic-indicators",
    "swiss-purchasing-power",
}


def test_dev_split_is_the_frozen_one() -> None:
    digest = hashlib.sha256(DEV.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert digest == MANIFEST["splits"]["dev"]["sha256"]
    assert len(ROWS) == MANIFEST["splits"]["dev"]["tasks"]


def test_heldout_split_is_the_frozen_one() -> None:
    """Published after its first run; its hash was committed before the run."""
    path = V2 / "heldout.jsonl"
    digest = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert digest == MANIFEST["splits"]["heldout"]["sha256"]
    assert len(load_tasks(path)) == MANIFEST["splits"]["heldout"]["tasks"]


def test_tasks_are_well_formed() -> None:
    tasks = load_tasks(DEV)
    langs = {t.lang for t in tasks}
    assert langs == {"fr", "de", "it", "en"}
    for t in tasks:
        assert t.expect in ("value", "clarify", "decline")
        assert t.truth
        if t.expect == "value":
            assert t.expected.value is not None and t.sources
            assert t.peritus.skill and t.peritus.path
            assert (ROOT / "skills" / t.peritus.skill / "SKILL.md").is_file()
        else:
            assert t.expected.value is None and t.peritus.skill is None and t.tags


CHECKED = sorted(
    i
    for i, r in ROWS.items()
    if r["expect"] == "value" and r["peritus"]["skill"] not in DATA_SKILLS
)


@pytest.mark.parametrize("task_id", CHECKED)
async def test_expected_values_match_the_skills(task_id: str) -> None:
    """Hand-written inputs, no model: the independent value and the skill must agree."""
    task = ROWS[task_id]
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    result = await rt.run_skill(task["peritus"]["skill"], task["qa_inputs"], explain=False)
    value = resolve(result.data, task["peritus"]["path"]) * task["peritus"]["scale"]
    assert value == pytest.approx(task["expected"]["value"], abs=task["expected"]["abs_tol"] + 1e-9)
