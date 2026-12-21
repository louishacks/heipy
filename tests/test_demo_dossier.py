"""The fictitious client file of the pre-review page, dropped as a ZIP: every planted error is found.

Expected amounts are the ones listed in `scripts/make_demo_dossier.py` (`ERRORS`), typed
here again: the file is only a good demo if the checks find exactly what was planted.
"""

from __future__ import annotations

import io
import zipfile
from typing import Any

import pytest
from fastapi.testclient import TestClient

from heipy import Runtime, SkillRegistry
from heipy.api import WEB_DIR, create_app
from heipy.tools import default_registry

ZIP = WEB_DIR / "static" / "demo" / "menuiserie-exemple-sa.zip"
ROOT = WEB_DIR.parents[2]


@pytest.fixture(scope="module")
def client() -> TestClient:
    runtime = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry(), None)
    return TestClient(create_app(runtime))


@pytest.fixture(scope="module")
def texts(client: TestClient) -> dict[str, str]:
    """What the page does: XML as text, Excel and PDF through /prereview/read."""
    out = {}
    with zipfile.ZipFile(io.BytesIO(ZIP.read_bytes())) as z:
        for path in z.namelist():
            if path.endswith(".xml"):
                out[path] = z.read(path).decode()
            else:
                res = client.post("/prereview/read", files={"file": (path, z.read(path))})
                assert res.status_code == 200, res.text
                out[path] = res.json()["text"]
    return out


@pytest.fixture(scope="module")
def group(client: TestClient, texts: dict[str, str]) -> dict[str, Any]:
    files = [{"path": p, "head": x[:4000]} for p, x in texts.items()]
    res = client.post("/prereview/sort", json={"files": files}).json()
    assert [p.split("/")[-1] for p in res["unknown"]] == ["Contrat de bail atelier.pdf"]
    (g,) = res["groups"]
    return dict(g)


@pytest.fixture(scope="module")
def data(client: TestClient, texts: dict[str, str], group: dict[str, Any]) -> dict[str, Any]:
    values = {
        "year_end": f"{group['year']}-12-31",
        "trial_balance": texts[group["files"]["trial_balance"]],
        "journal": texts[group["files"]["journal"]],
        "bank_statement": texts[group["files"]["bank_statement"]],
        "declared_turnover": [v["amount"] for v in group["vat_returns"]],
        "ahv_wages": group["ahv_wages"]["amount"],
    }
    body = {"values": values, "as_typed": False, "explain": False}
    res = client.post("/skills/swiss-closing-prereview/run", json=body)
    assert res.status_code == 200, res.text
    return dict(res.json()["result"]["data"])


def test_client_year_and_figures_are_read(group: dict[str, Any]) -> None:
    assert (group["client"], group["year"]) == ("Menuiserie Exemple SA", 2025)
    assert set(group["files"]) == {"trial_balance", "journal", "bank_statement"}
    assert [v["period"][:5] for v in group["vat_returns"]] == ["01.01", "01.04", "01.07", "01.10"]
    assert group["ahv_wages"]["amount"] == 449800


def test_the_books_hold_together(data: dict[str, Any]) -> None:
    assert data["figures"]["imbalance"] == 0
    bank = data["bank_reconciliation"]
    assert bank["statement_lines"] - bank["matched"] == 2
    assert bank["unexplained"] == 0 and bank["not_on_statement"] == []


def test_every_planted_error_is_found_and_nothing_else(data: dict[str, Any]) -> None:
    main = [(f["check"], f["amount"]) for f in data["findings"] if f["severity"] != "info"]
    assert sorted(main) == sorted(
        [
            ("bank_difference", 4146),  # 6486 - 2340
            ("cash_negative", -312.4),
            ("bank_unbooked", -2340),
            ("bank_unbooked", 6486),
            ("vat_turnover_difference", 18600),
            ("wage_difference", 15000),
            ("duplicates", 0),
            ("after_year_end", 0),
        ]
    )


def test_leads_point_to_the_right_entries(data: dict[str, Any]) -> None:
    leads = {f["amount"]: {x["text"] for x in f["leads"]} for f in data["findings"] if f["leads"]}
    assert leads == {
        6486: {"Paiement 2025-083 Bureau Alpha Sàrl"},
        18600: {"Facture 2025-092 Hôtel Belle-Rive"},
        15000: {"Gratification direction"},
    }
    twice = next(f for f in data["findings"] if f["check"] == "duplicates")
    assert twice["count"] == 8  # two vouchers, net and VAT, debit and credit
    assert len(data["questions"]) == 5
