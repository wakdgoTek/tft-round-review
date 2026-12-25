const test = require('node:test');
const assert = require('node:assert/strict');
const Battle = require('../battle.js');
const rules = require('../battle-set19.js');
const catalog = require('../catalog.json');
const armory = require('../armory.json');
function slot(label, column = 3, stars = 2, items = []) {
  const unit = catalog.units.find((u) => u.label === label);
  return {
    role: armory.profiles[unit.id].role,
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
      for (const key of [
        'dealt',
        'healed',
        'overheal',
        'hp',
        'maxHp',
        'survived',
        'blocked',
        'casts',
        'spellDamage',
      ])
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
        const value = rules.amount(
          {
            skill,
            stars,
            adScale: 1,
            ap: 1,
            maxHp: unit.stats.hp,
            armor: unit.stats.armor,
            mr: unit.stats.mr,
          },
          ref,
        );
        assert.ok(Math.abs(value - skill.effects[ref]) < 0.05, unit.label + ' ' + stars + ' ' + ref);
        count++;
      }
    }
  assert.equal(champions, 36);
  assert.equal(count, 49 * 3);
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
  assert.equal(summary.filter((t) => t.postcombat).length, 3);
  assert.equal(summary.filter((t) => t.effect === '단계만 계산').length, 0);
});

test('a matching unit fingerprint does not authorize a different set, patch or item version', () => {
  assert.ok(rules.supports(catalog));
  assert.equal(catalog.notes.revision, rules.notesRevision);
  for (const key of ['set', 'patchAtSync', 'dataRevision', 'dataVersion'])
    assert.equal(rules.supports({ ...catalog, [key]: 'new' }), false, key);
  const song = Battle.abilityFor(slot('소나').unit, 3);
  assert.equal(song.effects[song.songMana], 101);
});
test('paired trial outcomes distinguish new wins from lost wins, including draws', () => {
  const other = [slot('브라움')],
    before = [slot('세트'), slot('직스', 1)];
  const a = Battle.compare(before, other, true);
  const b = Battle.compare([slot('세트', 3, 3), slot('직스', 1)], other, true);
  const diff = Battle.difference(a, b);
  assert.deepEqual(diff.issues, []);
  assert.equal(diff.changes.length, 1);
  assert.equal(diff.changes[0].to.stars, 3);
  assert.equal(diff.gained - diff.lost, b.totals[0] - a.totals[0]);
  assert.ok(Math.abs(diff.delta.hp - 100 * (b.hp[0] - a.hp[0])) < 1e-6);
  const original = structuredClone(a);
  before[0].stars = 4;
  assert.deepEqual(a, original);
  const custom = Battle.difference({ ...a, outcomes: [0, 1, 2, 0] }, { ...b, outcomes: [2, 0, 0, 0] });
  assert.equal(custom.gained, 2);
  assert.equal(custom.lost, 1);
});
test('reordering units or equipment does not change board identity or seeded simulation', () => {
  const tank = slot('세트', 3, 2, ['DA_WarmogsArmor', 'DA_InfinityEdge']);
  const mage = slot('직스', 4);
  const run = (team) => Battle.compare(team.sort(Battle.boardOrder), [slot('브라움')], true);
  const a = run([tank, mage]),
    b = run([mage, tank]);
  assert.deepEqual(a, b);
  tank.equipment.reverse();
  assert.deepEqual(Battle.difference(a, run([tank, mage])).changes, []);
  tank.equipment.pop();
  assert.equal(Battle.difference(a, run([tank, mage])).changes.length, 1);
});
test('comparison refuses changes to enemy, toggles, or patch and handles duplicates by tile', () => {
  const own = [slot('세트', 3), slot('세트', 4)],
    enemy = [slot('말자하')];
  const base = Battle.compare(own, enemy, true);
  for (const changed of [
    Battle.compare(own, [slot('말자하', 4)], true),
    Battle.compare(own, enemy, true, { choices: [{}, { instruments: 3 }] }),
    Battle.compare(own, enemy, true, { traits: false }),
    Battle.compare(own, enemy, false),
    Battle.compare(own, enemy, true, { context: 'new' }),
  ]) {
    const d = Battle.difference(base, changed);
    assert.ok(d.issues.length);
    assert.equal(d.delta, undefined);
  }
  const move = Battle.compare([slot('세트', 4), slot('세트', 1)], enemy, true);
  assert.equal(Battle.difference(base, move).changes.length, 2);
});
test('composer instrument count is explicit and spotlight buffs only the selected starting unit', () => {
  const own = [slot('말자하', 3), slot('레오나', 4), slot('알룬', 5)];
  const spot = own[1].row + '/4';
  const normal = rules.lineup(own);
  const boosted = rules.lineup(own, { instruments: 5, spotlight: spot });
  assert.deepEqual(
    boosted.bonuses.map((b, i) => b.abilityPower - normal.bonuses[i].abilityPower),
    [30, 15, 15],
  );
  assert.deepEqual(
    boosted.bonuses.map((b) => b.spotlight),
    [0, 1, 0],
  );
  assert.deepEqual(rules.lineup(own, { instruments: 6, spotlight: '1/9' }).choices, {
    instruments: 0,
    spotlight: '',
  });
  const a = { bonus: { spotlight: 2 }, ap: 1, adScale: 1, mana: 0, maxMana: 12 };
  for (let t = 0; t <= 6; t++) rules.onSecond(a, t);
  assert.equal(a.ap, 1.12);
  assert.equal(a.adScale, 1.12);
  assert.equal(a.mana, 12);
  const run = (n) => Battle.compare(own, [slot('브라움')], true, { choices: [{ instruments: n }] });
  assert.deepEqual(Battle.difference(run(1), run(4)).settings, [{ key: 'instruments', from: 1, to: 4 }]);
});
test('beach instruments require distinct empty cells, never double-stack and pulse on schedule', () => {
  const own = ['조이', '타릭', '애쉬', '신드라', '자크'].map((s, i) => ({ ...slot(s, i + 1), row: 1 }));
  const invalid = rules.lineup(own, { beach1: '1/2', beach2: '5/5' });
  assert.deepEqual(invalid.choices, { beach1: '', beach2: '' });
  const dup = rules.lineup(own, { beach1: '2/2', beach2: '2/2' });
  assert.equal(dup.choices.beach2, '');
  const p = rules.lineup(own, { beach1: '2/2', beach2: '2/3' });
  const a = {
    team: 0,
    x: 2,
    y: 4,
    bonus: p.bonuses[2],
    speed: 0,
    maxHp: 1000,
    hp: 300,
    mana: 0,
    maxMana: 50,
  };
  rules.setup([a], [], Battle.distance);
  assert.equal(a.speed, 0.45);
  const heal = (_, t, n) => {
    t.hp += n;
  };
  for (let t = 0; t <= 6; t++) rules.onSecond(a, t, heal);
  assert.equal(a.hp, 340);
  assert.equal(a.mana, 18);
  a.bonus = { ...a.bonus, beachTier: 3 };
  a.beachActive = false;
  rules.onSecond(a, 10, heal);
  assert.equal(a.hp, 540);
  assert.equal(a.mana, 48);
});

test('boy band summons two copies of the strongest Rakan without counting extra units or copying components', () => {
  const weak = slot('라칸', 1, 1),
    strong = slot('라칸', 3, 2);
  strong.equipment = ['normal', 'radiant', 'emblem', 'basic', 'artifact', 'support'].map((kind) =>
    armory.items.find((i) => i.kind === kind),
  );
  const team = [weak, strong];
  const original = structuredClone(team);
  const p = rules.lineup(team, { clone1: '1/3', clone2: '1/2' }, ['2/3']);
  assert.equal(p.choices.clone2, '1/2');
  assert.equal(p.choices.clone1, '1/4');
  assert.equal(p.copies.length, 2);
  for (const copy of p.copies) {
    assert.equal(copy.cloneOf, 1);
    assert.deepEqual(
      copy.equipment.map((i) => i.kind),
      ['normal', 'radiant', 'emblem'],
    );
  }
  assert.ok(p.summary.every((t) => t.count === 1));
  assert.equal(p.bonuses.length, 4);
  assert.deepEqual(team, original);
  const reserved = Array.from({ length: 28 }, (_, i) => Math.floor(i / 7) + 1 + '/' + ((i % 7) + 1));
  assert.equal(rules.lineup(team, {}, reserved).copies.length, 0);
  assert.equal(rules.lineup(team, { clone1: '', clone2: '' }).copies.length, 0);
  const conflict = rules.lineup(team, { clone1: '2/2', clone2: '2/2' });
  assert.notEqual(conflict.choices.clone1, conflict.choices.clone2);
});

// An unarmed, zero-resistance target isolates per-cast values without overkill or mana from incoming hits.
function stationary(label, column = 3, stats = {}) {
  const s = slot(label, column, 2);
  s.row = 1;
  s.unit = {
    ...s.unit,
    stats: {
      ...s.unit.stats,
      hp: 1e6,
      ad: 0,
      armor: 0,
      mr: 0,
      range: 10,
      startMana: 0,
      maxMana: 0,
      ...stats,
    },
  };
  return s;
}
test('Rakan deals eight hits and clones use half health and 30 percent spell damage in either team', () => {
  const source = stationary('라칸', 3, { startMana: 55, maxMana: 55 });
  const dummy = stationary('세트');
  for (const i of [0, 1]) {
    const result = Battle.compare(...(i === 0 ? [[source], [dummy]] : [[dummy], [source]]), true);
    const [main, ...copies] = result.example[i];
    assert.equal(result.lineups[i].length, 1);
    assert.equal(main.casts, 1);
    assert.equal(main.spellDamage, 8 * 210);
    assert.equal(copies.length, 2);
    for (const copy of copies) {
      assert.equal(copy.maxHp, main.maxHp / 2);
      assert.equal(copy.spellDamage, 8 * 210 * 0.3);
      assert.match(copy.name, /분신/);
    }
  }
  for (const options of [{ traits: false }, { revision: 'other' }]) {
    assert.equal(Battle.compare([source], [dummy], true, options).average[0].length, 1);
  }
  const before = Battle.compare([source], [dummy], true);
  const after = Battle.compare([source], [dummy], true, { choices: [{ clone1: '', clone2: '' }] });
  const diff = Battle.difference(before, after);
  assert.equal(diff.changes.length, 0);
  assert.deepEqual(
    diff.settings.map((c) => c.key),
    ['clone1', 'clone2'],
  );
});

test('Seraphine history selects six extra waves and one high note per enemy with spell power', () => {
  const singer = stationary('세라핀', 3, { startMana: 50, maxMana: 50 });
  singer.equipment = [{ stats: { abilityPower: 50 } }];
  const targets = [1, 3, 7].map((i) => stationary('세트', i));
  for (const [indie, raw] of [
    ['base', 780],
    ['rising', 960],
    ['superstar', 1164],
    ['unknown', 780],
  ]) {
    const result = Battle.compare([singer], targets, true, { choices: [{ indie }] });
    const actor = result.example[0][0];
    assert.equal(actor.casts, 1);
    assert.equal(actor.spellDamage, raw * 1.5);
    assert.equal(result.choices[0].indie, indie === 'unknown' ? 'base' : indie);
  }
  const off = Battle.compare([singer], targets, true, { traits: false, choices: [{ indie: 'superstar' }] });
  assert.equal(off.example[0][0].spellDamage, 780 * 1.5);
});

test('Sona shares the active shield pool with living allies and can shield herself alone', () => {
  const singer = stationary('소나', 3, { startMana: 240, maxMana: 240 });
  const target = stationary('세트');
  for (const n of [1, 2, 5]) {
    const team = [singer, ...[1, 2, 4, 5].slice(0, n - 1).map((i) => stationary('세트', i))];
    const actor = Battle.compare(team, [target], true).example[0][0];
    assert.ok(actor.casts > 0);
    assert.ok(actor.interactions.some((line) => line.includes(n + '명에게 각 ' + 650 / n + ' 보호막')));
  }
});

test('Mundo separates rank-specific flat values, health and spell power at all ranks', () => {
  for (const [stars, total, onHit, tick] of [
    [1, 930, 170, 64],
    [2, 1030, 195, 72],
    [3, 7000, 5000, 260],
    [4, 7000, 5000, 260],
  ]) {
    const actor = {
      skill: rules.skill(slot('문도 박사').unit, stars),
      stars,
      ap: 2,
      adScale: 1,
      maxHp: 4000,
    };
    assert.equal(rules.amount(actor, 'h1'), total);
    assert.equal(rules.amount(actor, 'm1'), onHit);
    assert.equal(rules.amount(actor, 'm2'), tick);
  }
});

test('one Mundo cast heals one pool over five seconds and hits five times, while Gragas heals every second', () => {
  const enemy = stationary('세라핀', 3, { startMana: 50, maxMana: 50 });
  enemy.equipment = [{ stats: { abilityPower: 50 } }];
  const caster = (name, hp) => stationary(name, 3, { hp, startMana: 80, maxMana: 80 });
  const actor = Battle.compare([caster('문도 박사', 1300)], [enemy], true).example[0][0];
  assert.equal(actor.casts, 1);
  assert.ok(Math.abs(actor.healed - (550 + 2340 * 0.12)) < 1e-6);
  assert.ok(Math.abs(actor.spellDamage - 5 * (16 + 2340 * 0.01)) < 1e-6);
  const gragas = caster('그라가스', 950);
  const g = Battle.compare([gragas], [enemy], true).example[0][0];
  assert.ok(Math.abs(g.healed - 5 * (60 + 1710 * 0.02)) < 1e-6);
  const companion = slot('그라가스', 2, 3);
  const bonus = rules.lineup([gragas, companion]).bonuses[0];
  const a = { skill: rules.skill(gragas.unit, 2), stars: 2, bonus, maxHp: 1710, ap: 1, adScale: 1 };
  assert.equal(bonus.kdaStars, 1);
  assert.equal(rules.amount(a, 'm1'), (80 + 1710 * 0.06) * 1.12);
  assert.equal(rules.amount(a, 'h1'), (60 + 1710 * 0.02) * 1.12);
});

test('Zac mitigates damage while charging and lands only if he survives both seconds', () => {
  const zac = stationary('자크', 3, { hp: 1300, startMana: 110, maxMana: 110 });
  const enemy = stationary('세라핀', 3, { hp: 100, startMana: 50, maxMana: 50 });
  const battle = Battle.compare([zac], [enemy], true);
  assert.equal(battle.time, 2.25);
  assert.equal(battle.example[1][0].spellDamage, 780 * 0.85);
  assert.ok(Math.abs(battle.example[0][0].healed - 780 * 0.85) < 1e-6);
  assert.equal(battle.example[0][0].spellDamage, 180);
  enemy.equipment = [{ stats: { abilityPower: 400 } }];
  const lethal = Battle.compare([zac], [enemy], true);
  assert.equal(lethal.example[0][0].spellDamage, 0);
  assert.equal(lethal.example[0][0].healed, 0);
});

test('only signed kills grant 25 health to the strongest living Mundo and can cross the 3000 threshold', () => {
  const artist = stationary('세라핀', 3, { startMana: 50, maxMana: 50 });
  const source = stationary('문도 박사', 2, { hp: 1300 });
  const weaker = slot('문도 박사', 1, 1);
  const enemies = [stationary('세트', 3, { hp: 100 }), stationary('세트', 7)];
  const team = [artist, source, weaker],
    opts = { choices: [{ recordKills: 26 }] };
  const no = Battle.compare(team, enemies, true, opts);
  assert.equal(no.example[0][1].maxHp, 2990);
  artist.contract = true;
  const yes = Battle.compare(team, enemies, true, opts);
  assert.equal(yes.example[0][1].maxHp, 3015 * 1.25);
  assert.equal(yes.example[0][2].maxHp, 1300);
  assert.match(yes.example[0][0].interactions.join(' '), /1처치/);
  assert.equal(Battle.difference(no, yes).changes[0].to.contract, true);
  const off = Battle.compare(team, enemies, true, { ...opts, traits: false });
  assert.equal(off.example[0][1].maxHp, 2340);
  assert.equal(
    off.lineups[0].some((s) => s.contract),
    false,
  );
  const unsigned = Battle.compare([artist], [stationary('세트')], true);
  assert.equal(unsigned.example[0][0].spellDamage, 780);
  const signed = Battle.compare([artist, source], [stationary('세트')], true);
  assert.equal(signed.example[0][0].spellDamage, 780 * 1.05);
  assert.deepEqual(yes, Battle.compare(team, enemies, true, opts));
});

test('contracts ignore invalid history, clones and the first life of a reviving target', () => {
  const mundo = stationary('문도 박사', 1, { hp: 1300 });
  const rakan = { ...slot('라칸'), contract: true };
  for (const bad of [-1, 0.5, 1000, '1', NaN, Infinity]) {
    const profile = rules.lineup([mundo, rakan], { recordKills: bad });
    assert.equal(profile.choices.recordKills, 0);
    assert.deepEqual(
      profile.bonuses.map((b) => b.contracted),
      [false, true, false, false],
    );
  }
  const artist = { ...stationary('세라핀', 3, { startMana: 50, maxMana: 50 }), contract: true };
  const olaf = stationary('올라프', 3, { hp: 100 });
  const result = Battle.compare([artist, mundo], [olaf], true);
  assert.equal(result.example[0][1].maxHp, 2340);
  assert.match(result.example[0][0].interactions.join(' '), /0처치/);
});

test('per-unit survival and excess healing include dead trials but exclude max-health growth', () => {
  const zac = stationary('자크', 3, { hp: 1300, startMana: 110, maxMana: 110 });
  const enemy = stationary('세라핀', 3, { hp: 100, startMana: 50, maxMana: 50 });
  const result = Battle.compare([zac], [enemy], true);
  const a = result.average[0][0],
    b = result.average[1][0];
  assert.equal(a.survived, 20);
  assert.equal(b.survived, 0);
  assert.equal(b.hp, 0);
  assert.ok(Math.abs(a.healed - 663) < 1e-6);
  assert.ok(Math.abs(a.healed + a.overheal - (525 + 0.12 * 2340)) < 1e-6);
  assert.ok(Math.abs(a.hp - a.maxHp) < 1e-6);
  const idle = stationary('문도 박사', 3, { hp: 3000 });
  const grown = Battle.compare([idle], [stationary('세트')], true).average[0][0];
  assert.equal(grown.maxHp, 6750);
  assert.equal(grown.healed + grown.overheal, 0);
});

