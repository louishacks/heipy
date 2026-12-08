"""IBAN, BIC and clearing number checks (`peritus.tools.iban`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from peritus.errors import ToolError
from peritus.tools.iban import IbanInput, IbanResult, VerifyInput, check_iban, verify

SKILL = Path(__file__).resolve().parents[1] / "skills" / "iban-check"


def run(**payload: object) -> IbanResult:
    request = IbanInput.model_validate(payload)
    result = check_iban(request)
    checked = verify(VerifyInput(request=request, computed=result))
    assert checked.consistent, checked
    return result


def test_swiss_iban_with_its_bank() -> None:
    r = run(operation="iban", iban="ch56 0483-5012 3456 7800 9")
    assert r.valid and r.formatted == "CH56 0483 5012 3456 7800 9"
    assert (r.country, r.check_digits, r.bank_code, r.account) == (
        "CH", "56", "04835", "012345678009",
    )  # fmt: skip
    assert r.qr_iban is False
    assert r.bank and r.bank.short_name == "UBS Switzerland AG" and r.bank.bic == "UBSWCHZH80A"
    assert r.sources[0].institution == "SIX Interbank Clearing"


def test_qr_iban_and_foreign_ibans() -> None:
    qr = run(operation="iban", iban="CH44 3199 9123 0008 8901 2")
    assert qr.valid and qr.qr_iban and "QR reference" in " ".join(qr.assumptions)
    de = run(operation="iban", iban="DE89 3704 0044 0532 0130 00")
    assert de.bank and de.bank.name == "Commerzbank" and de.qr_iban is None
    li = run(operation="iban", iban="LI21 0881 0000 2324 013A A")
    assert li.bank and li.bank.name == "LGT Bank AG"


@pytest.mark.parametrize(
    ("iban", "problem"),
    [
        ("CH56 0483 5012 3456 7800 8", "check digits"),
        ("CH56 0483 5012 3456 7800", "wrong length"),
        ("XX56 0483 5012 3456 7800 9", "country code"),
    ],
)
def test_invalid_ibans_are_explained_not_corrected(iban: str, problem: str) -> None:
    r = run(operation="iban", iban=iban)
    assert not r.valid and problem in r.problems[0]
    assert r.formatted is None and r.bank is None


def test_bic() -> None:
    post = run(operation="bic", bic="POFICHBEXXX")
    assert post.valid and post.banks[0].bank_code == "09000"
    ubs = run(operation="bic", bic="UBSWCHZH")  # BIC8 covers the branches
    assert "UBS Switzerland AG" in ubs.display and ubs.banks[0].bank_code == "00230"
    assert not run(operation="bic", bic="POFICHB").valid
    unknown = run(operation="bic", bic="ABCDCHZZ")
    assert unknown.valid and unknown.banks == [] and unknown.problems


def test_clearing() -> None:
    r = run(operation="clearing", clearing="230")
    assert r.input == "00230" and r.bank and r.bank.short_name == "UBS Switzerland AG"
    missing = run(operation="clearing", clearing="12345")
    assert not missing.valid and missing.bank is None
    with pytest.raises(ToolError, match="3 to 5 digits"):
        run(operation="clearing", clearing="123456")


def test_verify_catches_a_wrong_split() -> None:
    request = IbanInput.model_validate({"operation": "iban", "iban": "CH5604835012345678009"})
    wrong = check_iban(request).model_copy(update={"bank_code": "04836"})
    assert not verify(VerifyInput(request=request, computed=wrong)).consistent


def test_schemas_are_up_to_date() -> None:
    for name, model in (("input.json", IbanInput), ("output.json", IbanResult)):
        assert json.loads((SKILL / "schemas" / name).read_text()) == model.model_json_schema()
    for example in (SKILL / "examples").glob("*.json"):
        run(**json.loads(example.read_text()))
