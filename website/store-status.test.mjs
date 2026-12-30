import { test } from 'node:test';
import assert from 'node:assert/strict';
import worker, { refresh, probe, isFreeProduct } from './store-status.mjs';

const id = '9NLNQMSBPKJ3';
const releases = 'https://github.com/wakdgoTek/tft-round-review/releases/';
const winPackage = (version = '1.80.6.0') => ({
  PackageFullName: 'HexNote.255526932DAE1_' + version + '_x64__sm52p2jxd8ep0',
  Architectures: ['x64'], MaxDownloadSizeInBytes: 92651520
});
function fixture() {
  return { ProductId: id, ProductType: 'Application',
    Properties: { PackageIdentityName: 'HexNote.255526932DAE1' },
    LocalizedProperties: [{ ProductTitle: '헥스노트', PublisherName: 'HexNote' }],
    DisplaySkuAvailabilities: [{ Sku: { SkuType: 'full', Properties: { IsTrial: false, Packages: [winPackage()] } },
      Availabilities: [{ Actions: ['Purchase'], Markets: ['KR'], OrderManagementData: {
        Price: { CurrencyCode: 'KRW', ListPrice: 0, MSRP: 0, IsPIRequired: false }
      } }] }]
  };
}

const file = (content = 'MZ', status = 206) => new Response(content,
  { status, headers: { 'content-disposition': 'attachment; filename="HexNote Installer.exe"' } });
const send = (makeFile = file) => async (url, options) => {
  assert.equal(options.redirect, 'manual');
  if (url === releases + 'latest') {
    assert.equal(options.method, 'HEAD');
    return new Response(null, {status: 302, headers: {location: releases + 'tag/v0.80.6'}});
  }
  if (url.startsWith('https://displaycatalog.mp.microsoft.com/')) {
    assert.ok(url.includes('bigIds=' + id + '&market=KR'));
    return Response.json({ Products: [fixture()] });
  }
  assert.equal(url, 'https://get.microsoft.com/installer/download/' + id + '?referrer=appbadge');
  assert.equal(options.headers.Range, 'bytes=0-1');
  return makeFile();
};

test('KR full free offer and exact identity required', () => {
  assert.ok(isFreeProduct(fixture()));
  for (const change of [
    p => p.ProductId = '9MSMLRH6LZF3', p => p.Properties.PackageIdentityName = 'wrong',
    p => p.LocalizedProperties[0].ProductTitle = 'wrong', p => p.LocalizedProperties[0].PublisherName = 'wrong',
    (p, s) => s.Sku.Properties.IsTrial = true, (p, s) => s.Sku.SkuType = 'trial',
    (p, s, a) => a.Markets = ['US'], (p, s, a) => a.Actions = ['Details'],
    (p, s, a, price) => price.ListPrice = 1000, (p, s, a, price) => price.MSRP = 1000,
    (p, s, a, price) => price.IsPIRequired = true
  ]) {
    const p = fixture(), s = p.DisplaySkuAvailabilities[0], a = s.Availabilities[0];
    change(p, s, a, a.OrderManagementData.Price);
    assert.equal(isFreeProduct(p), false);
  }
});

test('scheduled comparison follows the public KR x64 package through release and propagation', async () => {
  let row;
  const env = { STORE_STATUS: {
    async put(k, value) { row = JSON.parse(value); },
    async get() { return row; }
  }};
  const url = 'https://app.hexnote.workers.dev/api/store-status';
  const read = async () => (await worker.fetch(new Request(url), env)).json();
  await refresh(env, send());
  const status = await read();
  assert.equal(status.upToDate, true);
  assert.equal(status.storeVersion, '0.80.6');
  assert.equal(status.latestVersion, '0.80.6');
  assert.equal(status.packageVersion, '1.80.6.0');
  assert.equal(status.downloadBytes, 92651520);
  const product = fixture();
  const packages = product.DisplaySkuAvailabilities[0].Sku.Properties.Packages;
  product.DisplaySkuAvailabilities.push({Sku: {SkuType: 'trial', Properties: {Packages: [winPackage('9.9.9.0')]}}});
  const poll = async () => {
    await refresh(env, async (url, opts) => url.includes('displaycatalog.')
      ? Response.json({ Products: [product] }) : send()(url, opts));
    return read();
  };
  packages[0] = winPackage('1.0.0.0');
  const old = await poll();
  assert.equal(old.storeVersion, '0.38.0');
  assert.equal(old.upToDate, false);
  packages.push(winPackage());
  assert.equal((await poll()).upToDate, null);
  packages.shift();
  assert.equal((await poll()).upToDate, true);
  packages[0].PackageFullName = 'Another.publisher_1.80.6.0_x64__sm52p2jxd8ep0';
  assert.equal((await poll()).storeVersion, null);
  row.checkedAt -= 901000;
  assert.equal((await read()).latestVersion, null);
});

