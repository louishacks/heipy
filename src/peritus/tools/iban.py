"""Check an IBAN or a BIC and name the bank, with `schwifty`.

`schwifty` checks the structure and the check digits of an IBAN (ISO 13616) or a BIC
(ISO 9362) and finds the bank in the bank registries it ships: for Switzerland the SIX
bank master (institution identifier, IID, also called the clearing number), for
Liechtenstein its own registry, for other countries their national registries.

`iban.verify` recomputes, without schwifty: the mod-97 check (python-stdnum), the IID and
account number of a Swiss or Liechtenstein IBAN, the QR-IBAN range and the BIC format.
"""

from __future__ import annotations

import importlib.metadata
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

from peritus.errors import ToolError
from peritus.result import Source
from peritus.tools.payments import QR_IID
from peritus.tools.registry import ToolRegistry
from peritus.verify import Verification, verification

SIX_BANK_MASTER = "https://api.six-group.com/api/epcd/bankmaster/v3/bankmaster.json"

_PROBLEMS = {
    "InvalidChecksumDigits": "The check digits do not match (mod 97): a character is wrong "
    "or two are swapped.",
    "InvalidLength": "The IBAN has the wrong length for its country.",
    "InvalidCountryCode": "The country code is not a country that uses IBANs.",
    "InvalidStructure": "The characters do not follow the country's IBAN format.",
    "InvalidBBANChecksum": "The national check digits of the account number do not match.",
    "InvalidBankCode": "The bank code is not valid for this country.",
    "InvalidAccountCode": "The account number is not valid for this country.",
    "InvalidBranchCode": "The branch code is not valid for this country.",
}


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IbanOp(_Input):
    """Check an IBAN and name its bank."""

    operation: Literal["iban"]
    iban: str = Field(min_length=5, max_length=50, description="The IBAN as written.")


class BicOp(_Input):
    """Check a BIC (SWIFT code) and name its bank."""

    operation: Literal["bic"]
    bic: str = Field(min_length=4, max_length=15, description="The BIC as written.")


class ClearingOp(_Input):
    """Name the Swiss bank of a clearing number (IID)."""

    operation: Literal["clearing"]
    clearing: str = Field(min_length=1, max_length=10, description="The clearing number.")


IbanRequest = Annotated[IbanOp | BicOp | ClearingOp, Field(discriminator="operation")]


class IbanInput(RootModel[IbanRequest]):
    """One check, selected by `operation`."""


class Bank(BaseModel):
    name: str
    short_name: str | None = None
    bic: str | None
    bank_code: str
    country: str
    status: str = Field(description="active, merged, closed or delisted.")
    successor_bank_code: str | None = None
    former_name: str | None = None


class IbanResult(BaseModel):
    operation: str
    valid: bool
    input: str = Field(description="The value checked, without spaces.")
    formatted: str | None = Field(default=None, description="IBAN in groups of four.")
    country: str | None = None
    check_digits: str | None = None
    bank_code: str | None = Field(
        default=None, description="Bank code; for CH and LI the IID (clearing number)."
    )
    account: str | None = Field(default=None, description="Account part of the IBAN.")
    qr_iban: bool | None = Field(
        default=None, description="CH/LI: an IID from 30000 to 31999 marks a QR-IBAN."
    )
    bank: Bank | None = None
    banks: list[Bank] = Field(default_factory=list, description="bic and clearing: matches.")
    problems: list[str]
    display: str
    assumptions: list[str]
    sources: list[Source]


def _compact(text: str) -> str:
    return re.sub(r"[\s\-.]", "", text).upper()


def _sources(country: str | None) -> list[Source]:
    version = importlib.metadata.version("schwifty")
    if country in (None, "CH"):
        return [
            Source(
                url=SIX_BANK_MASTER,
                institution="SIX Interbank Clearing",
                dataset_id="bankmaster-v3",
                title=f"Swiss bank master (IID), as shipped in schwifty {version}",
            )
        ]
    return [
        Source(
            url="https://github.com/mdomke/schwifty",
            institution="schwifty",
            title=f"Bank registry for {country} shipped in schwifty {version}",
            licence="MIT",
        )
    ]


def _bank(b: object) -> Bank:
    from schwifty.domain import Bank as SBank

    assert isinstance(b, SBank)
    return Bank(
        name=b.name,
        short_name=b.short_name,
        bic=b.bic or None,
        bank_code=b.bank_code,
        country=b.country_code,
        status=str(b.status),
        successor_bank_code=b.successor_bank_code,
        former_name=b.legacy_name,
    )


_ASSUMPTIONS = [
    "A valid IBAN only has correct check digits and format: it does not prove that the "
    "account exists or who holds it.",
]


def _check_iban(text: str) -> IbanResult:
    from schwifty import IBAN, exceptions

    compact = _compact(text)
    try:
        iban = IBAN(compact)
    except exceptions.SchwiftyException as exc:
        problem = _PROBLEMS.get(type(exc).__name__, str(exc))
        return IbanResult(
            operation="iban",
            valid=False,
            input=compact,
            country=compact[:2] or None,
            problems=[problem],
            display=f"{compact}: invalid. {problem}",
            assumptions=["Never guess a corrected IBAN: ask the account holder."],
            sources=[],
        )
    country = iban.country_code
    swiss = country in ("CH", "LI")
    qr = swiss and iban.bank_code.isdigit() and int(iban.bank_code) in QR_IID
    bank = _bank(iban.bank) if iban.bank else None
    problems: list[str] = []
    assumptions = list(_ASSUMPTIONS)
    if bank is None and swiss:
        problems.append(
            f"IID {iban.bank_code} is not in the bank registry: check it with the bank."
        )
    if bank and bank.status == "merged":
        assumptions.append(
            f"The IID {bank.bank_code} was merged into another bank: payments go to {bank.name}."
        )
    elif bank and bank.status != "active":
        assumptions.append(f"The IID {bank.bank_code} is no longer listed (closed or delisted).")
    if qr:
        assumptions.append("A QR-IBAN is only for QR-bills with a QR reference (QRR).")
    name = f" ({bank.name})" if bank else ""
    return IbanResult(
        operation="iban",
        valid=True,
        input=compact,
        formatted=iban.formatted,
        country=country,
        check_digits=iban.checksum_digits,
        bank_code=iban.bank_code or None,
        account=iban.account_code or None,
        qr_iban=qr if swiss else None,
        bank=bank,
        problems=problems,
        display=f"{iban.formatted}: valid{' QR-IBAN' if qr else ''}{name}",
        assumptions=assumptions,
        sources=_sources(country) if bank else [],
    )


