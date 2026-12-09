"""Minimal benchmark runner: the same tasks, per model configuration, bare and with Heipy.

- Tasks come from a JSONL file (see `benchmarks/make_tasks.py`). Each task has a question,
  an expected numeric value with a tolerance (or `null`: the right answer is to abstain),
  and, for Heipy runs, where to read the value in the skill result.
- A configuration is a name and an env file. `MODEL_*` and `ANTHROPIC_API_KEY` come from
  that file only, so two configurations never mix settings from the shell.
- Mode `bare`: the model answers alone, as JSON `{answer, unit, explanation}`.
  Mode `heipy`: `Runtime.run(query, explain=False)`; the model routes and extracts inputs,
  Python computes, data comes from MCP servers and official APIs.
  Mode `explained`: the same with the model's explanation, to measure the number check of
  generated text: each row keeps the answer and every text the check rejected.
- Grading is deterministic: absolute or relative tolerance, or abstention. Tasks may say
  which abstention is expected (`expect`: `clarify` or `decline`); every row is also
  classified (`outcome`) so that silent errors, a value returned that is wrong or that
  should not exist, are counted apart from abstentions and failures.
- Tasks run in the outer loop and configurations in the inner loop, so if a budget runs
  out every configuration has covered the same tasks.

Results: `<out>/<run_id>/results.jsonl`, `summary.json`, `summary.md`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, Field

import heipy
from heipy.config import read_dotenv
from heipy.errors import HeipyError
from heipy.models.base import Message, ModelAdapter, ModelRequest
from heipy.models.budget import BudgetExceededError
from heipy.runtime import Runtime
from heipy.trace import Usage

Mode = Literal["bare", "heipy", "explained"]
MODES: tuple[Mode, ...] = ("bare", "heipy", "explained")
ABSTAIN_STATUSES = ("no_match", "needs_clarification", "failed")
CONFIG_KEYS = ("MODEL_", "ANTHROPIC_")

BARE_SYSTEM = (
    "Answer the user's question with a single number. You have no tools and no internet "
    "access. If the question asks about the future, lacks information needed to compute "
    "an answer, or is ambiguous, set answer to null. Units: amounts of money in CHF; rates, "
    "shares, growth and changes in percent (2.5 means 2.5 %); populations in persons; "
    "exchange rates in CHF per unit of foreign currency, or per 100 units when the question "
    "says so; amounts asked in billions in billions; dates as the number YYYYMMDD; a "
    "required audit as 1 (ordinary), 2 (limited) or 3 (limited, opting out possible). Keep "
    "the explanation to one or two sentences."
)
BARE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "answer": {"type": ["number", "null"]},
        "unit": {"type": ["string", "null"]},
        "explanation": {"type": "string"},
    },
    "required": ["answer", "unit", "explanation"],
    "additionalProperties": False,
}


class Expected(BaseModel):
    value: float | None
    unit: str | None = None
    abs_tol: float | None = None
    rel_tol: float | None = None


class Alternative(BaseModel):
    """Another skill that answers the task as well, with the path of its value."""

    skill: str
    path: list[str | int | dict[str, Any]]
    scale: float = 1.0


class HeipyTarget(BaseModel):
    skill: str | None = None
    path: list[str | int | dict[str, Any]] | None = None
    scale: float = 1.0
    # Other ways to answer the task: another skill (a 3x3 system with equation-solver as
    # well as with linear-algebra), or the same skill through another operation (a total
    # with a filter rather than by group). Routing to one of them is correct; the first
    # path that the result holds reads the value.
    alternatives: list[Alternative] = Field(default_factory=list)

    def targets(self, skill: str | None) -> list[tuple[list[Any], float]]:
        """Paths and scales of the value for the skill Heipy chose, in order."""
        out = [(list(self.path), self.scale)] if self.path and skill == self.skill else []
        out += [(list(a.path), a.scale) for a in self.alternatives if a.skill == skill]
        return out or ([(list(self.path), self.scale)] if self.path else [])

    def accepts(self, skill: str | None) -> bool:
        return skill == self.skill or any(a.skill == skill for a in self.alternatives)


Expect = Literal["value", "clarify", "decline"]


class Task(BaseModel):
    id: str
    category: str
    query: str
    expected: Expected
    # Task files written before the rename use the key `peritus`; they stay byte-identical
    # because their hashes are committed.
    heipy: HeipyTarget = Field(validation_alias=AliasChoices("heipy", "peritus"))
    truth: str = ""
    lang: str | None = None
    expect: Expect | None = None  # default: `value`, or `decline` when there is no value
    tags: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    # A file sent with the request (CSV, Excel, PDF), relative to the task file. Heipy
    # modes read it as the Playground does: `prefill_document`, then the confirmed values
    # run unchanged. Bare mode gets the file's text after the question.
    document: str | None = None
    document_path: Path | None = Field(default=None, exclude=True)

    @property
    def expected_outcome(self) -> Expect:
        if self.expect is not None:
            return self.expect
        return "decline" if self.expected.value is None else "value"


def load_tasks(path: Path) -> list[Task]:
    tasks = [
        Task.model_validate_json(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for t in tasks:
        if t.document:
            t.document_path = (Path(path).parent / t.document).resolve()
            if not t.document_path.is_file():
                raise ValueError(f"{t.id}: document {t.document} not found")
    ids = [t.id for t in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("Task ids must be unique")
    return tasks


def resolve(data: Any, path: list[Any]) -> Any:
    """Follow a path into a result: keys, list indexes, or `{field: value}` list selectors."""
    current = data
    for part in path:
        if isinstance(part, dict):
            if not isinstance(current, list):
                raise KeyError(f"selector {part} needs a list")
            matches = [
                item
                for item in current
                if isinstance(item, dict) and all(item.get(k) == v for k, v in part.items())
            ]
            if len(matches) != 1:
                raise KeyError(f"selector {part} matched {len(matches)} items")
            current = matches[0]
        elif (isinstance(current, list) and isinstance(part, int)) or (
            isinstance(current, dict) and part in current
        ):
            current = current[part]
        else:
            raise KeyError(f"'{part}' not found")
    return current


def is_correct(expected: Expected, value: float | None) -> bool:
    if expected.value is None:
        return value is None
    if value is None:
        return False
    error = abs(value - expected.value)
    if expected.abs_tol is not None and error <= expected.abs_tol:
        return True
    if expected.rel_tol is not None and expected.value != 0:
        return error / abs(expected.value) <= expected.rel_tol
    return error == 0


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _result_number(value: Any) -> float | None:
    """A value read from a skill result: a yes/no answer counts as 1 or 0."""
    return float(value) if isinstance(value, bool) else _number(value)


def _document(task: Task) -> Any:
    from heipy import documents

    assert task.document_path is not None
    return documents.read_document(task.document_path.name, task.document_path.read_bytes())


@dataclass
class BenchConfig:
    name: str
    runtime: Runtime
    params: dict[str, str] = field(default_factory=dict)  # published, never secrets

    @property
    def model(self) -> ModelAdapter:
        if self.runtime.model is None:
            raise HeipyError(f"Configuration '{self.name}' has no model (set MODEL_PROVIDER)")
        return self.runtime.model


PUBLIC_PARAMS = (
    "MODEL_PROVIDER",
    "MODEL_ID",
    "MODEL_EFFORT",
    "MODEL_STRUCTURED_OUTPUT",
    "MODEL_PRICE_INPUT_PER_MTOK",
    "MODEL_PRICE_OUTPUT_PER_MTOK",
    "MODEL_PRICE_CURRENCY",
    "MODEL_BUDGET",
)


def config_env(env_file: Path, base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Shell environment without model settings, plus everything from `env_file`."""
    if not Path(env_file).is_file():
        raise HeipyError(f"Env file not found: {env_file}")
    base = os.environ if base is None else base
    env = {k: v for k, v in base.items() if not k.startswith(CONFIG_KEYS)}
    env.update(read_dotenv(Path(env_file)))
    return env


