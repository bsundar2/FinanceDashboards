import pandas as pd

from src import spending as sp


def _expenses(rows):
    """rows: (date, description, share, key, split_type); category fixed."""
    return pd.DataFrame(
        [
            {
                "date": pd.Timestamp(d),
                "description": desc,
                "category": "Misc",
                "my_share": share,
                "key": key,
                "split_type": split,
            }
            for d, desc, share, key, split in rows
        ]
    )


def _monthly(desc, amounts, start="2026-01-05", key="m"):
    dates = pd.date_range(start, periods=len(amounts), freq="MS") + pd.Timedelta(days=4)
    return [
        (d, desc, a, f"{key}{i}", "self")
        for i, (d, a) in enumerate(zip(dates, amounts))
    ]


class TestMerged:
    def test_halves_of_a_shared_bill_are_added_up(self):
        df = _expenses(
            [
                ("2026-01-05", "Rent", 800, "1", "partner"),
                ("2026-01-05", "Rent", 800, "1", "partner"),
                ("2026-01-06", "Coffee", 4, "2", "self"),
            ]
        )
        out = sp.merged(df)
        assert out["my_share"].tolist() == [1600, 4]
        assert out["shared"].tolist() == [True, False]

    def test_no_split_type_counts_as_solo(self):
        df = _expenses([("2026-01-05", "Coffee", 4, "1", "")])
        assert not sp.merged(df)["shared"].iloc[0]

    def test_empty(self):
        assert sp.merged(_expenses([])).empty


class TestWeeklySpend:
    def test_empty_weeks_are_zero(self):
        df = _expenses(
            [
                ("2026-01-05", "A", 10, "1", "self"),  # a Monday
                ("2026-01-21", "B", 5, "2", "self"),
            ]
        )
        out = sp.weekly_spend(df)
        assert out["week"].tolist() == list(
            pd.date_range("2026-01-05", "2026-01-19", freq="7D")
        )
        assert out["total"].tolist() == [10, 0, 5]
        assert out["count"].tolist() == [1, 0, 1]

    def test_only_the_last_weeks(self):
        df = _expenses(
            [(f"2026-01-{d:02d}", "A", 1, str(d), "self") for d in (5, 12, 19)]
        )
        assert len(sp.weekly_spend(df, weeks=2)) == 2


class TestMerchants:
    def test_spellings_group_and_rank(self):
        df = _expenses(
            [
                ("2026-01-05", "Costco", 100, "1", "self"),
                ("2026-01-09", "costco ", 50, "2", "self"),
                ("2026-01-10", "Vet", 120, "3", "self"),
            ]
        )
        out = sp.merchant_totals(df)
        assert out["description"].tolist() == ["Costco", "Vet"]
        assert out["total"].tolist() == [150, 120]
        assert out["count"].tolist() == [2, 1]
        assert out["average"].tolist() == [75, 120]

    def test_concentration(self):
        df = _expenses(
            [
                ("2026-01-05", "A", 60, "1", "self"),
                ("2026-01-06", "B", 30, "2", "self"),
                ("2026-01-07", "C", 10, "3", "self"),
                ("2026-01-08", "Refund", -50, "4", "self"),
            ]
        )
        out = sp.concentration(df, n=1)
        assert (out["top_total"], out["total"], out["pct"]) == (60, 100, 60.0)

    def test_concentration_of_nothing(self):
        assert sp.concentration(_expenses([]))["pct"] == 0.0


class TestSharedVsSolo:
    def test_split(self):
        merged = sp.merged(
            _expenses(
                [
                    ("2026-01-05", "Rent", 300, "1", "partner"),
                    ("2026-01-06", "Coffee", 100, "2", "self"),
                    ("2026-01-07", "Refund", -40, "3", "self"),
                ]
            )
        )
        out = sp.shared_vs_solo(merged)
        assert out["shared_total"] == 300
        assert out["solo_total"] == 100
        assert out["shared_pct"] == 75.0
        assert (out["shared_count"], out["solo_count"]) == (1, 1)


