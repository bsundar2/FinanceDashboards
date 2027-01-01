"""Interactive pieces of the Net Worth page that need a click to reach
Python, built on anywidget and wrapped with mo.ui.anywidget() in the
notebook. The rest of the finance dashboards is static HTML from
finance_ui.py."""

import anywidget
import traitlets

# A 100% bar (% labels on slices wide
# enough to hold them) with a clickable chip row above it. The widget renders in its
# own shadow root, so the notebook's STYLE doesn't reach it: its CSS is here.
_ESM = r"""
const money = (v) =>
  (v < 0 ? "-$" : "$") + Math.round(Math.abs(v)).toLocaleString("en-US");

function render({ model, el }) {
  const draw = () => {
    el.replaceChildren();
    const names = model.get("names");
    const values = model.get("values");
    const colors = model.get("colors");
    const chips = model.get("chips");
    const selected = model.get("selected");
    const total = values.reduce((a, b) => a + b, 0);
    const pick = (name) => {
      const next = name === selected && model.get("allow_none") ? "" : name;
      model.set("selected", next);
      model.save_changes();
    };

    const row = document.createElement("div");
    row.className = "chips";
    const chip = (name, text, color) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip" + (name === selected ? " on" : "");
      if (color) {
        const dot = document.createElement("span");
        dot.className = "dot";
        dot.style.background = color;
        b.append(dot);
      }
      b.append(text);
      b.onclick = () => pick(name);
      row.append(b);
    };
    names.forEach((n, i) =>
      chip(n, `${n} ${total ? Math.round((values[i] / total) * 100) : 0}%`, colors[i])
    );
    chips.forEach(([n, text]) => chip(n, text, null));
    el.append(row);

    if (!names.length || !total) return;
    // Flex divs rather than an SVG, so the bar keeps its height on a phone
    const bar = document.createElement("div");
    bar.className = "bar";
    bar.style.height = `${model.get("height")}px`;
    names.forEach((n, i) => {
      const share = values[i] / total;
      const seg = document.createElement("div");
      seg.className = "seg" + (selected && n !== selected ? " dim" : "");
      seg.style.flex = `${share} 0 0`;
      seg.style.background = colors[i];
      seg.title = `${n}: ${money(values[i])} (${(share * 100).toFixed(1)}%)`;
      const label = document.createElement("span");
      label.textContent = `${Math.round(share * 100)}%`;
      seg.append(label);
      seg.onclick = () => pick(n);
      bar.append(seg);
    });
    el.append(bar);
    // Only label slices wide enough to hold it
    requestAnimationFrame(() =>
      bar.querySelectorAll(".seg").forEach((seg) => {
        seg.firstChild.style.visibility =
          seg.clientWidth >= seg.firstChild.offsetWidth + 8 ? "visible" : "hidden";
      })
    );
  };
  draw();
  model.on("change", draw);
}
export default { render };
"""

_CSS = """
.chips { display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0 0 0.7rem; }
.chip {
  font-family: 'IBM Plex Mono', monospace; font-size: 0.75rem;
  letter-spacing: 0.04em; color: #8a93a6; background: #0f1218;
  border: 1px solid #1e2330; border-radius: 999px; padding: 0.3rem 0.75rem;
  cursor: pointer; display: inline-flex; align-items: center; gap: 0.45rem;
}
.chip:hover { color: #e8edf5; border-color: #3a4256; }
.chip.on { color: #E8890C; border-color: #E8890C; }
.dot { width: 0.6rem; height: 0.6rem; border-radius: 2px; display: inline-block; }
.bar { display: flex; width: 100%; gap: 1px; }
.seg {
  cursor: pointer; transition: opacity 0.15s; min-width: 2px; overflow: hidden;
  display: flex; align-items: center; justify-content: center;
}
.seg.dim { opacity: 0.35; }
.seg:hover { opacity: 1; }
.seg span {
  color: #0a0c0f; font: 600 0.8rem 'IBM Plex Mono', monospace; pointer-events: none;
  white-space: nowrap;
}
"""


