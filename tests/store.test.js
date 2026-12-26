const test = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = readFileSync(path.join(__dirname, '../docs/store.js'), 'utf8');
const available = { id: '9NLNQMSBPKJ3', state: 'ready', ready: true };

async function simulate(data) {
  const images = [], slots = {};
  const top = { replaceWith(el) { slots.top = el; } };
  const setup = {
    className: 'button primary',
    before(el) { slots.bottom = el; },
    cloneNode() { return { ...this, childNodes: ['icon', 'Windows 설치 파일'] }; },
    replaceChildren(...children) { this.children = children; }
  };
  const fields = {
    '.actions .primary': top, '.download-options .primary': setup,
    '.download-note': { textContent: '설치 전 보안 안내 · 친구 베타 테스트' },
    '.download-options small': { textContent: '서명 안내' },
    '#install-guide': { textContent: '설치 안내' }, '#update-guide': { textContent: 'GitHub' }
  };
  let tick, wake;
  const document = {
    querySelector: s => fields[s],
    createElement: () => ({
      replaceWith(el) { slots.top = el; },
      replaceChildren(img) { this.img = img; }, remove() { delete slots.bottom; }
    }),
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
    },
    Image: class { constructor() { images.push(this); } }
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(requests, ['/api/store-status']);
  return { slots, fields, setup, top, images, requests, wake, document,
    refresh: async next => { data = next; await tick(); } };
}

test('unavailable or untrusted status keeps classic downloads', async () => {
  for (const data of [null, {}, new Error(), { ...available, ready: false },
    { ...available, state: 'pending' }, { ...available, id: '9TEST1234567' }]) {
    const { slots, images } = await simulate(data);
    assert.deepEqual(slots, {});
    assert.equal(images.length, 0);
  }
});

test('open page can switch on and off, preserves beta and EXE fallback even on badge failure', async () => {
  const s = await simulate({state: 'pending'});
  await s.refresh({ ...available, href: 'https://invalid.example/' });
  for (const link of [s.slots.top, s.slots.bottom]) {
    assert.equal(link.href, 'https://get.microsoft.com/installer/download/9NLNQMSBPKJ3?referrer=appbadge');
    assert.match(link.textContent, /Microsoft Store/);
  }
  assert.equal(s.images.length, 2);
  assert.equal(s.images[0].src, 'https://get.microsoft.com/images/ko%20dark.svg');
  s.images[0].onload();
  assert.equal(s.slots.top.img, s.images[0]);
  assert.equal(s.setup.className, 'classic-setup');
  assert.match(s.fields['.download-note'].textContent, /친구 베타 테스트/);
  assert.match(s.fields['.download-options small'].textContent, /GitHub 배포 EXE/);
  assert.match(s.fields['#update-guide'].textContent, /Microsoft Store/);
  await s.refresh(available);
  assert.equal(s.images.length, 2);
  await s.refresh(new Error('offline'));
  assert.equal(s.slots.top, s.top);
  assert.equal(s.slots.bottom, undefined);
  assert.deepEqual(s.setup.children, ['icon', 'Windows 설치 파일']);
  assert.equal(s.fields['#update-guide'].textContent, 'GitHub');
  assert.equal(s.fields['.download-options small'].textContent, '서명 안내');
});

test('hidden tabs wait for visibility before updating', async () => {
  const s = await simulate({});
  s.document.hidden = true;
  await s.refresh(available);
  assert.equal(s.requests.length, 1);
  s.document.hidden = false;
  await s.wake();
  assert.equal(s.requests.length, 2);
  assert.ok(s.slots.top);
});
