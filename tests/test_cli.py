from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from peritus import cli
from peritus.runtime import Runtime

from .conftest import make_tools, workflow_skill, write_skill

runner = CliRunner()


@pytest.fixture(autouse=True)
def test_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """The CLI uses the default registry; inject the test tools instead."""
    original = Runtime.from_env.__func__  # type: ignore[attr-defined]

    def from_env(cls, env=None, *, tools=None):  # noqa: ANN001
        return original(cls, env, tools=make_tools())

    monkeypatch.setattr(Runtime, "from_env", classmethod(from_env))
    monkeypatch.setenv("MODEL_PROVIDER", "none")
    monkeypatch.delenv("PERITUS_TRACES_DIR", raising=False)


def test_list(tmp_path: Path) -> None:
    workflow_skill(tmp_path)
    bad = tmp_path / "broken"
    bad.mkdir()
    (bad / "SKILL.md").write_text("no frontmatter")
    out = runner.invoke(cli.app, ["list", "--skills-dir", str(tmp_path)])
    assert out.exit_code == 0
    assert "adder  [workflow]" in out.stdout
    assert "broken  [invalid]" in out.stdout


def test_inspect(tmp_path: Path) -> None:
    workflow_skill(tmp_path)
    out = runner.invoke(cli.app, ["inspect", "adder", "--skills-dir", str(tmp_path)])
    assert out.exit_code == 0
    data = json.loads(out.stdout)
    assert data["level"] == "workflow" and data["tools"] == ["math.add", "math.multiply"]
    assert data["workflow"][2]["validate"]["schema"] == "outputs"


def test_validate_by_name_and_path(tmp_path: Path) -> None:
    workflow_skill(tmp_path)
    ok = runner.invoke(cli.app, ["validate", "adder", "--skills-dir", str(tmp_path)])
    assert ok.exit_code == 0 and "adder: valid" in ok.stdout
    by_path = runner.invoke(cli.app, ["validate", str(tmp_path / "adder")])
    assert by_path.exit_code == 0

    d = write_skill(tmp_path, "Bad")
    bad = runner.invoke(cli.app, ["validate", str(d)])
    assert bad.exit_code == 1 and "lowercase" in bad.stderr


def test_run_with_input_file_and_trace(tmp_path: Path) -> None:
    workflow_skill(tmp_path / "skills")
    inp = tmp_path / "in.json"
    inp.write_text('{"a": 1, "b": 4}')
    trace = tmp_path / "trace.json"
    out = runner.invoke(
        cli.app,
        [
            "run",
            "adder",
            "--input",
            str(inp),
            "--trace",
            str(trace),
            "--skills-dir",
            str(tmp_path / "skills"),
        ],
    )
    assert out.exit_code == 0, out.stderr
    result = json.loads(out.stdout)
    assert result["data"] == {"value": 10.0} and result["status"] == "success"
    assert json.loads(trace.read_text())["status"] == "success"


def test_run_errors(tmp_path: Path) -> None:
    workflow_skill(tmp_path)
    args = ["--skills-dir", str(tmp_path)]
    bad_inputs = runner.invoke(cli.app, ["run", "adder", "--inputs", '{"a": 1}', *args])
    assert bad_inputs.exit_code == 1 and "required" in bad_inputs.stderr
    failed = runner.invoke(cli.app, ["run", "adder", "--inputs", '{"a": -9, "b": 1}', *args])
    assert failed.exit_code == 2 and json.loads(failed.stdout)["status"] == "failed"
    missing = runner.invoke(cli.app, ["run", "nope", *args])
    assert missing.exit_code == 1 and "No skill named" in missing.stderr
