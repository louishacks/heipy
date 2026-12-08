from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from peritus import Runtime, SkillRegistry, encryption
from peritus.api import create_app
from peritus.documents import MAX_COLUMNS, read_document, safe_name
from peritus.errors import InputValidationError
from peritus.security import (
    RateLimiter,
    SecuritySettings,
    check_key,
    privacy_info,
)
from peritus.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"
KEY = "k" * 32


def client(settings: SecuritySettings, **kw) -> TestClient:
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), None, retry_delay_s=0)
    return TestClient(create_app(rt, security=settings, **kw))


# ------------------------------------------------------------------ settings


def test_settings_default_to_local_use() -> None:
    s = SecuritySettings.from_env({})
    assert not s.auth_required and not s.keep_traces and s.rate_limit_per_minute > 0


def test_settings_from_env() -> None:
    s = SecuritySettings.from_env(
        {
            "PERITUS_API_KEYS": f"{KEY}, {'z' * 30}",
            "PERITUS_API_RATE_LIMIT": "5",
            "PERITUS_API_MODEL_RATE_LIMIT": "0",
            "PERITUS_API_KEEP_TRACES": "true",
        }
    )
    assert s.api_keys == (KEY, "z" * 30) and s.rate_limit_per_minute == 5
    assert s.model_rate_limit_per_minute == 0 and s.keep_traces


