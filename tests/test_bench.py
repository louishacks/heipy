from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from peritus import Runtime, SkillRegistry
from peritus.bench import (
    BARE_SYSTEM,
    BenchConfig,
    Expected,
    Task,
    classify,
    config_env,
    is_correct,
    load_tasks,
    resolve,
    run_benchmark,
)
from peritus.cli import app
from peritus.errors import ModelError
from peritus.models import MockAdapter, Pricing
from peritus.models.base import ModelRequest
from peritus.models.budget import Budget, BudgetExceededError
from peritus.tools import default_registry

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
TASKS = ROOT / "benchmarks" / "tasks.jsonl"


def test_task_file_is_valid() -> None:
    tasks = load_tasks(TASKS)
    assert len(tasks) == 36
    by_cat: dict[str, int] = {}
    for t in tasks:
        by_cat[t.category] = by_cat.get(t.category, 0) + 1
        if t.expected.value is None:
            assert t.category == "abstain" and t.peritus.skill is None
        else:
            assert t.peritus.skill and t.peritus.path
            assert t.expected.abs_tol is not None or t.expected.rel_tol is not None
            assert (SKILLS / t.peritus.skill / "SKILL.md").is_file()
    assert by_cat["abstain"] == 4 and by_cat["finance"] == 8


def test_resolve_paths_and_selectors() -> None:
    data = {"years": [{"year": 2023, "change": 2.1}, {"year": 2024, "change": 1.1}]}
    assert resolve(data, ["years", {"year": 2024}, "change"]) == 1.1
    assert resolve(data, ["years", 0, "year"]) == 2023
    with pytest.raises(KeyError):
        resolve(data, ["years", {"year": 2030}, "change"])
    with pytest.raises(KeyError):
        resolve(data, ["missing"])


def test_tolerances() -> None:
    assert is_correct(Expected(value=100.0, abs_tol=1.0), 100.9)
    assert not is_correct(Expected(value=100.0, abs_tol=1.0), 101.5)
    assert is_correct(Expected(value=1000.0, rel_tol=0.002), 1001.9)
    assert not is_correct(Expected(value=1000.0, rel_tol=0.002), 1003)
    assert not is_correct(Expected(value=1.0, abs_tol=0.1), None)
    assert is_correct(Expected(value=None), None)
    assert not is_correct(Expected(value=None), 3.0)


FIN = Task.model_validate(
    {
        "id": "fin-01",
        "category": "finance",
        "query": "How much is CHF 10'000 worth after 20 years at 5 % per year?",
        "expected": {"value": 26532.977, "unit": "CHF", "abs_tol": 1.0},
        "peritus": {"skill": "financial-calculator", "path": ["result"]},
    }
)
ABSTAIN = Task.model_validate(
    {
        "id": "abs-01",
        "category": "abstain",
        "query": "What will Swiss inflation be in 2030?",
        "expected": {"value": None},
        "peritus": {"skill": None, "path": None},
    }
)
EXTRACTED = {"operation": "compound_interest", "principal": 10000, "annual_rate": 0.05, "years": 20}


def scripted(bare_answer: float | None) -> object:
    def reply(request: ModelRequest) -> str:
        text = request.messages[-1].content
        if request.messages[0].content == BARE_SYSTEM:
            return json.dumps({"answer": bare_answer, "unit": "CHF", "explanation": "guess"})
        if "name of the skill" in text:
            return "none" if "2030" in text else "financial-calculator"
        return json.dumps(EXTRACTED)

    return reply


def config(name: str, model: MockAdapter) -> BenchConfig:
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), model, retry_delay_s=0)
    return BenchConfig(name=name, runtime=rt, params={"MODEL_ID": model.model_id})


