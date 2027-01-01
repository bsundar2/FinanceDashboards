"""Parsing and analysis behind the personal finance dashboard
(src/finance_dashboard.py), kept out of the marimo cells so it can be unit
tested.

Everything here reads the yearly budget spreadsheet's tabs as raw cell
matrices (see read_values_from_sheets), since most of them are laid out as
reports with title rows above the header rather than as plain tables."""

import calendar
import re

import pandas as pd

from src.constants.gsheets import (
    BUDGET_SPREADSHEET_NAME_ENV_VAR,
    DEFAULT_BUDGET_SPREADSHEET_NAME,
    DEFAULT_HOLDINGS_SPREADSHEET_NAME,
    DIVIDENDS_LEDGER_SHEET_NAME,
    HOLDINGS_DUMP_SHEET_NAME,
    HOLDINGS_SPREADSHEET_NAME_ENV_VAR,
    INTEREST_LEDGER_SHEET_NAME,
)
from src.external_services.google_sheets import (
    aread_from_sheets,
    aread_values_from_sheets,
    clear_cache as clear_sheet_cache,
    read_from_sheets,
    read_values_from_sheets,
)
from src.runtime import env

EXPENSE_LOG_TAB = "Expense Log"
# The household template's second log, for the partner's share of each
# expense; older single-person sheets don't have it
PARTNER_EXPENSE_LOG_TAB = "Partner Expense Log"
# The older single-person sheet's hand-kept tab (dividends, interest, stock
# gain/loss); the household template has none, so it's read only if present
SAVINGS_LOG_TAB = "Savings Log"
MONTHLY_EXPENSES_TAB = "Monthly Expenses"
BUDGET_TAB = "Budget"
NET_WORTH_TAB = "Net Worth"
BUDGET_TABS = [EXPENSE_LOG_TAB, MONTHLY_EXPENSES_TAB, BUDGET_TAB, NET_WORTH_TAB]

# Spending categories missing from the Monthly Expenses tab land here
OTHER_GROUP = "Other"

# Net Worth tab subtotal rows (column A), matched by keyword since the labels
# use typographic dashes ("Subtotal – Investments"), in display order
NET_WORTH_COMPONENTS = {
    "checking": "Cash & Savings",
    "investment": "Investments",
    "retirement": "Retirement",
    "real estate": "Real Estate",
    "liabilit": "Liabilities",
}
NET_WORTH = "Net Worth"
CONTRIBUTIONS = "Contributions"

_SHEETS_EPOCH = pd.Timestamp("1899-12-30")


def budget_spreadsheet_name() -> str:
    """The budget spreadsheet to read: BUDGET_SPREADSHEET_NAME, if set."""
    return env(BUDGET_SPREADSHEET_NAME_ENV_VAR, DEFAULT_BUDGET_SPREADSHEET_NAME)


def budget_year(spreadsheet_name: str, today: pd.Timestamp) -> int:
    """The year in the spreadsheet's name ("Budget - 2026"), else today's."""
    match = re.search(r"(19|20)\d\d", spreadsheet_name)
    return int(match.group(0)) if match else today.year


# The earliest yearly budget sheet the pages' year dropdown offers
FIRST_BUDGET_YEAR = 2025


def budget_year_choices(spreadsheet_name: str, today: pd.Timestamp) -> list[int]:
    """The years the year dropdown offers, newest first: this year back to
    FIRST_BUDGET_YEAR. A name with no year in it has one sheet for every year,
    so it offers only this year."""
    if not re.search(r"(19|20)\d\d", spreadsheet_name):
        return [today.year]
    return list(range(today.year, FIRST_BUDGET_YEAR - 1, -1))


def spreadsheet_for_year(spreadsheet_name: str, year: int) -> str:
    """spreadsheet_name with its year swapped for year: "Budget - 2026" ->
    "Budget - 2025". A name with no year is returned unchanged."""
    match = re.search(r"(19|20)\d\d", spreadsheet_name)
    if not match:
        return spreadsheet_name
    return f"{spreadsheet_name[: match.start()]}{year}{spreadsheet_name[match.end():]}"


def without_year(name: str) -> str:
    """name with any year and the separator before it dropped:
    "Budget - 2026" -> "Budget"."""
    return re.sub(r"[\s,\-–]*\b(19|20)\d\d\b[\s,]*", " ", name).strip(" ,-–")


def load_net_worth_tabs(spreadsheet_name: str) -> dict[str, list[list]]:
    """The tab the Net Worth page reads: just Net Worth, since the page shows
    current balances and leaves the year's figures to the Yearly Overview."""
    return read_values_from_sheets([NET_WORTH_TAB], spreadsheet_name)


def load_budget_workbook(spreadsheet_name: str) -> dict[str, list[list]]:
    """Every tab the dashboard reads, as raw cell matrices."""
    return read_values_from_sheets(
        BUDGET_TABS, spreadsheet_name, (PARTNER_EXPENSE_LOG_TAB, SAVINGS_LOG_TAB)
    )


# Each load_* function has an async twin (aload_*) that the notebooks await.
# On a server it just reads the same way; in the browser (the static site) it
# goes through the visitor's Google sign-in, which only async code can wait for.


async def aload_net_worth_tabs(spreadsheet_name: str) -> dict[str, list[list]]:
    return await aread_values_from_sheets([NET_WORTH_TAB], spreadsheet_name)


async def aload_budget_workbook(spreadsheet_name: str) -> dict[str, list[list]]:
    return await aread_values_from_sheets(
        BUDGET_TABS, spreadsheet_name, (PARTNER_EXPENSE_LOG_TAB, SAVINGS_LOG_TAB)
    )


def _cell(row: list, index: int):
    return row[index] if index < len(row) else ""


def _to_number(value) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value or "").replace("$", "").replace(",", "").strip()
    try:
        return float(text) if text else 0.0
    except ValueError:
        return 0.0


