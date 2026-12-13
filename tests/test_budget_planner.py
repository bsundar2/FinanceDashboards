import pandas as pd
import pytest

from src import budget_planner as bp
from src import spending as sp

TODAY = pd.Timestamp("2026-12-09")


def _log(rows):
    """rows: (date, description, category, share, key)."""
    return pd.DataFrame(
        [
            {
                "date": pd.Timestamp(d),
                "description": desc,
                "category": cat,
                "my_share": share,
                "key": key,
                "split_type": "self",
            }
            for d, desc, cat, share, key in rows
        ],
        columns=[
            "date",
            "description",
            "category",
            "my_share",
            "key",
            "split_type",
        ],
    )


def _every_month(desc, category, amount, year=2026, months=range(1, 13), key="k"):
    return [
        (f"{year}-{m:02d}-05", desc, category, amount, f"{key}{year}{m}")
        for m in months
    ]


BUDGETS = pd.DataFrame(
    {
        "group": ["Food", "Food", "Home"],
        "category": ["Groceries", "Dining out", "Rent"],
        "monthly_budget": [500.0, 200.0, 2000.0],
    }
)
NO_RECURRING = bp.active_recurring(_log([]), TODAY)


def _rows(expenses, one_offs=None, past=None, recurring=None, **kwargs):
    return bp.plan_rows(
        expenses,
        one_offs if one_offs is not None else _log([]),
        past or {},
        BUDGETS,
        NO_RECURRING if recurring is None else recurring,
        2026,
        TODAY,
        **kwargs,
    ).set_index("category")


class TestPace:
    def test_only_complete_months_set_the_pace(self):
        # 11 months of 100 a month, then a part December: pace is 100 x 12
        expenses = _log(
            _every_month("Store", "Groceries", 100, months=range(1, 12))
            + [("2026-12-02", "Store", "Groceries", 900, "big")]
        )
        assert bp.pace(expenses, 2026, TODAY)["Groceries"] == pytest.approx(1200)

    def test_a_past_year_is_all_twelve_months(self):
        expenses = _log(_every_month("Store", "Groceries", 50, year=2025))
        assert bp.complete_months(2025, TODAY) == 12
        assert bp.pace(expenses, 2025, TODAY)["Groceries"] == pytest.approx(600)

    def test_no_complete_month_yet(self):
        january = pd.Timestamp("2027-01-15")
        expenses = _log([("2027-01-05", "Store", "Groceries", 80, "a")])
        assert bp.pace(expenses, 2027, january).empty


class TestSuggestions:
    def test_pace_plus_growth_rounded_to_the_step(self):
        expenses = _log(_every_month("Store", "Groceries", 100, months=range(1, 12)))
        rows = _rows(expenses, growth=0.05, step=10)
        assert rows.loc["Groceries", "pace"] == pytest.approx(1200)
        assert rows.loc["Groceries", "suggested"] == 1260

    def test_the_budget_now_is_yearly(self):
        rows = _rows(_log(_every_month("Store", "Groceries", 100)))
        assert rows.loc["Groceries", "current"] == 6000

    def test_one_offs_are_an_allowance_on_top_unless_left_out(self):
        expenses = _log(_every_month("Store", "Groceries", 100))
        one_offs = _log([("2026-06-01", "Feast", "Groceries", 600, "x")])
        with_it = _rows(expenses, one_offs, include_one_offs=True)
        without = _rows(expenses, one_offs, include_one_offs=False)
        assert with_it.loc["Groceries", "one_off"] == 600
        assert with_it.loc["Groceries", "suggested"] == 1800
        assert without.loc["Groceries", "suggested"] == 1200

    def test_repeating_charges_are_a_floor_the_pace_cannot_undercut(self):
        # Spending fell to nothing but a subscription is still running
        expenses = _log([("2026-01-05", "Gym", "Dining out", 10, "a")])
        recurring = pd.DataFrame(
            {"category": ["Dining out"], "yearly": [480.0]},
        )
        rows = _rows(expenses, recurring=recurring)
        assert rows.loc["Dining out", "fixed"] == 480
        assert rows.loc["Dining out", "suggested"] == 480

    def test_average_basis_blends_this_year_with_earlier_ones(self):
        this = _log(_every_month("Store", "Groceries", 100, months=range(1, 12)))
        past = {2025: _log(_every_month("Store", "Groceries", 50, year=2025))}
        rows = _rows(this, past=past, basis=bp.AVERAGE)
        # (1200 this year's pace + 600 last year) / 2
        assert rows.loc["Groceries", "suggested"] == 900
        assert rows.loc["Groceries", "last_year"] == 600

    def test_a_category_missing_from_the_budget_goes_under_other(self):
        expenses = _log(_every_month("Vet", "Pets", 40, months=range(1, 12)))
        rows = _rows(expenses)
        assert rows.loc["Pets", "group"] == "Other"
        assert rows.loc["Pets", "current"] == 0

    def test_rows_with_nothing_are_left_out_and_groups_keep_the_sheets_order(self):
        expenses = _log(
            _every_month("Landlord", "Rent", 2000, months=range(1, 12))
            + _every_month("Store", "Groceries", 100, months=range(1, 12))
        )
        out = bp.plan_rows(
            expenses,
            _log([]),
            {},
            BUDGETS.assign(monthly_budget=[500.0, 0.0, 2000.0]),
            NO_RECURRING,
            2026,
            TODAY,
        )
        # Dining out has no budget and no spending
        assert out["category"].tolist() == ["Groceries", "Rent"]
        assert out["group"].tolist() == ["Food", "Home"]

    def test_january_falls_back_on_last_years_total(self):
        january = pd.Timestamp("2027-01-15")
        past = {2026: _log(_every_month("Store", "Groceries", 100))}
        rows = bp.plan_rows(
            _log([("2027-01-05", "Store", "Groceries", 80, "a")]),
            _log([]),
            past,
            BUDGETS,
            NO_RECURRING,
            2027,
            january,
        ).set_index("category")
        assert rows.loc["Groceries", "suggested"] == 1200

    def test_an_unknown_basis_is_refused(self):
        with pytest.raises(ValueError):
            _rows(_log([]), basis="vibes")


