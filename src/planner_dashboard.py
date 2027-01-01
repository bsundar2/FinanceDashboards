import marimo

__generated_with = "0.6.0"
app = marimo.App(width="full", html_head_file="heartbeat_head.html")


@app.cell
def __():
    import html

    import marimo as mo
    import pandas as pd

    from src import budget_planner as bp
    from src import personal_finance as pf
    from src import spending as sp
    from src.dashboard_nav import PLANNER, nav_html
    from src.finance_ui import (
        PALETTE,
        STYLE,
        fold,
        kpi_row,
        kpi_tile,
        legend,
        money,
        stacked_bars_svg,
        stat_tile,
        table,
    )
    from src.finance_widgets import BudgetEditor, PickList, YearSelect

    return (
        YearSelect,
        BudgetEditor,
        PALETTE,
        PLANNER,
        PickList,
        STYLE,
        bp,
        fold,
        html,
        kpi_row,
        kpi_tile,
        legend,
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
def __(PLANNER, mo, nav_html):
    mo.Html(nav_html(PLANNER))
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
    return reload, sheet_year


@app.cell
def __(pd, pf, reload, sheet_year):
    # ── The chosen year's budget spreadsheet (re-run on Reload) ─────────────
    if reload.value:  # Reload skips the shared cache
        pf.clear_sheet_cache()
    spreadsheet_name = pf.spreadsheet_for_year(
        pf.budget_spreadsheet_name(), int(sheet_year.value["value"])
    )
    today = pd.Timestamp.today().normalize()
    try:
        workbook = pf.load_budget_workbook(spreadsheet_name)
        load_error = None
    except Exception as e:  # shown on the page instead of a stack trace
        workbook, load_error = None, f"{type(e).__name__}: {e}"
    return load_error, spreadsheet_name, today, workbook


@app.cell
def __(load_error, pf, reload, sp, spreadsheet_name, today):
    # ── Earlier years' logs, each from its own budget sheet ("Budget - 2025"):
    # last year by default, HISTORY_YEARS for more. Optional: a year whose
    # sheet can't be read is just left out ─────────────────────────────────
    reload.value
    past_years = {}
    if not load_error:
        _budget_year = pf.budget_year(spreadsheet_name, today)
        for _y in pf.history_years(_budget_year):
            _log = pf.load_year_expenses(spreadsheet_name, _budget_year, _y)
            if _log is not None and len(_log):
                past_years[_y] = _log
    return (past_years,)


@app.cell
def __(
    bp,
    html,
    load_error,
    mo,
    pd,
    pf,
    reload,
    sheet_year,
    spreadsheet_name,
    today,
    workbook,
):
    # ── Parse the sheet once ────────────────────────────────────────────────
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
    plan_year = year + 1
    expenses = pf.parse_expense_logs(workbook, year, today)
    mo.stop(
        expenses.empty,
        mo.Html(
            f'<div class="terminal"><div class="t-controls"><div><span class="t-control-label">Budget year</span>{sheet_year}</div><div>{reload}</div></div><div class="t-note">No expenses in the Expense Log yet.</div></div>'
        ),
    )
    try:
        budgets = pf.parse_category_budgets(workbook[pf.MONTHLY_EXPENSES_TAB])
    except Exception:
        budgets = pd.DataFrame(columns=["group", "category", "monthly_budget"])
    budget_items = pf.parse_budget_items(workbook[pf.BUDGET_TAB])
    try:
        _months = pf.months_of(year, today)
        _net_worth = pf.parse_net_worth(workbook[pf.NET_WORTH_TAB], _months)
        saved = float(_net_worth[pf.CONTRIBUTIONS].sum())
    except Exception:  # the savings rate then falls back to the Budget tab's
        saved = 0.0
    default_take_home = bp.default_take_home(budget_items)
    default_rate = pf.savings_rates(budget_items, saved).get("take_home", 0.0)
    return (
        budget_items,
        budgets,
        default_rate,
        default_take_home,
        expenses,
        plan_year,
        saved,
        year,
    )


@app.cell
def __(bp, default_rate, default_take_home, mo):
    # ── The page's controls (created apart from what they drive, so moving one
    # doesn't reset the others) ─────────────────────────────────────────────
    growth = mo.ui.slider(start=0, stop=15, step=0.5, value=3, show_value=True)
    basis = mo.ui.dropdown(
        options={v: k for k, v in bp.BASES.items()}, value=bp.BASES[bp.PACE]
    )
    include_one_offs = mo.ui.checkbox(
        label="Leave room for the one-offs picked below", value=True
    )
    savings_rate = mo.ui.slider(
        start=0,
        stop=60,
        step=1,
        value=min(60, max(0, round(default_rate * 100))),
        show_value=True,
    )
    take_home = mo.ui.number(
        start=0, step=1000, value=round(default_take_home), full_width=False
    )
    return basis, growth, include_one_offs, savings_rate, take_home


@app.cell
def __(PickList, expenses, mo, money, pf):
    # The biggest expenses to pick one-offs from: the same list and browser
    # storage key as the Yearly Overview's and the Spending page's, so a pick
    # made on any page applies to all three.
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
def __(
    basis,
    bp,
    budgets,
    expenses,
    growth,
    include_one_offs,
    one_off_picker,
    past_years,
    pd,
    pf,
    sp,
    today,
    year,
):
    # ── The figures behind each sub-category's suggestion ───────────────────
    everyday, one_offs = pf.split_marked(expenses, one_off_picker.value["selected"])
    # Repeating charges are looked for across the earlier years too, one-offs
    # included (they are charges like any other), so a yearly one is found
    _history = pd.concat([*past_years.values(), expenses], ignore_index=True)
    recurring = bp.active_recurring(sp.merged(_history), today)
    rows = bp.plan_rows(
        everyday,
        one_offs,
        past_years,
        budgets,
        recurring,
        year,
        today,
        growth=growth.value / 100,
        basis=basis.value,
        include_one_offs=include_one_offs.value,
    )
    return everyday, one_offs, recurring, rows


@app.cell
def __(BudgetEditor, mo, plan_year, rows):
    # The editor is drawn anew whenever the suggestions change; what was typed
    # over them is kept in the browser and merged back in
    editor = mo.ui.anywidget(
        BudgetEditor(
            rows=[
                [
                    r.group,
                    r.category,
                    float(r.current),
                    float(r.pace),
                    float(r.last_year),
                    float(r.fixed),
                    float(r.one_off),
                    float(r.suggested),
                ]
                for r in rows.itertuples()
            ],
            storage_key=f"findash.plan-{plan_year}",
        )
    )
    return (editor,)


@app.cell
def __(bp, editor, rows):
    plan = bp.plan_values(rows, editor.value.get("values"))
    return (plan,)


@app.cell
def __(
    bp,
    html,
    kpi_row,
    kpi_tile,
    mo,
    money,
    plan,
    plan_year,
    reload,
    savings_rate,
    sheet_year,
    stat_tile,
    take_home,
    today,
    year,
):
    # ── Header and the income side of the plan ──────────────────────────────
    _money = bp.reconcile(
        float(take_home.value or 0), savings_rate.value / 100, float(plan.sum())
    )
    _left = _money["remaining"]
    _tiles = [
        kpi_tile(
            "Take-home pay", _money["take_home"], f"planned for {plan_year}", "amb"
        ),
        kpi_tile(
            "Savings",
            _money["savings"],
            f"{savings_rate.value:.0f}% of take-home",
            "amb",
        ),
        kpi_tile(
            "Planned spending",
            _money["planned"],
            f"of {money(_money['envelope'])} to spend (take-home less savings)",
            "amb",
        ),
        kpi_tile(
            "Left over" if _left >= 0 else "Over the envelope",
            _left,
            "unallocated" if _left >= 0 else "cut something or save less",
            "pos" if _left >= 0 else "neg",
        ),
    ]
    mo.Html(f"""
    <div class="terminal">
      <div class="t-header">
        <div>
          <div class="t-title">⬡ Budget Planner</div>
          <div class="t-subtitle">{plan_year} · set from {year}'s spending ({max(bp.complete_months(year, today), 0)} complete months) · your share</div>
        </div>
        <div style="display: flex; gap: 0.75rem; align-items: center; flex-wrap: wrap;"><span class="t-control-label">Budget year</span>{sheet_year}{reload}</div>
      </div>
      {kpi_row(f"{plan_year} at a glance", _tiles)}
    </div>""")
    return


@app.cell
def __(
    basis,
    growth,
    include_one_offs,
    mo,
    plan_year,
    savings_rate,
    take_home,
):
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">1 · Income and savings</div>
      <div class="t-controls">
        <div><span class="t-control-label">{plan_year} take-home pay (a year)</span>{take_home}</div>
        <div style="min-width: 14rem;"><span class="t-control-label">Save, % of take-home</span>{savings_rate}</div>
      </div>
      <div class="t-section">2 · How spending is suggested</div>
      <div class="t-controls">
        <div><span class="t-control-label">Based on</span>{basis}</div>
        <div style="min-width: 14rem;"><span class="t-control-label">Prices rise by, % a year</span>{growth}</div>
        <div>{include_one_offs}</div>
      </div>
    </div>""")
    return


@app.cell
def __(include_one_offs, mo, one_off_picker):
    mo.stop(not one_off_picker.value["options"])
    mo.Html(f"""
    <div class="terminal">
      <div class="t-controls">
        <div style="flex: 1; min-width: 0;">
          <span class="t-control-label">One-offs: expenses that won't repeat, left out of each category's pace (picks are shared with the other pages)</span>
          <div>{one_off_picker}</div>
          <span class="t-control-label" style="margin-top: 0.5rem;">{'Their cost is added to each category as a yearly allowance' if include_one_offs.value else 'They get no allowance in the plan'}</span>
        </div>
      </div>
    </div>""")
    return


@app.cell
def __(editor, mo, plan_year):
    # ── 3. The plan, one row per sub-category ───────────────────────────────
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">3 · The {plan_year} budget, a year per sub-category</div>
      <div class="t-note">Type over a suggestion to set your own figure (it is kept in this browser).
      Pace is this year's spending at its pace, without the one-offs; Fixed is its repeating charges still running.</div>
      <div style="padding: 0 1.8rem 1rem;">{editor}</div>
    </div>""")
    return


