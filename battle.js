'use strict';

const Battle = (() => {
  const STEP = 0.25;
  const MAX_TIME = 40;
  const TRIALS = 20;
  const HP_STAR = [1, 1.8, 3.24, 5.83];
  const AD_STAR = [1, 1.5, 2.25, 3.375];
  const kinds = {'물리 피해': 'armor', '마법 피해': 'mr', '고정 피해': 'pure'};
  const positionKey = ({y, x}) => `${y}/${x}`;

  function distance(a, b) {
    const dq = a.x - Math.floor(a.y / 2) - b.x + Math.floor(b.y / 2);
    const dr = a.y - b.y;
    return Math.max(Math.abs(dq), Math.abs(dr), Math.abs(dq + dr));
  }

  const neighbors = Array.from({length: 8}, (_, y) => Array.from({length: 7}, (_, x) => {
    const cells = [];
    for (let dy = -1; dy <= 1; dy++) {
      for (let dx = -1; dx <= 1; dx++) {
        const next = {y: y + dy, x: x + dx};
        if (next.y >= 0 && next.y < 8 && next.x >= 0 && next.x < 7 && distance({x, y}, next) === 1) cells.push(next);
      }
    }
    return cells;
  }));

  function random(seed) {
    let state = seed >>> 0;
    return () => {
      state = (Math.imul(1664525, state) + 1013904223) >>> 0;
      return state / 4294967296;
    };
  }

  function abilityFor(unit, stars) {
    if (unit.stats.maxMana < 10) return {damage: null, kind: '', shield: 0};
    const damage = unit.ability.effects.find((effect) => kinds[effect.label] && !effect.percent && effect.values.length >= 2);
    const shield = unit.ability.effects.find((effect) => effect.label === '보호막' && !effect.percent && effect.values.length >= 2);
    const value = (effect) => effect ? Math.min(5000, effect.values[Math.min(stars, effect.values.length) - 1]) : 0;
    return {damage: value(damage), kind: damage ? kinds[damage.label] : '', shield: value(shield)};
  }

  function startUnit(slot, team, rng, spells) {
    const {unit, stars, row, column} = slot;
    const stats = unit.stats;
    const gear = {};
    for (const item of slot.equipment || []) {
      for (const [key, value] of Object.entries(item.stats)) gear[key] = (gear[key] || 0) + value;
    }
    const hp = Math.max(1, stats.hp * HP_STAR[stars - 1] + (gear.health || 0));
    return {
      team, name: unit.label, y: team === 0 ? 3 + row : 4 - row, x: column - 1,
      hp, maxHp: hp, ad: stats.ad * AD_STAR[stars - 1] * Math.max(0, 1 + (gear.attackDamage || 0) / 100),
      as: stats.as * Math.max(0.1, 1 + (gear.attackSpeed || 0) / 100),
      armor: stats.armor + (gear.armor || 0), mr: stats.mr + (gear.magicResist || 0), range: stats.range,
      mana: Math.min(stats.maxMana || 0, (stats.startMana || 0) + (gear.mana || 0)), maxMana: stats.maxMana || 0,
      manaRegen: Math.max(0, gear.manaRegen || 0),
      damageAmp: Math.max(0, 1 + (gear.damageAmp || 0) / 100),
      damageTaken: Math.max(0.1, 1 - (gear.durability || 0) / 100),
      skill: spells ? abilityFor(unit, stars) : null, shield: 0, shieldEnds: 0,
      nextAction: rng() * STEP, moveAfter: 0, dealt: 0, casts: 0,
    };
  }

  function reduction(resistance) {
    return resistance >= 0 ? 100 / (100 + resistance) : 2 - 100 / (100 - resistance);
  }

  function nearest(actor, enemies, rng) {
    let minimum = Infinity;
    const choices = [];
    for (const enemy of enemies) {
      const current = distance(actor, enemy);
      if (current > minimum) continue;
      if (current < minimum) choices.length = 0;
      minimum = current;
      choices.push(enemy);
    }
    return [choices[Math.floor(rng() * choices.length)], minimum];
  }

  function runTrial(own, opponent, spells, seed) {
    const rng = random(seed);
    const teams = [own.map((slot) => startUnit(slot, 0, rng, spells)), opponent.map((slot) => startUnit(slot, 1, rng, spells))];
    let time = 0;
    for (; time < MAX_TIME; time += STEP) {
      const alive = teams.map((team) => team.filter((unit) => unit.hp > 0));
      if (alive.some((team) => !team.length)) break;
      const actors = time % (2 * STEP) ? [...alive[1], ...alive[0]] : alive.flat();
      const occupied = new Set(actors.map(positionKey));
      const attacks = [];
      for (const actor of actors) {
        if (actor.shieldEnds <= time) actor.shield = 0;
        actor.mana = Math.min(actor.maxMana, actor.mana + actor.manaRegen * STEP);
        if (actor.nextAction > time) continue;
        const [target, gap] = nearest(actor, alive[1 - actor.team], rng);
        if (gap > actor.range) {
          if (actor.moveAfter > time) continue;
          const options = neighbors[actor.y][actor.x].filter((cell) => !occupied.has(positionKey(cell)) && distance(cell, target) < gap);
          options.sort((a, b) => distance(a, target) - distance(b, target));
          if (options.length) {
            occupied.delete(positionKey(actor));
            Object.assign(actor, options[0]);
            occupied.add(positionKey(actor));
          }
          actor.moveAfter = time + 0.5;
          continue;
        }
        actor.nextAction = time + 1 / Math.max(0.1, actor.as);
        const skill = actor.skill;
        if (skill && actor.maxMana >= 10 && actor.mana >= actor.maxMana && (skill.damage || skill.shield)) {
          actor.mana = 0;
          actor.casts += 1;
          if (skill.shield) {
            actor.shield = Math.max(actor.shield, skill.shield);
            actor.shieldEnds = time + 4;
          }
          if (skill.damage) attacks.push({actor, target, amount: skill.damage, kind: skill.kind});
        } else {
          if (actor.ad > 0) attacks.push({actor, target, amount: actor.ad * (0.95 + rng() * 0.1), kind: 'armor'});
          if (actor.ad > 0) actor.mana = Math.min(actor.maxMana, actor.mana + 10);
        }
      }
      for (const {actor, target, amount, kind} of attacks) {
        const remaining = amount * actor.damageAmp * target.damageTaken * (kind === 'pure' ? 1 : reduction(target[kind]));
        const absorbed = Math.min(target.shield, remaining);
        target.shield -= absorbed;
        const effective = Math.min(target.hp, remaining - absorbed);
        target.hp -= effective;
        actor.dealt += effective;
        target.mana = Math.min(target.maxMana, target.mana + Math.min(8, effective / 70));
      }
    }
    const live = teams.map((team) => team.filter((unit) => unit.hp > 0));
    const hp = teams.map((team) => team.reduce((sum, unit) => sum + unit.hp, 0) / team.reduce((sum, unit) => sum + unit.maxHp, 0));
    const result = live[0].length === live[1].length && !live[0].length ? 2 : !live[0].length ? 1 : !live[1].length ? 0 : 2;
    return {result, time, hp, teams};
  }

  function compare(own, opponent, spells) {
    if (!own.length || !opponent.length) throw new Error('양쪽에 최소 한 기물을 배치해 주세요.');
    const totals = [0, 0, 0];
    const hp = [0, 0];
    let time = 0;
    let example;
    for (let trial = 0; trial < TRIALS; trial++) {
      const outcome = runTrial(own, opponent, spells, 12345 + trial * 7919);
      totals[outcome.result] += 1;
      hp[0] += outcome.hp[0];
      hp[1] += outcome.hp[1];
      time += outcome.time;
      if (trial === 0) example = outcome.teams;
    }
    return {trials: TRIALS, totals, hp: hp.map((value) => value / TRIALS), time: time / TRIALS, example};
  }

  return {distance, abilityFor, compare};
})();

if (typeof module !== 'undefined') module.exports = Battle;