test('GitHub outages, preview tags and redirects never change installer availability or claim latest', async () => {
  for (const url of [null, 'https://evil.example/v0.80.6', releases+'tag/v0.80.6-beta', releases+'tag/v0.80.65536']) {
    let row;
    const env = { STORE_STATUS: {
      async put(k, value) { row = JSON.parse(value); },
      async get() { return row; }
    }};
    await refresh(env, async (target, opts) => {
      if (target !== releases+'latest') return send()(target, opts);
      if (!url) throw Error('offline');
      return new Response(null, {status:302, headers:{location:url}});
    });
    const status = await (await worker.fetch(new Request('https://example.org/api/store-status'), env)).json();
    assert.equal(status.ready, true);
    assert.equal(status.latestVersion, null);
    assert.equal(status.upToDate, null);
    assert.equal(status.storeVersion, '0.80.6');
  }
});

test('installer needs binary response, never follows redirects or accepts HTML', async () => {
  assert.equal(await probe(send()), 'ready');
  assert.equal(await probe(send(() => file('MZ...', 200))), 'ready');
  for (const bad of [() => file('<html>'), () => file('M'), () => file('MZ', 302), () => new Response('MZ')]) {
    assert.equal(await probe(send(bad)), 'installer-unavailable');
  }
  assert.equal(await probe(async () => Response.json({ Products: [] })), 'pending');
  assert.equal(await probe(async () => new Response(null, {status: 503})), 'catalog-error');
});

test('only scheduler updates availability, expiry and outages disable direct downloads', async () => {
  let row, writes = 0;
  const env = { STORE_STATUS: {
    async put(k, v, options) {
      assert.equal(k, 'kr:' + id);
      assert.equal(options.expirationTtl, 900);
      row = JSON.parse(v);
      writes++;
    },
    async get() { return row; }
  } };
  const url = 'https://app.hexnote.workers.dev/api/store-status?ready=true';
  const ready = async () => (await (await worker.fetch(new Request(url), env)).json()).ready;
  assert.equal(await ready(), false);
  await refresh(env, send());
  assert.equal(await ready(), true);
  row.checkedAt -= 901000;
  assert.equal(await ready(), false);
  await refresh(env, async () => { throw Error('offline'); });
  assert.equal(await ready(), false);
  assert.equal((await worker.fetch(new Request(url, {method: 'POST'}), env)).status, 405);
  assert.equal(writes, 2);
});

test('Windows link serves only the official web installer or its listing, never a GitHub fallback', async () => {
  const target = 'https://app.hexnote.workers.dev/download/windows?next=https://invalid.example/';
  const fresh = { id, checkedAt: Date.now(), state: 'ready' };
  const check = async (record, method = 'GET') => worker.fetch(new Request(target, {method}), {
    STORE_STATUS: { async get() {
      if (record instanceof Error) throw record;
      return record;
    } }
  });
  for (const method of ['GET', 'HEAD']) {
    const response = await check(fresh, method);
    assert.equal(response.status, 302);
    assert.equal(response.headers.get('location'), 'https://get.microsoft.com/installer/download/' + id + '?referrer=appbadge');
    assert.equal(response.headers.get('cache-control'), 'no-store');
    assert.equal(response.body, null);
  }
  for (const info of [null, {}, new Error(), {...fresh, checkedAt: Date.now()-901000},
    {...fresh, id:'invalid'}, {...fresh, state:'pending'}, {...fresh, checkedAt:Date.now()+900000}]) {
    const response = await check(info);
    assert.equal(response.headers.get('location'), 'https://apps.microsoft.com/detail/' + id + '?hl=ko-KR&gl=KR');
  }
  assert.equal((await check(fresh, 'POST')).status, 405);
});
