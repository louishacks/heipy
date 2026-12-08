"""Encryption in transit (TLS-only URLs) and at rest (run traces)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from peritus import Runtime, SkillRegistry, cli, encryption
from peritus.config import require_tls
from peritus.errors import ModelError
from peritus.models.openai_compat import OpenAICompatAdapter
from peritus.security import SecuritySettings
from peritus.tools import ToolRegistry

from .conftest import workflow_skill


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.ch/v1",
        "http://localhost:8080/v1",
        "http://127.0.0.1:11434",
        "http://[::1]:8000",
    ],
)
def test_tls_or_this_machine(url: str) -> None:
    assert require_tls(url, "X") == url


@pytest.mark.parametrize(
    "url",
    [
        "http://api.example.ch/v1",
        "http://localhost.evil.example/v1",  # looks local, is not
        "ftp://example.ch",
        "https://",
        "api.example.ch",
    ],
)
def test_plain_network_urls_are_refused(url: str) -> None:
    with pytest.raises(ValueError, match="must use https://"):
        require_tls(url, "X")


def test_model_base_url_needs_tls() -> None:
    with pytest.raises(ModelError, match="MODEL_BASE_URL must use https://"):
        OpenAICompatAdapter(base_url="http://localhost.evil.example", api_key="k", model_id="m")


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("rediss://:pw@redis.example:6380/0", True),
        ("redis://localhost:6379/0", True),
        ("unix:///run/redis.sock", True),
        ("redis://:pw@redis.example:6379/0", False),
    ],
)
def test_redis_needs_tls_off_this_machine(url: str, ok: bool) -> None:
    env = {"PERITUS_API_RATE_LIMIT_REDIS_URL": url}
    if ok:
        assert SecuritySettings.from_env(env).redis_url == url
    else:
        with pytest.raises(ValueError, match="rediss://"):
            SecuritySettings.from_env(env)


def test_round_trip_and_wrong_key() -> None:
    key = encryption.new_key()
    token = encryption.encrypt(b"salaire 7500", key)
    assert b"7500" not in token
    assert encryption.decrypt(token, key) == b"salaire 7500"
    with pytest.raises(ValueError, match="wrong key"):
        encryption.decrypt(token, encryption.new_key())
    with pytest.raises(ValueError, match="peritus keygen"):
        encryption.check_key("not-a-key")


async def test_traces_are_encrypted_with_a_key(tmp_path: Path, tools: ToolRegistry) -> None:
    workflow_skill(tmp_path / "skills")
    key = encryption.new_key()
    rt = Runtime(
        SkillRegistry.discover(tmp_path / "skills"),
        tools,
        traces_dir=tmp_path / "traces",
        traces_key=key,
        retry_delay_s=0,
    )
    await rt.run_skill("adder", {"a": 12345, "b": 3})
    (path,) = (tmp_path / "traces").iterdir()
    assert path.name.endswith(".json.enc") and b"12345" not in path.read_bytes()
    assert json.loads(encryption.decrypt(path.read_bytes(), key))["inputs"]["a"] == 12345


def test_from_env_refuses_a_bad_key(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="PERITUS_TRACES_KEY"):
        Runtime.from_env({"PERITUS_SKILLS_DIR": str(tmp_path), "PERITUS_TRACES_KEY": "x"})


def test_cli_keygen_and_decrypt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    key = runner.invoke(cli.app, ["keygen"]).output.strip()
    path = tmp_path / "t.json.enc"
    path.write_bytes(encryption.encrypt(b'{"ok": 1}', key))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PERITUS_TRACES_KEY", key)
    result = runner.invoke(cli.app, ["decrypt", str(path)])
    assert result.exit_code == 0 and '{"ok": 1}' in result.output
    monkeypatch.setenv("PERITUS_TRACES_KEY", encryption.new_key())
    assert runner.invoke(cli.app, ["decrypt", str(path)]).exit_code == 1
