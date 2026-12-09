import pandas as pd
import pytest

from src.external_services import google_sheets as gs


@pytest.fixture(autouse=True)
def _fresh_cache():
    gs.clear_cache()
    yield
    gs.clear_cache()


def _count_reads(monkeypatch):
    calls = []

    def fake(names, spreadsheet, optional=()):
        calls.append((tuple(names), spreadsheet))
        return {n: [[len(calls)]] for n in names}

    monkeypatch.setattr(gs, "_read_values_from_sheets", fake)
    return calls


def test_second_read_is_served_from_cache(monkeypatch):
    calls = _count_reads(monkeypatch)
    first = gs.read_values_from_sheets(["A"], "Budget - 2026")
    second = gs.read_values_from_sheets(["A"], "Budget - 2026")
    assert len(calls) == 1
    assert first is second


def test_different_tabs_or_spreadsheets_are_separate_entries(monkeypatch):
    calls = _count_reads(monkeypatch)
    gs.read_values_from_sheets(["A"], "Budget - 2026")
    gs.read_values_from_sheets(["B"], "Budget - 2026")
    gs.read_values_from_sheets(["A"], "Budget - 2025")
    assert len(calls) == 3


def test_clear_cache_forces_a_new_read(monkeypatch):
    calls = _count_reads(monkeypatch)
    gs.read_values_from_sheets(["A"], "S")
    gs.clear_cache()
    gs.read_values_from_sheets(["A"], "S")
    assert len(calls) == 2


def test_entries_expire(monkeypatch):
    calls = _count_reads(monkeypatch)
    now = [1000.0]
    monkeypatch.setattr(gs.time, "monotonic", lambda: now[0])
    gs.read_values_from_sheets(["A"], "S")
    now[0] += gs.CACHE_TTL_SECONDS + 1
    gs.read_values_from_sheets(["A"], "S")
    assert len(calls) == 2
    assert len(gs._cache) == 1


def test_failed_reads_are_not_cached(monkeypatch):
    attempts = []

    def flaky(names, spreadsheet, optional=()):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("quota")
        return {}

    monkeypatch.setattr(gs, "_read_values_from_sheets", flaky)
    with pytest.raises(RuntimeError):
        gs.read_values_from_sheets(["A"], "S")
    gs.read_values_from_sheets(["A"], "S")
    assert len(attempts) == 2


def test_dataframe_reads_return_independent_copies(monkeypatch):
    monkeypatch.setattr(gs, "_read_from_sheets", lambda *a: pd.DataFrame({"x": [1, 2]}))
    first = gs.read_from_sheets("tab", "S")
    first["x"] = 0
    assert gs.read_from_sheets("tab", "S")["x"].tolist() == [1, 2]
