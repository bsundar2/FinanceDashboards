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

    from src import personal_finance as pf
    from src import spending as sp
    from src.dashboard_nav import SPENDING, nav_html
    from src.finance_ui import (
        PALETTE,
        STYLE,
        fold,
        kpi_row,
        kpi_tile,
        legend,
        lines_svg,
        money,
        stacked_bars_svg,
        stat_tile,
        table,
    )
    from src.finance_widgets import PickList, YearSelect

    return (
        YearSelect,
        PALETTE,
        PickList,
        SPENDING,
        STYLE,
        fold,
        html,
        kpi_row,
        kpi_tile,
        legend,
        lines_svg,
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
def __(YearSelect, mo, pd, pf):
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
    _today = pd.Timestamp.today().normalize()
    sheet_year = mo.ui.anywidget(
        YearSelect(
            options=[
                str(y)
                for y in pf.budget_year_choices(pf.budget_spreadsheet_name(), _today)
            ],
            value=str(_today.year),
        )
    )
    return include_one_offs, query, reload, sheet_year


@app.cell
async def __(pd, pf, reload, sheet_year):
    # ── The chosen year's budget spreadsheet Expense Log tabs (re-run on Reload)
    if reload.value:  # Reload skips the shared cache
        pf.clear_sheet_cache()
    spreadsheet_name = pf.spreadsheet_for_year(
        pf.budget_spreadsheet_name(), int(sheet_year.value["value"])
    )
    today = pd.Timestamp.today().normalize()
    try:
        workbook = await pf.aload_budget_workbook(spreadsheet_name)
        load_error = None
    except Exception as e:  # shown on the page instead of a stack trace
        workbook, load_error = None, f"{type(e).__name__}: {e}"
    return load_error, spreadsheet_name, today, workbook


@app.cell
async def __(load_error, pf, reload, sp, spreadsheet_name, today):
    # ── Earlier years' logs, each from its own budget sheet ("Budget - 2025"):
    # last year by default, HISTORY_YEARS for more. Optional: a year whose
    # sheet can't be read is just left out ─────────────────────────────────
    reload.value
    past_years = {}
    if not load_error:
        _budget_year = pf.budget_year(spreadsheet_name, today)
        for _y in pf.history_years(_budget_year):
            _log = await pf.aload_year_expenses(spreadsheet_name, _budget_year, _y)
            if _log is not None and len(_log):
                past_years[_y] = sp.merged(_log)
    return (past_years,)


@app.cell
def __(
    html,
    load_error,
    mo,
    pf,
    reload,
    sheet_year,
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
        <div class="terminal"><div class="t-controls"><div><span class="t-control-label">Budget year</span>{sheet_year}</div><div>{reload}</div></div><div class="t-section">Could not load '{html.escape(spreadsheet_name)}'</div>
        <div class="t-note">{html.escape(load_error)}<br><br>Check that the spreadsheet is shared with the
        service account and that GSHEETS_AUTH_FILE points at its credentials.</div></div>"""
            ),
        )
    year = pf.budget_year(spreadsheet_name, today)
    expenses = sp.merged(pf.parse_expense_logs(workbook, year, today))
    mo.stop(
        expenses.empty,
        mo.Html(
            f'<div class="terminal"><div class="t-controls"><div><span class="t-control-label">Budget year</span>{sheet_year}</div><div>{reload}</div></div><div class="t-note">No expenses in the Expense Log yet.</div></div>'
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
def __(expenses, include_one_offs, one_off_picker, pd, pf, past_years):
    # ── What the sections below draw: every expense when the box is ticked,
    # otherwise without the ones marked as one-offs ──────────────────────────
    everyday, one_offs = pf.split_marked(expenses, one_off_picker.value["selected"])
    if include_one_offs.value:
        everyday = expenses
    # Repeating charges are looked for over the earlier years too
    history = pd.concat([*past_years.values(), everyday], ignore_index=True)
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
    sheet_year,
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
        <div style="display: flex; gap: 0.75rem; align-items: center; flex-wrap: wrap;"><span class="t-control-label">Budget year</span>{sheet_year}{reload}</div>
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
def __(PALETTE, everyday, legend, mo, money, sp, stacked_bars_svg):
    # ── 1. The weekly pace ──────────────────────────────────────────────────
    _weekly = sp.weekly_spend(everyday, weeks=26)
    _labels = [f"{d:%b} {d.day}" for d in _weekly["week"]]
    # The median week, not the average: one big week would drag an average up
    _typical = _weekly["total"].median()
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">1 · Spending by week (last {len(_weekly)} weeks, Monday starts)</div>
      {legend(["Spent", f"Typical week {money(_typical)}"], [PALETTE[0], "#8a93a6"])}
      <div class="t-chart">{stacked_bars_svg(_labels, {"Spent": list(_weekly["total"])}, PALETTE[:1], line=[_typical] * len(_labels), line_color="#8a93a6")}</div>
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
def __(pd, pf, workbook):
    # Each sub-category's group, from the Monthly Expenses tab; without it
    # everything is one "Other" group. Earlier years use this year's groups.
    try:
        budgets = pf.parse_category_budgets(workbook[pf.MONTHLY_EXPENSES_TAB])
    except Exception:
        budgets = pd.DataFrame(columns=["category", "group", "monthly_budget"])
    return (budgets,)


@app.cell
def __(budgets, everyday, mo, past_years, pd, pf):
    # What the trend chart can be narrowed to: all spending, a group or a
    # sub-category, from this year and the earlier ones
    mo.stop(not past_years)
    _all = pd.concat([everyday, *past_years.values()], ignore_index=True)
    _grouped = pf.with_groups(_all, budgets)
    _spend = _grouped.groupby("group")["my_share"].sum().sort_values(ascending=False)
    _options = {"All spending": "all"}
    _options.update({f"Group · {g}": f"g:{g}" for g in _spend.index})
    _options.update(
        {
            f"Sub-category · {c}": f"c:{c}"
            for c in _grouped.groupby("category")["my_share"]
            .sum()
            .sort_values(ascending=False)
            .index
        }
    )
    trend_scope = mo.ui.dropdown(options=_options, value="All spending")
    return (trend_scope,)


@app.cell
def __(mo):
    # How the table under the "Across the years" chart is cut
    across_level = mo.ui.dropdown(
        options={
            "Groups": "group",
            "Sub-categories": "category",
            "Groups with sub-categories": "tree",
        },
        value="Groups with sub-categories",
    )
    across_min = mo.ui.dropdown(
        options={
            "Any change": 0,
            "Over $25": 25,
            "Over $100": 100,
            "Over $250": 250,
        },
        value="Over $25",
    )
    return across_level, across_min


@app.cell
def __(
    PALETTE,
    across_level,
    across_min,
    budgets,
    everyday,
    fold,
    html,
    lines_svg,
    legend,
    mo,
    money,
    months_so_far,
    past_years,
    pf,
    sp,
    table,
    trend_scope,
    year,
):
    # ── 4. Across the years ─────────────────────────────────────────────────
    mo.stop(not past_years)
    _kind, _, _name = trend_scope.value.partition(":")

    def _scoped(frame):
        _g = pf.with_groups(frame, budgets)
        if _kind == "g":
            _g = _g[_g["group"] == _name]
        elif _kind == "c":
            _g = _g[_g["category"] == _name]
        return _g

    _frames = {y: _scoped(f) for y, f in past_years.items()}
    _frames[year] = _scoped(everyday)
    _monthly = sp.monthly_by_year(_frames, months_so_far, year)
    _years = list(_monthly.columns)
    _colors = PALETTE[: len(_years)]
    _labels = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]
    _chart = lines_svg(
        _labels,
        {str(y): list(_monthly[y]) for y in _years},
        _colors,
        dashed=tuple(str(y) for y in _years if y != year),
    )
    # The table: each year's total, and this year against the same months of the
    # year before, by group and/or sub-category
    _all = {
        **{y: pf.with_groups(f, budgets) for y, f in past_years.items()},
        year: pf.with_groups(everyday, budgets),
    }
    _cmp = sp.year_comparison(
        _all, year, months_so_far, by=across_level.value, min_change=across_min.value
    )
    _prior = max((y for y in _years if y < year), default=None)
    _ytd = f"{year} YTD" if months_so_far < 12 else str(year)

    def _change(value, pct):
        if value != value:  # NaN: nothing to compare
            return ("–", "")
        cls = "neg" if value > 0 else "pos" if value < 0 else ""  # spending up is bad
        sign = "+" if value > 0 else "−" if value < 0 else ""
        text = f"{sign}{money(abs(value))}"
        if pct == pct:
            text += f" ({sign}{abs(pct) * 100:.0f}%)"
        return (text, cls)

    _rows = []
    for _, r in _cmp.iterrows():
        _name = html.escape(str(r["label"]))
        if r["level"] == 1:
            _name = f'<span style="padding-left:1.2rem;font-weight:400">{_name}</span>'
        _row = [(_name, "tk" if r["level"] == 0 else "")]
        _row += [(money(r[y]), "") for y in _years]
        if _prior is not None:
            _row += [(money(r["prior_same"]), ""), _change(r["change"], r["pct"])]
        _rows.append(_row)
    _heads = ["Group" if across_level.value == "group" else "Name"]
    _heads += [_ytd if y == year else str(y) for y in _years]
    if _prior is not None:
        _heads += [f"{_prior} same months", "Change"]
    _leaf = 0 if across_level.value == "group" else 1
    _movers = _cmp[(_cmp["level"] == _leaf) | (across_level.value == "category")]
    _movers = _movers[_movers["change"].notna()]
    _headline = (
        f"biggest change: {_movers.iloc[0]['label']} {_change(_movers.iloc[0]['change'], _movers.iloc[0]['pct'])[0]}"
        if _prior is not None and len(_movers)
        else " · ".join(f"{y}: {money(sum(_all[y]['my_share']))}" for y in _years)
    )
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">4 · Across the years</div>
      <div class="t-controls"><div><span class="t-control-label">Show</span>{trend_scope}</div></div>
      {legend([str(y) for y in _years], _colors)}
      <div class="t-chart">{_chart}</div>
      <div class="t-controls"><div><span class="t-control-label">Table</span>{across_level}</div><div><span class="t-control-label">Show</span>{across_min}</div></div>
      {fold(f"{len(_rows)} rows", _headline, table(_heads, _rows))}
    </div>""")
    return


@app.cell
def __(budgets, expenses, mo, past_years, pd, pf, year):
    # ── 5. Browse the expenses: pick a year, filter by group and sub-category,
    # search, sort ─────────────────────────────────────────────────────────
    ALL = "All"
    ALL_YEARS = "All years"
    _frames = [expenses.assign(year=year)] + [
        f.assign(year=y) for y, f in past_years.items()
    ]
    all_expenses = pf.with_groups(pd.concat(_frames, ignore_index=True), budgets)
    year_pick = mo.ui.dropdown(
        options=[str(year)]
        + [str(y) for y in sorted(past_years, reverse=True)]
        + ([ALL_YEARS] if past_years else []),
        value=str(year),
    )
    return ALL, ALL_YEARS, all_expenses, year_pick


@app.cell
def __(ALL, ALL_YEARS, all_expenses, budgets, mo, pf, year_pick):
    grouped = (
        all_expenses
        if year_pick.value == ALL_YEARS
        else all_expenses[all_expenses["year"] == int(year_pick.value)]
    )
    _order = list(dict.fromkeys(budgets["group"])) + [pf.OTHER_GROUP]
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
    return group_pick, grouped, limit_pick, sort_pick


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
    year_pick,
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
      <div class="t-section">5 · Browse expenses</div>
      <div class="t-controls">
        <div><span class="t-control-label">Year</span>{year_pick}</div>
        <div><span class="t-control-label">Group</span>{group_pick}</div>
        <div><span class="t-control-label">Sub-category</span>{category_pick}</div>
        <div><span class="t-control-label">Sort</span>{sort_pick}</div>
        <div><span class="t-control-label">Show</span>{limit_pick}</div>
        <div style="flex: 1 1 18rem;"><span class="t-control-label">Search</span>{query}</div>
      </div>
      {_fold}
    </div>""")
    return


if __name__ == "__main__":
    app.run()