class ShareBar(anywidget.AnyWidget):
    """A 100% bar of names and values whose segments, and the chip row above
    them, set `selected` when clicked. `chips` adds chip-only entries
    ([name, label] pairs, e.g. Liabilities, which has no share of the
    assets). With `allow_none`, clicking the selected entry clears it."""

    _esm = _ESM
    _css = _CSS
    names = traitlets.List(traitlets.Unicode()).tag(sync=True)
    values = traitlets.List(traitlets.Float()).tag(sync=True)
    colors = traitlets.List(traitlets.Unicode()).tag(sync=True)
    chips = traitlets.List(traitlets.List()).tag(sync=True)
    selected = traitlets.Unicode("").tag(sync=True)
    allow_none = traitlets.Bool(False).tag(sync=True)
    height = traitlets.Int(34).tag(sync=True)


# A searchable checklist whose ticks are kept in the browser's localStorage,
# so the picks survive a reload. Everything happens in the page: it reads the
# saved keys when it draws and writes them on every click, then hands the
# list to Python through `selected`, so there is no Python-to-page push to race
# with the first load.
_PICK_ESM = r"""
function render({ model, el }) {
  const storageKey = model.get("storage_key");
  const options = model.get("options");
  const known = new Set(options.map((o) => o[0]));
  const picked = new Set(model.get("selected"));
  try {
    for (const k of JSON.parse(localStorage.getItem(storageKey) || "[]")) picked.add(k);
  } catch (e) {}

  const push = () => {
    const keys = [...picked];
    model.set("selected", keys);
    model.save_changes();
    try {
      localStorage.setItem(storageKey, JSON.stringify(keys));
    } catch (e) {}
  };

  const head = document.createElement("div");
  head.className = "head";
  const search = document.createElement("input");
  search.type = "search";
  search.placeholder = "Search expenses";
  const count = document.createElement("span");
  count.className = "count";
  const clear = document.createElement("button");
  clear.type = "button";
  clear.textContent = "Clear";
  head.append(search, count, clear);
  const list = document.createElement("div");
  list.className = "list";
  const extra = document.createElement("div");
  extra.className = "extra";
  el.append(head, list, extra);

  const rows = options.map(([key, label]) => {
    const row = document.createElement("label");
    row.className = "row";
    const box = document.createElement("input");
    box.type = "checkbox";
    box.onchange = () => {
      if (box.checked) picked.add(key);
      else picked.delete(key);
      push();
      refresh();
    };
    const text = document.createElement("span");
    text.textContent = label;
    row.append(box, text);
    list.append(row);
    return { key, label, row, box };
  });

  const refresh = () => {
    const q = search.value.trim().toLowerCase();
    rows.forEach((r) => {
      r.box.checked = picked.has(r.key);
      r.row.classList.toggle("on", r.box.checked);
      r.row.style.display = !q || r.label.toLowerCase().includes(q) ? "" : "none";
    });
    count.textContent = `${picked.size} marked`;
    clear.disabled = picked.size === 0;
    const hidden = [...picked].filter((k) => !known.has(k)).length;
    extra.textContent = hidden
      ? `${hidden} saved pick${hidden > 1 ? "s" : ""} not among the biggest expenses listed here`
      : "";
  };
  search.oninput = refresh;
  clear.onclick = () => {
    picked.clear();
    push();
    refresh();
  };
  refresh();
  // Tell Python what was restored from the browser
  push();
}
export default { render };
"""

_PICK_CSS = """
:host { display: block; }
.head { display: flex; align-items: center; gap: 0.7rem; margin: 0 0 0.5rem; }
.head input {
  flex: 1; min-width: 0; font: 0.8rem 'IBM Plex Mono', monospace; color: #c8d0e0;
  background: #0f1218; border: 1px solid #1e2330; border-radius: 3px; padding: 0.4rem 0.6rem;
}
.count { font: 0.75rem 'IBM Plex Mono', monospace; color: #8a93a6; white-space: nowrap; }
.head button {
  font: 0.75rem 'IBM Plex Mono', monospace; color: #8a93a6; background: transparent;
  border: 1px solid #1e2330; border-radius: 999px; padding: 0.25rem 0.7rem; cursor: pointer;
}
.head button:hover:not(:disabled) { color: #e8edf5; border-color: #3a4256; }
.head button:disabled { opacity: 0.4; cursor: default; }
.list {
  max-height: 14rem; overflow-y: auto; border: 1px solid #1e2330; border-radius: 3px;
  background: #0f1218;
}
.row {
  display: flex; align-items: flex-start; gap: 0.6rem; padding: 0.45rem 0.7rem;
  font: 0.78rem 'IBM Plex Mono', monospace; color: #8a93a6; cursor: pointer;
  border-bottom: 1px solid #161a22;
}
.row:last-child { border-bottom: 0; }
.row:hover { color: #e8edf5; }
.row.on { color: #E8890C; }
.row input { margin-top: 0.15rem; accent-color: #E8890C; }
.extra { margin-top: 0.4rem; font: 0.72rem 'IBM Plex Mono', monospace; color: #8a93a6; }
.extra:empty { display: none; }
"""