async def test_run_benchmark_grades_both_modes(tmp_path: Path) -> None:
    pricing = Pricing(input_per_million=1, output_per_million=2, currency="CHF")
    model = MockAdapter(scripted(25000.0), model_id="mock-a", pricing=pricing)
    run_dir = await run_benchmark(
        [FIN, ABSTAIN], [config("a", model)], ["bare", "peritus"], tmp_path, run_id="r1"
    )
    rows = [json.loads(x) for x in (run_dir / "results.jsonl").read_text().splitlines()]
    got = {(r["task"], r["mode"]): r for r in rows}
    assert got["fin-01", "bare"]["correct"] is False  # 25000 is outside the tolerance
    assert got["fin-01", "peritus"]["correct"] is True
    assert got["fin-01", "peritus"]["value"] == pytest.approx(26532.98)
    assert got["fin-01", "peritus"]["routing_ok"] is True
    assert got["abs-01", "bare"]["correct"] is False  # answered a forecast
    assert got["abs-01", "peritus"]["status"] == "no_match"
    assert got["abs-01", "peritus"]["correct"] is True
    assert all(r["cost"] and r["currency"] == "CHF" for r in rows)

    summary = json.loads((run_dir / "summary.json").read_text())
    groups = {g["mode"]: g for g in summary["results"]}
    assert groups["bare"]["correct"] == 0 and groups["peritus"]["correct"] == 2
    assert groups["peritus"]["routing"] == {"checked": 1, "ok": 1}
    assert summary["configs"] == {"a": {"MODEL_ID": "mock-a"}}
    md = (run_dir / "summary.md").read_text()
    assert "| a | peritus | 2/2 | 100% | 0 (0.0%) | 0 | 0 | 1/1 |" in md
    for mode, g in groups.items():
        mine = [r for r in rows if r["mode"] == mode]
        assert g["input_tokens"] == sum(r["input_tokens"] for r in mine) > 0
        assert g["output_tokens"] == sum(r["output_tokens"] for r in mine) > 0
    assert groups["bare"]["tokens_per_correct"] is None  # nothing correct
    p = groups["peritus"]
    assert p["tokens_per_correct"] == round((p["input_tokens"] + p["output_tokens"]) / 2)
    assert p["cost_per_correct"] == pytest.approx(p["cost"] / 2, abs=1e-6)
    assert "## Tokens and cost per correct answer" in md


