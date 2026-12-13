from datetime import UTC, datetime, timedelta

import pytest

from heipy.models import budget_from_env
from heipy.models.base import Pricing
from heipy.models.budget import Budget, BudgetExceededError
from heipy.trace import Usage


def usage(cost: float) -> Usage:
    return Usage(input_tokens=1, output_tokens=1, estimated_cost=cost, currency="CHF")


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 11, 22, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def test_total_cap(tmp_path) -> None:
    b = Budget(1.0, "CHF", tmp_path / "l.jsonl")
    b.check()
    b.record("m", usage(0.6))
    b.check()
    b.record("m", usage(0.5))
    with pytest.raises(BudgetExceededError, match=r"1\.1000 of 1\.00 CHF"):
        b.check()


def test_daily_cap_resets_the_next_utc_day(tmp_path) -> None:
    clock = Clock()
    b = Budget(None, "CHF", tmp_path / "l.jsonl", daily_limit=0.5, clock=clock)
    b.record("m", usage(0.5))
    with pytest.raises(BudgetExceededError, match="Daily model budget"):
        b.check()
    clock.now += timedelta(hours=2)  # 00:00 UTC
    b.check()
    assert b.spent_today() == 0.0 and b.spent() == 0.5


def test_only_new_lines_are_read_and_other_writers_count(tmp_path) -> None:
    ledger = tmp_path / "l.jsonl"
    a, other = Budget(1.0, "CHF", ledger), Budget(1.0, "CHF", ledger)  # two workers
    a.record("m", usage(0.4))
    assert a.spent() == pytest.approx(0.4)
    offset = a._offset
    other.record("m", usage(0.7))
    assert a.spent() == pytest.approx(1.1) and a._offset > offset
    with pytest.raises(BudgetExceededError):
        a.check()


def test_partial_line_is_counted_once_complete(tmp_path) -> None:
    ledger = tmp_path / "l.jsonl"
    ledger.write_text('{"time": "2026-12-11T10:00:00+00:00", "cost": 0.2}\n{"time": "2026-')
    b = Budget(1.0, "CHF", ledger)
    assert b.spent() == pytest.approx(0.2)
    with ledger.open("a") as f:
        f.write('12-11T11:00:00+00:00", "cost": 0.3}\n')
    assert b.spent() == pytest.approx(0.5)


def test_rotated_or_deleted_ledger_starts_a_new_budget(tmp_path) -> None:
    ledger = tmp_path / "l.jsonl"
    b = Budget(1.0, "CHF", ledger)
    b.record("m", usage(0.9))
    ledger.rename(tmp_path / "old.jsonl")
    assert b.spent() == 0.0
    b.record("m", usage(0.1))
    assert b.spent() == pytest.approx(0.1)


def test_ledger_is_private(tmp_path) -> None:
    ledger = tmp_path / "l.jsonl"
    Budget(1.0, "CHF", ledger).record("m", usage(0.1))
    assert ledger.stat().st_mode & 0o077 == 0


def test_budget_from_env(tmp_path) -> None:
    pricing = Pricing(input_per_million=1, output_per_million=1)
    assert budget_from_env({}, pricing) is None
    b = budget_from_env({"MODEL_BUDGET_DAILY": "2", "MODEL_USAGE_LEDGER": str(tmp_path)}, pricing)
    assert b is not None and b.limit is None and b.daily_limit == 2.0
    with pytest.raises(Exception, match="MODEL_BUDGET_DAILY"):
        budget_from_env({"MODEL_BUDGET_DAILY": "2"}, None)
