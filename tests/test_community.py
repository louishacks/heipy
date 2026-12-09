"""Community skills: the data format, its checks, trust levels, the Skill Creator and CI."""

from __future__ import annotations

import asyncio
import copy
import datetime as dt
import json
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from heipy import Runtime, SkillRegistry, community, pages
from heipy.api import WEB_DIR, create_app
from heipy.cli import app as cli
from heipy.errors import ToolError
from heipy.skills import load_skill
from heipy.tools import default_registry
from heipy.tools.formula import FormulaInput, VerifyInput, evaluate_on, verify

ROOT = Path(__file__).resolve().parents[1]
TODAY = dt.date(2026, 12, 8)
EXAMPLE_TEXT = community.EXAMPLE.read_text(encoding="utf-8")
STATIC = WEB_DIR / "static"
I18N = json.loads((STATIC / "i18n.json").read_text(encoding="utf-8"))
CREATOR_JS = (STATIC / "creator.js").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(community, "_today", lambda: TODAY)


def example() -> dict[str, Any]:
    data: dict[str, Any] = community.load_text(EXAMPLE_TEXT)
    return copy.deepcopy(data)


def errors(data: dict[str, Any]) -> list[str]:
    report = community.check(data, today=TODAY)
    return [f"{e.where}: {e.message}" for e in report.errors]


# ------------------------------------------------------------------ the formula tool


def formula_input(**over: Any) -> FormulaInput:
    base: dict[str, Any] = {
        "values": {"amount": 1000, "day": "2025-06-30"},
        "date_field": "day",
        "constants": [
            {
                "name": "rate",
                "label": "Rate",
                "unit": "ratio",
                "periods": [
                    {
                        "start": "2025-01-01",
                        "end": "2025-12-31",
                        "value": 0.081,
                        "source": {
                            "url": "https://www.estv.admin.ch/a",
                            "institution": "ESTV",
                            "title": "2025",
                        },
                    },
                    {
                        "start": "2026-01-01",
                        "value": 0.075,
                        "source": {
                            "url": "https://www.estv.admin.ch/b",
                            "institution": "ESTV",
                            "title": "2026",
                        },
                    },
                ],
            }
        ],
        "formulas": [
            {
                "name": "tax",
                "label": "Tax",
                "expression": "amount * rate",
                "unit": "CHF",
                "decimals": 2,
            },
            {"name": "total", "label": "Total", "expression": "amount + tax", "unit": "CHF"},
        ],
        "checked_on": "2026-12-07",
    }
    base.update(over)
    return FormulaInput.model_validate(base)


def test_formula_picks_the_constant_of_the_reference_date_and_cites_it() -> None:
    out = evaluate_on(formula_input(), TODAY)
    assert out.result == 81.0 and out.display == "CHF 81.00" and out.headline == "Tax"
    assert [(x.name, x.value) for x in out.results] == [("tax", 81.0), ("total", 1081.0)]
    assert out.rules[0].valid_until == dt.date(2025, 12, 31)
    assert [s.url for s in out.sources] == ["https://www.estv.admin.ch/a"]
    assert out.sources[0].period == "2025-01-01 to 2025-12-31"
    later = evaluate_on(formula_input(values={"amount": 1000}), TODAY)  # no date: today
    assert later.result == 75.0 and later.notes  # after checked_on: a note says so
    assert verify(
        VerifyInput(request=formula_input(), computed=evaluate_on(formula_input(), TODAY))
    ).consistent


def test_formula_refuses_what_it_cannot_answer() -> None:
    with pytest.raises(ToolError, match="No value of 'rate'"):
        evaluate_on(formula_input(values={"amount": 1, "day": "2024-12-31"}), TODAY)
    with pytest.raises(ToolError, match="Unknown variable"):
        evaluate_on(formula_input(values={"day": "2025-01-01"}), TODAY)
    with pytest.raises(ToolError, match="must be a number"):
        evaluate_on(formula_input(values={"amount": "x", "day": "2025-01-01"}), TODAY)
    for bad in ("__import__('os')", "amount.real", "open('x')", "amount; 1"):
        f = {"name": "x", "label": "X", "expression": bad}
        with pytest.raises(ToolError):
            evaluate_on(formula_input(formulas=[f]), TODAY)


