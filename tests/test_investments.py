import pandas as pd
import pytest

from src import investments as inv

COLUMNS = [
    "Institution",
    "Account Name",
    "Symbol",
    "Description",
    "Shares",
    "Market Value",
    "Cost Basis (raw)",
    "Purchase Price (raw)",
    "Currency",
    "As Of",
    "Price",
    "Previous Close",
    "Quote Date",
]


def _holdings(rows):
    """rows: (account, symbol, shares, value, purchase, price, previous)"""
    return pd.DataFrame(
        [
            [
                "Acme Brokerage",
                account,
                symbol,
                f"{symbol} Inc",
                shares,
                value,
                0.0,
                purchase,
                "USD",
                "2026-01-01",
                price,
                previous,
                "2026-01-02",
            ]
            for account, symbol, shares, value, purchase, price, previous in rows
        ],
        columns=COLUMNS,
    )


@pytest.fixture
def holdings():
    return _holdings(
        [
            ("Taxable", "AAA", 10, 1000.0, 80.0, 100.0, 98.0),
            ("Roth", "AAA", 5, 500.0, 90.0, 100.0, 98.0),
            ("Taxable", "BBB", 20, 400.0, 25.0, 20.0, 20.5),
            ("Taxable", "CCC", 4, 200.0, 0.0, None, None),
        ]
    )


class TestPositions:
    def test_cost_is_shares_times_purchase_price(self, holdings):
        table = inv.positions(holdings)

        assert list(table["Cost"][:3]) == [800.0, 450.0, 500.0]
        assert pd.isna(table["Cost"][3])  # no purchase price reported

    def test_day_change_is_shares_times_the_price_move(self, holdings):
        table = inv.positions(holdings)

        assert list(table["Day Change"][:3]) == [20.0, 10.0, -10.0]
        assert pd.isna(table["Day Change"][3])  # no quote

    def test_total_change_is_value_less_cost(self, holdings):
        table = inv.positions(holdings)

        assert list(table["Total Change"][:3]) == [200.0, 50.0, -100.0]
        assert pd.isna(table["Total Change"][3])

    def test_a_sheet_without_the_quote_columns_has_no_day_change(self, holdings):
        table = inv.positions(holdings.drop(columns=["Price", "Previous Close"]))

        assert table["Day Change"].isna().all()
        assert table["Total Change"].notna().any()

    def test_text_numbers_from_the_sheet_are_read(self):
        table = inv.positions(
            _holdings([("Taxable", "AAA", "10", "$1,000.50", "80", "100", "98")])
        )

        assert table.loc[0, "Value"] == 1000.5
        assert table.loc[0, "Day Change"] == 20.0

    def test_empty_holdings(self):
        assert inv.positions(pd.DataFrame()).empty


class TestTotals:
    def test_changes_cover_only_the_holdings_that_have_them(self, holdings):
        figures = inv.totals(inv.positions(holdings))

        assert figures["value"] == 2100.0
        assert figures["day_change"] == 20.0  # +20 +10 -10
        # against yesterday's value of the three quoted holdings (1900 - 20)
        assert figures["day_pct"] == pytest.approx(20.0 / 1880.0)
        assert figures["invested"] == 1750.0
        assert figures["total_change"] == 150.0
        assert figures["total_pct"] == pytest.approx(150.0 / 1750.0)
        assert figures["day_coverage"] == pytest.approx(1900.0 / 2100.0)
        assert figures["cost_coverage"] == pytest.approx(1900.0 / 2100.0)

    def test_no_quotes_or_costs_gives_no_changes_not_zeros(self):
        figures = inv.totals(
            inv.positions(_holdings([("Taxable", "CCC", 4, 200.0, 0.0, None, None)]))
        )

        assert figures["value"] == 200.0
        assert pd.isna(figures["day_change"]) and pd.isna(figures["total_change"])
        assert figures["day_coverage"] == 0