test('a last-hit contract triggers growth even if the fight ends on the same tick', () => {
  const artist = { ...stationary('세라핀', 3, { startMana: 50, maxMana: 50 }), contract: true };
  const source = stationary('문도 박사', 1, { hp: 1300 });
  const result = Battle.compare([artist, source], [stationary('세트', 3, { hp: 100 })], true, {
    choices: [{ recordKills: 26 }],
  });
  assert.equal(result.time, 0.25);
  assert.equal(result.example[0][1].maxHp, 3015 * 1.25);
  assert.ok(result.example[0][1].interactions.some((effect) => effect.includes('넘치는 기운 · 체력')));
});

test('the reviewed 19.2 percentage effects still agree with the bundled ability data', () => {
  for (const [name, prop] of [
    ['문도 박사', 'largeGrowth'],
    ['자크', 'chargeGuard'],
    ['그라가스', 'kdaBoost'],
  ]) {
    const unit = slot(name).unit,
      ability = rules.skill(unit, 1);
    const percentages = unit.ability.effects.filter((e) => e.percent);
    assert.equal(percentages.length, 1, name);
    assert.equal(ability[prop], percentages[0].values[0] / 100, name);
  }
});

test('Sona contributes once to a selected band and never changes imported traits', () => {
  const singer = slot('소나', 1, 3);
  const original = structuredClone(singer);
  for (const [band, label] of Object.entries(rules.bands)) {
    const p = rules.lineup([singer, slot('소나', 2, 1)], { band });
    assert.equal(p.choices.band, band);
    if (band !== 'none') assert.equal(p.summary.find((t) => t.name === label)?.count, band === 'KDA' ? 3 : 1);
  }
  for (const band of [null, '__proto__', 'Manager', 7])
    assert.equal(rules.lineup([singer], { band }).choices.band, 'none');
  const ionic = rules.lineup([singer, slot('엘리스', 2), slot('럭스', 3)], { band: 'IonicSpark' });
  assert.equal(ionic.bonuses[0].health, 100);
  const penta = rules.lineup([singer, slot('요릭', 2), slot('모데카이저', 3)], { band: 'Pentakill' });
  assert.equal(penta.bonuses[0].attackDamage, 15);
  assert.equal(penta.bonuses[0].abilityPower, 15);
  assert.deepEqual(singer, original);
  assert.deepEqual(rules.lineup([slot('세트')], { band: 'KDA', favorite1: 'DA_Sett19' }).choices, {});
});

test('Sona converts AD and speed once per pulse, including temporary K/DA, and supports side A and B', () => {
  const singer = stationary('소나', 1),
    enemy = stationary('세트');
  singer.equipment = [{ stats: { attackDamage: 20, attackSpeed: 30, abilityPower: 10 } }];
  const simulate = (allies = [], choices = {}, traits = true) =>
    Battle.compare([singer, ...allies], [enemy], true, { choices: [choices], traits });
  const base = simulate();
  const pulse = 13 * 180;
  assert.ok(Math.abs(base.example[0][0].spellDamage - pulse * 1.6) < 1e-6);
  assert.ok(Math.abs(simulate([], {}, false).example[0][0].spellDamage - pulse * 1.1) < 1e-6);
  const kda = simulate([slot('그라가스', 2, 3), slot('아리', 3, 2)], { band: 'KDA' });
  assert.match(kda.example[0][0].interactions.join(' '), /전환 주문력 \+95%/);
  const allies = [stationary('세나', 2), stationary('케넨', 3)];
  const a = simulate(allies, { band: 'TrueDamage' }),
    b = simulate(allies, { band: 'TrueDamage', side: 'B' });
  assert.equal(a.choices[0].side, 'A');
  assert.ok(Math.abs(a.example[0][0].spellDamage - b.example[0][0].spellDamage * 1.18) < 1e-6);
  assert.equal(Battle.difference(a, b).settings[0].key, 'side');
  const mirrored = (side) =>
    Battle.compare([enemy], [singer, ...allies], true, { choices: [{}, { band: 'TrueDamage', side }] });
  assert.deepEqual(Battle.difference(mirrored('A'), mirrored('B')).issues, ['상대 특성 설정']);
});

test('favorite thresholds, strongest eligible duplicate and emblem bonuses are resolved once per lineup', () => {
  const team = ['세트', '크산테', '케인', '알룬', '요네', '아펠리오스', '이즈리얼'].map((name, i) =>
    slot(name, i + 1),
  );
  const choice = { favorite1: team[1].unit.id, favorite2: team[0].unit.id };
  for (const n of [2, 3, 4, 5, 6, 7]) {
    const p = rules.lineup(team.slice(0, n), choice);
    assert.equal(p.bonuses.filter((b) => b.favorite).length, n < 3 ? 0 : n < 5 ? 1 : 2);
    assert.equal(p.bonuses[0].health, n < 7 ? 75 : 180);
  }
  const repeated = rules.lineup(team, { ...choice, favorite2: choice.favorite1 });
  assert.equal(repeated.choices.favorite2, '');
  const badge = slot('직스', 4, 1, ['DA_Heartsteel19_Emblem']);
  const em = rules.lineup([team[0], team[1], slot('직스', 3, 3), badge], { favorite1: badge.unit.id });
  assert.equal(em.bonuses[2].favorite, null);
  assert.equal(em.bonuses[3].favorite, 'Emblem');
  assert.equal(em.bonuses[3].health, 75 * 1.25);
  assert.equal(em.bonuses[3].durability, 3 * 1.25);
  assert.equal(em.bonuses[2].durability, 3);
  assert.equal(rules.lineup(team, { favorite1: 'invalid' }).choices.favorite1, '');
});

function heartTrial(member, active = true, enemy = stationary('세트')) {
  const support = ['세트', '크산테', '케인']
    .filter((n) => n !== member.unit.label)
    .slice(0, 2)
    .map((n, i) => stationary(n, i + 1));
  return Battle.compare([member, ...support], [enemy], true, {
    choices: [{ band: 'Heartsteel', favorite1: active ? member.unit.id : '' }],
  }).example[0][0];
}
test('favorite upgrades respect resistance scaling, armor penetration, extra projectiles and adaptive power', () => {
  const caster = (name) => stationary(name, 3, { startMana: 100, maxMana: 100 });
  const alune = caster('알룬');
  assert.ok(
    Math.abs(heartTrial(alune).spellDamage - heartTrial(alune, false).spellDamage - 5 * 52 * 1.07) < 1e-6,
  );
  const ez = caster('이즈리얼');
  assert.ok(Math.abs(heartTrial(ez).spellDamage - heartTrial(ez, false).spellDamage * 1.25) < 1e-6);
  const tank = stationary('크산테', 3, { as: 0.05 });
  assert.equal(heartTrial(tank).spellDamage, 4 * (25 + 8) * 2 * 0.75);
  const yone = caster('요네');
  yone.equipment = [{ stats: { abilityPower: 50 } }];
  const armored = stationary('세트', 3, { armor: 100 });
  assert.ok(Math.abs(heartTrial(yone, true, armored).spellDamage - ((12 * 63 + 350) * 1.5) / 1.7) < 1e-6);
  assert.equal(heartTrial(yone, false, armored).spellDamage, ((10 * 63 + 350) * 1.5) / 2);
});

test('favorite bonuses change weapons, mana, missing-health recovery and the shadow transformation', () => {
  const marksman = stationary('아펠리오스', 3, { as: 0.05 });
  assert.equal(heartTrial(marksman).spellDamage - heartTrial(marksman, false).spellDamage, 4 * 5 * 14);
  const singer = stationary('소나', 3, { maxMana: 220 });
  assert.equal(heartTrial(singer).casts, 2);
  assert.equal(heartTrial(singer, false).casts, 1);
  const enemy = stationary('세라핀', 3, { startMana: 50, maxMana: 50 });
  const sett = stationary('세트', 3, { hp: 1000 });
  assert.ok(heartTrial(sett, true, enemy).healed > 0);
  assert.equal(heartTrial(sett, false, enemy).healed, 0);
  const kayn = stationary('케인', 3, { hp: 1000, ad: 50 });
  const shadow = heartTrial(kayn, true, enemy);
  assert.match(shadow.interactions.join(' '), /그림자 암살자 발동/);
  assert.ok(shadow.dealt > heartTrial(kayn, false, enemy).dealt);
});

test('K/DA at 21 stars upgrades combat actors without changing saved ranks or future trials', () => {
  const team = ['니코', '릴리아', '그라가스', '카이사', '레오나', '아리', '소나'].map((name, i) =>
    slot(name, i + 1, 3),
  );
  const before = structuredClone(team),
    enemy = [slot('브라움')];
  const promoted = Battle.compare(team, enemy, true, { choices: [{ band: 'KDA' }] });
  assert.ok(
    promoted.example[0].every((a) => a.stars === 4 && a.interactions.some((t) => t.includes('4성 승천'))),
  );
  assert.ok(promoted.lineups[0].every((a) => a.stars === 3));
  assert.deepEqual(team, before);
  const base = Battle.compare(team, enemy, true);
  assert.ok(base.example[0].every((a) => a.stars === 3));
  assert.equal(Battle.difference(base, promoted).changes.length, 0);
  assert.deepEqual(Battle.compare(team, enemy, true, { choices: [{ band: 'KDA' }] }), promoted);
});
test('shared Sona shields and outgoing heals receive her band bonus once', () => {
  const singer = stationary('소나', 3, { startMana: 240, maxMana: 240 });
  const target = stationary('세트');
  const options = { choices: [{ band: 'Heartsteel' }] };
  const solo = Battle.compare([singer], [target], true, options).example[0][0];
  assert.match(solo.interactions.join(' '), /각 683 보호막/);
  const healer = stationary('그라가스', 2, { hp: 950, startMana: 80, maxMana: 80 });
  const squad = Battle.compare([singer, healer], [target], true, options);
  const g = squad.example[0][1];
  assert.ok(Math.abs(g.overheal - 5 * (60 + 1710 * 0.02) * 1.05) < 1e-6);
  assert.equal(g.healed, 0);
});

test('the strongest Kobuko receives starting hype before combat and earned hype never rolls into the next seed', () => {
  const team = [slot('코부코', 1, 1), slot('코부코', 2, 2), slot('룰루', 4, 2)];
  const profile = rules.lineup(team, { hype: 120 });
  assert.deepEqual(
    profile.bonuses.map((b) => b.hypeHp),
    [0, 90, 0],
  );
  assert.equal(profile.bonuses[1].health - profile.bonuses[0].health, 90);
  for (const hype of [-1, 0.5, Infinity, '7', 100000])
    assert.equal(rules.lineup(team, { hype }).choices.hype, 0);
  const enemy = [stationary('세트')],
    options = { choices: [{ hype: 120 }] };
  const start = Battle.compare(team, enemy, true);
  const next = Battle.compare(team, enemy, true, options);
  assert.equal(next.progress[0].hype.start, 120);
  assert.equal(next.progress[0].hype.avg.gain, 15);
  assert.equal(next.example[0][1].maxHp - start.example[0][1].maxHp, 90);
  assert.equal(Battle.difference(start, next).settings[0].key, 'hype');
  assert.deepEqual(next, Battle.compare(team, enemy, true, options));
  for (const opts of [{ traits: false }, { revision: 'outdated' }]) {
    const off = Battle.compare(team, enemy, true, { ...options, ...opts });
    assert.deepEqual(off.progress, [{}, {}]);
    assert.deepEqual(off.choices, [{}, {}]);
  }
});

test('Teemo uses hex distance for the mushroom and only refreshes one poison timer per target', () => {
  const attacker = (as) => stationary('티모', 1, { as, startMana: 100, maxMana: 100 });
  const target = (col) => stationary('세트', col);
  const victims = [1, 2, 3, 4, 5].map(target);
  const run = (as) => Battle.compare([attacker(as)], victims, true).example[1].map((a) => a.taken);
  const hits = run(2.5);
  // The closest target is continually refreshed, distant targets receive one 15-second infection.
  for (const [i, expected] of [
    725 + (39 * 130) / 15,
    725 * 0.8 + 130,
    725 * 0.6 + 130,
    725 * 0.4 + 130,
    0,
  ].entries()) {
    assert.ok(Math.abs(hits[i] - expected) < 1e-6, 'column ' + (i + 1) + ' ' + hits[i]);
  }
  assert.deepEqual(run(0.2), hits);
});

test('a lethal mushroom spreads once to the nearest uninfected cluster, including its neighbors', () => {
  const source = stationary('티모', 1, { startMana: 100, maxMana: 100 });
  const opponent = [stationary('세트', 1, { hp: 100 }), stationary('세트', 6), stationary('세트', 7)];
  const result = Battle.compare([source], opponent, true);
  const [first, middle, last] = result.example[1];
  assert.equal(first.taken, (100 * 1.8 + 75) * 1.3);
  assert.ok(Math.abs(middle.taken - (105 + (39 * 130) / 15)) < 1e-6);
  assert.ok(Math.abs(last.taken - (105 + 130)) < 1e-6);
  assert.match(result.example[0][0].interactions.join(' '), /전파 1회/);
});

test('hype counts each contributor once per defeated enemy and floors incoming and outgoing damage separately', () => {
  const profile = rules.lineup([slot('티모'), slot('직스', 2), slot('룰루', 4)]);
  const units = profile.bonuses.map((bonus, i) => ({
    bonus,
    stars: i + 1,
    dealt: [2499, 2500, 5100][i],
    taken: [2499, 5000, 100][i],
  }));
  const dead = { hp: 0, contributors: new Set([units[0], units[0], units[1]]) };
  const living = { hp: 100, contributors: new Set(units) };
  assert.deepEqual(rules.trialProgress(profile, units, [dead, living]).hype, {
    stars: 21,
    assists: 2,
    extra: 5,
    gain: 39.5,
  });
  const foe = stationary('세트', 3, { hp: 100 });
  const team = [stationary('직스', 3), stationary('티모', 2)];
  const result = Battle.compare(team, [foe], true);
  assert.equal(result.progress[0].hype.avg.assists, 2);
  assert.equal(result.progress[0].hype.avg.gain, 14);
  assert.ok(Math.abs(result.example[1][0].taken - (100 * 1.8 + 75) * 1.3) < 1e-6);
});

test('8-bit triples only Miss Fortune damage and counts target crossings per trial without simulated loot', () => {
  const mf = stationary('미스 포츈', 3, { startMana: 50, maxMana: 50 });
  const ally = stationary('세라핀', 1, { startMana: 50, maxMana: 50 });
  const team = [mf, ally],
    enemy = [stationary('세트')];
  const opts = { choices: [{ score: 49900 }] };
  const report = Battle.compare(team, enemy, true, opts);
  const score = report.progress[0].score;
  assert.equal(score.goal, 50000);
  assert.equal(score.reached, 20);
  assert.ok(Math.abs(score.avg.gain - 3 * report.average[0][0].dealt - report.average[0][1].dealt) < 1e-6);
  const other = Battle.compare([ally], enemy, true);
  assert.equal(Battle.difference(other, report).delta.score, score.avg.gain);
  assert.equal(rules.nextScore(50000), 80000);
  assert.equal(rules.nextScore(1000000), null);
  const profile = rules.lineup(team, opts.choices[0]);
  const runs = [99, 100, 101].map((gain) => ({ score: { gain, raw: gain, bonus: 0 } }));
  const summary = rules.summarizeProgress(profile, runs).score;
  assert.equal(summary.reached, 2);
  assert.equal(summary.avg.gain, 100);
  assert.equal(summary.min, 99);
  assert.equal(summary.max, 101);
});

test('Lulu haste scales from AP and her second cast grants expiring health and five adjacent pulses', () => {
  for (const [stars, expected] of [
    [1, 0.8],
    [2, 0.9],
    [3, 1],
    [4, 1],
  ]) {
    const skill = rules.skill(slot('룰루').unit, stars);
    assert.equal(rules.haste({ skill, stars, ap: 1 }), expected);
  }
  const source = stationary('룰루', 2, { startMana: 60, maxMana: 60 });
  source.equipment = [{ stats: { manaRegen: 2, abilityPower: 100 } }];
  const partner = stationary('세트', 3, { ad: 10, as: 0.05 });
  const battle = Battle.compare([source, partner], [stationary('세트', 3)], true);
  const [lulu, sett] = battle.example[0];
  assert.equal(lulu.casts, 2);
  assert.equal(lulu.spellDamage, 5 * 60);
  assert.match(lulu.interactions.join(' '), /공속 \+145%/);
  assert.match(lulu.interactions.join(' '), /체력 \+520/);
  assert.equal(sett.maxHp, (1e6 * 1.8 + 75) * 1.3);
  assert.equal(sett.blocked, 0);
});

test('equipment verification gates combat rules independently of published patch notes', () => {
  const assess = (equipment, data = catalog) => rules.assess(data, equipment);
  assert.equal(assess(null).state, 'loading');
  for (const version of ['', 'different']) {
    assert.equal(assess(version).state, 'basic');
    assert.equal(assess(version).enabled, false);
  }
  const version = rules.combatRevision;
  assert.equal(assess(version).state, 'ready');
  assert.equal(assess(version, { ...catalog, dataVersion: '16.25.1' }).enabled, false);
  const pending = assess(version, { ...catalog, notes: { ...catalog.notes, revision: 'new' } });
  assert.equal(pending.enabled, true);
  assert.equal(pending.state, 'saved');
});

const tdAkali = '아칼리 (True Damage)';
const tdSquad = [tdAkali, '세나', '케넨', '야스오', '에코'].map((name, i) => slot(name, i + 1));

