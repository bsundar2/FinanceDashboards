# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "marimo",
#     "pandas",
#     "anywidget",
# ]
# ///
import marimo

__generated_with = "0.6.0"
app = marimo.App(width="full", html_head_file="heartbeat_head.html")


@app.cell
async def __():
    # In the browser (the static site, scripts/build_static.py) the notebook is
    # all that was loaded, so fetch the app's own modules first. On a server
    # they are already importable.
    import sys

    import marimo as _mo

    if sys.platform == "emscripten":
        from pyodide.http import pyfetch

        _archive = await pyfetch(
            str(_mo.notebook_location() / "public" / "findash_src.zip")
        )
        await _archive.unpack_archive(extract_dir="/findash")
        sys.path.insert(0, "/findash")

        from src.runtime import init_browser

        await init_browser()  # the page's settings, which env() reads
    ready = True
    return (ready,)


@app.cell
def __(ready):
    ready  # the modules are importable now
    import html

    import marimo as mo
    import pandas as pd

    from src import investments as inv
    from src import personal_finance as pf
    from src.dashboard_nav import INVESTMENTS, nav_html
    from src.finance_ui import STYLE, fold, kpi_row, kpi_tile, money, stat_tile, table

    return (
        INVESTMENTS,
        STYLE,
        fold,
        html,
        inv,
        kpi_row,
        kpi_tile,
        mo,
        money,
        nav_html,
        pd,
        pf,
        stat_tile,
        table,
    )


@app.cell
def __(INVESTMENTS, mo, nav_html):
    mo.Html(nav_html(INVESTMENTS))
    return


@app.cell
def __(STYLE, mo):
    # ── Same dark look as the other pages ───────────────────────────────────
    mo.Html(STYLE)
    return


@app.cell
def __(mo):
    reload = mo.ui.button(
        label="↻ Reload from Sheets", value=0, on_click=lambda n: n + 1
    )
    return (reload,)


@app.cell
async def __(pd, pf, reload):
    # ── The pipeline's holdings_dump tab (re-runs on Reload) ────────────────
    if reload.value:  # Reload skips the shared cache
        pf.clear_sheet_cache()
    try:
        holdings, load_error = await pf.aload_holdings(), None
    except Exception as e:  # shown on the page instead of a stack trace
        holdings, load_error = pd.DataFrame(), f"{type(e).__name__}: {e}"
    return holdings, load_error


@app.cell
def __(holdings, inv, load_error):
    # ── Live prices over the pipeline's (its are up to ~5 hours old) ────────
    live_holdings, quote_note = holdings, ""
    if not load_error and not holdings.empty:
        try:
            _quotes = inv.quotes_from_holdings(holdings)
            live_holdings = inv.apply_live_quotes(holdings, _quotes)
        except Exception as e:  # fall back to the pipeline's prices
            quote_note = f"live prices unavailable ({e}); using the sheet's"
    return live_holdings, quote_note


@app.cell
def __(html, inv, live_holdings, load_error, mo):
    # ── Every holding with its value, cost, price and changes ───────────────
    if load_error:
        mo.stop(
            True,
            mo.Html(f"""
        <div class="terminal"><div class="t-section">Could not load holdings_dump</div>
        <div class="t-note">{html.escape(load_error)}<br><br>Check that the spreadsheet named by
        HOLDINGS_SPREADSHEET_NAME is shared with the service account and that GSHEETS_AUTH_FILE points
        at its credentials.</div></div>"""),
        )
    positions = inv.positions(live_holdings)
    mo.stop(
        positions.empty,
        mo.Html(
            '<div class="terminal"><div class="t-note">No holdings in holdings_dump yet.</div></div>'
        ),
    )
    return (positions,)


@app.cell
def __(inv, mo, positions):
    # ── What to show: one account or all of them, sorted by a column ────────
    ALL_ACCOUNTS = "All accounts"
    account_pick = mo.ui.dropdown(
        options=[ALL_ACCOUNTS]
        + sorted({inv.account_label(r) for _, r in positions.iterrows()}),
        value=ALL_ACCOUNTS,
    )
    sort_pick = mo.ui.dropdown(
        options={
            "Value": "Value",
            "1-day change ($)": "Day Change",
            "1-day change (%)": "Day %",
            "Total change ($)": "Total Change",
            "Total change (%)": "Total %",
        },
        value="Value",
    )
    return ALL_ACCOUNTS, account_pick, sort_pick


