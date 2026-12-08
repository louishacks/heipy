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


async def test_cache_mode_calls_only_for_what_is_not_recorded(tmp_path):
    calls: list[str] = []
    first = await gateway(tmp_path, McpMode.CACHE, calls).call("fake", "population", ARGS)
    assert calls == ["fake"]  # nothing recorded yet: the server is called, the answer saved
    again = await gateway(tmp_path, McpMode.CACHE, calls).call("fake", "population", ARGS)
    assert calls == ["fake"] and again == first  # the second run reads the recording
    other = {"params": {"region": "Genève"}}
    recs = await gateway(tmp_path, McpMode.CACHE, calls).call_many(
        "fake", "population", [ARGS, other]
    )
    assert calls == ["fake", "fake"] and recs[0] == first and recs[1].result["region"] == "Genève"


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
    with pytest.raises(ToolError, match="live, record, replay or cache"):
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


# --------------------------------------------------------------------------- cache, timeout

from contextlib import asynccontextmanager  # noqa: E402

from peritus.tools.gateway import ResponseCache, shared_cache  # noqa: E402


def cached_gateway(tmp_path, mode, calls, cache):
    gw = gateway(tmp_path, mode, calls)
    return DataGateway(
        mode=mode,
        recordings_dir=tmp_path,
        servers={"fake": FAKE},
        connect=gw._connect,
        now=lambda: NOW,
        cache=cache,
    )


async def test_live_answers_are_cached_until_the_ttl(tmp_path):
    clock = [0.0]
    cache = ResponseCache(ttl_s=60, clock=lambda: clock[0])
    calls: list[str] = []
    gw = cached_gateway(tmp_path, McpMode.LIVE, calls, cache)
    first = await gw.call("fake", "population", ARGS)
    second = await gw.call("fake", "population", ARGS)
    assert second == first and calls == ["fake"] and cache.hits == 1
    clock[0] = 61.0
    await gw.call("fake", "population", ARGS)
    assert calls == ["fake", "fake"]


async def test_call_many_only_starts_the_server_for_missing_answers(tmp_path):
    cache = ResponseCache()
    calls: list[str] = []
    gw = cached_gateway(tmp_path, McpMode.LIVE, calls, cache)
    other = {"params": {"region": "Bern"}}
    await gw.call("fake", "population", ARGS)
    recs = await gw.call_many("fake", "population", [ARGS, other])
    assert [r.result["region"] for r in recs] == ["Schweiz", "Bern"]
    assert calls == ["fake", "fake"]
    await gw.call_many("fake", "population", [other, ARGS])
    assert calls == ["fake", "fake"]  # both cached now


async def test_record_mode_never_uses_the_cache(tmp_path):
    calls: list[str] = []
    gw = cached_gateway(tmp_path, McpMode.RECORD, calls, ResponseCache())
    await gw.call("fake", "population", ARGS)
    await gw.call("fake", "population", ARGS)
    assert gw.cache is None and calls == ["fake", "fake"]


def test_error_replies_are_not_cached():
    cache = ResponseCache()
    for result in ({"error": "timeout"}, {"text": "Error: timed out"}):
        cache.put("k", Recording("s", "1", "t", {}, NOW, result))
    assert len(cache) == 0


def test_cache_is_bounded():
    cache = ResponseCache(max_entries=2)
    for key in "abc":
        cache.put(key, Recording("s", "1", "t", {}, NOW, {"k": key}))
    assert len(cache) == 2 and cache.get("a") is None and cache.get("c") is not None


def test_shared_cache_settings():
    assert shared_cache({"PERITUS_CACHE_TTL_S": "0"}) is None
    cache = shared_cache({"PERITUS_CACHE_TTL_S": "120"})
    assert cache is not None and cache.ttl_s == 120
    assert shared_cache({}) is cache
    with pytest.raises(ToolError, match="PERITUS_CACHE_TTL_S"):
        shared_cache({"PERITUS_CACHE_TTL_S": "soon"})


async def test_fetch_json_is_cached_in_live_mode(tmp_path):
    seen = []

    def handler(request):
        seen.append(1)
        return httpx.Response(200, json={"timeseries": []})

    gw = DataGateway(
        mode="live",
        recordings_dir=tmp_path,
        servers={},
        apis=API,
        http_transport=httpx.MockTransport(handler),
        now=lambda: NOW,
        cache=ResponseCache(),
    )
    for _ in range(3):
        await gw.fetch_json("snb_api", "cube/x/data/json/en", {})
    assert seen == [1]


async def test_a_hanging_server_times_out(tmp_path):
    import asyncio

    class Hanging:
        async def call_tool(self, name, args):
            await asyncio.sleep(10)

    @asynccontextmanager
    async def connect(spec):
        yield Hanging()

    gw = DataGateway(
        mode="live",
        recordings_dir=tmp_path,
        servers={"fake": FAKE},
        connect=connect,
        mcp_timeout_s=0.05,
    )
    with pytest.raises(ToolError, match="timed out") as exc:
        await gw.call("fake", "population", ARGS)
    assert exc.value.retryable


async def test_calls_are_logged_without_arguments(tmp_path, caplog):
    caplog.set_level("INFO", logger="peritus")
    await gateway(tmp_path, McpMode.LIVE).call("fake", "population", ARGS)
    (record,) = [r for r in caplog.records if r.getMessage() == "gateway.call"]
    assert record.peritus_fields["tool"] == "population"
    assert "Schweiz" not in str(record.peritus_fields)
