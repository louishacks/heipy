"""Spending cap for paid model calls.

Every paid call is appended to a JSONL ledger (one line per call: time, model, tokens,
cost). Before a call, the runtime sums the ledger and refuses to call the provider once
the budget is reached. The ledger survives across runs, so the cap covers a whole test
campaign, not just one process. Delete or rotate the file to start a new budget.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path

from peritus.errors import ModelError
from peritus.trace import Usage


class BudgetExceededError(ModelError):
    """The configured spending cap has been reached."""


class Budget:
    def __init__(self, limit: float, currency: str, ledger: Path) -> None:
        if limit < 0:
            raise ValueError("Budget limit must be >= 0")
        self.limit = limit
        self.currency = currency
        self.ledger = Path(ledger)
        self._lock = threading.Lock()

    def spent(self) -> float:
        if not self.ledger.is_file():
            return 0.0
        total = 0.0
        for line in self.ledger.read_text(encoding="utf-8").splitlines():
            if line.strip():
                total += float(json.loads(line).get("cost") or 0.0)
        return total

    def check(self) -> None:
        spent = self.spent()
        if spent >= self.limit:
            raise BudgetExceededError(
                f"Model budget reached: {spent:.4f} of {self.limit:.2f} {self.currency} spent "
                f"(ledger: {self.ledger})"
            )

    def record(self, model: str, usage: Usage) -> None:
        entry = {
            "time": datetime.now(UTC).isoformat(),
            "model": model,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost": usage.estimated_cost,
            "currency": usage.currency or self.currency,
        }
        with self._lock:
            self.ledger.parent.mkdir(parents=True, exist_ok=True)
            with self.ledger.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
