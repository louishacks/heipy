"""Worker processes for code that reads untrusted input or may run for too long.

SymPy (`tools.symbolic`), the Excel and PDF readers and DuckDB (`tools.files`) run in a
separate process started with `spawn`. Each worker serves one request at a time; a request
that exceeds its time limit kills the process, and the next request starts a fresh one.
Where the system allows it (POSIX), the worker's address space is capped, so a zip bomb or
a runaway query ends in a `MemoryError` or a killed worker, never in a swapping server.

A module served by a worker exposes `OPERATIONS: dict[str, Callable[[Any], Any]]`. Requests
and replies are pickled plain data (dicts, lists, bytes, numbers, strings).
"""

from __future__ import annotations

import contextlib
import importlib
import multiprocessing
import sys
import threading
from multiprocessing.connection import Connection
from typing import Any

from peritus.errors import ToolError


def _serve(conn: Connection, module: str, memory_limit: int, warm: tuple[str, ...]) -> None:
    """Worker loop: one request at a time, errors returned as text."""
    if sys.platform != "win32":
        import resource

        with contextlib.suppress(ValueError, OSError):  # depends on the host
            resource.setrlimit(resource.RLIMIT_AS, (memory_limit, memory_limit))
    for name in warm:  # heavy imports once, before the first request
        importlib.import_module(name)
    operations = importlib.import_module(module).OPERATIONS
    while True:
        try:
            op, payload = conn.recv()
        except EOFError:
            return
        try:
            conn.send(("ok", operations[op](payload)))
        except ToolError as exc:
            conn.send(("error", str(exc)))
        except (MemoryError, RecursionError):
            conn.send(("error", "The computation needs too much memory"))
        except Exception as exc:  # third-party libraries raise many types
            conn.send(("error", f"{type(exc).__name__}: could not process the request"))


class Worker:
    """One long-lived worker process; killed and restarted when a request is too slow."""

    def __init__(
        self,
        module: str,
        *,
        time_limit: float,
        memory_limit: int,
        warm: tuple[str, ...] = (),
        what: str = "computation",
    ) -> None:
        self.module = module
        self.time_limit = time_limit
        self.memory_limit = memory_limit
        self.warm = warm
        self.what = what
        self._lock = threading.Lock()
        self._process: Any = None
        self._conn: Connection | None = None
        self._ready = False

    def _start(self) -> Connection:
        if self._process is not None and self._process.is_alive() and self._conn is not None:
            return self._conn
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe()
        self._process = ctx.Process(
            target=_serve,
            args=(child, self.module, self.memory_limit, self.warm),
            daemon=True,
        )
        self._process.start()
        child.close()
        self._conn, self._ready = parent, False
        return parent

    def _kill(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.join(5)
        self._process, self._conn, self._ready = None, None, False

    def run(self, op: str, payload: Any, time_limit: float | None = None) -> Any:
        limit = self.time_limit if time_limit is None else time_limit
        # Requests queue for one worker. Wait at most the length of one request, so a
        # flood of slow requests cannot hold every server thread.
        if not self._lock.acquire(timeout=self.time_limit):
            raise ToolError(f"The {self.what} service is busy: try again in a moment")
        try:
            conn = self._start()
            started = False
            try:
                conn.send((op, payload))
                started = True
                # A fresh worker first imports its libraries: allow for that once.
                if not conn.poll(limit if self._ready else limit + 20):
                    self._kill()
                    raise ToolError(f"The {self.what} was stopped after {limit:g} s")
                status, value = conn.recv()
                self._ready = True
            except (EOFError, BrokenPipeError, OSError) as exc:
                self._kill()
                raise ToolError(f"The {self.what} was stopped (memory or time limit)") from exc
            finally:
                if not started:
                    self._kill()
        finally:
            self._lock.release()
        if status == "error":
            raise ToolError(value)
        return value
