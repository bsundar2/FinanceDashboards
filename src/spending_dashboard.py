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
    from src.finance_widgets import PickList

    return (
        PALETTE,
        PickList,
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
    include_one_offs = mo.ui.checkbox(
        label="Include one-offs in the charts", value=True
    )
    return include_one_offs, query, reload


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
    pf,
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
    months_so_far = today.month if year == today.year else 12
    return expenses, months_so_far, year


@app.cell
def __(PickList, expenses, mo, money, pf):
    # The biggest expenses to pick one-offs from, the same list and the same
    # browser storage key as the Yearly Overview's, so the picks made on either
    # page apply to both. Created apart from the cell that draws it, so ticking
    # the box doesn't reset the picks.
    _candidates = pf.one_off_candidates(expenses)
    one_off_picker = mo.ui.anywidget(
        PickList(
            options=[
                [
                    _row.key,
                    f"{_row.date:%Y-%m-%d} · {_row.description} · {_row.category} · {money(_row.my_share)}",
                ]
                for _row in _candidates.itertuples()
            ],
            storage_key="findash.one-offs",
        )
    )
    return (one_off_picker,)


@app.cell
def __(expenses, include_one_offs, one_off_picker, pd, pf, previous_expenses, sp):
    # ── What the sections below draw: every expense when the box is ticked,
    # otherwise without the ones marked as one-offs ──────────────────────────
    everyday, one_offs = pf.split_marked(expenses, one_off_picker.value["selected"])
    if include_one_offs.value:
        everyday = expenses
    # Repeating charges are looked for over last year too, when it can be read
    history = (
        everyday
        if previous_expenses is None
        else pd.concat([sp.merged(previous_expenses), everyday], ignore_index=True)
    )
    return everyday, history, one_offs


@app.cell
def __(
    everyday,
    html,
    include_one_offs,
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
    _spent = float(everyday["my_share"].sum())
    _shared = sp.shared_vs_solo(everyday)
    _top = sp.concentration(everyday, n=5)
    mo.Html(f"""
    <div class="terminal">
      <div class="t-header">
        <div>
          <div class="t-title">⬡ Spending</div>
          <div class="t-subtitle">{year} · your share · one-offs {'counted' if include_one_offs.value else 'left out'}</div>
        </div>
        <div>{reload}</div>
      </div>
      {kpi_row("Year to date", [
          kpi_tile("Spent", _spent, f"{len(everyday):,} expenses", "amb"),
          kpi_tile("Per month", _spent / months_so_far, f"over {months_so_far} month{'' if months_so_far == 1 else 's'}", "amb"),
          stat_tile("Shared with someone", f"{_shared['shared_pct']:.0f}%", f"{money(_shared['shared_total'])} of spending · {_shared['shared_count']:,} expenses"),
          stat_tile("Top 5 merchants", f"{_top['pct']:.0f}%", f"{money(_top['top_total'])} of spending"),
      ])}
    </div>""")
    return


@app.cell
def __(include_one_offs, mo, one_off_picker):
    mo.stop(not one_off_picker.value["options"])
    mo.Html(f"""
    <div class="t-controls">
      <div style="flex: 1; min-width: 0;">
        <div>{include_one_offs}</div>
        <span class="t-control-label">Mark specific expenses as one-offs, to leave them out of the page (picks are shared with the Yearly Overview)</span>
        <div style="{'opacity: 0.35; pointer-events: none;' if include_one_offs.value else ''}">{one_off_picker}</div>
      </div>
    </div>""")
    return


@app.cell
def __(PALETTE, everyday, mo, money, sp, stacked_bars_svg):
    # ── 1. The weekly pace ──────────────────────────────────────────────────
    _weekly = sp.weekly_spend(everyday, weeks=26)
    _labels = [f"{d:%b} {d.day}" for d in _weekly["week"]]
    # The median week, not the average: one big week would drag an average up
    _typical = _weekly["total"].median()
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">1 · Spending by week (last {len(_weekly)} weeks, Monday starts)</div>
      <div class="t-chart">{stacked_bars_svg(_labels, {"Spent": list(_weekly["total"])}, PALETTE[:1], line=[_typical] * len(_labels), line_color="#8a93a6")}</div>
      <div class="t-note">The grey line is the typical (median) week, {money(_typical)}. A scale that a few huge weeks would stretch is capped, and those bars show their full size.</div>
    </div>""")
    return


@app.cell
def __(everyday, fold, html, mo, money, sp, table):
    # ── 2. Merchants ────────────────────────────────────────────────────────
    _merchants = sp.merchant_totals(everyday, n=25)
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
def __(fold, html, include_one_offs, mo, money, one_offs, table):
    # ── The expenses marked as one-offs ─────────────────────────────────────
    mo.stop(one_offs.empty)
    _rows = [
        [
            (f"{r['date']:%b %-d, %Y}", ""),
            (html.escape(r["description"]), "tk"),
            (html.escape(r["category"]), ""),
            (money(r["my_share"]), "neg" if r["my_share"] > 0 else "pos"),
        ]
        for r in one_offs.sort_values("date").to_dict("records")
    ]
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">One-offs {"counted in" if include_one_offs.value else "left out of"} this page ({len(one_offs)})</div>
      {fold(f"{len(_rows)} expenses", f"{money(one_offs['my_share'].sum())} net", table(["Date", "Description", "Category", "Your share"], _rows))}
    </div>""")
    return


@app.cell
def __(expenses, mo, pd, pf, workbook):
    # ── 4. Browse the expenses: filter by group and sub-category, search, sort ─
    # Groups come from the Monthly Expenses tab; without it, only sub-categories
    try:
        _budgets = pf.parse_category_budgets(workbook[pf.MONTHLY_EXPENSES_TAB])
    except Exception:
        _budgets = pd.DataFrame(columns=["category", "group", "monthly_budget"])
    grouped = pf.with_groups(expenses, _budgets)
    ALL = "All"
    _order = list(dict.fromkeys(_budgets["group"])) + [pf.OTHER_GROUP]
    _present = set(grouped["group"])
    group_pick = mo.ui.dropdown(
        options=[ALL] + [g for g in _order if g in _present], value=ALL
    )
    sort_pick = mo.ui.dropdown(
        options=["Biggest first", "Newest first"], value="Biggest first"
    )
    limit_pick = mo.ui.dropdown(
        options={"Top 25": 25, "Top 100": 100, "Top 500": 500}, value="Top 25"
    )
    return ALL, group_pick, grouped, limit_pick, sort_pick


@app.cell
def __(ALL, group_pick, grouped, mo):
    # The sub-categories of the chosen group, biggest spend first. Made apart
    # from the results so changing the search doesn't reset it.
    _in_group = (
        grouped
        if group_pick.value == ALL
        else grouped[grouped["group"] == group_pick.value]
    )
    category_pick = mo.ui.dropdown(
        options=[ALL]
        + list(
            _in_group.groupby("category")["my_share"]
            .sum()
            .sort_values(ascending=False)
            .index
        ),
        value=ALL,
    )
    return (category_pick,)


@app.cell
def __(
    ALL,
    category_pick,
    fold,
    group_pick,
    grouped,
    html,
    limit_pick,
    mo,
    money,
    one_offs,
    query,
    sort_pick,
    sp,
    table,
):
    if category_pick.value != ALL:
        _categories = [category_pick.value]
    elif group_pick.value != ALL:
        _categories = list(
            grouped.loc[grouped["group"] == group_pick.value, "category"].unique()
        )
    else:
        _categories = None
    _shown, _count, _total = sp.browse(
        grouped,
        categories=_categories,
        query=query.value,
        newest_first=sort_pick.value == "Newest first",
        limit=limit_pick.value,
    )
    _marked = set(one_offs["key"])
    _rows = [
        [
            (f"{r['date']:%b %-d, %Y}", ""),
            (
                html.escape(r["description"])
                + (
                    ' <span class="t-kpi-sub">one-off</span>'
                    if r["key"] in _marked
                    else ""
                ),
                "tk",
            ),
            (html.escape(r["category"]), ""),
            (money(r["my_share"]), "neg" if r["my_share"] < 0 else ""),
        ]
        for r in _shown.to_dict("records")
    ]
    _filtered = bool(query.value.strip()) or _categories is not None
    _what = "matches" if _filtered else "expenses"
    _body = (
        table(["Date", "Description", "Category", "Your share"], _rows)
        if _rows
        else '<div class="t-note">No expense matches.</div>'
    )
    # Open, unlike the other folds: this is what you came here to read
    _fold = fold(
        f"{_count:,} {_what}"
        + (f", showing {len(_rows):,}" if _count > len(_rows) else ""),
        f"{money(_total)} in total",
        _body,
    ).replace("<details", "<details open", 1)
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">4 · Browse expenses</div>
      <div class="t-controls">
        <div><span class="t-control-label">Group</span>{group_pick}</div>
        <div><span class="t-control-label">Sub-category</span>{category_pick}</div>
        <div><span class="t-control-label">Sort</span>{sort_pick}</div>
        <div><span class="t-control-label">Show</span>{limit_pick}</div>
        <div style="flex: 1 1 18rem;"><span class="t-control-label">Search</span>{query}</div>
      </div>
      {_fold}
      <div class="t-note">Every expense in the Expense Log, including any marked as one-offs (tagged). Your share of shared bills, the two halves added up.</div>
    </div>""")
    return


if __name__ == "__main__":
    app.run()
