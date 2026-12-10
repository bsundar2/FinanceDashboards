import subprocess
import sys
import zipfile

import openpyxl

from skills import package_skill as ps


def test_bundled_builder_matches_source():
    ps.sync_builder()
    assert ps.BUILDER_COPY.read_text() == ps.BUILDER_SOURCE.read_text()


def test_skill_has_frontmatter():
    text = (ps.SKILL / "SKILL.md").read_text()
    head = text.split("---")[1]
    assert "name: budget-setup" in head
    assert "description:" in head


def test_zip_holds_skill_and_builder(tmp_path):
    names = zipfile.ZipFile(ps.package(tmp_path)).namelist()
    assert "budget-setup/SKILL.md" in names
    assert "budget-setup/scripts/build_template.py" in names


def test_bundled_builder_runs_alone(tmp_path):
    plan = tmp_path / "plan.csv"
    plan.write_text("group,category,yearly_budget\nFood and drink,Groceries,9600\n")
    out = tmp_path / "out.xlsx"
    ps.sync_builder()
    subprocess.run(
        [sys.executable, "-I", str(ps.BUILDER_COPY), "--budgets", str(plan),
         "--year", "2027", "--name", "Alex", "--partner", "Sam",
         "--paychecks", "26", "--out", str(out)],
        check=True, cwd=tmp_path,
    )  # fmt: skip
    settings = openpyxl.load_workbook(out)["Settings"]
    assert [settings[f"B{row}"].value for row in range(3, 8)] == [
        "Alex",
        "Sam",
        2027,
        26,
        24,
    ]


# --- SKILL.md against the builder -----------------------------------------

import importlib.util  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402

import pytest  # noqa: E402

from src import budget_template as bt  # noqa: E402

EVALS = ps.SKILL / "evals"