class TestBrowse:
    def setup_method(self):
        rows = [
            ("2026-01-05", "Laptop", 1200, "1", "self", "Tech"),
            ("2026-01-06", "Coffee", 4, "2", "self", "Dining"),
            ("2026-01-07", "Laptop return", -300, "3", "self", "Tech"),
            ("2026-01-08", "Lunch", 15, "4", "self", "Dining"),
            ("2026-01-09", "Phone case", 25, "5", "self", "Tech"),
        ]
        df = _expenses([r[:5] for r in rows])
        df["category"] = [r[5] for r in rows]
        self.merged = sp.merged(df)

    def _names(self, **kwargs):
        shown, _, _ = sp.browse(self.merged, **kwargs)
        return shown["description"].tolist()

    def test_biggest_first_with_refunds_last_by_default(self):
        assert self._names() == [
            "Laptop",
            "Phone case",
            "Lunch",
            "Coffee",
            "Laptop return",
        ]

    def test_newest_first(self):
        assert self._names(newest_first=True)[0] == "Phone case"

    def test_filters_by_category(self):
        assert self._names(categories=["Dining"]) == ["Lunch", "Coffee"]

    def test_several_categories(self):
        assert len(self._names(categories=["Dining", "Tech"])) == 5

    def test_a_category_nothing_is_in(self):
        assert self._names(categories=[]) == []

    def test_search_matches_description_and_category_ignoring_case(self):
        assert self._names(query="LAPTOP") == ["Laptop", "Laptop return"]
        assert len(self._names(query="dining")) == 2

    def test_search_and_category_together(self):
        assert self._names(categories=["Tech"], query="phone") == ["Phone case"]

    def test_limit_cuts_the_rows_but_not_the_count_or_total(self):
        shown, count, total = sp.browse(self.merged, categories=["Tech"], limit=1)
        assert shown["description"].tolist() == ["Laptop"]
        assert count == 3
        assert total == 1200 - 300 + 25

    def test_no_limit_gives_every_row(self):
        assert len(self._names(limit=None)) == 5

    def test_no_expenses(self):
        shown, count, total = sp.browse(sp.merged(_expenses([])))
        assert shown.empty and (count, total) == (0, 0.0)


class TestRecurring:
    def _found(self, rows):
        return sp.recurring_charges(sp.merged(_expenses(rows)))

    def test_monthly_subscription(self):
        out = self._found(_monthly("Netflix", [15.49] * 4))
        assert out["description"].tolist() == ["Netflix"]
        assert out["cadence"].tolist() == ["monthly"]
        assert out["monthly"].tolist() == [15.49]
        assert out["count"].tolist() == [4]

    def test_too_few_charges(self):
        assert self._found(_monthly("Netflix", [15.49] * 2)).empty

    def test_a_price_rise_shows_the_new_price(self):
        out = self._found(_monthly("Gym", [30, 30, 40, 40]))
        assert out["amount"].tolist() == [40]

    def test_varying_amounts_are_not_a_subscription(self):
        assert self._found(_monthly("Groceries", [80, 120, 45, 200])).empty

    def test_irregular_gaps_are_not_a_subscription(self):
        rows = [
            ("2026-01-01", "Shop", 20, "1", "self"),
            ("2026-01-03", "Shop", 20, "2", "self"),
            ("2026-03-20", "Shop", 20, "3", "self"),
            ("2026-03-22", "Shop", 20, "4", "self"),
        ]
        assert self._found(rows).empty

    def test_annual_needs_two_charges(self):
        rows = [
            ("2025-03-10", "Domain", 12, "1", "self"),
            ("2026-03-10", "Domain", 12, "2", "self"),
        ]
        out = self._found(rows)
        assert out["cadence"].tolist() == ["annual"]
        assert out["monthly"].tolist() == [1.0]

    def test_a_shared_bill_in_both_logs_is_one_charge(self):
        rows = []
        for i, d in enumerate(("2026-01-05", "2026-02-05", "2026-03-06")):
            rows += [(d, "Internet", 30, f"k{i}", "partner")] * 2
        out = self._found(rows)
        assert out["count"].tolist() == [3]
        assert out["amount"].tolist() == [60]

    def test_biggest_monthly_cost_first(self):
        out = self._found(
            _monthly("Small", [5] * 3, key="a") + _monthly("Big", [90] * 3, key="b")
        )
        assert out["description"].tolist() == ["Big", "Small"]

    def test_empty(self):
        assert sp.recurring_charges(sp.merged(_expenses([]))).empty


