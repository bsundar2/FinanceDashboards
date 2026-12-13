"""The menu bar at the top of each dashboard, linking the Yearly Overview,
Net Worth, Investments, Spending and Budget Planner pages, all served by
src/dashboard_server.py, and Swing Trading (FinanceToSheets's P&L tracker), a separate app hosted
elsewhere, linked only when its URL env var is set.

Kept free of third-party imports."""

import html

from src.runtime import IN_BROWSER, env

OVERVIEW = "overview"
NET_WORTH = "net_worth"
INVESTMENTS = "investments"
PNL = "pnl"
SPENDING = "spending"
PLANNER = "planner"

# Defaults are the paths dashboard_server.py mounts each app at. Swing Trading
# runs elsewhere, so it has no link unless its URL is set.
# The last field marks a separate app (its own data, outside the budget
# sheet the Yearly Overview and Net Worth pages share), drawn with an arrow icon.
_LINKS = [
    (OVERVIEW, "Yearly Overview", "FINANCE_DASHBOARD_URL", "/", False),
    (NET_WORTH, "Net Worth", "NET_WORTH_DASHBOARD_URL", "/net-worth", False),
    (INVESTMENTS, "Investments", "INVESTMENTS_DASHBOARD_URL", "/investments", False),
    (SPENDING, "Spending", "SPENDING_DASHBOARD_URL", "/spending", False),
    (PLANNER, "Budget Planner", "PLANNER_DASHBOARD_URL", "/planner", False),
    (PNL, "Swing Trading", "PNL_DASHBOARD_URL", "", True),
]

# The static site (scripts/build_static.py) puts each page in a folder of its
# own next to the others, and may be served from a sub-path (GitHub Pages), so
# its links are relative
# Pages the static site has; any other link shows only when its URL is set.
_STATIC_PATHS = {
    OVERVIEW: "../overview/",
    NET_WORTH: "../net-worth/",
    INVESTMENTS: "../investments/",
    SPENDING: "../spending/",
}

# An arrow out of a box (the usual "external" mark), in the link's color.
_EXTERNAL_ICON = (
    '<svg class="t-nav-ext" viewBox="0 0 24 24" width="11" height="11" '
    'fill="none" stroke="currentColor" stroke-width="2.4" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M14 4h6v6"/><path d="M20 4l-9 9"/>'
    '<path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'
    "</svg>"
)

_STYLE = """
<style>
  .t-nav {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem 1.6rem;
    padding: 0.8rem 1.8rem;
    background: #0a0c0f;
    border-bottom: 1px solid #1e2330;
    font-family: 'IBM Plex Mono', monospace;
    font-size: 0.82rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
  }
  .t-nav a { color: #8a93a6; text-decoration: none; padding-bottom: 0.2rem; white-space: nowrap; }
  .t-nav a:hover { color: #e8edf5; }
  .t-nav a.active { color: #E8890C; border-bottom: 2px solid #E8890C; }
  .t-nav-demo {
    margin-left: auto;
    align-self: center;
    padding: 0.15rem 0.7rem;
    border: 1px solid #2896f0;
    border-radius: 999px;
    color: #2896f0;
    font-size: 0.7rem;
    letter-spacing: 0.18em;
    white-space: nowrap;
  }
  .t-nav-ext { display: inline-block; margin-left: 0.4em; vertical-align: 0.05em; opacity: 0.7; }
</style>
"""


_ACTIVE = ' class="active"'


def demo_mode() -> bool:
    """DEMO_MODE=1 marks a deployment that shows made-up data (the same flag
    src/dashboard_server.py reads)."""
    return env("DEMO_MODE").strip().lower() in ("1", "true", "yes", "on")


def nav_links(current: str) -> list[tuple[str, str, bool, bool]]:
    """(label, url, is the current page, is a separate app) for each
    dashboard with a URL."""
    links = []
    for key, label, env_var, default, separate in _LINKS:
        url = env(env_var, _STATIC_PATHS.get(key, "") if IN_BROWSER else default)
        if url:
            links.append((label, url, key == current, separate))
    return links


def nav_html(current: str) -> str:
    items = []
    for label, url, active, separate in nav_links(current):
        attrs = _ACTIVE if active else ""
        icon = ""
        if separate:
            attrs += ' title="Separate app"'
            icon = _EXTERNAL_ICON
        items.append(
            f'<a href="{html.escape(url)}" target="_top"{attrs}>'
            f"{html.escape(label)}{icon}</a>"
        )
    if demo_mode():
        items.append('<span class="t-nav-demo" title="Made-up data">Demo data</span>')
    return f'{_STYLE}<nav class="t-nav">{"".join(items)}</nav>'
