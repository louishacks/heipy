"""Worker processes: a busy worker refuses rather than queueing without bound."""

from __future__ import annotations

import time

import pytest

from peritus.errors import ToolError
from peritus.sandbox import Worker


def test_busy_worker_refuses_after_one_request_length() -> None:
    worker = Worker("peritus.tools.symbolic", time_limit=0.2, memory_limit=1 << 30)
    worker._lock.acquire()  # another request is running
    try:
        started = time.monotonic()
        with pytest.raises(ToolError, match="busy"):
            worker.run("solve", {})
        assert time.monotonic() - started < 2
    finally:
        worker._lock.release()
    assert worker._process is None  # nothing was started for the refused request