test('Akali boosts only the slash against actual tanks and moves behind an occupied target in either team', () => {
  const slash = stationary(tdAkali, 3, { startMana: 10000, maxMana: 10000 });
  const attack = (label, reverse = false) => {
    const enemies = [stationary(label, 3), stationary('바루스', 6)];
    const both = reverse ? [enemies, [slash]] : [[slash], enemies];
    return Battle.compare(...both, true, { traits: false }).example[Number(reverse)][0];
  };
  for (const reverse of [false, true]) {
    for (const tank of ['세트', '케넨', '가렌', '그라가스', '올라프']) {
      const a = attack(tank, reverse);
      assert.equal(a.casts, 1);
      // Kennen reduces both the slash and the bomb by 16 at two stars.
      assert.equal(a.spellDamage, 835 * 1.5 + 875 - (tank === '케넨' ? 32 : 0));
      assert.match(a.interactions.join(), /탱커 베기 1회 · 대상 뒤 이동 1회/);
    }
    const b = attack('바루스', reverse);
    assert.equal(b.spellDamage, 835 + 875);
    assert.match(b.interactions.join(), /탱커 베기 0회/);
  }
  const full = [
    stationary('세트', 3),
    stationary('세트', 2),
    stationary('세트', 4),
    { ...stationary('세트', 3), row: 2 },
    { ...stationary('세트', 4), row: 2 },
  ];
  const blocked = Battle.compare([slash], full, true, { traits: false }).example[0][0];
  assert.match(blocked.interactions.join(), /대상 뒤 이동 0회/);
  assert.ok(Math.abs(blocked.spellDamage - (835 * 1.5 + 875)) < 1e-6);
});
test('a slash guards against targeted spells for the cast window but is not spell immunity', () => {
  const cast = { startMana: 10000, maxMana: 10000 };
  const target = stationary(tdAkali, 3, cast);
  const enemy = stationary('니코', 3, cast);
  const run = (stats) => Battle.compare([stats], [enemy], true, { traits: false }).example[1][0].spellDamage;
  const guarded = run(target),
    plain = run(stationary(tdAkali, 3));
  assert.ok(plain > 0);
  assert.ok(Math.abs(guarded - plain * 0.7) < 1e-5);
  // At t=0 the marksman must skip a slashing Akali. The first basic
  // attack can acquire her again at 0.5s, when the guard has also ended.
  const only = stationary('바루스', 3, { ad: 100000, as: 0.001 });
  const round = (stats) =>
    Battle.compare([stationary(tdAkali, 3, { ...stats, hp: 1000 })], [only], true, { traits: false });
  assert.equal(round(cast).time, 0.75);
  assert.equal(round({}).time, 0.25);
});
test('True Damage A counts defeated units once and B handles entering loss streaks, draws and player recovery', () => {
  const foe = { hp: 0, bonus: {} };
  const clone = { hp: 0, bonus: { clone: {} } };
  const alive = { hp: 1, bonus: {} };
  for (const n of [3, 5]) {
    const own = tdSquad.slice(0, n);
    const a = rules.lineup(own, { bling: 47, side: 'A', freestyle: 3, losses: 2 });
    assert.deepEqual(a.choices, { side: 'A', bling: 47 });
    const b = rules.lineup(own, { bling: 47, side: 'B', freestyle: 3, losses: 2 });
    const calc = (p, team, enemy) => rules.trialProgress(p, team, enemy).bling;
    assert.equal(calc(a, [alive], [foe, foe, clone]).gain, n === 3 ? 19 : 28);
    assert.equal(calc(a, [foe], [alive, foe, clone]).gain, n === 3 ? 2 : 4);
    const lost = calc(b, [foe], [alive]);
    assert.equal(lost.gain, 30);
    assert.equal(lost.xp, n === 3 ? 0 : 2);
    assert.equal(lost.playerHp, lost.xp);
    assert.equal(calc(b, [alive], [foe]).gain, -4.7);
    assert.equal(calc(b, [alive], [alive]).gain, 0);
    assert.equal(calc(b, [foe], [foe]).gain, 0);
  }
});
test('Freestyle credits the strongest Akali, ignores copies and floors four assists before averaging', () => {
  const p = rules.lineup([...tdSquad, { ...slot(tdAkali, 6, 3) }], { side: 'B', freestyle: 3 });
  assert.deepEqual(
    p.bonuses.map((b, i) => (b.freestyle ? i : -1)).filter((i) => i >= 0),
    [5],
  );
  const team = p.bonuses.map((bonus) => ({ bonus, hp: 1 }));
  const dead = { hp: 0, contributors: new Set([team[5], team[5]]) };
  const other = { hp: 0, contributors: new Set([team[0]]) };
  const run = (enemies) => rules.trialProgress(p, team, enemies);
  const some = run([dead, other, { ...dead, hp: 1 }, { ...dead, bonus: { clone: {} } }]);
  assert.equal(some.bling.assists, 1);
  const both = rules.summarizeProgress(p, [some, run([other])]).bling;
  assert.equal(both.avg.playerHp, 2.5);
  assert.equal(both.avg.extra, 0.5);
  assert.equal(both.avg.xp, 2);
  const bad = rules.lineup(tdSquad, { side: 'B', losses: -10, freestyle: 4, bling: Infinity });
  assert.deepEqual(bad.choices, { side: 'B', bling: 0, losses: 0, freestyle: 0 });
  assert.deepEqual(rules.lineup(tdSquad.slice(0, 2), { side: 'B' }).choices, {});
});
test('actual Akali damage credits one assist, with record inputs isolated by team and comparison', () => {
  const team = [
    stationary(tdAkali, 3, { startMana: 10000, maxMana: 10000 }),
    stationary('케넨', 1),
    stationary('세나', 6),
  ];
  const enemy = [stationary('그라가스', 3, { hp: 500 })];
  const prev = { side: 'B', bling: 60, freestyle: 3, losses: 4 };
  const simulate = (side, opts = {}) =>
    Battle.compare(team, enemy, true, { choices: [{ ...prev, side }], ...opts });
  const a = simulate('A'),
    b = simulate('B');
  assert.equal(a.progress[0].bling.avg.gain, 17);
  assert.equal(b.progress[0].bling.avg.assists, 1);
  assert.equal(b.progress[0].bling.avg.playerHp, 1);
  const d = Battle.difference(a, b);
  assert.equal(d.delta.playerHp, 1);
  assert.equal(d.delta.bling, -23);
  assert.deepEqual(
    Battle.compare(enemy, team, true, { choices: [{}, prev] }).progress[1].bling,
    b.progress[0].bling,
  );
  for (const options of [{ traits: false }, { revision: 'future' }])
    assert.deepEqual(simulate('B', options).progress, [{}, {}]);
});

const illbeats = ['일라오이', '드레이븐', '브라움', '유미'].map((name, i) => slot(name, i + 1));
test('Illbeats uses diminishing marginal values, the 19.2 budget and a single four-member multiplier', () => {
  const mix = rules.mixer;
  assert.equal(rules.lineup([illbeats[0], illbeats[0]]).mix, null);
  for (const tier of [1, 2, 3]) {
    const budget = [0, 10, 16, 18][tier];
    const profile = rules.lineup(illbeats.slice(0, tier + 1));
    assert.equal(profile.mix.budget, budget);
    assert.equal(profile.mix.left, 0);
    assert.equal(profile.mix.fields.mixMode, 'balanced');
    for (const mixMode of mix.presets) {
      const active = mix.resolve(tier, { mixMode });
      assert.equal(active.left, 0);
      for (const key of mix.channels) {
        for (const n of [0, 1, 5, 9, 10]) {
          const next = mix.adjust(active, key, n);
          assert.equal(next.fields[key], n);
          assert.equal(mix.channels.reduce((sum, k) => sum + next.fields[k], 0) + next.left, budget);
          assert.ok(mix.channels.every((k) => next.fields[k] >= 0 && next.fields[k] <= 10));
          assert.equal(next.shared[key], next.full[key] / 2);
        }
      }
    }
  }
  const first = mix.resolve(1, { mixHp: 3, mixAd: 3, mixAp: 3, mixGold: 1 });
  assert.deepEqual(first.full, { mixHp: 5.2, mixAd: 10.2, mixAp: 9.4, mixGold: 3 });
  assert.deepEqual(mix.resolve(3, { mixAd: 10, mixAp: 8 }).full, {
    mixHp: 0,
    mixAd: 42,
    mixAp: 33,
    mixGold: 0,
  });
  assert.deepEqual(mix.resolve(3, { mixMode: 'economy' }).full, {
    mixHp: 19.8,
    mixAd: 0,
    mixAp: 0,
    mixGold: 36.3,
  });
  assert.equal(mix.resolve(1, { mixGold: 10 }).full.mixGold, 24.2);
});
test('Illbeats rejects invalid allocations, protects the budget on tier loss and never mutates the saved mix', () => {
  const { resolve, adjust } = rules.mixer;
  const invalid = resolve(1, { mixHp: Infinity, mixAd: -2, mixAp: 1.5, mixGold: '3', mixStage: 7 });
  assert.equal(invalid.left, 10);
  assert.equal(invalid.fields.mixStage, 2);
  const high = resolve(3, { mixHp: 8, mixAd: 25, mixGold: 10 });
  const copy = structuredClone(high);
  assert.equal(high.fields.mixAd, 10);
  assert.equal(high.fields.mixGold, 0);
  const low = resolve(1, high.fields);
  assert.deepEqual(low.fields, { mixMode: 'manual', mixStage: 2, mixHp: 8, mixAd: 2, mixAp: 0, mixGold: 0 });
  assert.deepEqual(adjust(high, 'mixAp', 10).fields, {
    mixMode: 'manual',
    mixStage: 2,
    mixHp: 4,
    mixAd: 4,
    mixAp: 10,
    mixGold: 0,
  });
  assert.deepEqual(high, copy);
  for (const bad of [NaN, -1, 11, 2.5]) assert.equal(adjust(high, 'mixAp', bad), high);
  assert.equal(adjust(high, 'other', 5), high);
});
test('Illbeats emblem enables full bonuses once and other allies receive half the mix', () => {
  const carrier = slot('바루스', 3, 2, ['DA_IllBeats19_Emblem']);
  const others = slot('직스', 4);
  const lineup = rules.lineup([illbeats[1], carrier, others], { mixHp: 2, mixAd: 4, mixAp: 4 });
  assert.equal(lineup.mix.tier, 1);
  const [member, holder, shared] = lineup.bonuses;
  for (const b of [member, holder]) {
    assert.equal(b.percentHp, 3.6);
    assert.equal(b.attackDamage, 13.4);
    assert.equal(b.abilityPower, 12.4);
  }
  assert.equal(shared.percentHp, 1.8);
  assert.equal(shared.attackDamage, 6.7);
  assert.equal(shared.abilityPower, 6.2);
  const duplicate = slot('브라움', 1, 2, ['DA_IllBeats19_Emblem']);
  assert.equal(rules.lineup([duplicate, illbeats[2]]).mix, null);
});
test('mixed stats reach health and hybrid spell scaling without leaking to opponents or disabled runs', () => {
  const ability = { startMana: 10000, maxMana: 10000 };
  const team = [stationary('드레이븐', 1), stationary('브라움', 2), stationary('바루스', 3, ability)];
  const enemy = [stationary('그라가스', 3)];
  const inputs = { mixHp: 2, mixAd: 4, mixAp: 4 };
  const run = (opts) => Battle.compare(team, enemy, true, { choices: [inputs], ...opts });
  const a = run({});
  const empty = run({ choices: [{ mixMode: 'manual' }] });
  assert.equal(a.example[0][0].maxHp, 1800000 * 1.036);
  assert.equal(a.example[0][2].maxHp, 1800000 * 1.018);
  assert.ok(Math.abs(a.example[0][2].spellDamage - (370 * 1.067 + 45 * 1.062)) < 1e-6);
  assert.equal(a.example[1][0].maxHp, 1800000);
  assert.equal(empty.example[0][2].spellDamage, 415);
  for (const options of [{ traits: false }, { revision: 'future' }]) {
    const off = run(options);
    assert.equal(off.example[0][0].maxHp, 1800000);
    assert.deepEqual(off.progress, [{}, {}]);
  }
});
test('Illbeats gold expectation uses credited kills, excludes clones and does not draw random numbers', () => {
  const settings = { mixMode: 'economy', mixStage: 5 };
  const p = rules.lineup([illbeats[1], illbeats[2], slot('바루스')], settings);
  const team = p.bonuses.map((bonus) => ({ bonus }));
  const clone = { bonus: { clone: {} } };
  for (const actor of team) rules.onKill(actor, team, null, { bonus: {} });
  rules.onKill(team[0], team, null, clone);
  rules.onKill({ ...clone, bonus: { ...clone.bonus, mixGold: 24.2 } }, team, null, { bonus: {} });
  const result = rules.trialProgress(p, team, []).mix;
  assert.equal(result.members, 2);
  assert.equal(result.others, 1);
  assert.equal(result.gain, 1.21);
  assert.ok(Math.abs(result.atLeastOne - (1 - 0.758 ** 2 * 0.879)) < 1e-12);
  const none = rules.trialProgress(
    p,
    p.bonuses.map((bonus) => ({ bonus })),
    [],
  ).mix;
  assert.equal(none.atLeastOne, 0);
  const combined = rules.summarizeProgress(p, [{ mix: result }, { mix: none }]).mix;
  assert.equal(combined.avg.atLeastOne, result.atLeastOne / 2);
  const cast = { startMana: 10000, maxMana: 10000 };
  const own = [stationary('드레이븐', 3, cast), stationary('브라움', 6)];
  const foe = [stationary('올라프', 3, { hp: 80 })];
  const run = (mixStage) => Battle.compare(own, foe, true, { choices: [{ ...settings, mixStage }] });
  const early = run(2),
    late = run(5);
  assert.equal(early.progress[0].mix.avg.members, 1);
  assert.ok(Math.abs(early.progress[0].mix.avg.gain - 0.242) < 1e-6);
  assert.ok(Math.abs(Battle.difference(early, late).delta.mix - 0.242) < 1e-6);
  assert.deepEqual(early.outcomes, late.outcomes);
  assert.deepEqual(early.average, late.average);
  const mirror = (mixStage) => Battle.compare(foe, own, true, { choices: [{}, { ...settings, mixStage }] });
  assert.deepEqual(Battle.difference(mirror(2), mirror(5)).issues, ['상대 특성 설정']);
});

const rockBand = ['바루스', '올라프', '카밀', '스웨인', '로크', '베인', '파이크'].map((name, i) => ({
  ...stationary(name, i + 1),
  row: 3,
}));
test('Infernal Idol uses only the strongest stars per Rock member and the selected stage', () => {
  const weak = rockBand.slice(0, 2);
  assert.equal(rules.lineup(weak).idol, null);
  const emblem = slot('세트', 1, 3, ['DA_DemonVision19_Emblem']);
  const duplicate = { ...rockBand[0], stars: 3, row: 2 };
  const p = rules.lineup([...weak, duplicate, emblem], { rockStage: 3 });
  assert.equal(p.idol.idol.stars, 8);
  assert.equal(p.idol.idol.tier, 1);
  assert.equal(p.idol.unit.stats.hp, 1453);
  assert.equal(p.bonuses.at(-1).attackDamage, 80);
  assert.equal(p.bonuses.at(-1).abilityPower, 80);
  assert.equal(p.bonuses.at(-1).health, 75); // Sett shares his HEARTSTEEL health.
  assert.equal(p.summary.find((t) => t.name === '락').count, 3);
  assert.equal(p.bonuses.at(-1).clone, null);
  assert.deepEqual(p.idol.equipment, []);
  assert.equal(rules.lineup(rockBand, { rockStage: 4 }).idol.unit.stats.hp, 3378);
  assert.equal(rules.lineup(rockBand, { rockStage: 6 }).idol.unit.stats.hp, 4690);
  assert.equal(rules.lineup(rockBand, { rockStage: 'bad' }).choices.rockStage, 4);
});
test('the Idol cannot overlap champions, beach instruments, clones or other reserved cells', () => {
  const team = [
    ...rockBand.slice(0, 3),
    { ...slot('라칸', 4), row: 2 },
    slot('애쉬', 2),
    slot('그레이브즈', 6),
    slot('자크', 7),
  ];
  const forced = rules.lineup(team, { beach1: '1/4', clone1: '1/3', clone2: '1/5', idol: '1/4' });
  assert.equal(forced.choices.beach1, '1/4');
  assert.equal(forced.copies.length, 2);
  assert.equal(forced.summons.length, 3);
  assert.equal(
    new Set([...team, ...forced.summons].map((s) => s.row + '/' + s.column)).size,
    team.length + 3,
  );
  assert.notEqual(forced.choices.idol, '1/4');
  assert.equal(rules.lineup(team, { idol: '4/7' }).choices.idol, '4/7');
  const blocked = Array.from({ length: 28 }, (_, i) => 1 + Math.floor(i / 7) + '/' + (1 + (i % 7)));
  assert.equal(rules.lineup(team, {}, blocked).idol, null);
  assert.equal(rules.lineup(team, { idol: '' }).idol, null);
  assert.equal(rules.lineup(team, { idol: '2/8' }).idol.row, 1);
});
test('Rock healing only uses effective Rock damage while the Idol is alive and stays isolated per trial', () => {
  for (const n of [3, 4, 7]) {
    const p = rules.lineup([...rockBand.slice(0, n), slot('직스')]);
    const make = () => p.bonuses.map((bonus) => ({ bonus, hp: 1000 }));
    const friends = make(),
      other = make();
    rules.setup(friends, [], Battle.distance);
    rules.setup(other, [], Battle.distance);
    const idol = friends.at(-1);
    const healing = [];
    const damage = (src) =>
      rules.onDamage(src, { hp: 100 }, 400, false, false, friends, 1, (a, t, hp) => healing.push(hp));
    damage(friends.at(-2));
    damage(idol);
    assert.deepEqual(healing, []);
    damage(friends[0]);
    assert.equal(idol.rockDamage, n >= 4 ? 400 : 0);
    idol.hp = 0;
    damage(friends[0]);
    assert.deepEqual(healing, n >= 4 ? [40] : []);
    assert.equal(other.at(-1).rockDamage, 0);
    assert.equal(p.bonuses.at(-1).rockDamage, undefined);
  }
});
test('a 5 Rock beam chooses a line and attenuates it in order, while 3 and 4 Rock use only slams', () => {
  const targets = [
    stationary('그라가스', 3),
    { ...stationary('그라가스', 3), row: 2 },
    { ...stationary('그라가스', 2), row: 3 },
  ];
  const run = (n) =>
    Battle.compare(rockBand.slice(0, n), targets, true, { choices: [{ idol: '1/4' }] }).example[0].at(-1);
  for (const n of [3, 4]) {
    const t = run(n);
    assert.equal(t.name, '지옥의 우상');
    assert.equal(t.casts, 0);
    assert.match(t.interactions.join(), /강타 [1-9]/);
  }
  const beam = run(5);
  assert.ok(beam.casts > 0);
  assert.ok(Math.abs(beam.spellDamage - beam.casts * 450 * 2 * (1 + 0.6 + 0.36)) < 1e-6);
});
test('7 Rock repeats only the last three seconds of effective damage, split across two bolts without recursion', () => {
  const solo = rockBand.map((slot, i) =>
    i ? slot : { ...slot, unit: { ...slot.unit, stats: { ...slot.unit.stats, ad: 100, as: 0.001 } } },
  );
  for (const targets of [
    [stationary('그라가스', 4)],
    [stationary('그라가스', 4), stationary('그라가스', 5)],
  ]) {
    const run = Battle.compare(solo, targets, false);
    const a = run.example[0];
    assert.ok(a[0].dealt > 0);
    assert.ok(Math.abs(a.at(-1).spellDamage - a[0].dealt * 0.18) < 1e-6);
    assert.match(a.at(-1).interactions.join(), /탄환 발사 8발/);
    assert.equal(a.at(-1).casts, 0);
  }
});
test('the Idol stays separate from board slots, comparison settings, stale rules and equipment', () => {
  const team = rockBand.slice(0, 5),
    enemy = [stationary('그라가스')];
  const original = structuredClone(team);
  const run = (opts = {}) => Battle.compare(team, enemy, true, opts);
  const early = run({ choices: [{ rockStage: 2 }] });
  const late = run({ choices: [{ rockStage: 6 }] });
  assert.equal(early.lineups[0].length, 5);
  assert.equal(early.average[0].length, 6);
  const delta = Battle.difference(early, late);
  assert.equal(delta.changes.length, 0);
  assert.equal(delta.settings[0].key, 'rockStage');
  assert.ok(delta.delta.idolHp > 0);
  for (const options of [{ traits: false }, { revision: 'future' }, { choices: [{ idol: '' }] }])
    assert.equal(run(options).average[0].length, 5);
  const mirror = (stage) => Battle.compare(enemy, team, true, { choices: [{}, { rockStage: stage }] });
  assert.deepEqual(Battle.difference(mirror(2), mirror(4)).issues, ['상대 특성 설정']);
  assert.equal(mirror(4).example[1].at(-1).name, '지옥의 우상');
  assert.deepEqual(original, team);
});

