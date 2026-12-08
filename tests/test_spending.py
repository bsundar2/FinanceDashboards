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


class TestBiggestAndSearch:
    def setup_method(self):
        self.merged = sp.merged(
            _expenses(
                [
                    ("2026-01-05", "Laptop", 1200, "1", "self"),
                    ("2026-01-06", "Coffee", 4, "2", "self"),
                    ("2026-01-07", "Laptop return", -300, "3", "self"),
                ]
            )
        )

    def test_biggest_leaves_out_refunds(self):
        out = sp.biggest_expenses(self.merged, n=5)
        assert out["description"].tolist() == ["Laptop", "Coffee"]

    def test_search_matches_text_case_insensitively_newest_first(self):
        out = sp.search(self.merged, "LAPTOP")
        assert out["description"].tolist() == ["Laptop return", "Laptop"]

    def test_search_matches_category(self):
        assert len(sp.search(self.merged, "misc")) == 3

    def test_blank_search_finds_nothing(self):
        assert sp.search(self.merged, "  ").empty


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
