import marimo

__generated_with = "0.6.0"
app = marimo.App(width="full", html_head_file="heartbeat_head.html")


@app.cell
def __():
    import html

    import marimo as mo
    import pandas as pd

    from src import personal_finance as pf
    from src import spending as sp
    from src.dashboard_nav import SPENDING, nav_html
    from src.finance_ui import (
        PALETTE,
        STYLE,
        fold,
        kpi_row,
        kpi_tile,
        money,
        stacked_bars_svg,
        stat_tile,
        table,
    )

    return (
        PALETTE,
        SPENDING,
        STYLE,
        fold,
        html,
        kpi_row,
        kpi_tile,
        mo,
        money,
        nav_html,
        pd,
        pf,
        sp,
        stacked_bars_svg,
        stat_tile,
        table,
    )


@app.cell
def __(SPENDING, mo, nav_html):
    mo.Html(nav_html(SPENDING))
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
    # Full width, or the narrow default box cuts the placeholder off
    query = mo.ui.text(
        placeholder="Search description or category", debounce=300, full_width=True
    )
    return query, reload


@app.cell
def __(pd, pf, reload):
    # ── The budget spreadsheet's Expense Log tabs (re-run on Reload) ────────
    reload.value
    spreadsheet_name = pf.budget_spreadsheet_name()
    today = pd.Timestamp.today().normalize()
    try:
        workbook = pf.load_budget_workbook(spreadsheet_name)
        load_error = None
    except Exception as e:  # shown on the page instead of a stack trace
        workbook, load_error = None, f"{type(e).__name__}: {e}"
    return load_error, spreadsheet_name, today, workbook


@app.cell
def __(load_error, pf, reload, spreadsheet_name, today):
    # ── Last year's log, for repeating charges that started before January:
    # optional, the page just uses this year when the sheet can't be read ────
    reload.value
    previous_expenses = (
        None
        if load_error
        else pf.load_previous_year_expenses(
            spreadsheet_name, pf.budget_year(spreadsheet_name, today), today
        )
    )
    return (previous_expenses,)


@app.cell
def __(
    html,
    load_error,
    mo,
    pd,
    pf,
    previous_expenses,
    sp,
    spreadsheet_name,
    today,
    workbook,
):
    # ── Parse the logs once ─────────────────────────────────────────────────
    if load_error:
        mo.stop(
            True,
            mo.Html(
                f"""
        <div class="terminal"><div class="t-section">Could not load '{html.escape(spreadsheet_name)}'</div>
        <div class="t-note">{html.escape(load_error)}<br><br>Check that the spreadsheet is shared with the
        service account and that GSHEETS_AUTH_FILE points at its credentials.</div></div>"""
            ),
        )
    year = pf.budget_year(spreadsheet_name, today)
    expenses = sp.merged(pf.parse_expense_logs(workbook, year, today))
    mo.stop(
        expenses.empty,
        mo.Html(
            '<div class="terminal"><div class="t-note">No expenses in the Expense Log yet.</div></div>'
        ),
    )
    # Repeating charges are looked for over last year too, when it can be read
    history = (
        expenses
        if previous_expenses is None
        else pd.concat([sp.merged(previous_expenses), expenses], ignore_index=True)
    )
    months_so_far = today.month if year == today.year else 12
    return expenses, history, months_so_far, year


@app.cell
def __(
    expenses,
    html,
    kpi_row,
    kpi_tile,
    months_so_far,
    mo,
    money,
    reload,
    sp,
    stat_tile,
    year,
):
    # ── Header and headline figures ─────────────────────────────────────────
    _spent = float(expenses["my_share"].sum())
    _shared = sp.shared_vs_solo(expenses)
    _top = sp.concentration(expenses, n=5)
    mo.Html(f"""
    <div class="terminal">
      <div class="t-header">
        <div>
          <div class="t-title">⬡ Spending</div>
          <div class="t-subtitle">{year} · your share · every expense counted, one-offs included</div>
        </div>
        <div>{reload}</div>
      </div>
      {kpi_row("Year to date", [
          kpi_tile("Spent", _spent, f"{len(expenses):,} expenses", "amb"),
          kpi_tile("Per month", _spent / months_so_far, f"over {months_so_far} month{'' if months_so_far == 1 else 's'}", "amb"),
          stat_tile("Shared with someone", f"{_shared['shared_pct']:.0f}%", f"{money(_shared['shared_total'])} of spending · {_shared['shared_count']:,} expenses"),
          stat_tile("Top 5 merchants", f"{_top['pct']:.0f}%", f"{money(_top['top_total'])} of spending"),
      ])}
    </div>""")
    return