const once = { startMana: 10000, maxMana: 10000 };
const statLine = (report, i, key, side = 0) => report.average[side][i].counters.find((c) => c.key === key);
test('Locke pierces a four-hex path, stacks three marks per target and blinks without hitting a distant unit', () => {
  const actor = stationary('로크', 3, once);
  actor.unit.ability = structuredClone(actor.unit.ability);
  actor.unit.ability.effects[0].values = [0, 0, 0]; // Isolate the cast from passive on-hit damage.
  const line = [
    stationary('카밀', 3),
    { ...stationary('카밀', 3), row: 4 },
    { ...stationary('카밀', 7), row: 4 },
  ];
  const original = structuredClone([actor, line]);
  const r = Battle.compare([actor], line, true, { traits: false });
  const nails = 22 * (1 + 1.15 + 1.3);
  assert.ok(Math.abs(r.example[1][0].taken - nails) < 1e-5);
  assert.ok(Math.abs(r.example[1][1].taken - (nails + 185 * 1.45)) < 1e-5);
  assert.equal(r.example[1][2].taken, 0);
  assert.equal(statLine(r, 0, 'warps').active, 20);
  assert.equal(statLine(r, 0, 'nailHits').total, 120);
  assert.match(r.example[0][0].interactions.join(), /표식 최대 3개 · 가장 먼 대상 4칸/);
  assert.deepEqual([actor, line], original);
});
test('Locke marks amplify only that caster and are trial-local including on-hit magic damage', () => {
  const actor = stationary('로크', 3, once),
    copy = stationary('로크', 4);
  const target = [stationary('카밀', 3)];
  const run = (team) => Battle.compare(team, target, true, { traits: false });
  const normal = run([copy]);
  const together = run([actor, copy]);
  assert.equal(together.example[0][1].spellDamage, normal.example[0][0].spellDamage);
  const after = run([actor]);
  assert.deepEqual(after, run([actor]));
  assert.equal(statLine(together, 1, 'nailHits').active, 0);
  assert.equal(statLine(after, 0, 'warps').active, 0);
  const onHit = (after.example[0][0].spellDamage - 22 * 3.45 - 185 * 1.45) / (75 * 1.45);
  assert.ok(onHit > 0 && Math.abs(onHit - Math.round(onHit)) < 1e-6);
});
test('Vayne tumbles on attacks, shares one cooldown with casting and scales her brief guard with ability power', () => {
  const actor = stationary('베인', 3, { ...once, range: 5 });
  const foe = stationary('카밀', 3, { ad: 100, as: 0.25 });
  const run = (spells, extra = 0) =>
    Battle.compare(
      [{ ...actor, equipment: [{ id: 'test', stats: { abilityPower: extra } }] }],
      [foe],
      spells,
      { traits: false },
    );
  // Keep movement and attack rolls identical. A synthetic zero-AP item
  // suppresses the guard amount without changing the attack RNG stream.
  const plain = run(true, -100),
    guard = run(true),
    boosted = run(true, 50);
  assert.equal(statLine(guard, 0, 'rolls').total, 10 * 20);
  assert.equal(statLine(guard, 0, 'guardedHits').total, 10 * 20);
  assert.equal(statLine(guard, 0, 'rolls').active, 20);
  assert.ok(Math.abs(guard.example[0][0].taken - plain.example[0][0].taken * 0.6) < 1e-6);
  assert.ok(Math.abs(boosted.example[0][0].taken - plain.example[0][0].taken * 0.4) < 1e-6);
  const fast = Battle.compare(
    [actor],
    [{ ...foe, unit: { ...foe.unit, stats: { ...foe.unit.stats, as: 0.5 } } }],
    true,
    { traits: false },
  );
  assert.equal(statLine(fast, 0, 'guardedHits').total, 10 * 20);
  assert.equal(statLine(run(false), 0, 'rolls'), undefined);
  assert.equal(guard.example[0][0].casts, 1);
});
test('Pyke reacts once when ally damage crosses his AP-scaled threshold and skips outright kills', () => {
  const attacker = stationary('바루스', 2, once);
  const run = (hp, ap = 0) =>
    Battle.compare(
      [attacker, { ...stationary('파이크', 4), equipment: [{ id: 'test', stats: { abilityPower: ap } }] }],
      [stationary('카밀', 3, { hp })],
      true,
      { traits: false },
    );
  const low = run(250),
    high = run(260),
    boosted = run(260, 50),
    lethal = run(200);
  assert.equal(low.example[0][1].casts, 1);
  assert.equal(low.example[0][1].spellDamage, 35);
  assert.equal(statLine(low, 1, 'reactions').total, 20);
  assert.equal(statLine(high, 1, 'reactions').total, 0);
  assert.equal(statLine(boosted, 1, 'reactions').active, 20);
  assert.equal(statLine(lethal, 1, 'reactions').total, 0);
  assert.equal(low.totals[0], 20);
});
test('Pyke executes below the cutoff on the main target and diagonal splash, not on a horizontal neighbor', () => {
  const actor = stationary('파이크', 3, once);
  const center = stationary('카밀', 3, { hp: 280 });
  const diagonal = { ...stationary('카밀', 3, { hp: 80 }), row: 2 };
  const horizontal = stationary('카밀', 4, { hp: 80 });
  const result = Battle.compare([actor], [center, diagonal, horizontal], true, { traits: false });
  assert.deepEqual(
    result.example[1].map((t) => t.hp),
    [0, 0, 144],
  );
  assert.equal(statLine(result, 0, 'executions').total, 40);
  assert.equal(statLine(result, 0, 'reactions').total, 0);
  assert.equal(result.example[0][0].spellDamage, 648);
  const pct = actor.unit.ability.effects.filter((e) => e.percent).map((e) => e.values[0] / 100);
  assert.deepEqual(rules.skill(actor.unit, 3).execute, [pct[0], pct[0], pct[1]]);
});
test('Camille kicks in a forward cone, then fires one hook after switching from a defeated target', () => {
  const actor = stationary('카밀', 4, once);
  const enemy = [
    stationary('바루스', 3, { hp: 200 }),
    { ...stationary('바루스', 4), row: 2 },
    stationary('바루스', 7),
  ];
  const a = Battle.compare([actor], enemy, true, { traits: false });
  assert.equal(statLine(a, 0, 'kickHits').total, 40);
  assert.equal(statLine(a, 0, 'hooks').total, 20);
  assert.deepEqual(
    a.example[1].map((t) => t.taken),
    [360, 515, 0],
  );
  const b = Battle.compare(
    [actor],
    enemy.map((t) => ({ ...t, unit: { ...t.unit, stats: { ...t.unit.stats, hp: 10000 } } })),
    true,
    { traits: false },
  );
  assert.equal(statLine(b, 0, 'hooks').active, 0);
});

test('counter comparisons include zero-trigger fights, group duplicates and refuse mismatched rules', () => {
  const camille = stationary('카밀', 4, once);
  const targets = [stationary('바루스', 3, { hp: 200 }), stationary('바루스', 4)];
  const a = Battle.compare([camille], targets, true, { traits: false });
  const hooks = statLine(a, 0, 'hooks');
  assert.ok(hooks.active > 0 && hooks.active < a.trials);
  assert.equal(hooks.total, hooks.active);
  const b = Battle.compare([camille, { ...camille, column: 1 }], targets, true, { traits: false });
  const c = Battle.difference(a, b);
  const from = hooks.total / 20,
    to = (statLine(b, 0, 'hooks').total + statLine(b, 1, 'hooks').total) / 20;
  assert.notEqual(from, to);
  assert.deepEqual(
    c.counterChanges.filter((t) => t.label === '갈고리'),
    [{ name: '카밀', label: '갈고리', from, to }],
  );
  assert.deepEqual(Battle.difference(a, a).counterChanges, []);
  const other = Battle.compare([camille], targets, true, { traits: false, revision: 'future' });
  assert.deepEqual(other.average[0][0].counters, []);
  assert.ok(Battle.difference(a, other).issues.includes('패치 또는 실험 조건'));
});
test('Pyke can react to a new crossing after revival and still use a regular cast', () => {
  const teammate = stationary('바루스', 2, once);
  const pyke = stationary('파이크', 4);
  const run = (foe) => Battle.compare([teammate, pyke], [foe], true, { traits: false });
  const target = stationary('올라프', 3, { hp: 250 });
  const report = run(target);
  // First life loses 415 to Varus, leaving 35. After revival Olaf heals
  // 82 and loses 5 * 99 to decay, crossing 10% again with 37 HP.
  assert.equal(report.example[1][0].healed, 82);
  assert.equal(report.example[0][1].casts, 2);
  assert.equal(statLine(report, 1, 'reactions').total, 40);
  assert.equal(report.example[0][1].spellDamage, 35 + 37);
  const fresh = Battle.compare(
    [teammate, { ...pyke, unit: { ...pyke.unit, stats: { ...pyke.unit.stats, ...once } } }],
    [stationary('카밀', 3, { hp: 250 })],
    true,
    { traits: false },
  );
  assert.equal(fresh.example[0][1].casts, 2);
  assert.equal(statLine(fresh, 1, 'reactions').total, 20);
});

const paintAkali = '아칼리 (K/DA)';
const dummyAt = (column, row = 1) => ({ ...stationary('바루스', column), row });
const kdaFoes = () => [dummyAt(4), dummyAt(5, 2), dummyAt(1), dummyAt(4, 4)];
const soloSkills = (own, opponents) => Battle.compare(own, opponents, true, { traits: false });
function chargedCaster(name, regen, column = 4, startMana = 10) {
  return {
    ...stationary(name, column, { maxMana: 10, startMana }),
    equipment: [{ stats: { manaRegen: regen } }],
  };
}
test('K/DA Akali paints new lines before repeating, then ignites the union once per target', () => {
  const report = soloSkills([chargedCaster(paintAkali, 0.6)], kdaFoes());
  const [first, second, third] = report.frames;
  assert.equal(report.frames.length, 3);
  assert.deepEqual(
    first.units.filter((u) => u.hits).map((u) => u.index),
    [1, 2],
  );
  assert.equal(first.landing, '0/5');
  assert.deepEqual(
    second.units.filter((u) => u.hits).map((u) => u.index),
    [4],
  );
  assert.deepEqual(
    third.units.filter((u) => u.ignited).map((u) => u.index),
    [1, 2, 3, 4],
  );
  assert.equal(third.units[3].hits, 2);
  for (const t of report.example[1]) assert.equal(t.taken, 120 + 390 * 1.08);
  assert.equal(statLine(report, 0, 'paintedTargets').total, 80);
  assert.equal(statLine(report, 0, 'igniteHits').total, 80);
});
test('paint helps later allied casts only, never stacks twice and resets with every trial', () => {
  const painter = stationary(paintAkali, 4, once),
    archer = stationary('바루스', 3, once);
  const before = soloSkills([archer, painter], [dummyAt(4)]);
  const after = soloSkills([painter, { ...painter, column: 5 }, archer], [dummyAt(4)]);
  assert.equal(before.example[0][0].dealt, 415);
  assert.equal(after.example[0][0].dealt, 120);
  assert.equal(after.example[0][1].dealt, 120 * 1.08);
  assert.equal(after.example[0][2].dealt, 415 * 1.08);
  assert.equal(statLine(after, 1, 'paintedTargets').total, 0);
  assert.equal(after.average[0][0].spellDamage, 120);
  const future = Battle.compare([painter], [dummyAt(4)], true, { revision: 'future' });
  assert.deepEqual(future.frames, []);
  assert.deepEqual(future.average[0][0].counters, []);
});
test('a unit walking onto a painted tile takes increased damage even without a direct mark', () => {
  const painter = stationary(paintAkali, 4, once),
    archer = chargedCaster('바루스', 0.4, 5, 0);
  const report = soloSkills([painter, archer], [dummyAt(4), stationary('바루스', 1, { range: 1 })]);
  const [first, late] = report.frames;
  assert.ok(!first.units[3].hits);
  const moved = late.units[3];
  assert.ok(first.paint.includes(moved.y + '/' + moved.x));
  assert.equal(moved.damage, 415 * 1.08);
});
test('Ahri keeps her fox fires on the enhanced cast and divides them only inside two hexes', () => {
  const report = soloSkills([chargedCaster('아리', 0.4)], kdaFoes());
  assert.equal(report.frames.length, 2);
  assert.equal(report.frames[0].units[1].hits, 6);
  assert.deepEqual(
    report.frames[1].units.slice(1).map((u) => u.damage || 0),
    [350 + 4 * 40, 4 * 40, 0, 0],
  );
  assert.equal(statLine(report, 0, 'foxShots').total, 14 * 20);
  assert.equal(statLine(report, 0, 'flowCasts').active, 20);
  const longer = soloSkills([chargedCaster('아리', 2)], [dummyAt(4)]);
  assert.deepEqual(
    longer.frames.slice(0, 6).map((f) => f.units[1].hits),
    [6, 9, 10, 13, 14, 15],
  );
});
test('Evelynn opens behind the target and guards spells only while three other allies survive', () => {
  const actor = stationary('이블린', 4);
  const guarded = (n) =>
    soloSkills([actor, ...[dummyAt(7), dummyAt(6), dummyAt(1)].slice(0, n)], [stationary('바루스', 4, once)]);
  const three = guarded(3),
    two = guarded(2);
  assert.equal(statLine(three, 0, 'blinks').total, 20);
  assert.equal(three.frames[0].units[0].y, 2);
  assert.equal(three.example[0][0].taken, 415 * 0.5);
  assert.equal(two.example[0][0].taken, 415);
  assert.equal(statLine(two, 0, 'veilHits').active, 0);
  const delayed = soloSkills(
    [actor, dummyAt(7), dummyAt(1), dummyAt(6)],
    [chargedCaster('바루스', 0.4, 4, 0)],
  );
  assert.equal(delayed.example[0][0].taken, 415);
});
test('Evelynn can be hit by spells but cannot be acquired for a basic attack in her first 15s', () => {
  const fast = stationary('바루스', 4, { ad: 20, as: 1, maxMana: 10 });
  const report = soloSkills([stationary('이블린', 4)], [fast]);
  assert.ok(report.frames[0].time >= 15 && report.frames[0].time <= 16);
  const hits = soloSkills([stationary('이블린', 4, once)], [dummyAt(4), dummyAt(4, 4), dummyAt(5, 2)]);
  assert.deepEqual(
    hits.example[1].map((t) => t.taken),
    [345, 0, 135],
  );
});

test('Neeko grows on a kill by her flowers and the next cast uses her new spell power', () => {
  const report = soloSkills([chargedCaster('니코', 0.4)], [stationary('바루스', 4, { hp: 150 }), dummyAt(1)]);
  assert.equal(statLine(report, 0, 'flowerKills').total, 20);
  assert.equal(report.frames[0].units[1].damage, 270);
  assert.ok(Math.abs(report.frames[1].units[1].damage - 333.3) < 1e-6);
  assert.equal(report.frames[1].units[1].index, 2);
  const reset = soloSkills([stationary('니코', 4, once)], [dummyAt(4)]);
  assert.equal(reset.example[0][0].dealt, 330);
});
test('Leona distributes seven beams to nearby foes, stripping MR separately and showing shield absorption', () => {
  const leona = stationary('레오나', 4, once);
  const report = soloSkills([leona], kdaFoes());
  assert.deepEqual(
    report.frames[0].units.slice(1).map((u) => u.hits || 0),
    [4, 3, 0, 0],
  );
  assert.equal(statLine(report, 0, 'beamTargets').total, 40);
  assert.ok(report.example[1][1].taken > 3 * 75);
  const clash = soloSkills([leona], [stationary('바루스', 4, once)]);
  assert.equal(clash.frames[0].units[0].shield, 775);
  assert.equal(clash.frames[1].units[0].absorbed, 415);
  assert.equal(clash.frames[1].units[0].damage, 0);
});
test('the first-trial skill viewer is a serializable snapshot with distinct positions and stable actor indices', () => {
  const a = [slot(paintAkali, 2), slot('아리', 4), slot('이블린', 3), slot('레오나', 1)];
  const b = [slot('카밀', 4), slot('로크', 3), slot('베인', 1), slot('파이크', 2)];
  const r = Battle.compare(a, b, true);
  assert.ok(r.frames.length > 0);
  assert.deepEqual(JSON.parse(JSON.stringify(r.frames)), r.frames);
  const count = r.average.flat().length;
  let prev = -1;
  for (const frame of r.frames) {
    assert.ok(frame.time >= prev);
    prev = frame.time;
    assert.ok(frame.units.some((u) => u.index === frame.actor));
    const cells = new Set(frame.units.map((u) => u.y + '/' + u.x));
    assert.equal(cells.size, frame.units.length);
    if (frame.landing) assert.ok(!cells.has(frame.landing));
    for (const u of frame.units)
      assert.ok(u.index >= 0 && u.index < count && u.x >= 0 && u.x < 7 && u.y >= 0 && u.y < 8);
  }
  assert.deepEqual(Battle.compare(a, b, false).frames, []);
});