class PickList(anywidget.AnyWidget):
    """A searchable checklist of [key, label] `options`; the ticked keys are
    `selected`. They're kept in the browser's localStorage under
    `storage_key`, so they survive a reload (on that browser only), and merged
    in when the list is drawn. Keys saved earlier that aren't in `options`
    any more stay selected."""

    _esm = _PICK_ESM
    _css = _PICK_CSS
    options = traitlets.List(traitlets.List()).tag(sync=True)
    selected = traitlets.List(traitlets.Unicode()).tag(sync=True)
    storage_key = traitlets.Unicode("picks").tag(sync=True)


# The Budget Planner's editor: one row per sub-category, grouped, with an
# input for the planned yearly amount that starts at the suggestion. Typed
# amounts are kept in the browser's localStorage (like PickList's picks) and
# merged in when the widget draws, so they survive a reload and a change to
# the page's growth or basis controls, which draw a new widget with new
# suggestions. `values` hands the plan (category -> yearly amount) to Python.
_PLAN_ESM = r"""
const money = (v) =>
  (v < 0 ? "-$" : "$") + Math.round(Math.abs(v)).toLocaleString("en-US");

function render({ model, el }) {
  const storageKey = model.get("storage_key");
  const rows = model.get("rows").map(
    ([group, category, current, pace, last, fixed, oneOff, suggested]) => ({
      group, category, current, pace, last, fixed, oneOff, suggested,
    })
  );
  const known = new Set(rows.map((r) => r.category));
  let typed = {};
  try {
    typed = JSON.parse(localStorage.getItem(storageKey) || "{}") || {};
  } catch (e) {}
  // A saved amount equal to the suggestion is no override at all
  for (const r of rows) if (typed[r.category] === r.suggested) delete typed[r.category];

  const plan = (r) => (r.category in typed ? typed[r.category] : r.suggested);
  const save = () => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(typed));
    } catch (e) {}
  };
  const push = () => {
    const values = {};
    rows.forEach((r) => (values[r.category] = plan(r)));
    model.set("values", values);
    model.save_changes();
  };

  const head = document.createElement("div");
  head.className = "head";
  const count = document.createElement("span");
  count.className = "count";
  const reset = document.createElement("button");
  reset.type = "button";
  reset.textContent = "Reset all to suggested";
  head.append(count, reset);

  const wrap = document.createElement("div");
  wrap.className = "wrap";
  const tbl = document.createElement("table");
  tbl.innerHTML =
    "<thead><tr><th>Category</th><th>Plan</th><th>Suggested</th>" +
    "<th>Budget now</th><th>Pace</th><th>Last year</th><th>Fixed</th></tr></thead>";
  const body = document.createElement("tbody");
  tbl.append(body);
  wrap.append(tbl);
  const extra = document.createElement("div");
  extra.className = "extra";
  el.append(head, wrap, extra);

  const totalCells = (cells, list) => {
    cells.plan.textContent = money(list.reduce((a, r) => a + plan(r), 0));
    cells.sugg.textContent = money(list.reduce((a, r) => a + r.suggested, 0));
    cells.current.textContent = money(list.reduce((a, r) => a + r.current, 0));
    cells.pace.textContent = money(list.reduce((a, r) => a + r.pace, 0));
    cells.last.textContent = money(list.reduce((a, r) => a + r.last, 0));
    cells.fixed.textContent = money(list.reduce((a, r) => a + r.fixed, 0));
  };
  const totalRow = (cls, label) => {
    const tr = document.createElement("tr");
    tr.className = cls;
    const cells = {};
    const first = document.createElement("td");
    first.textContent = label;
    tr.append(first);
    for (const k of ["plan", "sugg", "current", "pace", "last", "fixed"]) {
      cells[k] = document.createElement("td");
      cells[k].className = "num";
      tr.append(cells[k]);
    }
    return { tr, cells };
  };

  const groups = [...new Set(rows.map((r) => r.group))];
  const groupTotals = [];
  const rowViews = [];
  for (const g of groups) {
    const list = rows.filter((r) => r.group === g);
    const gt = totalRow("group", g);
    body.append(gt.tr);
    groupTotals.push({ cells: gt.cells, list });
    for (const r of list) {
      const tr = document.createElement("tr");
      const name = document.createElement("td");
      name.className = "name";
      name.textContent = r.category;
      const planCell = document.createElement("td");
      planCell.className = "plan";
      const input = document.createElement("input");
      input.type = "number";
      input.min = "0";
      input.step = "10";
      input.inputMode = "decimal";
      input.oninput = () => {
        const v = parseFloat(input.value);
        if (Number.isFinite(v) && v !== r.suggested) typed[r.category] = v;
        else delete typed[r.category];
        save();
        push();
        refresh();
      };
      const undo = document.createElement("button");
      undo.type = "button";
      undo.className = "undo";
      undo.textContent = "↺";
      undo.title = "Back to the suggestion";
      undo.onclick = () => {
        delete typed[r.category];
        save();
        push();
        input.value = r.suggested;
        refresh();
      };
      planCell.append(input, undo);
      tr.append(name, planCell);
      const cell = (v, title) => {
        const td = document.createElement("td");
        td.className = "num";
        td.textContent = v ? money(v) : "–";
        if (title) td.title = title;
        tr.append(td);
      };
      cell(r.suggested, r.oneOff ? `includes ${money(r.oneOff)} of one-offs` : "");
      cell(r.current);
      cell(r.pace);
      cell(r.last);
      cell(r.fixed);
      body.append(tr);
      rowViews.push({ r, tr, input, undo });
    }
  }
  const grand = totalRow("grand", "Total");
  body.append(grand.tr);

  const refresh = () => {
    let edited = 0;
    for (const { r, tr, input, undo } of rowViews) {
      const isEdited = r.category in typed;
      if (isEdited) edited++;
      tr.classList.toggle("edited", isEdited);
      undo.style.visibility = isEdited ? "visible" : "hidden";
      if (document.activeElement !== input) input.value = plan(r);
    }
    groupTotals.forEach(({ cells, list }) => totalCells(cells, list));
    totalCells(grand.cells, rows);
    count.textContent = edited ? `${edited} changed from the suggestion` : "No changes yet";
    reset.disabled = edited === 0;
    const stale = Object.keys(typed).filter((k) => !known.has(k)).length;
    extra.textContent = stale
      ? `${stale} saved amount${stale > 1 ? "s" : ""} for categories not listed here`
      : "";
  };
  reset.onclick = () => {
    typed = {};
    save();
    push();
    refresh();
  };
  refresh();
  // Tell Python what was restored from the browser
  push();
}
export default { render };
"""

