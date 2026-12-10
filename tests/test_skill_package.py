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
