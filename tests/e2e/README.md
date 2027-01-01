# Browser test of the static site

Runs the built site (`scripts/build_static.py`) in headless Chromium with Google faked: the
Identity Services script returns a fake token, and Drive `files.list` and Sheets `values:batchGet`
are answered from a demo workbook. Pyodide and marimo's runtime files are served from a local
mirror. **It does not test a real Google sign-in or real API responses**; do that by hand.

Not run by `pytest` (it needs Node, Playwright and a ~1 GB Pyodide mirror).

## Setup
1. `python scripts/build_static.py --out dist --client-id test`
2. Fixtures (see `make_fixtures.py`): the demo workbook for this year and, for Spending's
   "Across the years", the year before (`--prior-years 1`).
3. A Pyodide mirror in `$PYODIDE_DIR`: the files of Pyodide 314.0.0 (what `cdn.jsdelivr.net/pyodide/v314.0.0/full/`
   serves), plus `marimo_base-*.whl` and `pyodide-lock-marimo.json` (marimo's `pyodide-lock.json`) from
   `wasm.marimo.app`. The test logs `[pyodide miss]` / `[wasm.marimo.app miss]` for any file it lacks.
4. `cd tests/e2e && npm install` (pins Playwright 1.58.0, which matches the Chromium build already
   installed on this machine). Check it with `npm run smoke`. Don't run `playwright install`: it would
   download a different Chromium than the one the pinned Playwright expects.

## Run
```bash
DIST=dist PYODIDE_DIR=/path/to/pyodide FIXTURES=fixtures OUT=out node tests/e2e/run.js spending
```
One page per run (a run takes minutes); give parallel runs different `PORT`s. It prints console
errors, error text in the page, the sections found, the Google API calls made, and for `spending`
also the search, one-offs and year-dropdown checks. `FAIL=1` makes Drive find nothing, to see the
"Spreadsheet ... not found" message. `CLICK=<chip label>` clicks a Net Worth chip.