_PLAN_CSS = """
:host { display: block; }
.head { display: flex; align-items: center; justify-content: space-between; gap: 0.7rem; margin: 0 0 0.5rem; }
.count { font: 0.75rem 'IBM Plex Mono', monospace; color: #8a93a6; }
.head button {
  font: 0.75rem 'IBM Plex Mono', monospace; color: #8a93a6; background: transparent;
  border: 1px solid #1e2330; border-radius: 999px; padding: 0.25rem 0.7rem; cursor: pointer;
}
.head button:hover:not(:disabled) { color: #e8edf5; border-color: #3a4256; }
.head button:disabled { opacity: 0.4; cursor: default; }
.wrap { overflow-x: auto; border: 1px solid #1e2330; border-radius: 3px; background: #0f1218; }
table { width: 100%; border-collapse: collapse; font: 0.78rem 'IBM Plex Mono', monospace; color: #c8d0e0; }
th {
  position: sticky; top: 0; background: #0f1218; color: #8a93a6; font-weight: 500;
  text-align: right; padding: 0.5rem 0.7rem; white-space: nowrap; border-bottom: 1px solid #1e2330;
}
th:first-child { text-align: left; }
td { padding: 0.3rem 0.7rem; border-bottom: 1px solid #161a22; white-space: nowrap; }
td.num, td.plan { text-align: right; color: #8a93a6; }
td.name { max-width: 14rem; overflow: hidden; text-overflow: ellipsis; }
tr.group td { background: #141821; color: #e8edf5; font-weight: 600; padding-top: 0.5rem; }
tr.group td.num { color: #e8edf5; }
tr.grand td { color: #E8890C; font-weight: 600; border-top: 1px solid #3a4256; border-bottom: 0; }
tr.edited td.name { color: #E8890C; }
td input {
  width: 6.5rem; font: inherit; color: #e8edf5; background: #0a0c0f; text-align: right;
  border: 1px solid #1e2330; border-radius: 3px; padding: 0.25rem 0.4rem;
}
td input:focus { outline: none; border-color: #E8890C; }
tr.edited td input { border-color: #E8890C; color: #E8890C; }
.undo { font: inherit; color: #8a93a6; background: transparent; border: 0; cursor: pointer; padding: 0 0.3rem; }
.undo:hover { color: #E8890C; }
.extra { margin-top: 0.4rem; font: 0.72rem 'IBM Plex Mono', monospace; color: #8a93a6; }
.extra:empty { display: none; }
"""


