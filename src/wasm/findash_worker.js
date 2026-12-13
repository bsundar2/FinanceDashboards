// The worker side of the static site: what Python (running in Pyodide, in
// marimo's Web Worker) reaches as `from js import findash`. It reads the user's
// Google Sheets with an access token the page gets from Google sign-in
// (src/wasm/findash.js, which answers over a BroadcastChannel), finds a
// spreadsheet by name (Drive) and returns cells as JSON. Loaded by
// src/runtime.py with pyodide.code.run_js.

(function () {
  "use strict";

  var SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/";
  var DRIVE = "https://www.googleapis.com/drive/v3/files";

  // ── Asking the page ───────────────────────────────────────────────────────
  var channel = new BroadcastChannel("findash");
  var waiting = {};
  var counter = 0;
  channel.onmessage = function (event) {
    var m = event.data || {};
    if (m.type === "response" && waiting[m.id]) {
      var done = waiting[m.id];
      delete waiting[m.id];
      done(m);
    }
  };
  function ask(kind, extra) {
    return new Promise(function (resolve, reject) {
      var id = Math.random().toString(36).slice(2) + "-" + counter++;
      waiting[id] = function (m) {
        if (m.error) reject(new Error(m.error));
        else resolve(m);
      };
      channel.postMessage(Object.assign({ type: "request", id: id, kind: kind }, extra || {}));
      // The page may not be listening yet (it is still starting): ask again
      var retry = setInterval(function () {
        if (!waiting[id]) return clearInterval(retry);
        if (kind === "config") channel.postMessage({ type: "request", id: id, kind: kind });
      }, 1000);
    });
  }

  var config = { env: {} };

  // ── Google APIs ───────────────────────────────────────────────────────────
  async function api(url) {
    var fresh = false;
    for (var attempt = 0; attempt < 2; attempt++) {
      var token = (await ask("token", { fresh: fresh })).token;
      var r = await fetch(url, { headers: { Authorization: "Bearer " + token } });
      if (r.status === 401) {
        fresh = true;
        continue;
      }
      if (!r.ok) {
        var detail = "";
        try {
          detail = (await r.json()).error.message;
        } catch (e) {}
        throw new Error("Google API " + r.status + (detail ? ": " + detail : ""));
      }
      return r.json();
    }
    throw new Error("Not signed in to Google");
  }

  var books = {}; // spreadsheet name -> {id, titles}
  async function open(name) {
    if (books[name]) return books[name];
    var q =
      "name = '" +
      name.replace(/\\/g, "\\\\").replace(/'/g, "\\'") +
      "' and mimeType = 'application/vnd.google-apps.spreadsheet' and trashed = false";
    var found = await api(
      DRIVE +
        "?q=" +
        encodeURIComponent(q) +
        "&fields=files(id)&orderBy=modifiedTime%20desc&pageSize=1" +
        "&supportsAllDrives=true&includeItemsFromAllDrives=true"
    );
    if (!found.files || !found.files.length) {
      throw new Error(
        "Spreadsheet '" + name + "' not found (is it shared with the Google account you signed in with?)"
      );
    }
    var id = found.files[0].id;
    var meta = await api(SHEETS + id + "?fields=sheets.properties.title");
    books[name] = {
      id: id,
      titles: (meta.sheets || []).map(function (s) {
        return s.properties.title;
      }),
    };
    return books[name];
  }

  function quote(title) {
    return "'" + title.replace(/'/g, "''") + "'";
  }

  async function batchGet(book, titles, render) {
    if (!titles.length) return [];
    var query = titles
      .map(function (t) {
        return "ranges=" + encodeURIComponent(quote(t));
      })
      .join("&");
    var data = await api(
      SHEETS +
        book.id +
        "/values:batchGet?" +
        query +
        "&majorDimension=ROWS&valueRenderOption=" +
        render +
        "&dateTimeRenderOption=SERIAL_NUMBER"
    );
    return (data.valueRanges || []).map(function (v) {
      return v.values || [];
    });
  }

  globalThis.findash = {
    // Fetch the page's settings; call once, before env()
    init: async function () {
      config = (await ask("config")).config || { env: {} };
    },
    // A setting by its environment variable's name, or undefined
    env: function (name) {
      return (config.env || {})[name];
    },
    // The tabs as matrices of raw values (numbers as numbers, dates as serial
    // day numbers): JSON {tab: rows}. A missing optional tab is left out; a
    // missing required one is an error. (Same as read_values_from_sheets.)
    readValues: async function (spreadsheet, tabsJson, optionalJson) {
      var tabs = JSON.parse(tabsJson);
      var optional = JSON.parse(optionalJson);
      var book = await open(spreadsheet);
      var wanted = [];
      tabs.concat(optional).forEach(function (t) {
        if (book.titles.indexOf(t) >= 0) wanted.push(t);
        else if (optional.indexOf(t) < 0) {
          throw new Error("Worksheet '" + t + "' not found in '" + spreadsheet + "'");
        }
      });
      var rows = await batchGet(book, wanted, "UNFORMATTED_VALUE");
      var out = {};
      wanted.forEach(function (t, i) {
        out[t] = rows[i];
      });
      return JSON.stringify(out);
    },
    // One tab as shown in the sheet (formatted), JSON rows, or "null" if the
    // tab doesn't exist. (Same as read_from_sheets.)
    readTable: async function (spreadsheet, tab) {
      var book = await open(spreadsheet);
      if (book.titles.indexOf(tab) < 0) return "null";
      var rows = await batchGet(book, [tab], "FORMATTED_VALUE");
      return JSON.stringify(rows[0]);
    },
    // Forget the spreadsheet ids (used by Reload, in case a sheet was replaced)
    forget: function () {
      books = {};
    },
  };
})();