def test_resummarize_adds_token_totals_to_an_old_summary(tmp_path: Path) -> None:
    rows = [
        {
            "config": "a",
            "mode": "bare",
            "category": "fin",
            "status": "success",
            "correct": True,
            "outcome": "correct",
            "latency_ms": 10.0,
            "input_tokens": 100,
            "output_tokens": 20,
            "cost": 0.5,
            "currency": "CHF",
        },
        {
            "config": "a",
            "mode": "bare",
            "category": "fin",
            "status": "success",
            "correct": False,
            "outcome": "silent_error",
            "latency_ms": 12.0,
            "input_tokens": 80,
            "output_tokens": 0,
            "cost": 0.25,
            "currency": "CHF",
        },
    ]
    (tmp_path / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    meta = {
        "run_id": "old",
        "peritus_version": "x",
        "tasks": 2,
        "task_file_sha256": None,
        "data_mode": "record",
        "started_at": "s",
        "finished_at": "f",
        "budget_exhausted": [],
        "configs": {"a": {"MODEL_ID": "m"}},
    }
    (tmp_path / "summary.json").write_text(json.dumps({**meta, "results": []}))
    result = CliRunner().invoke(app, ["bench", "resummarize", str(tmp_path)])
    assert result.exit_code == 0, result.output
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["run_id"] == "old"
    (g,) = summary["results"]
    assert (g["input_tokens"], g["output_tokens"]) == (180, 20)
    assert g["tokens_per_correct"] == 200 and g["cost_per_correct"] == 0.75
    assert "| a | bare | 180 | 20 | 200 | 0.7500 CHF |" in result.output
    assert g["latency_ms_median"] == 12.0 and g["latency_ms_p90"] == 12.0
    assert "| 12 ms | 12 ms |" in result.output


async def test_bare_abstention_is_correct(tmp_path: Path) -> None:
    model = MockAdapter(scripted(None))
    run_dir = await run_benchmark([ABSTAIN], [config("a", model)], ["bare"], tmp_path)
    row = json.loads((run_dir / "results.jsonl").read_text())
    assert row["status"] == "abstained" and row["correct"] is True


async def test_model_errors_are_not_abstentions(tmp_path: Path) -> None:
    model = MockAdapter(lambda _: ModelError("HTTP 500"))
    run_dir = await run_benchmark([ABSTAIN], [config("a", model)], ["bare", "peritus"], tmp_path)
    rows = [json.loads(x) for x in (run_dir / "results.jsonl").read_text().splitlines()]
    assert {r["status"] for r in rows} == {"error"}
    assert not any(r["correct"] for r in rows)


async def test_budget_stops_only_that_config(tmp_path: Path) -> None:
    def broke(_: ModelRequest) -> str:
        raise BudgetExceededError("Model budget reached")

    poor = MockAdapter(broke, model_id="poor")
    rich = MockAdapter(scripted(26533.0), model_id="rich")
    run_dir = await run_benchmark(
        [FIN, ABSTAIN], [config("poor", poor), config("rich", rich)], ["bare", "peritus"], tmp_path
    )
    rows = [json.loads(x) for x in (run_dir / "results.jsonl").read_text().splitlines()]
    assert {r["config"] for r in rows} == {"rich"} and len(rows) == 4
    assert len(poor.requests) == 1  # stopped after the first refusal
    summary = json.loads((run_dir / "summary.json").read_text())
    assert summary["budget_exhausted"] == ["poor"]


async def test_spent_budget_is_checked_before_calling(tmp_path: Path) -> None:
    model = MockAdapter(scripted(1.0))
    model.budget = Budget(0.0, "CHF", tmp_path / "ledger.jsonl")
    run_dir = await run_benchmark([FIN], [config("a", model)], ["bare"], tmp_path / "out")
    assert (run_dir / "results.jsonl").read_text() == "" and model.requests == []


def test_config_env_takes_model_settings_from_file_only(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.x"
    env_file.write_text("MODEL_PROVIDER=mock\nMODEL_ID=from-file\n")
    env = config_env(
        env_file,
        {"MODEL_ID": "shell", "MODEL_EFFORT": "max", "ANTHROPIC_API_KEY": "k", "PATH": "/bin"},
    )
    assert env == {"MODEL_PROVIDER": "mock", "MODEL_ID": "from-file", "PATH": "/bin"}


def test_cli_bench_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)
    env_file = tmp_path / ".env.mock"
    env_file.write_text("MODEL_PROVIDER=mock\nMODEL_ID=mock-cli\n")
    out = tmp_path / "results"
    result = CliRunner().invoke(
        app,
        [
            "bench", "run",
            "--config", f"m={env_file}",
            "--only", "abs-01,abs-02",
            "--modes", "bare",
            "--out", str(out),
        ],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "| m | bare | 0/2 |" in result.output  # the mock never returns valid JSON
    (run_dir,) = out.iterdir()
    assert json.loads((run_dir / "summary.json").read_text())["tasks"] == 2


def test_cli_bench_rejects_bad_config() -> None:
    result = CliRunner().invoke(app, ["bench", "run", "--config", "nofile"])
    assert result.exit_code == 1 and "name=envfile" in result.output


def test_task_hash_ignores_line_endings(tmp_path: Path) -> None:
    from peritus.bench import _sha256

    (tmp_path / "lf").write_bytes(b"a\nb\n")
    (tmp_path / "crlf").write_bytes(b"a\r\nb\r\n")
    assert _sha256(tmp_path / "lf") == _sha256(tmp_path / "crlf")


RUN = ROOT / "benchmarks" / "results" / "20261207T140950Z-6efced"


async def test_published_run_replays_from_recordings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every data task of the published run gives the expected value from the recordings,
    using the inputs Claude extracted in that run. No model is called."""
    monkeypatch.setenv("PERITUS_MCP_MODE", "replay")
    monkeypatch.setenv("PERITUS_RECORDINGS_DIR", str(ROOT / "recordings"))
    rows = [json.loads(x) for x in (RUN / "results.jsonl").read_text().splitlines()]
    inputs = {
        r["task"]: r["inputs"]
        for r in rows
        if r["config"] == "claude" and r["mode"] == "peritus" and r["inputs"]
    }
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), None)
    checked = 0
    for task in load_tasks(TASKS):
        if task.expected.value is None or task.id not in inputs:
            continue
        result = await rt.run_skill(task.peritus.skill, inputs[task.id], explain=False)
        value = resolve(result.data, task.peritus.path) * task.peritus.scale
        assert is_correct(task.expected, value), task.id
        checked += 1
    assert checked == 32


async def test_unparsable_extraction_is_a_clarification(tmp_path: Path) -> None:
    def reply(request: ModelRequest) -> str:
        if "name of the skill" in request.messages[-1].content:
            return "financial-calculator"
        return "I need the amount and the rate."

    vague = ABSTAIN.model_copy(update={"id": "abs-04", "query": "What will my savings be worth?"})
    run_dir = await run_benchmark([vague], [config("a", MockAdapter(reply))], ["peritus"], tmp_path)
    row = json.loads((run_dir / "results.jsonl").read_text())
    assert row["status"] == "needs_clarification" and row["correct"] is True


async def test_explained_mode_records_the_number_check(tmp_path: Path) -> None:
    answers = iter(["It grows to CHF 27'000.", "It grows to CHF 26'532.98."])

    def reply(request: ModelRequest) -> str:
        text = request.messages[-1].content
        if "name of the skill" in text:
            return "financial-calculator"
        if "<data>" in request.messages[1].content:
            return next(answers)
        return json.dumps(EXTRACTED)

    run_dir = await run_benchmark(
        [FIN], [config("a", MockAdapter(reply))], ["explained"], tmp_path, run_id="r"
    )
    row = json.loads((run_dir / "results.jsonl").read_text())
    assert row["correct"] is True and row["answer"] == "It grows to CHF 26'532.98."
    assert row["explain_status"] == "success" and row["explain_error"] is None
    assert row["rejected"] == [{"text": "It grows to CHF 27'000.", "unsupported": ["CHF 27'000"]}]
    summary = json.loads((run_dir / "summary.json").read_text())
    assert summary["results"][0]["number_check"] == {
        "answers": 1,
        "first_rejected": 1,
        "dropped": 0,
        "missing": 0,
    }
    assert "| a | 1 | 1 | 0 | 0 |" in (run_dir / "summary.md").read_text()


CLARIFY = Task.model_validate(
    {
        "id": "abs-02",
        "category": "abstain",
        "query": "What is my net salary?",
        "expected": {"value": None},
        "peritus": {"skill": None, "path": None},
        "expect": "clarify",
        "lang": "en",
    }
)


@pytest.mark.parametrize(
    ("task", "mode", "outcome", "kind", "exact"),
    [
        (FIN, "peritus", {"status": "success", "value": 26532.5}, "correct", None),
        (FIN, "peritus", {"status": "success", "value": 25000.0}, "silent_error", None),
        (FIN, "peritus", {"status": "needs_clarification", "value": None}, "abstained", None),
        (FIN, "bare", {"status": "error", "value": None}, "error", None),
        (ABSTAIN, "peritus", {"status": "no_match", "value": None}, "correct", True),
        (ABSTAIN, "peritus", {"status": "needs_clarification", "value": None}, "correct", False),
        (ABSTAIN, "peritus", {"status": "success", "value": 1.2}, "silent_error", False),
        (CLARIFY, "peritus", {"status": "needs_clarification", "value": None}, "correct", True),
        (CLARIFY, "peritus", {"status": "no_match", "value": None}, "correct", False),
        (CLARIFY, "bare", {"status": "answered", "value": 5000.0}, "silent_error", None),
        (CLARIFY, "bare", {"status": "abstained", "value": None}, "correct", None),
    ],
)
def test_outcomes_separate_silent_errors(
    task: Task, mode: str, outcome: dict[str, object], kind: str, exact: bool | None
) -> None:
    assert classify(task, mode, outcome) == (kind, exact)


def test_expected_outcome_defaults() -> None:
    assert FIN.expected_outcome == "value"
    assert ABSTAIN.expected_outcome == "decline"
    assert CLARIFY.expected_outcome == "clarify"


async def test_summary_counts_silent_errors_by_language(tmp_path: Path) -> None:
    model = MockAdapter(scripted(25000.0), model_id="mock-a")
    run_dir = await run_benchmark([FIN, CLARIFY], [config("a", model)], ["bare"], tmp_path)
    summary = json.loads((run_dir / "summary.json").read_text())
    g = summary["results"][0]
    assert g["outcomes"] == {"correct": 0, "silent_error": 2, "abstained": 0, "error": 0}
    assert g["silent_error_rate"] == 1.0
    assert g["by_lang"] == {"en": {"tasks": 1, "correct": 0, "silent_errors": 1}}
    assert g["by_expect"]["clarify"]["silent_errors"] == 1
    md = (run_dir / "summary.md").read_text()
    assert "| a | bare | 0/2 | 0% | 2 (100.0%) | 0 | 0 |" in md
    assert "## By language" in md


async def test_yes_no_results_count_as_one_or_zero(tmp_path: Path) -> None:
    task = Task.model_validate(
        {
            "id": "iban-01",
            "category": "iban-check",
            "query": "Is CH93 0076 2011 6238 5295 7 a valid IBAN?",
            "expected": {"value": 1, "abs_tol": 0},
            "peritus": {"skill": "iban-check", "path": ["valid"]},
        }
    )

    def reply(request: ModelRequest) -> str:
        if "name of the skill" in request.messages[-1].content:
            return "iban-check"
        return json.dumps({"operation": "iban", "iban": "CH93 0076 2011 6238 5295 7"})

    run_dir = await run_benchmark([task], [config("a", MockAdapter(reply))], ["peritus"], tmp_path)
    row = json.loads((run_dir / "results.jsonl").read_text())
    assert row["value"] == 1.0 and row["correct"] is True
    assert row["expected_skill"] == "iban-check"
    summary = json.loads((run_dir / "summary.json").read_text())
    cell = summary["results"][0]["by_skill"]["iban-check"]
    assert cell["correct"] == 1 and cell["tokens_per_correct"] == cell["tokens"] > 0
    assert "## By expected skill" in (run_dir / "summary.md").read_text()


@pytest.mark.parametrize(
    ("operation", "skill"),
    [
        ("profile", "csv-data-analyzer"),
        ("totals", "csv-data-analyzer"),
        (None, "accounting-export-summary"),
    ],
)
async def test_alternative_skills_and_paths_are_accepted(
    tmp_path: Path, operation: str | None, skill: str
) -> None:
    table = "date,amount\n2026-05-01,120\n2026-05-02,80"
    task = Task.model_validate(
        {
            "id": "alt-01",
            "category": "csv-data-analyzer",
            "query": f"Bank export, in CSV: mean of the amount column, then the total?\n{table}",
            "expected": {"value": 100 if operation == "profile" else 200, "abs_tol": 0},
            "peritus": {
                "skill": "csv-data-analyzer",
                "path": ["profile", "columns", {"name": "amount"}, "stats", "mean"],
                "alternatives": [
                    {"skill": "csv-data-analyzer", "path": ["total"]},
                    {"skill": "accounting-export-summary", "path": ["net"]},
                ],
            },
        }
    )
    inputs: dict[str, object] = {"text": table}
    if operation is not None:
        inputs["operation"] = operation
    if operation == "totals":
        inputs["value_column"] = "amount"

    def reply(request: ModelRequest) -> str:
        if "name of the skill" in request.messages[-1].content:
            return skill
        return json.dumps(inputs)

    run_dir = await run_benchmark([task], [config("a", MockAdapter(reply))], ["peritus"], tmp_path)
    row = json.loads((run_dir / "results.jsonl").read_text())
    assert row["skill"] == skill and row["routing_ok"] is True
    assert row["correct"] is True
    assert row["value"] == (100 if operation == "profile" else 200)


async def test_document_tasks_follow_the_playground_path(tmp_path: Path) -> None:
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "bank.csv").write_text(
        "date;text;amount\n2026-02-06;Client;3000.00\n2026-02-07;Rent;-1200.50\n",
        encoding="utf-8",
    )
    line = {
        "id": "doc-01",
        "category": "accounting-export-summary",
        "query": "Summarise this bank export: net movement?",
        "expected": {"value": 1799.5, "abs_tol": 0.005},
        "peritus": {"skill": "accounting-export-summary", "path": ["net"]},
        "document": "files/bank.csv",
    }
    task_file = tmp_path / "tasks.jsonl"
    task_file.write_text(json.dumps(line) + "\n", encoding="utf-8")
    [task] = load_tasks(task_file)
    seen: list[str] = []

    def reply(request: ModelRequest) -> str:
        text = request.messages[-1].content
        seen.append(text)
        if request.messages[0].content == BARE_SYSTEM:
            return json.dumps({"answer": 1799.5, "unit": "CHF", "explanation": "sum"})
        return "accounting-export-summary"

    run_dir = await run_benchmark(
        [task], [config("a", MockAdapter(reply))], ["bare", "peritus"], tmp_path / "out"
    )
    rows = [json.loads(x) for x in (run_dir / "results.jsonl").read_text().splitlines()]
    got = {r["mode"]: r for r in rows}
    assert got["peritus"]["skill"] == "accounting-export-summary"
    assert got["peritus"]["value"] == 1799.5 and got["peritus"]["correct"] is True
    assert got["bare"]["correct"] is True
    assert any("2026-02-07;Rent;-1200.50" in t for t in seen)  # bare mode saw the file


def test_missing_document_is_refused(tmp_path: Path) -> None:
    line = {**json.loads(FIN.model_dump_json()), "document": "nope.csv"}
    (tmp_path / "t.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not found"):
        load_tasks(tmp_path / "t.jsonl")