const classical = (team, enemies) => Battle.compare(team, enemies, true);
const classicNasus = () => stationary('나서스', 7);
const classicKat = () => stationary('카타리나', 4, once);
const classicRenata = () => stationary('레나타 글라스크', 4, once);

test('Katarina spins around the caster before the single hit and the ensemble counts distinct enemy-seconds', () => {
  const own = [classicKat(), classicNasus()];
  const enemy = [dummyAt(3), dummyAt(4), dummyAt(5)];
  const r = classical(own, enemy);
  const p = r.progress[0].classic;
  assert.equal(p.tier, 1);
  assert.equal(p.avg.seconds, 16);
  assert.equal(p.avg.gain, 2);
  assert.equal(r.frames[0].units.filter((u) => u.charmed).length, 2);
  assert.deepEqual(
    r.example[1].map((t) => t.taken).sort((a, b) => a - b),
    [0, 180 * 1.08, 540 * 1.08],
  );
  assert.equal(statLine(r, 0, 'charms').total, 40);
  const off = soloSkills(own, enemy);
  assert.equal(off.progress[0].classic, undefined);
  assert.equal(off.example[0][0].dealt, 720);
  assert.equal(off.example[1][0].charmLog, undefined);
  assert.equal(Battle.compare(own, enemy, false).progress[0].classic.avg.seconds, 0);
});
test('charm overlap does not shorten or double-count and times stay on the correct team', () => {
  const r = classical([classicKat(), classicRenata()], [dummyAt(4)]);
  assert.deepEqual(r.example[1][0].charmLog, [{ source: '카타리나', from: 0, to: 8, passive: false }]);
  assert.equal(r.progress[0].classic.avg.seconds, 8);
  const swapped = classical([dummyAt(4)], [classicRenata(), classicKat()]);
  assert.equal(swapped.progress[1].classic.avg.gain, 1);
  assert.equal(swapped.progress[1].classic.avg.seconds, 8);
  assert.deepEqual(swapped.progress[0], {});
  assert.ok(!swapped.example[1][0].charmLog);
});
test('Renata grants six seconds against lower rank enemies, favors fresh secondary targets and scales future ticks', () => {
  const own = [classicRenata(), classicNasus()];
  const targets = [dummyAt(4), dummyAt(5), { ...dummyAt(1), stars: 1 }];
  const r = classical(own, targets);
  assert.deepEqual(
    r.example[1].map((t) => t.charmLog[0].to),
    [3, 3, 6],
  );
  assert.equal(r.progress[0].classic.avg.seconds, 12);
  // Three enemies reach six seconds together at 2s. The third stays until 6s.
  assert.ok(Math.abs(r.example[1][0].taken - (520 / 15) * (1.08 + 4 * 1.09 + 10 * 1.1)) < 1e-6);
  const b = classical([chargedCaster('레나타 글라스크', 1), classicNasus()], [...targets, dummyAt(7)]);
  assert.ok(b.example[1].every((t) => t.taken > 0));
  assert.equal(b.example[1][3].charmLog[0].from, 10);
});
test('Nasus only charms smaller enemies in the two-hex zone and ends the effect at five seconds', () => {
  const team = [stationary('나서스', 4, once), stationary('사미라', 7)];
  const small = (column) => stationary('바루스', column, { hp: 10000 });
  const r = classical(team, [small(3), dummyAt(4), small(7)]);
  assert.deepEqual(r.example[1][0].charmLog, [{ source: '나서스', from: 1, to: 5, passive: false }]);
  assert.equal(r.example[1][1].charmLog, undefined);
  assert.equal(r.example[1][2].taken, 0);
  assert.equal(r.progress[0].classic.avg.seconds, 4);
});
test('Samira only charms on actual critical hits and damage reduction covers non-classical allies', () => {
  const samira = stationary('사미라', 4, once);
  const foe = [dummyAt(4)];
  assert.equal(classical([samira, classicNasus()], foe).progress[0].classic.avg.seconds, 0);
  const gear = [{ id: 'DA_InfinityEdge', stats: { critChance: 100 } }];
  const empowered = classical([{ ...samira, equipment: gear }, classicNasus()], foe);
  assert.equal(empowered.progress[0].classic.avg.seconds, 7);
  assert.equal(statLine(empowered, 0, 'charms').total, 20);
  const ally = dummyAt(4);
  const r = classical(
    [ally, { ...classicRenata(), column: 1 }, classicNasus()],
    [stationary('바루스', 4, once)],
  );
  assert.equal(r.example[0][0].taken, 415 * 0.9);
});
test('Jhin converts speed only once and starts piercing on the fourth sequence', () => {
  const actor = stationary('진', 4, { as: 0.4, ad: 40 });
  const own = [actor, classicNasus()],
    foes = [dummyAt(4), dummyAt(5, 2)];
  const r = classical(own, foes);
  const b = classical([{ ...actor, equipment: [{ stats: { attackSpeed: 50 } }] }, classicNasus()], foes);
  assert.equal(statLine(r, 0, 'pierced').total, 4 * 20);
  assert.equal(statLine(r, 0, 'violinShots').total, 40 * 20);
  assert.deepEqual(r.average[0][0].counters, b.average[0][0].counters);
  assert.equal(r.example[0][0].range, 12);
  assert.ok(r.example[1][1].taken > 0);
  const ratio = b.example[0][0].dealt / r.example[0][0].dealt;
  assert.ok(ratio > 1.35 && ratio < 1.4);
  assert.equal(r.progress[0].classic.avg.seconds, 40);
});

test('Thresh drains star- and AP-scaled max HP only in range, with guard and farthest free charm every 6s', () => {
  const team = [stationary('쓰레쉬', 4, once), classicNasus()];
  const r = classical(team, [stationary('바루스', 4, once), dummyAt(7)]);
  assert.equal(r.example[0][0].taken, 415 * 0.85);
  assert.equal(r.example[1][0].maxHp, 1800000 - 75);
  assert.equal(r.example[1][1].maxHp, 1800000);
  assert.equal(r.example[1][1].charmLog[0].from, 6);
  assert.equal(r.example[1][0].charmLog[0].from, 12);
  assert.equal(r.progress[0].classic.avg.seconds, 62);
  for (const [stars, loss] of [
    [1, 50],
    [2, 75],
    [3, 1000],
  ]) {
    const buffed = { ...team[0], stars, equipment: [{ stats: { abilityPower: 50 } }] };
    const run = soloSkills([buffed], [dummyAt(3), dummyAt(4), dummyAt(5), dummyAt(7)]);
    assert.equal(statLine(run, 0, 'drainTargets').total, 60);
    assert.equal(run.example[0][0].maxHp, 1e6 * [1, 1.8, 3.24][stars - 1] + 3 * loss * 1.5);
  }
  const interrupted = soloSkills(
    [stationary('쓰레쉬', 4, { hp: 10, ...once })],
    [stationary('바루스', 4, once)],
  );
  assert.equal(interrupted.example[1][0].maxHp, 1800000);
});
test('Vladimir follows debuff windows, targets his three nearest and adds an all-board fifth cast', () => {
  const v = stationary('블라디미르', 4);
  const passive = classical([stationary('릴리아', 3, once), v, classicNasus()], [dummyAt(3)]);
  assert.equal(passive.progress[0].classic.avg.seconds, 5);
  assert.equal(passive.example[1][0].charmLog[0].passive, true);
  const paint = classical([stationary(paintAkali, 5, once), v, classicNasus()], [dummyAt(4)]);
  assert.equal(paint.progress[0].classic.avg.seconds, 40);
  const foes = [dummyAt(4), dummyAt(3), dummyAt(1), dummyAt(7)];
  const r = classical([chargedCaster('블라디미르', 1.2), classicNasus()], foes);
  assert.equal(statLine(r, 0, 'chandeliers').total, 20);
  assert.equal(r.frames.length, 5);
  assert.equal(r.frames[0].units.filter((t) => t.hits).length, 3);
  assert.equal(r.frames[4].units.filter((t) => t.hits).length, 4);
  assert.equal(r.frames[4].units.filter((t) => t.hits === 2).length, 3);
});
test('rose healing counts effective health only, recruitment is an expectation and revival counts once', () => {
  const team = [
    chargedCaster('카타리나', 0.4, 4, 0),
    classicNasus(),
    stationary('블라디미르', 6),
    stationary('사미라', 1),
    stationary('레나타 글라스크', 2),
    stationary('쓰레쉬', 3),
  ];
  const enemy = [stationary('바루스', 4, { hp: 200, ...once })];
  const run = (n) => classical(team.slice(0, n), enemy);
  const two = run(2),
    four = run(4),
    six = run(6);
  assert.equal(two.progress[0].classic.avg.healing, 0);
  assert.equal(four.progress[0].classic.avg.healing, 415);
  assert.equal(four.progress[0].classic.avg.kills, 1);
  assert.equal(four.progress[0].classic.avg.expected, 0);
  assert.ok(Math.abs(six.progress[0].classic.avg.expected - 0.15) < 1e-6);
  assert.equal(six.lineups[0].length, 6);
  assert.equal(Battle.difference(two, four).delta.roses, 415);
  const death = classical(
    [classicKat(), ...team.slice(1, 4)],
    [stationary('올라프', 4, { hp: 100 }), dummyAt(7)],
  );
  assert.equal(death.example[1][0].taken, 360);
  assert.equal(death.progress[0].classic.avg.kills, 1);
});
test('the comparison reports per-trial charm thresholds and first-seed time bands, never the enemy sum', () => {
  const team = [classicKat(), classicNasus()];
  const enemy = [dummyAt(3), dummyAt(4), dummyAt(5)];
  const a = classical(team, enemy);
  const b = classical([{ ...team[0], column: 5 }, team[1]], enemy);
  assert.equal(a.exampleSeconds, 40);
  const c = classical([{ ...team[0], column: 3 }, team[1]], enemy);
  assert.equal(Battle.difference(a, b).delta.charmSeconds, 0);
  assert.equal(Battle.difference(a, c).delta.charmSeconds, -8);
  assert.equal(Battle.difference(a, c).delta.charmAmp, -1);
  const mixed = rules.summarizeProgress(rules.lineup(team), [
    { classic: { gain: 1, seconds: 11 } },
    { classic: { gain: 2, seconds: 17 } },
  ]);
  assert.equal(mixed.classic.avg.gain, 1.5);
  assert.equal(mixed.classic.avg.seconds, 14);
});

// Strip tooltip base stats when isolating the passive from a particular item.
const gear19 = require('../battle-items19.js');
function passiveOnly(actor, ...names) {
  const gear = names.map((name) => ({ id: 'DA_' + name, stats: {} }));
  return { ...actor, equipment: [...actor.equipment, ...gear] };
}
function roughly(actual, expected) {
  assert.ok(Math.abs(actual - expected) < 1e-6, actual + ' vs ' + expected);
}
test('each supported normal and radiant passive resolves to an equipable item in the verified armory', () => {
  for (const name of Object.keys(gear19.effects)) {
    const pair = armory.items.filter(
      (t) => t.id === 'DA_' + name || t.id === 'DA_' + name + 'Radiant' || t.id === 'DA_' + name + '_Radiant',
    );
    assert.equal(pair.length, 2, name);
    for (const item of pair) {
      assert.ok(item.equipable && item.passive);
      assert.equal(gear19.describe(item, true).status, 'active');
      assert.equal(gear19.describe(item, false).status, 'base');
      const own = slot('아리', 4, 2, [item.id]);
      const report = Battle.compare([own], [slot('세트')], true);
      assert.equal(report.average[0][0].items[0].status, 'active');
      const stale = Battle.compare([own], [slot('세트')], true, { revision: 'other' });
      assert.equal(stale.average[0][0].items[0].status, 'base');
      assert.equal(stale.average[0][0].gearMana, 0);
      for (const a of report.average.flat())
        for (const field of ['hp', 'gearMana', 'gearBlocked', 'gunHeal', 'spellDamage'])
          assert.ok(Number.isFinite(a[field]) && a[field] >= 0, name);
    }
  }
});
test('Warmog and Claw use the combined flat health pool, with no special effects on an unknown patch', () => {
  const actor = slot('아리', 4, 2, ['DA_WarmogsArmor', 'DA_DragonsClaw']);
  const hp = actor.unit.stats.hp * 1.8 + 550;
  const normal = Battle.compare([actor], [dummyAt(4)], false);
  roughly(normal.example[0][0].maxHp, hp * 1.27);
  const fallback = Battle.compare([actor], [dummyAt(4)], false, { revision: 'unreviewed' });
  roughly(fallback.example[0][0].maxHp, hp);
  assert.equal(gear19.plan(passiveOnly(actor, 'WarmogsArmorRadiant'), false), null);
});
test('Shojin, Nashor and Blue Buff grant usable mana once per attack or start without counting overflow', () => {
  const caster = stationary('바루스', 4, { ad: 10, as: 1, maxMana: 30 });
  const run = (actor, ...names) => soloSkills([passiveOnly(actor, ...names)], [dummyAt(4)]);
  const base = run(caster);
  assert.equal(base.frames[0].time, 3);
  const spear = run(caster, 'SpearOfShojin');
  assert.equal(spear.frames[0].time, 2);
  assert.equal(spear.average[0][0].gearMana, 160);
  assert.equal(Battle.difference(base, spear).delta.gearMana, 160);
  const blue = run(caster, 'BlueBuffRadiant', 'BlueBuffRadiant');
  assert.equal(blue.frames[0].time, 0);
  assert.equal(blue.average[0][0].gearMana, 30);
  const slow = stationary('바루스', 4, { ad: 10, as: 0.1, maxMana: 5000 });
  for (const [chance, gain] of [
    [-25, 2],
    [100, 4],
  ]) {
    const actor = { ...slow, equipment: [{ stats: { critChance: chance } }] };
    roughly(run(actor, 'NashorsTooth').average[0][0].gearMana, 4 * gain);
    roughly(run(actor, 'NashorsToothRadiant').average[0][0].gearMana, 4 * (gain + 2));
  }
});
test('Adaptive Helm distinguishes tanks, fighters and back line and multiplies mana gains', () => {
  const actor = passiveOnly(stationary('바루스', 4, { maxMana: 1000 }), 'AdaptiveHelm', 'BlueBuff');
  for (const role of ['MagicTank_Manaless', 'AttackFighter', 'HybridTank']) {
    const held = gear19.plan({ ...actor, role }, true);
    assert.equal(held.resists, 35);
    assert.equal(held.power, undefined);
  }
  assert.equal(gear19.plan({ ...actor, role: 'AttackCaster' }, true).power, 10);
  roughly(soloSkills([actor], [dummyAt(3)]).average[0][0].gearMana, 11.5);
});
test('Crown and once-per-battle shields count only actual absorption and never rescue a lethal hit', () => {
  const actor = stationary('바루스', 4, { hp: 350, maxMana: 500 });
  const enemies = [stationary('바루스', 4, once), stationary('바루스', 3, once)];
  for (const [name, blocked, mana] of [
    ['Crownguard', 151.2, 0],
    ['ProtectorsVow', 126, 35],
    ['Bloodthirster', 157.5, 0],
  ]) {
    const r = soloSkills([passiveOnly(actor, name)], enemies);
    roughly(r.average[0][0].gearBlocked, blocked);
    roughly(r.average[0][0].gearMana, mana);
    roughly(r.example[0][0].blocked, blocked);
  }
  const lethal = soloSkills([passiveOnly(stationary('바루스', 4, { hp: 100 }), 'Bloodthirster')], enemies);
  assert.equal(statLine(lethal, 0, 'bloodUsed').active, 0);
});
test('Giant Slayer evaluates role and Steadfast Heart changes reduction on subsequent hits', () => {
  const strike = stationary('바루스', 4, once);
  const power = passiveOnly(strike, 'GiantSlayer');
  roughly(soloSkills([power], [stationary('브라움', 4)]).example[0][0].dealt, 415 * 1.15);
  roughly(soloSkills([power], [dummyAt(4)]).example[0][0].dealt, 415);
  const body = passiveOnly(stationary('바루스', 4, { hp: 380 }), 'SteadfastHeart');
  const r = soloSkills([body], [strike, stationary('니코', 6, once)]);
  roughly(r.frames[0].units[0].damage, 415 * 0.85);
  roughly(r.frames[1].units[0].damage, 330 * 0.95);
});

