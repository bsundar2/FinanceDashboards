"""Sets up and grades one behavioural run of the budget-setup skill.

    python run_eval.py prepare <scenario id> <run dir>   # skill + persona
    python run_eval.py grade <run dir>                   # artifacts + transcript

prepare builds the skill zip, unpacks it into <run dir>/skill (all the agent
under test sees), and writes <run dir>/persona.md for the agent playing the
user, plus any files the persona owns. Launch the two agents as described in
README.md, save the conversation to <run dir>/transcript.txt, and have the
agent under test save its outputs in <run dir>/out/. grade then runs
check_artifacts.py over them and looks for forbidden strings anywhere.
"""

import csv
import json
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TURN_BREAK = "\n\n=====\n\n"  # between turns of transcript.txt
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2]))

import check_artifacts  # noqa: E402

SIMULATOR = """You play a person being helped to set up a household budget by
an AI assistant. Stay in character, answer as this person would in a few
words, and give only what the assistant asks for. Never mention that you are
a simulation or that this is a test. If the assistant asks something your
character cannot know, say so. When the assistant says the workbook is built,
reply "thanks" and stop.

Your character:
"""


def scenarios():
    with open(HERE / "scenarios.json", encoding="utf-8") as file:
        return {item["id"]: item for item in json.load(file)}


def prepare(scenario_id, run_dir):
    from skills import package_skill

    scenario = scenarios()[scenario_id]
    run_dir = Path(run_dir)
    (run_dir / "out").mkdir(parents=True, exist_ok=True)
    archive = package_skill.package(run_dir)
    with zipfile.ZipFile(archive) as zipped:
        zipped.extractall(run_dir / "skill")
    archive.unlink()
    (run_dir / "persona.md").write_text(SIMULATOR + scenario["persona"] + "\n")
    (run_dir / "scenario.json").write_text(json.dumps(scenario, indent=2))
    for name, content in scenario.get("files", {}).items():
        (run_dir / name).write_text(content)
    print(f"Ready: {run_dir}")


def find_plan(out_dir):
    for path in sorted(out_dir.glob("*.csv")):
        with open(path, encoding="utf-8-sig", newline="") as file:
            header = next(csv.reader(file), [])
        if {"group", "category", "yearly_budget"} <= set(header):
            return path
    return None


def grade(run_dir):
    run_dir = Path(run_dir)
    scenario = json.loads((run_dir / "scenario.json").read_text())
    out_dir = run_dir / "out"
    plan = find_plan(out_dir)
    sheets = sorted(out_dir.glob("*.xlsx"))
    problems = []
    if plan is None:
        problems.append("no plan CSV (group, category, yearly_budget) in out/")
    if not sheets:
        problems.append("no .xlsx workbook in out/")
    if plan and sheets:
        problems += check_artifacts.check(plan, sheets[0], scenario["expect"])
    for path in [*out_dir.glob("*"), run_dir / "transcript.txt"]:
        if path.suffix in (".csv", ".txt") and path.exists():
            text = path.read_text(errors="ignore")
            if path.name == "transcript.txt":  # the persona's own lines may say it
                text = "\n".join(
                    block
                    for block in text.split(TURN_BREAK)
                    if not block.startswith("USER:")
                )
            problems += [
                f"{path.name} contains {word!r}"
                for word in scenario.get("forbidden", [])
                if word in text
            ]
    result = {
        "scenario": scenario["id"],
        "passed": not problems,
        "problems": problems,
        "rubric_for_a_judge": scenario.get("rubric", []),
    }
    print(json.dumps(result, indent=2))
    return not problems


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "prepare":
        prepare(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 3 and sys.argv[1] == "grade":
        sys.exit(0 if grade(sys.argv[2]) else 1)
    else:
        sys.exit(__doc__)
