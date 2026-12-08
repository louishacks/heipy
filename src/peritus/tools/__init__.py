"""Tool registry and built-in primitives."""

from peritus.tools.registry import Tool, ToolCall, ToolRegistry


def default_registry() -> ToolRegistry:
    """A registry with every built-in primitive."""
    from peritus.tools import (
        accounts,
        bank,
        business,
        calc,
        checks,
        closing,
        conversion,
        data,
        employment,
        family,
        finance,
        formula,
        household,
        iban,
        law,
        ledger,
        orders,
        payments,
        payroll,
        pension,
        physics,
        places,
        prices,
        rent,
        sme,
        stats,
        swiss,
        symbolic,
        tables,
        vat,
        vatreturn,
        workdays,
    )

    registry = ToolRegistry()
    calc.register(registry)
    symbolic.register(registry)
    physics.register(registry)
    conversion.register(registry)
    iban.register(registry)
    formula.register(registry)
    finance.register(registry)
    stats.register(registry)
    data.register(registry)
    tables.register(registry)
    checks.register(registry)
    swiss.register(registry)
    vat.register(registry)
    vatreturn.register(registry)
    payroll.register(registry)
    payments.register(registry)
    law.register(registry)
    rent.register(registry)
    pension.register(registry)
    workdays.register(registry)
    employment.register(registry)
    household.register(registry)
    family.register(registry)
    business.register(registry)
    sme.register(registry)
    ledger.register(registry)
    accounts.register(registry)
    closing.register(registry)
    prices.register(registry)
    bank.register(registry)
    orders.register(registry)
    places.register(registry)
    return registry


__all__ = ["Tool", "ToolCall", "ToolRegistry", "default_registry"]