@app.cell
def __(ALL_ACCOUNTS, account_pick, inv, positions):
    _labels = positions.apply(inv.account_label, axis=1)
    shown = (
        positions
        if account_pick.value == ALL_ACCOUNTS
        else positions[_labels == account_pick.value]
    )
    return (shown,)


@app.cell
def __(
    account_pick,
    html,
    inv,
    kpi_row,
    kpi_tile,
    mo,
    money,
    pd,
    positions,
    quote_note,
    reload,
    shown,
    sort_pick,
    stat_tile,
):
    # ── Header and headline figures ─────────────────────────────────────────
    def _pct(value):
        return "–" if value != value else f"{value:+.2%}"

    _figures = inv.totals(shown)
    _dates = pd.to_datetime(positions["Quote Date"], errors="coerce").dropna()
    _prices = f"prices as of {_dates.max():%b %-d}" if len(_dates) else "no prices yet"
    if quote_note:
        _prices += f" · {quote_note}"

    def _coverage(share, what):
        return (
            "" if share != share or share > 0.995 else f" · {share:.0%} of value {what}"
        )

    _day = (
        kpi_tile(
            "1-day change",
            _figures["day_change"],
            f"{_pct(_figures['day_pct'])}{_coverage(_figures['day_coverage'], 'has a price')}",
        )
        if _figures["day_change"] == _figures["day_change"]
        else stat_tile(
            "1-day change", "–", "Prices come with the pipeline's next run", "amb"
        )
    )
    _total = (
        kpi_tile(
            "Total change",
            _figures["total_change"],
            _pct(_figures["total_pct"]),
        )
        if _figures["total_change"] == _figures["total_change"]
        else stat_tile("Total change", "–", "No cost reported", "amb")
    )
    _invested = (
        kpi_tile("Invested", _figures["invested"], "", "amb")
        if _figures["invested"] == _figures["invested"]
        else ""
    )
    mo.Html(f"""
    <div class="terminal">
      <div class="t-header">
        <div>
          <div class="t-title">⬡ Investments</div>
          <div class="t-subtitle">{html.escape(_prices)}</div>
        </div>
        <div>{reload}</div>
      </div>
      <div class="t-controls">
        <div>{account_pick}</div>
        <div>{sort_pick}</div>
      </div>
      {kpi_row("Portfolio", [kpi_tile("Value", _figures["value"], f"{len(shown)} holding{'' if len(shown) == 1 else 's'}", "amb"), _day, _total, _invested])}
    </div>""")
    return