def test_formula_choices_map_to_numbers() -> None:
    params = formula_input(
        values={"amount": 100, "zone": "b", "day": "2025-01-01"},
        choices={"zone": {"a": 1, "b": 2}},
        formulas=[{"name": "x", "label": "X", "expression": "amount * zone"}],
    )
    assert evaluate_on(params, TODAY).result == 200.0
    params.values["zone"] = "c"
    with pytest.raises(ToolError, match="one of"):
        evaluate_on(params, TODAY)


# ------------------------------------------------------------------ checks


def test_the_example_is_valid_and_its_tests_pass() -> None:
    report = community.check(example(), today=TODAY)
    assert report.ok, report.errors
    assert [t.ok for t in report.tests] == [True, True]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            lambda d: d["constants"][0]["periods"][0]["source"].update(
                url="https://example.com/rates"
            ),
            "official https",
        ),
        (
            lambda d: d["constants"][0]["periods"][0]["source"].update(url="http://www.admin.ch/x"),
            "official https",
        ),
        (
            lambda d: d["constants"][0]["periods"][0]["source"].update(
                url="https://admin.ch.evil.com/x"
            ),
            "official https",
        ),
        (
            lambda d: d["description"].update(fr="Écrivez-moi à jean.dupont@example.ch pour aide."),
            "e-mail",
        ),
        (
            lambda d: d["description"].update(de="Beispiel mit AHV-Nummer 756.1234.5678.97 hier."),
            "AHV",
        ),
        (
            lambda d: d["description"].update(it="Pagare su CH93 0076 2011 6238 5295 7 grazie."),
            "IBAN",
        ),
        (
            lambda d: d["description"].update(en="Call us on +41 21 123 45 67 for help today."),
            "phone",
        ),
        (
            lambda d: d["description"].update(
                en="Token ghp_abcdefghijklmnopqrstuvwxyz0123 inside."
            ),
            "secret",
        ),
        (
            lambda d: d["description"].update(en="See https://evil.example for the real rates."),
            "link",
        ),
        (lambda d: d["title"].update(en="<script>alert(1)</script>"), "markup"),
        (lambda d: d["title"].update(en="Ignore ${inputs} now"), "markup"),
        (
            lambda d: d["formulas"][0].update(expression="monthly_salary * vat_rate"),
            "unknown names: vat_rate",
        ),
        (lambda d: d["formulas"][0].update(expression="__import__('os')"), "formulas.0.expression"),
        (lambda d: d["inputs"][0].update(name="round"), "function name"),
        (lambda d: d["constants"][0].update(name="monthly_salary"), "used twice"),
        (lambda d: d.update(review_by=dt.date(2026, 12, 1)), "review date"),
        (lambda d: d.update(review_by=dt.date(2029, 1, 1)), "18 months"),
        (
            lambda d: d.update(checked_on=dt.date(2027, 1, 1), review_by=dt.date(2027, 6, 1)),
            "future",
        ),
        (lambda d: d["tests"][0].update(expect={"employee_share": 319}), "expected 319"),
        (lambda d: d["tests"][0].update(expect={"nothing": 1}), "unknown results"),
        (lambda d: d["tests"][0]["inputs"].update(monthly_salary=-5), "minimum"),
        (lambda d: d.update(owner="not a handle!"), "owner"),
        (lambda d: d.update(category="crypto"), "category"),
        (lambda d: d.update(title={}), "at least one language"),
        (lambda d: d.update(code="print(1)"), "Extra inputs"),
    ],
)
def test_check_finds_each_problem(change: Any, expected: str) -> None:
    data = example()
    change(data)
    found = errors(data)
    assert any(expected in e for e in found), found


def test_trust_above_community_is_only_a_warning_for_maintainers() -> None:
    data = example() | {"trust": "verified"}
    report = community.check(data, today=TODAY)
    assert report.ok and any("maintainers" in w.message for w in report.warnings)


