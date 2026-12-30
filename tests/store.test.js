const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const docs = file => readFileSync(path.join(__dirname, '../docs', file), 'utf8');
const source = docs('store.js');
const available = { id: '9NLNQMSBPKJ3', state: 'ready', ready: true };
const download = 'https://app.hexnote.workers.dev/download/windows';
const listing = 'https://apps.microsoft.com/detail/9NLNQMSBPKJ3?hl=ko-KR&gl=KR';

test('search engines see the HexNote site name and the canonical homepage without JS', () => {
  const home = docs('index.html').split('</head>')[0];
  const sites = [...home.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)]
    .map(m => JSON.parse(m[1])).filter(s => s['@type'] === 'WebSite');
  assert.equal(sites.length, 1);
  assert.equal(sites[0]['@context'], 'https://schema.org');
  assert.equal(sites[0].name, '헥스노트');
  assert.equal(sites[0].alternateName, 'HexNote');
  assert.equal(sites[0].url, new URL('/', download).href);
  assert.ok(home.includes('<link rel="canonical" href="' + sites[0].url + '">'));
  assert.match(home, /name="google-site-verification" content="[^"]+"/);
});

test('every public page uses the same crawlable crown as the Windows app', () => {
  const asset = name => readFileSync(path.join(__dirname, '../docs', name));
  const png = asset('favicon.png');
  const ico = asset('favicon.ico');
  assert.ok(ico.equals(readFileSync(path.join(__dirname, '../TFT-Round-Review.ico'))));
  assert.ok(ico.includes(png));
  assert.equal(png.readUInt32BE(0), 0x89504e47);
  assert.equal(png.readUInt32BE(16), 128);
  assert.equal(png.readUInt32BE(20), 128);
  for (const page of ['index.html', 'policy.html', 'review.html']) {
    const head = docs(page).split('</head>')[0];
    assert.match(head, /property="og:site_name" content="헥스노트"/);
    assert.match(head, /rel="icon" href="\.\/favicon\.png" type="image\/png" sizes="128x128"/);
  }
  assert.match(docs('_redirects'), /^\/app\.ico \/favicon\.ico 301/m);
});

async function simulate(data) {
  const links = [0,1].map(() => {
    const fields = { '[data-label]': {}, '.file-type': {} };
    return { href: download, querySelector: key => fields[key] };
  });
  const status = {}, version = {}, directVersion = {};
  let tick, wake;
  const document = {
    querySelector: s => ({'[data-install-status]':status, '[data-store-version]':version, '[data-direct-version]':directVersion})[s] || null,
    querySelectorAll: s => s === '[data-installer]' ? links : [],
    addEventListener(event, f) { assert.equal(event, 'visibilitychange'); wake = f; }
  };
  const requests = [];
  vm.runInNewContext(source, {
    document, AbortSignal,
    setInterval(f, period) { tick = f; assert.equal(period, 300000); },
    fetch: async url => {
      requests.push(url);
      if (data instanceof Error) throw data;
      return { ok: true, json: async () => data };
    }
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(requests, ['/api/store-status']);
  return { links, status, version, directVersion, requests, wake, document, refresh: async next => { data = next; await tick(); } };
}

test('standalone is first and clearly labelled in both sections with a separate signed option even without JS', () => {
  const html = docs('index.html');
  assert.deepEqual([...html.matchAll(/<a class="button (primary|secondary)" data-(direct|installer) /g)].map(m => m.slice(1)),
    [['primary','direct'], ['secondary','installer'], ['primary','direct'], ['secondary','installer']]);
  const buttons = [...html.matchAll(/<a [^>]*data-installer[^>]*href="([^"]+)"/g)];
  assert.deepEqual(buttons.map(m=>m[1]), [download, download]);
  const direct = [...html.matchAll(/<a [^>]*data-direct aria-describedby="([^"]+)" href="([^"]+)"/g)];
  assert.deepEqual(direct.map(m => m[2]), [download, download].map(url => url.replace('/windows','/classic')));
  for (const [,id] of direct) {
    assert.ok(html.includes('<small id="' + id + '">공인 서명 없음 · Windows 경고 가능</small>'));
  }
  assert.match(html, /<details class="other-downloads">[\s\S]*공인 서명[\s\S]*download\/portable[\s\S]*<\/details>/);
  const redirects = docs('_redirects');
  assert.doesNotMatch(redirects, /^\/download\/windows\s/m);
  assert.match(redirects, /^\/download\/classic .*\/HexNote-Setup\.exe 302/m);
  assert.match(redirects, /^\/download\/portable .*\/TFT-Round-Review\.exe 302/m);
});

test('untrusted, offline or pending status never offers the unsigned file as a substitute', async () => {
  const page = await simulate(available);
  for (const value of [null, {}, new Error(), { ...available, ready: false },
    { ...available, state: 'pending' }, { ...available, id: '9TEST1234567' }]) {
    await page.refresh(value);
    for (const link of page.links) {
      assert.equal(link.href, listing);
      assert.equal(link.querySelector('.file-type').hidden, true);
    }
  }
  await page.refresh({ ...available, href: 'https://invalid.example/' });
  assert.match(page.status.textContent, /Microsoft 서명/);
  for (const link of page.links) {
    assert.equal(link.href, download);
    assert.equal(link.querySelector('.file-type').hidden, false);
  }
});

test('hidden tabs wait for visibility before updating', async () => {
  const page = await simulate({});
  page.document.hidden = true;
  await page.refresh(available);
  assert.equal(page.requests.length, 1);
  page.document.hidden = false;
  await page.wake();
  assert.equal(page.requests.length, 2);
  assert.equal(page.links[0].href, download);
});

test('only matching versions receive the latest label and the page recovers without reloading', async () => {
  const current = { ...available, latestVersion:'0.80.6', storeVersion:'0.80.6', upToDate:true, downloadBytes:92651520 };
  const page = await simulate(current);
  assert.equal(page.version.textContent, '최신 v0.80.6');
  assert.match(page.status.textContent, /88.4MB/);
  await page.refresh({...current, latestVersion:'0.80.7', upToDate:false});
  assert.equal(page.directVersion.textContent, '독립판 v0.80.7');
  assert.equal(page.version.textContent, '스토어 v0.80.6');
  assert.match(page.status.textContent, /v0\.80\.7/);
  assert.equal(page.links[0].href, download);
  await page.refresh(new Error('offline'));
  assert.equal(page.directVersion.textContent, '최신 독립판');
  assert.equal(page.version.textContent, 'Microsoft Store 제공');
  await page.refresh({...current, latestVersion:'<script>'});
  assert.equal(page.directVersion.textContent, '최신 독립판');
  await page.refresh({...current, latestVersion:'0.80.7', storeVersion:'0.80.7'});
  assert.equal(page.version.textContent, '최신 v0.80.7');
});
