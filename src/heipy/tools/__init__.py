"""Tool registry and built-in primitives."""

from heipy.tools.registry import Tool, ToolCall, ToolRegistry


def default_registry() -> ToolRegistry:
    """A registry with every built-in primitive."""
    from heipy.tools import (
        accounts,
        audit,
        bank,
        bio,
        business,
        calc,
        checks,
        chem,
        closing,
        company,
        conversion,
        data,
        dossier,
        employment,
        family,
        finance,
        formula,
        fx,
        household,
        iban,
        kinetics,
        lab,
        law,
        ledger,
        linalg,
        measure,
        ode,
        orders,
        payments,
        payroll,
        pension,
        physics,
        places,
        prices,
        prob,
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
    chem.register(registry)
    lab.register(registry)
    bio.register(registry)
    linalg.register(registry)
    measure.register(registry)
    prob.register(registry)
    kinetics.register(registry)
    ode.register(registry)
    formula.register(registry)
    finance.register(registry)
    stats.register(registry)
    data.register(registry)
    tables.register(registry)
    checks.register(registry)
    swiss.register(registry)
    fx.register(registry)
    vat.register(registry)
    vatreturn.register(registry)
    company.register(registry)
    audit.register(registry)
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
    dossier.register(registry)
    prices.register(registry)
    bank.register(registry)
    orders.register(registry)
    places.register(registry)
    return registry


__all__ = ["Tool", "ToolCall", "ToolRegistry", "default_registry"]
