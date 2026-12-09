"""Guards on the deployment files: what is exposed, what is kept, what runs as root."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"


def _services() -> dict[str, dict]:
    compose = yaml.safe_load((DEPLOY / "compose.yaml").read_text(encoding="utf-8"))
    return compose["services"]


def test_only_caddy_publishes_ports() -> None:
    services = _services()
    assert [name for name, svc in services.items() if "ports" in svc] == ["caddy"]
    assert services["redis"]["network_mode"] == "none"


def test_redirect_hosts_default_never_asks_for_a_certificate() -> None:
    env = _services()["caddy"]["environment"]
    assert env["HEIPY_REDIRECT_HOSTS"].endswith(":-http://unused.invalid}")
    caddyfile = (DEPLOY / "Caddyfile").read_text(encoding="utf-8")
    assert "{$HEIPY_REDIRECT_HOSTS} {" in caddyfile
    assert "X-Robots-Tag" in caddyfile


def test_containers_are_locked_down() -> None:
    for name, svc in _services().items():
        assert svc["read_only"] is True, name
        assert svc["cap_drop"] == ["ALL"], name
        assert "no-new-privileges:true" in svc["security_opt"], name


def test_api_keeps_nothing_and_shares_limits_over_a_socket() -> None:
    env = _services()["heipy"]["environment"]
    assert env["HEIPY_API_KEEP_TRACES"] == ""
    assert env["HEIPY_TRACES_DIR"] == ""
    assert env["HEIPY_API_RATE_LIMIT_REDIS_URL"].startswith("unix://")
    command = _services()["redis"]["command"]
    assert command[command.index("--save") + 1] == ""
    assert command[command.index("--appendonly") + 1] == "no"


def test_image_runs_without_access_log_and_not_as_root() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "--no-access-log" in dockerfile
    assert "USER heipy" in dockerfile
    caddyfile = (DEPLOY / "Caddyfile").read_text(encoding="utf-8")
    assert "\tlog" not in caddyfile and "\n log" not in caddyfile


def test_no_secrets_or_state_in_git() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for entry in ("deploy/tofu/*.tfstate", "deploy/tofu/terraform.tfvars", ".env"):
        assert entry in ignored
    for path in DEPLOY.rglob("*"):
        assert path.name not in {"heipy.env", "terraform.tfvars", "terraform.tfstate"}
