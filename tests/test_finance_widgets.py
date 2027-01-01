from src.finance_widgets import BudgetEditor, PickList, ShareBar, YearSelect


def test_share_bar_defaults_to_nothing_selected():
    bar = ShareBar(names=["A", "B"], values=[1.0, 3.0], colors=["#000", "#fff"])

    assert bar.selected == ""
    assert bar.allow_none is False
    assert bar.chips == []


def test_share_bar_syncs_what_the_page_needs():
    synced = set(ShareBar().keys)

    assert {
        "names",
        "values",
        "colors",
        "chips",
        "selected",
        "allow_none",
        "height",
    } <= synced


def test_pick_list_starts_with_nothing_picked():
    picks = PickList(options=[["a", "First"], ["b", "Second"]], storage_key="x")

    assert picks.selected == []
    assert picks.storage_key == "x"


def test_pick_list_syncs_what_the_page_needs():
    assert {"options", "selected", "storage_key"} <= set(PickList().keys)


def test_budget_editor_starts_with_no_plan_until_the_page_draws():
    editor = BudgetEditor(
        rows=[["Food", "Groceries", 1, 2, 3, 4, 5, 6]], storage_key="p"
    )

    assert editor.values == {}
    assert editor.storage_key == "p"


def test_budget_editor_syncs_what_the_page_needs():
    assert {"rows", "storage_key", "values"} <= set(BudgetEditor().keys)


def test_every_widget_module_has_a_default_export():
    # anywidget refuses a module without `export default`, so the page fails to draw
    from src import finance_widgets

    for name in ("_ESM", "_PICK_ESM", "_PLAN_ESM", "_YEAR_ESM"):
        assert "export default { render };" in getattr(finance_widgets, name), name


def test_year_select_starts_on_the_default_year():
    years = YearSelect(options=["2027", "2026"], value="2027")

    assert years.value == "2027"
    assert years.storage_key == "findash.budget-year"