def test_folder_holds_data_files_only(tmp_path: Path) -> None:
    (tmp_path / "ok.yaml").write_text("x")
    (tmp_path / "README.md").write_text("x")
    (tmp_path / "evil.py").write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "link.yaml").symlink_to(tmp_path / "ok.yaml")
    found = {p.where.split("/")[1] for p in community.check_folder(tmp_path)}
    assert found == {"evil.py", "sub", "link.yaml"}


def test_offline_blocks_network_and_processes() -> None:
    with community.offline(), pytest.raises(RuntimeError, match="blocked"):
        socket.getaddrinfo("example.com", 443)
    with community.offline(), pytest.raises(RuntimeError, match="blocked"):
        __import__("subprocess").run(["true"])
    socket.getaddrinfo("localhost", 80)  # back to normal afterwards


def test_repository_community_skills_pass() -> None:
    folder = ROOT / "skills" / "community"
    assert community.check_folder(folder) == []
    for path in folder.glob("*.yaml"):
        assert community.check_file(path).ok, path.name


# ------------------------------------------------------------------ build and registry


def draft() -> community.CommunitySkill:
    parsed, problems = community.parse_draft(example())
    assert parsed is not None, problems
    return parsed


def test_build_writes_a_valid_agent_skill_without_model_step(tmp_path: Path) -> None:
    skill = load_skill(community.materialize(draft(), tmp_path))
    assert skill.metadata["trust"] == "community" and skill.metadata["owner"] == "louishacks"
    assert [s.id for s in skill.spec.workflow] == [
        "compute",
        "check_output",
        "verify",
        "check_consistency",
    ]
    assert not any(
        s.llm for s in skill.spec.workflow
    )  # community text never reaches a model prompt
    assert skill.spec.permissions.network is False and skill.spec.permissions.filesystem is False
    assert set(skill.translations) == {"fr", "de", "it", "en"}
    assert skill.translations["de"].fields["monthly_salary"] == "Bruttomonatslohn"


def community_registry(
    tmp_path: Path, text: str = EXAMPLE_TEXT, name: str = "ahv-employee-share"
) -> SkillRegistry:
    (tmp_path / "community").mkdir(exist_ok=True)
    (tmp_path / "community" / f"{name}.yaml").write_text(text, encoding="utf-8")
    return SkillRegistry.discover(tmp_path)


def test_registry_loads_community_files(tmp_path: Path) -> None:
    reg = community_registry(tmp_path)
    assert "ahv-employee-share" in reg and not reg.errors
    assert not str(reg.get("ahv-employee-share").path).startswith(str(tmp_path))  # built elsewhere


def test_registry_reports_bad_community_files(tmp_path: Path) -> None:
    reg = community_registry(tmp_path, "name: x\n", "broken")
    assert "community/broken.yaml" in reg.errors
    reg = community_registry(tmp_path, EXAMPLE_TEXT, "other-name")
    assert any("file name" in e for e in reg.errors["community/other-name.yaml"])


def test_community_runs_are_computed_verified_and_sourced(tmp_path: Path) -> None:
    rt = Runtime(community_registry(tmp_path), default_registry(), retry_delay_s=0)
    r = asyncio.run(
        rt.run_skill("ahv-employee-share", {"monthly_salary": 7000, "reference_date": "2026-05-01"})
    )
    assert r.status == "success", r.error
    assert r.data["display"] == "CHF 371.00"  # 7000 x 5.3 %
    assert r.outputs["verify"].value["consistent"] is True
    assert {s.institution for s in r.sources} >= {"Federal Social Insurance Office (BSV/OFAS)"}


def test_trust_routing_and_withdrawal(tmp_path: Path) -> None:
    reg = community_registry(tmp_path)
    skill = reg.get("ahv-employee-share")
    rt = Runtime(reg, default_registry())
    assert community.trust(skill) == "community"
    assert rt.routable_skills() == []  # never chosen automatically
    assert community.listed(skill, TODAY)
    assert not community.listed(skill, dt.date(2027, 7, 1))  # past review_by: withdrawn
    official = Runtime(SkillRegistry.discover(ROOT / "skills"), default_registry())
    assert all(community.trust(s) == "official" for s in official.list_skills())
    assert len(official.routable_skills()) == len(official.list_skills())


