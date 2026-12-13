import json
import logging
import threading
import time

import pandas as pd

from src.constants.gsheets import SHEETS_AUTHENTICATION_FILE
from src.runtime import IN_BROWSER, browser_api

logger = logging.getLogger(__name__)

# The dashboards read the same tabs on every page load. Each marimo session
# used to download and hold its own copy, and a few open pages exhausted the
# free Render instance's 512 MiB. Reads are now shared through this cache for
# a few minutes; the pages' Reload button calls clear_cache().
CACHE_TTL_SECONDS = 300
_cache: dict[tuple, tuple[float, object]] = {}
_cache_lock = threading.Lock()


def clear_cache() -> None:
    """Forget every cached read, so the next one goes to Google Sheets."""
    with _cache_lock:
        _cache.clear()


def _cached(key: tuple, read):
    """read()'s result for key, reusing one read made in the last
    CACHE_TTL_SECONDS. Failed reads aren't cached. The lock is held during the
    read, so sessions opening together make one request, not one each."""
    with _cache_lock:
        now = time.monotonic()
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL_SECONDS:
            return hit[1]
        value = read()
        _cache[key] = (time.monotonic(), value)
        # Drop expired entries so the cache can't grow
        for stale in [
            k for k, (t, _) in _cache.items() if now - t >= CACHE_TTL_SECONDS
        ]:
            del _cache[stale]
        return value


def _read_from_sheets(
    worksheet_name: str,
    spreadsheet_name: str,
    header_label: str | None = None,
) -> pd.DataFrame:
    """The tab as a DataFrame, headed by its first row - or, with
    header_label, by the first row that has a cell equal to it, for a table
    with something above it (a summary). A tab that has content but no such
    row raises rather than reading as empty, so a caller that rebuilds the
    tab from what it read can't wipe it. A missing tab reads as empty."""
    import pygsheets  # not available in the browser, which reads through JS

    # Login/Authenticate
    gc = pygsheets.authorize(service_account_file=SHEETS_AUTHENTICATION_FILE)

    sheet = gc.open(spreadsheet_name)
    try:
        worksheet = sheet.worksheet_by_title(worksheet_name)
    except pygsheets.WorksheetNotFound:
        return pd.DataFrame()
    if header_label is None:
        # get_as_df returns a DataFrame with headers from the first row
        return worksheet.get_as_df()

    return _table_under_header(
        worksheet.get_as_df(has_header=False), header_label, worksheet_name
    )


def _table_under_header(
    values: pd.DataFrame, header_label: str, worksheet_name: str
) -> pd.DataFrame:
    """The table whose header row is the first with a cell equal to
    header_label, without its blank rows, from a tab read without a header."""
    for index in range(len(values)):
        row = values.iloc[index]
        if (row.astype(str) == header_label).any():
            table = values.iloc[index + 1 :]
            blank = table.isna() | (
                table.astype(str).apply(lambda c: c.str.strip()) == ""
            )
            table = table[~blank.all(axis=1)].reset_index(drop=True)
            table.columns = [str(label) for label in row]
            return table
    if (values.astype(str) != "").any().any():
        raise ValueError(f"No '{header_label}' header row in '{worksheet_name}'")
    return pd.DataFrame()


def _read_values_from_sheets(
    worksheet_names: list[str],
    spreadsheet_name: str,
    optional_worksheet_names: tuple[str, ...] = (),
) -> dict[str, list[list]]:
    """Every cell of each named tab as a matrix of raw values (numbers as
    numbers, dates as serial day numbers), for tabs laid out as a report
    rather than a table with its header in row 1. Opens the spreadsheet once
    for all the tabs. An optional tab the spreadsheet doesn't have is left
    out of the result; any other missing tab raises."""
    import pygsheets  # not available in the browser, which reads through JS

    gc = pygsheets.authorize(service_account_file=SHEETS_AUTHENTICATION_FILE)

    sheet = gc.open(spreadsheet_name)
    values = {}
    for name in [*worksheet_names, *optional_worksheet_names]:
        try:
            worksheet = sheet.worksheet_by_title(name)
        except pygsheets.WorksheetNotFound:
            if name in optional_worksheet_names:
                continue
            raise
        values[name] = worksheet.get_all_values(
            include_tailing_empty=False,
            include_tailing_empty_rows=False,
            value_render=pygsheets.ValueRenderOption.UNFORMATTED_VALUE,
            date_time_render_option=pygsheets.DateTimeRenderOption.SERIAL_NUMBER,
        )
    return values


