// Public catalog data only. No Partner Center credentials or visitor data.
const id = '9NLNQMSBPKJ3';
const key = 'kr:' + id;
const catalog = 'https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds=' + id + '&market=KR&languages=ko-kr';
const installer = 'https://get.microsoft.com/installer/download/' + id + '?referrer=appbadge';
const maxAge = 15 * 60;

export function isFreeProduct(product) {
  if (product?.ProductId !== id || product.ProductType !== 'Application' ||
      product.Properties?.PackageIdentityName !== 'HexNote.255526932DAE1' ||
      !product.LocalizedProperties?.some(p => p.ProductTitle === '헥스노트' && p.PublisherName === 'HexNote')) return false;
  return product.DisplaySkuAvailabilities?.some(({ Sku, Availabilities }) =>
    Sku?.SkuType === 'full' && Sku.Properties?.IsTrial === false &&
    Availabilities?.some(a => {
      const price = a.OrderManagementData?.Price;
      return a.Markets?.includes('KR') && a.Actions?.includes('Purchase') &&
        price?.CurrencyCode === 'KRW' && price.ListPrice === 0 && price.MSRP === 0 && price.IsPIRequired === false;
    })) === true;
}

export async function probe(send = fetch) {
  const response = await send(catalog, { redirect: 'manual', signal: AbortSignal.timeout(10000) });
  if (response.status !== 200) return 'catalog-error';
  const { Products } = await response.json();
  if (!Array.isArray(Products)) return 'catalog-error';
  if (!Products.length) return 'pending';
  if (!Products.some(isFreeProduct)) return 'unverified';

  // A Store deep link, HTML error page or badge alone is not a downloadable installer.
  const file = await send(installer, { redirect: 'manual', signal: AbortSignal.timeout(10000),
    headers: { Range: 'bytes=0-1', 'Accept-Language': 'ko-KR' } });
  try {
    if (![200, 206].includes(file.status) || !/\.exe\b/i.test(file.headers.get('content-disposition') || '') ||
        !file.body) return 'installer-unavailable';
    const reader = file.body.getReader();
    try {
      let i = 0;
      const magic = [0x4d, 0x5a];
      while (i < magic.length) {
        const chunk = await reader.read();
        if (chunk.done) return 'installer-unavailable';
        for (const byte of chunk.value) {
          if (byte !== magic[i++]) return 'installer-unavailable';
          if (i === magic.length) return 'ready';
        }
      }
    } finally {
      await reader.cancel();
    }
  } finally {
    if (file.body && !file.body.locked) await file.body.cancel();
  }
}

export async function refresh(env, send = fetch) {
  const checkedAt = Date.now();
  const state = await probe(send).catch(() => 'check-error');
  await env.STORE_STATUS.put(key, JSON.stringify({ id, state, checkedAt }), { expirationTtl: maxAge });
  return state;
}

export default {
  async scheduled(event, env) {
    console.log('Korean Store check', await refresh(env));
  },
  async fetch(request, env) {
    if (new URL(request.url).pathname !== '/api/store-status') return env.ASSETS.fetch(request);
    if (request.method !== 'GET') return new Response(null, { status: 405, headers: { Allow: 'GET' } });
    const data = await env.STORE_STATUS.get(key, { type: 'json', cacheTtl: 60 }).catch(() => null);
    const age = Date.now() - data?.checkedAt;
    const fresh = data?.id === id && age >= 0 && age < maxAge * 1000;
    return Response.json({ id, ready: fresh && data.state === 'ready',
      state: fresh ? data.state : 'unknown', checkedAt: fresh ? data.checkedAt : null },
      { headers: { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' } });
  }
};