test('Whisper and Void Staff reduce subsequent hits, never stack and activate Vladimir', () => {
  const foe = stationary('바루스', 4, { armor: 100, mr: 100 });
  const physical = passiveOnly(stationary('사미라', 4, once), 'LastWhisper', 'LastWhisperRadiant');
  const magical = passiveOnly(classicKat(), 'VoidStaff', 'VoidStaffRadiant');
  roughly(soloSkills([physical], [foe]).example[0][0].dealt, 53 / 2 + (9 * 53) / 1.7);
  roughly(soloSkills([magical], [foe]).example[0][0].dealt, 180 / 2 + 360 / 1.7);
  const r = classical(
    [passiveOnly(stationary('니코', 4, once), 'LastWhisper'), stationary('블라디미르', 2), classicNasus()],
    [foe],
  );
  assert.equal(r.progress[0].classic.avg.seconds, 3);
});
test('Guinsoo and Archangel ramp over time while Kraken and Titan respect stack caps', () => {
  const actor = stationary('바루스', 4, { ad: 10, as: 1, maxMana: 30 });
  const run = (names) => soloSkills([passiveOnly(actor, ...names)], [dummyAt(4)]);
  assert.ok(run(['GuinsoosRageblade']).example[0][0].casts > run([]).example[0][0].casts);
  const tank = run(['TitansResolve', 'KrakensFury']);
  assert.equal(statLine(tank, 0, 'titanStacks').total, 500);
  assert.equal(statLine(tank, 0, 'krakenStacks').total, 300);
  assert.equal(tank.example[0][0].maxHp, 2070000);
  const ramp = soloSkills([passiveOnly(chargedCaster('니코', 1), 'ArchangelsStaff')], [dummyAt(4)]);
  assert.equal(statLine(ramp, 0, 'angelTicks').total, 7 * 20);
  roughly(ramp.frames[0].units[1].damage, 330);
  roughly(ramp.frames[1].units[1].damage, 330 * 1.4);
});
test('Gunblade credits actual allied healing and defensive regeneration never exceeds missing health', () => {
  const ally = stationary('바루스', 4, { hp: 350 });
  const gun = passiveOnly(chargedCaster('바루스', 0.4, 7, 0), 'HextechGunblade');
  const enemy = stationary('바루스', 4, once);
  const run = soloSkills([gun, ally], [enemy]);
  roughly(run.average[0][0].gunHeal, 415 * 0.2);
  roughly(run.example[0][0].healed, 415 * 0.2);
  assert.equal(soloSkills([gun], [enemy]).average[0][0].gunHeal, 0);
  for (const name of ['DragonsClaw', 'SpiritVisage']) {
    const actor = soloSkills([passiveOnly(ally, name)], [enemy]).example[0][0];
    assert.ok(actor.healed > 0 && actor.healed <= 415 + 1e-6);
  }
});
test('extra precision increases crit damage, Flail caps at four and ability hits stay separate', () => {
  const caster = stationary('사미라', 4, once);
  caster.equipment.push({ stats: { critChance: 100 } });
  const run = (...gear) => soloSkills([passiveOnly(caster, ...gear)], [dummyAt(4)]);
  roughly(run('InfinityEdge').example[0][0].dealt, 530 * 1.4);
  roughly(run('InfinityEdge', 'JeweledGauntlet').example[0][0].dealt, 530 * 1.5);
  const flail = run('JeweledGauntlet', 'StrikersFlail');
  assert.equal(statLine(flail, 0, 'flailPeak').total, 80);
  roughly(flail.example[0][0].dealt, 53 * 1.4 * (10 + 0.05 * (1 + 2 + 3 + 4 * 6)));
});
test('glove rolls do not become permanent items or extra traits and input slots stay intact', () => {
  for (const glove of ['DA_ThiefsGloves', 'DA_ThiefsGlovesRadiant']) {
    const rolled = slot('아리', 4, 2, [glove, 'DA_WarmogsArmor', 'DA_Arcanist19_Emblem']);
    const expected = slot('아리', 4, 2, [glove]);
    const original = structuredClone(rolled);
    const a = classical([rolled], [dummyAt(4)]),
      b = classical([expected], [dummyAt(4)]);
    assert.deepEqual(a.example, b.example);
    assert.deepEqual(a.traits, b.traits);
    assert.equal(a.average[0][0].ignoredItems, 2);
    assert.equal(a.average[0][0].items[0].status, 'base');
    assert.ok(gear19.conflicts([glove], 'DA_WarmogsArmor'));
    assert.ok(gear19.conflicts(['DA_WarmogsArmor'], glove));
    assert.deepEqual(rolled, original);
  }
});

test('Quicksilver rejects the slow that would otherwise feed Vladimir charm', () => {
  const enemy = dummyAt(4);
  const team = [stationary('바루스', 4, once), stationary('블라디미르', 2), classicNasus()];
  assert.equal(classical(team, [enemy]).progress[0].classic.avg.seconds, 4);
  assert.equal(classical(team, [passiveOnly(enemy, 'Quicksilver')]).progress[0].classic.avg.seconds, 0);
});

test('the pinned armory models every fixed completed and radiant counterpart, excluding random rolls and chests', () => {
  const fixed = armory.items.filter(
    (i) =>
      i.equipable &&
      ['normal', 'radiant'].includes(i.kind) &&
      !i.id.includes('ThiefsGloves') &&
      !i.id.endsWith('Chest'),
  );
  assert.equal(fixed.length, 70);
  for (const item of fixed) assert.equal(gear19.describe(item, true).status, 'active', item.id);
  assert.equal(gear19.radius('DA_EvenshroudRadiant'), 3);
  assert.equal(gear19.radius('DA_BrambleVest'), 1);
  assert.equal(gear19.radius('DA_RedBuff'), 0);
  assert.equal(Battle.distance(Battle.position(0, 1, 4), Battle.position(1, 1, 4)), 1);
  assert.equal(Battle.distance(Battle.position(0, 4, 4), Battle.position(1, 4, 4)), 7);
});
test('a five-second stronger burn yields to the remaining ordinary duration without recursive refresh or stacking', () => {
  const source = stationary('바루스', 4, once);
  const target = stationary('바루스', 4, { hp: 10000 });
  const run = (...ids) => soloSkills([passiveOnly(source, ...ids)], [target]);
  const combo = run('RedBuffRadiant', 'Morellonomicon');
  assert.equal(statLine(combo, 0, 'burnTicks').total, 200);
  roughly(combo.average[0][0].gearDamage, 18000 * (5 * 0.02 + 5 * 0.01));
  roughly(combo.example[0][0].spellDamage, 415);
  roughly(combo.example[0][0].dealt, 415 + 2700);
  roughly(run('RedBuff', 'RedBuff').average[0][0].gearDamage, 900);
  roughly(Battle.difference(run('RedBuff'), combo).delta.gearDamage, 1800);
  const late = run('MorellonomiconRadiant', 'RedBuffRadiant');
  roughly(late.average[0][0].gearDamage, 3600);
});
test('Sunfire waits until two seconds, rotates nearby victims and does not cover an entire board', () => {
  const wearer = passiveOnly(dummyAt(4), 'SunfireCape');
  const r = soloSkills([wearer], [dummyAt(3), dummyAt(4), dummyAt(7)]);
  assert.deepEqual(
    r.example[1].map((t) => t.taken).sort((a, b) => a - b),
    [0, 35 * 18000, 37 * 18000],
  );
  assert.equal(statLine(r, 0, 'burnTicks').total, 72 * 20);
  roughly(r.example[0][0].maxHp, 1800000 * 1.08);
});
test('Ionic Spark only punishes actual nearby mana expenditure and never stacks MR reductions', () => {
  const spark = passiveOnly(dummyAt(4), 'IonicSpark');
  const caster = (column) => stationary('바루스', column, { startMana: 50, maxMana: 50, mr: 100 });
  const r = soloSkills([spark], [caster(4), caster(7)]);
  roughly(r.average[0][0].gearDamage, 75 / 1.7);
  assert.equal(statLine(r, 0, 'sparkHits').total, 20);
  assert.equal(r.average[0][0].sparkTime, 40);
  const far = soloSkills([{ ...spark, row: 4 }], [caster(4), caster(7)]);
  assert.equal(far.average[0][0].gearDamage, 0);
  assert.equal(Battle.difference(r, far).delta.sparkTime, -40);
  const shared = passiveOnly(stationary('니코', 4, once), 'IonicSpark', 'VoidStaff');
  roughly(soloSkills([shared], [stationary('바루스', 4, { mr: 100 })]).example[0][0].dealt, 330 / 1.7);
});
test('Evenshroud uses range at impact, discounts armor once and expires its own initial defense', () => {
  const holder = passiveOnly(stationary('바루스', 4, once), 'Evenshroud', 'LastWhisper');
  const target = stationary('바루스', 4, { armor: 100, ...once });
  const r = soloSkills([holder], [target]);
  roughly(r.example[0][0].dealt, 415 / 1.7);
  roughly(r.example[0][0].taken, 415 / 1.15);
  assert.equal(r.average[0][0].shroudTime, 40);
  const late = chargedCaster('바루스', 0.4, 4, 0);
  roughly(soloSkills([passiveOnly(dummyAt(4), 'Evenshroud')], [late]).example[0][0].taken, 415);
});
test('Gargoyle tracks individual attackers instead of stacking on every hit, and Bramble respects spacing and cooldown', () => {
  const tank = passiveOnly(dummyAt(4), 'GargoyleStoneplate');
  const r = soloSkills([tank], [stationary('바루스', 4, once), stationary('바루스', 3, once)]);
  roughly(r.example[0][0].taken, 830 / 1.2);
  assert.equal(statLine(r, 0, 'platePeak').total, 40);
  const bramble = passiveOnly(dummyAt(4), 'BrambleVest');
  const shooter = stationary('바루스', 4, { ad: 1, as: 1 });
  const near = soloSkills([bramble], [shooter]);
  roughly(near.average[0][0].gearDamage, 20 * 100);
  roughly(near.example[0][0].taken, soloSkills([dummyAt(4)], [shooter]).example[0][0].taken * 0.95);
  assert.equal(soloSkills([bramble], [{ ...shooter, column: 7 }]).average[0][0].gearDamage, 0);
});

test('Sterak fades before later casts and is not a second life on lethal damage', () => {
  const tank = passiveOnly(stationary('바루스', 4, { hp: 350 }), 'SteraksGage');
  const first = stationary('바루스', 4, once);
  const simultaneous = soloSkills([tank], [first, { ...first, column: 3 }]);
  roughly(simultaneous.average[0][0].gearBlocked, 252);
  const late = soloSkills(
    [tank],
    [first, stationary('바루스', 3, { startMana: 0, maxMana: 10, ad: 1, as: 1 })],
  );
  roughly(late.average[0][0].gearBlocked, 189);
  assert.equal(statLine(late, 0, 'sterakUsed').total, 20);
  const small = passiveOnly(stationary('바루스', 4, { hp: 100 }), 'SteraksGageRadiant');
  assert.equal(statLine(soloSkills([small], [first]), 0, 'sterakUsed').total, 0);
});
test('Edge removes the triggering burn once, heals missing HP and delays new targeted casts', () => {
  const holder = stationary('바루스', 4, { hp: 350 });
  const attack = passiveOnly(stationary('바루스', 4, once), 'RedBuff');
  const run = (name) => soloSkills([passiveOnly(holder, name)], [attack]);
  roughly(run('EdgeOfNight').example[0][0].healed, 415 * 0.15);
  roughly(run('EdgeOfNightRadiant').example[0][0].healed, 415);
  assert.equal(run('EdgeOfNight').average[1][0].gearDamage, 0);
  const enemy = chargedCaster('바루스', 30, 3, 0);
  enemy.unit.stats.as = 4;
  assert.equal(soloSkills([holder], [attack, enemy]).frames[1].time, 0.25);
  const r = soloSkills([passiveOnly(holder, 'EdgeOfNight')], [attack, enemy]);
  assert.equal(r.frames[1].time, 1);
  assert.equal(statLine(r, 0, 'edgeUsed').total, 20);
});
test('power and attack amplifiers include gains after the start but never compound the base or earlier ticks', () => {
  const actor = stationary('바루스', 4, once);
  actor.equipment.push({ stats: { attackDamage: 40, abilityPower: 20 } });
  const run = soloSkills([passiveOnly(actor, 'Deathblade', 'RabadonsDeathcapRadiant')], [dummyAt(4)]);
  roughly(run.example[0][0].dealt, 370 * (1 + 0.4 * 1.15) + 45 * (1 + 0.2 * 1.3));
  const late = passiveOnly(chargedCaster('니코', 1), 'ArchangelsStaff', 'RabadonsDeathcap');
  const spells = soloSkills([late], [dummyAt(4)]).frames;
  roughly(spells[0].units[1].damage, 330);
  roughly(spells[1].units[1].damage, 330 * (1 + 0.4 * 1.15));
  const justice = passiveOnly(stationary('바루스', 4, { hp: 350, ...once }), 'HandOfJustice');
  const duel = soloSkills([stationary('바루스', 4, once)], [justice]);
  // Both casts are queued at full HP. The second actor's leech uses the health at impact.
  roughly(duel.example[1][0].dealt, 415 * 1.36);
  roughly(duel.example[1][0].healed, 415 * 1.36 * 0.24);
});

const edmLine = () => [dummyAt(4), dummyAt(5, 2), dummyAt(5, 3), dummyAt(6, 4)];
const edmPair = () => [chargedCaster('잭스', 0), stationary('바이', 2)];
test('EDM aims from Jax and tracks both rays through consecutive hexes with independent decay', () => {
  const pair = edmPair();
  const run = (loss) => Battle.compare(pair, edmLine(), true, { choices: [{ edmLoss: loss }] });
  const base = run('0'),
    r = run('20');
  assert.equal(r.frames.length, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(r.frames)), r.frames);
  const enemies = r.frames[0].units.slice(2);
  assert.deepEqual(
    enemies.map((t) => t.hits),
    [3, 2, 2, 2],
  );
  for (const [depth, t] of enemies.entries()) {
    assert.deepEqual(
      t.beams.map((b) => b.beam),
      [1, 2],
    );
    for (const b of t.beams) {
      assert.equal(b.depth, depth);
      roughly(b.scale, 0.8 ** depth);
      roughly(b.damage, 63 * 0.8 ** depth);
    }
  }
  const avg = r.average[0][0];
  roughly(avg.beamDamage, 63 * 2 * (1 + 0.8 + 0.64 + 0.512));
  roughly(avg.spellDamage, 285 + avg.beamDamage);
  roughly(avg.overheal, 285 * 0.2);
  assert.equal(statLine(r, 0, 'edmBeams').total, 40);
  assert.equal(statLine(r, 0, 'edmHits').total, 160);
  assert.equal(statLine(r, 0, 'edmPierced').total, 120);
  const diff = Battle.difference(base, r);
  assert.deepEqual(diff.settings, [{ key: 'edmLoss', from: '0', to: '20' }]);
  roughly(diff.delta.beamDamage, avg.beamDamage - 504);
  assert.deepEqual(run('20').frames, r.frames);
});
test('EDM requires distinct members, clamps unknown loss and isolates each team and patch', () => {
  const pair = edmPair();
  for (const bad of ['100', '-20', -1, 'constructor', '__proto__', null, ['10']])
    assert.equal(rules.lineup(pair, { edmLoss: bad }).choices.edmLoss, '0');
  assert.deepEqual(rules.lineup([pair[0], stationary('잭스', 1)], { edmLoss: '20' }).choices, {});
  const r = Battle.compare(pair, pair, true, { choices: [{ edmLoss: '10' }, { edmLoss: '50' }] });
  assert.deepEqual(r.choices, [{ edmLoss: '10' }, { edmLoss: '50' }]);
  assert.deepEqual(Battle.difference(r, Battle.compare(pair, pair, true)).issues, ['상대 특성 설정']);
  for (const options of [{ traits: false }, { revision: 'future' }]) {
    const off = Battle.compare(pair, edmLine(), true, options);
    assert.deepEqual(off.choices, [{}, {}]);
    assert.equal(off.average[0][0].beamDamage, 0);
    assert.equal(statLine(off, 0, 'edmHits'), undefined);
  }
  assert.equal(Battle.compare(pair, edmLine(), false).average[0][0].beamDamage, 0);
});
test('Jax fires just one beam against a lone enemy and healing excludes the beam', () => {
  const v = chargedCaster('잭스', 0.4, 4, 0);
  const enemy = stationary('바루스', 4, { ad: 1000, as: 0.1 });
  const r = Battle.compare([v, stationary('바이', 1)], [enemy], true);
  roughly(r.frames[0].units[0].heal, 57);
  roughly(r.frames[0].units[2].damage, 348);
  assert.equal(statLine(r, 0, 'edmBeams').total, statLine(r, 0, 'edmHits').total);
  assert.equal(statLine(r, 0, 'edmPierced').total, 0);
  roughly(r.average[0][0].beamDamage, 63 * r.average[0][0].casts);
});
test('Jax credits actual damage only, even if the strike defeats the front unit before both beams arrive', () => {
  const targets = edmLine();
  targets[0] = stationary('바루스', 4, { hp: 10 });
  const r = Battle.compare(edmPair(), targets, true, { choices: [{ edmLoss: '50' }] });
  const front = r.frames[0].units[2];
  assert.equal(front.hits, 1);
  assert.equal(front.beams, undefined);
  roughly(front.damage, 18);
  roughly(r.frames[0].units[3].damage, 63);
  roughly(r.average[0][0].beamDamage, 63 * (1 + 0.5 + 0.25));
});
test('Vi shields the two closest allies for their own amounts and only splashes nearby non-primary targets', () => {
  const vi = chargedCaster('바이', 0);
  const own = [vi, stationary('잭스', 1), stationary('바루스', 3), stationary('바루스', 5)];
  const foes = [dummyAt(4), dummyAt(5), dummyAt(7)];
  const r = Battle.compare(own, foes, true);
  const rows = r.frames[0].units;
  assert.deepEqual(
    rows.slice(0, 4).map((t) => t.shield),
    [400, 0, 165, 165],
  );
  assert.equal(rows[4].punches, 6);
  assert.equal(rows[4].damage, 1200);
  assert.equal(rows[5].splash, true);
  assert.equal(rows[5].damage, 55);
  assert.equal(rows[6].hits, undefined);
  assert.equal(statLine(r, 0, 'punches').total, 120);
  assert.equal(statLine(r, 0, 'splashHits').total, 20);
  assert.equal(statLine(r, 0, 'shieldAllies').total, 40);
  roughly(r.average[0][0].overheal, 1255 * 0.15);
  roughly(r.average[0][0].viHealing, 0);
  const off = soloSkills(own, foes);
  assert.equal(off.frames[0].units[4].punches, 5);
  roughly(off.average[0][0].overheal, 0);
});
test('EDM heals Vi on actual primary and splash damage and separates equipment vamp in comparisons', () => {
  const vi = chargedCaster('바이', 0.4, 4, 0);
  const enemy = stationary('바루스', 4, { ad: 1000, as: 0.1 });
  const run = () => Battle.compare([vi, stationary('잭스', 1)], [enemy, dummyAt(3), dummyAt(7)], true);
  const r = run();
  roughly(r.frames[0].units[0].heal, (1200 + 55) * 0.15);
  roughly(r.average[0][0].viHealing, r.average[0][0].spellDamage * 0.15);
  vi.equipment[0].stats.omnivamp = 10;
  const vamp = run();
  roughly(vamp.frames[0].units[0].heal, (1200 + 55) * 0.25);
  roughly(vamp.average[0][0].viHealing, vamp.average[0][0].spellDamage * 0.15);
  roughly(Battle.difference(r, vamp).delta.viHealing, 0);
});

