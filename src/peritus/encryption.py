"""Encryption at rest for the files Peritus writes with a person's values: run traces.

One standard mechanism, Fernet from `cryptography` (AES-128-CBC with HMAC-SHA256, a
timestamped and authenticated token), and one key from the environment,
`PERITUS_TRACES_KEY`. Generate it with `peritus keygen`. Keep it out of Git and away from
the traces it protects (the host's secret store, or a `.env` readable only by the
service). Losing the key makes the traces unreadable; that is acceptable for traces.

Everything else Peritus keeps on disk holds no personal data (the model usage ledger,
recorded public answers, benchmark results) or stays in memory (cache, uploads, rate
limits): see docs/encryption.md.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

KEY_ENV = "PERITUS_TRACES_KEY"
SUFFIX = ".json.enc"


def new_key() -> str:
    return Fernet.generate_key().decode("ascii")


def _fernet(key: str) -> Fernet:
    try:
        return Fernet(key.strip().encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise ValueError(
            f"{KEY_ENV} must be a Fernet key (32 bytes, url-safe base64); "
            "generate one with `peritus keygen`"
        ) from None


def check_key(key: str) -> str:
    """Return the key if it is usable, else raise ValueError (checked at startup)."""
    _fernet(key)
    return key.strip()


def encrypt(data: bytes, key: str) -> bytes:
    return _fernet(key).encrypt(data)


def decrypt(token: bytes, key: str) -> bytes:
    try:
        return _fernet(key).decrypt(token)
    except InvalidToken:
        raise ValueError("Cannot decrypt: wrong key or damaged file") from None
