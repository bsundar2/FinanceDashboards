"""The Investments page's figures, from the pipeline's holdings_dump tab (one
row per security per account) once FinanceToSheets has added its Price,
Previous Close and Quote Date columns.

Pure pandas, no Sheets access, so it's unit-tested on made-up rows
(tests/test_investments.py). Three things come from three sources and each
degrades on its own: the holding's value is SimpleFIN's market value, the
1-day change is shares x (Price - Previous Close) from the pipeline's yfinance
lookup, and the total change needs a cost, shares x the institution's
purchase price. A holding without a quote or a cost simply has no figure for
that column and is left out of that column's totals."""

import pandas as pd

POSITION_COLUMNS = [
    "Institution",
    "Account",
    "Symbol",
    "Description",
    "Shares",
    "Value",
    "Cost",
    "Price",
    "Previous Close",
    "Day Change",
    "Total Change",
    "Quote Date",
]


def _number(values: pd.Series) -> pd.Series:
    """Numbers out of a sheet column that may hold text ("$1,234") or blanks."""
    text = values.astype(str).str.replace(r"[$,\s]", "", regex=True)
    return pd.to_numeric(text, errors="coerce")


def _column(holdings: pd.DataFrame, name: str) -> pd.Series:
    if name in holdings.columns:
        return holdings[name]
    return pd.Series([None] * len(holdings), index=holdings.index, dtype=object)


def positions(holdings: pd.DataFrame) -> pd.DataFrame:
    """One row per holding (per account) with its value, cost, price and
    changes: Shares, Value (market value), Cost (shares x purchase price, blank
    when the institution reports none), Price and Previous Close (blank
    unless both are there), Day Change (shares x the price move) and Total
    Change (Value - Cost). A sheet without the quote columns just has none."""
    if holdings.empty:
        return pd.DataFrame(columns=POSITION_COLUMNS)
    shares = _number(_column(holdings, "Shares"))
    purchase = _number(_column(holdings, "Purchase Price (raw)"))
    price = _number(_column(holdings, "Price"))
    previous = _number(_column(holdings, "Previous Close"))
    quoted = price.notna() & (previous > 0)
    cost = (shares * purchase).where(purchase > 0)
    value = _number(_column(holdings, "Market Value"))
    return pd.DataFrame(
        {
            "Institution": _column(holdings, "Institution").astype(str),
            "Account": _column(holdings, "Account Name").astype(str),
            "Symbol": _column(holdings, "Symbol").fillna("").astype(str).str.strip(),
            "Description": _column(holdings, "Description").fillna("").astype(str),
            "Shares": shares,
            "Value": value,
            "Cost": cost,
            "Price": price.where(quoted),
            "Previous Close": previous.where(quoted),
            "Day Change": (shares * (price - previous)).where(quoted),
            "Total Change": value - cost,
            "Quote Date": _column(holdings, "Quote Date"),
        },
        columns=POSITION_COLUMNS,
    )


# A live quote is only used when shares x price is within this share of the
# holding's own market value, so a symbol Yahoo means differently (a 401(k)
# fund code, a crypto ticker) can't put a wrong price on it. Same rule as
# FinanceToSheets's own quote lookup.
QUOTE_TOLERANCE = 0.30


def quotes_from_holdings(holdings: pd.DataFrame) -> pd.DataFrame:
    """The holdings' own Price, Previous Close and Quote Date, indexed by
    symbol, for apply_live_quotes(). FinanceToSheets writes Price and Previous
    Close as GOOGLEFINANCE formulas, which Google keeps current between the
    pipeline's runs, so the sheet's prices are fresher than its Market Value
    (SimpleFIN's, as of the run). Rows without a numeric positive price are
    left out; a symbol held in several accounts counts once."""
    symbol = _column(holdings, "Symbol").fillna("").astype(str).str.strip()
    quotes = pd.DataFrame(
        {
            "Price": pd.to_numeric(_column(holdings, "Price"), errors="coerce"),
            "Previous Close": pd.to_numeric(
                _column(holdings, "Previous Close"), errors="coerce"
            ),
            "Quote Date": _column(holdings, "Quote Date"),
        }
    )
    quotes.index = symbol
    quotes = quotes[(quotes.index != "") & (quotes["Price"] > 0)]
    return quotes[~quotes.index.duplicated()]


def apply_live_quotes(holdings: pd.DataFrame, quotes: pd.DataFrame) -> pd.DataFrame:
    """The holdings with live prices laid over the pipeline's: where a symbol
    has a quote (indexed by symbol: Price, Previous Close, Quote Date) and
    shares x price is within QUOTE_TOLERANCE of the holding's market value,
    its Price, Previous Close and Quote Date are replaced and its Market Value
    becomes shares x price. Every other row is left as the pipeline wrote it.
    Returns a copy; also adds a `Live` column (True where replaced)."""
    out = holdings.copy()
    out["Live"] = False
    if out.empty or quotes is None or quotes.empty:
        return out
    symbol = _column(out, "Symbol").fillna("").astype(str).str.strip()
    shares = _number(_column(out, "Shares"))
    value = _number(_column(out, "Market Value"))
    price = pd.to_numeric(symbol.map(quotes["Price"]), errors="coerce")
    previous = pd.to_numeric(symbol.map(quotes["Previous Close"]), errors="coerce")
    implied = shares * price
    ok = (
        price.notna()
        & (previous > 0)
        & (shares > 0)
        & (value > 0)
        & ((implied - value).abs() <= QUOTE_TOLERANCE * value)
    )
    for column in ("Price", "Previous Close", "Quote Date", "Market Value"):
        if column not in out.columns:
            out[column] = None
        out[column] = out[column].astype(object)
    out.loc[ok, "Price"] = price[ok]
    out.loc[ok, "Previous Close"] = previous[ok]
    out.loc[ok, "Quote Date"] = symbol[ok].map(quotes["Quote Date"])
    out.loc[ok, "Market Value"] = implied[ok]
    out.loc[ok, "Live"] = True
    return out


