// Only run on a disposable Actions VM. Keep Edge's download checks and normal
// download folder. Connect to a dedicated profile so automation does not set
// launch switches that change SmartScreen or disable background networking.
const { chromium } = require('playwright-core');
const { spawn } = require('node:child_process');
const { existsSync, readFileSync, readdirSync } = require('node:fs');
const { join } = require('node:path');
const { setTimeout: wait } = require('node:timers/promises');
const assert = require('node:assert/strict');
const home = 'https://app.hexnote.workers.dev/';
const ms = 'https://get.microsoft.com/installer/download/9NLNQMSBPKJ3';
const standalone = process.argv.includes('--standalone');
const source = standalone ? 'https://github.com/wakdgoTek/tft-round-review/releases/latest/download/HexNote-Setup.exe' : ms;
const route = home + (standalone ? 'download/classic' : 'download/windows');
const downloads = join(process.env.USERPROFILE, 'Downloads');

async function check() {
  assert.equal(process.env.RUNNER_ENVIRONMENT, 'github-hosted');
  const edge = [process.env['ProgramFiles(x86)'], process.env.ProgramFiles]
    .map(base => join(base, 'Microsoft/Edge/Application/msedge.exe')).find(existsSync);
  assert.ok(edge, 'Edge is not installed');
  const profile = join(process.env.RUNNER_TEMP, 'fresh-hexnote-edge');
  assert(!existsSync(profile));
  const portFile = join(profile, 'DevToolsActivePort');
  const child = spawn(edge, ['--user-data-dir=' + profile, '--no-first-run',
    '--no-default-browser-check', '--remote-debugging-port=0', 'about:blank'], {stdio:'ignore'});
  child.unref();
  for (let i = 0; i < 100 && !existsSync(portFile); i++) await wait(250);
  const port = Number(readFileSync(portFile, 'utf8').split('\n')[0]);
  const browser = await chromium.connectOverCDP('http://127.0.0.1:' + port, { noDefaults: true });
  const context = browser.contexts()[0];
  const page = await context.newPage();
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
  console.log('Edge', browser.version(), 'site:', await page.locator('[data-install-status]').innerText());
  assert.equal(await link.getAttribute('href'), route);
  const before = new Set(readdirSync(downloads));
  await link.click({noWaitAfter:true, timeout:15000});
  for (let i=0; i<(standalone ? 240 : 60); i++) {
    const added = readdirSync(downloads).filter(f=>!before.has(f) && /\.exe$/i.test(f));
    if (added.length === 1) {
      assert(seen.length, 'Missing expected download source');
      if (standalone) assert.equal(added[0], 'HexNote-Setup.exe');
      console.log('Edge saved EXE without confirmation. No Keep or Run anyway action used.');
      await wait(1500);
      return;
    }
    await wait(500);
  }
  console.log('New download file extensions', readdirSync(downloads).filter(f=>!before.has(f)).map(f=>f.split('.').pop()));
  const history = await context.newPage();
  await history.goto('edge://downloads/all');
  await wait(1500);
  console.log('Downloads visible text:', redact(await history.locator('body').innerText()));
  throw Error('No EXE saved by Edge. Check for blocked download, network or permission errors.');
}

function redact(message) {
  return message.replace(/https?:\/\/\S+/gi, '[URL]').replace(/\s+/g, ' ').slice(0,500);
}
check().then(()=>process.exit(0), err=>{console.error(redact(err.message));process.exit(1);});
