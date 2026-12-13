"""Where the code is running: on a server (marimo behind uvicorn, or `marimo
run`) or in the browser, as the static site built by scripts/build_static.py
(marimo's WASM export, which runs the notebooks in Pyodide).

In the browser there are no environment variables and no files: settings come
from the page (src/wasm/findash.js), which merges the values baked in at build
time with what the visitor saved in localStorage.

Kept free of third-party imports, so src/dashboard_nav.py can use it."""

import os
import sys
from pathlib import Path

IN_BROWSER = sys.platform == "emscripten"


_WORKER_SCRIPT = Path(__file__).parent / "wasm" / "findash_worker.js"


def browser_api():
    """The `findash` object (JavaScript, src/wasm/findash_worker.js), which
    reads the sheets and the page's settings. Python runs in a Web Worker
    there, so the script is loaded into the worker's own scope the first time.
    Only in the browser."""
    from js import globalThis  # pylint: disable=import-error

    if not hasattr(globalThis, "findash"):
        from pyodide.code import run_js  # pylint: disable=import-error

        run_js(_WORKER_SCRIPT.read_text())
    return globalThis.findash


async def init_browser() -> None:
    """Fetch the page's settings, which env() reads. Call once before them."""
    await browser_api().init()


def env(name: str, default: str = "") -> str:
    """An environment variable on a server; in the browser the setting of the
    same name from the page's config (see src/wasm/findash.js)."""
    if IN_BROWSER:
        value = browser_api().env(name)
        return default if value is None else str(value)
    return os.environ.get(name, default)
