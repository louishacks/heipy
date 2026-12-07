"""Structured logs: one JSON object per event, without the content of requests.

Peritus logs what happened (event name, skill, tool, status, duration, token counts),
never what was asked or answered: no inputs, outputs, prompts, documents or keys. The
library only emits records on the `peritus` logger; the CLI and the API call `configure`
to print them.

`PERITUS_LOG_LEVEL` sets the level (default WARNING, so nothing is printed unless asked),
`PERITUS_LOG_FORMAT` is `json` (default) or `text`.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger("peritus")

_FIELDS = "peritus_fields"


def event(name: str, *, level: int = logging.INFO, **fields: Any) -> None:
    """Log one event. Keep `fields` to names, counts, statuses and durations."""
    if logger.isEnabledFor(level):
        logger.log(level, name, extra={_FIELDS: fields})


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
        }
        out.update(getattr(record, _FIELDS, {}))
        if record.exc_info and record.exc_info[0] is not None:
            out["exception"] = record.exc_info[0].__name__
        return json.dumps(out, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        fields = getattr(record, _FIELDS, {})
        pairs = " ".join(f"{k}={v}" for k, v in fields.items())
        return f"{record.levelname.lower()} {record.getMessage()} {pairs}".rstrip()


def configure(env: Mapping[str, str] | None = None) -> None:
    """Print `peritus` events on stderr, as set by PERITUS_LOG_LEVEL / PERITUS_LOG_FORMAT."""
    env = os.environ if env is None else env
    level_name = (env.get("PERITUS_LOG_LEVEL") or "WARNING").strip().upper()
    level = logging.getLevelName(level_name)
    if not isinstance(level, int):
        raise ValueError(f"PERITUS_LOG_LEVEL must be a logging level (got '{level_name}')")
    fmt = (env.get("PERITUS_LOG_FORMAT") or "json").strip().lower()
    if fmt not in ("json", "text"):
        raise ValueError(f"PERITUS_LOG_FORMAT must be json or text (got '{fmt}')")
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter() if fmt == "json" else TextFormatter())
    for old in [h for h in logger.handlers if getattr(h, "_peritus", False)]:
        logger.removeHandler(old)
    handler._peritus = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