def _check_bic(text: str) -> IbanResult:
    from schwifty import BIC, exceptions
    from schwifty.registry import get_banks_by_bic, get_banks_by_country

    compact = _compact(text)
    try:
        bic = BIC(compact)
    except exceptions.SchwiftyException:
        problem = "Not a valid BIC. A BIC has 8 or 11 characters (bank, country, location, "
        problem += "optional branch)."
        return IbanResult(
            operation="bic",
            valid=False,
            input=compact,
            problems=[problem],
            display=f"{compact}: invalid. {problem}",
            assumptions=[],
            sources=[],
        )
    found = get_banks_by_bic(compact)
    if not found and (len(compact) == 8 or compact.endswith("XXX")):
        # A BIC8 (or BIC11 ending in XXX) also covers the bank's branches: UBSWCHZH80A
        found = [
            b for b in get_banks_by_country(bic.country_code) if (b.bic or "")[:8] == compact[:8]
        ]
    found.sort(key=lambda b: (str(b.status) != "active", not b.primary, b.bank_code))
    banks = [_bank(b) for b in found]
    problems = [] if banks else ["The format is valid but no bank in the registry has this BIC."]
    names = {b.short_name or b.name for b in banks}
    shown = f" ({names.pop() if len(names) == 1 else banks[0].name})" if banks else ""
    return IbanResult(
        operation="bic",
        valid=True,
        input=compact,
        country=bic.country_code,
        banks=banks[:10],
        problems=problems,
        display=f"{compact}: valid format{shown}",
        assumptions=["Several clearing numbers can share one BIC."] if len(banks) > 1 else [],
        sources=_sources(bic.country_code) if banks else [],
    )


def _check_clearing(text: str) -> IbanResult:
    from schwifty.registry import get_banks_by_code

    digits = re.sub(r"\D", "", text)
    if not 3 <= len(digits) <= 5:
        raise ToolError("A Swiss clearing number (IID) has 3 to 5 digits")
    code = digits.zfill(5)
    banks = [_bank(b) for b in get_banks_by_code("CH", code)]
    problems = [] if banks else [f"No bank has the IID {code} in the SIX bank master."]
    qr = int(code) in QR_IID
    if qr:
        problems.append(f"{code} is a QR-IID (30000 to 31999), used only in QR-IBANs.")
    return IbanResult(
        operation="clearing",
        valid=bool(banks),
        input=code,
        country="CH",
        bank_code=code,
        qr_iban=qr,
        bank=banks[0] if banks else None,
        banks=banks[:10],
        problems=problems,
        display=f"IID {code}: {banks[0].name}" if banks else f"IID {code}: not found",
        assumptions=[],
        sources=_sources("CH") if banks else [],
    )


def check_iban(params: IbanInput) -> IbanResult:
    p = params.root
    if isinstance(p, IbanOp):
        return _check_iban(p.iban)
    if isinstance(p, BicOp):
        return _check_bic(p.bic)
    return _check_clearing(p.clearing)


class VerifyInput(BaseModel):
    request: IbanInput
    computed: IbanResult


_BIC = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?$")


def verify(params: VerifyInput) -> Verification:
    """The verdict and the parts of the IBAN, recomputed without schwifty."""
    from stdnum import iban as std_iban

    c = params.computed
    conditions: dict[str, bool] = {}
    if c.operation == "iban":
        if c.valid:
            conditions["mod 97 holds (python-stdnum)"] = std_iban.is_valid(c.input)
            conditions["formatted IBAN has the same characters"] = (c.formatted or "").replace(
                " ", ""
            ) == c.input
            if c.country in ("CH", "LI"):
                conditions["IID = characters 5 to 9"] = c.bank_code == c.input[4:9]
                conditions["account = characters 10 to 21"] = c.account == c.input[9:]
                conditions["QR-IBAN = IID 30000 to 31999"] = c.qr_iban == (
                    int(c.input[4:9]) in QR_IID
                )
    elif c.operation == "bic":
        if c.valid:
            conditions["BIC format (ISO 9362)"] = bool(_BIC.match(c.input))
        conditions["every bank has this BIC"] = all(
            (b.bic or "")[:8] == c.input[:8] for b in c.banks
        )
    else:
        conditions["every bank has this IID"] = all(b.bank_code == c.input for b in c.banks)
    return verification([], "recomputed without schwifty", conditions=conditions)


def register(registry: ToolRegistry) -> None:
    registry.tool(
        "iban.check",
        description="Check an IBAN or a BIC (format and check digits) and name the bank; "
        "find the Swiss bank of a clearing number (IID).",
    )(check_iban)
    registry.tool(
        "iban.verify",
        description="Recompute an iban.check verdict without schwifty.",
        kind="validated",
    )(verify)