@pytest.mark.parametrize(
    "env",
    [
        {"PERITUS_API_KEYS": "short"},
        {"PERITUS_API_RATE_LIMIT": "ten"},
        {"PERITUS_API_RATE_LIMIT": "-1"},
    ],
)
def test_settings_refuse_weak_or_invalid_values(env: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        SecuritySettings.from_env(env)


def test_check_key() -> None:
    assert check_key(KEY, (KEY,)) and not check_key("x" + KEY[1:], (KEY,))
    assert not check_key(None, (KEY,)) and not check_key("", (KEY,))


# ------------------------------------------------------------------ auth


def test_no_key_configured_means_open_api() -> None:
    c = client(SecuritySettings())
    assert c.get("/skills").status_code == 200


def test_api_key_required_when_configured() -> None:
    c = client(SecuritySettings(api_keys=(KEY,)))
    r = c.get("/skills")
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Bearer")
    assert c.get("/skills", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/skills", headers={"Authorization": f"Bearer {KEY}"}).status_code == 200
    assert c.get("/skills", headers={"X-API-Key": KEY}).status_code == 200
    assert c.post("/skills/swiss-vat/run", json={"values": {}}).status_code == 401
    # public routes stay open: health, privacy, the Playground and the API docs
    for path in ("/health", "/privacy", "/openapi.json"):
        assert c.get(path).status_code == 200, path
    assert c.get("/static/app.js").status_code == 200  # the Playground stays public
    assert c.get("/").status_code == 200


def test_cors_preflight_and_errors_carry_cors_headers() -> None:
    origin = "https://playground.example"
    c = client(SecuritySettings(api_keys=(KEY,)), cors_origins=[origin])
    pre = c.options(
        "/prefill",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert pre.status_code == 200
    assert "authorization" in pre.headers["access-control-allow-headers"].lower()
    denied = c.get("/skills", headers={"Origin": origin})
    assert denied.status_code == 401
    assert denied.headers["access-control-allow-origin"] == origin


# ------------------------------------------------------------------ rate limits


def test_rate_limiter_window() -> None:
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    assert limiter.hit("all", "a", 2) is None and limiter.hit("all", "a", 2) is None
    assert limiter.hit("all", "a", 2) == pytest.approx(60.0)
    assert limiter.hit("all", "b", 2) is None  # per client
    now[0] = 30.0
    assert limiter.hit("all", "a", 2) == pytest.approx(30.0)
    now[0] = 60.5
    assert limiter.hit("all", "a", 2) is None
    assert limiter.hit("all", "a", 0) is None  # 0 disables


def test_rate_limit_answers_429_with_retry_after() -> None:
    c = client(SecuritySettings(rate_limit_per_minute=2))
    assert [c.get("/skills").status_code for _ in range(2)] == [200, 200]
    r = c.get("/skills")
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    assert r.json()["detail"].startswith("Too many requests")
    assert c.get("/health").status_code == 200  # public routes have their own budget


def test_model_routes_have_a_lower_limit() -> None:
    c = client(SecuritySettings(model_rate_limit_per_minute=1))
    first = c.post("/prefill", json={"query": "TVA sur 100 CHF"})
    assert first.status_code == 503  # no model configured, but counted
    assert c.post("/prefill", json={"query": "TVA sur 100 CHF"}).status_code == 429
    assert c.get("/skills").status_code == 200


def test_rate_limit_counts_per_key_when_auth_is_on() -> None:
    other = "o" * 32
    c = client(SecuritySettings(api_keys=(KEY, other), rate_limit_per_minute=1))
    assert c.get("/skills", headers={"X-API-Key": KEY}).status_code == 200
    assert c.get("/skills", headers={"X-API-Key": KEY}).status_code == 429
    assert c.get("/skills", headers={"X-API-Key": other}).status_code == 200


# ------------------------------------------------------------------ body size, headers


def test_body_too_large_by_content_length() -> None:
    c = client(SecuritySettings(max_body_bytes=1000))
    r = c.post("/prefill", content=b"x" * 2000, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_body_too_large_without_content_length() -> None:
    c = client(SecuritySettings(max_body_bytes=1000))

    def chunks():
        for _ in range(5):
            yield b"a" * 400

    r = c.post(
        "/prefill/document",
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=x"},
    )
    assert r.status_code == 413


def test_upload_over_limit_is_refused() -> None:
    c = client(SecuritySettings(max_body_bytes=2000))
    r = c.post("/prefill/document", files={"file": ("a.csv", b"a,b\n" + b"1,2\n" * 1000)})
    assert r.status_code == 413


def test_security_headers() -> None:
    c = client(SecuritySettings())
    h = c.get("/skills").headers
    assert h["cache-control"] == "no-store" and h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert h["strict-transport-security"] == "max-age=31536000"
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert "content-security-policy" not in c.get("/docs").headers  # Swagger uses a CDN


# ------------------------------------------------------------------ privacy, retention


def test_privacy_route_reports_what_is_kept() -> None:
    env = {
        "MODEL_PROVIDER": "infomaniak",
        "MODEL_BASE_URL": "https://api.infomaniak.com/2/ai/1/openai/v1",
        "MODEL_API_KEY": KEY,
        "MODEL_DATA_LOCATION": "CH",
        "PERITUS_OPERATOR": "Example Sàrl",
    }
    settings = SecuritySettings()
    info = privacy_info(env, settings)
    assert info["stores_content"] is False and info["logs_content"] is False
    assert info["model"]["host"] == "api.infomaniak.com"
    assert info["model"]["data_location"] == "CH" and info["operator"] == "Example Sàrl"
    c = client(settings, privacy=info)
    body = c.get("/privacy").text
    assert KEY not in body and '"stores_content":false' in body
    assert privacy_info({}, settings)["model"] is None


def test_api_from_env_keeps_no_traces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from peritus import api

    traces = tmp_path / "traces"
    monkeypatch.chdir(tmp_path)
    for key, value in {
        "PERITUS_SKILLS_DIR": str(SKILLS),
        "PERITUS_TRACES_DIR": str(traces),
        "MODEL_PROVIDER": "none",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("PERITUS_API_KEEP_TRACES", raising=False)
    body = {
        "operation": "add_vat",
        "values": {"amount": 100, "date": "2026-06-30"},
        "explain": False,
    }
    r = TestClient(api._app_from_env()).post("/skills/swiss-vat/run", json=body)
    assert r.status_code == 200, r.text
    assert not traces.exists()
    monkeypatch.setenv("PERITUS_API_KEEP_TRACES", "1")  # the operator opts in...
    with pytest.raises(ValueError, match="PERITUS_TRACES_KEY"):
        api._app_from_env()  # ...but traces are only kept encrypted
    monkeypatch.setenv("PERITUS_TRACES_KEY", encryption.new_key())
    TestClient(api._app_from_env()).post("/skills/swiss-vat/run", json=body)
    saved = list(traces.iterdir())
    assert saved and all(p.name.endswith(".json.enc") for p in saved)
    assert b"2026-06-30" not in saved[0].read_bytes()


# ------------------------------------------------------------------ uploads


@pytest.mark.parametrize(
    ("raw", "safe"),
    [
        ("../../etc/passwd.csv", "passwd.csv"),
        ("C:\\Users\\me\\salaires.csv", "salaires.csv"),
        ("bad\x00\x1bname.csv", "badname.csv"),
        ("", "upload"),
        (".env", "env"),
    ],
)
def test_safe_name(raw: str, safe: str) -> None:
    assert safe_name(raw) == safe


def test_safe_name_bounds_length_and_keeps_suffix() -> None:
    name = safe_name("a" * 500 + ".csv")
    assert len(name) <= 120 and name.endswith(".csv")


def test_upload_name_is_sanitised() -> None:
    doc = read_document("../../secret/data.csv", b"a,b\n1,2\n")
    assert doc.name == "data.csv"


def test_binary_disguised_as_csv_is_refused() -> None:
    with pytest.raises(InputValidationError, match="binary"):
        read_document("data.csv", b"a,b\n\x00\x01\x02")


def test_too_many_columns_is_refused() -> None:
    header = ",".join(f"c{i}" for i in range(MAX_COLUMNS + 1)).encode()
    with pytest.raises(InputValidationError, match="columns"):
        read_document("wide.csv", header + b"\n")


@pytest.mark.parametrize(
    "data",
    [
        b"%PDF-1.7\n" + b"\xff" * 200,
        b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\ntrailer << /Root 1 0 R >>",
        b"%PDF-",
    ],
)
def test_damaged_pdf_is_refused_not_crashing(data: bytes) -> None:
    pytest.importorskip("pdfplumber")
    with pytest.raises(InputValidationError):
        read_document("x.pdf", data)


# ------------------------------------------------------------------ shared limits (Redis)


class FakePipeline:
    def __init__(self, store: dict[str, int], fail: bool) -> None:
        self.store, self.fail, self.ops = store, fail, []

    def incr(self, key: str) -> None:
        self.ops.append(("incr", key))

    def expire(self, key: str, seconds: int) -> None:
        self.ops.append(("expire", key, seconds))

    async def execute(self) -> list:
        if self.fail:
            raise ConnectionError("redis down")
        out = []
        for op in self.ops:
            if op[0] == "incr":
                self.store[op[1]] = self.store.get(op[1], 0) + 1
                out.append(self.store[op[1]])
            else:
                out.append(True)
        return out


class FakeRedis:
    def __init__(self, fail: bool = False) -> None:
        self.store: dict[str, int] = {}
        self.fail = fail

    def pipeline(self, transaction: bool = True) -> FakePipeline:
        return FakePipeline(self.store, self.fail)


async def test_redis_limiter_fixed_window() -> None:
    from peritus.security import RedisRateLimiter

    now = [120.0]
    redis = FakeRedis()
    limiter = RedisRateLimiter(redis, clock=lambda: now[0])
    assert await limiter.check("all", "ip:1.2.3.4", 2) is None
    assert await limiter.check("all", "ip:1.2.3.4", 2) is None
    assert await limiter.check("all", "ip:1.2.3.4", 2) == pytest.approx(60.0)
    assert await limiter.check("all", "ip:5.6.7.8", 2) is None  # per client
    now[0] = 180.0  # next window
    assert await limiter.check("all", "ip:1.2.3.4", 2) is None
    assert await limiter.check("all", "x", 0) is None
    assert not any("1.2.3.4" in k for k in redis.store)  # client ids are hashed


async def test_redis_limiter_fails_open() -> None:
    from peritus.security import RedisRateLimiter

    limiter = RedisRateLimiter(FakeRedis(fail=True))
    assert await limiter.check("all", "a", 1) is None
    assert await limiter.check("all", "a", 1) is None


def test_shared_limiter_in_the_app() -> None:
    from peritus.security import RedisRateLimiter

    redis = FakeRedis()
    rt = Runtime(SkillRegistry.discover(SKILLS), default_registry(), None, retry_delay_s=0)
    settings = SecuritySettings(rate_limit_per_minute=1)
    first, second = (  # two instances sharing one Redis
        TestClient(create_app(rt, security=settings, rate_limiter=RedisRateLimiter(redis)))
        for _ in range(2)
    )
    assert first.get("/skills").status_code == 200
    assert second.get("/skills").status_code == 429


def test_redis_url_is_read_but_never_shown() -> None:
    s = SecuritySettings.from_env({"PERITUS_API_RATE_LIMIT_REDIS_URL": "rediss://:pw@host:6379/0"})
    assert s.redis_url == "rediss://:pw@host:6379/0" and "pw" not in repr(s)
    assert "pw" not in str(privacy_info({}, s))


def test_redis_limiter_from_url() -> None:
    pytest.importorskip("redis")
    from peritus.security import RedisRateLimiter

    limiter = RedisRateLimiter.from_url("redis://localhost:6379/0")  # connects lazily
    assert limiter.window_s == 60