@app.cell
def __(PALETTE, expenses, mo, money, sp, stacked_bars_svg):
    # ── 1. The weekly pace ──────────────────────────────────────────────────
    _weekly = sp.weekly_spend(expenses, weeks=26)
    _labels = [f"{d:%b} {d.day}" for d in _weekly["week"]]
    _average = _weekly["total"].mean()
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">1 · Spending by week (last {len(_weekly)} weeks, Monday starts)</div>
      <div class="t-chart">{stacked_bars_svg(_labels, {"Spent": list(_weekly["total"])}, PALETTE[:1], line=[_average] * len(_labels), line_color="#8a93a6")}</div>
      <div class="t-note">The grey line is the weekly average, {money(_average)}.</div>
    </div>""")
    return


@app.cell
def __(expenses, fold, html, mo, money, sp, table):
    # ── 2. Merchants ────────────────────────────────────────────────────────
    _merchants = sp.merchant_totals(expenses, n=25)
    _rows = [
        [
            (html.escape(r["description"]), "tk"),
            (money(r["total"]), ""),
            (str(r["count"]), ""),
            (money(r["average"]), ""),
        ]
        for r in _merchants.to_dict("records")
    ]
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">2 · Top merchants</div>
      {fold(f"{len(_rows)} merchants", f"{money(_merchants['total'].sum())} in total", table(["Merchant", "Total", "Expenses", "Average"], _rows))}
    </div>""")
    return


@app.cell
def __(fold, history, html, mo, money, sp, table):
    # ── 3. Repeating charges ────────────────────────────────────────────────
    _recurring = sp.recurring_charges(history)
    _rows = [
        [
            (html.escape(r["description"]), "tk"),
            (money(r["monthly"]) + "/mo", "neg"),
            (money(r["amount"]), ""),
            (r["cadence"].title(), ""),
            (str(r["count"]), ""),
            (f"{r['last_seen']:%b %-d, %Y}", ""),
        ]
        for r in _recurring.to_dict("records")
    ]
    _body = (
        table(["Merchant", "Per month", "Charge", "Cadence", "Charges", "Last"], _rows)
        if _rows
        else '<div class="t-note">No repeating charges found yet.</div>'
    )
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">3 · Repeating charges and subscriptions</div>
      {fold(f"{len(_rows)} found", f"{money(_recurring['monthly'].sum())} a month, {money(_recurring['monthly'].sum() * 12)} a year", _body)}
      <div class="t-note">A merchant charging about the same amount every month, quarter or year (one price change allowed). Worth a look for anything you no longer use.</div>
    </div>""")
    return


@app.cell
def __(expenses, fold, html, mo, money, sp, table):
    # ── 4. The biggest purchases ────────────────────────────────────────────
    _biggest = sp.biggest_expenses(expenses, n=15)
    _rows = [
        [
            (f"{r['date']:%b %-d}", ""),
            (html.escape(r["description"]), "tk"),
            (html.escape(r["category"]), ""),
            (money(r["my_share"]), ""),
        ]
        for r in _biggest.to_dict("records")
    ]
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">4 · Biggest purchases</div>
      {fold(f"{len(_rows)} expenses", f"{money(_biggest['my_share'].sum())} in total", table(["Date", "Description", "Category", "Your share"], _rows))}
    </div>""")
    return


@app.cell
def __(expenses, fold, html, mo, money, query, sp, table):
    # ── 5. Search every expense ─────────────────────────────────────────────
    _found = sp.search(expenses, query.value)
    _rows = [
        [
            (f"{r['date']:%b %-d, %Y}", ""),
            (html.escape(r["description"]), "tk"),
            (html.escape(r["category"]), ""),
            (money(r["my_share"]), ""),
        ]
        for r in _found.to_dict("records")
    ]
    _result = (
        fold(
            f"{len(_rows)} matches",
            f"{money(_found['my_share'].sum())} in total",
            table(["Date", "Description", "Category", "Your share"], _rows),
        )
        if _rows
        else '<div class="t-note">'
        + ("No match." if query.value.strip() else "Type to look an expense up.")
        + "</div>"
    )
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">5 · Find an expense</div>
      <div class="t-controls"><div style="flex: 1 1 22rem;">{query}</div></div>
      {_result}
    </div>""")
    return


if __name__ == "__main__":
    app.run()
