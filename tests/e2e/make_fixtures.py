"""Turn a demo workbook (src.demo_data, with cached values) into the JSON the browser test serves
as Google Sheets: {tab: matrix of cell values}. Dates become serial day numbers, as the real API
returns for unformatted values.

    python -m src.demo_data --out "Demo Budget - 2026.xlsx" --prior-years 1
    python tests/e2e/make_fixtures.py "Demo Budget - 2026.xlsx" fixtures/demo_sheets.json
    python tests/e2e/make_fixtures.py "Demo Budget - 2025.xlsx" fixtures/demo_sheets_2025.json
"""
import datetime as dt
import json
import sys

import openpyxl
from openpyxl.utils.datetime import to_excel


def cell(v):
    if v is None:
        return ""
    if isinstance(v, (dt.datetime, dt.date)):
        return float(to_excel(v))
    return v


def main(src, dest):
    wb = openpyxl.load_workbook(src, data_only=True)
    out = {}
    for ws in wb.worksheets:
        rows = [[cell(c) for c in r] for r in ws.iter_rows(values_only=True)]
        while rows and not any(v != "" for v in rows[-1]):
            rows.pop()
        out[ws.title] = [list(r) for r in rows]
    with open(dest, "w") as f:
        json.dump(out, f)


if __name__ == "__main__":
    main(*sys.argv[1:3])
