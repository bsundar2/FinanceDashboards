"""Next year's budget, drawn up from what the Expense Log tabs say you spend.

The Budget Planner page (src/planner_dashboard.py) is a thin layer over these
functions, like the Spending page over spending.py. Nothing here reads Google
Sheets: it takes the frames personal_finance.parse_expense_logs() returns
(date, description, category, my_share, key, split_type) and the Monthly
Expenses tab's sub-categories (personal_finance.parse_category_budgets()).

A suggestion for one sub-category is
    max(base, fixed) * (1 + growth) + one-off allowance
where
  base      what it costs a year at this year's pace (complete months only,
            expenses marked as one-offs left out), or the average of that and
            each earlier year's total ("average" basis);
  fixed     the yearly cost of its repeating charges that are still running
            (spending.recurring_charges()), a floor the base can't fall under;
  growth    one rate for everything, e.g. 3% for prices;
  allowance this year's one-offs in the category, kept as a yearly amount so
            the plan has room for a car repair or an annual fee.

Earlier years' one-offs aren't taken out of their totals (the picks are of
this year's expenses), so the "average" basis carries them.

The plan is exported as a CSV (plan_csv(): group, category, yearly_budget),
which `python -m src.budget_template --budgets plan.csv --year 2027` builds the
next year's workbook from."""

import csv
import io

import pandas as pd

from src import personal_finance as pf
from src import spending as sp

PACE = "pace"
AVERAGE = "average"
BASES = {
    PACE: "This year's pace",
    AVERAGE: "Average of this and earlier years",
}

ROW_COLUMNS = [
    "group",
    "category",
    "current",
    "pace",
    "last_year",
    "fixed",
    "one_off",
    "suggested",
]

CSV_COLUMNS = ["group", "category", "yearly_budget"]

# A repeating charge counts as still running when its last charge is within
# this many cadence gaps of today
_ACTIVE_GAPS = 1.5


def complete_months(year: int, today: pd.Timestamp) -> int:
    """Months of `year` that are over: all 12 for a past year, the ones
    before the current month for this year (a part month would pull a pace
    down), none for a future year."""
    if year < today.year:
        return 12
    if year > today.year:
        return 0
    return today.month - 1


def pace(expenses: pd.DataFrame, year: int, today: pd.Timestamp) -> pd.Series:
    """Each sub-category's yearly cost at the pace of `year`'s complete months
    so far: their total over their number, times 12. Empty when no month is
    complete yet."""
    months = complete_months(year, today)
    if not months or expenses.empty:
        return pd.Series(dtype=float)
    over = expenses[expenses["date"].dt.month <= months]
    return over.groupby("category")["my_share"].sum() / months * 12


def yearly_totals(expenses: pd.DataFrame) -> pd.Series:
    """What each sub-category cost in a complete earlier year."""
    if expenses.empty:
        return pd.Series(dtype=float)
    return expenses.groupby("category")["my_share"].sum()


def active_recurring(
    merged_expenses: pd.DataFrame, today: pd.Timestamp
) -> pd.DataFrame:
    """spending.recurring_charges() with a category and a yearly cost for each
    charge, leaving out the ones that look cancelled (no charge for 1.5 times
    their usual gap). The category is the one most of the merchant's expenses
    were filed under. Columns: description, category, cadence, amount,
    monthly, yearly, last_seen; the biggest yearly cost first."""
    columns = [
        "description",
        "category",
        "cadence",
        "amount",
        "monthly",
        "yearly",
        "last_seen",
    ]
    found = sp.recurring_charges(merged_expenses)
    if found.empty:
        return pd.DataFrame(columns=columns)
    keys = merged_expenses["description"].map(sp.merchant_key)
    categories = (
        merged_expenses.assign(_key=keys)
        .groupby("_key")["category"]
        .agg(lambda s: s.mode().iloc[0])
    )
    rows = []
    for charge in found.to_dict("records"):
        gap = max(sp.CADENCES[charge["cadence"]]["days"])
        age = (today - pd.Timestamp(charge["last_seen"])).days
        if age > gap * _ACTIVE_GAPS:
            continue
        rows.append(
            {
                "description": charge["description"],
                "category": categories.get(sp.merchant_key(charge["description"]), ""),
                "cadence": charge["cadence"],
                "amount": charge["amount"],
                "monthly": charge["monthly"],
                "yearly": round(charge["monthly"] * 12, 2),
                "last_seen": charge["last_seen"],
            }
        )
    if not rows:
        return pd.DataFrame(columns=columns)
    return (
        pd.DataFrame(rows)
        .sort_values("yearly", ascending=False, kind="stable")
        .reset_index(drop=True)[columns]
    )


def round_to_step(values: pd.Series, step: int) -> pd.Series:
    """values to the nearest `step` (0 or 1: whole dollars)."""
    if step <= 1:
        return values.round(0)
    return (values / step).round(0) * step


