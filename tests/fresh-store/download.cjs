// Only run on a disposable Actions VM. Keep browser download checks and normal
// download folder. Connect to a dedicated profile so automation does not set
// launch switches that change SmartScreen or disable background networking.
const { chromium } = require('playwright-core');
const { spawn } = require('node:child_process');
const { existsSync, readFileSync, readdirSync, statSync } = require('node:fs');
const { join } = require('node:path');
const { setTimeout: wait } = require('node:timers/promises');
const assert = require('node:assert/strict');
const home = 'https://app.hexnote.workers.dev/';
const ms = 'https://get.microsoft.com/installer/download/9NLNQMSBPKJ3';
const standalone = process.argv.includes('--standalone');
const client = process.env.DOWNLOAD_BROWSER || 'chrome';
const clients = {
  chrome: {name: 'Google Chrome', path: 'Google/Chrome/Application/chrome.exe', history: 'chrome://downloads/'},
  edge: {name: 'Edge', path: 'Microsoft/Edge/Application/msedge.exe', history: 'edge://downloads/all'}
};
const source = standalone ? 'https://github.com/wakdgoTek/tft-round-review/releases/latest/download/HexNote-Setup.exe' : ms;
const route = home + (standalone ? 'download/classic' : 'download/windows');
const downloads = join(process.env.USERPROFILE, 'Downloads');

async function check() {
  assert.equal(process.env.RUNNER_ENVIRONMENT, 'github-hosted');
  assert.ok(Object.hasOwn(clients,client));
  const {name,path,history: downloadsPage} = clients[client];
  const executable = [process.env.ProgramFiles, process.env['ProgramFiles(x86)'], process.env.LOCALAPPDATA]
    .filter(Boolean).map(base => join(base, path)).find(existsSync);
  assert.ok(executable, name + ' is not installed');
  const profile = join(process.env.RUNNER_TEMP, 'fresh-hexnote-' + client);
  assert(!existsSync(profile));
  const portFile = join(profile, 'DevToolsActivePort');
  const child = spawn(executable, ['--user-data-dir=' + profile, '--no-first-run',
    '--no-default-browser-check', '--remote-debugging-port=0', 'about:blank'], {stdio:'ignore'});
  child.unref();
  for (let i = 0; i < 100 && !existsSync(portFile); i++) await wait(250);
  const port = Number(readFileSync(portFile, 'utf8').split('\n')[0]);
  const browser = await chromium.connectOverCDP('http://127.0.0.1:' + port, { noDefaults: true });
  const context = browser.contexts()[0];
  const page = await context.newPage();
  if (client === 'chrome') {
    await page.goto('chrome://settings/security');
    await wait(1800);
    const security = await page.locator('body').ariaSnapshot({timeout:5000});
    const radios = security.split('\n').filter(s=>/radio .*protection/i.test(s));
    console.log('Safe Browsing UI:',redact(radios.join(' ') || 'not readable'));
    assert(!radios.some(s=>/No protection/i.test(s) && s.includes('[checked]')), 'Safe Browsing is off on this image');
  }
  const seen = [];
  page.on('request', r => {
    if (r.url().startsWith(source)) seen.push(r.url());
  });
  page.on('response', resp => {
    if (resp.url().startsWith(source) || resp.url() === route)
      console.log('download HTTP', resp.status(), new URL(resp.url()).hostname);
  });
  await page.goto(home, { waitUntil:'domcontentloaded', timeout:30000 });
  await page.waitForLoadState('networkidle', { timeout:15000 }).catch(()=>{});
  const link = page.locator(standalone ? 'a[data-direct]' : 'a[data-installer]').first();
  console.log(name, browser.version(), 'site:', await page.locator('[data-install-status]').innerText());
  assert.equal(await link.getAttribute('href'), route);
  if (standalone) assert(await link.evaluate(e=>e.classList.contains('primary')));
  const before = new Set(readdirSync(downloads));
  await link.click({noWaitAfter:true, timeout:15000});
  let history;
  for (let i=0; i<(standalone ? 240 : 60); i++) {
    const added = readdirSync(downloads).filter(f=>!before.has(f) && /\.exe$/i.test(f));
    if (added.length === 1) {
      assert(seen.length, 'Missing expected download source');
      if (standalone) assert.equal(added[0], 'HexNote-Setup.exe');
      console.log(name, 'saved EXE without confirmation. No Keep or Run anyway action used.');
      await wait(1500);
      return;
    }
    if (i === 40 || i === 239 || (!standalone && i === 59)) {
      // Browsers render download warnings inside a shadow tree. Observe the
      // visible UI only. Never click a confirmation or open a partial download.
      const pending = readdirSync(downloads).filter(f=>!before.has(f));
      for (const file of pending) {
        const info = statSync(join(downloads, file), {throwIfNoEntry:false});
        if (info) console.log('Download extension and bytes',file.split('.').pop(),info.size);
      }
      if (!history) {
        history = await context.newPage();
        await history.goto(downloadsPage);
        await wait(1800);
      }
      const view = await history.locator('body').ariaSnapshot({timeout:5000});
      const messages = view.split('\n').filter(line =>
        /HexNote|\.exe|commonly|trust|[Ss]mart[Ss]creen|blocked|[Vv]irus|discard|dangerous|unsafe|[Ff]ailed|[Kk]eep|network error/i.test(line));
      console.log('Downloads status:', redact(messages.join(' ') || view));
      if (/not commonly|n.t commonly|make sure you trust|blocked|unsafe|dangerous|could harm|virus detected|suspicious|unverified download|uncommon download/i.test(view))
        throw Error(name + ' requires a security decision. No warning was dismissed.');
    }
    await wait(500);
  }
  console.log('New download file extensions', readdirSync(downloads).filter(f=>!before.has(f)).map(f=>f.split('.').pop()));
  throw Error('No EXE saved by ' + name + '. Check for blocked download, network or permission errors.');
}

function redact(message) {
  return message.replace(/https?:\/\/\S+/gi, '[URL]').replace(/\s+/g, ' ').slice(0,500);
}
check().then(()=>process.exit(0), err=>{console.error(redact(err.message));process.exit(1);});
