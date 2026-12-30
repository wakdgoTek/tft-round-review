import { test } from 'node:test';
import assert from 'node:assert/strict';
import worker, { refresh, probe, isFreeProduct } from './store-status.mjs';

const id = '9NLNQMSBPKJ3';
function fixture() {
  return { ProductId: id, ProductType: 'Application',
    Properties: { PackageIdentityName: 'HexNote.255526932DAE1' },
    LocalizedProperties: [{ ProductTitle: '헥스노트', PublisherName: 'HexNote' }],
    DisplaySkuAvailabilities: [{ Sku: { SkuType: 'full', Properties: { IsTrial: false } },
      Availabilities: [{ Actions: ['Purchase'], Markets: ['KR'], OrderManagementData: {
        Price: { CurrencyCode: 'KRW', ListPrice: 0, MSRP: 0, IsPIRequired: false }
      } }] }]
  };
}

const file = (content = 'MZ', status = 206) => new Response(content,
  { status, headers: { 'content-disposition': 'attachment; filename="HexNote Installer.exe"' } });
const send = (makeFile = file) => async (url, options) => {
  assert.equal(options.redirect, 'manual');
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