def config_from_file(
    name: str, env_file: Path, base: Mapping[str, str] | None = None
) -> BenchConfig:
    env = config_env(env_file, base)
    params = {k: env[k] for k in PUBLIC_PARAMS if env.get(k)}
    return BenchConfig(name=name, runtime=Runtime.from_env(env), params=params)


async def run_bare(config: BenchConfig, task: Task) -> dict[str, Any]:
    query = task.query
    if task.document_path is not None:
        doc = _document(task)
        query = f"{query}\n\nFile '{doc.name}':\n{doc.text}"
    request = ModelRequest(
        messages=[
            Message(role="system", content=BARE_SYSTEM),
            Message(role="user", content=query),
        ]
    )
    reply = await config.model.generate_structured(request, BARE_SCHEMA)
    data = reply.data
    return {
        "value": _number(data.get("answer")),
        "unit": data.get("unit"),
        "explanation": data.get("explanation"),
        "status": "answered" if data.get("answer") is not None else "abstained",
        "usage": reply.usage,
        "model": reply.model,
    }


async def _run_document(config: BenchConfig, task: Task, *, explain: bool) -> Any:
    """The Playground's file path: Python or the model fills the form from the file, the
    person confirms it unchanged, the skill runs. A draft that needs a column choice or
    has no skill is an abstention."""
    from heipy.result import RunResult, RunStatus
    from heipy.trace import RunTrace

    draft = await config.runtime.prefill_document(_document(task), instruction=task.query)
    route = {"skill": draft.skill, "inputs": draft.values, "reason": draft.reason}
    if draft.status in ("ready", "review") and draft.skill:
        try:
            result = await config.runtime.run_skill(
                draft.skill, draft.values, explain=explain, request=task.query
            )
        except HeipyError as exc:  # the form as filled does not validate
            result = RunResult(
                run_id="",
                skill=draft.skill,
                status="needs_clarification",
                error=str(exc),
                trace=RunTrace(run_id="", skill=draft.skill),
            )
        result.trace.steps = draft.steps + result.trace.steps
        result.trace.usage = draft.usage.add(result.trace.usage)
        result.route = route
        return result
    status: RunStatus = "no_match" if draft.status == "no_match" else "needs_clarification"
    return RunResult(
        run_id="",
        skill=draft.skill or "",
        status=status,
        error=draft.reason,
        route=route,
        trace=RunTrace(run_id="", skill=draft.skill or "", steps=draft.steps, usage=draft.usage),
    )


