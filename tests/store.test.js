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
  const status = {};
  let tick, wake;
  const document = {
    querySelector: s => s === '[data-install-status]' ? status : null,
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
  return { links, status, requests, wake, document, refresh: async next => { data = next; await tick(); } };
}

test('both defaults use the signed route without JS and unsigned choices stay separate', () => {
  const html = docs('index.html');
  const buttons = [...html.matchAll(/<a [^>]*data-installer[^>]*href="([^"]+)"/g)];
  assert.deepEqual(buttons.map(m=>m[1]), [download, download]);
  assert.match(html, /<details class="other-downloads">[\s\S]*공인 서명[\s\S]*download\/classic[\s\S]*download\/portable[\s\S]*<\/details>/);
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