@app.cell
def __(
    PALETTE,
    bp,
    legend,
    mo,
    money,
    plan,
    plan_year,
    rows,
    stacked_bars_svg,
    table,
    fold,
    html,
    year,
):
    # ── 4. By group: this year against the plan ─────────────────────────────
    _summary = bp.group_summary(rows, plan)
    _series = {
        f"{year} at its pace": list(_summary["pace"]),
        f"{plan_year} plan": list(_summary["plan"]),
    }
    _table_rows = [
        [
            (html.escape(r["group"]), "tk"),
            (money(r["current"]), ""),
            (money(r["pace"]), ""),
            (money(r["plan"]), ""),
            (money(r["change"], signed=True), "neg" if r["change"] > 0 else "pos"),
        ]
        for r in _summary.to_dict("records")
    ]
    # Two bars per group side by side: stacked_bars_svg stacks series, so each
    # group is two adjacent labels, the group's name under the first only
    _labels, _pace, _plan = [], [], []
    for _r in _summary.to_dict("records"):
        _labels += [_r["group"], ""]
        _pace += [_r["pace"], 0.0]
        _plan += [0.0, _r["plan"]]
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">4 · By group: {year}'s pace against the {plan_year} plan</div>
      {legend(list(_series), PALETTE[:2])}
      <div class="t-chart">{stacked_bars_svg(_labels, dict(zip(_series, [_pace, _plan])), PALETTE[:2])}</div>
      {fold(f"{len(_table_rows)} groups", f"{money(_summary['plan'].sum())} planned, {money(_summary['plan'].sum() - _summary['pace'].sum(), signed=True)} against the pace",
            table(["Group", f"{year} budget", f"{year} pace", f"{plan_year} plan", "Change"], _table_rows))}
    </div>""")
    return


@app.cell
def __(fold, html, mo, money, recurring, table):
    # ── 5. What is already committed ────────────────────────────────────────
    _rows = [
        [
            (html.escape(r["description"]), "tk"),
            (html.escape(r["category"]), ""),
            (r["cadence"].title(), ""),
            (money(r["amount"]), ""),
            (money(r["yearly"]) + "/yr", "neg"),
        ]
        for r in recurring.to_dict("records")
    ]
    _body = (
        table(["Merchant", "Category", "Cadence", "Charge", "A year"], _rows)
        if _rows
        else '<div class="t-note">No repeating charges found.</div>'
    )
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">5 · Already committed: repeating charges still running</div>
      <div class="t-note">Each category's suggestion is never below its repeating charges, so a subscription can't be budgeted away by a quiet spell.</div>
      {fold(f"{len(_rows)} charges", f"{money(recurring['yearly'].sum())} a year", _body)}
    </div>""")
    return


@app.cell
def __(bp, mo, plan, plan_year, rows):
    # ── 6. Export, the file the budget template is built from ───────────────
    _csv = bp.plan_csv(rows, plan)
    _download = mo.download(
        data=_csv.encode("utf-8"),
        filename=f"Budget plan {plan_year}.csv",
        mimetype="text/csv",
        label=f"Download the {plan_year} plan (CSV)",
    )
    mo.Html(f"""
    <div class="terminal">
      <div class="t-section">6 · Build the {plan_year} budget sheet</div>
      <div class="t-note">Download the plan, then build the workbook to import into Google Sheets:<br>
      <code>python -m src.budget_template --budgets "Budget plan {plan_year}.csv" --year {plan_year} --out "Budget - {plan_year}.xlsx"</code></div>
      <div class="t-controls"><div>{_download}</div></div>
    </div>""")
    return


if __name__ == "__main__":
    app.run()
