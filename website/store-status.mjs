// Public catalog data only. No Partner Center credentials or visitor data.
const id = '9NLNQMSBPKJ3';
const key = 'kr:' + id;
const catalog = 'https://displaycatalog.mp.microsoft.com/v7.0/products?bigIds=' + id + '&market=KR&languages=ko-kr';
const installer = 'https://get.microsoft.com/installer/download/' + id + '?referrer=appbadge';
const listing = 'https://apps.microsoft.com/detail/' + id + '?hl=ko-KR&gl=KR';
const releases = 'https://github.com/wakdgoTek/tft-round-review/releases/';
const maxAge = 15 * 60;

function freeOffer({ Sku, Availabilities }) {
  return Sku?.SkuType === 'full' && Sku.Properties?.IsTrial === false &&
    Availabilities?.some(a => {
      const price = a.OrderManagementData?.Price;
      return a.Markets?.includes('KR') && a.Actions?.includes('Purchase') &&
        price?.CurrencyCode === 'KRW' && price.ListPrice === 0 && price.MSRP === 0 && price.IsPIRequired === false;
    }) === true;
}

export function isFreeProduct(product) {
  if (product?.ProductId !== id || product.ProductType !== 'Application' ||
      product.Properties?.PackageIdentityName !== 'HexNote.255526932DAE1' ||
      !product.LocalizedProperties?.some(p => p.ProductTitle === '헥스노트' && p.PublisherName === 'HexNote')) return false;
  return product.DisplaySkuAvailabilities?.some(freeOffer) === true;
}

function validVersion(value) {
  return typeof value === 'string' && /^(0|[1-9]\d{0,4})(\.(0|[1-9]\d{0,4})){2}$/.test(value) &&
    value.split('.').every(component => Number(component) <= 65535);
}

// Mirror store.prepare.plan. Multiple x64 versions during rollout are ambiguous.
function packageInfo(product) {
  const packages = product.DisplaySkuAvailabilities.filter(freeOffer)
    .flatMap(offer => offer.Sku.Properties.Packages ?? [])
    .filter(pkg => pkg?.Architectures?.includes('x64'));
  if (!packages.length || new Set(packages.map(pkg => pkg.PackageFullName)).size !== 1) return {};
  const {PackageFullName, MaxDownloadSizeInBytes} = packages[0];
  const match = /^HexNote\.255526932DAE1_([1-9]\d{0,4})\.(\d{1,5})\.(\d{1,5})\.0_x64__sm52p2jxd8ep0$/.exec(PackageFullName);
  if (!match || Number(match[1]) > 65535) return {};
  const packageVersion = PackageFullName.split('_')[1];
  // The first manually published package predated the automatic version mapping.
  const storeVersion = packageVersion === '1.0.0.0' ? '0.38.0' : [Number(match[1])-1, match[2], match[3]].join('.');
  if (!validVersion(storeVersion)) return {};
  const downloadBytes = Number.isSafeInteger(MaxDownloadSizeInBytes) && MaxDownloadSizeInBytes > 0
    ? MaxDownloadSizeInBytes : null;
  return { packageVersion, storeVersion, downloadBytes };
}

async function latestRelease(send) {
  // Read the tag only. Never follow a release URL or use it as a download target.
  const res = await send(releases + 'latest', {
    method: 'HEAD', redirect: 'manual', signal: AbortSignal.timeout(6000),
    headers: { 'User-Agent': 'HexNote-store-status', 'Cache-Control': 'no-cache' }
  });
  const location = res.headers.get('location');
  const prefix = releases + 'tag/v';
  if (res.status !== 302 || !location?.startsWith(prefix)) return null;
  const tag = location.slice(prefix.length);
  return validVersion(tag) ? tag : null;
}

async function checkStore(send) {
  const response = await send(catalog, { redirect: 'manual', signal: AbortSignal.timeout(10000) });
  if (response.status !== 200) return { state: 'catalog-error' };
  const { Products } = await response.json();
  if (!Array.isArray(Products)) return { state: 'catalog-error' };
  if (!Products.length) return { state: 'pending' };
  const product = Products.find(isFreeProduct);
  if (!product) return { state: 'unverified' };
  return { state: await checkInstaller(send), ...packageInfo(product) };
}

async function checkInstaller(send) {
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

export async function probe(send = fetch) {
  return (await checkStore(send)).state;
}

export async function refresh(env, send = fetch) {
  const checkedAt = Date.now();
  const [store, latestVersion] = await Promise.all([
    checkStore(send).catch(() => ({ state: 'check-error' })),
    latestRelease(send).catch(() => null)
  ]);
  await env.STORE_STATUS.put(key, JSON.stringify({ id, ...store, latestVersion, checkedAt }), { expirationTtl: maxAge });
  return store.state;
}

export default {
  async scheduled(event, env) {
    console.log('Korean Store check', await refresh(env));
  },
  async fetch(request, env) {
    const path = new URL(request.url).pathname;
    const download = path === '/download/windows';
    if (!download && path !== '/api/store-status') return env.ASSETS.fetch(request);
    if (request.method !== 'GET' && !(download && request.method === 'HEAD')) {
      return new Response(null, { status: 405, headers: { Allow: download ? 'GET, HEAD' : 'GET' } });
    }
    const data = await env.STORE_STATUS.get(key, { type: 'json', cacheTtl: 60 }).catch(() => null);
    const age = Date.now() - data?.checkedAt;
    const fresh = data?.id === id && age >= 0 && age < maxAge * 1000;
    const ready = fresh && data.state === 'ready';
    if (download) {
      // Keep the publisher's signed file intact. Never substitute an unsigned build,
      // even if the status check is stale, offline or the visitor has disabled JS.
      return new Response(null, { status: 302, headers: {
        Location: ready ? installer : listing, 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'
      } });
    }
    const storeVersion = fresh && validVersion(data.storeVersion) ? data.storeVersion : null;
    const latestVersion = fresh && validVersion(data.latestVersion) ? data.latestVersion : null;
    return Response.json({ id, ready, storeVersion, latestVersion,
      packageVersion: storeVersion ? data.packageVersion : null,
      downloadBytes: storeVersion ? data.downloadBytes : null,
      upToDate: storeVersion && latestVersion ? storeVersion === latestVersion : null,
      state: fresh ? data.state : 'unknown', checkedAt: fresh ? data.checkedAt : null },
      { headers: { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' } });
  }
};