class BudgetEditor(anywidget.AnyWidget):
    """The plan's editor. `rows` are [group, category, current, pace,
    last_year, fixed, one_off, suggested] lists (budget_planner.ROW_COLUMNS
    order, yearly dollars); each category gets an input starting at its
    suggestion. Amounts typed over a suggestion are kept in localStorage under
    `storage_key`; `values` is category -> the amount planned, which Python
    reads."""

    _esm = _PLAN_ESM
    _css = _PLAN_CSS
    rows = traitlets.List(traitlets.List()).tag(sync=True)
    storage_key = traitlets.Unicode("plan").tag(sync=True)
    values = traitlets.Dict().tag(sync=True)


# The budget year picker, shared by the pages that read a yearly budget sheet.
# The choice is kept in the browser's localStorage under storage_key, so every
# such page opens on the year last picked on any of them, and each page still
# has its own picker to change it. A saved year that isn't among `options`
# (a year that's dropped off the list) falls back to the page's default.
_YEAR_ESM = r"""
function render({ model, el }) {
  const storageKey = model.get("storage_key");
  const years = model.get("options");
  let saved = null;
  try {
    saved = localStorage.getItem(storageKey);
  } catch (e) {}
  const select = document.createElement("select");
  select.style.cssText =
    "font: 0.85rem 'IBM Plex Mono', monospace; background: #0d0f14;" +
    " color: #e6e9ef; border: 1px solid #2a2f3a; padding: 0.25rem 0.4rem;";
  for (const y of years) {
    const option = document.createElement("option");
    option.value = y;
    option.textContent = y;
    select.append(option);
  }
  const choose = (year) => {
    model.set("value", year);
    model.save_changes();
    try {
      localStorage.setItem(storageKey, year);
    } catch (e) {}
  };
  const start = years.includes(saved) ? saved : model.get("value");
  select.value = start;
  select.onchange = () => choose(select.value);
  if (start !== model.get("value")) choose(start);
  el.append(select);
}
export default { render };
"""


class YearSelect(anywidget.AnyWidget):
    """A year picker: `options` are the years as strings, `value` is the one
    picked. The pick is kept in the browser's localStorage under storage_key,
    so every page that uses the picker opens on the year last picked on any
    of them. Wrap with mo.ui.anywidget()."""

    _esm = _YEAR_ESM
    options = traitlets.List(traitlets.Unicode()).tag(sync=True)
    value = traitlets.Unicode().tag(sync=True)
    storage_key = traitlets.Unicode("findash.budget-year").tag(sync=True)
