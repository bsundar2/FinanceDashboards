"""Spending details over the Expense Log tabs: the merchants, the weekly
pace, the repeating charges worth reviewing, shared against solo spending and
the biggest purchases. Ported from SplitwiseToSheets's spending dashboard so
the Spending page reads the same sheet as the other pages (no Splitwise or
SQLite).

Everything takes the frame personal_finance.parse_expense_logs() returns: date,
description, category, my_share, key and split_type. A shared bill is one row
in each person's log, so merged() adds the halves up first; refunds are
negative rows and stay in the totals."""

import re

import pandas as pd

# The day-gap window a merchant's charges must (mostly) fall in, the divisor
# that turns a charge into a monthly cost, and how many charges it takes. An
# annual charge needs only two, since a year of data holds few more.
CADENCES = {
    "monthly": {"days": (25, 35), "divisor": 1, "min_occurrences": 3},
    "quarterly": {"days": (80, 100), "divisor": 3, "min_occurrences": 3},
    "annual": {"days": (350, 380), "divisor": 12, "min_occurrences": 2},
}

SELF_SPLIT = "self"


def merchant_key(description) -> str:
    """Letters and digits of a description, lower-cased: a merchant re-synced
    as "FasTrak", "Fas Trak " or "FASTRAK" still groups as one."""
    return re.sub(r"[^0-9a-z]+", "", str(description).casefold())


def merged(expenses: pd.DataFrame) -> pd.DataFrame:
    """One row per expense: the two halves of a shared bill (one in each
    person's log, same key) added up, with the first date, description and
    category and a split_type of "self" only when every half is."""
    columns = ["key", "date", "description", "category", "my_share", "shared"]
    if expenses.empty:
        return pd.DataFrame(columns=columns)
    split = expenses.get("split_type", pd.Series("", index=expenses.index))
    # A blank Split Type (an older export) can't say, so it counts as solo
    shared = ~split.fillna("").astype(str).str.lower().isin(["", SELF_SPLIT])
    table = (
        expenses.assign(shared=shared)
        .groupby("key", sort=False)
        .agg(
            date=("date", "min"),
            description=("description", "first"),
            category=("category", "first"),
            my_share=("my_share", "sum"),
            shared=("shared", "any"),
        )
        .reset_index()
    )
    return table.sort_values("date", kind="stable").reset_index(drop=True)[columns]


def weekly_spend(expenses: pd.DataFrame, weeks: int = 26) -> pd.DataFrame:
    """Spend per week (Monday to Sunday) over the last `weeks` weeks that
    have any data, every week present (0 if nothing was spent), as
    week (the Monday), total and count."""
    columns = ["week", "total", "count"]
    if expenses.empty:
        return pd.DataFrame(columns=columns)
    week = expenses["date"].dt.to_period("W-SUN")
    table = (
        expenses.assign(week=week)
        .groupby("week")["my_share"]
        .agg(total="sum", count="size")
    )
    full = pd.period_range(table.index.min(), table.index.max(), freq="W-SUN")
    table = table.reindex(full, fill_value=0).tail(weeks)
    table["count"] = table["count"].astype(int)
    table.index = table.index.start_time
    return table.rename_axis("week").reset_index()[columns]


def merchant_totals(expenses: pd.DataFrame, n: int = 15) -> pd.DataFrame:
    """The n merchants with the biggest total share: description (as first
    spelled), total, count and the average charge."""
    columns = ["description", "total", "count", "average"]
    if expenses.empty:
        return pd.DataFrame(columns=columns)
    table = (
        expenses.assign(_key=expenses["description"].map(merchant_key))
        .groupby("_key", sort=False)
        .agg(
            description=("description", "first"),
            total=("my_share", "sum"),
            count=("my_share", "size"),
            average=("my_share", "mean"),
        )
        .sort_values("total", ascending=False, kind="stable")
    )
    return table.head(n).reset_index(drop=True)[columns]


def concentration(expenses: pd.DataFrame, n: int = 5) -> dict:
    """What share of the spending (positive shares only) the n biggest
    merchants account for: top_total, total and pct (0-100)."""
    if expenses.empty:
        return {"top_total": 0.0, "total": 0.0, "pct": 0.0}
    spend = expenses[expenses["my_share"] > 0]
    total = float(spend["my_share"].sum())
    top = float(merchant_totals(spend, n)["total"].sum()) if total else 0.0
    return {
        "top_total": top,
        "total": total,
        "pct": round(top / total * 100, 1) if total else 0.0,
    }