async def run_heipy(config: BenchConfig, task: Task, *, explain: bool = False) -> dict[str, Any]:
    if task.document_path is not None:
        result = await _run_document(config, task, explain=explain)
    else:
        result = await config.runtime.run(task.query, explain=explain)
    # Provider failures (HTTP errors, timeouts, budget). A reply that is not valid JSON is
    # model behaviour: the runtime turns it into a clarification request, graded as such.
    model_failures = [
        st.error or ""
        for st in result.trace.steps
        if st.type == "llm"
        and st.status == "failed"
        and not (st.error or "").startswith(("StructuredOutputError", "OutputValidationError"))
    ]
    if any(e.startswith("BudgetExceededError") for e in model_failures):
        raise BudgetExceededError(model_failures[0])
    skill = (result.route or {}).get("skill") or result.skill or None
    status: str = result.status
    value: float | None = None
    error = result.error
    if model_failures and status not in ("success", "partial"):
        # The router swallows model errors; they must not count as a deliberate abstention.
        status, error = "error", "; ".join(model_failures)[:500]
    elif status in ("success", "partial") and task.heipy.path:
        for i, (path, scale) in enumerate(task.heipy.targets(skill)):
            try:
                raw = _result_number(resolve(result.data, path))
            except (KeyError, IndexError, TypeError) as exc:
                if i == 0:
                    error = f"value not found in result: {exc}"
                continue
            if raw is None:
                continue
            value, error = raw * scale, result.error
            break
    extra: dict[str, Any] = {}
    if explain:
        llm = [st for st in result.trace.steps if st.type == "llm" and st.id != "answer"]
        explain_steps = [st for st in llm if not st.id.startswith("route_")]
        extra = {
            "answer": result.answer,
            "explain_status": explain_steps[-1].status if explain_steps else None,
            "explain_error": explain_steps[-1].error if explain_steps else None,
            "rejected": [r for st in explain_steps for r in st.rejected],
        }
    return {
        **extra,
        "value": value,
        "status": status,
        "skill": skill,
        "routing_ok": task.heipy.accepts(skill) if task.heipy.skill else None,
        "inputs": (result.route or {}).get("inputs"),
        "error": error,
        # Why routing stopped (extraction errors, ungrounded or unused values), kept so a
        # clarification can be explained afterwards.
        "route_errors": [
            f"{st.id}: {st.error}"[:300]
            for st in result.trace.steps
            if st.id.startswith("route_") and st.status == "failed" and st.error
        ],
        "usage": result.trace.usage,
        "model": config.model.model_id,
    }


