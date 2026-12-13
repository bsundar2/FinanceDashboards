"""Build the static site: the three dashboards as marimo WASM exports, which run
in the visitor's browser (Pyodide) and read their Google Sheets with the
visitor's own Google sign-in (src/wasm/findash.js). There is no server and no
service account, so it can be hosted anywhere that serves files (GitHub Pages,
Cloudflare Pages, Render's static sites).

    python scripts/build_static.py --out dist --client-id <OAuth client id>

Output: <out>/overview/, <out>/net-worth/, <out>/investments/, <out>/spending/ (one export
each, linking to one another with relative URLs) and <out>/index.html, which
forwards to the overview.

Settings baked into the pages (all optional; a visitor can also set the client
ID and spreadsheet names on the sign-in screen, which keeps them in their own
browser):
  --client-id / GOOGLE_CLIENT_ID    the Google OAuth client ID (not a secret)
  the environment variables the server reads (BUDGET_SPREADSHEET_NAME,
  HOLDINGS_SPREADSHEET_NAME, PNL_DASHBOARD_URL, SPENDING_DASHBOARD_URL,
  DEMO_MODE, ...), if set when building. Anything baked in is public, so leave
  out a spreadsheet name that identifies the household.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"

# (folder, notebook): the folder names are what src/dashboard_nav.py links to
PAGES = [
    ("overview", "finance_dashboard.py"),
    ("net-worth", "net_worth_dashboard.py"),
    ("investments", "investments_dashboard.py"),
    ("spending", "spending_dashboard.py"),
]

# The settings the pages read through src/runtime.py's env()
ENV_NAMES = [
    "BUDGET_SPREADSHEET_NAME",
    "HOLDINGS_SPREADSHEET_NAME",
    "FINANCE_DASHBOARD_URL",
    "NET_WORTH_DASHBOARD_URL",
    "INVESTMENTS_DASHBOARD_URL",
    "HISTORY_YEARS",
    "JOINT_INTEREST_ACCOUNTS",
    "PNL_DASHBOARD_URL",
    "SPENDING_DASHBOARD_URL",
    "DEMO_MODE",
]

# What the notebooks import, and nothing else (no pygsheets, server or
# spreadsheet-building code): this is what the browser downloads and unpacks
MODULES = [
    "personal_finance.py",
    "finance_ui.py",
    "finance_widgets.py",
    "dashboard_nav.py",
    "investments.py",
    "spending.py",
    "runtime.py",
    "constants/gsheets.py",
    "external_services/google_sheets.py",
    "wasm/findash_worker.js",
]

HEAD_NAME = "wasm_head.html"


def source_archive(path: Path) -> None:
    """The notebooks' own modules as a zip the page unpacks (see the first cell
    of each notebook), since a WASM export carries only the notebook file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for module in MODULES:
            archive.write(SRC / module, f"src/{module}")


def head_html(config: dict) -> str:
    """The <head> the exported pages get: settings, the Google sign-in and
    Sheets code, and the dark loading screen the server pages have."""
    shared = (SRC / "heartbeat_head.html").read_text()
    # Everything from the loading-screen <style> on; what comes before it is
    # the service worker and heartbeat, which need the server
    start = shared.index("<style>")
    assert "money-flutter" in shared[start:], "heartbeat_head.html changed shape"
    config_json = json.dumps(config).replace("</", "<\\/")
    return (
        '<meta name="theme-color" content="#0a0c0f">\n'
        f"<script>window.FINDASH_CONFIG = {config_json};</script>\n"
        f"<script>\n{(SRC / 'wasm' / 'findash.js').read_text()}\n</script>\n"
        + shared[start:]
    )


def export_page(slug: str, notebook: str, out: Path, work: Path) -> None:
    # marimo resolves html_head_file next to the notebook, so export a copy
    # that points at the static head instead of the server's
    text = (SRC / notebook).read_text()
    text, count = re.subn(
        r'html_head_file="[^"]*"', f'html_head_file="{HEAD_NAME}"', text
    )
    assert count == 1, f"{notebook}: no html_head_file to swap"
    page_dir = work / slug
    page_dir.mkdir(parents=True)
    (page_dir / notebook).write_text(text)
    (page_dir / HEAD_NAME).write_text(work.joinpath(HEAD_NAME).read_text())
    # marimo finds the dark theme by searching up from where it runs
    shutil.copy(ROOT / ".marimo.toml", page_dir / ".marimo.toml")

    target = out / slug
    subprocess.run(
        [
            sys.executable,
            "-m",
            "marimo",
            "export",
            "html-wasm",
            str(page_dir / notebook),
            "-o",
            str(target),
            "--mode",
            "run",
        ],
        check=True,
        cwd=page_dir,
    )
    source_archive(target / "public" / "findash_src.zip")


def build(out: Path, client_id: str) -> None:
    # marimo export runs with cwd set to a temp dir, so a relative path would
    # land there and be thrown away with it
    out = out.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    config = {
        "clientId": client_id,
        "env": {n: os.environ[n] for n in ENV_NAMES if os.environ.get(n)},
    }
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / HEAD_NAME).write_text(head_html(config))
        for slug, notebook in PAGES:
            export_page(slug, notebook, out, work)
    (out / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Finance dashboards</title>'
        '<meta name="color-scheme" content="dark">'
        '<meta http-equiv="refresh" content="0; url=overview/">'
        '<body style="background:#0a0c0f"><a href="overview/" style="color:#E8890C">'
        "Open the dashboards</a>"
    )
    (out / ".nojekyll").write_text("")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument("--client-id", default=os.environ.get("GOOGLE_CLIENT_ID", ""))
    args = parser.parse_args()
    build(args.out, args.client_id)
    print(f"Built {args.out} ({', '.join(slug for slug, _ in PAGES)})")


if __name__ == "__main__":
    main()
