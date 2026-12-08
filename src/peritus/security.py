"""Protection of the HTTP API: API keys, rate limits, body size, headers, no retention.

Everything here is opt-in through the environment, so a local `uvicorn peritus.api:app`
works as before. A public deployment sets at least `PERITUS_API_KEYS` or relies on the
rate limits (see docs/deployment-security.md).

- API keys: `PERITUS_API_KEYS` (comma-separated). When set, every route except the public
  ones (health, privacy, the web Playground's static files, API docs) needs
  `Authorization: Bearer <key>` or `X-API-Key: <key>`. Keys are compared in constant time
  and never logged.
- Rate limits: a sliding window of one minute per client (the API key when there is one,
  otherwise the client address). `/prefill*` calls the model and has a lower limit; runs
  and opened share links, which call it for explanations, have their own when a model is
  configured.
  By default limits live in the memory of one process; with several workers or instances,
  set `PERITUS_API_RATE_LIMIT_REDIS_URL` to share them through Redis.
- Body size: requests larger than `max_body_bytes` get 413, counted while the body is
  received, so a missing or false Content-Length does not get around it.
- Headers: `Cache-Control: no-store` (no copy of a result in a browser or proxy cache),
  `X-Content-Type-Options`, `Referrer-Policy`, a Content-Security-Policy that allows
  only the server's own origin, and `frame-ancestors 'none'`.
- Embedding (`PERITUS_EMBED_ORIGINS`): the sites allowed to show `/embed/*` in a frame
  (`frame-ancestors`); empty, the default, means no site may. `/static/widget.js` may be
  loaded by any site (`Cross-Origin-Resource-Policy: cross-origin`).
- Public calculators (`PERITUS_API_PUBLIC_RUNS`): with API keys set, the skill catalogue,
  runs, share links and calendar files may be used without a key (the web pages and
  widgets need them); such runs never call the model (no explanation), and `/prefill*`
  still needs a key. Rate limits apply as to any API route.

Nothing in this module reads or logs the content of a request.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import re
import threading
import time
from collections import deque
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from peritus.config import require_tls

Scope = dict[str, Any]
Message = dict[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

PUBLIC_PATHS = frozenset(
    {"/", "/health", "/privacy", "/docs", "/redoc", "/openapi.json", "/sitemap.xml", "/robots.txt"}
    | {f"/{lang}" for lang in ("fr", "de", "it", "en")}
)
# Server-rendered pages (peritus.pages): text built from the catalogue, no request content.
PAGE_PREFIXES = ("/fr/", "/de/", "/it/", "/en/", "/embed/")
PUBLIC_PREFIXES = ("/static/", "/docs/", *PAGE_PREFIXES)
EMBED_PREFIX = "/embed/"
WIDGET_SCRIPT = "/static/widget.js"  # loaded by other sites with a <script> tag
# Usable without a key when public runs are on: what a calculator page calls.
PUBLIC_RUN_PREFIXES = ("/skills", "/share", "/calendar", "/community")
MODEL_PREFIX = "/prefill"
DOC_PATHS = frozenset({"/docs", "/redoc"})  # Swagger/ReDoc pages load scripts from a CDN

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)
HEADERS = [
    (b"cache-control", b"no-store"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"cross-origin-resource-policy", b"same-origin"),
    # Browsers apply it only on HTTPS responses: harmless on http://localhost.
    (b"strict-transport-security", b"max-age=31536000"),
]


def _int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = (env.get(key) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{key} must be a whole number, not '{raw}'") from exc
    if value < 0:
        raise ValueError(f"{key} must be >= 0")
    return value


def _redis_url(raw: str) -> str | None:
    """Redis over TLS (`rediss://`), or plain only on this machine (localhost, unix socket)."""
    url = raw.strip()
    if not url or url.startswith("unix://"):
        return url or None
    return require_tls(url, "PERITUS_API_RATE_LIMIT_REDIS_URL", "rediss", "redis")


def _flag(env: Mapping[str, str], key: str) -> bool:
    return (env.get(key) or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class SecuritySettings:
    """How the API protects itself. The defaults suit local use: no key, generous limits."""

    api_keys: tuple[str, ...] = ()
    rate_limit_per_minute: int = 120  # every route; 0 disables
    model_rate_limit_per_minute: int = 10  # /prefill*; 0 disables
    run_rate_limit_per_minute: int = 30  # runs and opened share links, when a model explains
    public_rate_limit_per_minute: int = 600  # public routes (UI files, health)
    max_body_bytes: int = 11 * 1024 * 1024  # an upload of 10 MB plus the multipart frame
    keep_traces: bool = False  # write run traces (with the person's values) to disk
    embed_origins: tuple[str, ...] = ()  # sites that may frame /embed/* ("*" for any)
    public_runs: bool = False  # catalogue and runs without a key (never with a model)
    redis_url: str | None = field(default=None, repr=False)  # may hold a password

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> SecuritySettings:
        keys = tuple(k.strip() for k in (env.get("PERITUS_API_KEYS") or "").split(",") if k.strip())
        short = [k for k in keys if len(k) < 24]
        if short:
            raise ValueError("PERITUS_API_KEYS: every key needs at least 24 characters")
        return cls(
            api_keys=keys,
            rate_limit_per_minute=_int(env, "PERITUS_API_RATE_LIMIT", cls.rate_limit_per_minute),
            model_rate_limit_per_minute=_int(
                env, "PERITUS_API_MODEL_RATE_LIMIT", cls.model_rate_limit_per_minute
            ),
            run_rate_limit_per_minute=_int(
                env, "PERITUS_API_RUN_RATE_LIMIT", cls.run_rate_limit_per_minute
            ),
            public_rate_limit_per_minute=_int(
                env, "PERITUS_API_PUBLIC_RATE_LIMIT", cls.public_rate_limit_per_minute
            ),
            max_body_bytes=_int(env, "PERITUS_API_MAX_BODY_BYTES", cls.max_body_bytes),
            keep_traces=_flag(env, "PERITUS_API_KEEP_TRACES"),
            embed_origins=_origins(env.get("PERITUS_EMBED_ORIGINS") or ""),
            public_runs=_flag(env, "PERITUS_API_PUBLIC_RUNS"),
            redis_url=_redis_url(env.get("PERITUS_API_RATE_LIMIT_REDIS_URL") or ""),
        )

    @property
    def auth_required(self) -> bool:
        return bool(self.api_keys)


def _origins(raw: str) -> tuple[str, ...]:
    """Origins for `frame-ancestors`: "*" or scheme://host[:port], nothing else (no path,
    no quote or semicolon that could add a directive)."""
    out = []
    for item in (x.strip() for x in raw.split(",")):
        if not item:
            continue
        if item != "*" and not re.fullmatch(r"https?://(\*\.)?[A-Za-z0-9.-]+(:\d{1,5})?", item):
            raise ValueError(
                f"PERITUS_EMBED_ORIGINS: '{item}' is not '*' or an origin such as https://example.ch"
            )
        out.append(item)
    return tuple(out)


def frame_csp(origins: tuple[str, ...]) -> str:
    """The CSP of an embeddable page: framed only by `origins`."""
    ancestors = " ".join(origins) if origins else "'none'"
    return CSP.replace("frame-ancestors 'none'", f"frame-ancestors {ancestors}")


def is_public_run(path: str) -> bool:
    return path.startswith(PUBLIC_RUN_PREFIXES)


def _may_explain(path: str) -> bool:
    """Routes that call the model when an explanation is asked for (the default of a run)."""
    return path == "/share/open" or (path.startswith("/skills/") and path.endswith("/run"))


def is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


def check_key(presented: str | None, keys: tuple[str, ...]) -> bool:
    """True when `presented` is one of `keys`, compared in constant time."""
    if not presented:
        return False
    given = presented.encode()
    ok = False
    for key in keys:
        ok |= hmac.compare_digest(given, key.encode())
    return ok


def presented_key(headers: Mapping[str, str]) -> str | None:
    auth = headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    return headers.get("x-api-key") or None


@dataclass
class RateLimiter:
    """Sliding window of 60 seconds per (bucket, client). Thread-safe, one process only."""

    window_s: float = 60.0
    clock: Callable[[], float] = time.monotonic
    _hits: dict[tuple[str, str], deque[float]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _calls: int = 0

    async def check(self, bucket: str, client: str, limit: int) -> float | None:
        return self.hit(bucket, client, limit)

    def hit(self, bucket: str, client: str, limit: int) -> float | None:
        """Record one request. None when allowed, else the seconds to wait."""
        if limit <= 0:
            return None
        now = self.clock()
        with self._lock:
            self._calls += 1
            if self._calls % 1000 == 0:
                self._prune(now)
            hits = self._hits.setdefault((bucket, client), deque())
            while hits and hits[0] <= now - self.window_s:
                hits.popleft()
            if len(hits) >= limit:
                return max(hits[0] + self.window_s - now, 0.0)
            hits.append(now)
            return None

    def _prune(self, now: float) -> None:
        stale = [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window_s]
        for key in stale:
            del self._hits[key]


class Limiter(Protocol):
    async def check(self, bucket: str, client: str, limit: int) -> float | None:
        """Record one request. None when allowed, else the seconds to wait."""
        ...


class RedisRateLimiter:
    """Fixed window of 60 seconds per (bucket, client), shared through Redis.

    For several workers or instances (`PERITUS_API_RATE_LIMIT_REDIS_URL`, extra `redis`).
    One INCR and one EXPIRE per request and bucket; keys hold only the bucket, the hashed
    client id and the minute. If Redis cannot be reached, the request is let through (the
    model budget cap still bounds spending) and a `rate_limit.backend_error` event is logged.
    A fixed window can let up to twice the limit through around a minute boundary.
    """

    def __init__(
        self,
        client: Any,
        *,
        window_s: int = 60,
        prefix: str = "peritus:rl",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.client = client
        self.window_s = window_s
        self.prefix = prefix
        self.clock = clock

    @classmethod
    def from_url(cls, url: str) -> RedisRateLimiter:
        try:
            from redis.asyncio import Redis
        except ImportError as exc:  # optional dependency
            raise ValueError(
                "PERITUS_API_RATE_LIMIT_REDIS_URL needs the 'redis' extra (uv sync --extra redis)"
            ) from exc
        return cls(Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5))

    async def check(self, bucket: str, client: str, limit: int) -> float | None:
        if limit <= 0:
            return None
        now = self.clock()
        window = int(now // self.window_s)
        key = f"{self.prefix}:{bucket}:{_digest(client)}:{window}"
        try:
            pipe = self.client.pipeline(transaction=True)
            pipe.incr(key)
            pipe.expire(key, self.window_s * 2)
            count, _ = await pipe.execute()
        except Exception as exc:  # fail open: availability over strictness, budget still caps
            from peritus import log

            log.event("rate_limit.backend_error", level=logging.WARNING, error=type(exc).__name__)
            return None
        if int(count) > limit:
            return max((window + 1) * self.window_s - now, 0.0)
        return None


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def client_id(scope: Scope, key: str | None) -> str:
    """Who is counted: a hash of the API key, else the client address (no raw key kept)."""
    if key:
        return "key:" + _digest(key)
    client = scope.get("client")
    return "ip:" + (client[0] if client else "unknown")


class _BodyTooLarge(Exception):
    pass


async def _json(
    send: Send, status: int, detail: str, headers: list[tuple[bytes, bytes]] | None = None
) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                *HEADERS,
                *(headers or []),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class SecurityMiddleware:
    """ASGI middleware applying `SecuritySettings` before any route runs."""

    def __init__(
        self,
        app: ASGIApp,
        settings: SecuritySettings,
        limiter: Limiter | None = None,
        model_configured: bool = False,
    ) -> None:
        self.app = app
        self.settings = settings
        self.model_configured = model_configured
        if limiter is None:
            limiter = (
                RedisRateLimiter.from_url(settings.redis_url)
                if settings.redis_url
                else RateLimiter()
            )
        self.limiter: Limiter = limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        s = self.settings
        path: str = scope.get("path", "")
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        public = is_public(path)
        preflight = scope.get("method") == "OPTIONS"
        key = presented_key(headers)
        keyed = s.auth_required and check_key(key, s.api_keys)
        public_run = s.auth_required and s.public_runs and not keyed and is_public_run(path)
        if public_run:
            # Read by the run routes: no model call for a request without a key.
            scope.setdefault("state", {})["peritus_public_run"] = True

        if s.auth_required and not public and not public_run and not preflight and not keyed:
            await _json(
                send,
                401,
                "A valid API key is required (Authorization: Bearer <key>)",
                [(b"www-authenticate", b'Bearer realm="peritus"')],
            )
            return

        # Only a valid key names the client: made-up keys must not open new windows.
        who = client_id(scope, key if keyed else None)
        if public:
            limits = [("public", s.public_rate_limit_per_minute)]
        else:
            limits = [("all", s.rate_limit_per_minute)]
            if path.startswith(MODEL_PREFIX):
                limits.append(("model", s.model_rate_limit_per_minute))
            elif self.model_configured and _may_explain(path):
                limits.append(("run", s.run_rate_limit_per_minute))
        for bucket, limit in limits:
            wait = await self.limiter.check(bucket, who, limit)
            if wait is not None:
                retry = str(max(1, math.ceil(wait))).encode()
                await _json(
                    send, 429, "Too many requests: try again later", [(b"retry-after", retry)]
                )
                return

        length = headers.get("content-length")
        if length is not None and length.isdigit() and int(length) > s.max_body_bytes:
            await _json(send, 413, f"Request larger than {s.max_body_bytes} bytes")
            return

        received = 0
        too_large = False

        async def limited_receive() -> Message:
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > s.max_body_bytes:
                    too_large = True
                    raise _BodyTooLarge
            return message

        started = False
        docs_page = path in DOC_PATHS
        embed_page = path.startswith(EMBED_PREFIX) and bool(s.embed_origins)

        async def secure_send(message: Message) -> None:
            # A body cut by the size limit may surface as an error of the framework
            # (FastAPI answers 400 to a body it cannot read): answer 413 instead.
            nonlocal started
            if too_large:
                if message["type"] == "http.response.start" and not started:
                    started = True
                    await _json(send, 413, f"Request larger than {s.max_body_bytes} bytes")
                return
            if message["type"] == "http.response.start":
                started = True
                extra = list(HEADERS)
                if embed_page:
                    extra = [h for h in extra if h[0] != b"x-frame-options"]
                    extra.append((b"content-security-policy", frame_csp(s.embed_origins).encode()))
                elif not docs_page:
                    extra.append((b"content-security-policy", CSP.encode()))
                if path == WIDGET_SCRIPT:
                    extra = [h for h in extra if h[0] != b"cross-origin-resource-policy"]
                    extra.append((b"cross-origin-resource-policy", b"cross-origin"))
                present = {k.lower() for k, _ in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [
                    (k, v) for k, v in extra if k not in present
                ]
            await send(message)

        try:
            await self.app(scope, limited_receive, secure_send)
        except _BodyTooLarge:
            if not started:
                await _json(send, 413, f"Request larger than {s.max_body_bytes} bytes")


def privacy_info(env: Mapping[str, str], settings: SecuritySettings) -> dict[str, Any]:
    """What this server keeps and where a person's content goes, for `GET /privacy`.

    Only facts the code enforces or the operator declares in the environment: nothing is
    guessed about where a provider processes data.
    """
    from urllib.parse import urlparse

    provider = (env.get("MODEL_PROVIDER") or "none").strip().lower() or "none"
    host = None
    if provider in ("infomaniak", "openai-compatible") and env.get("MODEL_BASE_URL"):
        host = urlparse(env["MODEL_BASE_URL"]).hostname
    elif provider == "anthropic":
        host = "api.anthropic.com"

    def declared(key: str) -> str | None:
        return (env.get(key) or "").strip() or None

    return {
        "stores_content": settings.keep_traces,
        "logs_content": False,
        "uploads": "read in memory for the request, then discarded",
        "model": None
        if provider in ("none", "mock")
        else {
            "provider": provider,
            "host": host,
            "data_location": declared("MODEL_DATA_LOCATION"),
            "receives": (
                "the text typed for pre-fill, the text of uploaded documents, and the "
                "values and result of a computation when an explanation is requested"
            ),
        },
        "operator": declared("PERITUS_OPERATOR"),
        "contact": declared("PERITUS_PRIVACY_CONTACT"),
        "hosting_location": declared("PERITUS_HOSTING_LOCATION"),
        "auth_required": settings.auth_required,
    }
