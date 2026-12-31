'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const E = require('../experiment-core.js');
const Battle = require('../battle.js');
const demo = require('../experiment-demo.json');
const catalog = require('../catalog.json');
const armory = { ...require('../armory.json'), combatRevision: require('../battle-set19.js').combatRevision };
const ctx = E.context({ catalog, armory, rulesRevision: 'test' });
const teams = E.example(ctx, demo);

test('equipment from the end screen cannot open a transfer destination before confirmation', () => {
  const piece=(unitId,row,items)=>({unitId,row,column:4,stars:2,items});
  const tank=piece('DA_Lillia19',1,['DA_InfinityEdge','DA_WarmogsArmor','DA_GargoyleStoneplate']);
  const carry=piece('DA_Varus19',4,['DA_Deathblade','DA_LastWhisper','DA_GuinsoosRageblade']);
  const foe=piece('DA_Draven19',1,['DA_Deathblade']);
  const draft=u=>E.reviewDraft({boards:{own:{units:[tank,u]},opponent:{units:[foe]}}});
  const gear=t=>E.candidates(ctx,t).filter(v=>v.kind==='gear');
  assert.deepEqual(gear(draft(carry)),[]);
  const inferred={...carry,resultItemIndex:2};
  for(const entry of [inferred,require('../hexnote-core.js').combatLoadout(inferred)]){
    const state=draft(entry);
    assert.deepEqual(state[0][1].itemIds,carry.items.slice(0,2));
    assert.deepEqual(gear(state),[]);
    assert.equal(state[0][1].slotUnverified,true);
    const [proposal]=gear(E.confirmedDraft(state));
    assert.equal(state[0][1].slotUnverified,true);
    assert.equal(proposal.id,'DA_InfinityEdge');
    assert.equal(proposal.to,1);
  }
});

test('offline sample matches rules and incomplete 4-1 never infers empty equipment', () => {
  const review = require('../demo.json'),
    copy = structuredClone(review);
  const draft = E.reviewDraft(review);
  assert.equal(draft.flat().length, 13);
  assert.equal(draft[0][0].itemIds, null);
  assert.throws(() => E.validate(ctx, draft), /장비 미확인/);
  draft[0][0].itemIds = [];
  assert.deepEqual(copy, review);
  for (const change of [
    { patch: '19.3' },
    { catalogRevision: 'old' },
    { itemRevision: 'old' },
    { traitRevision: 'old' },
    { skillRevision: 'old' },
  ])
    assert.throws(() => E.example(ctx, { ...demo, ...change }));
  assert.equal(E.compatible(ctx, { ...ctx.version, rulesRevision: 'old' }), false);
  assert.equal(
    E.context({
      catalog: { ...catalog, notes: { ...catalog.notes, patch: '19.3' } },
      armory,
      rulesRevision: 'new',
    }).valid,
    false,
  );
});
test('reject missing opponents, overlapping tiles, invalid stars, unknown or unsupported equipment', () => {
  assert.throws(() => E.validate(ctx, [teams[0], []]));
  for (const change of [
    { stars: 0 },
    { column: 9 },
    { row: 0 },
    { unitId: '?' },
    { itemIds: null },
    { row: 1, column: 5 },
    { itemIds: ['DA_ThiefsGloves'] },
    { itemIds: ['?'] },
    { itemIds: Array(4).fill('DA_InfinityEdge') },
    { itemIds: Array(2).fill('DA_Component_BFSword') },
  ]) {
    const t = structuredClone(teams);
    Object.assign(t[0][0], change);
    assert.throws(() => E.validate(ctx, t));
  }
});
test('repeat completed items in all three slots, transfer one and simulate with duplicates', () => {
  const t = structuredClone(teams);
  const id = 'DA_InfinityEdge';
  for (const u of t[0]) u.itemIds = [id];
  t[1][0].itemIds = [id, id, id];
  E.validate(ctx, t);
  const v = E.candidates(ctx, t).find((x) => x.kind === 'gear');
  assert.deepEqual(v.own[v.to].itemIds, [id, id]);
  assert.equal(E.run(ctx, t, [v]).before.outcomes.length, 20);
  const gear = require('../battle-items19.js');
  for (const item of armory.items.filter(i => ['normal','radiant'].includes(i.kind) && gear.describe(i, true).status === 'active'))
    assert.equal(gear.conflicts([item.id], item.id), gear.isGlove(item.id), item.id);
});
test('only one legal change per variant, including swaps and item transfer', () => {
  const list = E.candidates(ctx, teams);
  assert.deepEqual(
    list.map((v) => v.kind),
    ['carry', 'front', 'gear'],
  );
  list.push(E.move(teams[0], 0, 1, 5));
  for (const v of list) {
    E.check(ctx, teams, v);
    assert.equal(
      v.own.filter((u, i) => JSON.stringify(u) !== JSON.stringify(teams[0][i])).length,
      ['manual', 'gear'].includes(v.kind) ? 2 : 1,
    );
    v.own[0].stars = 3;
    assert.throws(() => E.check(ctx, teams, v));
  }
});
test('same 20 seeds, replay timing, paired accounting and immutable input', () => {
  const before = structuredClone(teams);
  const variants = E.candidates(ctx, teams);
  const r = E.run(ctx, teams, variants);
  const repeat = E.run(ctx, teams, [variants[0]]);
  assert.deepEqual(teams, before);
  assert.deepEqual(r.before, repeat.before);
  assert.deepEqual(r.results.find((v) => v.variant.kind === 'carry').after, repeat.results[0].after);
  assert.ok(repeat.results[0].gained > 0);
  for (const pair of r.results) {
    assert.deepEqual(pair.report.seedSet, r.base.seedSet);
    assert.equal(pair.after.wins - r.before.wins, pair.gained - pair.lost);
    const row = pair.variant.own[r.carry];
    let casts = 0,
      time = 0,
      survival = 0;
    for (let i = 0; i < 20; i++) {
      const trial = Battle.replay(pair.report, i);
      assert.equal(trial.result, pair.after.outcomes[i]);
      const actor = trial.teams[0].find((u) => E.cell(u) === E.cell(row));
      if (actor.firstCast != null) {
        casts++;
        time += actor.firstCast;
      }
      survival += actor.defeated ?? trial.seconds;
    }
    assert.equal(pair.after.castTrials, casts);
    assert.equal(pair.after.firstCast, casts ? time / casts : null);
    assert.ok(Math.abs(pair.after.lifetime - survival / 20) < 1e-6);
  }
  const changed = structuredClone(r.base);
  changed.seedSet.reverse();
  assert.ok(Battle.difference(changed, r.base).issues.length);
  const enemy = structuredClone(teams);
  enemy[1][0].stars = 3;
  const other = E.run(ctx, enemy, [variants[0]]);
  assert.ok(Battle.difference(other.base, r.base).issues.length);
});
