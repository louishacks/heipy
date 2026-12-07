"""Calls to pinned MCP servers and allow-listed official APIs, with recording and replay.

Swiss data comes from existing MCP servers (`swiss-statistics-mcp`, `swiss-snb-mcp`), run
as local stdio subprocesses at a pinned version. Registered tools call them through
`DataGateway`; skills never talk to an MCP server directly.

Three modes (`PERITUS_MCP_MODE`):

- `live`: call the server.
- `record`: call the server and save each result under the recordings directory.
- `replay`: never start a server; answer from the recordings, or fail.

Where the MCP servers cannot deliver a series, `fetch_json` calls an official JSON API
directly: GET only, allow-listed base URLs, bounded timeout and size, same recordings.

Tests and benchmarks run in `replay`, so they are offline and reproducible. A recording
stores the server version, the tool, the arguments, the time of the call and the result.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from importlib import metadata
from pathlib import Path
from typing import Any

from peritus.errors import ToolError


@dataclass(frozen=True)
class McpServer:
    """A pinned MCP server, started with the current Python interpreter."""

    name: str
    package: str
    version: str
    launch: str  # fixed Python statement that starts the server on stdio

    def installed_version(self) -> str | None:
        try:
            return metadata.version(self.package)
        except metadata.PackageNotFoundError:
            return None


SERVERS: dict[str, McpServer] = {
    s.name: s
    for s in (
        McpServer(
            name="swiss_statistics",
            package="swiss-statistics-mcp",
            version="0.9.0",
            launch="from swiss_statistics_mcp.server import mcp; mcp.run()",
        ),
        McpServer(
            name="swiss_snb",
            package="swiss-snb-mcp",
            version="0.5.0",
            launch="from swiss_snb_mcp.server import main; main()",
        ),
    )
}


@dataclass(frozen=True)
class OfficialApi:
    """An official HTTP API that tools may call directly (GET, JSON only)."""

    name: str
    base_url: str  # https://host/path, without a trailing slash


APIS: dict[str, OfficialApi] = {
    a.name: a for a in (OfficialApi(name="snb_api", base_url="https://data.snb.ch/api"),)
}
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
HTTP_TIMEOUT_S = 30.0


class McpMode(StrEnum):
    LIVE = "live"
    RECORD = "record"
    REPLAY = "replay"


DEFAULT_RECORDINGS = Path("recordings")

# Opens a client for a server: anything with async `call_tool(name, arguments)`.
Connect = Callable[[McpServer], AbstractAsyncContextManager[Any]]


def recording_key(server: str, tool: str, arguments: dict[str, Any]) -> str:
    blob = json.dumps(
        {"server": server, "tool": tool, "arguments": arguments},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _stdio_connect(server: McpServer) -> AbstractAsyncContextManager[Any]:
    try:
        from mcp import Client, StdioServerParameters
    except ImportError:
        raise ToolError(
            "Live Swiss data needs the MCP extra: pip install 'peritus[swissdata]'"
        ) from None
    installed = server.installed_version()
    if installed != server.version:
        raise ToolError(
            f"MCP server '{server.package}' must be version {server.version} "
            f"(installed: {installed or 'none'}). Run: pip install 'peritus[swissdata]'"
        )
    # The default environment of StdioServerParameters only passes safe variables
    # (PATH, HOME, ...), so model keys never reach the subprocess.
    return Client(StdioServerParameters(command=sys.executable, args=["-c", server.launch]))


class DataGateway:
    def __init__(
        self,
        *,
        mode: McpMode | str = McpMode.LIVE,
        recordings_dir: Path | str = DEFAULT_RECORDINGS,
        servers: dict[str, McpServer] | None = None,
        connect: Connect | None = None,
        apis: dict[str, OfficialApi] | None = None,
        http_transport: Any = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.mode = McpMode(mode)
        self.recordings_dir = Path(recordings_dir)
        self.servers = servers if servers is not None else SERVERS
        self.apis = apis if apis is not None else APIS
        self._connect = connect or _stdio_connect
        self._http_transport = http_transport  # httpx transport, for tests
        self._now = now or (lambda: datetime.now(UTC))

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> DataGateway:
        mode = os.environ.get("PERITUS_MCP_MODE", McpMode.LIVE.value).strip().lower()
        try:
            mode = McpMode(mode)
        except ValueError:
            raise ToolError(
                f"PERITUS_MCP_MODE must be live, record or replay (got '{mode}')"
            ) from None
        recordings = os.environ.get("PERITUS_RECORDINGS_DIR")
        path = Path(recordings) if recordings else (base_dir or Path.cwd()) / DEFAULT_RECORDINGS
        return cls(mode=mode, recordings_dir=path)

    def recording_path(self, server: str, tool: str, arguments: dict[str, Any]) -> Path:
        return (
            self.recordings_dir / server / f"{tool}-{recording_key(server, tool, arguments)}.json"
        )

    async def call(self, server: str, tool: str, arguments: dict[str, Any]) -> Recording:
        return (await self.call_many(server, tool, [arguments]))[0]

    async def call_many(
        self, server: str, tool: str, arguments: list[dict[str, Any]]
    ) -> list[Recording]:
        """Calls to one tool. In live and record modes they share one server process."""
        spec = self.servers.get(server)
        if spec is None:
            raise ToolError(f"Unknown MCP server '{server}'")
        if self.mode is McpMode.REPLAY:
            return [self._replay(server, tool, args) for args in arguments]

        replies = []
        try:
            async with self._connect(spec) as client:
                for args in arguments:
                    replies.append(await client.call_tool(tool, args))
        except ToolError:
            raise
        except Exception as exc:  # transport, process or protocol failure
            raise ToolError(
                f"MCP call {server}.{tool} failed: {type(exc).__name__}: {exc}", retryable=True
            ) from exc
        # Replies are checked after the connection is closed, so a ToolError is not
        # wrapped in the client's exception group.
        return [self._recorded(spec, tool, a, r) for a, r in zip(arguments, replies, strict=True)]

    async def fetch_json(self, api: str, path: str, params: dict[str, str]) -> Recording:
        """GET `<base_url>/<path>?<params>` from an allow-listed official API."""
        spec = self.apis.get(api)
        if spec is None:
            raise ToolError(f"Unknown official API '{api}'")
        if not path or path.startswith("/") or ".." in path or "://" in path:
            raise ToolError(f"Invalid API path '{path}'")
        arguments = {"path": path, "params": params}
        if self.mode is McpMode.REPLAY:
            return self._replay(api, "get", arguments)

        import httpx

        url = f"{spec.base_url}/{path}"
        try:
            async with httpx.AsyncClient(
                timeout=HTTP_TIMEOUT_S, follow_redirects=False, transport=self._http_transport
            ) as client:
                response = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise ToolError(f"{api}: {type(exc).__name__}: {exc}", retryable=True) from exc
        if response.status_code != 200:
            raise ToolError(
                f"{api}: HTTP {response.status_code} for {path}",
                retryable=response.status_code in (429, 500, 502, 503, 504),
            )
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise ToolError(f"{api}: response larger than {MAX_RESPONSE_BYTES} bytes")
        try:
            payload = response.json()
        except ValueError:
            raise ToolError(f"{api}: response is not JSON") from None
        recording = Recording(
            server=api,
            server_version="http",
            tool="get",
            arguments=arguments,
            recorded_at=self._now(),
            result=payload if isinstance(payload, dict) else {"data": payload},
        )
        if self.mode is McpMode.RECORD:
            recording.save(self.recording_path(api, "get", arguments))
        return recording

    def _replay(self, server: str, tool: str, arguments: dict[str, Any]) -> Recording:
        path = self.recording_path(server, tool, arguments)
        if not path.is_file():
            raise ToolError(
                f"No recording for {server}.{tool} with these arguments ({path}). "
                "Record it with PERITUS_MCP_MODE=record."
            )
        return Recording.load(path)

    def _recorded(
        self, spec: McpServer, tool: str, arguments: dict[str, Any], reply: Any
    ) -> Recording:
        recording = Recording(
            server=spec.name,
            server_version=spec.version,
            tool=tool,
            arguments=arguments,
            recorded_at=self._now(),
            result=_result_payload(spec.name, tool, reply),
        )
        if self.mode is McpMode.RECORD:
            recording.save(self.recording_path(spec.name, tool, arguments))
        return recording


@dataclass(frozen=True)
class Recording:
    server: str
    server_version: str
    tool: str
    arguments: dict[str, Any]
    recorded_at: datetime
    result: dict[str, Any]

    def to_json(self) -> dict[str, Any]:
        return {
            "server": self.server,
            "server_version": self.server_version,
            "tool": self.tool,
            "arguments": self.arguments,
            "recorded_at": self.recorded_at.isoformat(),
            "result": self.result,
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_json(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )

    @classmethod
    def load(cls, path: Path) -> Recording:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                server=data["server"],
                server_version=data["server_version"],
                tool=data["tool"],
                arguments=data["arguments"],
                recorded_at=datetime.fromisoformat(data["recorded_at"]),
                result=data["result"],
            )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ToolError(f"Unreadable recording {path}: {exc}") from exc


def _result_payload(server: str, tool: str, reply: Any) -> dict[str, Any]:
    """The tool's reply as a JSON object.

    Structured content or JSON text is returned as is. Other text (some servers answer in
    Markdown) is returned as `{"text": ...}` for the calling tool to parse.
    """
    texts = [getattr(block, "text", "") for block in (getattr(reply, "content", None) or [])]
    if getattr(reply, "is_error", False):
        message = " ".join(t for t in texts if t).strip() or "unknown error"
        raise ToolError(f"MCP tool {server}.{tool} returned an error: {message[:500]}")

    structured = getattr(reply, "structured_content", None)
    if isinstance(structured, dict):
        # Servers wrap non-object returns as {"result": ...}.
        if set(structured) == {"result"}:
            inner = structured["result"]
            if isinstance(inner, dict):
                return inner
            if isinstance(inner, str):
                return {"text": inner}
        return structured

    text = "".join(texts).strip()
    try:
        payload = json.loads(text)
    except ValueError:
        return {"text": text}
    return payload if isinstance(payload, dict) else {"text": text}