class TestYearly:
    def _frames(self):
        a = _expenses(
            [
                ("2025-01-10", "A", 10, "1", "self"),
                ("2025-01-20", "B", 5, "2", "self"),
                ("2025-03-02", "C", 7, "3", "self"),
            ]
        ).assign(group="Home")
        b = _expenses(
            [("2026-01-10", "A", 20, "4", "self"), ("2026-02-03", "D", 30, "5", "self")]
        ).assign(group="Fun")
        return {2025: a, 2026: b}

    def test_monthly_by_year_has_every_month_and_stops_the_current_year(self):
        out = sp.monthly_by_year(self._frames(), months_so_far=2, current_year=2026)
        assert list(out.index) == list(range(1, 13))
        assert (
            out.loc[1, 2025] == 15 and out.loc[2, 2025] == 0 and out.loc[3, 2025] == 7
        )
        assert out.loc[2, 2026] == 30
        assert pd.isna(out.loc[3, 2026])  # not happened yet, not zero
        assert out.loc[12, 2025] == 0  # a past year's empty month is zero

    def test_yearly_by_group_fills_zeros_and_sorts_by_total(self):
        out = sp.yearly_by_group(self._frames())
        assert list(out.index) == ["Fun", "Home"]  # 50 vs 22
        assert out.loc["Fun", 2025] == 0 and out.loc["Home", 2026] == 0
        assert out.loc["Home", 2025] == 22


class TestYearComparison:
    def _frames(self):
        def frame(rows):
            return _expenses(rows).assign(
                category=lambda d: d["description"], group="Home"
            )

        a = frame(
            [
                ("2025-01-10", "Rent", 100, "1", "self"),
                ("2025-02-10", "Gas", 10, "2", "self"),
                ("2025-06-10", "Gas", 50, "3", "self"),  # after the YTD months
            ]
        )
        b = frame(
            [
                ("2026-01-10", "Rent", 100, "4", "self"),
                ("2026-02-10", "Gas", 40, "5", "self"),
            ]
        )
        return {2025: a, 2026: b}

    def test_compares_the_same_months_of_the_year_before(self):
        out = sp.year_comparison(self._frames(), 2026, 2, by="category")
        gas = out[out["label"] == "Gas"].iloc[0]
        assert gas["prior_same"] == 10  # not the June charge
        assert gas["change"] == 30 and gas[2025] == 60
        assert gas["pct"] == 3.0
        assert list(out["label"]) == ["Gas", "Rent"]  # biggest change first

    def test_tree_puts_sub_categories_under_their_group(self):
        out = sp.year_comparison(self._frames(), 2026, 2, by="tree")
        assert list(out["label"]) == ["Home", "Gas", "Rent"]
        assert list(out["level"]) == [0, 1, 1]

    def test_min_change_drops_quiet_rows_but_keeps_a_group_with_a_mover(self):
        out = sp.year_comparison(self._frames(), 2026, 2, by="tree", min_change=20)
        assert list(out["label"]) == ["Home", "Gas"]

    def test_no_earlier_year_means_no_change(self):
        out = sp.year_comparison({2026: self._frames()[2026]}, 2026, 2, by="group")
        assert out["change"].isna().all() and out["pct"].isna().all()