def shared_vs_solo(merged_expenses: pd.DataFrame) -> dict:
    """Spending (positive shares of merged() expenses) split with someone
    against solo: shared_total, solo_total, shared_pct, shared_count,
    solo_count."""
    spend = merged_expenses[merged_expenses["my_share"] > 0]
    shared = spend["shared"].astype(bool)
    shared_total = float(spend.loc[shared, "my_share"].sum())
    solo_total = float(spend.loc[~shared, "my_share"].sum())
    total = shared_total + solo_total
    return {
        "shared_total": shared_total,
        "solo_total": solo_total,
        "shared_pct": round(shared_total / total * 100, 1) if total else 0.0,
        "shared_count": int(shared.sum()),
        "solo_count": int((~shared).sum()),
    }


def browse(
    merged_expenses: pd.DataFrame,
    categories=None,
    query: str = "",
    newest_first: bool = False,
    limit: int = 25,
) -> tuple[pd.DataFrame, int, float]:
    """Expenses to look through: those in `categories` (any when None) whose
    description or category contains the query (case ignored). Returns
    (the first `limit` rows, how many matched, their total share): biggest
    share first, refunds last, or newest first. A limit of None is every row.
    Columns: key, date, description, category, my_share, shared."""
    found = merged_expenses
    if categories is not None:
        found = found[found["category"].isin(set(categories))]
    query = query.strip().casefold()
    if query:
        text = (
            found["description"].astype(str) + " " + found["category"].astype(str)
        ).str.casefold()
        found = found[text.str.contains(query, regex=False)]
    columns = ["key", "date", "description", "category", "my_share", "shared"]
    found = (
        found.sort_values("date", ascending=False, kind="stable")
        if newest_first
        else found.sort_values("my_share", ascending=False, kind="stable")
    )
    shown = found if limit is None else found.head(limit)
    return (
        shown[columns].reset_index(drop=True),
        len(found),
        float(found["my_share"].sum()),
    )


def monthly_by_year(
    frames: dict, months_so_far: int | None = None, current_year: int | None = None
) -> pd.DataFrame:
    """Spend per calendar month (1-12) for each year in `frames` ({year:
    merged expenses}): one row per month, one column per year. The current
    year's months after `months_so_far` are NaN, so a chart stops there
    rather than falling to zero; every other year's empty months are 0."""
    table = pd.DataFrame(index=range(1, 13), dtype=object)
    for year, expenses in sorted(frames.items()):
        by_month = (
            expenses.groupby(expenses["date"].dt.month)["my_share"].sum()
            if len(expenses)
            else pd.Series(dtype=float)
        )
        values = [float(by_month.get(m, 0.0)) for m in range(1, 13)]
        if year == current_year and months_so_far is not None:
            values = [
                v if m <= months_so_far else float("nan")
                for m, v in enumerate(values, 1)
            ]
        table[year] = values
    return table


def yearly_by_group(frames: dict) -> pd.DataFrame:
    """Your share per category group and year: `frames` is {year: expenses
    with a `group` column}; rows are groups (biggest overall first), columns
    the years, and every cell present (0 if nothing was spent)."""
    parts = {
        year: expenses.groupby("group")["my_share"].sum()
        for year, expenses in sorted(frames.items())
    }
    table = pd.DataFrame(parts).fillna(0.0)
    return table.loc[table.sum(axis=1).sort_values(ascending=False).index]