def plan_rows(
    expenses: pd.DataFrame,
    one_offs: pd.DataFrame,
    past_years: dict[int, pd.DataFrame],
    budgets: pd.DataFrame,
    recurring: pd.DataFrame,
    year: int,
    today: pd.Timestamp,
    growth: float = 0.0,
    basis: str = PACE,
    include_one_offs: bool = True,
    step: int = 10,
) -> pd.DataFrame:
    """One row per sub-category with the figures a yearly budget is set from.

    expenses is this year's everyday spending (one-offs already split off, as
    pf.split_marked() does) and one_offs the marked ones; past_years maps an
    earlier year to its whole log; budgets is the Monthly Expenses tab's
    group, category and monthly budget; recurring is active_recurring()'s
    table. year is the budget sheet's own year, the one whose spending sets
    the pace (the plan is for the year after it).

    Columns (all yearly): current, this year's budget (monthly x 12); pace,
    what this year's everyday spending comes to at its pace; last_year, the
    latest earlier year's total (0 without one); fixed, the repeating
    charges still running; one_off, this year's marked one-offs; suggested,
    see the module docstring. Rows with nothing in any column are left out;
    a category in the logs but not in the budgets is filed under Other."""
    if basis not in BASES:
        raise ValueError(f"basis must be one of {sorted(BASES)}")
    this_pace = pace(expenses, year, today)
    earlier = {y: yearly_totals(frame) for y, frame in sorted(past_years.items())}
    fixed = (
        recurring.groupby("category")["yearly"].sum()
        if not recurring.empty
        else pd.Series(dtype=float)
    )
    allowance = (
        one_offs.groupby("category")["my_share"].sum()
        if not one_offs.empty
        else pd.Series(dtype=float)
    )

    groups = dict(zip(budgets["category"], budgets["group"]))
    names = list(budgets["category"])
    extra = set(this_pace.index) | set(allowance.index) | set(fixed.index)
    for series in earlier.values():
        extra |= set(series.index)
    names += sorted(extra - set(names))
    table = pd.DataFrame(index=pd.Index(names, name="category"))
    table["group"] = [groups.get(n, pf.OTHER_GROUP) for n in names]
    table["current"] = (
        budgets.set_index("category")["monthly_budget"].reindex(names).fillna(0.0) * 12
    )
    table["pace"] = this_pace.reindex(names).fillna(0.0)
    latest = earlier[max(earlier)] if earlier else pd.Series(dtype=float)
    table["last_year"] = latest.reindex(names).fillna(0.0)
    table["fixed"] = fixed.reindex(names).fillna(0.0)
    table["one_off"] = allowance.reindex(names).fillna(0.0)

    pace_known = complete_months(year, today) > 0
    if basis == AVERAGE:
        figures = [series.reindex(names).fillna(0.0) for series in earlier.values()]
        if pace_known:
            figures.insert(0, table["pace"])
        base = pd.concat(figures, axis=1).mean(axis=1) if figures else table["pace"]
    elif pace_known:
        base = table["pace"]
    else:
        # In January there is no pace yet: last year's total stands in
        base = table["last_year"]
    suggested = base.combine(table["fixed"], max) * (1 + growth)
    if include_one_offs:
        suggested = suggested + table["one_off"]
    table["suggested"] = round_to_step(suggested.clip(lower=0), step)

    table = table[
        (table[["current", "pace", "last_year", "fixed", "one_off"]] != 0).any(axis=1)
    ]
    order = list(dict.fromkeys(budgets["group"])) + [pf.OTHER_GROUP]
    table = table.reset_index()
    table["_order"] = table["group"].map({g: i for i, g in enumerate(order)})
    table = table.sort_values("_order", kind="stable").drop(columns="_order")
    return table.reset_index(drop=True)[ROW_COLUMNS]


def plan_values(rows: pd.DataFrame, chosen: dict | None) -> pd.Series:
    """Each row's planned yearly amount, indexed by category: the figure
    chosen for it (the page's editor) where there is one, else the
    suggestion. A chosen category that isn't a row is ignored."""
    chosen = chosen or {}
    values = {
        row.category: float(chosen.get(row.category, row.suggested))
        for row in rows.itertuples()
    }
    return pd.Series(values, dtype=float)


def default_take_home(budget_items: dict) -> float:
    """Yearly take-home pay to plan against: the Budget tab's budgeted figure,
    else what was actually earned; 0 when the sheet has neither."""
    actual, budgeted = budget_items.get("take_home", (0.0, 0.0))
    return float(budgeted or actual or 0.0)


def reconcile(take_home: float, savings_rate: float, planned: float) -> dict:
    """Income against the plan: savings is the rate's share of take-home,
    envelope what's left to spend, and remaining what the plan leaves of it
    (negative: the plan spends more than the envelope)."""
    savings = take_home * savings_rate
    envelope = take_home - savings
    return {
        "take_home": take_home,
        "savings": savings,
        "envelope": envelope,
        "planned": planned,
        "remaining": envelope - planned,
    }


def group_summary(rows: pd.DataFrame, plan: pd.Series) -> pd.DataFrame:
    """Per category group, in the sheet's order: this year's budget and pace,
    the plan, and the plan's change against the pace."""
    table = rows.assign(plan=rows["category"].map(plan))
    out = table.groupby("group", sort=False)[
        ["current", "pace", "last_year", "plan"]
    ].sum()
    out["change"] = out["plan"] - out["pace"]
    return out.reset_index()


def plan_csv(rows: pd.DataFrame, plan: pd.Series) -> str:
    """The plan as CSV (group, category, yearly_budget), the file
    budget_template's --budgets reads. Whole dollars where the amount is one."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows.itertuples():
        amount = round(float(plan.get(row.category, row.suggested)), 2)
        writer.writerow(
            [row.group, row.category, int(amount) if amount.is_integer() else amount]
        )
    return out.getvalue()
