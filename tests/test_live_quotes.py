import pandas as pd
import pytest

from src import live_quotes


def _frame():
    index = pd.to_datetime(["2026-12-07", "2026-12-08", "2026-12-09"])
    return pd.DataFrame({"AAA": [1.0, 2.0, 3.0], "BBB": [5.0, 6.0, None]}, index=index)


def test_last_two_takes_last_close_with_a_value():
    quotes = live_quotes._last_two(_frame(), ["AAA", "BBB"])
    assert quotes.loc["AAA", "Price"] == 3.0
    assert quotes.loc["AAA", "Previous Close"] == 2.0
    assert quotes.loc["BBB", "Price"] == 6.0
    assert quotes.loc["BBB", "Quote Date"] == "2026-12-08"


def test_get_quotes_caches_and_clears(monkeypatch):
    live_quotes.clear_cache()
    calls = []

    def fake(symbols):
        calls.append(symbols)
        return pd.concat({"Close": _frame()}, axis=1)

    monkeypatch.setattr(live_quotes, "_download", fake)
    live_quotes.get_quotes(["AAA", "BBB", " "])
    live_quotes.get_quotes(["BBB", "AAA"])
    assert calls == [["AAA", "BBB"]]
    live_quotes.clear_cache()
    live_quotes.get_quotes(["AAA", "BBB"])
    assert len(calls) == 2


def test_failed_lookup_raises_and_is_not_cached(monkeypatch):
    live_quotes.clear_cache()
    monkeypatch.setattr(live_quotes, "_download", lambda s: pd.DataFrame())
    with pytest.raises(RuntimeError):
        live_quotes.get_quotes(["AAA"])
    assert not live_quotes._cache