class TestBySymbol:
    def test_a_security_in_two_accounts_is_one_row(self, holdings):
        table = inv.by_symbol(inv.positions(holdings)).set_index("Symbol")

        aaa = table.loc["AAA"]
        assert aaa["Shares"] == 15
        assert aaa["Value"] == 1500.0
        assert aaa["Cost"] == 1250.0
        assert aaa["Avg Cost"] == pytest.approx(1250.0 / 15)
        assert aaa["Day Change"] == 30.0
        assert aaa["Day %"] == pytest.approx(100.0 / 98.0 - 1)
        assert aaa["Total Change"] == 250.0
        assert aaa["Total %"] == pytest.approx(0.2)

    def test_largest_first_with_weights_that_add_to_one(self, holdings):
        table = inv.by_symbol(inv.positions(holdings))

        assert list(table["Symbol"]) == ["AAA", "BBB", "CCC"]
        assert table["Weight"].sum() == pytest.approx(1.0)

    def test_a_missing_cost_in_one_account_means_no_cost_for_the_security(self):
        table = inv.by_symbol(
            inv.positions(
                _holdings(
                    [
                        ("Taxable", "AAA", 10, 1000.0, 80.0, 100.0, 98.0),
                        ("Roth", "AAA", 5, 500.0, 0.0, 100.0, 98.0),
                    ]
                )
            )
        )

        assert pd.isna(table.loc[0, "Cost"])
        assert pd.isna(table.loc[0, "Total Change"])
        assert table.loc[0, "Value"] == 1500.0

    def test_a_holding_without_a_symbol_is_grouped_by_its_description(self):
        table = inv.by_symbol(
            inv.positions(
                _holdings(
                    [
                        ("Taxable", "", 1, 100.0, 0.0, None, None),
                        ("Roth", "", 1, 50.0, 0.0, None, None),
                    ]
                )
            )
        )

        assert len(table) == 1 and table.loc[0, "Value"] == 150.0

    def test_empty(self):
        assert inv.by_symbol(pd.DataFrame(columns=inv.POSITION_COLUMNS)).empty


class TestByAccount:
    def test_each_account_with_its_own_totals(self, holdings):
        table = inv.by_account(inv.positions(holdings)).set_index("Account")

        taxable = table.loc["Acme Brokerage · Taxable"]
        assert taxable["Value"] == 1600.0
        assert taxable["Day Change"] == 10.0
        assert taxable["Total Change"] == 100.0
        assert list(table.index)[0] == "Acme Brokerage · Taxable"  # largest first
        assert table.loc["Acme Brokerage · Roth", "Total Change"] == 50.0


def test_apply_live_quotes_replaces_price_and_value_when_plausible():
    holdings = _holdings(
        [
            ("Main", "AAA", 10, 1000.0, 90.0, 100.0, 99.0),
            ("Main", "FUND1", 10, 1000.0, 90.0, 100.0, 99.0),  # wildly different
            ("Main", "NOQ", 10, 500.0, 40.0, 50.0, 49.0),  # no live quote
        ]
    )
    quotes = pd.DataFrame(
        {
            "Price": [105.0, 900.0],
            "Previous Close": [100.0, 890.0],
            "Quote Date": ["2026-12-09", "2026-12-09"],
        },
        index=["AAA", "FUND1"],
    )
    out = inv.apply_live_quotes(holdings, quotes)
    assert list(out["Live"]) == [True, False, False]
    aaa = out.iloc[0]
    assert aaa["Price"] == 105.0 and aaa["Previous Close"] == 100.0
    assert aaa["Market Value"] == pytest.approx(1050.0)
    assert out.iloc[1]["Price"] == 100.0  # the pipeline's stays
    assert out.iloc[1]["Market Value"] == 1000.0
    positions = inv.positions(out)
    assert positions.iloc[0]["Day Change"] == pytest.approx(50.0)


def test_apply_live_quotes_without_quotes_is_unchanged():
    holdings = _holdings([("Main", "AAA", 10, 1000.0, 90.0, 100.0, 99.0)])
    out = inv.apply_live_quotes(holdings, pd.DataFrame())
    assert not out["Live"].any()
    assert out["Price"].iloc[0] == 100.0


def test_quotes_from_holdings_uses_the_sheets_own_prices():
    holdings = pd.DataFrame(
        {
            "Symbol": ["AAA", "AAA", "BBB", "CCC", ""],
            "Price": [10.0, 10.0, "#N/A", "", 5.0],
            "Previous Close": [9.0, 9.0, 1.0, 1.0, 1.0],
            "Quote Date": ["2026-12-09"] * 5,
        }
    )
    quotes = inv.quotes_from_holdings(holdings)
    assert list(quotes.index) == ["AAA"]
    assert quotes.loc["AAA", "Price"] == 10.0
    assert quotes.loc["AAA", "Previous Close"] == 9.0


def test_quotes_from_holdings_without_price_columns_is_empty():
    quotes = inv.quotes_from_holdings(pd.DataFrame({"Symbol": ["AAA"]}))
    assert quotes.empty
