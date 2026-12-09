"""Money helpers shared by the accounting tools: exact decimal arithmetic, rounding to
centimes (half up, as on Swiss invoices and payslips) and Swiss display format."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def dec(x: float | int | str | Decimal) -> Decimal:
    """Exact decimal of a number as written (0.1 stays 0.1, not its binary approximation)."""
    return x if isinstance(x, Decimal) else Decimal(str(x))


def cents(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def money(x: Decimal) -> float:
    """Rounded to the centime, as a float for JSON output."""
    return float(cents(x))


def display(amount: float | Decimal, currency: str = "CHF") -> str:
    """CHF 1'234.50"""
    return f"{currency} {float(amount):,.2f}".replace(",", "'")


def percent(rate: Decimal) -> str:
    """0.081 -> '8.1 %'"""
    return f"{(rate * 100).normalize():f} %"