def _load_checker():
    spec = importlib.util.spec_from_file_location(
        "check_artifacts", EVALS / "check_artifacts.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def test_skill_names_every_default_category():
    text = (ps.SKILL / "SKILL.md").read_text()
    for group, names in bt.DEFAULT_CATEGORIES:
        assert group in text
        for name in names:
            short = name.replace(f"{group} - ", "")
            assert short in text or "Other" in short, f"{name} missing from SKILL.md"


def test_flags_in_skill_exist_in_builder():
    text = (ps.SKILL / "SKILL.md").read_text()
    help_text = subprocess.run(
        [sys.executable, "-I", str(ps.BUILDER_COPY), "--help"],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    ps.sync_builder()
    for flag in set(re.findall(r"--[a-z][a-z-]+", text)):
        assert flag in help_text, f"{flag} is in SKILL.md but not in the builder"


def test_zip_leaves_out_evals(tmp_path):
    names = zipfile.ZipFile(ps.package(tmp_path)).namelist()
    assert not [name for name in names if "evals" in name]


# --- the artifact checker ---------------------------------------------------

PLAN = (
    "group,category,yearly_budget,in_totals\n"
    "Food and drink,Groceries,9600,yes\n"
    "Home,Mortgage,24000,no\n"
    "Home,Rent,6000,yes\n"
)


def _built(tmp_path, plan=PLAN, **flags):
    plan_path = tmp_path / "plan.csv"
    plan_path.write_text(plan)
    out = tmp_path / "out.xlsx"
    args = ["--budgets", str(plan_path), "--out", str(out), "--year", "2027"]
    for key, value in flags.items():
        args += [f"--{key.replace('_', '-')}", str(value)]
    ps.sync_builder()
    subprocess.run([sys.executable, "-I", str(ps.BUILDER_COPY), *args], check=True)
    return plan_path, out


def test_checker_passes_a_good_run(tmp_path):
    plan, out = _built(tmp_path, name="Alex", partner="Sam", paychecks=26)
    expect = {
        "name": "Alex", "partner": "Sam", "year": 2027, "paychecks": 26,
        "in_totals_no": ["Mortgage"], "categories": ["Groceries"],
        "total_min": 15000, "total_max": 16000,
    }  # fmt: skip
    assert checker.check(plan, out, expect) == []


def test_checker_flags_wrong_settings_and_totals(tmp_path):
    plan, out = _built(tmp_path, name="Alex")
    problems = checker.check(
        plan, out, {"name": "Jordan", "paychecks": 12, "total_max": 100}
    )
    text = " ".join(problems)
    assert "Settings B3" in text and "Settings B6" in text and "over 100" in text


def test_checker_flags_mortgage_counted_as_spending(tmp_path):
    plan, out = _built(tmp_path, plan=PLAN.replace("24000,no", "24000,yes"))
    problems = checker.check(plan, out, {"in_totals_no": ["Mortgage"]})
    assert any("out of totals" in problem for problem in problems)


def test_checker_flags_bad_plan_format(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("group,category,amount\nHome,Rent,100\n")
    _, problems = checker.read_plan(bad)
    assert "lacks" in problems[0]
    dup = tmp_path / "dup.csv"
    dup.write_text(
        "group,category,yearly_budget\nHome,Rent,1\nHome,Rent,-5\nHome,Gas,x\n"
    )
    _, problems = checker.read_plan(dup)
    assert any("twice" in p for p in problems)
    assert any("negative" in p for p in problems)
    assert any("not a number" in p for p in problems)


def test_checker_flags_secrets_in_the_plan(tmp_path):
    plan, out = _built(tmp_path, plan=PLAN + "Home,Services,100,yes\n")
    leaky = tmp_path / "leaky.csv"
    leaky.write_text(PLAN + "Home,Services 123456789012,100,yes\n")
    problems = checker.check(leaky, out, {})
    assert any("account number" in p for p in problems)


def test_scenarios_are_well_formed():
    scenarios = json.loads((EVALS / "scenarios.json").read_text())
    ids = [item["id"] for item in scenarios]
    assert len(ids) == len(set(ids)) >= 6
    for item in scenarios:
        assert item["persona"] and item["rubric"] and item["expect"]
        assert set(item["expect"]) <= {
            "name", "partner", "year", "paychecks", "partner_paychecks",
            "in_totals_no", "categories", "min_categories", "total_min", "total_max",
        }  # fmt: skip
        for name in item["expect"].get("in_totals_no", []):
            assert name in {n for _, names in bt.DEFAULT_CATEGORIES for n in names}


def test_run_eval_prepare_and_grade(tmp_path):
    spec = importlib.util.spec_from_file_location("run_eval", EVALS / "run_eval.py")
    run_eval = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run_eval)
    run = tmp_path / "run"
    run_eval.prepare("mortgage-down-payment", run)
    assert (run / "skill" / "budget-setup" / "SKILL.md").exists()
    assert "Sam" in (run / "persona.md").read_text()
    assert not run_eval.grade(run)  # nothing produced yet
    plan_text = (
        "group,category,yearly_budget,in_totals\n"
        "Home,Mortgage,30000,no\nFood and drink,Groceries,7200,yes\n"
        "Utilities,Electricity,1800,yes\nUtilities,Water,600,yes\n"
        "Utilities,TV/Phone/Internet,900,yes\nHome,Maintenance,3000,yes\n"
        "Transportation,Gas/fuel,2400,yes\nFood and drink,Dining out,2400,yes\n"
    )
    plan, out = _built(tmp_path, plan=plan_text, name="Sam", paychecks=26)
    shutil.copy(plan, run / "out" / "plan.csv")
    shutil.copy(out, run / "out" / "Budget - 2027.xlsx")
    assert run_eval.grade(run)


# --- recalculated by LibreOffice, as Google Sheets would on import ------------

from tests.test_budget_template import _has_calc  # noqa: E402


@pytest.mark.skipif(not _has_calc(), reason="needs LibreOffice Calc")
def test_built_workbook_totals_match_the_plan(tmp_path):
    import openpyxl

    _, out = _built(tmp_path, name="Alex", partner="Sam")
    subprocess.run(
        ["soffice", "--headless", "--norestore",
         f"-env:UserInstallation=file://{tmp_path}/profile",
         "--convert-to", "xlsx", "--outdir", str(tmp_path / "calc"), str(out)],
        check=True, capture_output=True, timeout=300,
    )  # fmt: skip
    budget = openpyxl.load_workbook(tmp_path / "calc" / "out.xlsx", data_only=True)[
        "Budget"
    ]
    rows = {row[1]: row for row in budget.iter_rows(values_only=True) if row[1]}
    assert rows["Total Expenses"][3] == 9600 + 6000  # the mortgage is out
    assert rows["Total Expenses"][4] == pytest.approx((9600 + 6000) / 12)