def read_from_sheets(
    worksheet_name: str,
    spreadsheet_name: str,
    header_label: str | None = None,
) -> pd.DataFrame:
    """_read_from_sheets() through the cache (callers get their own copy)."""
    key = ("df", worksheet_name, spreadsheet_name, header_label)
    return _cached(
        key, lambda: _read_from_sheets(worksheet_name, spreadsheet_name, header_label)
    ).copy()


def read_values_from_sheets(
    worksheet_names: list[str],
    spreadsheet_name: str,
    optional_worksheet_names: tuple[str, ...] = (),
) -> dict[str, list[list]]:
    """_read_values_from_sheets() through the cache. The matrices are shared
    between callers, which only read them."""
    key = ("values", tuple(worksheet_names), spreadsheet_name, optional_worksheet_names)
    return _cached(
        key,
        lambda: _read_values_from_sheets(
            worksheet_names, spreadsheet_name, optional_worksheet_names
        ),
    )


# ── In the browser ──────────────────────────────────────────────────────────
# The static site reads the sheets with the visitor's own Google sign-in, through
# the page's JavaScript (src/wasm/findash.js): pygsheets and its service
# account can't run in the browser, and a key can't be shipped to one. The
# async readers below work in both places, so a notebook cell can `await` them
# wherever it runs.


def _numericise(value):
    """A cell as pygsheets numerizes it for get_as_df: text that is a number
    becomes one, an empty cell stays ''."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return value
    for convert in (int, float):
        try:
            return convert(text)
        except ValueError:
            pass
    return value


def _frame_from_matrix(
    matrix: list[list], header_label: str | None, worksheet_name: str
) -> pd.DataFrame:
    """What read_from_sheets returns, from the tab's cells as the Sheets API
    gives them (formatted, rows cut off after their last value)."""
    if not matrix:
        return pd.DataFrame()
    width = max(len(row) for row in matrix)
    rows = [
        [_numericise(cell) for cell in row] + [""] * (width - len(row))
        for row in matrix
    ]
    if header_label is None:
        return pd.DataFrame(rows[1:], columns=rows[0])
    return _table_under_header(pd.DataFrame(rows), header_label, worksheet_name)


async def aread_from_sheets(
    worksheet_name: str,
    spreadsheet_name: str,
    header_label: str | None = None,
) -> pd.DataFrame:
    """read_from_sheets, for a notebook cell that awaits it."""
    if not IN_BROWSER:
        return read_from_sheets(worksheet_name, spreadsheet_name, header_label)
    raw = await browser_api().readTable(spreadsheet_name, worksheet_name)
    return _frame_from_matrix(json.loads(raw), header_label, worksheet_name)


async def aread_values_from_sheets(
    worksheet_names: list[str],
    spreadsheet_name: str,
    optional_worksheet_names: tuple[str, ...] = (),
) -> dict[str, list[list]]:
    """read_values_from_sheets, for a notebook cell that awaits it."""
    if not IN_BROWSER:
        return read_values_from_sheets(
            worksheet_names, spreadsheet_name, optional_worksheet_names
        )
    raw = await browser_api().readValues(
        spreadsheet_name,
        json.dumps(list(worksheet_names)),
        json.dumps(list(optional_worksheet_names)),
    )
    return json.loads(raw)
