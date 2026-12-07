import json
from datetime import UTC, datetime

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from peritus.errors import ToolError
from peritus.tools.gateway import McpGateway, McpMode, McpServer, Recording, recording_key

FAKE = McpServer(name="fake", package="fake-mcp", version="1.0.0", launch="")
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def make_server() -> MCPServer:
    server = MCPServer("fake")

    @server.tool()
    def population(params: dict) -> dict:
        return {"region": params["region"], "rows": [{"Jahr": "2023", "Wert": 9_000_000}]}

    @server.tool()
    def broken(params: dict) -> dict:
        raise RuntimeError("upstream API down")

    return server


def gateway(tmp_path, mode, calls=None):
    server = make_server()

    def connect(spec):
        if calls is not None:
            calls.append(spec.name)
        return Client(server)

    return McpGateway(
        mode=mode,
        recordings_dir=tmp_path,
        servers={"fake": FAKE},
        connect=connect,
        now=lambda: NOW,
    )


ARGS = {"params": {"region": "Schweiz"}}


async def test_live_call_returns_the_json_object(tmp_path):
    rec = await gateway(tmp_path, McpMode.LIVE).call("fake", "population", ARGS)
    assert rec.result["rows"][0]["Wert"] == 9_000_000
    assert rec.server_version == "1.0.0"
    assert not any(tmp_path.iterdir())  # live mode records nothing


async def test_record_then_replay_without_the_server(tmp_path):
    recorded = await gateway(tmp_path, McpMode.RECORD).call("fake", "population", ARGS)
    path = tmp_path / "fake" / f"population-{recording_key('fake', 'population', ARGS)}.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["arguments"] == ARGS
    assert stored["recorded_at"] == NOW.isoformat()

    calls: list[str] = []
    replayed = await gateway(tmp_path, McpMode.REPLAY, calls).call("fake", "population", ARGS)
    assert calls == []  # the server was never started
    assert replayed == recorded


async def test_replay_fails_clearly_when_nothing_was_recorded(tmp_path):
    with pytest.raises(ToolError, match="No recording"):
        await gateway(tmp_path, McpMode.REPLAY).call("fake", "population", ARGS)


async def test_tool_errors_are_reported(tmp_path):
    with pytest.raises(ToolError, match="fake.broken returned an error"):
        await gateway(tmp_path, McpMode.LIVE).call("fake", "broken", ARGS)


async def test_unknown_server(tmp_path):
    with pytest.raises(ToolError, match="Unknown MCP server"):
        await gateway(tmp_path, McpMode.LIVE).call("nope", "population", ARGS)


def test_key_ignores_argument_order():
    a = recording_key("s", "t", {"params": {"x": 1, "y": 2}})
    b = recording_key("s", "t", {"params": {"y": 2, "x": 1}})
    assert a == b != recording_key("s", "t", {"params": {"x": 1, "y": 3}})


def test_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("PERITUS_MCP_MODE", "replay")
    monkeypatch.setenv("PERITUS_RECORDINGS_DIR", str(tmp_path))
    gw = McpGateway.from_env()
    assert gw.mode is McpMode.REPLAY and gw.recordings_dir == tmp_path
    monkeypatch.setenv("PERITUS_MCP_MODE", "sometimes")
    with pytest.raises(ToolError, match="live, record or replay"):
        McpGateway.from_env()


def test_unreadable_recording(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    with pytest.raises(ToolError, match="Unreadable recording"):
        Recording.load(bad)


async def test_pinned_version_is_enforced(tmp_path):
    gw = McpGateway(mode="live", recordings_dir=tmp_path, servers={"fake": FAKE})
    with pytest.raises(ToolError, match="must be version 1.0.0"):
        await gw.call("fake", "population", ARGS)
