"""Run the web app offline for browser checks: scripted model, Swiss data from recordings.

The model is a MockAdapter that answers as `tests/data/e2e_cases.yaml` says for the request it
recognises (selection, extraction, explanation), so drafts and results are real without any
paid call. Rate limits are off. Used by the accessibility check in CI (`tests/browser/`).

    uv run python scripts/ui_server.py [port]
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("HEIPY_MCP_MODE", "replay")
os.environ.setdefault("HEIPY_RECORDINGS_DIR", str(ROOT / "recordings"))

from heipy import Runtime, SkillRegistry  # noqa: E402
from heipy.api import create_app  # noqa: E402
from heipy.models import MockAdapter  # noqa: E402
from heipy.models.base import ModelRequest  # noqa: E402
from heipy.routing import EXTRACT_SYSTEM, SELECT_SYSTEM  # noqa: E402
from heipy.security import SecuritySettings  # noqa: E402
from heipy.tools import default_registry  # noqa: E402

CASES: list[dict[str, Any]] = yaml.safe_load(
    (ROOT / "tests/data/e2e_cases.yaml").read_text(encoding="utf-8")
)


def _case(request: ModelRequest) -> dict[str, Any]:
    text = "\n".join(m.content for m in request.messages)
    return next((c for c in CASES if c["query"] in text), CASES[0])


def reply(request: ModelRequest) -> str:
    system, case = request.messages[0].content, _case(request)
    if system.startswith(SELECT_SYSTEM[:40]):
        return json.dumps({"skill": case["skill"], "confidence": "high", "reason": "scripted"})
    if system.startswith(EXTRACT_SYSTEM[:40]):
        return json.dumps(case["extract"], ensure_ascii=False)
    return str(case["answer"])


if __name__ == "__main__":  # the SymPy worker starts processes with "spawn"
    import uvicorn

    # Two scripted "models", so the header's model menu shows and is checked too.
    models = {i: MockAdapter(reply, model_id=i) for i in ("mock/apertus", "mock/other")}
    runtime = Runtime(
        SkillRegistry.discover(ROOT / "skills"), default_registry(), models["mock/apertus"],
        retry_delay_s=0, model_choices=models,
    )  # fmt: skip
    security = SecuritySettings(
        rate_limit_per_minute=0,
        model_rate_limit_per_minute=0,
        run_rate_limit_per_minute=0,
        public_rate_limit_per_minute=0,
    )
    # The contact form is shown and accepted; messages go nowhere.
    app = create_app(
        runtime, security=security, benchmarks_dir=ROOT / "benchmarks",
        contact_sender=lambda _msg: None,
    )  # fmt: skip
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
