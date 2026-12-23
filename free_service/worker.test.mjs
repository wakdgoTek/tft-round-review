import assert from 'node:assert/strict';
import test from 'node:test';
import worker from './worker.mjs';

const base = 'https://test.example';
const query = {riotId: 'Sample#KR1', platform: 'KR', count: 20};
const player = 'sample_account_puuid';
const productionKey = 'server-only-key';
const approval = {
  TFT_PUBLIC_HISTORY_APPROVED: '1',
  TFT_RIOT_PRODUCTION_KEY: productionKey,
  LOOKUP_LIMIT: {limit: async () => ({success: true})},
};

function history(env, payload = query) {
  const request = new Request(base + '/api/v1/history', {
    method: 'POST', headers: {'Content-Type': 'application/json', 'CF-Connecting-IP': '192.0.2.1'},
    body: JSON.stringify(payload),
  });
  return worker.fetch(request, env);
}

test('history requires approval and refuses extra credentials or invalid platforms', async t => {
  const riot = t.mock.method(globalThis, 'fetch', async () => { throw new Error('unexpected fetch'); });
  assert.equal((await history({})).status, 503);
  assert.equal((await history(approval, {...query, riotKey: 'private'})).status, 400);
  assert.equal((await history(approval, {...query, platform: ['KR']})).status, 400);
  const blocked = {limit: async ({key}) => ({success: key !== '192.0.2.1'})};
  const response = await history({...approval, LOOKUP_LIMIT: blocked});
  assert.equal(response.status, 429);
  assert.equal(response.headers.get('Retry-After'), '60');
  assert.equal(riot.mock.callCount(), 0);
});

test('keyless history only sends approved matches and fields for the selected player', async t => {
  let details = 0;
  const riot = t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(new URL(url).origin, 'https://asia.api.riotgames.com');
    assert.equal(options.headers['X-Riot-Token'], productionKey);
    assert.equal(options.redirect, 'error');
    if (url.includes('/accounts/by-riot-id/')) {
      assert.match(url, /\/Sample\/KR1$/);
      return Response.json({puuid: player, gameName: 'Sample', tagLine: 'KR1'});
    }
    if (url.includes('/ids?')) {
      assert.equal(new URL(url).searchParams.get('count'), '10');
      return Response.json(['NA1_1', ...Array.from({length: 11}, (_, i) => 'KR_' + (i + 1))]);
    }
    details += 1;
    const id = Number(url.split('_').at(-1));
    if (id === 4) return new Response(null, {status: 404});
    return Response.json({
      metadata: {participants: [player, 'other_player']},
      info: {
        queue_id: id === 2 ? 0 : 1100, game_version: 'Version 19.2.0', unrequested: 'private-field',
        participants: [
          {puuid: 'other_player', units: [{character_id: 'hidden-unit'}]},
          {puuid: player, placement: 2, units: [{character_id: 'TFT_example', tier: 2, itemNames: ['TFT_Item']}]},
        ],
      },
    });
  });
  const response = await history(approval);
  assert.equal(response.status, 200);
  const wire = await response.text();
  for (const value of [player, productionKey, 'other_player', 'hidden-unit', 'private-field']) assert.ok(!wire.includes(value));
  const result = JSON.parse(wire);
  assert.equal(result.format, 'completed-tft-v1');
  assert.deepEqual(result.matches.map(match => match.id), ['KR_1', 'KR_3', 'KR_5', 'KR_6', 'KR_7', 'KR_8', 'KR_9', 'KR_10']);
  assert.match(result.matches[0].reviewRef, /^[a-f0-9]{64}$/);
  assert.equal(result.matches[0].player.units[0].character_id, 'TFT_example');
  assert.equal(riot.mock.callCount(), 12);
  assert.equal(details, 10);
});

test('tiers reads only published platform snapshots after approval', async () => {
  const calls = [];
  const snapshot = {platform: 'KR', patches: {'19.2': {matches: 70}}};
  const env = {TFT_META: {get: async key => { calls.push(key); return JSON.stringify(snapshot); }}};
  function request(path, vars = {}) {
    return worker.fetch(new Request(base + path), {...env, ...vars});
  }
  assert.equal((await (await request('/api/v1/tiers?platform=KR')).json()).sampling, false);
  assert.equal(calls.length, 0);
  const approved = {TFT_SHARED_TIERS_APPROVED: '1'};
  assert.deepEqual(await (await request('/api/v1/tiers?platform=KR', approved)).json(), snapshot);
  assert.equal((await (await request('/api/v1/tiers?platform=JP1', approved)).json()).sampling, false);
  assert.equal((await request('/api/v1/tiers?platform=collector%3Asqlite-gzip', approved)).status, 400);
  assert.deepEqual(calls, ['tiers:KR']);
});
