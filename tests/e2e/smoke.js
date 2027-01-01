// Checks the local Playwright setup: launches the bundled headless Chromium, loads a
// page from a local server (localStorage needs a real origin, as the dashboards use)
// and runs a script on it. Run: npm run smoke
const { chromium } = require('playwright');
const http = require('http');

const html = '<!doctype html><p id="p">hello</p>';
const server = http.createServer((req, res) => {
  res.writeHead(200, { 'content-type': 'text/html' });
  res.end(html);
});

(async () => {
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const { port } = server.address();
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await page.goto(`http://127.0.0.1:${port}/`);
    const text = await page.textContent('#p');
    await page.evaluate(() => localStorage.setItem('smoke', '1'));
    const stored = await page.evaluate(() => localStorage.getItem('smoke'));
    if (text !== 'hello' || stored !== '1') throw new Error(`unexpected: ${text}, ${stored}`);
    console.log(`smoke ok: Chromium ${browser.version()}`);
  } finally {
    await browser.close();
    server.close();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
