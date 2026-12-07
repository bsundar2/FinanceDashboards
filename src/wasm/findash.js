// The page side of the static site (scripts/build_static.py puts this into each
// exported page's <head>). The notebooks run in Pyodide inside a Web Worker,
// which can't hold a Google service account, open a sign-in popup or reach
// localStorage. So the visitor's own Google account is used instead: this script
// (on the page) gets an access token with Google Identity Services and hands
// it, and the settings, to the worker (src/wasm/findash_worker.js, which reads
// the sheets with them) over a BroadcastChannel.
//
// The OAuth client ID isn't a secret (it is in every page that uses Google
// sign-in). The token never leaves the browser: it is kept in sessionStorage
// until it expires, and the sheets are read straight from Google.
//
// Settings: window.FINDASH_CONFIG ({clientId, env: {NAME: value}}), baked in at
// build time, and overridden by what the visitor saves in localStorage
// ("findash.config", edited from the sign-in screen's settings link).

(function () {
  "use strict";

  var SCOPES =
    "https://www.googleapis.com/auth/spreadsheets.readonly " +
    "https://www.googleapis.com/auth/drive.metadata.readonly";
  var TOKEN_KEY = "findash.token";
  var CONFIG_KEY = "findash.config";
  var SHEETS = "https://sheets.googleapis.com/v4/spreadsheets/";
  var DRIVE = "https://www.googleapis.com/drive/v3/files";

  function loadLocal() {
    try {
      return JSON.parse(localStorage.getItem(CONFIG_KEY) || "{}") || {};
    } catch (e) {
      return {};
    }
  }
  function settings() {
    var base = window.FINDASH_CONFIG || {};
    var local = loadLocal();
    return {
      clientId: local.clientId || base.clientId || "",
      env: Object.assign({}, base.env || {}, local.env || {}),
    };
  }

  // ── Access token ──────────────────────────────────────────────────────────
  function savedToken() {
    try {
      var t = JSON.parse(sessionStorage.getItem(TOKEN_KEY) || "null");
      // a minute's margin, so it doesn't expire halfway through a read
      if (t && t.token && t.expires > Date.now() + 60000) return t.token;
    } catch (e) {}
    return null;
  }
  function clearToken() {
    sessionStorage.removeItem(TOKEN_KEY);
  }

  var gisLoading = null;
  function loadGis() {
    if (window.google && window.google.accounts && window.google.accounts.oauth2) {
      return Promise.resolve();
    }
    if (!gisLoading) {
      gisLoading = new Promise(function (resolve, reject) {
        var s = document.createElement("script");
        s.src = "https://accounts.google.com/gsi/client";
        s.async = true;
        s.onload = resolve;
        s.onerror = function () {
          gisLoading = null;
          reject(new Error("Could not load Google sign-in (accounts.google.com)"));
        };
        document.head.appendChild(s);
      });
    }
    return gisLoading;
  }

  // The sign-in screen: a popup can only open from a click, so when there is
  // no valid token the page asks for one instead of opening it by itself
  var pending = null;
  function ensureToken() {
    var token = savedToken();
    if (token) return Promise.resolve(token);
    if (!pending) {
      pending = signInScreen().then(
        function (t) {
          pending = null;
          return t;
        },
        function (e) {
          pending = null;
          throw e;
        }
      );
    }
    return pending;
  }

  var CSS =
    "#findash-signin{position:fixed;inset:0;z-index:2147483000;display:flex;" +
    "align-items:center;justify-content:center;background:#0a0c0f;color:#e8edf5;" +
    "font-family:'IBM Plex Mono',ui-monospace,monospace}" +
    "#findash-signin .box{max-width:26rem;width:calc(100% - 3rem);padding:2rem;" +
    "border:1px solid #1e2330;border-radius:10px;background:#12151b}" +
    "#findash-signin h1{margin:0 0 .4rem;font-size:1.05rem;letter-spacing:.14em;" +
    "text-transform:uppercase;color:#E8890C;font-weight:600}" +
    "#findash-signin p{margin:.4rem 0 1.1rem;font-size:.82rem;line-height:1.5;color:#8a93a6}" +
    "#findash-signin button{font:inherit;cursor:pointer;border-radius:6px;" +
    "padding:.65rem 1rem;border:1px solid #E8890C;background:#E8890C;color:#0a0c0f;" +
    "font-weight:600;letter-spacing:.06em;width:100%}" +
    "#findash-signin button.link{background:none;border:none;color:#8a93a6;" +
    "width:auto;padding:0;font-weight:400;text-decoration:underline;font-size:.75rem;" +
    "margin-top:1rem}" +
    "#findash-signin label{display:block;margin:.7rem 0 .2rem;font-size:.72rem;color:#8a93a6}" +
    "#findash-signin input{width:100%;box-sizing:border-box;padding:.5rem;border-radius:5px;" +
    "border:1px solid #2a3040;background:#0a0c0f;color:#e8edf5;font:inherit;font-size:.8rem}" +
    "#findash-signin .err{color:#e5484d;font-size:.78rem;margin-top:.8rem;min-height:1em}";

  function el(tag, attrs, children) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") n.textContent = attrs[k];
      else n.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) {
      n.appendChild(c);
    });
    return n;
  }

  function signInScreen() {
    return new Promise(function (resolve, reject) {
      var root = document.getElementById("findash-signin");
      if (root) root.remove();
      var style = el("style", { text: CSS });
      var cfg = settings();
      var err = el("div", { class: "err" });
      var button = el("button", { type: "button", text: "Sign in with Google" });
      var gear = el("button", { type: "button", class: "link", text: "Settings" });
      var form = el("div", { style: "display:none" });
      var idInput = el("input", { type: "text", placeholder: "xxxx.apps.googleusercontent.com" });
      var budgetInput = el("input", { type: "text", placeholder: "Budget - 2026" });
      var holdingsInput = el("input", { type: "text", placeholder: "RH_Sheets" });
      idInput.value = cfg.clientId;
      budgetInput.value = cfg.env.BUDGET_SPREADSHEET_NAME || "";
      holdingsInput.value = cfg.env.HOLDINGS_SPREADSHEET_NAME || "";
      [
        ["Google OAuth client ID", idInput],
        ["Budget spreadsheet name", budgetInput],
        ["Holdings spreadsheet name", holdingsInput],
      ].forEach(function (pair) {
        form.appendChild(el("label", { text: pair[0] }));
        form.appendChild(pair[1]);
      });
      var box = el("div", { class: "box" }, [
        el("h1", { text: "⬡ Finance dashboards" }),
        el("p", {
          text:
            "These pages read your Google Sheets with your own Google account, " +
            "in this browser. Nothing is sent anywhere else.",
        }),
        button,
        err,
        form,
        gear,
      ]);
      root = el("div", { id: "findash-signin" }, [style, box]);
      document.body.appendChild(root);

      function saveSettings() {
        var local = loadLocal();
        local.clientId = idInput.value.trim();
        local.env = Object.assign({}, local.env || {});
        [
          ["BUDGET_SPREADSHEET_NAME", budgetInput],
          ["HOLDINGS_SPREADSHEET_NAME", holdingsInput],
        ].forEach(function (pair) {
          var v = pair[1].value.trim();
          if (v) local.env[pair[0]] = v;
          else delete local.env[pair[0]];
        });
        localStorage.setItem(CONFIG_KEY, JSON.stringify(local));
      }

      gear.onclick = function () {
        form.style.display = form.style.display === "none" ? "block" : "none";
      };
      // No client ID baked in: ask for it first
      if (!cfg.clientId) form.style.display = "block";

      button.onclick = function () {
        err.textContent = "";
        saveSettings();
        var clientId = settings().clientId;
        if (!clientId) {
          err.textContent = "Enter an OAuth client ID under Settings first.";
          form.style.display = "block";
          return;
        }
        loadGis().then(
          function () {
            var client = window.google.accounts.oauth2.initTokenClient({
              client_id: clientId,
              scope: SCOPES,
              callback: function (resp) {
                if (resp.error || !resp.access_token) {
                  err.textContent =
                    "Sign-in failed: " + (resp.error_description || resp.error || "no token");
                  return;
                }
                sessionStorage.setItem(
                  TOKEN_KEY,
                  JSON.stringify({
                    token: resp.access_token,
                    expires: Date.now() + (Number(resp.expires_in) || 3600) * 1000,
                  })
                );
                root.remove();
                resolve(resp.access_token);
              },
              error_callback: function (e) {
                err.textContent = "Sign-in failed: " + ((e && (e.message || e.type)) || "popup closed");
              },
            });
            client.requestAccessToken({ prompt: "" });
          },
          function (e) {
            err.textContent = e.message;
          }
        );
      };
    });
  }

  // ── The worker's requests ─────────────────────────────────────────────────
  // {id, kind: "config"} -> its settings; {id, kind: "token", fresh} -> a valid
  // access token (asking the visitor to sign in if need be; fresh drops the
  // saved one first, for when Google rejected it). Several tabs may be open on
  // the same site: a visible tab answers at once, a hidden one only if nobody
  // has after a moment, so the sign-in screen appears where the visitor is.
  var channel = new BroadcastChannel("findash");
  var answered = {};
  channel.onmessage = function (event) {
    var m = event.data || {};
    if (m.type === "response") {
      answered[m.id] = true;
      return;
    }
    if (m.type !== "request") return;
    var delay = document.visibilityState === "visible" ? 0 : 1500;
    setTimeout(function () {
      if (answered[m.id]) return;
      answered[m.id] = true;
      if (m.kind === "config") {
        channel.postMessage({ type: "response", id: m.id, config: settings() });
      } else if (m.kind === "token") {
        if (m.fresh) clearToken();
        ensureToken().then(
          function (token) {
            channel.postMessage({ type: "response", id: m.id, token: token });
          },
          function (e) {
            channel.postMessage({ type: "response", id: m.id, error: String(e && e.message || e) });
          }
        );
      }
    }, delay);
  };

  // For the console: forget the saved token (the next read asks to sign in)
  window.findash = { signOut: clearToken };
})();
