const test = require('node:test');
const assert = require('node:assert/strict');
const Battle = require('../battle.js');
const rules = require('../battle-set19.js');
const catalog = require('../catalog.json');
const armory = require('../armory.json');
function slot(label, column = 3, stars = 2, items = []) {
  const unit = catalog.units.find((u) => u.label === label);
  return {
    row: unit.stats.range > 2 ? 4 : 1,
    column,
    stars,
    unit,
    equipment: items.map((id) => armory.items.find((i) => i.id === id)),
  };
}
test('the bundled revision has a plan and all referenced flat effects for every champion', () => {
  assert.equal(catalog.dataRevision, rules.revision);
  assert.equal(Object.keys(rules.plans).length, catalog.units.length);
  for (const u of catalog.units)
    for (let stars = 1; stars <= 4; stars++) {
      const profile = Battle.abilityFor(u, stars);
      assert.ok(profile, u.label);
      for (const key of Object.values(profile))
        if (typeof key === 'string' && /^[mpsh]\d+$/.test(key))
          assert.ok(Number.isFinite(profile.effects[key]), u.label + ' ' + key);
      for (const id of u.traits) assert.ok(rules.thresholds[id.replace(/^DA_/, '').replace('19', '')], id);
    }
});
test('all units fight with finite health, results and repeatable seeds', () => {
  for (const unit of catalog.units) {
    const result = Battle.compare([{ unit, row: 1, column: 3, stars: 2 }], [slot('세트')], true);
    assert.equal(
      result.totals.reduce((a, b) => a + b),
      20,
    );
    assert.ok(
      result.hp.every((n) => Number.isFinite(n) && n >= 0 && n <= 1),
      unit.label,
    );
    for (const a of result.average.flat())
      for (const key of ['dealt', 'healed', 'blocked', 'casts', 'spellDamage'])
        assert.ok(Number.isFinite(a[key]) && a[key] >= 0, unit.label + ' ' + key);
  }
  const run = () =>
    Battle.compare([slot('직스'), slot('세트', 1)], [slot('브라움'), slot('유나라', 1)], true);
  assert.deepEqual(run(), run());
});
test('duplicate champions do not stack traits, emblems count once and KDA uses stars', () => {
  const two = rules.lineup([slot('직스'), slot('직스', 1)]);
  assert.equal(two.summary.find((x) => x.name === '비전 마법사').count, 1);
  const bonus = rules.lineup([slot('직스'), slot('세트', 1, 2, ['DA_Arcanist19_Emblem'])]);
  assert.equal(bonus.bonuses[0].abilityPower, 25);
  const group = rules.lineup([slot('아리', 2, 2), slot('아리', 3, 1), slot('레오나', 4, 3)]);
  assert.equal(group.summary.find((x) => x.name === 'K/DA').count, 5);
});
test('magic damage, healing, crowd control and shields use separate effects', () => {
  const s = Battle.abilityFor(slot('직스').unit, 1);
  assert.equal(s.effects[s.onHit], 33);
  assert.equal(s.effects[s.hit], 155);
  assert.equal(s.effects[s.splash], 70);
  const result = Battle.compare([slot('브라움')], [slot('릴리아')], true);
  assert.ok(result.average[0][0].blocked > 0);
  assert.ok(result.average[1][0].healed > 0);
  assert.ok(result.average[0][0].spellDamage > 0);
  const off = Battle.compare([slot('브라움')], [slot('릴리아')], false);
  assert.ok(off.average.flat().every((x) => !x.casts && !x.spellDamage && !x.healed && !x.blocked));
});
test('unknown patch cannot inherit this set and trait switch changes team stats', () => {
  const own = [slot('엘리스'), slot('레넥톤', 2)];
  const other = [slot('잭스')];
  const unknown = Battle.compare(own, other, true, { revision: 'next' });
  assert.equal(unknown.valid, false);
  assert.equal(unknown.spells, false);
  assert.ok(unknown.traits.flat().length === 0);
  const a = Battle.compare([slot('세트'), slot('엘리스', 1)], other, false);
  const b = Battle.compare([slot('세트'), slot('엘리스', 1)], other, false, { traits: false });
  assert.ok(a.example[0][0].maxHp > b.example[0][0].maxHp);
});
