"""Display text of skills in fr/de/it (`translations.yaml`)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from peritus import Runtime, SkillRegistry, territory
from peritus.api import FILE_FIELDS, create_app
from peritus.catalog import FormField, forms, localize_form, translation_problems
from peritus.skills import Skill, SkillTranslation, load_skill
from peritus.tools import default_registry

SKILLS = Path(__file__).resolve().parents[1] / "skills"
REGISTRY = SkillRegistry.discover(SKILLS)
TRANSLATED = [s for s in REGISTRY.list() if s.translations]


def test_translations_load_without_errors() -> None:
    assert not {k: v for k, v in REGISTRY.errors.items() if "translations" in " ".join(v)}
    assert len(TRANSLATED) >= 16


@pytest.mark.parametrize("skill", TRANSLATED, ids=lambda s: s.name)
def test_translations_name_only_what_the_skill_has(skill: Skill) -> None:
    assert translation_problems(skill) == []


@pytest.mark.parametrize("skill", TRANSLATED, ids=lambda s: s.name)
def test_translations_cover_every_field_and_operation(skill: Skill) -> None:
    missing = []
    for lang, tr in skill.translations.items():
        if not tr.title:
            missing.append(f"{lang}: title")

        def walk(
            items: list[FormField], prefix: str, lang: str = lang, tr: SkillTranslation = tr
        ) -> None:
            for f in items:
                path = f"{prefix}{f.name}"
                if f.name not in FILE_FIELDS and path not in tr.fields and f.name not in tr.fields:
                    missing.append(f"{lang}: field {path}")
                missing.extend(
                    f"{lang}: choice {c!r} of {path}"
                    for c in f.choices or []
                    # numbers (1, 3, 12 months) read the same in every language
                    if str(c) not in tr.choices
                    and not isinstance(c, int | float)
                    # canton names come from the territory reference (`peritus.territory`)
                    and not (path in skill.spec.territory and territory.canton(str(c)))
                )
                if f.fields:
                    walk(f.fields, f"{path}.")

        for form in forms(skill):
            walk(form.fields, "")
            if form.operation and form.operation not in tr.operations:
                missing.append(f"{lang}: operation {form.operation}")
    assert missing == []


def test_localized_form_changes_text_only() -> None:
    vat = REGISTRY.get("swiss-vat")
    original = next(f for f in forms(vat) if f.operation == "effective_method")
    fr = localize_form(vat, original, "fr")
    assert fr.title == "Méthode effective"
    assert fr.json_schema == original.json_schema
    assert [f.name for f in fr.fields] == [f.name for f in original.fields]
    sales = next(f for f in fr.fields if f.name == "sales")
    assert sales.fields is not None
    assert [c.label for c in sales.fields][:1] == ["Montant"]
    category = next(c for c in sales.fields if c.name == "category")
    assert category.choice_labels == {
        "normal": "Taux normal",
        "reduced": "Taux réduit",
        "accommodation": "Taux spécial (hébergement)",
    }
    # A description with no translation is left out rather than shown in English.
    english = {f.name: f.description for f in original.fields}
    for f in fr.fields:
        assert f.description is None or f.description != english[f.name], f.name
    assert localize_form(vat, original, None) == original
    assert localize_form(vat, original, "rm") == original  # untranslated: unchanged


def test_api_serves_the_language_asked() -> None:
    rt = Runtime(REGISTRY, default_registry(), None)
    c = TestClient(create_app(rt))
    cards = {x["name"]: x for x in c.get("/skills", params={"lang": "de"}).json()}
    assert cards["swiss-vat"]["title"] == "Schweizer Mehrwertsteuer (MWST)"
    skill = c.get("/skills/swiss-payroll", params={"lang": "it"}).json()
    assert skill["card"]["title"] == "Salario svizzero"
    assert skill["forms"][0]["fields"][0]["label"] == "Salario lordo"
    assert c.get("/skills/swiss-payroll").json()["forms"][0]["fields"][0]["label"] == "Gross Salary"
    form = c.get("/skills/swiss-vat/form", params={"operation": "add_vat", "lang": "fr"}).json()
    assert form["title"] == "Ajouter la TVA"
    # Keyword search finds skills by their translated words too.
    found = [x["name"] for x in c.get("/skills", params={"q": "Kündigungsfrist"}).json()]
    assert "swiss-notice-period" in found


def test_bad_translations_are_reported(tmp_path: Path) -> None:
    skill_dir = tmp_path / "demo"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text("---\nname: demo\ndescription: Demo.\n---\nBody\n")
    (skill_dir / "translations.yaml").write_text("rm:\n  title: Demo\n")
    with pytest.raises(Exception, match="unknown language 'rm'"):
        load_skill(skill_dir)
    (skill_dir / "translations.yaml").write_text("fr:\n  titre: Démo\n")
    with pytest.raises(Exception, match="translations.yaml"):
        load_skill(skill_dir)
