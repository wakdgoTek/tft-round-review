const REGIONS = {
  KR: 'asia', JP1: 'asia', NA1: 'americas', BR1: 'americas', LA1: 'americas', LA2: 'americas',
  EUW1: 'europe', EUN1: 'europe', TR1: 'europe', RU: 'europe',
  OC1: 'sea', SG2: 'sea', TW2: 'sea', VN2: 'sea', PH2: 'sea', TH2: 'sea',
};
const MATCH_LIMIT = 10;
const PUBLIC_QUEUES = new Set([1090, 1100]);
const JSON_HEADERS = {'Content-Type': 'application/json; charset=utf-8', 'X-Content-Type-Options': 'nosniff'};

function json(value, status = 200, headers = {}) {
  return new Response(JSON.stringify(value), {status, headers: {...JSON_HEADERS, 'Cache-Control': 'no-store', ...headers}});
}

class UpstreamError extends Error {
  constructor(status) {
    super('Riot request failed');
    this.status = status;
  }
}

async function readLookup(request) {
  if (!/^application\/json(?:\s*;|$)/i.test(request.headers.get('Content-Type') || '') || !request.body) return null;
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let length = 0;
  let body = '';
  while (true) {
    const {value, done} = await reader.read();
    if (done) break;
    length += value.byteLength;
    if (length > 2048) {
      await reader.cancel();
      return null;
    }
    body += decoder.decode(value, {stream: true});
  }
  try {
    return JSON.parse(body + decoder.decode());
  } catch {
    return null;
  }
}

function validateLookup(value) {
  if (!value || typeof value.riotId !== 'string' || typeof value.platform !== 'string' || !Object.hasOwn(REGIONS, value.platform) ||
      Object.keys(value).some(key => !['riotId', 'platform', 'count'].includes(key))) return null;
  const parts = value.riotId.split('#').map(part => part.trim());
  if (parts.length !== 2 || !parts[0] || parts[0].length > 50 || !parts[1] || parts[1].length > 16) return null;
  if (value.count !== undefined && value.count !== 10 && value.count !== 20) return null;
  return {name: parts[0], tag: parts[1], platform: value.platform};
}

async function digest(value) {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, '0')).join('');
}

async function lookupMatches({name, tag, platform}, key) {
  const host = `https://${REGIONS[platform]}.api.riotgames.com`;
  const signal = AbortSignal.timeout(12000);
  async function riot(path) {
    const response = await fetch(host + path, {headers: {'X-Riot-Token': key, Accept: 'application/json'}, redirect: 'error', signal});
    if (!response.ok) {
      await response.body?.cancel();
      throw new UpstreamError(response.status);
    }
    return await response.json();
  }

  const account = await riot(`/riot/account/v1/accounts/by-riot-id/${encodeURIComponent(name)}/${encodeURIComponent(tag)}`);
  if (typeof account.puuid !== 'string' || !/^[A-Za-z0-9_-]{8,128}$/.test(account.puuid)) throw new UpstreamError(502);
  const ids = await riot(`/tft/match/v1/matches/by-puuid/${account.puuid}/ids?count=${MATCH_LIMIT}`);
  const recent = ids.filter(id => typeof id === 'string' && /^[A-Z0-9]+_\d+$/.test(id) && id.startsWith(platform + '_')).slice(0, MATCH_LIMIT);

  async function lookupGame(id) {
    let match;
    try {
      match = await riot(`/tft/match/v1/matches/${id}`);
    } catch (error) {
      if (error instanceof UpstreamError && error.status === 404) return null;
      throw error;
    }
    const info = match.info;
    if (!info || !PUBLIC_QUEUES.has(info.queue_id)) return null;
    const player = info.participants?.find(entry => entry.puuid === account.puuid);
    if (!player) return null;
    const units = (player.units || []).slice(0, 28).map(unit => ({
      character_id: unit.character_id || unit.characterId, tier: unit.tier || unit.starLevel,
      itemNames: (unit.itemNames || unit.item_names || []).filter(item => typeof item === 'string').slice(0, 3),
    }));
    const traits = (player.traits || []).map(({name, num_units, tier_current}) => ({name, num_units, tier_current}));
    return {
      id,
      reviewRef: await digest(`${account.puuid}/${id}`),
      info: {
        game_datetime: info.game_datetime, game_length: info.game_length, queue_id: info.queue_id,
        tft_game_version: info.tft_game_version, game_version: info.game_version,
      },
      player: {
        units, traits, placement: player.placement, level: player.level, gold_left: player.gold_left,
        last_round: player.last_round, total_damage_to_players: player.total_damage_to_players,
      },
    };
  }

  const matches = [];
  for (let start = 0; start < recent.length; start += 4) {
    const batch = await Promise.all(recent.slice(start, start + 4).map(lookupGame));
    matches.push(...batch.filter(Boolean));
  }
  return {format: 'completed-tft-v1', name: account.gameName || name, tag: account.tagLine || tag, platform, matches};
}