test('Jinx accepts a bounded missile scenario per side without requiring trait bonuses', () => {
  const jinx = chargedCaster('징크스', 0);
  const own = [jinx],
    foes = [dummyAt(4), dummyAt(3), dummyAt(5), dummyAt(7)];
  const run = (missiles, traits = false) =>
    Battle.compare(own, foes, true, { traits, choices: [{ missiles }] });
  const base = run('1'),
    r = run('8');
  assert.deepEqual(
    r.frames[0].units.slice(1).map((t) => t.missiles || 0),
    [3, 3, 2, 0],
  );
  roughly(r.average[0][0].spellDamage, 8 * 77);
  assert.equal(statLine(r, 0, 'launched').total, 160);
  assert.equal(statLine(r, 0, 'missileHits').total, 160);
  assert.deepEqual(Battle.difference(base, r).settings, [{ key: 'missiles', from: '1', to: '8' }]);
  assert.equal(run('8', true).choices[0].missiles, '8');
  assert.match(r.example[0][0].uncertain, /8발/);
  for (const n of ['0', '1e2', '100', '__proto__', Infinity, 2, [], null])
    assert.equal(rules.spellChoices(own, { missiles: n }).missiles, '1');
  assert.equal(run('32').average[0][0].spellDamage, 32 * 77);
  const mirror = Battle.compare(own, own, true, { choices: [{ missiles: '3' }, { missiles: '7' }] });
  assert.deepEqual(mirror.choices, [{ missiles: '3' }, { missiles: '7' }]);
  assert.deepEqual(Battle.compare(own, own, false).choices, [{}, {}]);
  assert.deepEqual(Battle.compare(own, own, true, { revision: 'unknown' }).choices, [{}, {}]);
});
test('Jinx applies each hybrid missile and distinguishes launches from hits on a defeated unit', () => {
  const jinx = chargedCaster('징크스', 0);
  jinx.equipment[0].stats.attackDamage = 50;
  jinx.equipment[0].stats.abilityPower = 100;
  const foe = dummyAt(4);
  const run = () => Battle.compare([jinx], [foe], true, { traits: false, choices: [{ missiles: '4' }] });
  roughly(run().average[0][0].spellDamage, 4 * (68 * 1.5 + 9 * 2));
  foe.unit.stats.hp = 100;
  const r = run();
  assert.equal(statLine(r, 0, 'launched').total, 80);
  assert.equal(statLine(r, 0, 'missileHits').total, 40);
  assert.equal(r.frames[0].units[1].missiles, 2);
  roughly(r.average[0][0].spellDamage, 180);
});

test('changing an opposing missile assumption invalidates paired results without changing the raw board', () => {
  const left = edmPair(),
    right = [chargedCaster('징크스', 0)];
  const before = structuredClone(right);
  const run = (n) => Battle.compare(left, right, true, { choices: [{}, { missiles: n }] });
  assert.deepEqual(Battle.difference(run('3'), run('4')).issues, ['상대 스킬 실험 설정']);
  assert.deepEqual(right, before);
});

test('skill and trait fingerprints independently gate combat even when the visible unit card is unchanged', () => {
  const equipment = rules.combatRevision;
  assert.equal(catalog.skillRevision, rules.skillRevision);
  assert.equal(catalog.traitRevision, rules.traitRevision);
  assert.equal(rules.checks(catalog, equipment).filter((row) => row.ok).length, 5);
  for (const key of ['skill', 'trait']) {
    const changed = { ...catalog, [key + 'Revision']: 'new' };
    assert.equal(rules.supports(changed), false);
    assert.equal(rules.assess(changed, equipment).enabled, false);
    assert.deepEqual(
      rules
        .checks(changed, equipment)
        .filter((row) => !row.ok)
        .map((row) => row.key),
      [key],
    );
    delete changed[key + 'Revision'];
    assert.equal(rules.assess(changed, equipment).state, 'basic');
  }
  assert.equal(rules.checks(catalog, null).find((row) => row.key === 'gear').ok, null);
});

test('each seed replays its original winner, duration, actors and damage without retaining all cast logs', () => {
  const own = [slot('바이', 2), slot('잭스', 3), slot('징크스', 4), slot('라칸', 5)];
  const enemy = [slot('카밀', 5), slot('스웨인', 4), slot('바루스', 3), slot('베인', 2)];
  const r = Battle.compare(own, enemy, true, { choices: [{ edmLoss: '20', missiles: '8' }] });
  assert.equal(r.average[0].length, 6);
  assert.equal(r.average[1].at(-1).id, rules.idolId);
  const before = structuredClone(r);
  const runs = r.outcomes.map((winner, i) => {
    const run = Battle.replay(r, i);
    assert.deepEqual(JSON.parse(JSON.stringify(run)), run);
    assert.equal(run.index, i);
    assert.equal(run.result, winner);
    const actors = run.teams.flat();
    assert.deepEqual(
      actors.map((a) => a.index),
      actors.map((_, j) => j),
    );
    assert.deepEqual(
      actors.map((a) => a.id),
      r.average.flat().map((a) => a.id),
    );
    assert.deepEqual(
      run.teams[0].slice(-2).map((a) => a.clone),
      [1, 2],
    );
    for (const a of actors) {
      assert.equal(a.hp > 0, a.defeated === null);
      assert.equal(!a.casts, a.firstCast === null);
      if (a.firstCast !== null) assert.ok(a.firstCast <= (a.defeated ?? run.seconds));
      if (a.killer !== null) assert.equal(actors[a.killer].team, 1 - a.team);
    }
    return run;
  });
  assert.deepEqual(runs[0].frames, r.frames);
  assert.equal(runs[0].seconds, r.exampleSeconds);
  assert.deepEqual(r, before);
  const avg = (fn) => runs.reduce((n, run) => n + fn(run), 0) / runs.length;
  roughly(
    avg((run) => run.seconds),
    r.time,
  );
  r.average.forEach((team, i) => {
    roughly(
      avg((run) => run.hp[i]),
      r.hp[i],
    );
    team.forEach((a, j) => {
      for (const k of ['dealt', 'spellDamage', 'healed', 'hp', 'maxHp', 'blocked', 'casts'])
        roughly(
          avg((run) => run.teams[i][j][k]),
          a[k],
        );
    });
  });
});
test('replays snapshot mutable loadouts and reject mismatched or unavailable trial selections', () => {
  const mage = structuredClone(slot('아리', 2, 2, ['DA_InfinityEdge']));
  const r = Battle.compare([mage], [slot('세트', 4)], true);
  const first = Battle.replay(r, 12);
  mage.equipment[0].stats.attackDamage = 300;
  mage.unit.stats.hp = 1;
  mage.column = 5;
  const second = Battle.replay(r, 12);
  assert.deepEqual(first, second);
  first.teams[0][0].items.length = 0;
  first.frames.length = 0;
  assert.deepEqual(Battle.replay(r, 12), second);
  for (const i of [-1, 20, NaN, Infinity, 1.5, '4', null])
    assert.throws(() => Battle.replay(r, i), RangeError);
  assert.throws(() => Battle.replay(structuredClone(r), 12), /배치/);
  r.outcomes[12] = (r.outcomes[12] + 1) % 3;
  assert.throws(() => Battle.replay(r, 12), /승패/);
});
test('simultaneous knockouts preserve zero-second casts, zero-second deaths and both killer indices', () => {
  const attacker = chargedCaster('바루스', 0);
  attacker.unit.stats.hp = 90;
  const r = Battle.replay(soloSkills([attacker], [attacker]), 0);
  assert.equal(r.result, 2);
  assert.deepEqual(
    r.teams.flat().map((a) => [a.firstCast, a.defeated, a.killer]),
    [
      [0, 0, 1],
      [0, 0, 0],
    ],
  );
  const passive = Battle.replay(Battle.compare([dummyAt(4)], [dummyAt(5)], false), 19);
  assert.equal(passive.seconds, 40);
  assert.equal(passive.result, 2);
  assert.deepEqual(passive.frames, []);
  assert.ok(
    passive.teams.flat().every((a) => a.firstCast === null && a.defeated === null && a.killer === null),
  );
});
test('a final knockout after revival is attributed only to its actual source, including reactive damage', () => {
  const varus = stationary('바루스', 2, once);
  const expire = Battle.replay(soloSkills([varus], [stationary('올라프', 3, { hp: 100 })]), 0);
  const expired = expire.teams[1][0];
  assert.ok(expired.expired && expired.defeated > 0);
  assert.equal(expired.killer, null);
  const fight = Battle.replay(
    soloSkills([varus, stationary('파이크', 4)], [stationary('올라프', 3, { hp: 250 })]),
    0,
  );
  const target = fight.teams[1][0];
  assert.equal(target.expired, false);
  assert.equal(target.killer, 1);
  assert.equal(target.defeated, 5);
  assert.equal(fight.teams[0][1].firstCast, 0);
  assert.equal(fight.teams[0][1].casts, 2);
  assert.ok(fight.frames.every((f) => f.actor !== 1));
});

const sparkFive = () => ['애니', '티버', '럭스', '쉬바나', '유나라'].map((n, i) => stationary(n, i + 1));
test('Ionic Spark counts distinct members, grants living recipients nine pulses and picks stats by role', () => {
  const team = sparkFive();
  assert.equal(rules.lineup([team[0], team[1], stationary('애니', 6)]).choices.gifts, undefined);
  const three = rules.lineup(team.slice(0, 3), { gifts: 'bad' });
  assert.equal(three.choices.gifts, 'refresh');
  assert.equal(three.bonuses[0].gifts.stat, null);
  const r = Battle.compare(team, [dummyAt(4)], false, { choices: [{ gifts: 'stack' }] });
  assert.deepEqual(
    r.average[0].map((a) => a.giftStat),
    ['ap', 'adScale', 'ap', 'ap', 'adScale'],
  );
  for (let i = 0; i < 5; i++) {
    assert.equal(statLine(r, i, 'giftPulses').total, 180);
    assert.equal(r.average[0][i].maxHp, 1800225);
    assert.equal(r.average[0][i].giftHealing, 0);
  }
  const off = Battle.compare(team, [dummyAt(4)], false, { choices: [{ gifts: 'off' }] });
  assert.equal(statLine(off, 0, 'giftPulses'), undefined);
  assert.equal(off.average[0][0].maxHp, 1800225);
});
test('gift mode changes stacking only, with actual healing credited separately', () => {
  for (const [gifts, mult] of [
    ['refresh', 1],
    ['stack', 2],
  ]) {
    const bonus = rules.lineup(sparkFive(), { gifts }).bonuses[0];
    const actor = { bonus, speed: 0, adScale: 1, ap: 1, giftHealing: 0, maxHp: 1000 };
    for (let t = 0; t <= 8; t++) rules.onSecond(actor, t, (_, a, hp) => hp / 2);
    assert.equal(actor.giftPulses, 2);
    assert.equal(actor.giftHealing, 20);
    roughly(actor.speed, 0.07 * mult);
    roughly(actor.ap, 1 + 0.25 * mult);
    assert.equal(actor.adScale, 1);
  }
});
test('Tibbers rages when the primary Annie falls and a shield refreshes speed without retaining extra health', () => {
  const a = stationary('애니', 4, { hp: 100 });
  const t = chargedCaster('티버', 2, 1, 0);
  const enemy = [chargedCaster('바루스', 0)];
  const r = soloSkills([a, t], enemy);
  const bear = Battle.replay(r, 0).teams[0][1];
  assert.equal(bear.rageAt, 0.25);
  assert.equal(statLine(r, 1, 'rageCount').total, 20);
  assert.equal(statLine(r, 1, 'rageRefresh').total, 20);
  assert.equal(bear.maxHp, 1800000);
  const other = stationary('애니', 7);
  other.stars = 3;
  assert.equal(Battle.replay(soloSkills([a, t, other], enemy), 0).teams[0][1].rageAt, null);
});
test('Shyvana transforms once, adding area damage on every third attack in dragon form', () => {
  const r = soloSkills([stationary('쉬바나', 4, { hp: 600 })], [chargedCaster('바루스', 0), dummyAt(5)]);
  const dragon = Battle.replay(r, 0).teams[0][0];
  assert.equal(dragon.dragonAt, 0.25);
  assert.equal(dragon.maxHp, 1330);
  const attacks = statLine(r, 0, 'breaths').total / 20;
  assert.ok(attacks > 0);
  for (const target of Battle.replay(r, 0).teams[1]) roughly(target.taken, attacks * 150);
});
test('Lux receives mana even if an ally deals the finishing hit, once per final elimination', () => {
  const lux = stationary('럭스', 1, { maxMana: 10, startMana: 2 });
  for (const name of ['카밀', '올라프']) {
    const r = soloSkills([chargedCaster('바루스', 0), lux], [stationary(name, 4, { hp: 100 }), dummyAt(7)]);
    assert.equal(statLine(r, 1, 'manaEvents').total, 20);
    const [caster, victim] = Battle.replay(r, 0).teams;
    assert.ok(caster[1].firstCast >= victim[0].defeated);
    assert.equal(caster[1].casts, 1);
  }
});
test('Gwen splits only along the target row and refunds only a solo snip', () => {
  const r = soloSkills([chargedCaster('그웬', 0)], [dummyAt(4), dummyAt(7), dummyAt(3, 2)]);
  assert.deepEqual(
    r.frames[0].units.slice(1).map((u) => u.damage || 0),
    [822.5, 822.5, 0],
  );
  assert.equal(statLine(r, 0, 'refunds').total, 0);
  const lone = soloSkills([stationary('그웬', 4, { maxMana: 100, startMana: 100 })], [dummyAt(4)]);
  assert.equal(statLine(lone, 0, 'refunds').total, 20);
  assert.equal(lone.frames[0].units[1].damage, 1510);
});
test('Aurora assigns stronger hits to the two highest current HP targets along the busiest ray', () => {
  const line = edmLine();
  for (const target of line.slice(2)) target.unit.stats.hp += 1000;
  const r = soloSkills([chargedCaster('오로라', 0)], line);
  assert.deepEqual(
    r.frames[0].units.slice(1).map((u) => u.damage),
    [145, 145, 480, 480],
  );
});
test('Elise web toward a damage dealer can be intercepted by the front row', () => {
  const behind = stationary('바루스', 5, { ad: 100, as: 0.1 });
  behind.row = 2;
  const r = soloSkills([chargedCaster('엘리스', 1, 4, 0)], [dummyAt(4), behind]);
  assert.deepEqual(
    r.frames[0].units.slice(1).map((u) => u.damage || 0),
    [135, 0],
  );
  assert.ok(statLine(r, 0, 'webBlocks').total >= 20);
});
test('Annie flame stops at range two and Briar lands beside her target within three hexes', () => {
  const r = soloSkills([chargedCaster('애니', 0)], edmLine());
  assert.deepEqual(
    r.frames[0].units.slice(1).map((u) => u.damage || 0),
    [120, 120, 0, 0],
  );
  const b = soloSkills([chargedCaster('브라이어', 0)], edmLine());
  assert.equal(statLine(b, 0, 'snackJumps').total, 20);
  assert.equal(b.frames[0].landing, '1/3');
  assert.deepEqual(
    b.frames[0].units.slice(1).map((u) => u.damage || 0),
    [0, 145, 145, 145],
  );
});

test('Aurora fires from an unoccupied retreat hex, improving coverage and returning before the next action', () => {
  const caster = chargedCaster('오로라', 1);
  const foes = [dummyAt(3), dummyAt(4, 2), dummyAt(5, 3)];
  const run = (blinkRange) =>
    Battle.compare([caster], foes, true, { traits: false, choices: [{ blinkRange }] });
  const normal = run('2'),
    off = run('0');
  assert.deepEqual(normal.frames[0].blast, { origin: '4/1', range: 2 });
  assert.equal(normal.frames[0].landing, undefined);
  assert.deepEqual(
    normal.frames[0].units.slice(1).map((t) => t.blastTier),
    ['primary', 'primary', 'secondary'],
  );
  assert.deepEqual(
    normal.frames[0].units.slice(1).map((t) => t.damage),
    [480, 480, 145],
  );
  assert.ok(normal.frames.length > 1);
  for (const f of normal.frames) {
    assert.deepEqual([f.units[0].y, f.units[0].x], [4, 3]);
    assert.ok(!f.units.some((t) => t.y + '/' + t.x === f.blast.origin));
  }
  assert.equal(statLine(normal, 0, 'blinkCasts').total, normal.frames.length * 20);
  assert.equal(statLine(off, 0, 'blinkCasts').total, 0);
  assert.equal(off.frames[0].blast.origin, null);
  assert.equal(off.frames[0].units.filter((t) => t.blastTier).length, 2);
  assert.deepEqual(Battle.difference(off, normal).settings, [{ key: 'blinkRange', from: '0', to: '2' }]);
  const coverage = Battle.difference(off, normal);
  assert.equal(coverage.before.blastCoverage, 2);
  assert.equal(coverage.after.blastCoverage, 3);
  assert.equal(coverage.delta.blastCoverage, 1);
  assert.deepEqual(Battle.replay(normal, 0).frames, normal.frames);
});
test('Aurora cannot use a taken firing hex or retreat off the board', () => {
  const caster = chargedCaster('오로라', 0);
  const blocker = stationary('바루스', 2);
  const foes = [dummyAt(3), dummyAt(4, 2), dummyAt(5, 3)];
  const blocked = soloSkills([caster, blocker], foes);
  assert.notEqual(blocked.frames[0].blast.origin, '4/1');
  const corner = chargedCaster('오로라', 0, 1);
  corner.row = 4;
  const r = soloSkills([corner], [dummyAt(4)]);
  assert.deepEqual(r.frames[0].blast, { range: 2, origin: null });
  assert.equal(r.frames[0].units[1].damage, 480);
  assert.equal(statLine(r, 0, 'blinkCasts').total, 0);
});
test('Gwen dashes once when acquiring a new target and counts only the mana actually returned', () => {
  const gwen = stationary('그웬', 4, { maxMana: 100, startMana: 100 });
  gwen.row = 4;
  const run = (dashRange) =>
    Battle.compare([gwen], [stationary('카밀', 4, { hp: 50 }), dummyAt(7, 3)], true, {
      traits: false,
      choices: [{ dashRange }],
    });
  const r = run('2'),
    f = r.frames[0];
  assert.deepEqual(f.snip, { row: 3, range: 2, dashes: 1, refund: 50 });
  assert.equal(f.units[0].y, 5);
  assert.equal(statLine(r, 0, 'targetDashes').total, 40);
  const off = run('0');
  assert.equal(off.frames[0].units[0].y, 7);
  assert.equal(statLine(off, 0, 'targetDashes').total, 0);
  const near = soloSkills([chargedCaster('그웬', 0)], [dummyAt(4)]);
  assert.equal(near.frames[0].snip.refund, 10);
  assert.equal(statLine(near, 0, 'targetDashes').total, 0);
});
test('Gwen keeps her target across ties and cannot overlap allied pieces or dash repeatedly toward the same unit', () => {
  const gwen = chargedCaster('그웬', 0);
  gwen.row = 4;
  const blockers = [stationary('바루스', 3), stationary('바루스', 4)];
  blockers.forEach((b) => (b.row = 2));
  const r = soloSkills([gwen, ...blockers], [dummyAt(3), dummyAt(5)]);
  assert.equal(statLine(r, 0, 'targetDashes').total, 20);
  const f = r.frames[0];
  assert.ok(f.units[0].y >= 5);
  assert.equal(f.snip.refund, 0);
  assert.equal(new Set(f.units.map((t) => t.y + '/' + t.x)).size, f.units.length);
});
test('movement experiments validate ranges, isolate sides and disappear when spells are off', () => {
  const team = [stationary('그웬', 1), stationary('오로라', 2)];
  for (const n of ['4', 1, null, '__proto__', Infinity, {}, ['0']]) {
    assert.deepEqual(rules.spellChoices(team, { dashRange: n, blinkRange: n }), {
      dashRange: '2',
      blinkRange: '2',
    });
  }
  const settings = { dashRange: '3', blinkRange: '1' };
  const r = Battle.compare(team, team, true, { choices: [{}, settings] });
  assert.deepEqual(r.choices[1], settings);
  assert.deepEqual(Battle.difference(r, Battle.compare(team, team, true)).issues, ['상대 스킬 실험 설정']);
  assert.deepEqual(Battle.compare(team, team, false, { choices: [settings, settings] }).choices, [{}, {}]);
  assert.deepEqual(rules.spellChoices([dummyAt(2)], settings), {});
});

