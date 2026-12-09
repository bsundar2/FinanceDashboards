"""Live prices for the Investments page, straight from yfinance.

FinanceToSheets writes Price / Previous Close into holdings_dump only on its
5-hourly run. The Investments page can instead look the symbols up itself when
it loads or reloads, so prices are as fresh as Yahoo's (about 15 minutes behind
during market hours). Results are shared across sessions for a couple of
minutes, like the Sheets reads, so open pages don't each hit Yahoo.

Only the lookup lives here (the network part); how quotes are laid over the
holdings is `investments.apply_live_quotes()`."""

import logging
import threading
import time
from datetime import datetime, timezone

import pandas as pd

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 120
_cache: dict[tuple, tuple[float, pd.DataFrame, datetime]] = {}
_lock = threading.Lock()


def clear_cache() -> None:
    """Forget cached quotes, so the next lookup goes to Yahoo."""
    with _lock:
        _cache.clear()


def _download(symbols: list[str]) -> pd.DataFrame:
    import yfinance as yf  # imported here: the module is optional for tests

    return yf.download(
        symbols,
        period="7d",
        interval="1d",
        auto_adjust=False,
        progress=False,
        threads=True,
    )


def _last_two(closes: pd.DataFrame, symbols: list[str]) -> pd.DataFrame:
    """Symbol -> Price (last close with a value), Previous Close (the one
    before it) and Quote Date, from a Close frame with one column per symbol."""
    if isinstance(closes, pd.Series):  # a single symbol comes back as a series
        closes = closes.to_frame(symbols[0])
    rows = {}
    for symbol in closes.columns:
        series = closes[symbol].dropna()
        if series.empty:
            continue
        rows[str(symbol)] = {
            "Price": float(series.iloc[-1]),
            "Previous Close": float(series.iloc[-2]) if len(series) > 1 else None,
            "Quote Date": pd.Timestamp(series.index[-1]).strftime("%Y-%m-%d"),
        }
    return pd.DataFrame.from_dict(
        rows, orient="index", columns=["Price", "Previous Close", "Quote Date"]
    )


def get_quotes(symbols) -> tuple[pd.DataFrame, datetime]:
    """(quotes, fetched_at): a frame indexed by symbol with Price, Previous
    Close and Quote Date, holding only the symbols Yahoo returned a price for.
    Raises on a failed lookup (nothing is cached then)."""
    wanted = sorted({str(s).strip() for s in symbols if str(s).strip()})
    if not wanted:
        return _last_two(pd.DataFrame(), ["_"]), datetime.now(timezone.utc)
    key = tuple(wanted)
    with _lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_TTL_SECONDS:
            return hit[1], hit[2]
        data = _download(wanted)
        if data is None or data.empty:
            raise RuntimeError("Yahoo returned no prices")
        quotes = _last_two(data["Close"], wanted)
        fetched_at = datetime.now(timezone.utc)
        _cache.clear()  # symbol sets change rarely; keep at most one entry
        _cache[key] = (time.monotonic(), quotes, fetched_at)
        logger.info("Live quotes: %d of %d symbols", len(quotes), len(wanted))
        return quotes, fetched_at
