"""Live prices for the Investments page, from a `quotes` tab in the holdings
spreadsheet.

FinanceToSheets writes Price / Previous Close into holdings_dump only on its
5-hourly run, and Yahoo refuses lookups from Render's servers, so the page
reads prices Google Finance keeps fresh instead: a `quotes` tab whose
GOOGLEFINANCE formulas Google recalculates itself (about 15-20 minutes behind
the market during trading hours). The tab's layout, header in row 1:

    Symbol                Price                          Previous Close
    =UNIQUE(FILTER(...))  =IFERROR(GOOGLEFINANCE(A2,     =IFERROR(GOOGLEFINANCE(A2,
                          "price"))  (filled down)       "closeyest"))  (filled down)

A "Quote Date" column is used when present, otherwise the day it is read.
Symbols Google doesn't know (a 401(k) fund code) come back blank or as an
error and are skipped. The read goes through the shared Sheets cache, which
Reload clears; how quotes are laid over the holdings is
`investments.apply_live_quotes()`."""

from datetime import datetime, timezone

import pandas as pd

QUOTES_COLUMNS = ["Price", "Previous Close", "Quote Date"]


def parse_quotes(tab: pd.DataFrame, today: str | None = None) -> pd.DataFrame:
    """A frame indexed by symbol with Price, Previous Close and Quote Date from
    the raw `quotes` tab, holding only the symbols with a positive price. A
    price that isn't a number (#N/A, loading) drops the symbol. Raises when
    the tab is missing or empty, so the page can say so and keep the sheet's
    prices."""
    if tab is None or tab.empty:
        raise RuntimeError("no quotes tab")
    columns = {str(c).strip().lower(): c for c in tab.columns}
    if "symbol" not in columns or "price" not in columns:
        raise RuntimeError("quotes tab needs Symbol and Price columns")
    out = pd.DataFrame(
        {
            "Symbol": tab[columns["symbol"]].astype(str).str.strip(),
            "Price": pd.to_numeric(tab[columns["price"]], errors="coerce"),
        }
    )
    previous = columns.get("previous close")
    out["Previous Close"] = (
        pd.to_numeric(tab[previous], errors="coerce") if previous else float("nan")
    )
    stamp = columns.get("quote date")
    default = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out["Quote Date"] = tab[stamp].astype(str).str.strip() if stamp else default
    out = out[(out["Symbol"] != "") & (out["Price"] > 0)]
    out = out.drop_duplicates("Symbol").set_index("Symbol")
    if out.empty:
        raise RuntimeError("no prices in the quotes tab")
    return out[QUOTES_COLUMNS]