def _to_date(value) -> pd.Timestamp:
    """A cell holding a date: a serial day number (how the Sheets API returns
    a date cell unformatted), or text that looks like a date."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _SHEETS_EPOCH + pd.Timedelta(days=float(value))
    return pd.to_datetime(value or None, errors="coerce")


def _find_row(values: list[list], label: str) -> int:
    for index, row in enumerate(values):
        if any(str(cell).strip() == label for cell in row):
            return index
    raise ValueError(f"No row containing '{label}'")


def _column(header: list, label: str) -> int:
    for index, cell in enumerate(header):
        if str(cell).strip() == label:
            return index
    raise ValueError(f"No '{label}' column")


def months_of(year: int, today: pd.Timestamp) -> pd.PeriodIndex:
    """Jan through the current month of year (all 12 for a past year)."""
    last = 12 if year < today.year else today.month
    return pd.period_range(f"{year}-01", f"{year}-{last:02d}", freq="M")


def _expense_key(splitwise_id, date, description: str, my_share: float) -> str:
    """What marks an expense as one expense: its Splitwise ID (a shared bill
    has the same one in both people's logs), or, for a sheet without that
    column, its date, description and amount."""
    if isinstance(splitwise_id, float) and splitwise_id.is_integer():
        splitwise_id = int(splitwise_id)
    text = str(splitwise_id).strip()
    if text:
        return text
    return f"{date:%Y-%m-%d}|{description.lower()}|{my_share:.2f}"


def parse_expense_log(
    values: list[list], year: int, today: pd.Timestamp
) -> pd.DataFrame:
    """One row per Splitwise expense in year, up to today (Splitwise holds
    future-dated bills too, like a property tax due next month), with
    my_share = the "My Owed" column: your part of the bill whoever paid it,
    and a key naming the expense (see _expense_key)."""
    header = values[0]
    columns = {
        "date": _column(header, "Date"),
        "description": _column(header, "Description"),
        "category": _column(header, "Category"),
        "my_share": _column(header, "My Owed"),
    }
    # The id column is optional: an older export may not have it
    id_column = next(
        (i for i, cell in enumerate(header) if str(cell).strip() == "Splitwise ID"),
        None,
    )
    # Optional too: which expenses were split with someone
    split_column = next(
        (i for i, cell in enumerate(header) if str(cell).strip() == "Split Type"),
        None,
    )
    rows = [
        {
            "date": _to_date(_cell(row, columns["date"])),
            "description": str(_cell(row, columns["description"])).strip(),
            "category": str(_cell(row, columns["category"])).strip(),
            "my_share": _to_number(_cell(row, columns["my_share"])),
            "splitwise_id": "" if id_column is None else _cell(row, id_column),
            "split_type": (
                ""
                if split_column is None
                else str(_cell(row, split_column)).strip().lower()
            ),
        }
        for row in values[1:]
    ]
    df = pd.DataFrame(rows, columns=[*columns, "splitwise_id", "split_type"])
    # An empty log (a new year's sheet, header only) leaves the column as
    # object dtype, which has no .dt accessor, so force a datetime column
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])
    df = df[(df["date"].dt.year == year) & (df["date"] <= today)].copy()
    df["key"] = [
        _expense_key(r.splitwise_id, r.date, r.description, r.my_share)
        for r in df.itertuples()
    ]
    return (
        df.drop(columns="splitwise_id")
        .sort_values("date", kind="stable")
        .reset_index(drop=True)
    )


def parse_expense_logs(
    workbook: dict[str, list[list]], year: int, today: pd.Timestamp
) -> pd.DataFrame:
    """Expense Log, plus the Partner Expense Log when the sheet has one with
    rows in it: each is its owner's share of every expense, so together
    they're the household's, a shared bill counted once."""
    logs = [
        parse_expense_log(workbook[tab], year, today)
        for tab in (EXPENSE_LOG_TAB, PARTNER_EXPENSE_LOG_TAB)
        if workbook.get(tab)
    ]
    expenses = pd.concat(logs) if len(logs) > 1 else logs[0]
    return expenses.sort_values("date", kind="stable").reset_index(drop=True)


def parse_category_budgets(values: list[list]) -> pd.DataFrame:
    """Monthly Expenses tab: each sub-category's group and monthly budget."""
    header_index = _find_row(values, "Sub-Category")
    header = values[header_index]
    group_col = _column(header, "Category")
    category_col = _column(header, "Sub-Category")
    budget_col = next(
        i for i, cell in enumerate(header) if str(cell).startswith("Monthly")
    )
    rows = []
    for row in values[header_index + 1 :]:
        group = str(_cell(row, group_col)).strip()
        if group.upper().startswith("TOTAL"):
            break
        category = str(_cell(row, category_col)).strip()
        if category:
            rows.append(
                {
                    "group": group or OTHER_GROUP,
                    "category": category,
                    "monthly_budget": _to_number(_cell(row, budget_col)),
                }
            )
    return pd.DataFrame(rows, columns=["group", "category", "monthly_budget"])


# Budget tab rows the Overview's income and savings tiles read, matched by
# their label (column A or B) in both the old sheet and the template
BUDGET_ITEMS = {
    "gross_income": "total gross income",
    "take_home": "take-home pay",
    "401k": "401k contribution",
    "401k_match": "401k company match",
    "total_savings": "total savings",
    "take_home_savings": "take-home savings",
}


def parse_budget_items(values: list[list]) -> dict[str, tuple[float, float]]:
    """Budget tab: (Actual Yearly, Budget Yearly) for each BUDGET_ITEMS row
    found; a row the sheet doesn't have is left out."""
    header = values[_find_row(values, "Budget Yearly")]
    actual_col = _column(header, "Actual Yearly")
    budget_col = _column(header, "Budget Yearly")
    items = {}
    for row in values:
        labels = [str(_cell(row, i)).strip().lower() for i in (0, 1)]
        for key, label in BUDGET_ITEMS.items():
            if key not in items and any(label in text for text in labels):
                items[key] = (
                    _to_number(_cell(row, actual_col)),
                    _to_number(_cell(row, budget_col)),
                )
    return items


# Savings Log rows (label in column A, value in B) shown on the Overview
SAVINGS_LOG_ITEMS = {
    "dividends": "dividend",
    "interest": "interest",
    "stock_gain": "stock gain",
}


def parse_savings_log(values: list[list]) -> dict[str, float]:
    """Savings Log tab: each SAVINGS_LOG_ITEMS row's value, by the start of
    its label ("Dividends Received", "Interest", "Stock Gain/Loss")."""
    items = {}
    for row in values:
        label = str(_cell(row, 0)).strip().lower()
        for key, start in SAVINGS_LOG_ITEMS.items():
            if key not in items and label.startswith(start):
                items[key] = _to_number(_cell(row, 1))
    return items


def market_change(net_worth: pd.DataFrame, budget_items: dict) -> tuple[float, float]:
    """The year's net worth change less everything you put in: the logged
    contributions plus your 401(k) contributions and the company match,
    which the Net Worth tab's contribution rows don't include. Returned with
    its share of the net worth change, as the Dashboard tab's YTD Market
    Change and Market Change % show it."""
    change = net_worth[NET_WORTH].iloc[-1] - net_worth[NET_WORTH].iloc[0]
    put_in = net_worth[CONTRIBUTIONS].sum() + sum(
        budget_items.get(key, (0.0, 0.0))[0] for key in ("401k", "401k_match")
    )
    market = change - put_in
    return market, market / change if change else 0.0


def split_marked(expenses: pd.DataFrame, keys) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(everyday, one-offs): the expenses whose key is in keys are the
    one-offs (a down payment, or a big purchase and its refund), which would
    swamp every chart, so they're shown separately instead."""
    marked = expenses["key"].isin(set(keys))
    return expenses[~marked], expenses[marked]


def one_off_candidates(expenses: pd.DataFrame, n: int = 40) -> pd.DataFrame:
    """The n biggest expenses by absolute share, for picking the one-offs
    from: one row per key (the two halves of a shared bill, from each
    person's log, are added up), with its first date, description and
    category and the total share. Biggest first."""
    table = expenses.groupby("key", sort=False).agg(
        date=("date", "min"),
        description=("description", "first"),
        category=("category", "first"),
        my_share=("my_share", "sum"),
    )
    table = table.assign(size=table["my_share"].abs())
    table = table.sort_values("size", ascending=False, kind="stable").head(n)
    return table.drop(columns="size").reset_index()


def with_groups(expenses: pd.DataFrame, budgets: pd.DataFrame) -> pd.DataFrame:
    """Adds each expense's category group and month."""
    groups = dict(zip(budgets["category"], budgets["group"]))
    return expenses.assign(
        group=expenses["category"].map(groups).fillna(OTHER_GROUP),
        month=expenses["date"].dt.to_period("M"),
    )


def monthly_by_group(
    expenses: pd.DataFrame, budgets: pd.DataFrame, months: pd.PeriodIndex
) -> pd.DataFrame:
    """Month x category group of your share, every month present (0 if
    nothing was spent), groups in the Monthly Expenses tab's order."""
    grouped = with_groups(expenses, budgets)
    table = grouped.pivot_table(
        index="month", columns="group", values="my_share", aggfunc="sum"
    )
    order = list(dict.fromkeys(budgets["group"])) + [OTHER_GROUP]
    columns = [g for g in order if g in table.columns]
    return table.reindex(index=months, columns=columns).fillna(0.0)


def monthly_by_category(
    expenses: pd.DataFrame,
    budgets: pd.DataFrame,
    months: pd.PeriodIndex,
    group: str,
    max_categories: int = 8,
) -> pd.DataFrame:
    """Month x sub-category of your share within one category group, every
    month present, sub-categories by the year's spending (largest first).
    Beyond max_categories the smallest are summed into Other, so the
    columns always add up to the group's monthly_by_group() column."""
    grouped = with_groups(expenses, budgets)
    grouped = grouped[grouped["group"] == group]
    table = (
        grouped.pivot_table(
            index="month", columns="category", values="my_share", aggfunc="sum"
        )
        .reindex(index=months)
        .fillna(0.0)
    )
    order = table.sum().sort_values(ascending=False).index
    table = table[order]
    if len(order) > max_categories:
        keep = order[: max_categories - 1]
        table = table[keep].assign(Other=table[order[max_categories - 1 :]].sum(axis=1))
    return table


def budget_vs_actual(
    expenses: pd.DataFrame, budgets: pd.DataFrame, today: pd.Timestamp, year: int
) -> pd.DataFrame:
    """Each sub-category's spending so far this year against its budget for
    the same stretch (the current month prorated by day), most over budget
    first. Only categories with a budget or some spending are listed."""
    if year < today.year:
        elapsed = 12.0
    else:
        days = calendar.monthrange(today.year, today.month)[1]
        elapsed = today.month - 1 + today.day / days
    actual = expenses.groupby("category")["my_share"].sum()
    table = budgets.set_index("category")[["group", "monthly_budget"]].copy()
    for category in actual.index.difference(table.index):
        table.loc[category] = [OTHER_GROUP, 0.0]
    table["actual"] = actual.reindex(table.index).fillna(0.0)
    table["budget"] = table["monthly_budget"] * elapsed
    table["annual"] = table["monthly_budget"] * 12
    table["over"] = table["actual"] - table["budget"]
    table = table[(table["budget"] != 0) | (table["actual"] != 0)]
    return (
        table.drop(columns="monthly_budget")
        .reset_index(names="category")
        .sort_values("over", ascending=False)
        .reset_index(drop=True)
    )


def top_merchants(expenses: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Biggest descriptions by your share, case and spacing ignored."""
    key = expenses["description"].str.lower().str.split().str.join(" ")
    table = (
        expenses.assign(key=key)
        .groupby("key")
        .agg(
            description=("description", "first"),
            total=("my_share", "sum"),
            count=("my_share", "size"),
        )
        .sort_values("total", ascending=False)
    )
    return table.head(n).reset_index(drop=True)


def _net_worth_months(values: list[list], months: pd.PeriodIndex):
    """The Net Worth tab's month header row, and a function reading a row's
    value for each of the months given."""
    header_index = next(
        i
        for i, row in enumerate(values)
        if "Jan" in [str(c).strip() for c in row]
        and "Dec" in [str(c).strip() for c in row]
    )
    header = [str(c).strip() for c in values[header_index]]
    columns = {
        month: header.index(calendar.month_abbr[month.month]) for month in months
    }

    def series(row):
        return [_to_number(_cell(row, columns[month])) for month in months]

    return header_index, series


def parse_net_worth(values: list[list], months: pd.PeriodIndex) -> pd.DataFrame:
    """Net Worth tab: per month, each component's subtotal, the net worth
    total and the contributions logged at the bottom, for the months given
    (the current month is still live; later ones just repeat it)."""
    header_index, series = _net_worth_months(values, months)

    data, contributions = {}, [0.0] * len(months)
    in_contributions = False
    for row in values[header_index + 1 :]:
        label = str(_cell(row, 0)).strip().lower()
        if "contribution" in label:
            in_contributions = True
            continue
        if in_contributions:
            # Only the per-account rows (label in column B), not the
            # "Total Contributed" and "Market Gains" rows under them
            if not label and str(_cell(row, 1)).strip():
                contributions = [a + b for a, b in zip(contributions, series(row))]
        elif label.startswith("subtotal"):
            for keyword, component in NET_WORTH_COMPONENTS.items():
                if keyword in label:
                    data[component] = series(row)
        elif label.startswith("net worth"):
            data[NET_WORTH] = series(row)
    missing = [c for c in [*NET_WORTH_COMPONENTS.values(), NET_WORTH] if c not in data]
    if missing:
        raise ValueError(f"Net Worth tab has no row for {', '.join(missing)}")
    order = [*NET_WORTH_COMPONENTS.values(), NET_WORTH]
    df = pd.DataFrame({c: data[c] for c in order}, index=months)
    df[CONTRIBUTIONS] = contributions
    return df


def net_worth_changes(
    net_worth: pd.DataFrame,
    debt: pd.Series | None = None,
    retirement_total: float = 0.0,
) -> pd.DataFrame:
    """Each month's change in net worth (from the second month on, since the
    first is the opening balance), split into what you put in (the
    contributions logged that month), the debt change (debt is the total debt
    balance by month, negative, from debt_balance(): rising towards zero is
    principal paid, falling is new borrowing), your 401(k) contributions and match (retirement_total
    for the period, split evenly, since the sheet only has the yearly figure)
    and everything else (markets, home value, cash left over)."""
    change = net_worth[NET_WORTH].diff().iloc[1:]
    saved = net_worth[CONTRIBUTIONS].iloc[1:]
    paid_down = (
        debt.diff().iloc[1:] if debt is not None else pd.Series(0.0, index=change.index)
    )
    retirement = pd.Series(
        retirement_total / len(change) if len(change) else 0.0, index=change.index
    )
    return pd.DataFrame(
        {
            "change": change,
            "saved": saved,
            "debt": paid_down,
            "retirement": retirement,
            "market": change - saved - paid_down - retirement,
        }
    )


# A month's debt rising by this much counts as new borrowing worth flagging
BORROWING_FLAG = 25_000


def borrowing_months(
    changes: pd.DataFrame, minimum: float = BORROWING_FLAG
) -> list[tuple[pd.Period, float]]:
    """The months of net_worth_changes() where the debt rose by at least
    minimum (a new mortgage, say), as (month, amount borrowed). What the
    money bought lands in "market", so these months are called out."""
    rose = changes["debt"] <= -minimum
    return [(month, -changes.loc[month, "debt"]) for month in changes.index[rose]]


def debt_balance(values: list[list], months: pd.PeriodIndex) -> pd.Series:
    """Everything owed, by month, as a negative number: the Liabilities
    subtotal plus any debt row sitting in another section (the mortgage,
    which Real Estate's subtotal subtracts)."""
    _, series, sections = _net_worth_sections(values, months)
    total = pd.Series(0.0, index=months)
    for component, rows, subtotal in sections:
        if component == "Liabilities":
            total += -pd.Series(series(subtotal), index=months).abs()
            continue
        for row in rows.values():
            text = f"{_cell(row, 1)} {_cell(row, 2)}".lower()
            if any(word in text for word in _DEBT_WORDS):
                total += pd.Series(series(row), index=months)
    return total


def contribution_buckets(
    values: list[list], months: pd.PeriodIndex, max_buckets: int = 8
) -> pd.DataFrame:
    """Where each month's savings went: one column per contribution row on the
    Net Worth tab (label in column B, named like an account row, e.g.
    "Brokerage · Stocks"), indexed by month. Rows that are $0 in every month
    are dropped; past max_buckets, the smallest (by total) are summed into
    "Other". A repeated label gets a " (2)" suffix."""
    header_index, series = _net_worth_months(values, months)
    buckets, in_contributions = {}, False
    for row in values[header_index + 1 :]:
        label = str(_cell(row, 0)).strip().lower()
        if "contribution" in label and not label.startswith("total"):
            in_contributions = True
            continue
        if not in_contributions:
            continue
        # Only the per-bucket rows (label in column B), not the "Total
        # Contributed" and "Market Gains" rows under them
        if not label and str(_cell(row, 1)).strip():
            base = _account_label(row)
            name, n = base, 2
            while name in buckets:
                name, n = f"{base} ({n})", n + 1
            buckets[name] = series(row)
    df = pd.DataFrame(buckets, index=months, dtype=float)
    df = df.loc[:, (df != 0).any()]
    if len(df.columns) > max_buckets:
        order = df.abs().sum().sort_values(ascending=False).index
        keep, rest = order[: max_buckets - 1], order[max_buckets - 1 :]
        df = df[keep].assign(Other=df[rest].sum(axis=1))
    return df


# Accounts that don't add up to their subtotal (e.g. a row the subtotal
# formula leaves out or subtracts) show up as this, so each category's
# breakdown always sums to the subtotal charted above it
UNLISTED = "Not itemized"


def _net_worth_sections(values: list[list], months: pd.PeriodIndex):
    """The Net Worth tab's sections as (component, {account: row},
    subtotal row), with the month header row and its series() reader.
    Account rows have their label in column B; a repeated label within a
    section gets a " (2)" suffix."""
    header_index, series = _net_worth_months(values, months)
    sections, pending = [], {}
    for row in values[header_index + 1 :]:
        label = str(_cell(row, 0)).strip().lower()
        account = str(_cell(row, 1)).strip()
        if "contribution" in label or label.startswith("net worth"):
            break
        if label.startswith("subtotal"):
            component = next(
                (c for k, c in NET_WORTH_COMPONENTS.items() if k in label), None
            )
            if component:
                sections.append((component, pending, row))
            pending = {}
        elif not label and account:
            base = _account_label(row)
            name, n = base, 2
            while name in pending:
                name, n = f"{base} ({n})", n + 1
            pending[name] = row
    return values[header_index], _signed(series), sections


# Account rows that are debts. Some sheets keep these positive and subtract
# them in the subtotal formula (Real Estate's "Mortgage Balance"), so they
# always count as negative here
_DEBT_WORDS = ("liabilit", "mortgage", "loan", "debt", "credit card")


def _account_label(row: list) -> str:
    """A Net Worth account row's name: its institution (column D), account
    (B) and type (C), skipping blanks and repeats - "Wells Fargo · Savings ·
    Joint" - since column B alone is often generic ("Savings")."""
    parts = []
    for index in (3, 1, 2):
        text = " ".join(str(_cell(row, index)).split())
        if text and text.lower() not in [p.lower() for p in parts]:
            parts.append(text)
    return " · ".join(parts)


def _signed(series):
    """series() with debt rows (by their account or type label) negative."""

    def read(row):
        values = series(row)
        text = f"{_cell(row, 1)} {_cell(row, 2)}".lower()
        if any(word in text for word in _DEBT_WORDS):
            return [-abs(v) for v in values]
        return values

    return read


def net_worth_breakdown(
    values: list[list], months: pd.PeriodIndex, max_accounts: int = 7
) -> dict[str, pd.DataFrame]:
    """Net Worth tab, per component: one column per account row (label in
    column B) above that component's subtotal, indexed by month. Accounts
    that are $0 every month are dropped; past max_accounts, the smallest
    (by latest balance) are summed into "Other". Any gap between the
    accounts and the subtotal is an extra "Not itemized" column."""
    _, series, sections = _net_worth_sections(values, months)
    breakdown = {
        component: _component_breakdown(
            {name: series(row) for name, row in rows.items()},
            series(subtotal),
            months,
            max_accounts,
        )
        for component, rows, subtotal in sections
    }
    return {
        c: breakdown.get(c, pd.DataFrame(index=months))
        for c in NET_WORTH_COMPONENTS.values()
    }


def _component_breakdown(
    accounts: dict, subtotal: list, months: pd.PeriodIndex, max_accounts: int
) -> pd.DataFrame:
    df = pd.DataFrame(accounts, index=months, dtype=float)
    df = df.loc[:, (df != 0).any()]
    if len(df.columns) > max_accounts:
        order = df.iloc[-1].abs().sort_values(ascending=False).index
        keep, rest = order[: max_accounts - 1], order[max_accounts - 1 :]
        df = df[keep].assign(Other=df[rest].sum(axis=1))
    gap = pd.Series(subtotal, index=months) - df.sum(axis=1)
    if (gap.abs() >= 0.5).any():
        df[UNLISTED] = gap
    return df


# ── Holdings drill-down ─────────────────────────────────────────────────────

# What's left of an account's balance after its holdings (uninvested cash,
# or anything SimpleFIN doesn't itemize)
CASH_AND_OTHER = "Cash & other"
# An account no holdings are reported for (a bank account, the house)
BALANCE_ONLY = "Balance (no holdings reported)"


def _holdings_spreadsheet_name() -> str:
    return env(HOLDINGS_SPREADSHEET_NAME_ENV_VAR, DEFAULT_HOLDINGS_SPREADSHEET_NAME)


def load_holdings() -> pd.DataFrame:
    """The SimpleFIN pipeline's holdings_dump tab (one row per security per
    account), from the spreadsheet named by HOLDINGS_SPREADSHEET_NAME
    (RH_Sheets by default)."""
    return read_from_sheets(HOLDINGS_DUMP_SHEET_NAME, _holdings_spreadsheet_name())


async def aload_holdings() -> pd.DataFrame:
    return await aread_from_sheets(
        HOLDINGS_DUMP_SHEET_NAME, _holdings_spreadsheet_name()
    )


def net_worth_accounts(values: list[list], months: pd.PeriodIndex) -> pd.DataFrame:
    """Every account row on the Net Worth tab with a balance this year:
    Category, Account (named as in net_worth_breakdown), Institution
    (column D), Type (column C), Key, Share and its latest Balance. Key and
    Share come from the template's Balance Key and My Share % columns; a
    sheet without them has no key and a 100% share."""
    header, series, sections = _net_worth_sections(values, months)
    labels = [str(c).strip().lower() for c in header]

    def column(name):
        return labels.index(name) if name in labels else None

    key_col, share_col = column("balance key"), column("my share %")
    records = []
    for component, rows, _ in sections:
        for name, row in rows.items():
            balances = series(row)
            if not any(balances):
                continue
            share = _to_number(_cell(row, share_col)) if share_col is not None else 0
            records.append(
                {
                    "Category": component,
                    "Account": name,
                    "Institution": " ".join(str(_cell(row, 3)).split()),
                    "Type": " ".join(str(_cell(row, 2)).split()),
                    "Key": (
                        str(_cell(row, key_col)).strip() if key_col is not None else ""
                    ),
                    "Share": share or 1.0,
                    "Balance": balances[-1],
                }
            )
    return pd.DataFrame(
        records,
        columns=[
            "Category", "Account", "Institution", "Type", "Key", "Share", "Balance",
        ],
    )  # fmt: skip


# Without a Balance Key, only these categories' rows are matched to
# holdings, so a brokerage's uninvested-cash row under Cash & Savings
# doesn't pick up its securities
INVESTED = ("Investments", "Retirement")


def _norm(text) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _key_matches(institution: str, name: str, key: str) -> bool:
    """The template's Balance Key rule: the key is part of the SimpleFIN
    institution and account name, or a 4-digit account number in the key
    is, so "Joint (1111)" still finds "Joint 3.30% APY (1111)"."""
    text = f"{institution} {name}".lower()
    return key.lower() in text or any(d in text for d in re.findall(r"\d{4}", key))


def holdings_accounts(accounts: pd.DataFrame, holdings: pd.DataFrame) -> dict:
    """Which SimpleFIN holdings accounts, as (Institution, Account Name)
    pairs, make up each Net Worth account row (by index). A row with a
    Balance Key takes every account the key matches. A keyless Investments
    or Retirement row matches by institution: first the accounts whose name
    contains its type ("Roth IRA", "401k" for "401(k)", "Crypto"), then, if
    it's the only row left for that institution, whatever accounts are left
    (Wells Fargo "Stocks" -> WELLSTRADE)."""
    result = {i: [] for i in accounts.index}
    if holdings.empty:
        return result
    pairs = list(
        holdings[["Institution", "Account Name"]]
        .astype(str)
        .drop_duplicates()
        .itertuples(index=False, name=None)
    )
    claimed = set()
    for i, account in accounts.iterrows():
        if account["Key"]:
            result[i] = [p for p in pairs if _key_matches(*p, account["Key"])]
            claimed.update(result[i])
    candidates = {
        i: [
            p
            for p in pairs
            if p not in claimed
            and _norm(account["Institution"])
            and (
                _norm(account["Institution"]) in _norm(p[0])
                or _norm(p[0]) in _norm(account["Institution"])
            )
        ]
        for i, account in accounts.iterrows()
        if not account["Key"] and account["Category"] in INVESTED
    }
    unresolved = []
    for i, pool in candidates.items():
        kind = _norm(accounts.at[i, "Type"])
        typed = [p for p in pool if kind and kind in _norm(p[1])]
        if typed:
            result[i] = typed
            claimed.update(typed)
        elif pool:
            unresolved.append(i)
    for i in unresolved:
        rest = [p for p in candidates[i] if p not in claimed]
        rivals = [j for j in unresolved if j != i and set(rest) & set(candidates[j])]
        if rest and not rivals:
            result[i] = rest
    return result


def account_holdings(
    holdings: pd.DataFrame, account: pd.Series, sources: list
) -> pd.DataFrame:
    """One Net Worth account's row-level assets: Symbol, Description,
    Shares and Value (your share of the market value) of the holdings in
    its source accounts (from holdings_accounts), largest first, plus a
    "Cash & other" row for whatever of the account's balance its holdings
    don't cover (none when they're worth more than it, which is just
    prices moving between the sheet and SimpleFIN).
    An account with no holdings (a bank account, the house) is a single row
    for its whole balance."""
    records = []
    if sources:
        names = list(
            zip(
                holdings["Institution"].astype(str),
                holdings["Account Name"].astype(str),
            )
        )
        matched = holdings[[n in sources for n in names]]
        # One row per security: a 401(k) lists a fund once per money source
        # (pre-tax, Roth, match)
        merged = (
            pd.DataFrame(
                {
                    "Symbol": matched["Symbol"].astype(str),
                    "Description": matched["Description"].astype(str),
                    "Shares": matched["Shares"].map(_to_number),
                    "Value": matched["Market Value"].map(_to_number),
                }
            )
            .groupby(["Symbol", "Description"], as_index=False, sort=False)
            .sum()
        )
        for h in merged.itertuples():
            value = h.Value * account["Share"]
            if abs(value) >= 0.5:
                records.append(
                    {
                        "Account": account["Account"],
                        "Symbol": h.Symbol,
                        "Description": h.Description,
                        "Shares": h.Shares * account["Share"],
                        "Value": value,
                    }
                )
    rest = account["Balance"] - sum(r["Value"] for r in records)
    # Holdings worth more than the row's balance is just prices moving
    # between the sheet and SimpleFIN, not a position, so there's no row for it
    if not records or rest >= 1:
        label = CASH_AND_OTHER if records else BALANCE_ONLY
        records.append(
            {
                "Account": account["Account"],
                "Symbol": "",
                "Description": label,
                "Shares": None,
                "Value": rest,
            }
        )
    df = pd.DataFrame(records)
    return df.sort_values("Value", key=abs, ascending=False).reset_index(drop=True)


def category_holdings(
    holdings: pd.DataFrame, accounts: pd.DataFrame, category: str
) -> pd.DataFrame:
    """account_holdings for every account in a Net Worth category, with
    each row's share of the category total (blank when the category mixes
    assets and debts, like a house and its mortgage, where shares of the
    net total mean nothing)."""
    sources = holdings_accounts(accounts, holdings)
    parts = [
        account_holdings(holdings, account, sources[i])
        for i, account in accounts[accounts["Category"] == category].iterrows()
    ]
    if not parts:
        return pd.DataFrame(
            columns=["Account", "Symbol", "Description", "Shares", "Value", "Weight"]
        )
    df = pd.concat(parts, ignore_index=True)
    total = df["Value"].sum()
    mixed = (df["Value"] > 0).any() and (df["Value"] < 0).any()
    df["Weight"] = df["Value"] / total if total and not mixed else float("nan")
    return df.sort_values("Value", key=abs, ascending=False).reset_index(drop=True)


# ── Allocation ──────────────────────────────────────────────────────────────

# The categories weighed against each other: everything you own, net of the
# mortgage inside Real Estate, but not the card and loan balances in
# Liabilities, which aren't a slice of what you hold
ASSET_COMPONENTS = [c for c in NET_WORTH_COMPONENTS.values() if c != "Liabilities"]


def _weights(values: pd.Series) -> pd.Series:
    """Each value's share of their total, or blank (NaN) when they mix
    assets and debts (a house and its mortgage), where shares of the net
    total mean nothing."""
    total = values.sum()
    if not total or ((values > 0).any() and (values < 0).any()):
        return pd.Series(float("nan"), index=values.index)
    return values / total


def account_types(accounts: pd.DataFrame) -> pd.Series:
    """Each net_worth_accounts() row's type for grouping: its Type column
    (Stocks, ETF, 401k...), or its account name when that's blank. Within a
    category, spellings that differ only in case or spacing share the first
    one's name, so "ETF" and " etf" are one type."""
    kind = accounts["Type"].where(
        accounts["Type"].str.strip() != "", accounts["Account"]
    )
    kind = kind.str.strip()
    keys = (accounts["Category"] + "\0" + kind.str.lower()).tolist()
    # A plain pass over the rows: the first spelling seen for each key wins.
    # (groupby().transform("first") gave different results on pandas 2.3 and 3.1.)
    first: dict[str, str] = {}
    for key, name in zip(keys, kind.tolist()):
        first.setdefault(key, name)
    return pd.Series([first[k] for k in keys], index=accounts.index)


def category_summary(net_worth: pd.DataFrame) -> pd.DataFrame:
    """One row per net worth category (Liabilities included): its latest
    value, its share of the asset categories' total (blank for Liabilities,
    or for everything if the assets mix signs) and its change since the first
    month."""
    latest, first = net_worth.iloc[-1], net_worth.iloc[0]
    categories = list(NET_WORTH_COMPONENTS.values())
    summary = pd.DataFrame(
        {
            "category": categories,
            "value": [latest[c] for c in categories],
            "change": [latest[c] - first[c] for c in categories],
        }
    )
    assets = summary["category"].isin(ASSET_COMPONENTS)
    summary["weight"] = float("nan")
    summary.loc[assets, "weight"] = _weights(summary.loc[assets, "value"])
    return summary


def allocation(
    accounts: pd.DataFrame, net_worth: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The latest month's allocation at two levels. By category: each asset
    category's subtotal (ASSET_COMPONENTS) and its share of their total. By
    type: within each category, its account rows grouped by their Type
    column (Stocks, ETF, Crypto, Foreign, 401k...; the account's name when
    the type is blank), with the type's share of its category and of all
    assets. Any gap between a category's rows and its subtotal is a "Not
    itemized" type, so the types add up to the category."""
    latest = net_worth.iloc[-1]
    by_category = pd.DataFrame(
        {"category": ASSET_COMPONENTS, "value": [latest[c] for c in ASSET_COMPONENTS]}
    )
    by_category = by_category[by_category["value"].abs() >= 0.5]
    by_category["weight"] = _weights(by_category["value"])
    total = by_category["value"].sum()

    kinds = account_types(accounts)
    parts = []
    for category in by_category["category"]:
        rows = accounts[accounts["Category"] == category]
        types = rows["Balance"].groupby(kinds[rows.index], sort=False).sum()
        gap = latest[category] - types.sum()
        if abs(gap) >= 0.5:
            types[UNLISTED] = gap
        types = types[types.abs() >= 0.5].sort_values(key=abs, ascending=False)
        parts.append(
            pd.DataFrame(
                {
                    "category": category,
                    "type": types.index,
                    "value": types.values,
                    "weight": _weights(types).values,
                    "of_assets": types.values / total if total else float("nan"),
                }
            )
        )
    by_type = (
        pd.concat(parts, ignore_index=True)
        if parts
        else pd.DataFrame(columns=["category", "type", "value", "weight", "of_assets"])
    )
    return by_category.reset_index(drop=True), by_type


# ── Diversification ─────────────────────────────────────────────────────────

# A broad fund is itself many holdings, so it's left out of the biggest single
# holdings
BROAD_FUND_TICKERS = frozenset(
    """VTI VOO VT VXUS VTV VUG VEA VWO ITOT IVV SPY SPLG SCHB SCHX SCHF SCHG SCHD
    IXUS IEFA IEMG IWV IWB IJH QQQ BND AGG BNDX VBTLX VTSAX VFIAX VTIAX VTSMX
    VTWAX VTTSX FXAIX FZROX FZILX FSKAX FTIHX FSPSX FSGGX FXNAX FBND SWTSX SWPPX
    SWISX SWAGX""".split()
)
# Names that say so (a target-date fund, a total-market or S&P 500 index fund)
_BROAD_FUND_NAME = re.compile(
    r"target[- ]?(date|retirement)|total (stock )?market|total international"
    r"|total bond|life ?path|life ?cycle|all[- ]world|s&p ?500|500 index|\bfreedom\b|\b20[2-6]0\b.*\bfund\b",
    re.IGNORECASE,
)


def is_broad_fund(symbol: str, description: str = "") -> bool:
    """Whether a holding is a broad-market fund (a listed ticker, or a name
    like "Total Market Index" or "Target Retirement 2050") that is already
    diversified, as against a single stock, a sector fund or a coin."""
    return (
        str(symbol).strip().upper() in BROAD_FUND_TICKERS
        or _BROAD_FUND_NAME.search(str(description)) is not None
    )


def parse_sector_mix(text) -> dict[str, float]:
    """A holdings_dump `Sector Mix` cell ("Technology:0.31|Energy:0.04") as a
    dict of sector -> share; blank or malformed parts are skipped."""
    mix = {}
    for part in str(text or "").split("|"):
        name, _, weight = part.rpartition(":")
        try:
            weight = float(weight)
        except ValueError:
            continue
        if name.strip() and weight > 0:
            mix[name.strip()] = mix.get(name.strip(), 0.0) + weight
    return mix


def sector_exposure(by_symbol: pd.Series, holdings: pd.DataFrame) -> pd.Series:
    """The value of the given positions (by symbol) in each sector, largest
    first, from holdings_dump's Sector Mix column: a stock is all in its
    sector, a fund is spread by its weightings. What has no sectors (crypto,
    bond funds, a 401(k) fund Yahoo doesn't know) is left out, so the total
    is only what is classified. Empty without the column."""
    if holdings.empty or "Sector Mix" not in holdings.columns:
        return pd.Series(dtype=float)
    mixes = {}
    for symbol, text in zip(holdings["Symbol"].astype(str), holdings["Sector Mix"]):
        if symbol not in mixes:
            mixes[symbol] = parse_sector_mix(text)
        elif not mixes[symbol]:
            mixes[symbol] = parse_sector_mix(text)
    exposure: dict[str, float] = {}
    for symbol, value in by_symbol.items():
        mix = mixes.get(str(symbol), {})
        total = sum(mix.values())
        # Weights over 1 are scaled down; under 1, the rest has no sector
        scale = 1 / total if total > 1 else 1
        for sector, weight in mix.items():
            exposure[sector] = exposure.get(sector, 0.0) + value * weight * scale
    return pd.Series(exposure, dtype=float).sort_values(ascending=False)


def diversification(positions: pd.DataFrame, holdings: pd.DataFrame) -> dict | None:
    """How spread out the securities are, as shares of their value.

    `positions` is investments.positions() (or any part of it, such as one
    account's rows) and `holdings` the raw holdings_dump, which has the
    Sector Mix column. Returns None when nothing has a value; otherwise
    {"top_holdings" ((symbol, share of the securities) of the biggest three
    that aren't broad funds, see is_broad_fund), "positions" (how many
    securities, one per ticker across accounts), "broad_share" (the share in
    broad funds), "sector_shares" ((sector, share of the classified
    securities), largest first, from the Sector Mix column) and
    "sector_coverage" (the share of the securities that has sectors; crypto,
    bond funds and unknown funds have none and are left out of the shares)}."""
    df = positions[positions["Value"] > 0]
    if df.empty:
        return None
    # A security held in several accounts is one position
    key = df["Symbol"].where(df["Symbol"] != "", df["Description"])
    by_symbol = df.groupby(key)["Value"].sum().sort_values(ascending=False)
    names = df.groupby(key)["Description"].first()
    weights = by_symbol / by_symbol.sum()
    broad = pd.Series(
        [is_broad_fund(k, names[k]) for k in weights.index], index=weights.index
    )
    singles = weights[~broad]

    sector_shares, sector_coverage = [], 0.0
    exposure = sector_exposure(by_symbol, holdings)
    if exposure.sum() > 0:
        sector_coverage = float(min(1.0, exposure.sum() / by_symbol.sum()))
        sector_shares = [
            (str(k), float(v)) for k, v in (exposure / exposure.sum()).items()
        ]
    return {
        "top_holdings": [(str(k), float(v)) for k, v in singles.head(3).items()],
        "positions": len(by_symbol),
        "broad_share": float(weights[broad].sum()),
        "sector_shares": sector_shares,
        "sector_coverage": sector_coverage,
    }


# ── Savings rate ────────────────────────────────────────────────────────────


def savings_rates(budget_items: dict, saved: float) -> dict[str, float]:
    """The year's savings as a share of income, as the Dashboard tab shows it.

    take_home: the Budget tab's Take-Home Savings row over actual take-home
    pay. saved, the logged contributions to date, stands in when the sheet
    has no such row.
    total: the Total Savings row (take-home savings plus what went to the
    401(k)) over actual gross income; without that row, saved plus the
    401(k) and company match.
    A rate whose figures the sheet doesn't have is left out."""

    def actual(key):
        return budget_items.get(key, (0.0, 0.0))[0]

    take_home_savings = (
        actual("take_home_savings") if "take_home_savings" in budget_items else saved
    )
    total_savings = (
        actual("total_savings")
        if "total_savings" in budget_items
        else saved + actual("401k") + actual("401k_match")
    )
    rates = {}
    if actual("take_home"):
        rates["take_home"] = take_home_savings / actual("take_home")
    if actual("gross_income"):
        rates["total"] = total_savings / actual("gross_income")
    return rates


# ── Category movers ─────────────────────────────────────────────────────────


def category_movers(
    expenses: pd.DataFrame, today: pd.Timestamp, baseline_months: int = 3
) -> tuple[pd.DataFrame, pd.Period | None, int]:
    """Spending by sub-category in the last complete month against its
    average over the (up to baseline_months) months before it, the same
    year: (table, that month, number of baseline months). The table has
    latest, baseline, change and pct (change over baseline, NaN when the
    baseline is zero), biggest change first. Empty when the year has fewer
    than two complete months."""
    latest = today.to_period("M") - 1
    baseline = [
        latest - i
        for i in range(1, baseline_months + 1)
        if (latest - i).year == latest.year
    ]
    if latest.year != today.year or not baseline:
        return pd.DataFrame(columns=_MOVER_COLUMNS), None, 0
    by_month = expenses.assign(month=expenses["date"].dt.to_period("M")).pivot_table(
        index="category", columns="month", values="my_share", aggfunc="sum"
    )
    by_month = by_month.reindex(columns=[latest, *baseline]).fillna(0.0)
    table = pd.DataFrame(
        {"latest": by_month[latest], "baseline": by_month[baseline].mean(axis=1)}
    )
    return _with_change(table), latest, len(baseline)


_MOVER_COLUMNS = ["category", "latest", "baseline", "change", "pct"]


def _with_change(table: pd.DataFrame) -> pd.DataFrame:
    """table's first two columns (new, old) with their change and pct, biggest
    absolute change first, category as a column."""
    new, old = table.columns[:2]
    table = table.assign(change=table[new] - table[old])
    table["pct"] = (table["change"] / table[old]).where(table[old] > 0)
    table = table[(table[new] != 0) | (table[old] != 0)]
    order = table["change"].abs().sort_values(ascending=False).index
    return table.loc[order].rename_axis("category").reset_index()


def load_previous_year_expenses(
    spreadsheet_name: str, year: int, today: pd.Timestamp
) -> pd.DataFrame | None:
    """Last year's expenses up to the same day, from the previous year's
    budget sheet (the name with its year swapped, "Budget - 2025"), or None
    when the name has no year or that sheet can't be read (it must be shared
    with the service account too)."""
    if str(year) not in spreadsheet_name:
        return None
    name = spreadsheet_name.replace(str(year), str(year - 1))
    try:
        tabs = read_values_from_sheets(
            [EXPENSE_LOG_TAB], name, (PARTNER_EXPENSE_LOG_TAB,)
        )
        return parse_expense_logs(tabs, year - 1, today - pd.DateOffset(years=1))
    except Exception:  # optional: the page just leaves the comparison out
        return None


async def aload_previous_year_expenses(
    spreadsheet_name: str, year: int, today: pd.Timestamp
) -> pd.DataFrame | None:
    if str(year) not in spreadsheet_name:
        return None
    name = spreadsheet_name.replace(str(year), str(year - 1))
    try:
        tabs = await aread_values_from_sheets(
            [EXPENSE_LOG_TAB], name, (PARTNER_EXPENSE_LOG_TAB,)
        )
        return parse_expense_logs(tabs, year - 1, today - pd.DateOffset(years=1))
    except Exception:  # optional: the page just leaves the comparison out
        return None


def history_years(budget_year_: int) -> list[int]:
    """The earlier years the Spending page looks back over: HISTORY_YEARS
    (comma separated, e.g. "2024,2025") when set, else just the year before.
    Only years before the budget's own count, oldest first."""
    raw = env("HISTORY_YEARS", "").strip()
    wanted = (
        [int(y) for y in re.findall(r"(?:19|20)\d\d", raw)]
        if raw
        else [budget_year_ - 1]
    )
    return sorted({y for y in wanted if y < budget_year_})


def load_year_expenses(
    spreadsheet_name: str, budget_year_: int, year: int
) -> pd.DataFrame | None:
    """Every expense of an earlier year, from that year's budget sheet (the
    name with its year swapped, "Budget - 2025"), or None when the sheet
    can't be read (it must be shared with the service account too) or the
    name has no year. Unlike load_previous_year_expenses() it isn't cut at
    today's date: the whole year is the history."""
    if str(budget_year_) not in spreadsheet_name:
        return None
    name = spreadsheet_name.replace(str(budget_year_), str(year))
    try:
        tabs = read_values_from_sheets(
            [EXPENSE_LOG_TAB], name, (PARTNER_EXPENSE_LOG_TAB,)
        )
        return parse_expense_logs(tabs, year, pd.Timestamp(year=year, month=12, day=31))
    except Exception:  # optional: the page just leaves that year out
        return None


async def aload_year_expenses(
    spreadsheet_name: str, budget_year_: int, year: int
) -> pd.DataFrame | None:
    if str(budget_year_) not in spreadsheet_name:
        return None
    name = spreadsheet_name.replace(str(budget_year_), str(year))
    try:
        tabs = await aread_values_from_sheets(
            [EXPENSE_LOG_TAB], name, (PARTNER_EXPENSE_LOG_TAB,)
        )
        return parse_expense_logs(tabs, year, pd.Timestamp(year=year, month=12, day=31))
    except Exception:  # optional: the page just leaves that year out
        return None


def year_over_year(this_year: pd.DataFrame, last_year: pd.DataFrame) -> pd.DataFrame:
    """Spending by sub-category so far this year against the same stretch
    last year (both already cut at the same day): this_year, last_year,
    change and pct, biggest change first."""
    table = pd.DataFrame(
        {
            "this_year": this_year.groupby("category")["my_share"].sum(),
            "last_year": last_year.groupby("category")["my_share"].sum(),
        }
    ).fillna(0.0)
    return _with_change(table)


def monthly_year_over_year(
    this_year: pd.DataFrame,
    last_year: pd.DataFrame,
    budgets: pd.DataFrame,
    months: pd.PeriodIndex,
    group: str | None = None,
    category: str | None = None,
) -> pd.DataFrame:
    """Your share per month, this year against last year's same months:
    this_year and last_year, one row per month so far (every month present, 0
    if nothing was spent), for all spending, one category group or one
    sub-category. Last year's sub-categories are put in groups by this year's
    Monthly Expenses tab, so the two lines are always the same slice."""

    def monthly(expenses: pd.DataFrame, index: pd.PeriodIndex) -> pd.Series:
        grouped = with_groups(expenses, budgets)
        if group is not None:
            grouped = grouped[grouped["group"] == group]
        if category is not None:
            grouped = grouped[grouped["category"] == category]
        return grouped.groupby("month")["my_share"].sum().reindex(index).fillna(0.0)

    return pd.DataFrame(
        {
            "this_year": monthly(this_year, months).to_numpy(),
            "last_year": monthly(last_year, months - 12).to_numpy(),
        },
        index=months,
    )


# ── Liquidity ───────────────────────────────────────────────────────────────


def average_monthly_spend(monthly_spend: pd.Series, today: pd.Timestamp) -> float:
    """Mean spending per month over the complete months (the current month is
    still partial); with only that one month, its own."""
    complete = monthly_spend[monthly_spend.index != today.to_period("M")]
    return float((complete if len(complete) else monthly_spend).mean())


def liquidity(net_worth: pd.DataFrame, monthly_spend: float) -> dict[str, float]:
    """Where today's net worth sits by how fast you could spend it, from the
    latest month: cash (savings and checking), invested (taxable accounts),
    locked (retirement), home equity (Real Estate, net of the mortgage on
    sheets that keep it there) and debts, plus how many months of spending
    the cash alone, and cash plus investments, would cover."""
    latest = net_worth.iloc[-1]
    result = {
        "cash": latest["Cash & Savings"],
        "invested": latest["Investments"],
        "locked": latest["Retirement"],
        "home": latest["Real Estate"],
        "debts": latest["Liabilities"],
        "monthly_spend": monthly_spend,
    }
    if monthly_spend > 0:
        result["runway_cash"] = result["cash"] / monthly_spend
        result["runway_liquid"] = (result["cash"] + result["invested"]) / monthly_spend
    return result


def emergency_fund(
    cash: float, monthly_spend: float, months: float
) -> dict[str, float]:
    """The cash you'd want on hand for months of spending, and how far cash is
    above (surplus) or below (shortfall, negative) it."""
    target = monthly_spend * months
    return {"target": target, "surplus": cash - target}


# ── Dividend income ─────────────────────────────────────────────────────────


def load_dividends() -> pd.DataFrame:
    """The pipeline's dividends_ledger tab (its table sits under a summary),
    from the same spreadsheet as holdings_dump. Empty if the tab is missing."""
    return read_from_sheets(
        DIVIDENDS_LEDGER_SHEET_NAME,
        _holdings_spreadsheet_name(),
        header_label="Transaction ID",
    )


async def aload_dividends() -> pd.DataFrame:
    return await aread_from_sheets(
        DIVIDENDS_LEDGER_SHEET_NAME,
        _holdings_spreadsheet_name(),
        header_label="Transaction ID",
    )


def _projected_dividends(tabs: dict[str, list[list]]) -> float | None:
    rows = tabs.get("Stocks", [])
    value = _to_number(_cell(rows[2], 10)) if len(rows) > 2 else 0.0
    return value if value else None


def load_projected_dividends() -> float | None:
    """The yearly dividend the holdings spreadsheet's Stocks tab projects from
    each stock's dividend rate and share count (its cell K3), or None when
    the tab or the cell isn't there."""
    return _projected_dividends(
        read_values_from_sheets(
            [], _holdings_spreadsheet_name(), optional_worksheet_names=("Stocks",)
        )
    )


async def aload_projected_dividends() -> float | None:
    return _projected_dividends(
        await aread_values_from_sheets(
            [], _holdings_spreadsheet_name(), optional_worksheet_names=("Stocks",)
        )
    )


def parse_dividends(raw: pd.DataFrame) -> pd.DataFrame:
    """The ledger as date, institution, name (its ticker, else the security's
    name) and amount, oldest first."""
    columns = ["date", "institution", "name", "amount"]
    if raw.empty:
        return pd.DataFrame(columns=columns)

    def text(column):
        return raw[column].fillna("").astype(str).str.strip()

    symbol = text("Symbol") if "Symbol" in raw else pd.Series("", index=raw.index)
    df = pd.DataFrame(
        {
            "date": raw["Posted"].map(_to_date),
            "institution": text("Institution"),
            "name": symbol.where(symbol != "", text("Security")),
            "amount": raw["Amount"].map(_to_number),
        }
    )
    return df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)


def dividends_by_month(dividends: pd.DataFrame, months: pd.PeriodIndex) -> pd.DataFrame:
    """Month x institution of the dividends received, every month present."""
    table = dividends.assign(month=dividends["date"].dt.to_period("M")).pivot_table(
        index="month", columns="institution", values="amount", aggfunc="sum"
    )
    return table.reindex(index=months).fillna(0.0)


def top_dividend_payers(
    dividends: pd.DataFrame, year: int, n: int = 10
) -> pd.DataFrame:
    """The year's biggest payers by name: name, total and payments."""
    this_year = dividends[dividends["date"].dt.year == year]
    table = (
        this_year.groupby("name")
        .agg(total=("amount", "sum"), count=("amount", "size"))
        .sort_values("total", ascending=False)
    )
    return table.head(n).reset_index()


# Interest on a joint account is split evenly between the two of you. An
# account is joint when its name says so ("Joint 3.55% APY") or when it
# matches an entry of the JOINT_INTEREST_ACCOUNTS env var: comma-separated
# pieces of "<institution> <account name>" (an account number, say), for a
# joint account whose name doesn't say so.
JOINT_SHARE = 0.5
JOINT_INTEREST_ENV_VAR = "JOINT_INTEREST_ACCOUNTS"
_JOINT = re.compile(r"\bjoint\b", re.IGNORECASE)
_TRAILING_ID = re.compile(r"\s*\([^()]*\)\s*$")


def joint_interest_accounts() -> list[str]:
    """The JOINT_INTEREST_ACCOUNTS entries, lower-cased, blanks dropped."""
    raw = env(JOINT_INTEREST_ENV_VAR, "")
    return [part.strip().lower() for part in raw.split(",") if part.strip()]


def load_interest() -> pd.DataFrame:
    """The pipeline's interest_ledger tab (its table sits under a summary),
    from the same spreadsheet as holdings_dump. Empty if the tab is missing."""
    return read_from_sheets(
        INTEREST_LEDGER_SHEET_NAME,
        _holdings_spreadsheet_name(),
        header_label="Transaction ID",
    )


async def aload_interest() -> pd.DataFrame:
    return await aread_from_sheets(
        INTEREST_LEDGER_SHEET_NAME,
        _holdings_spreadsheet_name(),
        header_label="Transaction ID",
    )


def parse_interest(
    raw: pd.DataFrame,
    joint_share: float = JOINT_SHARE,
    joint_accounts: list[str] | None = None,
) -> pd.DataFrame:
    """The ledger as date, institution, account (named without its trailing
    id), whether it's a joint account, the full amount and your share of it
    (`share`: the full amount, or `joint_share` of it on a joint account),
    oldest first. An account is joint when its name has the word "joint" or
    contains one of `joint_accounts` (default: the JOINT_INTEREST_ACCOUNTS
    env var) in "<institution> <account name>"."""
    columns = ["date", "institution", "account", "joint", "amount", "share"]
    if raw.empty:
        return pd.DataFrame(columns=columns)

    def text(column):
        return raw[column].fillna("").astype(str).str.strip()

    name = text("Account Name")
    amount = raw["Amount"].map(_to_number)
    listed = (
        joint_interest_accounts()
        if joint_accounts is None
        else [a.strip().lower() for a in joint_accounts if a.strip()]
    )
    full_name = (text("Institution") + " " + name).str.lower()
    joint = name.map(lambda n: bool(_JOINT.search(n))) | full_name.map(
        lambda n: any(piece in n for piece in listed)
    )
    df = pd.DataFrame(
        {
            "date": raw["Posted"].map(_to_date),
            "institution": text("Institution"),
            "account": name.map(lambda n: _TRAILING_ID.sub("", n)),
            "joint": joint,
            "amount": amount,
            "share": amount.where(~joint, amount * joint_share),
        }
    )
    return df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)


def _interest_label(interest: pd.DataFrame) -> pd.Series:
    return interest["institution"] + " · " + interest["account"]


def interest_by_month(interest: pd.DataFrame, months: pd.PeriodIndex) -> pd.DataFrame:
    """Month x account of your share of the interest, every month present."""
    table = interest.assign(
        month=interest["date"].dt.to_period("M"), label=_interest_label(interest)
    ).pivot_table(index="month", columns="label", values="share", aggfunc="sum")
    return table.reindex(index=months).fillna(0.0)


def interest_by_account(interest: pd.DataFrame, year: int) -> pd.DataFrame:
    """One row per account for the year: its label, whether it's joint, the
    full interest (`full`), your share of it (`share`) and the payment
    count, biggest share first."""
    rows = interest[interest["date"].dt.year == year]
    if rows.empty:
        return pd.DataFrame(columns=["label", "joint", "full", "share", "count"])
    grouped = rows.assign(label=_interest_label(rows)).groupby("label", sort=False)
    table = grouped.agg(
        joint=("joint", "first"),
        full=("amount", "sum"),
        share=("share", "sum"),
        count=("amount", "size"),
    )
    return table.sort_values("share", ascending=False).reset_index()


def dividend_run_rate(
    dividends: pd.DataFrame, today: pd.Timestamp
) -> dict[str, float] | None:
    """Dividends over the last 12 months and a yearly pace: that sum, or when
    the ledger has less than a year of history (it only grows from when the
    pipeline started), what it holds scaled up to twelve months. None if
    there are no dividends in the last 12 months."""
    recent = dividends[dividends["date"] > today - pd.DateOffset(years=1)]
    if recent.empty:
        return None
    first = dividends["date"].min()
    covered = min(12.0, max(1.0, (today - first).days / 30.4))
    total = float(recent["amount"].sum())
    return {
        "last_12_months": total,
        "per_year": total * 12 / covered,
        "months_of_history": covered,
        "estimated": covered < 12,
    }
