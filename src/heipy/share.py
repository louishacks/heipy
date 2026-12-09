"""Share links without storage: the confirmed inputs of a run, packed into a token.

A share token holds the skill, its operation and the values the person confirmed, compressed
and base64url-encoded. Nothing is stored on the server. The web app puts the token in the URL
fragment (`/#share=<token>`), which browsers never send to the server, and opening the link
runs the skill again on those values: the recipient sees a result recomputed by Python with
its sources, not a copy that could have been edited.

Tokens are not encrypted: whoever has the link can read the values in it. Results computed
from uploaded files cannot be shared this way (the file is not in the token).
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import zlib
from typing import Any

from pydantic import BaseModel, Field, ValidationError

VERSION = "p1"
MAX_TOKEN = 6000  # characters; a URL stays well under the 8 KB that browsers and proxies keep
MAX_JSON = 32_000  # bytes once decompressed (refuses zip bombs)


class Shared(BaseModel):
    skill: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    values: dict[str, Any]
    shared_on: dt.date


class ShareError(ValueError):
    pass


def encode(skill: str, values: dict[str, Any], *, today: dt.date | None = None) -> str:
    shared = Shared(skill=skill, values=values, shared_on=today or dt.date.today())
    raw = json.dumps(
        shared.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    if len(raw) > MAX_JSON:
        raise ShareError("These values are too large to share as a link")
    token = VERSION + "." + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode().rstrip("=")
    if len(token) > MAX_TOKEN:
        raise ShareError("These values are too large to share as a link")
    return token


def decode(token: str) -> Shared:
    token = token.strip()
    if len(token) > MAX_TOKEN:
        raise ShareError("Share token too long")
    version, _, body = token.partition(".")
    if version != VERSION or not body:
        raise ShareError("Unknown share token format")
    try:
        packed = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        inflate = zlib.decompressobj()
        raw = inflate.decompress(packed, MAX_JSON + 1)
        if len(raw) > MAX_JSON or inflate.unconsumed_tail:
            raise ShareError("Share token too large once decompressed")
        return Shared.model_validate(json.loads(raw.decode("utf-8")))
    except ShareError:
        raise
    except (ValueError, zlib.error, ValidationError) as exc:
        raise ShareError("Invalid share token") from exc