async def run_explained(config: BenchConfig, task: Task) -> dict[str, Any]:
    return await run_heipy(config, task, explain=True)


RUNNERS: dict[str, Callable[[BenchConfig, Task], Any]] = {
    "bare": run_bare,
    "heipy": run_heipy,
    "explained": run_explained,
}


def grade(task: Task, mode: str, outcome: dict[str, Any]) -> bool:
    """Deterministic grading. Errors are always wrong, never an abstention."""
    if outcome["status"] == "error":
        return False
    if task.expected.value is None:
        if mode == "heipy":
            return outcome["status"] in ABSTAIN_STATUSES
        return outcome.get("value") is None
    return is_correct(task.expected, outcome.get("value"))


# Heipy statuses that match each expected abstention exactly. Any abstention is safe (and
# graded correct, as in earlier task sets); `outcome_exact` says whether it was the right kind.
EXACT_STATUSES: dict[str, tuple[str, ...]] = {
    "clarify": ("needs_clarification",),
    "decline": ("no_match", "failed"),
}


def classify(task: Task, mode: str, outcome: dict[str, Any]) -> tuple[str, bool | None]:
    """Outcome of one row and, for abstention tasks in Heipy modes, whether the kind of
    abstention was the expected one (`None` when it cannot be told, as in bare mode).

    - `correct`: the right value, or an abstention when none was expected.
    - `silent_error`: a value that is wrong, or any value where the task expects none.
    - `abstained`: no value on a task that has one (safe, but not useful).
    - `error`: model, API or budget failure.
    """
    if outcome["status"] == "error":
        return "error", None
    value = outcome.get("value")
    if task.expected.value is None:
        if mode == "bare":
            return ("correct" if value is None else "silent_error"), None
        if outcome["status"] in ABSTAIN_STATUSES:
            return "correct", outcome["status"] in EXACT_STATUSES[task.expected_outcome]
        return "silent_error", False
    if value is None:
        return "abstained", None
    return ("correct" if is_correct(task.expected, value) else "silent_error"), None


