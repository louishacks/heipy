"""The Benchmark page: run summaries matched to task sets, figures, and the page itself."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from peritus import Runtime, SkillRegistry, pages, scoreboard
from peritus.api import create_app
from peritus.tools import default_registry

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
LANGS = pages.LANGS


def test_committed_runs_all_match_a_set_and_every_text_is_translated() -> None:
    assert scoreboard.check(BENCH) == []


def test_old_summaries_get_silent_errors_from_their_rows() -> None:
    # Run 1 of the first set (docs/benchmarks.md): Apertus with Peritus returned one wrong
    # value (fin-08) and one API error; the summary itself predates outcome counting.
    board = scoreboard.load(BENCH)
    run = board.run("20261207T140950Z-6efced")
    assert run is not None and run.set_id == "v1" and run.independent is True
    apertus = next(g for g in run.groups if g.config == "apertus" and g.mode == "peritus")
    assert apertus.outcomes == {"correct": 30, "silent_error": 1, "abstained": 4, "error": 1}
    assert sum(apertus.outcomes.values()) == apertus.tasks == 36


def test_independence_follows_the_date_peritus_was_changed() -> None:
    board = scoreboard.load(BENCH)
    first, second = board.run("20261207T140950Z-6efced"), board.run("20261207T152910Z-54bb3d")
    assert first is not None and second is not None
    assert first.independent is True and second.independent is False
    # Same file, hashed on Windows (CRLF) for the first run and LF for the second.
    assert first.sha256 != second.sha256 and first.set_id == second.set_id == "v1"


def test_excluded_runs_stay_in_history_but_not_in_figures() -> None:
    board = scoreboard.load(BENCH)
    excluded = board.run("20261207T195023Z-8937c5")
    assert excluded is not None and excluded.excluded
    assert all(g.run_id != excluded.run_id for g in board.latest("v1"))


def test_wilson_interval() -> None:
    low, high = scoreboard.wilson(33, 36)
    assert round(low, 3) == 0.782 and round(high, 3) == 0.971
    assert scoreboard.wilson(36, 36)[1] == 1.0
    assert scoreboard.wilson(0, 0) == (0.0, 0.0)


# ------------------------------------------------------------------ a held-out set


def _summary(run_id: str, sha: str, started: str, groups: list[dict]) -> dict:
    return {
        "run_id": run_id,
        "started_at": started,
        "finished_at": started,
        "peritus_version": "0.1.0",
        "task_file": "elsewhere/heldout.jsonl",
        "task_file_sha256": sha,
        "tasks": 10,
        "modes": ["bare", "peritus"],
        "configs": {"m": {"MODEL_ID": "model-x"}},
        "budget_exhausted": [],
        "data_mode": "live",
        "results": groups,
    }


def _group(mode: str, tasks: int, correct: int, silent: int) -> dict:
    return {
        "config": "m",
        "mode": mode,
        "tasks": tasks,
        "correct": correct,
        "errors": 0,
        "by_category": {"vat": {"tasks": tasks, "correct": correct, "silent_errors": silent}},
        "by_lang": {"it": {"tasks": tasks, "correct": correct, "silent_errors": silent}},
        "by_expect": {"clarify": {"tasks": tasks, "correct": correct, "silent_errors": silent}},
        "outcomes": {
            "correct": correct,
            "silent_error": silent,
            "abstained": tasks - correct - silent,
            "error": 0,
        },
        "abstention_kind": {"checked": 0, "exact": 0},
        "routing": None,
        "cost": 0.25,
        "currency": "CHF",
        "accuracy": correct / tasks,
        "silent_error_rate": silent / tasks,
        "latency_ms_median": 1.0,
    }


@pytest.fixture
def held_out(tmp_path: Path) -> Path:
    """A benchmarks directory with only summaries (no per-task rows), as for a held-out run."""
    root = tmp_path / "benchmarks"
    (root / "v2").mkdir(parents=True)
    (root / "v2" / "MANIFEST.json").write_text(
        json.dumps({"splits": {"heldout": {"sha256": "a" * 64}}}), encoding="utf-8"
    )
    texts = {lang: f"Held-out <{lang}>" for lang in LANGS}
    (root / "sets.yaml").write_text(
        yaml.safe_dump(
            {
                "models": {"model-x": "Model X"},
                "sets": [
                    {
                        "id": "v2-heldout",
                        "order": 1,
                        "manifest_split": "heldout",
                        "tasks": 10,
                        "title": texts,
                        "note": texts,
                        "changed_after": "2026-12-09T00:00:00Z",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    for run_id, started, groups in (
        (
            "r1",
            "2026-12-08T10:00:00+00:00",
            [_group("bare", 10, 2, 6), _group("peritus", 10, 8, 1)],
        ),
        ("r2", "2026-12-08T12:00:00+00:00", [_group("peritus", 4, 4, 0)]),  # partial
        ("r3", "2026-12-10T10:00:00+00:00", [_group("bare", 10, 3, 5)]),  # after a change
    ):
        folder = root / "v2" / "results" / run_id
        folder.mkdir(parents=True)
        (folder / "summary.json").write_text(
            json.dumps(_summary(run_id, "a" * 64, started, groups)), encoding="utf-8"
        )
    return root


def test_latest_complete_run_per_model_and_mode(held_out: Path) -> None:
    board = scoreboard.load(held_out)
    latest = {g.mode: g for g in board.latest("v2-heldout")}
    assert latest["peritus"].run_id == "r1"  # the later run r2 is partial
    assert latest["bare"].run_id == "r3"
    assert board.run("r3").independent is False  # type: ignore[union-attr]
    assert board.headline() is not None and board.headline().id == "v2-heldout"  # type: ignore[union-attr]


@pytest.mark.parametrize("lang", LANGS)
def test_page_shows_figures_breakdowns_and_caveats(held_out: Path, lang: str) -> None:
    html = pages.benchmarks_page(scoreboard.load(held_out), lang, "https://p.example")
    assert f'<html lang="{lang}">' in html
    assert "8/10" in html and "10.0 %" in html  # correct and silent error rate
    assert "Model X" in html and "model-x" not in html
    assert "Italiano" in html  # breakdown by language
    assert pages._e(pages.t(lang, "bench.expect.clarify")) in html  # breakdown by task type
    assert pages._e(pages.t(lang, "bench.caveat1")) in html
    assert pages._e(pages.t(lang, "bench.mixed")) in html  # r3 came after a change
    assert f"Held-out &lt;{lang}&gt;" in html and "<fr>" not in html  # escaped
    assert "style=" not in html  # strict CSP: no inline style
    assert 'aria-hidden="true"' in html and "<table" in html  # chart duplicated as a table
    key_line = pages.t(
        lang,
        "bench.key_line",
        model="Model X",
        before="30 %",
        after="80 %",
        sbefore="50.0 %",
        safter="10.0 %",
    )
    assert pages._e(key_line) in html
    # The headline set is open; the other sets and the terms are folded.
    assert '<details class="bench-set" id="set-v2-heldout" open>' in html
    assert '<summary><h2 id="bench-terms">' in html


def test_empty_directory_gives_a_page(tmp_path: Path) -> None:
    html = pages.benchmarks_page(scoreboard.load(tmp_path / "none"), "fr", "https://p.example")
    assert pages.t("fr", "bench.no_results") in html


def test_a_new_summary_shows_up_without_restart(held_out: Path) -> None:
    before = scoreboard.cached(held_out)
    assert scoreboard.cached(held_out) is before
    folder = held_out / "v2" / "results" / "r4"
    folder.mkdir()
    summary = _summary("r4", "a" * 64, "2026-12-11T10:00:00+00:00", [_group("peritus", 10, 9, 0)])
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    after = scoreboard.cached(held_out)
    assert after is not before and after.run("r4") is not None


# ------------------------------------------------------------------ routes


def test_route_sitemap_and_footer_link() -> None:
    rt = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    client = TestClient(
        create_app(rt, public_url="https://p.example", benchmarks_dir=BENCH),
        follow_redirects=False,
    )
    for lang in LANGS:
        r = client.get(f"/{lang}/benchmarks")
        assert r.status_code == 200, lang
        assert "Apertus v1.5 70B" in r.text
        assert 'hreflang="x-default" href="https://p.example/en/benchmarks"' in r.text
    assert client.get("/xx/benchmarks").status_code == 404
    assert "https://p.example/de/benchmarks" in client.get("/sitemap.xml").text
    assert re.search(r'href="/fr/benchmarks"', client.get("/fr/").text)


def test_summary_without_outcomes_or_rows_shows_no_silent_error_count(held_out: Path) -> None:
    folder = held_out / "v2" / "results" / "old"
    folder.mkdir()
    group = _group("peritus", 10, 9, 0)
    for key in ("outcomes",):
        del group[key]
    for cells in (group["by_category"], group["by_lang"], group["by_expect"]):
        for cell in cells.values():
            del cell["silent_errors"]
    summary = _summary("old", "a" * 64, "2026-12-12T10:00:00+00:00", [group])
    (folder / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    board = scoreboard.load(held_out)
    old = board.run("old")
    assert old is not None and old.groups[0].known is False
    html = pages.benchmarks_page(board, "en", "https://p.example")
    assert pages._e(pages.t("en", "bench.not_counted")) in html
    assert "9/10 correct, 0 silent" not in html


def test_negative_results_are_listed() -> None:
    # Accounting run A: Claude alone 19/19, with Peritus 16/19 (QR references sent back).
    html = pages.benchmarks_page(scoreboard.load(BENCH), "en", "https://p.example")
    assert pages.t("en", "bench.worse_title") in html
    assert "QR-bill: 0/3 correct, against 3/3 without Peritus." in html