@app.cell
def __(html, inv, mo, money, shown, sort_pick, table):
    # ── One row per security, as on the Stocks tab ──────────────────────────
    def _pct(value, signed=True):
        return (
            "–" if value != value else (f"{value:+.2%}" if signed else f"{value:.1%}")
        )

    def _change(value, text):
        if value != value:
            return ("–", "")
        return (text, "pos" if value >= 0 else "neg")

    _table = inv.by_symbol(shown).sort_values(
        sort_pick.value, ascending=False, na_position="last", kind="stable"
    )
    # Value and the changes first, so they are what fits on a phone
    _rows = [
        [
            (html.escape(r["Symbol"]) or "–", "tk"),
            (money(r["Value"]), ""),
            _change(r["Day Change"], money(r["Day Change"], signed=True)),
            _change(r["Day %"], _pct(r["Day %"])),
            _change(r["Total Change"], money(r["Total Change"], signed=True)),
            _change(r["Total %"], _pct(r["Total %"])),
            ("–" if r["Price"] != r["Price"] else f"${r['Price']:,.2f}", ""),
            (f"{r['Shares']:,.2f}".rstrip("0").rstrip("."), ""),
            ("–" if r["Avg Cost"] != r["Avg Cost"] else f"${r['Avg Cost']:,.2f}", ""),
            ("–" if r["Cost"] != r["Cost"] else money(r["Cost"]), ""),
            (_pct(r["Weight"], signed=False), ""),
            (html.escape(r["Description"]), ""),
        ]
        for r in _table.to_dict("records")
    ]
    _headers = [
        "Symbol",
        "Value",
        "1D $",
        "1D %",
        "Total $",
        "Total %",
        "Price",
        "Shares",
        "Avg cost",
        "Cost",
        "Weight",
        "Name",
    ]
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">{len(_rows)} securities</div>
      {table(_headers, _rows)}
    </div>""")
    return


@app.cell
def __(fold, html, live_holdings, mo, pf, shown, stat_tile, table):
    # ── How spread out the securities shown are, as shares ──────────────────
    _d = pf.diversification(shown, live_holdings)
    mo.stop(_d is None)
    _top = ", ".join(f"{html.escape(s)} {w:.0%}" for s, w in _d["top_holdings"])
    _tiles = [
        stat_tile(
            "Securities",
            str(_d["positions"]),
            "",
            "amb",
        ),
        stat_tile(
            "Largest holding",
            f"{_d['top_holdings'][0][1]:.0%}" if _d["top_holdings"] else "–",
            (
                f"{html.escape(_d['top_holdings'][0][0])}, of securities"
                if _d["top_holdings"]
                else "no single stocks"
            ),
            "amb",
        ),
        stat_tile(
            "In broad funds",
            f"{_d['broad_share']:.0%}",
            "of securities",
            "amb",
        ),
        stat_tile(
            "Largest sector",
            f"{_d['sector_shares'][0][1]:.0%}" if _d["sector_shares"] else "–",
            (
                f"{html.escape(_d['sector_shares'][0][0])}, of classified securities"
                if _d["sector_shares"]
                else "no sector data"
            ),
            "amb",
        ),
    ]
    _sectors = (
        fold(
            f"{len(_d['sector_shares'])} sectors",
            f"{_d['sector_coverage']:.0%} of securities classified",
            table(
                ["Sector", "Share of classified"],
                [
                    [(html.escape(n), "tk"), (f"{w:.1%}", "")]
                    for n, w in _d["sector_shares"]
                ],
            ),
        )
        if _d["sector_shares"]
        else ""
    )
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">Diversification</div>
      <div class="t-kpis t-kpis-3">{"".join(_tiles)}</div>
      <div class="t-note">Biggest single holdings: {_top or "none"}. Broad-market funds (listed tickers, target-date and total-market or S&amp;P 500 index funds) aren't counted as single holdings. Sectors are Yahoo's, from holdings_dump's Sector Mix (a fund is spread by its weightings); crypto, bond funds and unknown funds have none and are left out.</div>
      {_sectors}
    </div>""")
    return


@app.cell
def __(ALL_ACCOUNTS, account_pick, fold, html, inv, mo, money, positions, table):
    # ── Each account, when they're all shown ────────────────────────────────
    mo.stop(account_pick.value != ALL_ACCOUNTS)
    _accounts = inv.by_account(positions)

    def _change(value, text):
        if value != value:
            return ("–", "")
        return (text, "pos" if value >= 0 else "neg")

    _rows = [
        [
            (html.escape(r["Account"]), "tk"),
            (money(r["Value"]), ""),
            _change(r["Day Change"], money(r["Day Change"], signed=True)),
            _change(r["Day %"], f"{r['Day %']:+.2%}"),
            _change(r["Total Change"], money(r["Total Change"], signed=True)),
            _change(r["Total %"], f"{r['Total %']:+.2%}"),
        ]
        for r in _accounts.to_dict("records")
    ]
    mo.Html(f"""
    <div class="terminal">
      {fold(f"{len(_rows)} accounts", f"{money(_accounts['Value'].sum())} in total", table(["Account", "Value", "1D $", "1D %", "Total $", "Total %"], _rows))}
    </div>""")
    return


if __name__ == "__main__":
    app.run()
