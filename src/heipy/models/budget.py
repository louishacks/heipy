"""Spending caps for paid model calls.

Every paid call is appended to a JSONL ledger (one line per call: time, model, tokens,
cost). Before a call, the runtime compares the spending in the ledger with two optional
caps and refuses to call the provider once one is reached:

- `limit`: total over the whole ledger (a test campaign, a deployment);
- `daily_limit`: spending of the current UTC day, so one bad day cannot use up the total.

The ledger survives across runs and is shared by the API's worker processes (they append to
the same file). Totals are kept in memory and only the lines added since the last check are
read, so a check stays cheap however long the ledger grows. Delete or rotate the file to
start a new budget: a ledger that shrank is read again from the start.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from heipy.errors import ModelError
from heipy.trace import Usage


class BudgetExceededError(ModelError):
    """A configured spending cap has been reached."""


def _now() -> datetime:
    return datetime.now(UTC)


class Budget:
    def __init__(
        self,
        limit: float | None,
        currency: str,
        ledger: Path,
        *,
        daily_limit: float | None = None,
        clock: Callable[[], datetime] = _now,
    ) -> None:
        for value in (limit, daily_limit):
            if value is not None and value < 0:
                raise ValueError("Budget limits must be >= 0")
        self.limit = limit
        self.daily_limit = daily_limit
        self.currency = currency
        self.ledger = Path(ledger)
        self._clock = clock
        self._lock = threading.Lock()
        self._offset = 0  # bytes of the ledger already counted
        self._identity: tuple[int, int] | None = None  # (device, inode) of the counted file
        self._total = 0.0
        self._by_day: dict[date, float] = {}

    def _refresh(self) -> None:
        """Count the lines appended since the last call (all of them after a rotation)."""
        try:
            stat = self.ledger.stat()
        except FileNotFoundError:
            self._offset, self._identity, self._total, self._by_day = 0, None, 0.0, {}
            return
        identity = (stat.st_dev, stat.st_ino)
        if identity != self._identity or stat.st_size < self._offset:
            self._offset, self._identity, self._total, self._by_day = 0, identity, 0.0, {}
        if stat.st_size == self._offset:
            return
        with self.ledger.open("rb") as f:
            f.seek(self._offset)
            chunk = f.read()
        end = chunk.rfind(b"\n") + 1  # a line still being written is counted next time
        for line in chunk[:end].splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            cost = float(entry.get("cost") or 0.0)
            self._total += cost
            try:
                day = datetime.fromisoformat(entry["time"]).astimezone(UTC).date()
            except (KeyError, TypeError, ValueError):
                continue
            self._by_day[day] = self._by_day.get(day, 0.0) + cost
        self._offset += end

    def spent(self) -> float:
        """Total spending in the ledger."""
        with self._lock:
            self._refresh()
            return self._total

    def spent_today(self) -> float:
        """Spending of the current UTC day."""
        with self._lock:
            self._refresh()
            return self._by_day.get(self._clock().date(), 0.0)

    def reached(self) -> str | None:
        """Why no further call may be made, or None while both caps leave room."""
        with self._lock:
            self._refresh()
            if self.limit is not None and self._total >= self.limit:
                return (
                    f"Model budget reached: {self._total:.4f} of {self.limit:.2f} "
                    f"{self.currency} spent (ledger: {self.ledger})"
                )
            today = self._by_day.get(self._clock().date(), 0.0)
            if self.daily_limit is not None and today >= self.daily_limit:
                return (
                    f"Daily model budget reached: {today:.4f} of {self.daily_limit:.2f} "
                    f"{self.currency} spent today (UTC)"
                )
            return None

    def check(self) -> None:
        reason = self.reached()
        if reason is not None:
            raise BudgetExceededError(reason)

    def record(self, model: str, usage: Usage) -> None:
        entry = {
            "time": self._clock().isoformat(),
            "model": model,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost": usage.estimated_cost,
            "currency": usage.currency or self.currency,
        }
        line = (json.dumps(entry) + "\n").encode("utf-8")
        with self._lock:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            # One write() of one line in append mode: lines from several workers do not mix.
            fd = os.open(self.ledger, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, line)
            finally:
                os.close(fd)