def account_label(row) -> str:
    """How an account is named in the page's filter and table."""
    return f"{row['Institution']} · {row['Account']}"


def _known_sum(values: pd.Series) -> float:
    """The sum, or NaN when any value is missing: a position held in two
    accounts with a cost for only one of them has no cost, not half of one."""
    return values.sum(min_count=len(values)) if len(values) else float("nan")


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else float("nan")


def totals(frame: pd.DataFrame) -> dict:
    """Headline figures for some holdings. Each change covers only the
    holdings that have the figure, and `*_coverage` says how much of the
    value that is, so a total never silently stands for more than it counts.

    value, day_change / day_pct (against yesterday's value of the quoted
    holdings), invested / total_change / total_pct (against the cost of the
    holdings with one), day_coverage, cost_coverage."""
    value = frame["Value"].sum()
    quoted = frame[frame["Day Change"].notna()]
    costed = frame[frame["Total Change"].notna()]
    day_change = quoted["Day Change"].sum()
    cost = costed["Cost"].sum()
    total_change = costed["Total Change"].sum()
    return {
        "value": value,
        "day_change": day_change if len(quoted) else float("nan"),
        "day_pct": (
            _ratio(day_change, quoted["Value"].sum() - day_change)
            if len(quoted)
            else float("nan")
        ),
        "invested": cost if len(costed) else float("nan"),
        "total_change": total_change if len(costed) else float("nan"),
        "total_pct": _ratio(total_change, cost) if len(costed) else float("nan"),
        "day_coverage": _ratio(quoted["Value"].sum(), value),
        "cost_coverage": _ratio(costed["Value"].sum(), value),
    }


def by_symbol(frame: pd.DataFrame) -> pd.DataFrame:
    """One row per security across the given holdings (a fund held in
    several accounts is one row): Symbol, Description, Shares, Value, Price,
    Day Change, Day % (the price move), Avg Cost, Cost, Total Change, Total %
    and Weight (its share of the value shown). Largest value first."""
    columns = [
        "Symbol",
        "Description",
        "Shares",
        "Value",
        "Price",
        "Day Change",
        "Day %",
        "Avg Cost",
        "Cost",
        "Total Change",
        "Total %",
        "Weight",
    ]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    key = frame["Symbol"].where(frame["Symbol"] != "", frame["Description"])
    rows = []
    for _, group in frame.groupby(key, sort=False):
        shares = group["Shares"].sum()
        cost = _known_sum(group["Cost"])
        value = group["Value"].sum()
        price = group["Price"].dropna()
        previous = group["Previous Close"].dropna()
        rows.append(
            {
                "Symbol": group["Symbol"].iloc[0],
                "Description": group["Description"].iloc[0],
                "Shares": shares,
                "Value": value,
                "Price": price.iloc[0] if len(price) else float("nan"),
                "Day Change": _known_sum(group["Day Change"]),
                "Day %": (
                    _ratio(price.iloc[0], previous.iloc[0]) - 1
                    if len(price) and len(previous)
                    else float("nan")
                ),
                "Avg Cost": _ratio(cost, shares),
                "Cost": cost,
                "Total Change": value - cost,
                "Total %": _ratio(value - cost, cost),
            }
        )
    table = pd.DataFrame(rows)
    total = table["Value"].sum()
    table["Weight"] = table["Value"] / total if total else float("nan")
    return table[columns].sort_values("Value", ascending=False).reset_index(drop=True)


def by_account(frame: pd.DataFrame) -> pd.DataFrame:
    """totals() for each account: Account, Value, Day Change, Day %, Cost,
    Total Change, Total %, largest value first."""
    columns = [
        "Account",
        "Value",
        "Day Change",
        "Day %",
        "Cost",
        "Total Change",
        "Total %",
    ]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    rows = []
    for _, group in frame.groupby(["Institution", "Account"], sort=False):
        figures = totals(group)
        rows.append(
            {
                "Account": account_label(group.iloc[0]),
                "Value": figures["value"],
                "Day Change": figures["day_change"],
                "Day %": figures["day_pct"],
                "Cost": figures["invested"],
                "Total Change": figures["total_change"],
                "Total %": figures["total_pct"],
            }
        )
    return (
        pd.DataFrame(rows, columns=columns)
        .sort_values("Value", ascending=False)
        .reset_index(drop=True)
    )
