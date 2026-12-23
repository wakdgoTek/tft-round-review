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

test('hybrid coefficients match the pinned tooltip at every star and every linked hit', () => {
  let count = 0,
    champions = 0;
  for (const unit of catalog.units)
    for (let stars = 1; stars <= 3; stars++) {
      const skill = Battle.abilityFor(unit, stars);
      if (!skill.scaling) continue;
      if (stars === 1) champions++;
      for (const ref of Object.keys(skill.scaling)) {
        const value = rules.amount({ skill, stars, adScale: 1, ap: 1, maxHp: unit.stats.hp }, ref);
        assert.ok(Math.abs(value - skill.effects[ref]) < 0.05, unit.label + ' ' + stars + ' ' + ref);
        count++;
      }
    }
  assert.equal(champions, 34);
  assert.equal(count, 44 * 3);
});
test('attack, spell power and max health contribute only to their respective terms', () => {
  const actor = (name) => ({
    skill: Battle.abilityFor(slot(name).unit, 2),
    stars: 2,
    adScale: 1.5,
    ap: 2,
    maxHp: 2000,
  });
  assert.equal(rules.amount(actor('바루스'), 'p1'), 370 * 1.5 + 45 * 2);
  assert.equal(rules.amount(actor('바루스'), 'p2'), (370 * 1.5 + 45 * 2) / 2);
  assert.equal(rules.amount(actor('세트'), 'p1'), 140);
  assert.equal(rules.amount(actor('세트'), 'h1'), 500);
  assert.equal(rules.amount(actor('브라움'), 's1'), 850);
});
test('conditional durability requires over 450 bonus HP and only the strongest copy can trigger it', () => {
  const alistar = slot('알리스타', 3, 3, ['DA_WarmogsArmor']);
  const other = slot('알리스타', 4, 1, ['DA_WarmogsArmor']);
  const team = [other, alistar];
  const result = Battle.compare(team, [slot('세트')], true);
  assert.deepEqual(result.example[0][0].interactions, []);
  assert.match(result.example[0][1].interactions.join(), /내구력 \+15%/);
  const exact = { maxHp: 1450, baseHp: 1000, durability: 0, bonus: { country: true } };
  rules.setup([exact], []);
  assert.equal(exact.durability, 0);
});
test('Tango chooses a single closest partner and burn ticks never extend themselves', () => {
  const team = [slot('트위스티드 페이트'), slot('제리', 4), slot('브라움', 1)];
  const results = Battle.compare(team, [slot('세트')], true).example[0];
  assert.match(results[0].interactions.join(), /탱고 · 제리/);
  assert.match(results[1].interactions.join(), /탱고 · 트위스티드 페이트/);
  assert.deepEqual(results[2].interactions, []);
  const a = { bonus: { bat: true }, tango: true, ad: 50, adScale: 1 },
    t = { burn: 0, ad: 100, adScale: 1 };
  rules.onDamage(a, t, 30, false, false, [a], 1);
  assert.equal(t.burn, 4);
  assert.equal(t.wound, 3);
  assert.equal(t.adScale, 0.92);
  rules.onDamage(a, t, 10, true, true, [a], 2);
  assert.equal(t.burn, 4);
  assert.equal(t.adScale, 0.92);
  assert.equal(a.adScale, 1.16);
});
test('R&B transfers incoming damage to Rell and honors trait and revision switches', () => {
  const team = [
      { ...slot('멜'), row: 1 },
      { ...slot('렐'), row: 2 },
    ],
    opponents = [slot('브라움'), slot('세트', 2)];
  const run = (options) => Battle.compare(team, opponents, true, options).example[0];
  const active = run({});
  assert.match(active[0].interactions.join(), /전가한 피해 [1-9]/);
  assert.ok(active[0].healed > 0);
  assert.deepEqual(run({ traits: false })[0].interactions, []);
  assert.deepEqual(run({ revision: 'other' })[0].interactions, []);
  assert.deepEqual(run({}), active);
});
test('Janna skips off-lane enemies and Baron, whose first cast steals once', () => {
  const outcome = Battle.compare(
    [slot('잔나')],
    [slot('내셔 남작'), slot('세트', 7), { ...slot('렐'), row: 2 }],
    true,
  );
  assert.match(outcome.example[0][0].interactions.join(), /회오리 · 1명/);
  assert.match(outcome.example[1][0].interactions.join(), /합주 · 적 1명/);
  const a = { bonus: { unstoppable: true }, adScale: 1, ap: 1, speed: 0, crit: 0.25, casts: 1 },
    enemy = { ...a };
  rules.onCast(a, [a], [enemy]);
  a.casts++;
  rules.onCast(a, [a], [enemy]);
  assert.equal(a.ap, 1.05);
  assert.equal(enemy.speed, -0.05);
  assert.equal(enemy.adScale, 0.95);
});
test('Disco activates on cast five and Prodigy healing skips fallen allies', () => {
  const a = { bonus: { disco: true, prodigyHeal: true }, hp: 800, speed: 0 },
    b = { hp: 200, speed: 0 },
    dead = { hp: 0 };
  for (a.casts = 1; a.casts <= 6; a.casts++) rules.onCast(a, [a, b], []);
  assert.equal(b.speed, 1.25);
  rules.onDamage(a, {}, 100, true, false, [a, b, dead], 1, (_, target, amount) => {
    target.hp += amount;
  });
  assert.equal(b.hp, 210);
  assert.equal(dead.hp, 0);
});

test('all 47 displayed traits report the reviewed coverage for this patch', () => {
  const slots = catalog.units.map((unit) => ({ unit, row: 1, column: 3, stars: 2 }));
  const summary = rules.lineup(slots).summary;
  assert.equal(summary.length, 47);
  assert.equal(summary.filter((t) => t.effect === '단계만 계산').length, 12);
});
