from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from peritus import catalog
from peritus.cli import app
from peritus.runtime import Runtime
from peritus.skills import SkillRegistry, load_skill
from tests.conftest import write_skill

SKILLS = Path(__file__).resolve().parents[1] / "skills"


@pytest.fixture(scope="module")
def registry() -> SkillRegistry:
    return SkillRegistry.discover(SKILLS)


def test_every_shipped_skill_has_a_card_and_valid_forms(registry):
    for skill in registry.list():
        c = catalog.card(skill)
        assert c.name == skill.name and c.title
        for f in catalog.forms(skill):
            assert "$ref" not in str(f.json_schema)
            assert f.fields, f"{skill.name}/{f.operation} has no fields"


def test_one_form_per_operation(registry):
    vat = registry.get("swiss-vat")
    ops = [f.operation for f in catalog.forms(vat)]
    assert ops == catalog.card(vat).operations
    assert "add_vat" in ops and "registration_check" in ops
    f = catalog.form(vat, "add_vat")
    names = [x.name for x in f.fields]
    assert "operation" not in names  # fixed by the form, not typed by a person
    amount = next(x for x in f.fields if x.name == "amount")
    assert amount.type == "number" and amount.required and amount.minimum == 0
    date = next(x for x in f.fields if x.name == "date")
    assert date.type == "date" and date.nullable and not date.required
    category = next(x for x in f.fields if x.name == "category")
    assert category.type == "choice" and category.choices == ["normal", "reduced", "accommodation"]
    assert category.default == "normal"


def test_form_without_operations(registry):
    f = catalog.form(registry.get("swiss-payroll"))
    assert f.operation is None
    assert next(x for x in f.fields if x.name == "gross_salary").required


def test_unknown_operation_lists_the_available_ones(registry):
    with pytest.raises(KeyError, match="add_vat"):
        catalog.form(registry.get("swiss-vat"), "nope")
    with pytest.raises(KeyError):
        catalog.form(registry.get("swiss-vat"))  # several operations: one must be named


def test_tables_lists_groups_and_maps(registry):
    sales = next(
        x
        for x in catalog.form(registry.get("swiss-vat"), "effective_method").fields
        if x.name == "sales"
    )
    assert sales.type == "table"
    assert [c.name for c in sales.fields] == ["amount", "category", "includes_vat"]
    values = catalog.form(registry.get("statistical-analysis"), "describe").fields[0]
    assert values.type == "number_list"
    creditor = next(
        x
        for x in catalog.form(registry.get("swiss-qr-bill"), "check").fields
        if x.name == "creditor"
    )
    assert creditor.type == "group" and {"name", "town"} <= {x.name for x in creditor.fields}
    variables = catalog.form(registry.get("exact-calculator")).fields[1]
    assert variables.type == "map"


def test_ratios_are_typed_as_percentages_and_converted_exactly(registry):
    vat = registry.get("swiss-vat")
    f = catalog.form(vat, "net_tax_rate_method")
    rate = next(x for x in f.fields if x.name == "net_tax_rate")
    assert rate.unit == "ratio" and rate.display == "percent"
    stored = catalog.from_display(f, {"turnover_incl_vat": 100000, "net_tax_rate": 6.2})
    assert stored == {
        "turnover_incl_vat": 100000,
        "net_tax_rate": 0.062,
        "operation": "net_tax_rate_method",
    }
    assert catalog.to_display(f, stored)["net_tax_rate"] == 6.2
    # Decimal arithmetic: no float drift on values that are not exact in binary.
    fin = catalog.form(registry.get("financial-calculator"), "compound_interest")
    assert catalog.from_display(fin, {"annual_rate": 0.7})["annual_rate"] == 0.007
    assert catalog.to_display(fin, {"annual_rate": 0.029})["annual_rate"] == 2.9
    assert catalog.from_display(fin, {"annual_rate": None})["annual_rate"] is None


def test_field_errors_follow_the_chosen_operation(registry):
    vat = registry.get("swiss-vat")
    errors = catalog.field_errors(
        vat.input_schema, {"operation": "add_vat", "amount": -3, "category": "x"}
    )
    assert {e.path for e in errors} == {"amount", "category"}
    assert catalog.field_errors(vat.input_schema, {"operation": "add_vat", "amount": 100}) == []
    missing = catalog.field_errors(vat.input_schema, {"operation": "add_vat"})
    assert [e.message for e in missing] == ["'amount' is a required property"]


def test_search_is_deterministic(registry):
    names = [c.name for c in catalog.search("TVA VAT MWST", registry.list())]
    assert names[0] == "swiss-vat"
    assert catalog.search("zzzz", registry.list()) == []
    accounting = catalog.catalog(registry.list(), category="accounting")
    assert {c.name for c in accounting} == {
        "swiss-vat",
        "swiss-payroll",
        "swiss-qr-bill",
        "iban-check",
        "payslip-check",
    }


def test_knowledge_skill_has_no_form(tmp_path):
    skill = load_skill(write_skill(tmp_path, "notes"))
    assert catalog.forms(skill) == []
    assert not catalog.card(skill).has_form


def test_recursive_schema_is_reported_by_validate(tmp_path):
    write_skill(
        tmp_path,
        "loop",
        spec={
            "inputs": {
                "type": "object",
                "properties": {"node": {"$ref": "#/$defs/Node"}},
                "$defs": {
                    "Node": {
                        "type": "object",
                        "properties": {"child": {"$ref": "#/$defs/Node"}},
                    }
                },
            }
        },
    )
    rt = Runtime(SkillRegistry.discover(tmp_path))
    assert any("cannot become a form" in p for p in rt.validate_skill("loop"))


def test_cli_form(registry):
    result = CliRunner().invoke(
        app, ["form", "swiss-vat", "-o", "add_vat", "--skills-dir", str(SKILLS)]
    )
    assert result.exit_code == 0, result.output
    assert '"operation": "add_vat"' in result.output and '"schema"' in result.output


def test_a_field_that_takes_a_file_says_which_kinds(registry):
    text = next(
        f
        for f in catalog.form(registry.get("csv-data-analyzer"), "profile").fields
        if f.name == "text"
    )
    assert text.documents == ["csv", "xlsx", "pdf"]  # Excel sheets and PDF tables arrive as CSV
    statement = catalog.forms(registry.get("qr-payment-reconciliation"))[0].fields
    assert [f.documents for f in statement if f.name == "statement"] == [["xml"]]
    vat = catalog.forms(registry.get("swiss-vat"))[0]
    assert all(f.documents is None for f in vat.fields)
