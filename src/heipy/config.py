"""Configuration helpers."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path


def read_dotenv(path: Path) -> dict[str, str]:
    """Parse a simple .env file: KEY=VALUE lines, # comments, optional quotes.

    Values are never interpolated or executed.
    """
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load_env(
    dotenv: Path | None = Path(".env"), base: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Environment variables, with values from `.env` for keys not already set."""
    env = dict(os.environ if base is None else base)
    if dotenv is not None:
        for key, value in read_dotenv(dotenv).items():
            env.setdefault(key, value)
    return env


LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def require_tls(url: str, what: str, secure: str = "https", plain: str = "http") -> str:
    """Return `url` if it is encrypted in transit (`secure` scheme), else raise ValueError.

    The plain scheme is accepted only for this machine (localhost, 127.0.0.1, ::1), where
    nothing crosses a network.
    """
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme == secure and parts.hostname:
        return url
    if parts.scheme == plain and parts.hostname in LOCAL_HOSTS:
        return url
    raise ValueError(f"{what} must use {secure}:// (or {plain}://localhost on this machine)")