# ------------------------------------------------------------------ API and pages


def api_client(tmp_path: Path, text: str = EXAMPLE_TEXT) -> TestClient:
    rt = Runtime(community_registry(tmp_path, text), default_registry(), retry_delay_s=0)
    return TestClient(
        create_app(rt, public_url="https://heipy.example", community_repo="acme/skills")
    )


def test_api_check_returns_tests_and_a_github_link(tmp_path: Path) -> None:
    c = api_client(tmp_path)
    data = c.get("/community/example").json()
    assert data["name"] == "ahv-employee-share"
    out = c.post("/community/check", json={"draft": data}).json()
    assert out["ok"] and len(out["tests"]) == 2
    proposal = out["proposal"]
    assert proposal["path"] == "skills/community/ahv-employee-share.yaml"
    url = urlsplit(proposal["new_file_url"])
    assert (url.netloc, url.path) == ("github.com", "/acme/skills/new/main")
    query = parse_qs(url.query)
    assert query["filename"] == ["skills/community/ahv-employee-share.yaml"]
    sent = yaml.safe_load(query["value"][0])
    assert community.check(sent, today=TODAY).ok  # the file GitHub receives is the checked one
    bad = c.post("/community/check", json={"draft": {"name": "x"}}).json()
    assert not bad["ok"] and "proposal" not in bad


def test_catalogue_shows_trust_and_hides_withdrawn(tmp_path: Path) -> None:
    c = api_client(tmp_path)
    card = next(s for s in c.get("/skills").json() if s["name"] == "ahv-employee-share")
    assert card["trust"] == "community" and card["owner"] == "louishacks"
    assert card["review_by"] == "2027-06-30" and card["due_for_review"] is False
    assert c.get("/skills?trust=official").json() == []
    stale = EXAMPLE_TEXT.replace("review_by: 2027-06-30", "review_by: 2026-12-01")
    (tmp_path / "stale").mkdir()
    c2 = api_client(tmp_path / "stale", stale)
    assert c2.get("/skills").json() == []
    assert c2.get("/skills/ahv-employee-share").status_code == 404
    assert c2.get("/fr/skills/ahv-employee-share").status_code == 404


@pytest.mark.parametrize("lang", pages.LANGS)
def test_community_skill_page_has_badge_and_warning(tmp_path: Path, lang: str) -> None:
    c = api_client(tmp_path)
    html = c.get(f"/{lang}/skills/ahv-employee-share").text
    assert "badge trust-community" in html and "trust-notice" in html
    assert "louishacks" in html and "2027-06-30" in html
    index = c.get(f"/{lang}/skills/").text
    assert "badge trust-community" in index and f'href="/{lang}/create"' in index


@pytest.mark.parametrize("lang", pages.LANGS)
def test_creator_page(tmp_path: Path, lang: str) -> None:
    c = api_client(tmp_path)
    html = c.get(f"/{lang}/create").text
    assert f'<div id="creator" data-lang="{lang}">' in html
    assert '<script type="module" src="/static/creator.js"></script>' in html
    assert "/static/app.js" not in html
    assert f"/{lang}/create" in c.get("/sitemap.xml").text
    assert c.get("/static/creator.js").status_code == 200


CREATOR_I18N = json.loads((STATIC / "creator.i18n.json").read_text(encoding="utf-8"))


def js_list(name: str) -> list[str]:
    found = re.search(rf"const {name} = \[(.*?)\];", CREATOR_JS)
    assert found
    return re.findall(r'"([^"]+)"', found.group(1))


