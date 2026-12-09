"""Benchmark results for the Benchmark page, read from the committed run summaries.

Every `summary.json` under the benchmarks directory (written by `heipy bench run`) is
matched to a task set of `benchmarks/sets.yaml` by the SHA-256 of its task file. For each set
the page shows, per model and mode, the latest complete run. Only summaries are read: the
per-task rows of a held-out run are never needed. Summaries written before the runner
classified outcomes (silent errors) are completed from their `results.jsonl` when present.

Nothing here calls a model: counting, rates and intervals are plain arithmetic.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from heipy import bench

SETS_FILE = "sets.yaml"
MANIFEST = Path("v2") / "MANIFEST.json"
LANGS = ("fr", "de", "it", "en")
OUTCOMES = ("correct", "abstained", "silent_error", "error")


def text(value: Any, lang: str) -> str:
    if isinstance(value, dict):
        return str(value.get(lang) or value.get("en") or "")
    return str(value or "")


def _time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def file_sha256(path: Path) -> str:
    """Hash of a task file with LF line endings, as `heipy bench run` computes it."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """95 % Wilson score interval of a proportion (shown next to accuracy: small sets
    give wide intervals)."""
    if total <= 0:
        return (0.0, 0.0)
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


@dataclass(frozen=True)
class TaskSet:
    id: str
    order: int
    tasks: int
    hashes: frozenset[str]
    title: dict[str, str]
    note: dict[str, str]
    written: str | None = None
    changed_after: datetime | None = None


@dataclass(frozen=True)
class Group:
    """One model and mode of one run: the counts of `bench.summarize`."""

    run_id: str
    config: str
    model: str
    mode: str
    tasks: int
    outcomes: dict[str, int]
    cost: float
    currency: str | None
    by_category: dict[str, dict[str, int]]
    by_lang: dict[str, dict[str, int]]
    by_expect: dict[str, dict[str, int]]
    routing: dict[str, int] | None
    abstention_kind: dict[str, int] | None
    known: bool = True  # False: the summary predates outcome counting and has no rows

    @property
    def correct(self) -> int:
        return self.outcomes.get("correct", 0)

    def rate(self, outcome: str) -> float:
        return self.outcomes.get(outcome, 0) / self.tasks if self.tasks else 0.0

    @property
    def interval(self) -> tuple[float, float]:
        return wilson(self.correct, self.tasks)

    @property
    def with_heipy(self) -> bool:
        return self.mode != "bare"


@dataclass(frozen=True)
class Run:
    run_id: str
    started_at: datetime
    finished_at: datetime | None
    sha256: str
    set_id: str | None
    tasks: int
    data_mode: str | None
    heipy_version: str | None
    groups: tuple[Group, ...]
    independent: bool | None  # None: unknown set
    excluded: dict[str, str] | None = None
    budget_exhausted: tuple[str, ...] = ()


@dataclass
class Board:
    sets: list[TaskSet]
    runs: list[Run]
    models: dict[str, str] = field(default_factory=dict)

    def set(self, set_id: str) -> TaskSet | None:
        return next((s for s in self.sets if s.id == set_id), None)

    def runs_of(self, set_id: str | None) -> list[Run]:
        return [r for r in self.runs if r.set_id == set_id]

    def latest(self, set_id: str) -> list[Group]:
        """Per model and mode, the latest run that covered every task of the set. With no
        complete run, the partial run with the most tasks (then the latest). Excluded runs
        are skipped."""
        chosen: dict[tuple[str, str], Group] = {}
        task_set = self.set(set_id)
        size = task_set.tasks if task_set else 0
        for run in sorted(self.runs_of(set_id), key=lambda r: r.started_at):
            if run.excluded:
                continue
            for g in run.groups:
                key = (g.model, g.mode)
                old = chosen.get(key)
                if old is None or g.tasks >= size or (old.tasks < size and g.tasks >= old.tasks):
                    chosen[key] = g
        order = {"bare": 0, "heipy": 1, "explained": 2}
        models = list(self.models)  # the order of sets.yaml, then unknown models by id
        groups = list(chosen.values())
        return sorted(
            groups,
            key=lambda g: (
                models.index(g.model) if g.model in models else len(models),
                g.model,
                order.get(g.mode, 9),
            ),
        )

    def run(self, run_id: str) -> Run | None:
        return next((r for r in self.runs if r.run_id == run_id), None)

    def headline(self) -> TaskSet | None:
        """The first set (by `order`) that has results."""
        return next((s for s in self.sets if self.latest(s.id)), None)

    @property
    def updated(self) -> datetime | None:
        times = [r.finished_at or r.started_at for r in self.runs if r.set_id and not r.excluded]
        return max(times) if times else None


# ------------------------------------------------------------------ loading


def _outcome(row: dict[str, Any]) -> str:
    """Outcome of a row written before the runner classified outcomes (same rule as
    `bench.classify`, from the row alone)."""
    if row.get("status") == "error":
        return "error"
    if row.get("expected") is None:
        return "correct" if row.get("correct") else "silent_error"
    if row.get("value") is None:
        return "abstained"
    return "correct" if row.get("correct") else "silent_error"


def _complete(summary: dict[str, Any], folder: Path) -> dict[str, Any]:
    if all("outcomes" in g for g in summary.get("results", [])):
        return summary
    rows_file = folder / "results.jsonl"
    if not rows_file.is_file():
        return summary
    rows = []
    for line in rows_file.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            row.setdefault("outcome", _outcome(row))
            row.setdefault("latency_ms", 0.0)
            rows.append(row)
    meta = {k: v for k, v in summary.items() if k != "results"}
    return bench.summarize(rows, meta)


def _cells(raw: Any) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for name, cell in (raw or {}).items():
        out[str(name)] = {
            "tasks": int(cell.get("tasks", 0)),
            "correct": int(cell.get("correct", 0)),
        }
        if "silent_errors" in cell:
            out[str(name)]["silent_errors"] = int(cell["silent_errors"])
    return out


# Runs recorded before the project was renamed from Peritus to Heipy.
_LEGACY_MODES = {"peritus": "heipy"}


def _group(run_id: str, raw: dict[str, Any], configs: dict[str, Any]) -> Group:
    tasks = int(raw["tasks"])
    outcomes = {k: int(v) for k, v in (raw.get("outcomes") or {}).items()}
    known = bool(outcomes)
    if not known:  # no rows to classify from: only what the summary says
        outcomes = {"correct": int(raw.get("correct", 0)), "error": int(raw.get("errors", 0))}
    model = str((configs.get(raw["config"]) or {}).get("MODEL_ID") or raw["config"])
    kind = raw.get("abstention_kind")
    return Group(
        run_id=run_id,
        config=str(raw["config"]),
        model=model,
        mode=_LEGACY_MODES.get(str(raw["mode"]), str(raw["mode"])),
        tasks=tasks,
        outcomes=outcomes,
        cost=float(raw.get("cost") or 0.0),
        currency=raw.get("currency"),
        by_category=_cells(raw.get("by_category")),
        by_lang=_cells(raw.get("by_lang")),
        by_expect=_cells(raw.get("by_expect")),
        routing=raw.get("routing") or None,
        abstention_kind=kind if kind and kind.get("checked") else None,
        known=known,
    )


def _sets(root: Path, data: dict[str, Any]) -> list[TaskSet]:
    manifest_file = root / MANIFEST
    manifest = (
        json.loads(manifest_file.read_text(encoding="utf-8")) if manifest_file.is_file() else {}
    )
    out = []
    for raw in data.get("sets") or []:
        hashes = set(raw.get("sha256") or [])
        if raw.get("file"):
            path = root.parent / raw["file"]
            if path.is_file():
                hashes.add(file_sha256(path))
        if raw.get("manifest_split"):
            split = (manifest.get("splits") or {}).get(raw["manifest_split"]) or {}
            if split.get("sha256"):
                hashes.add(split["sha256"])
        out.append(
            TaskSet(
                id=raw["id"],
                order=int(raw.get("order", 99)),
                tasks=int(raw["tasks"]),
                hashes=frozenset(hashes),
                title=dict(raw.get("title") or {}),
                note=dict(raw.get("note") or {}),
                written=raw.get("written"),
                changed_after=_time(raw.get("changed_after")),
            )
        )
    return sorted(out, key=lambda s: s.order)


def load(root: Path) -> Board:
    """Read `sets.yaml` and every `summary.json` under `root` (the benchmarks directory).
    A missing directory gives an empty board."""
    if not root.is_dir():
        return Board([], [])
    sets_file = root / SETS_FILE
    data = yaml.safe_load(sets_file.read_text(encoding="utf-8")) if sets_file.is_file() else {}
    data = data or {}
    sets = _sets(root, data)
    by_hash = {h: s for s in sets for h in s.hashes}
    notes = data.get("runs") or {}
    runs = []
    for path in sorted(root.rglob("summary.json")):
        summary = _complete(json.loads(path.read_text(encoding="utf-8")), path.parent)
        run_id = str(summary.get("run_id") or path.parent.name)
        started = _time(summary.get("started_at")) or datetime.fromtimestamp(0, UTC)
        sha = str(summary.get("task_file_sha256") or "")
        task_set = by_hash.get(sha)
        independent = None
        if task_set is not None:
            independent = task_set.changed_after is None or started < task_set.changed_after
        note = notes.get(run_id) or {}
        configs = summary.get("configs") or {}
        runs.append(
            Run(
                run_id=run_id,
                started_at=started,
                finished_at=_time(summary.get("finished_at")),
                sha256=sha,
                set_id=task_set.id if task_set else None,
                tasks=int(summary.get("tasks") or 0),
                data_mode=summary.get("data_mode"),
                heipy_version=summary.get("heipy_version") or summary.get("peritus_version"),
                groups=tuple(_group(run_id, g, configs) for g in summary.get("results") or []),
                independent=independent,
                excluded=note.get("excluded"),
                budget_exhausted=tuple(summary.get("budget_exhausted") or ()),
            )
        )
    runs.sort(key=lambda r: r.started_at, reverse=True)
    models = {str(k): str(v) for k, v in (data.get("models") or {}).items()}
    return Board(sets, runs, models)


_cache: dict[Path, tuple[tuple[tuple[str, int], ...], Board]] = {}


def cached(root: Path) -> Board:
    """`load`, read again only when a summary or the sets file changes (a new committed
    run shows up without restarting the server)."""
    root = root.resolve()
    if root.is_dir():
        files = [root / SETS_FILE, root / MANIFEST, *root.rglob("summary.json")]
        stamp = tuple(sorted((str(p), p.stat().st_mtime_ns) for p in files if p.is_file()))
    else:
        stamp = ()
    hit = _cache.get(root)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    board = load(root)
    _cache[root] = (stamp, board)
    return board


def check(root: Path) -> list[str]:
    """Problems with the sets file: missing languages, sets without a hash, runs whose
    task file matches no set."""
    problems = []
    board = load(root)
    for s in board.sets:
        for lang in LANGS:
            if not s.title.get(lang) or not s.note.get(lang):
                problems.append(f"{s.id}: title or note missing in {lang}")
        if not s.hashes:
            problems.append(f"{s.id}: no task file hash")
    for run in board.runs:
        if run.set_id is None:
            problems.append(f"{run.run_id}: task file {run.sha256[:12]} matches no set")
        if run.excluded and any(not run.excluded.get(lang) for lang in LANGS):
            problems.append(f"{run.run_id}: exclusion reason missing a language")
        for g in run.groups:
            if g.model not in board.models:
                problems.append(f"{run.run_id}: no display name for model {g.model}")
    return sorted(set(problems))


__all__ = ["Board", "Group", "Run", "TaskSet", "cached", "check", "load", "text", "wilson"]
