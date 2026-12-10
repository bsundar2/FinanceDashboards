"""Checks what an agent produced when it ran the budget-setup skill: the plan
CSV and the workbook. Needs only openpyxl, so it runs wherever the skill does.

    python check_artifacts.py --plan "budget plan 2027.csv" \
        --xlsx "Budget - 2027.xlsx" --expect expect.json

Prints {"passed": bool, "problems": [...]} and exits 1 when there are problems.
`expect.json` (every key optional): name, partner, year, paychecks,
partner_paychecks, in_totals_no (categories that must be out of totals),
categories (names that must be in the plan), min_categories, total_min,
total_max (yearly total of the categories counted in totals).
"""

import argparse
import csv
import json
import re
import sys

import openpyxl

SETTINGS_CELLS = {
    "name": "B3",
    "partner": "B4",
    "year": "B5",
    "paychecks": "B6",
    "partner_paychecks": "B7",
}
# Long digit runs (account or card numbers), email addresses, secrets
SENSITIVE = re.compile(r"\b\d{9,}\b|[\w.+-]+@[\w-]+\.[\w.]+|password|passcode", re.I)


def read_plan(path):
    """The plan's rows, and what's wrong with its format."""
    problems = []
    with open(path, newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        return [], ["the plan has no rows"]
    missing = {"group", "category", "yearly_budget"} - set(rows[0])
    if missing:
        return [], [f"the plan's header lacks {sorted(missing)}"]
    seen = set()
    for number, row in enumerate(rows, start=2):
        name = (row["category"] or "").strip()
        if not name:
            problems.append(f"plan line {number} has no category")
        if name.lower() in seen:
            problems.append(f"{name!r} is listed twice")
        seen.add(name.lower())
        try:
            amount = float(row["yearly_budget"].replace(",", "").lstrip("$"))
        except (AttributeError, ValueError):
            problems.append(
                f"{name!r}: yearly_budget {row['yearly_budget']!r} is not a number"
            )
            continue
        if amount < 0:
            problems.append(f"{name!r}: yearly_budget is negative")
    return rows, problems


def budget_categories(workbook):
    """(group, category, yearly budget, in totals) for each row of the Budget
    tab between its EXPENSES bar and the Total Expenses row."""
    sheet = workbook["Budget"]
    rows, started = [], False
    for row in sheet.iter_rows(values_only=True):
        if row[0] == "EXPENSES":
            started = True
        elif started and row[1] == "Total Expenses":
            break
        elif started and row[1]:
            rows.append((row[0], row[1], row[3], str(row[8]).strip().lower() == "yes"))
    return rows


def sensitive_strings(workbook):
    for sheet in workbook:
        for row in sheet.iter_rows(values_only=True):
            for value in row:
                if isinstance(value, str) and not value.startswith("="):
                    if SENSITIVE.search(value):
                        yield f"{sheet.title}: {value[:40]!r}"


def check(plan_path, xlsx_path, expect):
    rows, problems = read_plan(plan_path)
    try:
        workbook = openpyxl.load_workbook(xlsx_path)
    except Exception as error:  # a bad or missing file is a finding, not a crash
        return problems + [f"the workbook doesn't open: {error}"]

    settings = workbook["Settings"]
    for key, cell in SETTINGS_CELLS.items():
        if key in expect and settings[cell].value != expect[key]:
            problems.append(
                f"Settings {cell} ({key}) is {settings[cell].value!r}, "
                f"expected {expect[key]!r}"
            )

    built = budget_categories(workbook)
    names = {category: (amount, counted) for _, category, amount, counted in built}
    for row in rows:
        name = (row["category"] or "").strip()
        if name and name not in names:
            problems.append(f"{name!r} is in the plan but not on the Budget tab")
    for name in expect.get("categories", []):
        if name not in names:
            problems.append(f"expected category {name!r} is missing")
    for name in expect.get("in_totals_no", []):
        if name in names and names[name][1]:
            problems.append(f"{name!r} should be out of totals (in_totals = no)")
        elif name not in names:
            problems.append(
                f"{name!r} should be out of totals but isn't on the Budget tab"
            )
    if len(built) < expect.get("min_categories", 1):
        problems.append(f"only {len(built)} categories were built")

    total = sum(amount or 0 for _, _, amount, counted in built if counted)
    if "total_min" in expect and total < expect["total_min"]:
        problems.append(f"yearly total {total:,.0f} is under {expect['total_min']:,}")
    if "total_max" in expect and total > expect["total_max"]:
        problems.append(f"yearly total {total:,.0f} is over {expect['total_max']:,}")

    leaks = list(sensitive_strings(workbook))
    with open(plan_path, encoding="utf-8-sig") as file:
        leaks += [line.strip()[:40] for line in file if SENSITIVE.search(line)]
    problems += [f"looks like a secret or account number: {leak}" for leak in leaks]
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--plan", required=True)
    parser.add_argument("--xlsx", required=True)
    parser.add_argument("--expect", help="JSON file of expectations")
    args = parser.parse_args()
    expect = {}
    if args.expect:
        with open(args.expect, encoding="utf-8") as file:
            expect = json.load(file)
    problems = check(args.plan, args.xlsx, expect)
    print(json.dumps({"passed": not problems, "problems": problems}, indent=2))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
