"""The static site: the dashboards run in the browser (Pyodide), reading the
sheets through the page's JavaScript instead of pygsheets. The browser itself
isn't available here, so the JavaScript is replaced by a fake with the same
interface (src/wasm/findash_worker.js)."""

import asyncio
import importlib.util
import json
import re
import subprocess
import sys
import textwrap
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from src import dashboard_nav, runtime
from src.external_services import google_sheets

ROOT = Path(__file__).resolve().parent.parent


def _load_build_script():
    spec = importlib.util.spec_from_file_location(
        "build_static", ROOT / "scripts" / "build_static.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeFindash:
    """What src/wasm/findash_worker.js offers Python."""

    def __init__(self, tabs=None, settings=None):
        self.tabs = tabs or {}
        self.settings = settings or {}
        self.calls = []

    def env(self, name):
        return self.settings.get(name)

    async def readValues(self, spreadsheet, tabs_json, optional_json):
        self.calls.append(("values", spreadsheet))
        wanted = json.loads(tabs_json) + json.loads(optional_json)
        return json.dumps({t: self.tabs[t] for t in wanted if t in self.tabs})

    async def readTable(self, spreadsheet, tab):
        self.calls.append(("table", spreadsheet, tab))
        return json.dumps(self.tabs.get(tab))


@pytest.fixture
def browser(monkeypatch):
    """Pretend to be in the browser, with a fake page behind findash."""
    fake = FakeFindash()
    monkeypatch.setattr(runtime, "IN_BROWSER", True)
    monkeypatch.setattr(runtime, "browser_api", lambda: fake)
    monkeypatch.setattr(google_sheets, "IN_BROWSER", True)
    monkeypatch.setattr(google_sheets, "browser_api", lambda: fake)
    monkeypatch.setattr(dashboard_nav, "IN_BROWSER", True)
    return fake


class TestEnv:
    def test_a_server_reads_the_environment(self, monkeypatch):
        monkeypatch.setenv("SOME_SETTING", "from the environment")
        assert runtime.env("SOME_SETTING") == "from the environment"
        assert runtime.env("UNSET_SETTING_XYZ", "fallback") == "fallback"

    def test_the_browser_reads_the_pages_settings(self, browser):
        browser.settings = {"BUDGET_SPREADSHEET_NAME": "Budget - 2027"}
        assert runtime.env("BUDGET_SPREADSHEET_NAME", "x") == "Budget - 2027"
        # the page has no such setting (undefined in JS, None here)
        assert runtime.env("HOLDINGS_SPREADSHEET_NAME", "RH_Sheets") == "RH_Sheets"


class TestNav:
    def test_server_links_are_the_mounted_paths(self, monkeypatch):
        monkeypatch.delenv("NET_WORTH_DASHBOARD_URL", raising=False)
        urls = {label: url for label, url, *_ in dashboard_nav.nav_links("overview")}
        assert urls["Net Worth"] == "/net-worth"

    def test_static_links_are_relative_so_a_sub_path_host_works(self, browser):
        urls = {label: url for label, url, *_ in dashboard_nav.nav_links("overview")}
        assert urls == {
            "Yearly Overview": "../overview/",
            "Net Worth": "../net-worth/",
            "Investments": "../investments/",
            "Spending": "../spending/",
        }

    def test_static_links_to_other_apps_come_from_the_pages_settings(self, browser):
        browser.settings = {"PNL_DASHBOARD_URL": "https://pnl.example.com"}
        urls = {label: url for label, url, *_ in dashboard_nav.nav_links("overview")}
        assert urls["Swing Trading"] == "https://pnl.example.com"


class TestSheetsInTheBrowser:
    def test_values_come_back_as_the_matrices_pygsheets_gave(self, browser):
        browser.tabs = {"Net Worth": [["a", 1], ["b"]]}
        got = asyncio.run(
            google_sheets.aread_values_from_sheets(["Net Worth"], "Budget - 2026")
        )
        assert got == {"Net Worth": [["a", 1], ["b"]]}
        assert browser.calls == [("values", "Budget - 2026")]

    def test_an_optional_tab_the_sheet_lacks_is_left_out(self, browser):
        browser.tabs = {"Net Worth": [["a"]]}
        got = asyncio.run(
            google_sheets.aread_values_from_sheets(
                ["Net Worth"], "Budget - 2026", ("Savings Log",)
            )
        )
        assert list(got) == ["Net Worth"]

    def test_a_table_is_headed_by_its_first_row_and_numerized(self, browser):
        browser.tabs = {
            "holdings_dump": [
                ["Symbol", "Shares", "Market Value"],
                ["AAA", "10", "1,500.50"],
                ["BBB", "2.5"],
            ]
        }
        df = asyncio.run(google_sheets.aread_from_sheets("holdings_dump", "RH_Sheets"))
        assert list(df.columns) == ["Symbol", "Shares", "Market Value"]
        assert df["Shares"].tolist() == [10, 2.5]
        # a short row is padded with blanks, like pygsheets
        assert df["Market Value"].tolist() == ["1,500.50", ""]

    def test_a_table_under_a_summary_is_found_by_its_header_label(self, browser):
        browser.tabs = {
            "dividends_ledger": [
                ["Summary", "Total"],
                [],
                ["Transaction ID", "Amount"],
                ["t1", 5],
                [],
                ["t2", "7"],
            ]
        }
        df = asyncio.run(
            google_sheets.aread_from_sheets(
                "dividends_ledger", "RH_Sheets", header_label="Transaction ID"
            )
        )
        assert df["Transaction ID"].tolist() == ["t1", "t2"]
        assert df["Amount"].tolist() == [5, 7]

    def test_a_tab_with_content_but_no_header_raises(self, browser):
        browser.tabs = {"dividends_ledger": [["x", "y"]]}
        with pytest.raises(ValueError, match="No 'Transaction ID' header"):
            asyncio.run(
                google_sheets.aread_from_sheets(
                    "dividends_ledger", "RH_Sheets", header_label="Transaction ID"
                )
            )

    def test_a_missing_tab_reads_as_empty(self, browser):
        df = asyncio.run(google_sheets.aread_from_sheets("holdings_dump", "RH_Sheets"))
        assert isinstance(df, pd.DataFrame) and df.empty


class TestOnAServer:
    def test_the_async_readers_use_the_sync_ones(self, monkeypatch):
        monkeypatch.setattr(
            google_sheets, "read_values_from_sheets", lambda *a: {"Tab": [[1]]}
        )
        monkeypatch.setattr(
            google_sheets, "read_from_sheets", lambda *a: pd.DataFrame({"a": [1]})
        )
        assert asyncio.run(google_sheets.aread_values_from_sheets(["Tab"], "S")) == {
            "Tab": [[1]]
        }
        assert asyncio.run(google_sheets.aread_from_sheets("Tab", "S"))[
            "a"
        ].tolist() == [1]


def _fake_export(page: Path, chunk: str = "x", bundle: str = "zip") -> None:
    (page / "assets").mkdir(parents=True)
    (page / "assets" / "index-1.js").write_text(chunk)
    (page / "public").mkdir()
    (page / "public" / "findash_src.zip").write_text(bundle)
    (page / "index.html").write_text(
        '<script src="./assets/index-1.js"></script><link href="./favicon.ico">'
    )


class TestSharedAssets:
    def test_identical_pages_share_one_copy_of_assets_and_public(self, tmp_path):
        build = _load_build_script()
        for slug in ("a", "b"):
            _fake_export(tmp_path / slug)
        build.share_assets(tmp_path, ["a", "b"])
        assert (tmp_path / "assets" / "index-1.js").read_text() == "x"
        assert (tmp_path / "public" / "findash_src.zip").read_text() == "zip"
        for slug in ("a", "b"):
            assert not (tmp_path / slug / "assets").exists()
            assert not (tmp_path / slug / "public").exists()
            html = (tmp_path / slug / "index.html").read_text()
            # only the assets move; the page's own files stay beside it
            assert '"../assets/index-1.js"' in html and '"./favicon.ico"' in html

    def test_a_page_whose_files_differ_keeps_its_own(self, tmp_path):
        build = _load_build_script()
        _fake_export(tmp_path / "a")
        _fake_export(tmp_path / "b", bundle="other")
        build.share_assets(tmp_path, ["a", "b"])
        # notebook_location() follows the assets, so they stay with public/
        assert (tmp_path / "b" / "assets").is_dir()
        assert (tmp_path / "b" / "public" / "findash_src.zip").read_text() == "other"
        assert '"./assets/' in (tmp_path / "b" / "index.html").read_text()
        assert not (tmp_path / "a" / "assets").exists()


class TestBuild:
    def test_the_bundled_modules_import_without_pygsheets(self, tmp_path):
        """The browser unpacks only these modules, and has no pygsheets (or
        anything else from requirements.txt but pandas and anywidget)."""
        build = _load_build_script()
        archive = tmp_path / "findash_src.zip"
        build.source_archive(archive)
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp_path / "unpacked")
        script = textwrap.dedent("""
            import sys
            sys.path.insert(0, ".")
            for blocked in ("pygsheets", "google", "itsdangerous", "starlette"):
                sys.modules[blocked] = None  # an import of it now fails
            from src import (dashboard_nav, finance_ui, finance_widgets,
                             investments, personal_finance)
            from src.runtime import _WORKER_SCRIPT
            assert _WORKER_SCRIPT.exists()
            print("imported")
            """)
        result = subprocess.run(
            [sys.executable, "-I", "-c", script],
            cwd=tmp_path / "unpacked",
            capture_output=True,
            text=True,
        )
        assert result.stdout.strip() == "imported", result.stderr

    def test_every_module_the_notebooks_need_is_bundled(self):
        build = _load_build_script()
        bundled = {Path(m).stem for m in build.MODULES}
        needed = set()
        for _, notebook in build.PAGES:
            text = (ROOT / "src" / notebook).read_text()
            needed |= set(re.findall(r"from src\.(\w+) import", text))
            needed |= set(re.findall(r"from src import (\w+)", text))
        assert needed and needed <= bundled, needed - bundled

    def test_the_head_carries_the_settings_and_not_the_servers_service_worker(self):
        build = _load_build_script()
        head = build.head_html({"clientId": "abc", "env": {"A": "</script>"}})
        assert '"clientId": "abc"' in head
        assert (
            "</script>" not in head.split("FINDASH_CONFIG", 1)[1].split(";</script>")[0]
        )
        assert "BroadcastChannel" in head
        assert "serviceWorker" not in head
        assert "money-flutter" in head  # the loading screen

    def test_the_notebooks_read_through_the_async_loaders(self):
        build = _load_build_script()
        for _, notebook in build.PAGES:
            text = (ROOT / "src" / notebook).read_text()
            assert "pf.load_" not in text, f"{notebook} blocks on a sync read"
