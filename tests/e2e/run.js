// Browser test of the static site against faked Google endpoints.
// usage: node run.js <overview|net-worth|investments|spending>
// env: DIST (built site), PYODIDE_DIR (local Pyodide mirror), FIXTURES (dir with
//      demo_sheets.json and demo_sheets_2025.json, see make_fixtures.py), OUT (screenshots),
//      PORT (default 8765), CLICK (chip label to click), FAIL=1 (Drive finds no spreadsheet).
// Needs network for PyPI only (anywidget). See README.md.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path'), http = require('http');
const DIST = path.resolve(process.env.DIST || 'dist'), PYO = path.resolve(process.env.PYODIDE_DIR || 'pyodide');
const FIX = path.resolve(process.env.FIXTURES || 'fixtures'), OUT = path.resolve(process.env.OUT || 'out');
fs.mkdirSync(OUT, { recursive: true });
process.env.PORT = process.env.PORT || '8765';
const sheets26 = JSON.parse(fs.readFileSync(FIX + '/demo_sheets.json'));
const sheets25 = JSON.parse(fs.readFileSync(FIX + '/demo_sheets_2025.json'));
const page_ = process.argv[2] || 'net-worth';
const mime = {'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.json':'application/json','.wasm':'application/wasm','.zip':'application/zip','.png':'image/png','.svg':'image/svg+xml','.woff2':'font/woff2','.whl':'application/zip','.ico':'image/x-icon','.webmanifest':'application/json'};
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(req.url.split('?')[0]);
  if (p.endsWith('/')) p += 'index.html';
  const f = path.join(DIST, p);
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end('nf'); }
  res.writeHead(200, {'content-type': mime[path.extname(f)] || 'application/octet-stream'});
  fs.createReadStream(f).pipe(res);
});
(async () => {
  await new Promise(r => server.listen(+process.env.PORT, '127.0.0.1', r));
  const browser = await chromium.launch({ args: ['--no-sandbox'], });
  const ctx = await browser.newContext({ viewport: {width: 1280, height: 1800} });
  const page = await ctx.newPage();
  const apiLog = [];
  page.on('console', m => { const t = m.text(); if (!/Download the React|DevTools/.test(t)) console.log('[console]', m.type(), t.slice(0, 300)); });
  page.on('pageerror', e => console.log('[pageerror]', String(e).slice(0, 400)));
  await ctx.route('https://cdn.jsdelivr.net/pyodide/v314.0.0/full/**', route => {
    const name = route.request().url().split('/full/')[1].split('?')[0];
    const f = path.join(PYO, name);
    if (fs.existsSync(f)) return route.fulfill({ status: 200, headers: {'access-control-allow-origin': '*', 'content-type': mime[path.extname(f)] || 'application/octet-stream'}, body: fs.readFileSync(f) });
    console.log('[pyodide miss]', name); return route.fulfill({status: 404, body: ''});
  });
  await ctx.route('https://accounts.google.com/gsi/client', route => route.fulfill({ status: 200, contentType: 'text/javascript', body: `
    window.google={accounts:{oauth2:{initTokenClient:(c)=>({requestAccessToken:()=>setTimeout(()=>c.callback({access_token:'fake-token',expires_in:3600}),50)})}}};` }));
  await ctx.route('https://wasm.marimo.app/pyodide-lock.json**', route => route.fulfill({ status: 200, headers: {'access-control-allow-origin': '*'}, contentType: 'application/json', body: fs.readFileSync(PYO + '/pyodide-lock-marimo.json') }));
  await ctx.route('https://wasm.marimo.app/**', route => {
    const name = route.request().url().split('wasm.marimo.app/')[1].split('?')[0];
    const f0 = name === 'pyodide-lock.json' ? 'pyodide-lock-marimo.json' : name;
    const f = path.join(PYO, f0);
    if (name && fs.existsSync(f) && !fs.statSync(f).isDirectory()) return route.fulfill({ status: 200, headers: {'access-control-allow-origin': '*', 'content-type': mime[path.extname(f)] || 'application/octet-stream'}, body: fs.readFileSync(f) });
    console.log('[wasm.marimo.app miss]', name); return route.fulfill({status: 404, body: ''});
  });
  await ctx.route(/^https:\/\/(pypi\.org|files\.pythonhosted\.org)\//, async route => {
    const r = await fetch(route.request().url(), { headers: { accept: route.request().headers()['accept'] || '*/*' } });
    const body = Buffer.from(await r.arrayBuffer());
    route.fulfill({ status: r.status, headers: { 'access-control-allow-origin': '*', 'content-type': r.headers.get('content-type') || 'application/octet-stream' }, body });
  });
  const cors = {'access-control-allow-origin': '*', 'access-control-allow-headers': '*'};
  await ctx.route('https://www.googleapis.com/drive/v3/files**', route => {
    apiLog.push('drive ' + decodeURIComponent(new URL(route.request().url()).searchParams.get('q')));
    if (route.request().method() === 'OPTIONS') return route.fulfill({status: 204, headers: cors});
    route.fulfill({ status: 200, headers: cors, contentType: 'application/json', body: JSON.stringify({ files: process.env.FAIL ? [] : [{ id: (decodeURIComponent(new URL(route.request().url()).searchParams.get('q')).includes('2025') ? 'BOOK25' : 'BOOK1') }] }) });
  });
  await ctx.route('https://sheets.googleapis.com/v4/spreadsheets/**', route => {
    const u = new URL(route.request().url());
    const sheets = u.pathname.includes('BOOK25') ? sheets25 : sheets26;
    if (route.request().method() === 'OPTIONS') return route.fulfill({status: 204, headers: cors});
    if (route.request().headers()['authorization'] !== 'Bearer fake-token') return route.fulfill({status: 401, headers: cors, body: '{}'});
    if (u.pathname.endsWith('/values:batchGet')) {
      const ranges = u.searchParams.getAll('ranges').map(r => r.replace(/^'|'$/g, '').replace(/''/g, "'"));
      apiLog.push('batchGet ' + ranges.join(',') + ' ' + u.searchParams.get('valueRenderOption'));
      return route.fulfill({ status: 200, headers: cors, contentType: 'application/json', body: JSON.stringify({ valueRanges: ranges.map(r => ({ range: r, values: sheets[r] || [] })) }) });
    }
    apiLog.push('meta');
    route.fulfill({ status: 200, headers: cors, contentType: 'application/json', body: JSON.stringify({ sheets: Object.keys(sheets).map(t => ({ properties: { title: t } })) }) });
  });
  page.on('response', r => { if (r.status() >= 400) console.log('[http]', r.status(), r.request().method(), r.url().slice(0,150)); });
  page.on('requestfailed', r => console.log('[reqfailed]', r.url().slice(0,150), r.failure().errorText));
  await page.goto(`http://127.0.0.1:${process.env.PORT}/${page_}/`);
  await page.waitForSelector('#findash-signin button', { timeout: 120000 }).catch(async e => { await page.screenshot({path: OUT + '/stuck.png'}); console.log('STUCK', (await page.innerText('body')).slice(0,300)); throw e; });
  console.log('sign-in screen shown');
  await page.screenshot({ path: `${OUT}/${page_}-signin.png` });
  await page.click('#findash-signin button');
  const t0 = Date.now();
  try {
    await page.waitForSelector('.terminal', { timeout: 600000 });
    console.log('terminal rendered after', (Date.now() - t0) / 1000, 's');
    await page.waitForTimeout(4000);
  } catch (e) { console.log('NO TERMINAL', String(e).slice(0, 200)); }
  if (process.env.CLICK) {
    const chip = page.locator('marimo-anywidget').first().locator('button.chip', { hasText: process.env.CLICK }).first();
    console.log('chip count', await page.locator('button.chip').count());
    await chip.click({ timeout: 10000 }).catch(e => console.log('click failed', String(e).slice(0,150)));
    await page.waitForTimeout(5000);
    console.log('after click:', (await page.innerText('body')).match(/CASH & SAVINGS · [^|]{0,80}/g));
  }
  const body0 = await page.innerText('body');
  console.log('ERRORS in page text:', (body0.match(/(Traceback|Could not load|Error:|NameError|KeyError|marimo-error)[^\n]{0,120}/g) || []).join(' || ') || 'none');
  console.log('sections:', (body0.match(/^\d · [^\n]+/gm) || []).join(' / '));
  if (page_ === 'spending') {
    const txt = async () => (await page.innerText('body'));
    const pick = (t, re) => (t.match(re) || ['(none)'])[0].replace(/\n+/g, ' ').slice(0, 160);
    console.log('across the years present:', /4 · ACROSS THE YEARS/.test(body0));
    console.log('repeating:', pick(body0, /3 · REPEATING[^]{0,400}/));
    // search
    await page.getByPlaceholder('Search description or category').fill('market');
    await page.waitForTimeout(7000);
    let t = await txt();
    console.log('search "market":', pick(t, /\d+ (expenses )?(match|found)[^\n]*/i), '|', pick(t, /5 · BROWSE[^]{0,300}/));
    // untick one-offs
    await page.getByLabel('Include one-offs in the charts').uncheck().catch(e => console.log('uncheck failed', String(e).slice(0,100)));
    await page.waitForTimeout(6000);
    t = await txt();
    console.log('unticked:', pick(t, /one-offs (counted|left out)[^\n]*/i));
    // year dropdown in browse
    const sels = page.locator('select');
    console.log('selects', await sels.count(), await sels.evaluateAll(els => els.map(e => [...e.options].map(o => o.text).slice(0,5).join('/'))));
    await page.screenshot({ path: `${OUT}/spending-after.png`, fullPage: true });
  }
  await page.screenshot({ path: `${OUT}/${page_}.png`, fullPage: true });
  console.log('text:', (await page.innerText('body')).slice(0, 700).replace(/\n+/g, ' | '));
  console.log('api:', apiLog.join('\n     '));
  await browser.close(); server.close();
})();