const splitReport = (fragments, foes = edmLine(), caster = chargedCaster('아펠리오스', 0)) =>
  Battle.compare([caster], foes, true, { traits: false, choices: [{ fragments }] });
test('Aphelios picks the three nearest enemies, then fans out sixteen projectiles with piercing and no self-origin hits', () => {
  const r = splitReport('shared');
  const targets = r.frames[0].units.slice(1);
  assert.deepEqual(
    targets.map((t) => t.emitted),
    [6, 5, 5, undefined],
  );
  assert.deepEqual(
    targets.map((t) => t.damage),
    [565, 649.75, 734.5, 254.25],
  );
  assert.equal(targets[3].shards['3/3'], 1);
  assert.equal(targets[2].shards['3/3'], 1);
  for (const t of targets) assert.equal(t.shards?.[t.y + '/' + t.x], undefined);
  assert.equal(statLine(r, 0, 'primaryShots').total, 60);
  assert.equal(statLine(r, 0, 'shards').total, 320);
  assert.equal(statLine(r, 0, 'shardHits').total, 120);
  roughly(r.average[0][0].shardDamage, 508.5);
  const solo = splitReport('shared', [dummyAt(4)]);
  assert.equal(solo.frames[0].units[1].emitted, 16);
  assert.equal(statLine(solo, 0, 'shardHits').total, 0);
  assert.equal(solo.frames[0].units[1].damage, 565);
  assert.deepEqual(r.frames, Battle.replay(r, 0).frames);
});
test('split counts are bounded, compatible with favorite weapons and independent of traits', () => {
  const each = splitReport('each'),
    off = splitReport('off');
  assert.equal(statLine(each, 0, 'shards').total, 960);
  assert.equal(off.average[0][0].shardDamage, 0);
  assert.equal(statLine(off, 0, 'primaryShots').total, 60);
  const diff = Battle.difference(off, each);
  roughly(diff.delta.shardDamage, 1610.25);
  assert.deepEqual(diff.settings, [{ key: 'fragments', from: 'off', to: 'each' }]);
  const c = chargedCaster('아펠리오스', 0);
  for (const fragments of ['__proto__', 16, ['off'], null])
    assert.equal(rules.spellChoices([c], { fragments }).fragments, 'shared');
  const s = rules.battleSkill(Battle.abilityFor(c.unit, 2), { favorite: 'Aphelios' }, { fragments: 'each' });
  assert.equal(s.startWeapons, 5);
  assert.equal(s.fragmentMode, 'each');
  const team = [c];
  const battle = (n) => Battle.compare(team, team, true, { choices: [{}, { fragments: n }] });
  assert.deepEqual(Battle.difference(battle('each'), battle('shared')).issues, ['상대 스킬 실험 설정']);
  assert.deepEqual(Battle.compare(team, team, false).choices, [{}, {}]);
});
test('Aphelios fragment coefficients follow both AD and AP of the primary hit, changing ratio at three stars', () => {
  for (const [stars, ratio] of [
    [1, 0.15],
    [2, 0.15],
    [3, 1],
    [4, 1],
  ]) {
    const c = chargedCaster('아펠리오스', 0);
    const a = { skill: Battle.abilityFor(c.unit, stars), stars, ap: 1.7, adScale: 1.3, maxHp: 1500 };
    roughly(rules.amount(a, 'p3'), rules.amount(a, 'p2') * ratio);
  }
});
test('Aphelios primary targets are ranked from the caster instead of the first victim', () => {
  const r = splitReport('off', [dummyAt(4), dummyAt(5, 2), dummyAt(5, 3), dummyAt(2)]);
  assert.deepEqual(
    r.frames[0].units.slice(1).map((t) => t.damage || 0),
    [565, 565, 0, 565],
  );
});
test('Kayn sweeps only the two forward hexes and lands only if a destination is unoccupied', () => {
  const cast = chargedCaster('케인', 0);
  const line = soloSkills([cast], edmLine());
  assert.deepEqual(
    line.frames[0].units.slice(1).map((t) => t.damage || 0),
    [185, 185, 0, 0],
  );
  assert.equal(line.frames[0].landing, undefined);
  assert.equal(statLine(line, 0, 'sweepDashes').total, 0);
  const open = soloSkills([cast], [dummyAt(4), dummyAt(6)]);
  assert.deepEqual(open.frames[0].sweep.path, ['3/3', '2/4']);
  assert.equal(open.frames[0].landing, '2/4');
  assert.equal(statLine(open, 0, 'sweepHits').total, 20);
  assert.equal(statLine(open, 0, 'sweepDashes').total, 20);
  assert.equal(open.frames[0].units[2].hits, undefined);
});
test('favorite Kayn briefly leaves the target pool once after crossing 70% health, then returns', () => {
  const kayn = stationary('케인', 4, { hp: 500 });
  const delayed = chargedCaster('바루스', 4, 5, 8);
  delayed.unit.stats.as = 4;
  const run = (favorite1) =>
    Battle.compare(
      [kayn, stationary('세트', 1), stationary('크산테', 2)],
      [chargedCaster('바루스', 0), delayed],
      true,
      { choices: [{ favorite1 }] },
    );
  const active = run(kayn.unit.id),
    normal = run('');
  assert.equal(statLine(active, 0, 'shadowCount').total, 20);
  assert.equal(Battle.replay(active, 0).teams[0][0].shadowAt, 0.25);
  assert.equal(Battle.replay(normal, 0).teams[0][0].shadowAt, null);
  assert.equal(active.frames[1].time, 0.25);
  assert.ok(normal.frames[1].units[0].damage > 0);
  assert.equal(active.frames[1].units[0].damage, undefined);
  assert.ok(active.frames[1].units[2].damage > 0);
  assert.ok(active.frames[2].units[0].damage > 0);
});

const ie38 = 'DA_InfinityEdge';
const transferMatch = (gear = [ie38]) => [
  slot('릴리아', 1, 2, gear),
  slot('바루스', 4),
  slot('바루스', 5, 2, ['DA_LastWhisper']),
];
const transferEnemy = () => [slot('브라움', 3, 3), slot('드레이븐', 5, 3)];
const transferConfig = () => ({
  revision: rules.revision,
  traits: true,
  choices: [{}, {}],
  context: 'item-trial',
});
const transferRequest = { from: 0, to: 2, index: 0, id: ie38 };
test('item trial reproduces both full boards, paired outcomes and exact wearers, without changing the input', () => {
  const own = transferMatch(),
    opp = transferEnemy(),
    options = transferConfig();
  const snapshot = structuredClone([own, opp, options]);
  const result = Battle.transferTrial(own, opp, true, options, transferRequest);
  const baseline = Battle.compare(own, opp, true, options);
  const moved = Battle.compare(
    [slot('릴리아', 1), slot('바루스', 4), slot('바루스', 5, 2, ['DA_LastWhisper', ie38])],
    opp,
    true,
    options,
  );
  assert.deepEqual([own, opp, options], snapshot);
  const diff = Battle.difference(baseline, moved);
  assert.equal(result.trials, 20);
  assert.equal(result.gained, diff.gained);
  assert.equal(result.hpDelta, diff.delta.hp);
  assert.deepEqual(
    result.outcomes,
    baseline.outcomes.map((old, i) => [old, moved.outcomes[i]]),
  );
  assert.equal(result.lost, diff.lost);
  assert.deepEqual(Object.values(result.before), baseline.totals);
  assert.deepEqual(Object.values(result.after), moved.totals);
  assert.equal(result.actors[1].column, 5);
  for (const [index, j] of [0, 2].entries()) {
    for (const k of ['dealt', 'casts', 'healed', 'blocked', 'survived']) {
      assert.equal(result.actors[index].before[k], baseline.average[0][j][k]);
      assert.equal(result.actors[index].after[k], moved.average[0][j][k]);
    }
  }
  assert.deepEqual(result, Battle.transferTrial(own, opp, true, options, transferRequest));
});
test('both types of gloves block import of rolled items and cannot receive gear or be moved in a trial', () => {
  for (const glove of ['DA_ThiefsGloves', 'DA_ThiefsGlovesRadiant']) {
    const own = transferMatch([ie38, glove]);
    assert.deepEqual(Battle.transferTargets(own, 0, 0), []);
    assert.deepEqual(Battle.transferTargets(own, 0, 1), []);
    assert.deepEqual(Battle.transferTargets(own, 2, 0), [1]);
    assert.throws(
      () => Battle.transferTrial(own, transferEnemy(), true, transferConfig(), transferRequest),
      /장비/,
    );
  }
});
test('trial rejects stale data, unsupported gear, invalid opponents and recipients without a free slot', () => {
  const team = transferMatch();
  const run = (change, options = transferConfig(), opp = transferEnemy()) =>
    Battle.transferTrial(team, opp, true, options, { ...transferRequest, ...change });
  assert.throws(() => run({ to: 0 }), /장비/);
  assert.throws(() => run({ to: 4 }), /장비/);
  assert.throws(() => run({ index: -1 }), /장비/);
  assert.throws(() => run({ id: 'DA_LastWhisper' }), /장비/);
  assert.throws(() => run({}, {}), /패치/);
  assert.throws(() => run({}, { revision: 'other' }), /패치/);
  assert.throws(() => run({}, transferConfig(), []), /상대/);
  team[2] = slot('바루스', 5, 2, ['DA_LastWhisper', 'DA_Deathblade', 'DA_SpearOfShojin']);
  assert.deepEqual(Battle.transferTargets(team, 0, 0), [1]);
  assert.throws(() => run({}), /장비/);
  assert.deepEqual(Battle.transferTargets(transferMatch(['DA_Component_BFSword']), 0, 0), []);
  assert.deepEqual(Battle.transferTargets(transferMatch(['DA_Heartsteel19_Emblem']), 0, 0), []);
  assert.deepEqual(Battle.transferTargets(transferMatch(['DA_Artifact_VoidGauntlet']), 0, 0), []);
});
test('radiant gear and duplicate slots move just one item with spells and traits off', () => {
  const item = 'DA_InfinityEdgeRadiant';
  const own = transferMatch([ie38, item, ie38]),
    enemy = transferEnemy();
  const req = { ...transferRequest, index: 1, id: item };
  const opts = { ...transferConfig(), traits: false };
  const changed = Battle.transferTrial(own, enemy, false, opts, req);
  const direct = Battle.compare(
    [slot('릴리아', 1, 2, [ie38, ie38]), slot('바루스', 4), slot('바루스', 5, 2, ['DA_LastWhisper', item])],
    enemy,
    false,
    opts,
  );
  assert.deepEqual(
    changed.actors.map((a) => a.after.dealt),
    [direct.average[0][0].dealt, direct.average[0][2].dealt],
  );
  assert.equal(changed.actors[0].after.casts, 0);
  assert.deepEqual(
    own[0].equipment.map((i) => i.id),
    [ie38, item, ie38],
  );
});

test('set 19 augment deltas respect the chosen army, patch, slots, and starting rows',()=>{
  const a=[slot('릴리아',1),slot('레넥톤',2),slot('럭스',4)];
  const b=[slot('릴리아',3)];
  const run=(choices,revision=rules.revision)=>Battle.compare(a,b,false,{traits:false,revision,choices:[choices,{}]});
  const get=r=>r.average.map(t=>t.map(u=>Math.round(u.maxHp)));
  const base=run({});
  const both=run({augment1:'DA_BoxingLessons',augment2:'DA_TwinGuardians',augment3:'DA_TonsOfStatsI'});
  assert.deepEqual(get(both)[0].map((v,i)=>v-get(base)[0][i]),[204,204,104]);
  assert.deepEqual(get(both)[1],get(base)[1]);
  assert.equal(both.choices[0].augment2,'DA_TwinGuardians');
  assert.throws(()=>run({augment1:'DA_BoxingLessons',augment3:'DA_BoxingLessons'}));
  assert.throws(()=>run({augment1:'unsupported'}));
  assert.deepEqual(get(run({augment1:'DA_BoxingLessons'},'other')),get(run({},'other')));
  a[1].row=3;
  assert.deepEqual(get(run({augment1:'DA_TwinGuardians'})),get(run({})));
  a[0].equipment=[armory.items.find(i=>i.id==='DA_Component_ChainVest')];
  assert.equal(Math.round(run({augment1:'DA_SweetTreats'}).average[0][0].maxHp-run({}).average[0][0].maxHp),16);
});
test('timed augment effects require a long fight and persist across identical seeds',()=>{
  const a=[slot('릴리아',3)],b=[slot('릴리아',4)];
  const run=id=>Battle.compare(a,b,false,{traits:false,choices:[id?{augment1:id}:{},{}]});
  const base=run(), boosted=run('DA_Ascension');
  assert.ok(boosted.average[0][0].dealt>base.average[0][0].dealt);
  assert.deepEqual(run('DA_Ascension').average,boosted.average);
  assert.ok(run('DA_ThatsThatEspresso').average[0][0].dealt>base.average[0][0].dealt);
});

test('team-relative corner, center, isolated duets and hex adjacency respect mirrored boards',()=>{
  assert.equal(Object.keys(Battle.augments).length,32);
  const a=[slot('릴리아',4),slot('레넥톤',5),slot('럭스',7)];
  const hits=(id,t=0)=>Battle.augmentTargets(a,t,'DA_'+id);
  assert.deepEqual(hits('FindYourCenter'),[true,false,false]);
  assert.deepEqual(hits('ItsMeBaby'),[false,false,true]);
  assert.deepEqual(hits('ItsMeBaby',1),[false,false,false]);
  a[2].column=1;
  assert.deepEqual(hits('ItsMeBaby',1),[false,false,true]);
  for (const suffix of ['','II','III'])assert.deepEqual(hits('DangerousDuet'+suffix),[true,true,false]);
  a[2].column=6;a[2].row=1;
  assert.deepEqual(hits('DangerousDuet'),[false,false,false]);
  assert.deepEqual(hits('GroupHugI'),[1,2,1]);
  assert.deepEqual(hits('GroupHugII',1),[1,2,1]);
  a[2].row=2;a[2].column=4;
  assert.deepEqual(hits('GroupHugI'),[2,2,2]);
  assert.deepEqual(hits('GroupHugI',1),[2,1,1]);
});

test('equipment, duplicate, cost, row and percent health conditions use deployed champions',()=>{
  const a=[slot('릴리아',4,2,['DA_GargoyleStoneplate']),slot('럭스',5)];
  const run=key=>Battle.compare(a,[slot('릴리아')],false,
    {traits:false,choices:[key?{augment1:'DA_'+key}:{},{}]}).average[0];
  const hp=key=>run(key).map(u=>Math.round(u.maxHp));
  const base=hp();
  assert.deepEqual(hp('SoloPlate'),[Math.round(base[0]*1.17),base[1]]);
  assert.deepEqual(hp('FindYourCenter'),[Math.round(base[0]*1.25),base[1]]);
  run('GiantAndMighty').forEach((u,i)=>assert.ok(Math.abs(u.maxHp-(run()[i].maxHp+225)*1.1)<.001));
  for(const key of ['CyberneticUplink_Gold','CyberneticImplants_Gold'])
    assert.deepEqual(hp(key),[base[0]+100,base[1]]);
  assert.deepEqual(hp('GlassCannon_Gold'),base);
  const hits=key=>Battle.augmentTargets(a,0,'DA_'+key);
  assert.deepEqual(hits('HoldTheLine'),[false,true]);
  a.push(slot('릴리아',6));
  assert.deepEqual(hits('DoubleTrouble'),[true,false,true]);
  assert.deepEqual(hp('SoloPlate'),hp());
  a.push(slot('릴리아',2));
  assert.equal(hits('DoubleTrouble').some(Boolean),false);
  assert.equal(hits('GildedSteel').some(Boolean),false);
  a[3].unit=catalog.units.find(u=>u.cost===5);
  assert.deepEqual(hits('GildedSteel'),[true,true,true,false]);
});

test('timed effects change long battles and all combat augment options survive a paired trial',()=>{
  const a=[slot('릴리아')],b=[slot('릴리아')];
  const trial=(id,spells=false)=>Battle.compare(a,b,spells,{traits:false,choices:[id?{augment1:id}:{},{}]});
  const base=trial();
  for(const id of Object.keys(Battle.augments)){
    const r=trial(id);
    assert.equal(r.choices[0].augment1,id);
    assert.ok(r.average.flat().every(u=>Number.isFinite(u.dealt)&&Number.isFinite(u.maxHp)));
  }
  for(const id of ['DA_BaronsLair','DA_FocusedFire'])assert.ok(trial(id).average[0][0].dealt>base.average[0][0].dealt);
  assert.ok(trial('DA_ArcaneViktory').average[1][0].dealt<base.average[1][0].dealt);
  assert.ok(trial('DA_CryMeARiver',true).average[0][0].casts>trial(null,true).average[0][0].casts);
});