async function history(request, env, context) {
  if (env.TFT_PUBLIC_HISTORY_APPROVED !== '1' || !env.TFT_RIOT_PRODUCTION_KEY || !env.LOOKUP_LIMIT) {
    return json({error: '공용 전적 검색을 준비 중입니다.'}, 503);
  }
  const query = validateLookup(await readLookup(request));
  if (!query) return json({error: 'Riot ID와 서버를 확인해 주세요.'}, 400);
  const key = request.headers.get('CF-Connecting-IP') || 'unattributed';
  if (!(await env.LOOKUP_LIMIT.limit({key})).success) {
    return json({error: '검색 요청이 많습니다. 잠시 뒤 다시 시도해 주세요.'}, 429, {'Retry-After': '60'});
  }

  const cache = globalThis.caches?.default;
  const hash = await digest(JSON.stringify([query.platform, query.name.toLowerCase(), query.tag.toLowerCase()]));
  const cacheKey = new Request(new URL(`/_history-cache/${hash}`, request.url));
  const saved = cache ? await cache.match(cacheKey) : null;
  if (saved) return new Response(saved.body, {headers: {...JSON_HEADERS, 'Cache-Control': 'no-store'}});
  try {
    const result = await lookupMatches(query, env.TFT_RIOT_PRODUCTION_KEY);
    if (cache && context) context.waitUntil(cache.put(cacheKey, json(result, 200, {'Cache-Control': 'public, max-age=120'})));
    return json(result);
  } catch (error) {
    if (error instanceof UpstreamError && error.status === 404) return json({error: '해당 Riot ID의 전적을 찾지 못했습니다.'}, 404);
    if (error instanceof UpstreamError && error.status === 429) {
      return json({error: 'Riot 조회 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.'}, 429, {'Retry-After': '60'});
    }
    return json({error: '지금 Riot 전적을 조회할 수 없습니다. 잠시 뒤 다시 시도해 주세요.'}, 503);
  }
}

export default {
  async fetch(request, env, context) {
    const url = new URL(request.url);
    const platforms = env.TFT_SHARED_TIERS_APPROVED === '1' && env.TFT_META
      ? (env.TFT_TIER_PLATFORMS || 'KR,NA1,EUW1').split(',').filter(platform => Object.hasOwn(REGIONS, platform)) : [];

    if (request.method === 'GET' && url.pathname === '/healthz') return json({ok: true});
    if (request.method === 'GET' && url.pathname === '/api/v1/status') {
      return json({history: env.TFT_PUBLIC_HISTORY_APPROVED === '1' && !!env.TFT_RIOT_PRODUCTION_KEY && !!env.LOOKUP_LIMIT,
        historyLimit: MATCH_LIMIT, tierPlatforms: platforms});
    }
    if (request.method === 'GET' && url.pathname === '/api/v1/tiers') {
      const platform = url.searchParams.get('platform') || 'KR';
      if (!Object.hasOwn(REGIONS, platform)) return json({error: '지원하는 서버를 선택해 주세요.'}, 400);
      const sampling = platforms.includes(platform);
      try {
        const stored = sampling ? await env.TFT_META.get(`tiers:${platform}`, {cacheTtl: 60}) : null;
        if (stored) return new Response(stored, {headers: {...JSON_HEADERS, 'Cache-Control': 'public, max-age=60'}});
      } catch {
        return json({error: '공용 티어덱을 불러올 수 없습니다.'}, 503);
      }
      return json({platform, source: 'shared', updated: null, patches: {}, sampling});
    }
    if (request.method === 'POST' && url.pathname === '/api/v1/history') return await history(request, env, context);
    return json({error: '요청 경로를 찾을 수 없습니다.'}, 404);
  },
};
