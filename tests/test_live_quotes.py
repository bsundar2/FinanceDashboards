import pandas as pd
import pytest

from src import live_quotes


def _tab(**extra):
    return pd.DataFrame(
        {
            "Symbol": ["AAA", "BBB", "CCC", "", "AAA"],
            "Price": [3.0, "#N/A", "", 1.0, 9.0],
            "Previous Close": [2.0, 1.0, 1.0, 1.0, 1.0],
            **extra,
        }
    )


def test_parse_keeps_symbols_with_a_numeric_price():
    quotes = live_quotes.parse_quotes(_tab(), today="2026-12-09")
    assert list(quotes.index) == ["AAA"]
    assert quotes.loc["AAA", "Price"] == 3.0
    assert quotes.loc["AAA", "Previous Close"] == 2.0
    assert quotes.loc["AAA", "Quote Date"] == "2026-12-09"


def test_parse_uses_a_quote_date_column_and_any_header_case():
    tab = _tab(**{"Quote Date": ["2026-12-08"] * 5}).rename(columns={"Price": "price"})
    assert live_quotes.parse_quotes(tab).loc["AAA", "Quote Date"] == "2026-12-08"


def test_missing_previous_close_is_nan():
    tab = _tab().drop(columns="Previous Close")
    assert pd.isna(live_quotes.parse_quotes(tab).loc["AAA", "Previous Close"])


@pytest.mark.parametrize(
    "tab", [pd.DataFrame(), pd.DataFrame({"Symbol": ["A"]}), _tab().iloc[1:3]]
)
def test_unusable_tab_raises(tab):
    with pytest.raises(RuntimeError):
        live_quotes.parse_quotes(tab)