def year_comparison(
    frames: dict,
    current_year: int,
    months_so_far: int,
    by: str = "group",
    min_change: float = 0.0,
) -> pd.DataFrame:
    """Each year's spending per group or sub-category, and how the current
    year compares with the year before over the same months.

    `frames` is {year: expenses with `group` and `category` columns}; `by` is
    "group", "category" or "tree" (a group's row followed by its
    sub-categories). Columns: label, group, level (0 for a group, 1 for a
    sub-category row under one), a column per year, `prior_same` (the previous
    year's first `months_so_far` months), `change` and `pct` (NaN when there's
    nothing to compare, or the earlier figure is 0). Biggest change first; a
    row whose change is under `min_change` is left out (a group stays when any
    of its sub-categories passes)."""
    years = sorted(frames)
    earlier = [y for y in years if y < current_year]
    prior = earlier[-1] if earlier else None

    def build(keys):
        table = pd.DataFrame(
            {y: frames[y].groupby(keys)["my_share"].sum() for y in years}
        ).fillna(0.0)
        same = pd.Series(0.0, index=table.index)
        if prior is not None:
            part = frames[prior]
            part = part[part["date"].dt.month <= months_so_far]
            same = part.groupby(keys)["my_share"].sum().reindex(table.index).fillna(0.0)
        table["prior_same"] = same if prior is not None else float("nan")
        table["change"] = table[current_year] - table["prior_same"]
        table["pct"] = (table["change"] / table["prior_same"]).where(
            table["prior_same"] > 0
        )
        table["_rank"] = table["change"].abs().fillna(table[current_year])
        return table.sort_values("_rank", ascending=False).drop(columns="_rank")

    def passes(row):
        change = row["change"]
        return min_change <= 0 or (pd.notna(change) and abs(change) >= min_change)

    def rows(table, level, label_of, group_of):
        out = table.reset_index(drop=True).copy()
        out.insert(0, "level", level)
        out.insert(0, "group", [group_of(i) for i in table.index])
        out.insert(0, "label", [label_of(i) for i in table.index])
        return out

    groups = build(["group"])
    cats = build(["group", "category"])
    keep_cats = cats[cats.apply(passes, axis=1)]
    if by == "group":
        return rows(groups[groups.apply(passes, axis=1)], 0, str, str)
    if by == "category":
        return rows(keep_cats, 1, lambda i: i[1], lambda i: i[0]).assign(level=0)
    parts = []
    for group in groups.index:
        children = keep_cats[keep_cats.index.get_level_values(0) == group]
        if not passes(groups.loc[group]) and children.empty:
            continue
        parts.append(rows(groups.loc[[group]], 0, str, str))
        parts.append(rows(children, 1, lambda i: i[1], lambda i: i[0]))
    if not parts:
        return rows(groups.iloc[0:0], 0, str, str)
    return pd.concat(parts, ignore_index=True)


def _price_tiers(amounts: list, tolerance: float) -> int:
    """How many price levels a sorted list of amounts falls into, each amount
    joining the running level while it is within `tolerance` of its mean, so
    one price rise counts as two levels, not as irregular."""
    tiers = [[amounts[0]]]
    for amount in amounts[1:]:
        mean = sum(tiers[-1]) / len(tiers[-1])
        if mean and abs(amount - mean) / mean <= tolerance:
            tiers[-1].append(amount)
        else:
            tiers.append([amount])
    return len(tiers)


def _cadence(median_gap: float) -> str | None:
    return next(
        (
            name
            for name, spec in CADENCES.items()
            if spec["days"][0] <= median_gap <= spec["days"][1]
        ),
        None,
    )


def recurring_charges(
    merged_expenses: pd.DataFrame,
    tolerance: float = 0.05,
    max_price_tiers: int = 2,
) -> pd.DataFrame:
    """Merchants with a regular, similarly priced repeating charge: likely
    subscriptions to review. A merchant qualifies when the median gap between
    its charges is monthly, quarterly or annual (CADENCES), most gaps are
    near that median, its amounts fall in at most `max_price_tiers` price
    levels (one price change) and it has enough charges for that cadence.

    Columns: description (latest spelling), cadence, count, amount (the
    latest price), monthly (that, per month), first_seen, last_seen; the
    biggest monthly cost first."""
    columns = [
        "description",
        "cadence",
        "count",
        "amount",
        "monthly",
        "first_seen",
        "last_seen",
    ]
    spend = merged_expenses[merged_expenses["my_share"] > 0]
    rows = []
    keys = spend["description"].map(merchant_key)
    for key, group in spend.groupby(keys):
        if not key:
            continue
        group = group.sort_values("date", kind="stable")
        amounts = group["my_share"]
        if _price_tiers(sorted(amounts), tolerance) > max_price_tiers:
            continue
        gaps = group["date"].diff().dt.days.dropna()
        if gaps.empty:
            continue
        median = gaps.median()
        cadence = _cadence(median)
        if cadence is None or len(group) < CADENCES[cadence]["min_occurrences"]:
            continue
        if (gaps.sub(median).abs() <= median * 0.35).mean() < 0.6:
            continue
        latest = amounts.iloc[-1]
        current = amounts[(amounts - latest).abs() <= latest * tolerance].mean()
        rows.append(
            {
                "description": group.iloc[-1]["description"],
                "cadence": cadence,
                "count": len(group),
                "amount": round(current, 2),
                "monthly": round(current / CADENCES[cadence]["divisor"], 2),
                "first_seen": group["date"].min().date(),
                "last_seen": group["date"].max().date(),
            }
        )
    if not rows:
        return pd.DataFrame(columns=columns)
    return (
        pd.DataFrame(rows)
        .sort_values("monthly", ascending=False, kind="stable")
        .reset_index(drop=True)[columns]
    )
