import json
from datetime import UTC, datetime

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from peritus.errors import ToolError
from peritus.tools.gateway import DataGateway, McpMode, McpServer, Recording, recording_key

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

    return DataGateway(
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
    gw = DataGateway.from_env()
    assert gw.mode is McpMode.REPLAY and gw.recordings_dir == tmp_path
    monkeypatch.setenv("PERITUS_MCP_MODE", "sometimes")
    with pytest.raises(ToolError, match="live, record or replay"):
        DataGateway.from_env()


def test_unreadable_recording(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    with pytest.raises(ToolError, match="Unreadable recording"):
        Recording.load(bad)


async def test_pinned_version_is_enforced(tmp_path):
    gw = DataGateway(mode="live", recordings_dir=tmp_path, servers={"fake": FAKE})
    with pytest.raises(ToolError, match="must be version 1.0.0"):
        await gw.call("fake", "population", ARGS)


# --------------------------------------------------------------------------- official APIs

import httpx  # noqa: E402

from peritus.tools.gateway import OfficialApi  # noqa: E402

API = {"snb_api": OfficialApi(name="snb_api", base_url="https://data.snb.ch/api")}


def http_gateway(tmp_path, mode, handler):
    return DataGateway(
        mode=mode,
        recordings_dir=tmp_path,
        servers={},
        apis=API,
        http_transport=httpx.MockTransport(handler),
        now=lambda: NOW,
    )


async def test_fetch_json_record_and_replay(tmp_path):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, json={"timeseries": []})

    params = {"dimSel": "D0(WMF)"}
    rec = await http_gateway(tmp_path, "record", handler).fetch_json(
        "snb_api", "cube/gdpap/data/json/en", params
    )
    assert seen == ["https://data.snb.ch/api/cube/gdpap/data/json/en?dimSel=D0%28WMF%29"]
    assert rec.result == {"timeseries": []}
    replayed = await http_gateway(tmp_path, "replay", handler).fetch_json(
        "snb_api", "cube/gdpap/data/json/en", params
    )
    assert replayed == rec and len(seen) == 1


@pytest.mark.parametrize("path", ["", "/etc", "../x", "https://evil.example/x"])
async def test_fetch_json_rejects_bad_paths(tmp_path, path):
    gw = http_gateway(tmp_path, "live", lambda r: httpx.Response(200, json={}))
    with pytest.raises(ToolError, match="Invalid API path"):
        await gw.fetch_json("snb_api", path, {})


async def test_fetch_json_only_allow_listed_apis(tmp_path):
    gw = http_gateway(tmp_path, "live", lambda r: httpx.Response(200, json={}))
    with pytest.raises(ToolError, match="Unknown official API"):
        await gw.fetch_json("elsewhere", "x", {})


async def test_fetch_json_http_errors(tmp_path):
    gw = http_gateway(tmp_path, "live", lambda r: httpx.Response(503))
    with pytest.raises(ToolError, match="HTTP 503") as exc:
        await gw.fetch_json("snb_api", "cube/x/data/json/en", {})
    assert exc.value.retryable