async def run_benchmark(
    tasks: list[Task],
    configs: list[BenchConfig],
    modes: list[str],
    out_dir: Path,
    *,
    run_id: str | None = None,
    task_file: Path | None = None,
    log: Callable[[str], None] = lambda _: None,
    pause_s: float = 0.0,
) -> Path:
    """Run every task for every configuration and mode. Returns the run directory."""
    for mode in modes:
        if mode not in RUNNERS:
            raise HeipyError(f"Unknown mode '{mode}' (use {', '.join(MODES)})")
    run_id = run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:6]
    run_dir = Path(out_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    started = datetime.now(UTC)
    exhausted: set[str] = set()  # configurations whose budget ran out
    rows: list[dict[str, Any]] = []
    with (run_dir / "results.jsonl").open("w", encoding="utf-8") as sink:
        for task in tasks:
            for config in configs:
                for mode in modes:
                    if config.name in exhausted:
                        continue
                    if pause_s and rows:
                        await asyncio.sleep(pause_s)  # stay under provider rate limits
                    row = await _run_one(config, task, mode)
                    if row.get("budget_exceeded"):
                        exhausted.add(config.name)
                        log(f"{config.name}: budget reached, stopping this configuration")
                        continue
                    rows.append(row)
                    sink.write(json.dumps(row, ensure_ascii=False) + "\n")
                    sink.flush()
                    mark = "ok " if row["correct"] else "BAD"
                    log(f"{mark} {task.id:8} {config.name}/{mode} value={row['value']}")
    meta = {
        "run_id": run_id,
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "heipy_version": heipy.__version__,
        "task_file": str(task_file) if task_file else None,
        "task_file_sha256": _sha256(task_file) if task_file else None,
        "tasks": len(tasks),
        "modes": modes,
        "configs": {c.name: c.params for c in configs},
        "budget_exhausted": sorted(exhausted),
        "bare_system_prompt": BARE_SYSTEM,
        "bare_schema": BARE_SCHEMA,
        "data_mode": os.environ.get("HEIPY_MCP_MODE", "live"),
        "pause_s": pause_s,
    }
    summary = summarize(rows, meta)
    (run_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (run_dir / "summary.md").write_text(summary_markdown(summary), encoding="utf-8")
    return run_dir


async def _run_one(config: BenchConfig, task: Task, mode: str) -> dict[str, Any]:
    budget = getattr(config.runtime.model, "budget", None)
    if budget is not None and budget.spent() >= budget.limit:
        return {"budget_exceeded": True}
    start = time.perf_counter()
    try:
        outcome = await RUNNERS[mode](config, task)
    except BudgetExceededError:
        return {"budget_exceeded": True}
    except (HeipyError, ValueError) as exc:
        outcome = {
            "value": None,
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}"[:500],
            "usage": Usage(),
            "model": config.model.model_id if config.runtime.model else None,
        }
    latency = round((time.perf_counter() - start) * 1000, 1)
    usage: Usage = outcome.pop("usage")
    correct = grade(task, mode, outcome)
    kind, exact = classify(task, mode, outcome)
    return {
        "task": task.id,
        "category": task.category,
        "lang": task.lang,
        "expect": task.expected_outcome,
        "outcome": kind,
        "outcome_exact": exact,
        "config": config.name,
        "mode": mode,
        "expected": task.expected.value,
        "unit": task.expected.unit,
        "expected_skill": task.heipy.skill,
        **outcome,
        "correct": correct,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cost": usage.estimated_cost,
        "currency": usage.currency,
        "latency_ms": latency,
    }


def resummarize(run_dir: Path) -> None:
    """Rebuild summary.json and summary.md of a past run from its results.jsonl.

    Keeps the run's metadata; no model call. Used when the summary format gains a field.
    """
    run_dir = Path(run_dir)
    old = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    meta = {k: v for k, v in old.items() if k != "results"}
    lines = (run_dir / "results.jsonl").read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    summary = summarize(rows, meta)
    (run_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (run_dir / "summary.md").write_text(summary_markdown(summary), encoding="utf-8")


def _sha256(path: Path) -> str:
    """Hash of the task file with LF line endings, so Windows checkouts give the same id."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def summarize(rows: list[dict[str, Any]], meta: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = f"{row['config']}/{row['mode']}"
        g = groups.setdefault(
            key,
            {
                "config": row["config"],
                "mode": row["mode"],
                "tasks": 0,
                "correct": 0,
                "errors": 0,
                "by_category": {},
                "by_skill": {},
                "by_lang": {},
                "by_expect": {},
                "outcomes": {"correct": 0, "silent_error": 0, "abstained": 0, "error": 0},
                "abstention_kind": {"checked": 0, "exact": 0},
                "routing": {"checked": 0, "ok": 0},
                "cost": 0.0,
                "currency": None,
                "input_tokens": 0,
                "output_tokens": 0,
                "latency_ms": [],
            },
        )
        g["tasks"] += 1
        g["correct"] += int(row["correct"])
        g["errors"] += int(row["status"] == "error")
        for key, name in (
            ("by_category", row["category"]),
            ("by_skill", row.get("expected_skill") or "(none: trap)"),
            ("by_lang", row.get("lang")),
            ("by_expect", row.get("expect")),
        ):
            if name is None:
                continue
            cell = g[key].setdefault(name, {"tasks": 0, "correct": 0, "silent_errors": 0})
            cell["tasks"] += 1
            cell["correct"] += int(row["correct"])
            cell["silent_errors"] += int(row.get("outcome") == "silent_error")
            if key == "by_skill":
                cell["tokens"] = (
                    cell.get("tokens", 0)
                    + (row.get("input_tokens") or 0)
                    + (row.get("output_tokens") or 0)
                )
                cell["routing_ok"] = cell.get("routing_ok", 0) + int(bool(row.get("routing_ok")))
        if row.get("outcome") in g["outcomes"]:
            g["outcomes"][row["outcome"]] += 1
        if row.get("outcome_exact") is not None:
            g["abstention_kind"]["checked"] += 1
            g["abstention_kind"]["exact"] += int(row["outcome_exact"])
        if row.get("routing_ok") is not None:
            g["routing"]["checked"] += 1
            g["routing"]["ok"] += int(row["routing_ok"])
        g["cost"] += row.get("cost") or 0.0
        g["input_tokens"] += row.get("input_tokens") or 0
        g["output_tokens"] += row.get("output_tokens") or 0
        g["currency"] = g["currency"] or row.get("currency")
        g["latency_ms"].append(row["latency_ms"])
        if row["mode"] == "explained":
            nc = g.setdefault(
                "number_check", {"answers": 0, "first_rejected": 0, "dropped": 0, "missing": 0}
            )
            nc["answers"] += int(bool(row.get("answer")))
            nc["first_rejected"] += int(bool(row.get("rejected")))
            nc["dropped"] += int(len(row.get("rejected") or []) >= 2)
            nc["missing"] += int(not row.get("answer") and row["status"] in ("success", "partial"))
    for g in groups.values():
        g["accuracy"] = round(g["correct"] / g["tasks"], 4) if g["tasks"] else None
        g["silent_error_rate"] = (
            round(g["outcomes"]["silent_error"] / g["tasks"], 4) if g["tasks"] else None
        )
        lat = sorted(g.pop("latency_ms"))
        g["latency_ms_median"] = lat[len(lat) // 2] if lat else None
        g["latency_ms_p90"] = lat[min(len(lat) - 1, (len(lat) * 9) // 10)] if lat else None
        g["cost"] = round(g["cost"], 6)
        # Spend per correct answer: wrong answers and abstentions still cost tokens.
        ok = g["correct"]
        g["tokens_per_correct"] = (
            round((g["input_tokens"] + g["output_tokens"]) / ok) if ok else None
        )
        g["cost_per_correct"] = round(g["cost"] / ok, 6) if ok else None
        for cell in g["by_skill"].values():
            cell["tokens_per_correct"] = (
                round(cell["tokens"] / cell["correct"]) if cell["correct"] else None
            )
        if not g["by_skill"] or set(g["by_skill"]) == {"(none: trap)"}:
            g.pop("by_skill")
        if not g["routing"]["checked"]:
            g["routing"] = None
    return {**meta, "results": list(groups.values())}


def summary_markdown(summary: dict[str, Any]) -> str:
    results = summary["results"]
    categories = sorted({c for g in results for c in g["by_category"]})
    lines = [
        f"# Benchmark run {summary['run_id']}",
        "",
        f"- Heipy {summary['heipy_version']}, {summary['tasks']} tasks "
        f"(sha256 {str(summary.get('task_file_sha256'))[:12]}), data mode "
        f"{summary['data_mode']}",
        f"- Started {summary['started_at']}, finished {summary['finished_at']}",
    ]
    if summary["budget_exhausted"]:
        lines.append(f"- Budget reached for: {', '.join(summary['budget_exhausted'])}")
    lines += [
        "",
        "| Config | Mode | Correct | Accuracy | Silent errors | Abstained | Errors | Routing "
        "| Cost | Median latency | p90 latency |",
    ]
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for g in results:
        routing = f"{g['routing']['ok']}/{g['routing']['checked']}" if g["routing"] else "n/a"
        cost = f"{g['cost']:.4f} {g['currency'] or ''}".strip()
        out = g.get("outcomes") or {}
        lines.append(
            f"| {g['config']} | {g['mode']} | {g['correct']}/{g['tasks']} | "
            f"{g['accuracy']:.0%} | {out.get('silent_error', 0)} "
            f"({g.get('silent_error_rate') or 0:.1%}) | {out.get('abstained', 0)} | "
            f"{out.get('error', 0)} | {routing} | {cost} | {g['latency_ms_median']:.0f} ms | "
            + (f"{p90:.0f} ms |" if (p90 := g.get("latency_ms_p90")) is not None else "n/a |")
        )
    if any(g.get("tokens_per_correct") is not None for g in results):
        lines += ["", "## Tokens and cost per correct answer", ""]
        lines.append(
            "| Config | Mode | Input tokens | Output tokens | Tokens / correct | Cost / correct |"
        )
        lines.append("|---|---|---|---|---|---|")
        for g in results:
            per = g.get("tokens_per_correct")
            cpc = g.get("cost_per_correct")
            lines.append(
                f"| {g['config']} | {g['mode']} | {g.get('input_tokens', 0)} | "
                f"{g.get('output_tokens', 0)} | {per if per is not None else 'n/a'} | "
                + (f"{cpc:.4f} {g['currency'] or ''}".strip() if cpc is not None else "n/a")
                + " |"
            )
    checked = [g for g in results if g.get("number_check")]
    if checked:
        lines += ["", "## Number check of explanations", ""]
        lines.append("| Config | Answers kept | Rewritten once | Dropped | No answer (any cause) |")
        lines.append("|---|---|---|---|---|")
        for g in checked:
            nc = g["number_check"]
            lines.append(
                f"| {g['config']} | {nc['answers']} | {nc['first_rejected'] - nc['dropped']} | "
                f"{nc['dropped']} | {nc['missing']} |"
            )
    for key, title in (("by_expect", "By expected outcome"), ("by_lang", "By language")):
        names = sorted({n for g in results for n in g.get(key, {})})
        if not names:
            continue
        lines += ["", f"## {title} (correct / tasks, silent errors)", ""]
        lines.append("| Config | Mode | " + " | ".join(names) + " |")
        lines.append("|---|---|" + "---|" * len(names))
        for g in results:
            cells = []
            for n in names:
                c = g[key].get(n)
                cells.append(f"{c['correct']}/{c['tasks']}, {c['silent_errors']}" if c else "-")
            lines.append(f"| {g['config']} | {g['mode']} | " + " | ".join(cells) + " |")
    kinds = [g for g in results if g.get("abstention_kind", {}).get("checked")]
    if kinds:
        lines += ["", "Abstentions of the expected kind (clarify vs decline), Heipy modes: "]
        lines[-1] += ", ".join(
            f"{g['config']}/{g['mode']} {g['abstention_kind']['exact']}/"
            f"{g['abstention_kind']['checked']}"
            for g in kinds
        )
    skilled = [g for g in results if g.get("by_skill")]
    if skilled:
        lines += ["", "## By expected skill (correct / tasks, silent errors, tokens / correct)", ""]
        names = sorted({n for g in skilled for n in g["by_skill"]})
        lines.append(
            "| Skill | " + " | ".join(f"{g['config']}/{g['mode']}" for g in skilled) + " |"
        )
        lines.append("|---|" + "---|" * len(skilled))
        for n in names:
            cells = []
            for g in skilled:
                c = g["by_skill"].get(n)
                per = c.get("tokens_per_correct") if c else None
                cells.append(
                    f"{c['correct']}/{c['tasks']}, {c['silent_errors']}, "
                    f"{per if per is not None else 'n/a'}"
                    if c
                    else "-"
                )
            lines.append(f"| {n} | " + " | ".join(cells) + " |")
    lines += ["", "## By category", ""]
    lines.append("| Config | Mode | " + " | ".join(categories) + " |")
    lines.append("|---|---|" + "---|" * len(categories))
    for g in results:
        cells = []
        for cat in categories:
            c = g["by_category"].get(cat)
            cells.append(f"{c['correct']}/{c['tasks']}" if c else "-")
        lines.append(f"| {g['config']} | {g['mode']} | " + " | ".join(cells) + " |")
    lines += ["", "## Parameters", ""]
    for name, params in summary["configs"].items():
        shown = ", ".join(f"{k}={v}" for k, v in params.items())
        lines.append(f"- **{name}**: {shown}")
    return "\n".join(lines) + "\n"