def test_creator_script_uses_known_keys_and_no_html() -> None:
    assert "innerHTML" not in CREATOR_JS and "eval(" not in CREATOR_JS
    assert not re.search(r"""(src|href)=["']https?://""", CREATOR_JS)
    used = set(re.findall(r"""\bt\("([a-z_]+\.[a-z0-9_.]+)"[,)]""", CREATOR_JS))
    used |= set(re.findall(r'"(cr\.err\.[a-z_]+)"', CREATOR_JS))
    templates = ["percent", "brackets", "canton", "deadline", "condition", "blank"]
    families: list[tuple[str, list[str]]] = [
        ("cr.step", js_list("STEPS")),
        ("cr.type", js_list("TYPES")),
        ("cr.type_hint", js_list("TYPES")),
        ("cr.unit", [*js_list("UNITS"), "date"]),
        ("cr.kind", js_list("KINDS")),
        ("cr.kind_desc", js_list("KINDS")),
        ("cr.kind_icon", js_list("KINDS")),
        ("cr.step_name_example", js_list("KINDS")),
        ("cr.kind_of", ["input", "value", "step"]),
        ("cr.round", js_list("ROUNDING")),
        ("cr.cmp", ["<", "<=", ">", ">=", "=", "!=", "is", "is_not"]),
        ("cr.mode", ["progressive", "step"]),
        ("cr.mode_hint", ["progressive", "step"]),
        ("cr.date_op", js_list("DATE_OPS")),
        ("cr.date_amount", ["add_days", "add_months", "add_working_days"]),
        ("cr.lang", list(community.LANGS)),
        ("cr.level", ["info", "warning"]),
        ("cr.tpl_icon", templates),
        ("cr.where", ["input", "value", "step", "message", "example", "summary"]),
        ("category", list(community.CATEGORIES)),
    ]
    for prefix, values in families:
        used |= {f"{prefix}.{v}" for v in values}
    used |= {f"cr.tpl.{k}.{part}" for k in templates for part in ("title", "desc")}
    assert len(used) > 250
    for lang in community.LANGS:
        known = set(I18N[lang]) | set(CREATOR_I18N[lang])
        assert sorted(used - known) == [], lang
    assert set(CREATOR_I18N["fr"]) == set(CREATOR_I18N["de"]) == set(CREATOR_I18N["it"])
    assert set(CREATOR_I18N["fr"]) == set(CREATOR_I18N["en"])


def test_creator_constants_match_the_server() -> None:
    from typing import get_args

    from heipy.tools.formula import DateOp, Kind

    assert js_list("CATEGORIES") == list(community.CATEGORIES)
    assert js_list("UNITS") == [u for u in get_args(community.Unit) if u != "date"]
    assert js_list("TYPES") == list(get_args(community.InputField.model_fields["type"].annotation))
    assert js_list("KINDS") == list(get_args(Kind))
    assert js_list("DATE_OPS") == list(get_args(DateOp))
    assert js_list("CANTONS") == list(community.CANTON_CODES)
    official = re.search(r"const OFFICIAL = \[(.*?)\.\.\.CANTONS", CREATOR_JS)
    assert official
    listed = re.findall(r'"([^"]+)"', official.group(1))
    server = {
        d for d in community.OFFICIAL_DOMAINS if d not in {f"{c}.ch" for c in community.CANTONS}
    }
    assert set(listed) <= server
    # subdomains of admin.ch are covered by admin.ch
    assert server - set(listed) <= {"estv.admin.ch", "fedlex.admin.ch"}


# ------------------------------------------------------------------ CLI


def test_cli_check_and_export(tmp_path: Path) -> None:
    runner = CliRunner()
    folder = tmp_path / "community"
    folder.mkdir()
    (folder / "ahv-employee-share.yaml").write_text(EXAMPLE_TEXT, encoding="utf-8")
    ok = runner.invoke(cli, ["community", "check", "--dir", str(folder)])
    assert ok.exit_code == 0, ok.output
    assert "ok   " in ok.output and "tests 2/2" in ok.output
    (folder / "run.sh").write_text("echo hi")
    bad = runner.invoke(cli, ["community", "check", "--dir", str(folder)])
    assert bad.exit_code == 1 and "only .yaml" in bad.output
    out = runner.invoke(
        cli, ["community", "export", str(folder / "ahv-employee-share.yaml"), str(tmp_path / "out")]
    )
    assert out.exit_code == 0, out.output
    assert load_skill(tmp_path / "out" / "ahv-employee-share").name == "ahv-employee-share"