class TestActiveRecurring:
    def _merged(self, rows):
        return sp.merged(_log(rows))

    def test_carries_the_category_and_a_yearly_cost(self):
        merged = self._merged(
            _every_month("Streamly", "Entertainment", 15, months=range(1, 12))
        )
        out = bp.active_recurring(merged, TODAY)
        assert out["category"].tolist() == ["Entertainment"]
        assert out["yearly"].tolist() == [180.0]

    def test_a_charge_that_stopped_is_not_a_floor(self):
        merged = self._merged(
            _every_month("Streamly", "Entertainment", 15, months=range(1, 6))
        )
        assert bp.active_recurring(merged, TODAY).empty


class TestPlan:
    def _two(self):
        return _rows(
            _log(_every_month("Store", "Groceries", 100, months=range(1, 12)))
        ).reset_index()

    def test_a_chosen_figure_beats_the_suggestion(self):
        rows = self._two()
        plan = bp.plan_values(rows, {"Groceries": 999, "Nope": 5})
        assert plan["Groceries"] == 999
        assert "Nope" not in plan

    def test_without_choices_the_suggestions_are_the_plan(self):
        rows = self._two()
        assert bp.plan_values(rows, None)["Groceries"] == rows["suggested"].iloc[0]

    def test_reconcile_savings_come_out_of_take_home_first(self):
        out = bp.reconcile(take_home=100_000, savings_rate=0.2, planned=70_000)
        assert out["savings"] == 20_000
        assert out["envelope"] == 80_000
        assert out["remaining"] == 10_000

    def test_reconcile_over_the_envelope_is_negative(self):
        assert bp.reconcile(100_000, 0.2, 90_000)["remaining"] == -10_000

    def test_default_take_home_prefers_the_budgeted_figure(self):
        assert bp.default_take_home({"take_home": (90_000.0, 95_000.0)}) == 95_000
        assert bp.default_take_home({"take_home": (90_000.0, 0.0)}) == 90_000
        assert bp.default_take_home({}) == 0

    def test_group_summary_adds_categories_up(self):
        rows = _rows(
            _log(
                _every_month("Store", "Groceries", 100, months=range(1, 12))
                + _every_month("Cafe", "Dining out", 50, months=range(1, 12))
            )
        ).reset_index()
        plan = bp.plan_values(rows, {"Groceries": 1000, "Dining out": 500})
        out = bp.group_summary(rows, plan)
        food = out.set_index("group").loc["Food"]
        assert food["plan"] == 1500
        assert food["change"] == 1500 - 1800
        # Rent has a budget but no spending: its group is still listed
        assert out["group"].tolist() == ["Food", "Home"]


class TestCsv:
    def test_round_trips_group_category_and_amount(self):
        rows = _rows(
            _log(_every_month("Store", "Groceries", 100, months=range(1, 12)))
        ).reset_index()
        plan = bp.plan_values(rows, {"Groceries": 1234.5})
        text = bp.plan_csv(rows, plan)
        assert text.splitlines()[:2] == [
            "group,category,yearly_budget",
            "Food,Groceries,1234.5",
        ]
        # Budgeted categories with no spending still get a line
        assert "Home,Rent,0" in text.splitlines()

    def test_whole_dollars_have_no_decimals(self):
        rows = _rows(
            _log(_every_month("Store", "Groceries", 100, months=range(1, 12)))
        ).reset_index()
        text = bp.plan_csv(rows, bp.plan_values(rows, {"Groceries": 1500.0}))
        assert "Food,Groceries,1500\n" in text
