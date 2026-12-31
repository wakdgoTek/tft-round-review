'use strict';

const Battle = (() => {
  const STEP = 0.25;
  const MAX_TIME = 40;
  const TRIALS = 20;
  const HP_STAR = [1, 1.8, 3.24, 5.83];
  const AD_STAR = [1, 1.5, 2.25, 3.375];
  const positionKey = ({ y, x }) => `${y}/${x}`;

  function position(team, row, column) {
    return { y: team === 0 ? 3 + row : 4 - row, x: column - 1 };
  }

  function distance(a, b) {
    const dq = a.x - Math.floor(a.y / 2) - b.x + Math.floor(b.y / 2);
    const dr = a.y - b.y;
    return Math.max(Math.abs(dq), Math.abs(dr), Math.abs(dq + dr));
  }

  const neighbors = Array.from({ length: 8 }, (_, y) =>
    Array.from({ length: 7 }, (_, x) => {
      const cells = [];
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          const next = { y: y + dy, x: x + dx };
          if (next.y >= 0 && next.y < 8 && next.x >= 0 && next.x < 7 && distance({ x, y }, next) === 1)
            cells.push(next);
        }
      }
      return cells;
    }),
  );

  // Fast path in open lanes. Only search the 56-cell board when every
  // direct step is occupied. A detour may initially leave the gap unchanged.
  function stepToward(a, target, reach, occupied) {
    const gap=distance(a,target);
    if(gap<=reach)return null;
    const free=neighbors[a.y][a.x].filter(c=>!occupied.has(positionKey(c)));
    const direct=free.find(c=>distance(c,target)<gap);
    if(direct)return direct;
    const seen=new Set(occupied);
    seen.add(positionKey(a));
    const queue=free.map(c=>({cell:c,first:c}));
    for(const c of free)seen.add(positionKey(c));
    for(let i=0;i<queue.length;i++){
      const {cell,first}=queue[i];
      for(const next of neighbors[cell.y][cell.x]){
        const key=positionKey(next);
        if(seen.has(key))continue;
        if(distance(next,target)<=reach)return first;
        seen.add(key);
        queue.push({cell:next,first});
      }
    }
    return null;
  }

  function random(seed) {
    let state = seed >>> 0;
    return () => {
      state = (Math.imul(1664525, state) + 1013904223) >>> 0;
      return state / 4294967296;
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

  const rules = typeof module !== 'undefined' ? require('./battle-set19.js') : Set19;

  const items = typeof module !== 'undefined' ? require('./battle-items19.js') : Gear19;
  const { gainMana } = rules;
  function abilityFor(unit, stars, revision = rules.revision) {
    if (revision !== rules.revision) return null;
    return rules.skill(unit, stars);
  }

  const slotName = (slot) => slot.unit.label + (slot.cloneNumber ? ' 분신 ' + slot.cloneNumber : '');
  function startUnit(slot, team, rng, skill, bonus, equipment) {
    const { unit, stars, row, column } = slot;
    const stats = unit.stats,
      gear = { ...bonus };
    for (const item of slot.equipment || []) {
      for (const [k, v] of Object.entries(item.stats || {})) gear[k] = (gear[k] || 0) + v;
    }
    if (equipment?.power)
      for (const stat of ['attackDamage', 'abilityPower']) gear[stat] = (gear[stat] || 0) + equipment.power;
    if (equipment?.resists)
      for (const stat of ['armor', 'magicResist']) gear[stat] = (gear[stat] || 0) + equipment.resists;
    const rawHp = (stats.hp * HP_STAR[stars - 1] + (gear.health || 0)) * (1 + (skill?.hpBonus || 0));
    const hp = rawHp * (1 + (gear.percentHp || 0) / 100 + (equipment?.hp || 0));
    const kda = bonus.kda || 0;
    const maxMana = (stats.maxMana || 0) * (kda ? 1 - (kda >= 4 ? 0.1 : 0.08) : 1);
    const precision = equipment?.precision || 0;
    const start = Math.min(maxMana, (stats.startMana || 0) + (gear.mana || 0));
    const mana = Math.min(maxMana, start + (equipment?.start || 0) * (1 + (equipment?.mana || 0)));
    return {
      team,
      name: slotName(slot),
      gearCount: slot.equipment?.length || 0,
      id: unit.id,
      tank: /^(Magic|Attack|Hybrid)Tank(?:_|$)/.test(slot.role || ''),
      ...position(team, row, column),
      stars,
      skill,
      bonus,
      hp,
      maxHp: hp,
      startHp: hp,
      baseHp: stats.hp * HP_STAR[stars - 1],
      rawHp,
      ad: stats.ad * AD_STAR[stars - 1],
      adScale: 1 + (gear.attackDamage || 0) / 100,
      ap: 1 + (gear.abilityPower || 0) / 100,
      as: stats.as,
      speed: (gear.attackSpeed || 0) / 100,
      range: stats.range+(equipment?.cannon||0),
      armor: stats.armor + (gear.armor || 0),
      mr: stats.mr + (gear.magicResist || 0),
      mana,
      gear: equipment,
      gearMana: mana - start,
      gearBlocked: 0,
      gearDamage: 0,
      sparkTime: 0,
      shroudTime: 0,
      gunHeal: 0,
      unstoppableUntil: equipment?.quick || 0,
      maxMana,
      manaRegen: (gear.manaRegen || 0) + (skill?.manaRegen || 0),
      amp: 1 + (gear.damageAmp || 0) / 100,
      durability: (gear.durability || 0) / 100,
      leech: (gear.omnivamp || 0) / 100 + (skill?.vamp || 0),
      crit: Math.min(1, (25 + (gear.critChance || 0)) / 100),
      critPower: 1.4 + (gear.critPower || 0) / 100 + Math.max(0, precision - 1) * 0.1,
      critSpell: precision > 0,
      shield: 0,
      layers: [],
      stun: 0,
      weaken: 0,
      slow: 0,
      shred: 0,
      wound: 0,
      burn: 0,
      disks: 0,
      nextAction: 0,
      moveAfter: rng() * STEP,
      nextPulse: 1,
      attacks: 0,
      casts: 0,
      dealt: 0,
      taken: 0,
      spellDamage: 0,
      beamDamage: 0,
      viHealing: 0,
      giftHealing: 0,
      shardDamage: 0,
      healed: 0,
      overheal: 0,
      blocked: 0,
      impacts: 0,
      lastHp: [],
      shots: 0,
      buffEnd: 0,
      buffAttacks: 0,
      kdaStart: -1,
      marked: null,
      dots: [],
      timer: skill?.timer || 0,
      missing: 0,
      linkUntil: 0,
      linkDamage: 0,
    };
  }

  function shield(who, amount, until, source = who, item = false, fade = 0) {
    amount *= (1 + (source.bonus.supportPower || 0)) * (1 + (who.gear?.received || 0));
    if (!(amount > 0)) return;
    who.layers.push({ amount, until, item, decay: fade ? (amount * STEP) / fade : 0 });
    who.layers.sort((a, b) => a.until - b.until);
    who.shield += amount;
  }

  function heal(source, who, amount) {
    if (who.hp <= 0 || !(amount > 0)) return;
    const available =
      amount *
      (1 + (who.gear?.received || 0)) *
      (1 + (source.bonus.supportPower || 0)) *
      (who.wound > 0 ? 0.67 : 1);
    const n = Math.min(Math.max(0, who.maxHp - who.hp), available);
    source.overheal += available - n;
    who.hp += n;
    who.received = (who.received || 0) + n;
    source.healed += n;
    return n;
  }

  function checkGrowth(a) {
    const s = a.skill;
    if (!s?.largeHit || a.large || a.maxHp < s.largeThreshold) return;
    a.large = true;
    const extra = a.maxHp * s.largeGrowth;
    a.maxHp += extra;
    a.hp += extra;
  }
  function grow(a, amount) {
    a.maxHp += amount;
    a.hp += amount;
    checkGrowth(a);
  }

  function ordered(center, units) {
    return [...units].sort((a, b) => distance(center, a) - distance(center, b));
  }

  // Project hex centers onto the ray from attacker through aim. Accept a
  // half-hex on either side, and resolve penetration in near-to-far order.
  function ray(actor, aim, enemies) {
    const col = (u) => u.x + (u.y % 2) * 0.5;
    const dx = col(aim) - col(actor),
      dy = aim.y - actor.y;
    const length2 = dx * dx + 0.75 * dy * dy;
    return ordered(
      actor,
      enemies.filter((t) => {
        const x = col(t) - col(actor),
          y = t.y - actor.y;
        return (
          (t.hp === undefined || t.hp > 0) &&
          x * dx + 0.75 * y * dy > 0 &&
          0.75 * (x * dy - y * dx) ** 2 <= 0.25 * length2
        );
      }),
    );
  }
  function bestRay(actor, target, enemies) {
    let best = ray(actor, target, enemies);
    for (const aim of enemies) {
      if (aim === target || aim.hp <= 0) continue;
      const other = ray(actor, aim, enemies);
      if (other.length > best.length) best = other;
    }
    return best;
  }
  // Blink and return are atomic: the firing hex never displaces the real
  // actor or changes occupancy, aura origins or the next attack position.
  function blastOrigin(a, target, enemies, occupied) {
    const gap = distance(a, target);
    let origin = a,
      line,
      clearance = -1;
    if (a.skill.moveRange)
      for (const cell of boardCells) {
        if (
          distance(a, cell) > a.skill.moveRange ||
          distance(cell, target) <= gap ||
          occupied.has(positionKey(cell))
        )
          continue;
        let nearest = Infinity;
        for (const other of enemies) nearest = Math.min(nearest, distance(cell, other));
        if (nearest < gap) continue;
        const hits = bestRay(cell, target, enemies);
        if (!line || hits.length > line.length || (hits.length === line.length && nearest > clearance)) {
          origin = cell;
          line = hits;
          clearance = nearest;
        }
      }
    return { origin, line: line || bestRay(a, target, enemies) };
  }
  // A new target is acquired once. Retrying a blocked dash on every tick
  // would bypass normal movement and produce free repeated attacks.
  function dashOnAcquire(a, target, occupied) {
    const initial = distance(a, target);
    let gap = initial;
    if (gap <= 1) return gap;
    let landing,
      travel = Infinity;
    for (const cell of boardCells) {
      const steps = distance(a, cell);
      if (!steps || steps > a.skill.moveRange || occupied.has(positionKey(cell))) continue;
      const next = distance(cell, target);
      if (next >= initial || next > gap || (next === gap && steps >= travel)) continue;
      landing = cell;
      travel = steps;
      gap = next;
    }
    if (relocate(a, landing, occupied)) a.targetDashes = (a.targetDashes || 0) + 1;
    return distance(a, target);
  }
  function idolBolts(actor, enemies, queue) {
    const nearby = ordered(
      actor,
      enemies.filter((t) => t.hp > 0),
    ).slice(0, rules.rock.targets);
    const damage = actor.rockDamage * rules.rock.repeat;
    actor.rockDamage = 0;
    if (!nearby.length || damage <= 0) return;
    for (let i = 0; i < rules.rock.targets; i++) {
      queue.push({
        actor,
        target: nearby[i % nearby.length],
        amount: damage / rules.rock.targets,
        kind: 'mr',
        spell: true,
        periodic: true,
      });
      actor.bolts = (actor.bolts || 0) + 1;
    }
  }
  const amount = rules.amount;

  function hit(q, a, t, ref, factor = 1, opts = {}) {
    if (!ref || !t || factor <= 0) return;
    const raw = amount(a, ref) * factor;
    if (raw > 0)
      q.push({
        actor: a,
        target: t,
        amount: raw,
        kind: ref[0] === 'p' ? 'armor' : 'mr',
        spell: true,
        ...opts,
      });
  }

  // One active infection per target. Reapplication extends the duration but
  // preserves the next tick so fast attacks cannot suppress damage.
  function infect(a, target, time) {
    const s = a.skill;
    const current = target.infection;
    const next = current && current.expires >= time ? current.next : time + 1;
    target.infection = {
      actor: a,
      damage: amount(a, s.poison) / s.poisonTime,
      expires: time + s.poisonTime,
      next,
    };
  }
  function spread(dead, team, time, queue) {
    const infection = dead.infection;
    if (!infection || infection.expires < time) return;
    dead.infection = null;
    const center = ordered(
      dead,
      team.filter((t) => t.hp > 0 && (!t.infection || t.infection.expires < time)),
    )[0];
    if (!center) return;
    const source = infection.actor;
    source.spreads = (source.spreads || 0) + 1;
    for (const t of team) {
      if (t.hp <= 0 || distance(center, t) > 1) continue;
      infect(source, t, time);
      hit(queue, source, t, source.skill.spreadHit);
    }
  }

  // A renewed charm extends a single interval. A harmful status can supply
  // the same interval while Vladimir is alive, without doubling its duration.
  function isCharmed(t, time) {
    if (!t.audience) return false;
    if (t.charm > time) return true;
    return (
      (t.burn > time ||
        t.wound > 0 ||
        t.shred > time ||
        t.sunder > time ||
        items.nearby(t, 'armor', distance) ||
        items.nearby(t, 'mr', distance) ||
        t.weaken > time ||
        t.slow > time ||
        inPaint(t)) &&
      t.audience.singers.some((a) => a.hp > 0)
    );
  }
  function charm(a, t, until) {
    if (!t.audience || !a.ensemble || !(until > (t.charm || 0))) return;
    t.charm = until;
    t.charmer = a.name;
    a.charms = (a.charms || 0) + 1;
  }
  function advanceClassic(team, time, record) {
    let e;
    for (const t of team) {
      if (t.hp <= 0 || !isCharmed(t, time)) continue;
      e = t.audience;
      e.seconds += STEP;
      if (record) {
        const passive = !(t.charm > time);
        const source = passive ? '블라디미르 · 해로운 효과' : t.charmer;
        const events = (t.charmLog ??= []);
        const last = events.at(-1);
        if (last?.to === time && last.source === source) last.to = time + STEP;
        else events.push({ source, passive, from: time, to: time + STEP });
      }
    }
    if (!e) return;
    const steps = Math.floor(e.seconds / rules.classic.interval);
    if (steps === e.steps) return;
    for (const a of e.members) a.amp += ((steps - e.steps) * rules.classic.ampPerStep) / 100;
    e.steps = steps;
  }
  function charmDeath(t, time) {
    if (t.bonus.clone || t.bonus.idol || !isCharmed(t, time) || t.roseCounted) return;
    t.roseCounted = true;
    const e = t.audience;
    e.kills++;
    if (e.tier < 2) return;
    for (const f of e.members) {
      if (f.hp <= 0) continue;
      const before = f.hp;
      heal(f, f, rules.classic.rose * f.maxHp);
      e.healing += f.hp - before;
    }
  }
  function drainTick(a, time) {
    const d = a.drainState;
    if (!d) return;
    for (const t of d.targets) {
      if (t.hp <= 0) continue;
      const n = Math.max(0, Math.min(t.maxHp - 1, d.step));
      t.maxHp -= n;
      t.hp = Math.min(t.hp, t.maxHp);
      grow(a, n);
      a.drained = (a.drained || 0) + n;
    }
    if (time >= d.until) a.drainState = null;
  }
  function stun(t, time, seconds) {
    if (!t.skill?.song && !t.bonus.unstoppable && !(t.unstoppableUntil > time))
      t.stun = Math.max(t.stun, time + seconds);
  }
  function bonusSpeed(a, time) {
    const s = a.skill,
      b = a.bonus;
    const stacks = (b.swift || 0) * Math.min(5, Math.floor(time / 2));
    const kda = b.kda >= 3 ? 0.45 * Math.max(0, 1 - (time - a.kdaStart) / 8) * (b.kda >= 4 ? 1.25 : 1) : 0;
    return (
      a.speed + (a.gear?.hatchet ? a.missing*1.5 : 0) +
      kda +
      (a.shots ? s.shotAS || 0 : 0) +
      (a.linkUntil > time ? (a.linkSpeed * (a.linkUntil - time)) / a.linkDuration : 0) +
      (a.rageSpeed || 0) +
      (a.buffEnd > time ? s?.buffAS || 0 : 0) +
      (stacks + (b.mosh || 0) * (1 + a.missing)) / 100
    );
  }
  // Decay independently of permanent equipment and other buffs. Refreshing
  // a shield can restart attack speed without adding another health pool.
  function ragePulse(a, time) {
    const r = a.skill.rage;
    if (a.rageStart === undefined) {
      const lost = a.leader?.hp <= 0;
      if (!lost && a.hp > r.threshold * a.maxHp) return;
      a.rageStart = time;
      a.rageCount = 1;
      a.rageFrom = lost ? '애니 탈락' : '체력 30% 이하';
      a.rageSpeedStart = time;
      a.ragePool = r.hp;
      grow(a, r.hp);
    }
    const remaining = (start) => Math.max(0, 1 - (time - start) / r.seconds);
    const ratio = remaining(a.rageStart);
    const next = ratio * r.hp;
    a.maxHp = Math.max(1, a.maxHp + next - a.ragePool);
    a.hp = Math.min(a.hp, a.maxHp);
    a.ragePool = next;
    a.rageAD = r.ad * ratio;
    a.rageSpeed = r.speed * remaining(a.rageSpeedStart);
  }
  function pulse(a, friends, enemies, time, q) {
    const s = a.skill,
      b = a.bonus;
    a.layers = a.layers.filter((l) => {
      if (l.decay) l.amount = Math.max(0, l.amount - l.decay);
      return l.until > time && l.amount > 0;
    });
    a.shield = a.layers.reduce((sum, l) => sum + l.amount, 0);
    a.wound = items.wound(a, time);
    if (time % 1 === 0) {
      rules.onSecond(a, time, heal);
      items.onSecond(a, time, heal);
    }
    if (b.kda && (time === 0 || time === 8)) {
      a.kdaStart = time;
      const mul = b.kda >= 4 ? 1.25 : 1;
      if (b.kda >= 2) shield(a, a.maxHp * 0.12 * mul, time + 8);
      if (b.kda >= 5) for (const t of enemies) stun(t, time, 0.8);
      if (b.kda >= 6 && friends.find((f) => f.bonus.kda) === a)
        for (const t of enemies) {
          t.dots.push({ actor: a, damage: (t.maxHp * 0.08) / 8, left: 8 });
        }
    }
    if (b.courage && a.hp <= 0.35 * a.maxHp && !a.courage) {
      shield(a, ((a.received || 0) + a.blocked) * 0.4, time + 4);
      a.courage = true;
    }
    if (b.mount && !a.mounted && a.hp <= a.maxHp / 2) {
      a.mounted = true;
      a.restore = time + 1.5;
    }
    if (a.restore > time) heal(a, a, (a.maxHp * STEP) / 1.5);
    if (s?.transformAt && !a.dragon && a.hp <= a.maxHp * s.transformAt) {
      a.dragon = true;
      a.dragonAt = time;
      grow(a, s.dragonHp);
      a.speed += s.dragonSpeed;
      a.dragonAttacks = 0;
    }
    if (s?.rage) ragePulse(a, time);
    if (b.collab && !a.inspired && a.impacts >= 8) {
      a.inspired = true;
      a.adScale += b.collab / 100;
      a.ap += b.collab / 100;
    }
    // Read the current modifiers without mutating the source stats every tick.
    if (s?.song && b.producer) {
      a.converted = Math.max(0, rules.attackScale(a) - 1) + Math.max(0, bonusSpeed(a, time));
      a.maxConverted = Math.max(a.maxConverted || 0, a.converted);
    }
    if (s?.shadow && !a.shadow && a.hp <= 0.7 * a.maxHp) {
      a.shadow = true;
      a.shadowAt = time;
      a.shadowCount = 1;
      a.hiddenUntil = time + s.shadowSeconds;
    }
    if (s?.finish && a.buffEnd && a.buffEnd <= time) {
      const t = ordered(a, enemies)[0];
      for (const other of enemies.filter((e) => distance(e, t) <= 2)) hit(q, a, other, s.finish);
      hit(q, a, t, s.perAttack, a.buffAttacks);
      a.buffEnd = 0;
    }
    // A total over a duration is not a per-second heal. Snapshot the pool at cast,
    // then resolve on the caster's own clock, including fractional cast times.
    if (a.drainState) drainTick(a, time);
    if (a.recovery) {
      const phase = a.recovery;
      heal(a, a, phase.perStep);
      if (s.periodicArea && time >= phase.nextArea) {
        phase.nextArea++;
        for (const t of enemies) if (distance(a, t) <= s.radius) hit(q, a, t, s.periodicArea);
      }
      if (time >= a.buffEnd) {
        if (s.landing) {
          a.landings = (a.landings || 0) + 1;
          for (const t of enemies)
            if (distance(phase.target, t) <= s.radius) {
              hit(q, a, t, s.landing);
              stun(t, time, s.liftSeconds);
            }
        }
        a.recovery = null;
      }
    }
    if (a.wildGrowth) {
      const g = a.wildGrowth;
      if (time >= g.next) {
        for (const t of enemies)
          if (distance(a, t) <= 1) {
            hit(q, g.source, t, g.source.skill.alternateBuff);
            g.source.wildTicks = (g.source.wildTicks || 0) + 1;
          }
        g.next++;
      }
      if (time >= g.end) {
        a.maxHp = Math.max(1, a.maxHp - g.amount);
        a.hp = Math.min(a.maxHp, a.hp);
        a.wildGrowth = null;
      }
    }
    if (a.infection) {
      const d = a.infection;
      if (time > d.expires) a.infection = null;
      else if (time >= d.next) {
        q.push({ actor: d.actor, target: a, amount: d.damage, kind: 'mr', spell: true, periodic: true });
        d.next++;
      }
    }
    if (time < a.nextPulse) return;
    a.nextPulse += 1;
    if (a.revived) {
      const before = a.hp;
      a.hp = Math.max(0, a.hp - a.maxHp * 0.22);
      if (a.finishers) watchHealth(a, before, friends, q);
      if (a.hp <= 0) {
        a.expired = true;
        rules.enemyFell(enemies);
        charmDeath(a, time);
        spread(a, friends, time, q);
      }
    }
    if (a.hp <= 0) return;
    if (b.idol?.tier === 4 && time % rules.rock.period === 0) idolBolts(a, enemies, q);
    if (b.regen) heal(a, a, b.regen * a.maxHp);
    if (a.fires || a.burn >= time) items.burnTick(a, time, q);
    for (const d of a.dots) {
      q.push({ actor: d.actor, target: a, amount: d.damage, kind: 'mr', spell: true, periodic: true });
      d.left--;
    }
    a.dots = a.dots.filter((d) => d.left > 0);
    a.mr -= a.disks;
    if (!s) return;
    if (s.charmPeriod && time % s.charmPeriod === 0) {
      const far = ordered(
        a,
        enemies.filter((t) => t.hp > 0 && !isCharmed(t, time)),
      ).at(-1);
      if (far) charm(a, far, time + s.distantCharm);
    }
    if (s.heartRegen && time % 4 === 0) heal(a, a, a.maxHp * s.heartRegen * (1 + a.missing));
    if (s.song && time % 3 === 0) {
      gainMana(a, s.effects[s.songMana]);
      for (const t of ordered(a, enemies).slice(0, 3)) hit(q, a, t, s.song);
      for (const f of ordered(a, friends).slice(0, 2)) shield(f, amount(a, s.songShield), time + 3, a);
    }
    if (s.aura || (s.persistent && a.casts)) {
      for (const t of enemies.filter((e) => distance(a, e) <= 1)) {
        hit(q, a, t, s.aura || s.persistent);
        if (s.pulseGain) hit(q, a, t, s.pulseGain, a.casts - 1);
      }
    }
    if (s.roll) hit(q, a, ordered(a, enemies)[0], s.roll, 1 + 0.3 * a.casts);
    if (a.buffEnd >= time) {
      heal(a, a, amount(a, s.regen));
      if (s.allyRegen)
        for (const f of friends)
          if (f !== a && distance(f, a) <= s.radius) heal(a, f, amount(a, s.allyRegen));
      if (s.pulse)
        for (const t of enemies.filter((e) => distance(a, e) <= (s.radius || 2))) {
          hit(q, a, t, s.pulse, 1, s.charmSmaller && t.maxHp < a.maxHp ? { charmUntil: a.buffEnd } : {});
        }
      if (s.zone) {
        const zone = enemies.filter((e) => distance(a.zone, e) <= 1);
        for (const t of zone) hit(q, a, t, s.zone, 1 / zone.length);
      }
    }
  }
  // Pick the empty adjacent hex most closely aligned with the forward
  // direction. Never swap, enter a blocked cell or teleport off the board.
  function blinkPast(a, target, occupied) {
    const centerX = (cell) => cell.x + (cell.y % 2) / 2;
    const dx = centerX(target) - centerX(a),
      dy = target.y - a.y;
    let best = 0,
      landing;
    for (const cell of neighbors[target.y][target.x]) {
      if (occupied.has(positionKey(cell))) continue;
      const projection = (centerX(cell) - centerX(target)) * dx + 0.75 * (cell.y - target.y) * dy;
      if (projection > best) {
        best = projection;
        landing = cell;
      }
    }
    if (!relocate(a, landing, occupied)) return;
    a.blinks = (a.blinks || 0) + 1;
  }

  function relocate(actor, cell, occupied) {
    if (!cell || occupied.has(positionKey(cell))) return false;
    occupied.delete(positionKey(actor));
    Object.assign(actor, cell);
    occupied.add(positionKey(actor));
    return true;
  }
  function tumble(actor, threat, enemies, time, occupied) {
    const effect = actor.skill.tumble;
    if (actor.nextRoll > time) return;
    actor.nextRoll = time + effect.cooldown;
    actor.rollUntil = time + effect.seconds;
    actor.rollGuard = effect.guard * rules.powerScale(actor);
    actor.rolls = (actor.rolls || 0) + 1;
    // Prefer safe hexes within firing range. The guard can still activate
    // when surrounded and unable to move.
    let best = -Infinity,
      landing;
    const current = distance(actor, threat);
    for (const cell of neighbors[actor.y][actor.x]) {
      if (occupied.has(positionKey(cell))) continue;
      const gap = distance(cell, threat);
      if (gap < current || gap > Math.max(current, actor.range)) continue;
      let nearest = Infinity;
      for (const other of enemies) if (other.hp > 0) nearest = Math.min(nearest, distance(cell, other));
      const score = nearest * 16 + gap;
      if (score > best) {
        best = score;
        landing = cell;
      }
    }
    if (relocate(actor, landing, occupied)) actor.rollSteps = (actor.rollSteps || 0) + 1;
  }
  function throwNails(a, candidates, enemies, queue, occupied) {
    const s = a.skill;
    const target = ordered(
      a,
      candidates.filter((t) => distance(a, t) <= s.reach),
    ).at(-1);
    if (!target) return;
    const gap = distance(a, target);
    a.farthest = Math.max(a.farthest || 0, gap);
    const path = ray(a, target, enemies).filter((t) => distance(a, t) <= gap);
    for (let i = 0; i < s.nailCount; i++) for (const t of path) hit(queue, a, t, s.nails, 1, { nail: true });
    if (gap > 1) {
      const landing = ordered(a, neighbors[target.y][target.x]).find(
        (cell) => !occupied.has(positionKey(cell)),
      );
      if (relocate(a, landing, occupied)) a.warps = (a.warps || 0) + 1;
    }
    hit(queue, a, target, s.hit);
  }
  // A team shares its paint, but opposing teams and different trials never share a floor.
  // Direct marks travel with the unit. Tile effects are read at the unit's current position.
  function inPaint(t) {
    return t.painted || t.floorPaint?.cells.has(positionKey(t));
  }
  const boardCells = neighbors.flatMap((row, y) => row.map((_, x) => ({ x, y })));
  function skate(a, target, candidates, enemies, q, occupied) {
    const s = a.skill;
    let best,
      aim,
      score = -1;
    for (const candidate of [target, ...candidates.filter((t) => t !== target)]) {
      const line = ray(a, candidate, enemies);
      const fresh = line.filter((t) => !t.painted).length;
      const value = fresh * (enemies.length + 1) + line.length;
      if (value > score) {
        best = line;
        aim = candidate;
        score = value;
      }
    }
    const path = ray(a, aim, boardCells);
    const cells = new Set([positionKey(a), ...path.map(positionKey)]);
    for (const t of best) hit(q, a, t, s.skate, 1, { paintMark: true });
    // Resolve after the original hits so earlier queued attacks never benefit retroactively.
    q.push({ paintFloor: target.floorPaint, cells });
    if (a.casts % 3 === 0)
      for (const t of enemies)
        if (inPaint(t) || cells.has(positionKey(t))) hit(q, a, t, s.ignite, 1, { ignite: true });
    relocate(
      a,
      path.reverse().find((c) => !occupied.has(positionKey(c))),
      occupied,
    );
  }
  // Uniform radial directions, with angle zero pointing along the incoming
  // shot. A projectile can pierce multiple victims, never its own origin.
  function fragmentHits(a, origin, victims, count, q, multiplier) {
    const cx = (u) => u.x + (u.y % 2) * 0.5;
    const sy = Math.sqrt(0.75);
    const start = Math.atan2((origin.y - a.y) * sy, cx(origin) - cx(a));
    for (let i = 0; i < count; i++) {
      const angle = start + (i * 2 * Math.PI) / count;
      const dx = Math.cos(angle),
        dy = Math.sin(angle);
      for (const t of victims) {
        if (t === origin) continue;
        const x = cx(t) - cx(origin),
          y = (t.y - origin.y) * sy;
        if (x * dx + y * dy <= 0 || Math.abs(x * dy - y * dx) > 0.5 + 1e-9) continue;
        hit(q, a, t, a.skill.fragments, multiplier, { shard: positionKey(origin) });
      }
    }
  }
  function splitShots(a, target, candidates, enemies, q, multiplier) {
    const s = a.skill;
    const aims = ordered(a, [target, ...candidates.filter((t) => t !== target)]).slice(0, s.limit);
    a.primaryShots = (a.primaryShots || 0) + aims.length;
    const counts = aims.map((_, i) =>
      s.fragmentMode === 'off'
        ? 0
        : s.fragmentMode === 'each'
          ? s.count
          : Math.floor(s.count / aims.length) + Number(i < s.count % aims.length),
    );
    for (const [i, t] of aims.entries()) hit(q, a, t, s.primaryShot, multiplier, { emitted: counts[i] });
    for (const [i, t] of aims.entries()) {
      a.shards = (a.shards || 0) + counts[i];
      if (counts[i]) fragmentHits(a, t, enemies, counts[i], q, multiplier);
    }
  }
  function castFoxFire(a, target, nearby, q, multiplier) {
    const { flow, fox, heart } = a.skill;
    const count = Math.min(flow.max, flow.start + flow.gain * (a.casts - 1));
    const enhanced = a.casts % 2 === 0;
    if (enhanced) {
      a.flowCasts = (a.flowCasts || 0) + 1;
      hit(q, a, target, heart, multiplier);
    }
    for (let i = 0; i < count; i++) hit(q, a, enhanced ? nearby[i % nearby.length] : target, fox, multiplier);
    a.foxShots = (a.foxShots || 0) + count;
  }
  function hook(a, target, queue) {
    if (!switchTarget(a, target)) return;
    hit(queue, a, target, a.skill.switchHit);
    a.hooks = (a.hooks || 0) + 1;
  }
  // Four diagonal neighbors form an X; horizontal neighbors are excluded.
  function cutoff(a) {
    return Math.min(1, a.skill.execute[Math.min(a.stars, 3) - 1] * rules.powerScale(a));
  }
  function crossStrike(a, target, enemies, queue) {
    const execute = cutoff(a);
    hit(queue, a, target, a.skill.hit, 1, { execute });
    for (const t of enemies)
      if (t.hp > 0 && t.y !== target.y && distance(target, t) === 1)
        hit(queue, a, t, a.skill.splash, 1, { execute });
  }
  function watchHealth(t, before, enemies, queue) {
    if (!t.finishers || t.hp <= 0 || t.hp >= before) return;
    for (const a of t.finishers) {
      if (a.hp <= 0) continue;
      const threshold = cutoff(a) * t.maxHp;
      if (before >= threshold && t.hp < threshold) {
        a.reactions = (a.reactions || 0) + 1;
        a.casts++;
        // A free cast does not consume mana or move the returning caster.
        crossStrike(a, t, enemies, queue);
      }
    }
  }
  function inCone(a, target, other, semicircle = false) {
    const x = (t) => t.x + 0.5 * (t.y % 2);
    const dx = x(target) - x(a),
      dy = target.y - a.y;
    const cx = x(other) - x(a),
      cy = other.y - a.y;
    const dot = dx * cx + 0.75 * dy * cy;
    if (semicircle) return dot >= 0;
    return dot > 0 && 4 * dot * dot >= (dx * dx + 0.75 * dy * dy) * (cx * cx + 0.75 * cy * cy);
  }
  // Queue hits before resolving them so a simultaneous knockout can draw.
  function cast(a, target, friends, enemies, time, q, occupied, candidates) {
    const s = a.skill,
      b = a.bonus;
    a.casts++;
    rules.onCast(a, friends, enemies);
    a.mana = 0;
    if (s.timer) a.timer = time + s.timer;
    if (a.casts === 1 && b.frontGrowth) grow(a, (a.rawHp * b.frontGrowth) / 100);
    if (s.idol) {
      const targets = bestRay(a, target, enemies);
      for (const [i, t] of targets.entries()) hit(q, a, t, 'm1', rules.rock.decay ** i);
      heal(a, a, amount(a, 'h2'));
      a.beamHits = (a.beamHits || 0) + targets.length;
      return;
    }
    if (s.sweep) {
      const path = ray(a, target, boardCells).filter((c) => distance(a, c) <= s.reach);
      const victims = ray(a, target, enemies).filter((t) => distance(a, t) <= s.reach);
      for (const t of victims) hit(q, a, t, s.sweep);
      a.sweepHits = (a.sweepHits || 0) + victims.length;
      a.sweepPath = path.map(positionKey);
      if (
        relocate(
          a,
          path.reverse().find((c) => !occupied.has(positionKey(c))),
          occupied,
        )
      )
        a.sweepDashes = (a.sweepDashes || 0) + 1;
      return;
    }
    if (s.skate) return skate(a, target, candidates, enemies, q, occupied);
    if (s.nails) return throwNails(a, candidates, enemies, q, occupied);
    if (s.execute) return crossStrike(a, target, enemies, q);
    if (s.tumble) tumble(a, target, enemies, time, occupied);
    if (s.cone) {
      hook(a, target, q);
      for (const t of enemies) {
        if (distance(a, t) > s.cone || !inCone(a, target, t)) continue;
        hit(q, a, t, s.area);
        a.kickHits = (a.kickHits || 0) + 1;
      }
      return;
    }
    if (s.aim === 'far') target = ordered(a, enemies).at(-1);
    if (s.aim === 'damage') target = [...enemies].sort((l, r) => r.dealt - l.dealt)[0];
    if (s.web) {
      const aim = target;
      target = ray(a, aim, enemies)[0] || aim;
      if (target !== aim) a.webBlocks = (a.webBlocks || 0) + 1;
    }
    if (s.blast) {
      const { origin, line } = blastOrigin(a, target, enemies, occupied);
      a.blinkCell = origin === a ? null : positionKey(origin);
      if (a.blinkCell) a.blinkCasts = (a.blinkCasts || 0) + 1;
      line.sort((x, y) => y.hp - x.hp);
      for (const [i, t] of line.entries())
        hit(q, a, t, i < 2 ? s.area : s.secondary, 1, { blastTier: i < 2 ? 'primary' : 'secondary' });
      a.blastHits = (a.blastHits || 0) + line.length;
      return;
    }
    if (s.snip) {
      const line = enemies.filter((t) => t.y === target.y);
      for (const t of line) {
        hit(q, a, t, s.area);
        hit(q, a, t, s.split, 1 / line.length);
      }
      a.snipped = (a.snipped || 0) + line.length;
      if (line.length === 1) {
        gainMana(a, s.snip);
        a.refunds = (a.refunds || 0) + 1;
      }
      return;
    }
    if (s.snack) {
      target =
        ordered(
          a,
          candidates.filter((t) => distance(a, t) <= s.reach),
        ).at(-1) || target;
      if (distance(a, target) > 1) {
        const cell = ordered(a, neighbors[target.y][target.x]).find((p) => !occupied.has(positionKey(p)));
        if (relocate(a, cell, occupied)) a.snackJumps = (a.snackJumps || 0) + 1;
      }
    }
    const near = ordered(target, enemies);
    const radius = s.explosion && a.casts % 3 === 0 ? 2 : s.radius || 1;
    const surrounding = s.straight
      ? ray(a,target,enemies).filter(t=>distance(a,t)<=s.straight)
      : near.filter(t=>distance(s.centered?a:target,t)<=radius);
    const nearby = surrounding.slice(0, s.limit || surrounding.length);
    const multiplier = (1 + (s.projectile ? b.encore || 0 : 0)) * (s.explosion || 1);
    const aux = {
      pierce: s.pierce || 0,
      stripArmor: s.stripArmor,
      stripMR: s.stripMR,
      leech: s.spellLeech || 0,
    };
    if (s.veil) {
      hit(q, a, target, s.hit, 1, aux);
      for (const t of enemies)
        if (t !== target && distance(a, t) <= 2 && inCone(a, target, t, true)) hit(q, a, t, s.splash, 1, aux);
      return;
    }
    if (s.slash) {
      a.slashUntil = time + s.slash.seconds;
      if (target.tank) a.tankSlashes = (a.tankSlashes || 0) + 1;
      hit(q, a, target, s.hit, target.tank ? s.slash.tank : 1);
      blinkPast(a, target, occupied);
      for (const t of nearby) hit(q, a, t, s.split, 1 / nearby.length);
      return;
    }
    if (s.form && b.cougar && a.hp >= 0.75 * a.maxHp) {
      for (let i = 0; i < 4; i++) hit(q, a, target, s.form, 1 + 0.4 * i);
      return;
    }
    if (s.transform) {
      if (a.casts === 1) grow(a, amount(a, s.transform));
      else heal(a, a, amount(a, s.repeatHeal));
    }
    if (s.grow) grow(a, amount(a, s.grow));
    heal(a, a, amount(a, s.heal) * (s.missingHeal ? 1 + a.missing : 1));
    if (s.recover) {
      heal(a, a, s.recover * a.lastHp.filter((d) => d.at >= time - 4).reduce((sum, d) => sum + d.value, 0));
      a.lastHp = [];
    }
    if (s.alternateBuff) {
      const ally = friends.filter((f) => f.hp > 0).sort((l, r) => r.ad * r.as - l.ad * l.as)[0];
      if (a.casts % 2) {
        ally.linkDuration = s.seconds;
        ally.linkUntil = time + s.seconds;
        ally.linkDamage = amount(a, s.alternateBuff);
        ally.linkSpeed = rules.haste(a);
        a.whim = { name: ally.name, speed: ally.linkSpeed };
      } else {
        const health = amount(a, s.allyHealth);
        const old = ally.wildGrowth;
        // Recasting on the same ally refreshes one pool, not a second health bar.
        const delta = health - (old?.amount || 0);
        if (delta > 0) grow(ally, delta);
        else {
          ally.maxHp = Math.max(1, ally.maxHp + delta);
          ally.hp = Math.min(ally.hp, ally.maxHp);
        }
        ally.wildGrowth = { source: a, amount: health, end: time + s.seconds, next: old?.next ?? time + 1 };
        a.wild = { name: ally.name, health };
      }
    }
    if (s.speed) a.speed += s.speed;
    if (s.shots) a.shots = s.shots;
    if (s.slam && a.casts === 1) {
      a.range++;
      a.leech += 0.2;
    }
    if (s.seconds) {
      a.buffEnd = time + s.seconds;
      a.buffAttacks = 0;
      if (s.totalHeal)
        a.recovery = { target, perStep: (amount(a, s.totalHeal) * STEP) / s.seconds, nextArea: time + 1 };
      if (s.zone) a.zone = { x: target.x, y: target.y };
    }
    if (s.fragments) return splitShots(a, target, candidates, enemies, q, multiplier);
    if (s.shield && !a.mounted) shield(a, amount(a, s.shield), time + (s.shieldTime || 4));
    if (s.rage && a.rageAD > 0) {
      a.rageSpeedStart = time;
      a.rageSpeed = s.rage.speed;
      a.rageRefresh = (a.rageRefresh || 0) + 1;
    }
    if (s.flame) {
      for (const t of enemies)
        if (distance(a, t) <= s.flame && inCone(a, target, t)) {
          hit(q, a, t, s.area);
          if (t.burn <= time + s.burn) {
            t.burner = a;
            t.burn = time + s.burn;
            t.wound = Math.max(t.wound, s.burn);
          }
          a.flames = (a.flames || 0) + 1;
        }
      return;
    }
    if (s.friendShield) {
      const allies = s.shareShield
        ? friends.filter((f) => f.hp > 0)
        : ordered(
            a,
            friends.filter((f) => f !== a && f.hp > 0),
          ).slice(0, s.friends);
      const each = amount(a, s.friendShield) / (s.shareShield ? Math.max(1, allies.length) : 1);
      if (s.shareShield)
        a.sharedShield = { count: allies.length, amount: each * (1 + (b.supportPower || 0)) };
      for (const f of allies) shield(f, each, time + (s.shieldTime || 4), a);
      if (s.edmHit) a.shieldAllies = (a.shieldAllies || 0) + allies.length;
    }
    if (s.edmHit) {
      const leech = b.edm ? s.edmLeech : 0;
      for (let i = 0; i < s.hits + Number(!!b.edm); i++) hit(q, a, target, s.hit, 1, { leech, punch: true });
      for (const t of nearby) if (t !== target) hit(q, a, t, s.splash, 1, { leech, punchSplash: true });
      return;
    }
    if (s.dot) {
      const poisoned = (t) => t.dots.some((d) => d.toxin);
      const others = near
        .filter((t) => t !== target)
        .sort((a, b) => Number(poisoned(a)) - Number(poisoned(b)));
      for (const [i, t] of [target, ...others.slice(0, s.spread)].entries()) {
        t.dots.push({
          actor: a,
          toxin: true,
          damage: (amount(a, s.dot) * (i ? 1 : s.stacks)) / s.seconds,
          left: s.seconds,
        });
        charm(a, t, time + (t.stars < a.stars ? s.lowerStarCharm : s.charm));
      }
      return;
    }
    if (s.drain) {
      const targets = ordered(a, enemies)
        .filter((t) => distance(a, t) <= 2)
        .slice(0, s.limit);
      if (targets.length) {
        a.drainTargets = (a.drainTargets || 0) + targets.length;
        a.drainState = {
          targets,
          step: (s.drain[Math.min(3, a.stars) - 1] * rules.powerScale(a) * STEP) / s.drainSeconds,
          until: time + s.drainSeconds,
        };
      }
      return;
    }
    if (s.spin) {
      for (const t of enemies)
        if (distance(a, t) === 1) hit(q, a, t, s.area, 1, { charmUntil: time + s.charm });
      hit(q, a, target, s.hit, 1, { charmUntil: time + s.charm });
      return;
    }
    if (s.disk) {
      target.disks++;
      if (target.disks === 5) {
        hit(q, a, target, s.hit, 2.25);
        target.disks = 0;
      }
    }
    if (s.fox) castFoxFire(a, target, nearby, q, multiplier);
    if (s.second) {
      hit(q, a, target, s.second);
      stun(target, time, 1);
      if (a.casts > 1) hit(q, a, target, s.thirdCombo);
    }
    if (s.fifth) {
      const closest = ordered(a, enemies).slice(0, s.limit);
      for (const t of closest) hit(q, a, t, s.area, 1, { charmUntil: time + s.charm });
      if (a.casts % 5 === 0) {
        a.chandeliers = (a.chandeliers || 0) + 1;
        for (const t of enemies) hit(q, a, t, s.fifth, Math.max(0.1, 1 - distance(t, closest[0]) * 0.1));
      }
      return;
    }
    if (s.storm && a.casts === 4)
      for (const t of enemies) t.dots.push({ actor: a, damage: amount(a, s.storm) / 45, left: 45 });
    if (s.ricochet)
      for (let i = 0; i < s.hits; i++) hit(q, a, near[i % near.length], s.ricochet, Math.max(0.2, 0.7 ** i));
    if (s.volley) {
      const list = s.beamRange
        ? ordered(a, enemies).filter((t) => distance(a, t) <= s.beamRange)
        : (s.missiles ? ordered(a, candidates) : near).slice(0, s.limit || 3);
      if (!list.length) return;
      if (s.missiles) {
        a.launched = (a.launched || 0) + s.hits;
        aux.missile = true;
      }
      if (s.beamRange) a.beamTargets = (a.beamTargets || 0) + Math.min(s.hits, list.length);
      for (let i = 0; i < (s.hits || 1); i++) hit(q, a, list[i % list.length], s.volley, multiplier, aux);
    }
    const third = a.casts % 3 === 0;
    if (s.hit || (third && s.third)) {
      const marked = s.marked && a.marked === target;
      const ref = marked ? s.marked : third && s.third ? s.third : s.hit;
      if (s.marked) {
        a.marked = marked ? null : target;
        if (marked) a.amp += 0.08;
      }
      const num = s.volley ? 1 : s.hits || 1;
      for (let i = 0; i < num; i++)
        hit(q, a, target, ref, multiplier, {
          ...aux,
          recast: s.recast,
          killPower: s.killPower,
        });
    }
    if (s.edm && b.edm) {
      // Aim from the caster, not the primary victim. Give a tied primary
      // priority. Each ray has an independent penetration sequence.
      const aims = ordered(a, [target, ...candidates.filter((t) => t !== target)]).slice(0, s.beams);
      a.edmBeams = (a.edmBeams || 0) + aims.length;
      for (const [index, aim] of aims.entries()) {
        for (const [depth, t] of ray(a, aim, enemies).entries()) {
          const scale = (1 - b.edmLoss) ** depth;
          hit(q, a, t, s.edm, scale, { beam: index + 1, depth, scale });
        }
      }
    }
    if (s.extraVolley) for (let i = 0; i < 5; i++) hit(q, a, target, s.extraVolley);
    if (a.mounted) hit(q, a, target, s.mounted);
    if (s.feathers) {
      // Resolve eight discrete hits. The main body's knock-up extends beyond the feather radius.
      for (let i = 0; i < s.bursts; i++) hit(q, a, nearby[i % nearby.length], s.feathers);
      if (!b.clone)
        for (const t of near) if (distance(target, t) <= s.liftRadius) stun(t, time, s.liftSeconds);
    }
    if (s.chorus && (b.indie === 'rising' || b.indie === 'superstar')) {
      for (let i = 0; i < s.bursts; i++) hit(q, a, nearby[i % nearby.length], s.chorus);
      if (b.indie === 'superstar') for (const t of enemies) hit(q, a, t, s.highNote);
    }
    const split = a.mounted ? s.splitMounted : s.split;
    for (const [i, t] of nearby.entries()) {
      if (split) hit(q, a, t, split, (s.bursts || 1) / nearby.length);
      if (s.split2) hit(q, a, t, s.split2, 1 / nearby.length);
      if (s.area || (s.thirdArea && third)) {
        const ref =
          s.thirdArea && third ? s.thirdArea : s.lastHit && i === nearby.length - 1 ? s.lastHit : s.area;
        const loss = s.distanceFalloff ? distance(target, t) * s.distanceFalloff : i * (s.falloff || 0);
        if (s.poison) infect(a, t, time);
        hit(q, a, t, ref, (s.bursts || 1) * Math.max(0.25, 1 - loss) * multiplier, aux);
      }
      if (i && s.splash && (!s.limit || i <= s.limit)) hit(q, a, t, s.splash, multiplier, aux);
      if (i && !(s.area || s.splash || s.split)) continue;
      if (s.stun) stun(t, time, s.stun);
      if (s.shred) t.shred = Math.max(t.shred, time + s.shred);
      if (s.slow && !t.bonus.unstoppable && !(t.unstoppableUntil > time))
        t.slow = Math.max(t.slow, time + s.slow);
      if (s.weaken) t.weaken = Math.max(t.weaken, time + s.weaken);
    }
  }

  function basic(a, t, enemies, time, q, rng) {
    const s = a.skill || {};
    const options = { spell: false };
    a.attacks++;
    if (s.idol && a.attacks % 3 === 0) {
      for (const victim of ray(a, t, enemies)) hit(q, a, victim, 'p1', 1, { spell: false });
      heal(a, a, amount(a, 'h1'));
      a.slams = (a.slams || 0) + 1;
      gainMana(a, 10);
      return;
    }
    if (s.weapons) {
      a.weaponCount = Math.min(15, (s.startWeapons || 0) + Math.floor(a.attacks / 4));
      if (a.weaponCount === 15 && !a.armed) {
        a.armed = true;
        a.range = 12;
        a.adScale += 0.3;
      }
    }
    if (a.buffEnd > time) a.buffAttacks++;
    const special = s.every && a.attacks % s.every === 0;
    const boost = a.shots > 0;
    const ref = boost ? s.shot : s.slam && a.casts ? s.slam : special && s.replace ? s.replace : s.baseAttack;
    if (s.violin) {
      const finale = a.attacks > s.every * (s.finalSequence - 1);
      const base = ref ? amount(a, ref) : a.ad * rules.attackScale(a) * (0.95 + rng() * 0.1);
      const victims = finale ? ray(a, t, enemies) : [t];
      for (const [i, v] of victims.entries()) {
        if (i && base > 0) a.pierced = (a.pierced || 0) + 1;
        q.push({ actor: a, target: v, kind: 'armor', spell: false, amount: base * s.penetration ** i });
      }
      a.violins = (a.violins || 0) + 1;
      a.maxViolins = Math.max(a.maxViolins || 0, a.violins);
      a.violinShots = (a.violinShots || 0) + a.violins;
      for (let i = 0; i < a.violins; i++) hit(q, a, t, s.violin, 1, { charmUntil: time + s.violinCharm });
      if (special && !finale) a.violins = 0;
      if (a.attacks === s.every * (s.finalSequence - 1)) a.range = 12;
      return;
    }
    if (s.switchHit) hook(a, t, q);
    if (ref) {
      for (let i = 0; i < (boost ? s.pellets || 1 : 1); i++) hit(q, a, t, ref, 1, options);
    } else if (a.ad > 0) {
      const value = a.ad * rules.attackScale(a) * (0.95 + rng() * 0.1);
      q.push({ actor: a, target: t, amount: value, kind: 'armor', spell: false });
    }
    if (boost) {
      a.shots--;
      if (s.trueHealth)
        q.push({ actor: a, target: t, amount: t.maxHp * s.trueHealth, kind: 'pure', spell: false });
    }
    if (s.onHeal) heal(a, a, amount(a, s.onHeal));
    if (s.onHit) hit(q, a, t, s.onHit);
    if (a.dragon && ++a.dragonAttacks % s.dragonPeriod === 0) {
      a.breaths = (a.breaths || 0) + 1;
      for (const victim of enemies) if (distance(t, victim) <= 1) hit(q, a, victim, s.dragonHit);
    }
    if (s.stackShot) for (let i = 0; i < a.casts; i++) hit(q, a, t, s.stackShot);
    if (special && s.bonus) for (let i = 0; i < s.pellets; i++) hit(q, a, t, s.bonus);
    if (special && s.stackAS) a.speed += s.stackAS;
    if (a.large) hit(q, a, t, s.largeHit);
    if (s.weapons) hit(q, a, t, s.weapons, a.weaponCount);
    if (s.defenseHit) hit(q, a, t, s.defenseHit);
    if (a.buffEnd > time) hit(q, a, t, s.buffShot);
    if (a.linkUntil > time) q.push({ actor: a, target: t, amount: a.linkDamage, kind: 'mr', spell: true });
    if (s.poison) infect(a, t, time);
    const area = (boost && s.cleaveShot) || s.cleave || (a.casts && s.slamSplash);
    if (area)
      for (const other of enemies) {
        if (other === t) continue;
        const inside = s.snip ? distance(a, other) <= 2 && inCone(a, t, other) : distance(t, other) <= 1;
        if (inside) hit(q, a, other, area);
      }
    if (a.ad > 0) gainMana(a, 10);
  }

  function switchTarget(a, t) {
    const switched = a.target && a.target !== t && a.target.hp <= 0;
    a.target = t;
    return switched;
  }
  function receive(t, incoming, time, source, execute) {
    for (const l of t.layers) {
      const absorbed = Math.min(l.amount, incoming);
      incoming -= absorbed;
      l.amount -= absorbed;
      t.blocked += absorbed;
      if (l.item) t.gearBlocked += absorbed;
      t.shield -= absorbed;
      if (!incoming) break;
    }
    let effective = Math.min(t.hp, incoming);
    if (execute && effective < t.hp && t.hp - effective < execute * t.maxHp) {
      source.executions = (source.executions || 0) + 1;
      effective = t.hp;
    }
    t.hp -= effective;
    if (t.hp <= 0) t.lastAttacker = source;
    t.taken += effective;
    if ((source.bonus.hyperpop || source.bonus.freestyle) && effective > 0) {
      t.contributors ??= new Set();
      t.contributors.add(source);
    }
    t.impacts++;
    if (t.skill?.recover) t.lastHp.push({ at: time, value: effective });
    gainMana(t, Math.min(8, effective / 70));
    return effective;
  }

  function apply(event, teams, time, rng, queue) {
    if (event.paintFloor) {
      for (const key of event.cells) event.paintFloor.cells.add(key);
      return;
    }
    const { actor: a, target: t, amount: raw, kind, spell } = event;
    if (t.hp <= 0 || !(raw > 0) || (t.bonus.idol && time < rules.rock.guardSeconds)) return;
    const b = t.bonus;
    if (t.gear?.plate) items.resist(t, teams[a.team], time);
    const body = b.body && teams[t.team].some((f) => f.hp > 0 && f.bonus.guard) ? b.body : 0;
    const resistance =
      ((t[kind] || 0) + body) *
      ((kind === 'mr' && t.shred > time) ||
      (kind === 'armor' && t.sunder > time) ||
      items.nearby(t, kind, distance)
        ? 0.7
        : 1) *
      (1 - (event.pierce || 0));
    const crit =
      !event.itemDamage && (!spell || a.critSpell) && kind !== 'pure' && rng() < a.crit ? a.critPower : 1;
    const veil = t.skill?.veil;
    const protectedByVeil =
      veil && time < veil.seconds && teams[t.team].filter((f) => f !== t && f.hp > 0).length >= veil.allies;
    if (protectedByVeil && kind !== 'pure') t.veilHits = (t.veilHits || 0) + 1;
    if (event.charmUntil > time && !event.bounce) charm(a, t, event.charmUntil);
    if (a.skill?.critCharm && crit > 1) charm(a, t, time + a.skill.critCharm);
    const curve = b.durabilityCurve;
    const defense =
      t.durability +
      (t.gear?.heart || 0) * (t.hp > t.maxHp * 0.5 ? 3 : 1) +
      (protectedByVeil ? veil.guard : 0) +
      (t.rollUntil > time ? t.rollGuard : 0) +
      (t.slashUntil > time ? t.skill.slash.guard : 0) +
      (t.recovery ? t.skill.chargeGuard || 0 : 0) +
      (t.drainState ? t.skill.drainGuard : 0) +
      (curve ? (curve[0] + t.missing * (curve[1] - curve[0])) / 100 : 0);
    const multiplier =
      (!spell && !event.itemDamage ? 1 - (t.gear?.basicGuard || 0) : 1) *
      (event.itemDamage
        ? 1
        : Math.max(
            0.1,
            a.amp +
              (a.gear?.sniper&&distance(a,t)>=4?a.gear.sniper:0) +
              (t.tank ? a.gear?.tankAmp || 0 : 0) +
              (a.flailEnd > time ? a.flailStacks * a.gear.flail : 0) -
              (a.weaken > time ? 0.1 : 0),
          )) *
      (isCharmed(a, time) ? 1 - rules.classic.penalty : 1) *
      (spell ? 1 - (b.spellGuard || 0) : 1) *
      (inPaint(t) ? 1 + t.floorPaint.vulnerability : 1);
    if (event.paintMark && !event.bounce && !t.painted) {
      t.painted = true;
      a.paintedTargets = (a.paintedTargets || 0) + 1;
    }
    if (event.ignite && !event.bounce) a.igniteHits = (a.igniteHits || 0) + 1;
    // Bounces reuse the unscaled event, so each hit receives this factor once.
    if (t.rollUntil > time && kind !== 'pure') t.guardedHits = (t.guardedHits || 0) + 1;
    const marks = event.itemDamage ? 0 : a.marks?.get(t) || 0;
    const outgoing = raw * (a.bonus.clone?.damage ?? 1) * (marks ? 1 + marks * a.skill.mark : 1);
    if (event.nail && !event.bounce) {
      a.marks ??= new Map();
      a.marks.set(t, marks + 1);
      a.mostMarks = Math.max(a.mostMarks || 0, marks + 1);
      a.nailHits = (a.nailHits || 0) + 1;
    }
    const mitigated =
      kind === 'pure'
        ? outgoing
        : outgoing * crit * multiplier * Math.max(0.1, 1 - defense) * reduction(resistance);
    let incoming = Math.max(0, mitigated - (t.skill?.flatReduction ? t.skill.effects.b1 : 0));
    if (a.shadow && kind === 'armor') {
      const mr = (t.mr + body) * (t.shred > time || items.nearby(t, 'mr', distance) ? 0.7 : 1);
      incoming += outgoing * crit * multiplier * Math.max(0.1, 1 - defense) * a.skill.shadow * reduction(mr);
    }
    if (!spell && !event.itemDamage && !event.bounce && t.gear?.bramble)
      items.bramble(t, teams[a.team], time, queue, distance);
    if (kind !== 'pure' && !event.itemDamage) incoming += mitigated * (a.bonus.trueDamage || 0);
    t.armor -= event.stripArmor || 0;
    t.mr -= event.stripMR || 0;
    // Split after resistance, before shields. A transfer is not another attack:
    // do not reapply resistance, lifesteal, on-hit procs or a second transfer.
    const before = t.hp;
    const blockedBefore = t.blocked,
      linkBlockedBefore = t.soulmate?.blocked;
    let redirected = 0;
    if (t.soulmate?.hp > 0) {
      const split = incoming * 0.7;
      incoming -= split;
      redirected = receive(t.soulmate, split, time, a);
      t.redirected = (t.redirected || 0) + redirected;
    }
    const threshold = !event.itemDamage&&a.gear?.collector ? Math.max(a.gear.collector,event.execute||0) : event.execute;
    const effective = receive(t, incoming, time, a, threshold) + redirected;
    if (a.gear) items.onHit(event, crit, effective, time, teams[a.team], heal, gainMana);
    if (t.gear) items.defend(t, before, time, shield, grow, gainMana, heal);
    if (redirected && t.soulmate.gear)
      items.defend(t.soulmate, t.soulmate.hp + redirected, time, shield, grow, gainMana, heal);
    if (!event.bounce) {
      if (event.beam) {
        a.edmHits = (a.edmHits || 0) + 1;
        if (event.depth) a.edmPierced = (a.edmPierced || 0) + 1;
        a.beamDamage += effective;
      }
      if (event.shard) {
        a.shardHits = (a.shardHits || 0) + 1;
        a.shardDamage = (a.shardDamage || 0) + effective;
      }
      if (event.missile) a.missileHits = (a.missileHits || 0) + 1;
      if (event.punch) a.punches = (a.punches || 0) + 1;
      if (event.punchSplash) a.splashHits = (a.splashHits || 0) + 1;
    }
    if (event.rows) {
      const row = event.rows.get(t);
      if (row) {
        row.hits = (row.hits || 0) + 1;
        row.damage = (row.damage || 0) + (effective - redirected);
        row.absorbed = (row.absorbed || 0) + (t.blocked - blockedBefore);
        if (event.beam && !event.bounce)
          (row.beams ??= []).push({
            beam: event.beam,
            depth: event.depth,
            scale: event.scale,
            damage: effective - redirected,
          });
        if (event.shard && !event.bounce) {
          const sources = (row.shards ??= {});
          sources[event.shard] = (sources[event.shard] || 0) + 1;
        }
        if (event.missile && !event.bounce) row.missiles = (row.missiles || 0) + 1;
        if (event.punch && !event.bounce) row.punches = (row.punches || 0) + 1;
        if (event.punchSplash && !event.bounce) row.splash = true;
        if (event.ignite) row.ignited = true;
        if (isCharmed(t, time)) row.charmed = true;
      }
      const linked = event.rows.get(t.soulmate);
      if (linked && (redirected || t.soulmate.blocked > linkBlockedBefore)) {
        linked.transferred = (linked.transferred || 0) + redirected;
        linked.absorbed = (linked.absorbed || 0) + (t.soulmate.blocked - linkBlockedBefore);
      }
    }
    if (t.finishers) watchHealth(t, before, teams[t.team], queue);
    if (redirected && t.soulmate.finishers)
      watchHealth(t.soulmate, t.soulmate.hp + redirected, teams[t.team], queue);
    if (event.teamPulse) {
      if(t.hp<=0)t.lastAttacker=null;
    } else if (event.itemDamage) {
      a.gearDamage += effective;
      if (event.burn && effective > 0) a.burnTicks = (a.burnTicks || 0) + 1;
    } else rules.onDamage(a, t, effective, spell, event.burn, teams[a.team], time, heal);
    a.dealt += effective;
    if (spell) a.spellDamage += effective;
    a.impacts++;
    const leech =
      a.leech +
      (a.gear?.drain || 0) * (a.hp < a.maxHp * 0.5 ? 2 : 1) +
      ((a.bonus.vamp || 0) * (1 + a.missing)) / 100 +
      (event.leech || 0);
    if (!event.itemDamage && leech > 0) {
      const restored = heal(a, a, effective * leech) || 0;
      // Credit only the actual portion from Vi's ability after wounds,
      // overheal and other simultaneous sources of omnivamp.
      if ((event.punch || event.punchSplash) && event.leech && !event.bounce)
        a.viHealing += (restored * event.leech) / leech;
      const caster = event.rows?.get(a);
      if (caster && restored && !event.bounce) caster.heal += restored;
    }
    if (t.hp <= 0 && t.skill?.revive && !t.revived) {
      t.revived = true;
      t.lastAttacker = null;
      t.hp = t.maxHp;
      t.speed += 1;
    }
    // Do not credit the first life of a reviving unit. Redirected lethal damage
    // can defeat the partner independently of the original target.
    if (t.hp <= 0) {
      if (event.killPower && !event.bounce) {
        a.ap += event.killPower;
        a.flowerKills = (a.flowerKills || 0) + 1;
      }
      charmDeath(t, time);
      if(a.gear?.cannon)a.range++;
      if(!event.teamPulse)rules.onKill(a, teams[a.team], grow, t);
      spread(t, teams[t.team], time, queue);
    }
    if (redirected > 0 && t.soulmate.hp <= 0) {
      charmDeath(t.soulmate, time);
      if(!event.teamPulse)rules.onKill(a, teams[a.team], grow, t.soulmate);
      spread(t.soulmate, teams[t.team], time, queue);
    }
    if (event.itemDamage) return;
    if (!event.recast && !a.bonus.trick) return;
    const enemies = teams[t.team].filter((e) => e !== t && e.hp > 0);
    if (event.recast && t.hp <= 0 && enemies.length) {
      queue.push({ ...event, target: ordered(t, enemies)[0], amount: raw * event.recast });
    }
    if (a.bonus.trick && !event.bounce && !event.periodic) {
      ordered(t, enemies)
        .slice(0, a.bonus.bounces)
        .forEach((other, i) => {
          queue.push({ ...event, target: other, amount: raw * a.bonus.trick ** (i + 1), bounce: true });
        });
    }
  }

  // These inputs stay constant across all seeds. Ascension is a combat effect,
  // so never overwrite the star rank saved in the original comparison board.
  // Data Dragon 16.24.1, set 19. Only deterministic combat effects.
  // Rows 1–2 count as the front. Summons are not deployed champions.
  const augments = Object.freeze({
    DA_ArcaneViktory: ['아케인 빅토르이!','8초와 18초에 적 전체 1.5초 기절 · 면역 적용'],
    DA_BaronsLair: ['남작의 소굴','8초 후 매초 공격력·주문력 +4%'],
    DA_CryMeARiver: ['실컷 울어봐라','마나 재생 +1, 12초부터 +3'],
    DA_CyberneticImplants_Gold: ['사이버네틱 이식술','장비 보유 시 체력 +100, 공격력 +15%'],
    DA_CyberneticUplink_Gold: ['사이버네틱 통신','장비 보유 시 체력 +100, 마나 재생 +2'],
    DA_DoubleTrouble: ['문제가 두 배','동일 챔피언이 정확히 2명이면 공격력·주문력 +30%, 양 저항력 +30'],
    DA_FindYourCenter: ['중심 잡기','1열 4칸에 피해 증폭 +15%, 최대 체력 +25%'],
    DA_FocusedFire: ['화력 집중','공격력 +10%, 5초마다 추가 +4%'],
    DA_GiantAndMighty: ['거대하고 강력한','체력 +225, 최대 체력 +10% · 크기 제외'],
    DA_GildedSteel: ['도금 강철','5코스트가 있으면 1~4코스트 내구력 +8%'],
    DA_GlassCannon_Silver: ['유리 대포','4열은 체력 80%로 시작, 피해 증폭 +16%'],
    DA_GlassCannon_Gold: ['유리 대포 II','4열은 체력 80%로 시작, 피해 증폭 +25%'],
    DA_GroupHugI: ['단체 포옹','시작 시 인접한 다른 아군 1명당 양 저항력 +7'],
    DA_GroupHugII: ['단체 포옹 II','시작 시 인접한 다른 아군 1명당 양 저항력 +10'],
    DA_HoldTheLine: ['진형 유지','전방 1명당 후방 3~4열 공격력·주문력 +11%'],
    DA_ItsMeBaby: ['이 몸 등장','각 팀 시점 오른쪽 아래 한 칸에 피해 증폭·공속 +15%'],
    DA_SoloPlate: ['고독한 방패','가로 열에 혼자인 가고일 돌갑옷 보유자 최대 체력 +17%'],
    DA_DangerousDuet: ['기묘한 이중주','서로에게만 인접한 한 쌍에 내구력 +3%, 피해 증폭 +5%'],
    DA_DangerousDuetII: ['기묘한 이중주 II','서로에게만 인접한 한 쌍에 내구력 +5%, 피해 증폭 +8%'],
    DA_DangerousDuetIII: ['기묘한 이중주 III','서로에게만 인접한 한 쌍에 내구력 +8%, 피해 증폭 +14%'],
    DA_BoxingLessons: ['권투 교습','전방 1명당 아군 체력 +30'],
    DA_TwinGuardians: ['쌍둥이 수호자','전방이 정확히 2명이면 두 명의 체력 +100, 양 저항력 +35'],
    DA_SweetTreats: ['달콤한 간식','각자 장착한 아이템당 체력 +16 · 모루 보상 제외'],
    DA_TonsOfStatsI: ['엄청나게 이로운 효과!','아군 체력 +44, 공격력·주문력·공속 +4%, 방어력·마저·마나 +4'],
    DA_TonsOfStatsII: ['엄청나게! 이로운! 효과!','아군 체력 +88, 공격력·주문력·공속 +8%, 방어력·마저·마나 +8'],
    DA_PartialAscension: ['불완전한 초월','12초 후 피해 증폭 +20%'],
    DA_TheDrop: ['절정','12초에 아군 최대 체력 12% 회복, 적 최대 체력 8% 고정 피해'],
    DA_HealingOrbsI: ['회복의 구','적 탈락 시 가장 가까운 생존 아군 한 명이 체력 250 회복'],
    DA_HealingOrbsII: ['회복의 구 II','적 탈락 시 가장 가까운 생존 아군 한 명이 체력 575 회복'],
    DA_CritQuintessence: ['치명타 룬+','치명타 확률 +1% · 골드 지급 제외'],
    DA_Ascension: ['초월','12초 후 피해 증폭 +35%'],
    DA_ThatsThatEspresso: ['에스프레소','공격 속도 +10%, 12초부터 +30% · 곡궁 지급 제외'],
  });
  const augmentKeys=['augment1','augment2','augment3'];
  const duets = {DA_DangerousDuet:[3,5],DA_DangerousDuetII:[5,8],DA_DangerousDuetIII:[8,14]};
  function augmentTargets(board, team, id) {
    const pos=board.map(s=>position(team,s.row,s.column));
    const adjacent=pos.map(p=>pos.filter(q=>distance(p,q)===1));
    return board.map((slot,i)=>{
      const row=slot.row, col=slot.column;
      if (id==='DA_TwinGuardians') return row<=2 && board.filter(s=>s.row<=2).length===2;
      if (id==='DA_BoxingLessons') return board.some(s=>s.row<=2);
      if (id==='DA_HoldTheLine') return row>2 && board.some(s=>s.row<=2);
      if (id==='DA_ItsMeBaby') return row===4 && col===(team?1:7);
      if (id==='DA_FindYourCenter') return row===1 && col===4;
      if (id==='DA_GildedSteel') return slot.unit.cost>=1 && slot.unit.cost<=4 && board.some(s=>s.unit.cost===5);
      if (id==='DA_DoubleTrouble') return board.filter(s=>s.unit.id===slot.unit.id).length===2;
      if (id==='DA_SoloPlate') return board.filter(s=>s.row===row).length===1 &&
        slot.equipment?.some(t=>t.id==='DA_GargoyleStoneplate');
      if (id.startsWith('DA_GlassCannon_')) return row===4;
      if (id.startsWith('DA_Cybernetic') || id==='DA_SweetTreats') return Boolean(slot.equipment?.length);
      if (id.startsWith('DA_GroupHug')) return adjacent[i].length;
      if (duets[id]) return adjacent[i].length===1 && adjacent[pos.indexOf(adjacent[i][0])].length===1;
      return true;
    });
  }
  function applyAugments(board, profile, settings, team) {
    const ids=augmentKeys.map(k=>settings?.[k]).filter(Boolean);
    if (!ids.length) return;
    if (new Set(ids).size!==ids.length || ids.some(id=>!Object.hasOwn(augments,id)))
      throw new Error('서로 다른 지원 증강만 선택해 주세요.');
    const front=board.filter(s=>s.row<=2).length;
    const targets=Object.fromEntries(ids.map(id=>[id,augmentTargets(board,team,id)]));
    profile.choices={...profile.choices};
    ids.forEach((id,i)=>profile.choices[augmentKeys[i]]=id);
    for (const [index,slot] of board.entries()) {
      const bonus={...profile.bonuses[index]};
      const add=(key,n)=>{bonus[key]=(bonus[key]||0)+n;};
      for(const id of ids) {
        const effect=targets[id][index];
        if(!effect)continue;
        if(id==='DA_ArcaneViktory')bonus.arcaneVictory=true;
        if(id==='DA_BaronsLair')bonus.baronRamp=true;
        if(id==='DA_CryMeARiver'){add('manaRegen',1);bonus.river=true;}
        if(id==='DA_CyberneticImplants_Gold'){add('health',100);add('attackDamage',15);}
        if(id==='DA_CyberneticUplink_Gold'){add('health',100);add('manaRegen',2);}
        if(id==='DA_DoubleTrouble')for(const stat of ['attackDamage','abilityPower','armor','magicResist'])add(stat,30);
        if(id==='DA_FindYourCenter'){add('damageAmp',15);add('percentHp',25);}
        if(id==='DA_FocusedFire'){add('attackDamage',10);bonus.focusRamp=true;}
        if(id==='DA_GiantAndMighty'){add('health',225);add('percentHp',10);}
        if(id==='DA_GildedSteel')add('durability',8);
        if(id.startsWith('DA_GlassCannon_')){bonus.glass=true;add('damageAmp',id.endsWith('Gold')?25:16);}
        if(id.startsWith('DA_GroupHug')){
          const n=effect*(id==='DA_GroupHugI'?7:10);
          add('armor',n);add('magicResist',n);
        }
        if(id==='DA_HoldTheLine'){add('attackDamage',11*front);add('abilityPower',11*front);}
        if(id==='DA_ItsMeBaby'){add('damageAmp',15);add('attackSpeed',15);}
        if(id==='DA_SoloPlate')add('percentHp',17);
        if(duets[id]){add('durability',duets[id][0]);add('damageAmp',duets[id][1]);}
        if(id==='DA_BoxingLessons')add('health',front*30);
        if(id==='DA_TwinGuardians' && front===2 && slot.row<=2) {
          add('health',100); add('armor',35); add('magicResist',35);
        }
        if(id==='DA_SweetTreats')add('health',16*(slot.equipment?.length||0));
        if(id==='DA_TonsOfStatsI'||id==='DA_TonsOfStatsII'){
          const n=id==='DA_TonsOfStatsI'?4:8;
          add('health',11*n);
          for(const key of ['attackDamage','abilityPower','attackSpeed','armor','magicResist','mana'])add(key,n);
        }
        if(id==='DA_Ascension')add('augmentAscend',.35);
        if(id==='DA_PartialAscension')add('augmentAscend',.20);
        if(id==='DA_TheDrop')bonus.drop=true;
        if(id==='DA_HealingOrbsI')add('orb',250);
        if(id==='DA_HealingOrbsII')add('orb',575);
        if(id==='DA_CritQuintessence')add('critChance',1);
        if(id==='DA_ThatsThatEspresso'){add('attackSpeed',10);bonus.espresso=true;}
      }
      profile.bonuses[index]=bonus;
    }
  }

  function prepare(slots, profiles, spells, revision) {
    return slots.map((team, i) =>
      team.map((original, j) => {
        const bonus = profiles[i].bonuses[j] || {};
        const slot = bonus.ascend ? { ...original, stars: 4 } : original;
        const skill = spells
          ? bonus.idol?.skill ||
            rules.battleSkill(abilityFor(slot.unit, slot.stars, revision), bonus, profiles[i].choices)
          : null;
        return { slot, bonus, skill, equipment: items.plan(slot, revision === rules.revision) };
      }),
    );
  }

  // Record just the first seed. Keep references to live actors only on pending
  // events, never in the report or in a saved comparison baseline.
  function observeCast(trace, a, time, queue) {
    const rows = new Map();
    const frame = { time, actor: trace.actors.indexOf(a), units: [] };
    trace.actors.forEach((unit, index) => {
      if (unit.hp <= 0) return;
      const row = { index, x: unit.x, y: unit.y };
      frame.units.push(row);
      rows.set(unit, row);
      if (unit.team === a.team) {
        row.heal = unit.received || 0;
        row.shield = unit.shield;
      }
    });
    const first = queue.length;
    return () => {
      if (a.skill.sweep) frame.sweep = { path: a.sweepPath, shadow: !!a.shadow };
      if (a.skill.fragments) frame.fragmentMode = a.skill.fragmentMode;
      if (a.skill.blast) frame.blast = { origin: a.blinkCell, range: a.skill.moveRange };
      if (a.skill.snip)
        frame.snip = {
          row: a.focus.y,
          range: a.skill.moveRange,
          dashes: a.targetDashes || 0,
          refund: a.mana,
        };
      for (const [unit, row] of rows) {
        if (unit.team !== a.team) continue;
        row.heal = Math.max(0, (unit.received || 0) - row.heal);
        row.shield = Math.max(0, unit.shield - row.shield);
      }
      if (positionKey(a) !== positionKey(rows.get(a))) frame.landing = positionKey(a);
      for (let i = first; i < queue.length; i++) {
        const event = queue[i];
        if (event.paintFloor) frame.paint = [...event.cells];
        else if (event.actor === a) {
          event.rows = rows;
          if (event.emitted !== undefined && rows.has(event.target))
            rows.get(event.target).emitted = event.emitted;
          if (event.blastTier && rows.has(event.target)) rows.get(event.target).blastTier = event.blastTier;
        }
      }
      trace.frames.push(frame);
    };
  }

  function runTrial(prepared, seed, frames, inspect = false) {
    const rng = random(seed);
    const teams = prepared.map((team, i) =>
      team.map(({ slot, skill, bonus, equipment }) => startUnit(slot, i, rng, skill, bonus, equipment)),
    );
    const trace = frames && { frames, actors: teams.flat() };
    // Store per-tick positions only for the one trial explicitly opened for review.
    const timeline=inspect==='replay'?[]:null;
    function record(t){
      if(!timeline)return;
      timeline.push({t,units:trace.actors.flatMap((a,index)=>a.hp>0?[{
        index,x:a.x,y:a.y,hp:Math.round(a.hp),max:Math.round(a.maxHp),shield:Math.round(a.shield),
        mana:Math.round(a.mana),casts:a.casts
      }]:[])});
    }
    teams.forEach((team, i) => {
      rules.setup(team, teams[1 - i], distance);
      items.setup(team, teams[1 - i], distance);
      const painter = team.find((a) => a.skill?.skate);
      if (painter) {
        const paint = { cells: new Set(), vulnerability: painter.skill.vulnerability };
        for (const enemy of teams[1 - i]) enemy.floorPaint = paint;
      }
      const finishers = team.filter((a) => a.skill?.execute);
      if (finishers.length) for (const enemy of teams[1 - i]) enemy.finishers = finishers;
    });
    for (const team of teams)
      for (const a of team) {
        const b = a.bonus;
        checkGrowth(a);
        if(b.glass)a.hp=.8*a.maxHp;
        shield(a, b.shield, Infinity);
        if (a.gear?.crown) shield(a, a.maxHp * a.gear.crown, 8, a, true);
        if (b.alone && !team.some((f) => a !== f && distance(a, f) === 1)) {
          a.armor += b.alone;
          a.mr += b.alone;
        }
      }
    let time = 0,
      untargetableEnd = 0;
    const carriers = teams.flat().filter((a) => a.gear?.spark || a.gear?.aura);
    const audiences = teams.filter((team) => team[0].audience);
    record(0);
    const infiltrators = teams.flat().filter((a) => a.skill?.veil);
    if (infiltrators.length) {
      const occupied = new Set(teams.flat().map(positionKey));
      // Both sides choose their initial targets before anyone moves.
      const openings = infiltrators.map((a) => {
        const opposition = teams[1 - a.team],
          visible = opposition.filter((t) => !t.bonus.mist);
        return [a, nearest(a, visible.length ? visible : opposition, rng)[0]];
      });
      for (const [a, target] of openings) {
        blinkPast(a, target, occupied);
        a.untargetableUntil = a.skill.veil.seconds;
        untargetableEnd = Math.max(untargetableEnd, a.untargetableUntil);
      }
    }
    const teamEffects=teams.map(side=>({drop:side.some(a=>a.bonus.drop),orb:side.find(a=>a.bonus.orb)?.bonus.orb}));
    const arcane=teams.map(side=>side.some(a=>a.bonus.arcaneVictory));
    for (; time < MAX_TIME; time += STEP) {
      const alive = teams.map((team) => team.filter((a) => a.hp > 0));
      if (alive.some((t) => !t.length)) break;
      const actors = time % (2 * STEP) ? [...alive[1], ...alive[0]] : alive.flat();
      const occupied = new Set(actors.map(positionKey));
      const queue = [];
      if(time===12)teamEffects.forEach((fx,i)=>{
        if(!fx.drop)return;
        for(const ally of alive[i])heal(ally,ally,ally.maxHp*.12);
        // Neutral source: do not award an arbitrary champion a kill, damage or on-hit proc.
        const source={team:i,bonus:{},impacts:0,dealt:0};
        for(const target of alive[1-i])queue.push({actor:source,target,amount:target.maxHp*.08,
          kind:'pure',itemDamage:true,teamPulse:true,spell:false});
      });
      for (const a of actors) {
        if (a.gear?.plate || a.gear?.shroud) items.resist(a, alive[1 - a.team], time);
        if(time===12){
          if(a.bonus.augmentAscend)a.amp+=a.bonus.augmentAscend;
          if(a.bonus.espresso)a.speed+=.20;
          if(a.bonus.river)a.manaRegen+=2;
        }
        if(a.bonus.focusRamp && time>0 && time%5===0)a.adScale+=.04;
        if(a.bonus.baronRamp && time>8 && Number.isInteger(time)){a.adScale+=.04;a.ap+=.04;}
        if((time===8 || time===18) && arcane[1-a.team])stun(a,time,1.5);
        a.missing = 1 - a.hp / a.maxHp;
        pulse(a, alive[a.team], alive[1 - a.team], time, queue);
      }
      if (time > 0 && time % 2 === 0)
        for (const a of actors)
          if (a.hp > 0 && a.gear?.sun) items.sunfire(a, alive[1 - a.team], time, distance);
      for (const a of actors) {
        if (a.hp <= 0) continue;
        const s = a.skill,
          b = a.bonus;
        gainMana(a, a.manaRegen * STEP);
        if(a.manazaneEnd>=time)gainMana(a,a.gear.manazane*STEP,true);
        const unstoppable = b.unstoppable || a.unstoppableUntil > time;
        if ((a.stun > time && !unstoppable && !s?.song) || a.nextAction > time) continue;
        const enemies = alive[1 - a.team].filter((t) => t.hp > 0 && !(t.hiddenUntil > time));
        if (!enemies.length) continue;
        const casting =
          s &&
          !a.recovery &&
          !a.drainState &&
          (s.timer ? time >= a.timer : a.maxMana >= 10 && a.mana >= a.maxMana && !a.shots);
        // During a slash or veil, targeted spells and area damage still connect.
        // Already queued attacks have acquired their target before the dash.
        const eligible =
          casting || time >= untargetableEnd
            ? enemies
            : enemies.filter((t) => !(t.slashUntil > time || t.untargetableUntil > time));
        if (!eligible.length) continue;
        const visible = eligible.filter((t) => !t.bonus.mist || time >= 12);
        const candidates = visible.length ? visible : eligible;
        let [target, gap] = nearest(a, candidates, rng);
        // Keep an equally close, still targetable opponent between attacks.
        if ((!casting || s?.snip) && a.focus && candidates.includes(a.focus) && distance(a, a.focus) === gap) target = a.focus;
        if (s?.snip && s.moveRange) {
          if (a.focus !== target) {
            const previous = positionKey(a);
            gap = dashOnAcquire(a, target, occupied);
            if (positionKey(a) !== previous) a.moveAfter = time + 0.5;
          }
        }
        a.focus = target;
        if (gap > (casting && s.reach ? s.reach : a.range) && !(s?.finish && a.buffEnd > time) && !s?.song) {
          if (a.moveAfter > time) continue;
          const reach=casting && s.reach ? s.reach : a.range;
          let next=stepToward(a,target,reach,occupied);
          // A surrounded target may have no reachable attack hex at all.
          // Try another legal target before spending a full movement tick idle.
          if(!next&&!casting&&candidates.length>1){
            for(const other of ordered(a,candidates)){
              if(other===target)continue;
              next=stepToward(a,other,reach,occupied);
              if(next){a.focus=other;break;}
            }
          }
          if (next) {
            occupied.delete(positionKey(a));
            Object.assign(a, next);
            occupied.add(positionKey(a));
          }
          a.moveAfter = time + 0.5;
          continue;
        }
        const extraSpeed = bonusSpeed(a, time);
        if (s?.speedToAD) {
          // Temporary attack speed must not accumulate as permanent AD.
          const next = Math.max(0, extraSpeed) * s.speedToAD;
          a.adScale += next - (a.speedAD || 0);
          a.speedAD = next;
        }
        const speed = 1 + (s?.speedToAD ? Math.min(0, extraSpeed) : extraSpeed);
        const cooldown = 1 / Math.max(0.1, a.as * speed * (a.slow > time && !unstoppable ? 0.8 : 1));
        if (casting) {
          if (a.auras && !s.timer) items.spark(a, a.mana, queue, distance);
          const finish = trace && observeCast(trace, a, time, queue);
          cast(a, target, alive[a.team], enemies, time, queue, occupied, candidates);
          if(a.gear?.manazane && !a.manazaneEnd)a.manazaneEnd=time+5;
          finish?.();
          if (s.slash) untargetableEnd = Math.max(untargetableEnd, a.slashUntil);
          a.nextAction = time + (s.landing ? s.seconds : (s.slash?.seconds ?? 0.5));
        } else if (!s?.song) {
          if (target.skill?.tumble) tumble(target, a, alive[a.team], time, occupied);
          const start = queue.length;
          basic(a, target, enemies, time, queue, rng);
          if(a.gear?.hydra||a.gear?.hatchet){
            const splash=a.gear.hydra?a.maxHp*a.gear.hydra+a.ad*rules.attackScale(a)*.04:0;
            for(const other of enemies){
              if(other!==target&&(!splash||distance(other,target)>1))continue;
              const amount=splash+(other===target?a.maxHp*(a.gear.hatchet||0):0);
              queue.push({actor:a,target:other,amount,kind:'armor',spell:false,itemDamage:true});
            }
          }
          if (a.gear) {
            items.onAttack(a, grow, gainMana);
            if (a.gear.nashor)
              for (let i = start; i < queue.length; i++) {
                if (queue[i].spell || queue[i].target !== target) continue;
                queue[i].primary = true;
                break;
              }
          }
          a.nextAction = Math.max(time + STEP, Math.max(time - STEP, a.nextAction) + cooldown);
        }
      }
      for (const event of queue) apply(event, teams, time, rng, queue);
      for(const fallen of actors)if(fallen.hp<=0){
        const side=1-fallen.team,amount=teamEffects[side].orb;
        if(!amount||fallen.expired)continue;
        const recipient=ordered(fallen,alive[side].filter(a=>a.hp>0))[0];
        if(recipient)heal(recipient,recipient,amount);
      }
      for (const a of carriers) if (a.hp > 0) items.countAura(a, alive[1 - a.team], STEP, distance);
      for (const team of audiences) advanceClassic(team, time, trace);
      record(time+STEP);
      // Observe after simultaneous hits, automatic recasts and any revival.
      if (inspect)
        for (const a of actors) {
          if (a.casts > 0) a.firstCast ??= time;
          if (a.hp <= 0) a.defeatedAt = time;
        }
    }
    const live = teams.map((team) => team.some((a) => a.hp > 0));
    const hp = teams.map(
      (team) => team.reduce((sum, a) => sum + a.hp, 0) / team.reduce((sum, a) => sum + a.maxHp, 0),
    );
    const result = live[0] === live[1] ? 2 : live[0] ? 0 : 1;
    return { result, time, hp, teams, timeline };
  }

  // Give equivalent boards the same turn order regardless of drag/drop history.
  // The simulator itself preserves input indices for the per-actor results.
  function boardOrder(a, b) {
    return a.row - b.row || a.column - b.column;
  }
  function describeBoard(slots, bonuses) {
    return slots
      .map((s, i) => ({
        contract: !!bonuses[i]?.contracted,
        row: s.row,
        column: s.column,
        id: s.unit.id,
        stars: s.stars,
        items: (s.equipment || []).map((item) => item.id).sort(),
      }))
      .sort(boardOrder);
  }
  function changedTiles(before, after) {
    const index = (slots) => new Map(slots.map((slot) => [slot.row * 10 + slot.column, slot]));
    const left = index(before),
      right = index(after);
    const changes = [];
    for (const coordinate of [...new Set([...left.keys(), ...right.keys()])].sort((a, b) => a - b)) {
      const from = left.get(coordinate),
        to = right.get(coordinate);
      if (JSON.stringify(from) !== JSON.stringify(to)) changes.push({ from, to });
    }
    return changes;
  }
  // Sum duplicate champions by ability for comparisons. Per-slot activation
  // frequencies remain separate in the results, including zero-event trials.
  function counterChanges(base, current) {
    function totals(result) {
      const groups = new Map();
      for (const a of result.average[0])
        for (const c of a.counters || []) {
          const key = a.id + '/' + c.key;
          if (!groups.has(key)) groups.set(key, { name: a.name, label: c.label, total: 0 });
          groups.get(key).total += c.total;
        }
      return groups;
    }
    const prev = totals(base),
      next = totals(current),
      changes = [];
    for (const [k, a] of prev) {
      const b = next.get(k);
      if (!b || b.total === a.total) continue;
      changes.push({
        name: a.name,
        label: a.label,
        from: a.total / base.trials,
        to: b.total / current.trials,
      });
    }
    return changes;
  }
  // Store trial outcomes in seed order. A changed enemy, ruleset or simulation
  // switch would confound the comparison, so report the mismatch instead.
  function difference(base, current) {
    const issues = [];
    if (
      base.context !== current.context ||
      base.revision !== current.revision ||
      base.trials !== current.trials ||
      JSON.stringify(base.seedSet) !== JSON.stringify(current.seedSet)
    )
      issues.push('패치 또는 실험 조건');
    if (base.spells !== current.spells) issues.push('스킬 설정');
    if (base.traitsEnabled !== current.traitsEnabled) issues.push('특성 설정');
    if (changedTiles(base.lineups[1], current.lineups[1]).length) issues.push('상대 배치·성급·장비');
    if (JSON.stringify(base.choices[1]) !== JSON.stringify(current.choices[1]))
      issues.push(
        rules.spellSettings.some((k) => base.choices[1][k] !== current.choices[1][k])
          ? '상대 스킬 실험 설정'
          : '상대 특성 설정',
      );
    if (issues.length) return { issues };
    const previous = base.choices[0],
      next = current.choices[0];
    const settings = [...new Set([...Object.keys(previous), ...Object.keys(next)])]
      .filter((k) => previous[k] !== next[k])
      .map((k) => ({ key: k, from: previous[k], to: next[k] }));
    const changes = changedTiles(base.lineups[0], current.lineups[0]);
    let gained = 0,
      lost = 0;
    current.outcomes.forEach((winner, i) => {
      if (winner === 0 && base.outcomes[i] !== 0) gained++;
      if (winner !== 0 && base.outcomes[i] === 0) lost++;
    });
    const metrics = (result) => {
      const idol = result.average[0].find((a) => a.id === rules.idolId);
      // Weight the denominator by actual casts, including duplicate casters.
      const hitsPerCast = (key) => {
        let hits = 0,
          casts = 0;
        for (const actor of result.average[0]) {
          const field = actor.counters.find((c) => c.key === key);
          if (!field) continue;
          hits += field.total;
          casts += actor.casts * result.trials;
        }
        return casts ? hits / Math.round(casts) : 0;
      };
      const total = (key) => result.average[0].reduce((sum, a) => sum + a[key], 0);
      return {
        wins: result.totals[0],
        hp: result.hp[0] * 100,
        enemyHp: result.hp[1] * 100,
        dealt: total('dealt'),
        healed: total('healed'),
        gearMana: total('gearMana'),
        gearBlocked: total('gearBlocked'),
        gearDamage: total('gearDamage'),
        beamDamage: total('beamDamage'),
        viHealing: total('viHealing'),
        giftHealing: total('giftHealing'),
        shardDamage: total('shardDamage'),
        sweepCoverage: hitsPerCast('sweepHits'),
        blastCoverage: hitsPerCast('blastHits'),
        snipCoverage: hitsPerCast('snipped'),
        sparkTime: total('sparkTime'),
        shroudTime: total('shroudTime'),
        gunHeal: total('gunHeal'),
        blocked: total('blocked'),
        seconds: result.time,
        hype: result.progress?.[0]?.hype?.avg.gain || 0,
        score: result.progress?.[0]?.score?.avg.gain || 0,
        idolHp: idol?.maxHp || 0,
        idolDamage: idol?.dealt || 0,
        idolHeal: idol?.healed || 0,
        mix: result.progress?.[0]?.mix?.avg.gain || 0,
        charmAmp: result.progress?.[0]?.classic?.avg.gain || 0,
        charmSeconds: result.progress?.[0]?.classic?.avg.seconds || 0,
        roses: result.progress?.[0]?.classic?.avg.healing || 0,
        bling: result.progress?.[0]?.bling?.avg.gain || 0,
        playerHp: result.progress?.[0]?.bling?.avg.playerHp || 0,
        xp: result.progress?.[0]?.bling?.avg.xp || 0,
      };
    };
    const before = metrics(base),
      after = metrics(current);
    const delta = Object.fromEntries(Object.keys(before).map((k) => [k, after[k] - before[k]]));
    return {
      issues,
      changes,
      settings,
      gained,
      lost,
      before,
      after,
      delta,
      counterChanges: counterChanges(base, current),
    };
  }
  // Trial reports are short-lived. Retain one immutable input snapshot while
  // its report is on screen or pinned. Never retain all 20 event logs.
  const replayInputs = new WeakMap();
  const trialSeed = (index) => 12345 + index * 7919;
  function replay(report, index) {
    const saved = replayInputs.get(report);
    if (!saved) throw new Error('이 전투의 배치가 없습니다. 모의전투를 다시 실행하세요.');
    if (!Number.isInteger(index) || index < 0 || index >= TRIALS)
      throw new RangeError('전투 번호가 올바르지 않습니다.');
    const frames = [];
    const outcome = runTrial(saved, report.seedSet[index], frames, 'replay');
    if (outcome.result !== report.outcomes[index])
      throw new Error('다시 계산한 승패가 달라 장면을 표시하지 않았습니다. 다시 실행하세요.');
    const order = outcome.teams.flat();
    const teams = outcome.teams.map((team, i) =>
      team.map((a, j) => {
        const slot = saved[i][j].slot;
        return {
          index: order.indexOf(a),
          team: i,
          id: a.id,
          name: a.name,
          stars: a.stars,
          row: slot.row,
          column: slot.column,
          items: (slot.equipment || []).map((item) => item.id).filter(Boolean),
          firstCast: a.firstCast ?? null,
          shadowAt: a.shadowAt ?? null,
          rageAt: a.rageStart ?? null,
          dragonAt: a.dragonAt ?? null,
          defeated: a.hp > 0 ? null : a.defeatedAt,
          killer: a.hp > 0 || !a.lastAttacker ? null : order.indexOf(a.lastAttacker),
          expired: !!a.expired,
          clone: slot.cloneNumber || 0,
          hp: a.hp,
          maxHp: a.maxHp,
          dealt: a.dealt,
          spellDamage: a.spellDamage,
          taken: a.taken,
          healed: a.healed,
          blocked: a.blocked,
          casts: a.casts,
        };
      }),
    );
    return { index, teams, seconds: outcome.time, hp: outcome.hp, result: outcome.result, frames, timeline:outcome.timeline };
  }

  function compare(own, opponent, spells, options = {}) {
    const block=options.seedBlock??0;
    if(!Number.isInteger(block)||block<0||block>10000)throw Error('모의전 묶음 번호를 확인하세요.');
    const seedSet=Array.from({length:TRIALS},(_,i)=>trialSeed(block*TRIALS+i));
    if (!own.length || !opponent.length) throw new Error('양쪽에 최소 한 기물을 배치해 주세요.');
    const revision = options.revision ?? rules.revision;
    const valid = revision === rules.revision;
    const boards = [own, opponent].map((team) => team.map(items.fixedSlot));
    const profiles = boards.map((team, i) =>
      valid && options.traits !== false
        ? rules.lineup(team, options.choices?.[i])
        : { bonuses: [], summary: [] },
    );
    for (const [i, profile] of profiles.entries()) {
      if (valid && spells)
        profile.choices = { ...profile.choices, ...rules.spellChoices(boards[i], options.choices?.[i]) };
      else if (profile.choices) delete profile.choices.edmLoss;
      if(valid)applyAugments(boards[i],profile,options.choices?.[i],i);
    }
    const slots = boards.map((team, i) => team.concat(profiles[i].summons || []));
    const prepared = prepare(slots, profiles, spells, revision);
    const totals = [0, 0, 0],
      hp = [0, 0];
    const average = prepared.map((team) =>
      team.map(({ slot, skill, bonus, equipment }) => ({
        name: slotName(slot),
        row: slot.row,
        column: slot.column,
        counters: rules.counters(skill, bonus).concat(items.counters(equipment)),
        giftStat: bonus.gifts?.stat || null,
        gearMana: 0,
        gearBlocked: 0,
        gearDamage: 0,
        sparkTime: 0,
        shroudTime: 0,
        gunHeal: 0,
        ignoredItems: slot.ignoredItems || 0,
        items: (slot.equipment || [])
          .filter((item) => item.id)
          .map((item) => ({ id: item.id, ...items.describe(item, valid, options.traits !== false) }))
          .sort((a, b) => a.id.localeCompare(b.id)),
        id: slot.unit.id,
        dealt: 0,
        spellDamage: 0,
        beamDamage: 0,
        viHealing: 0,
        shardDamage: 0,
        giftHealing: 0,
        healed: 0,
        overheal: 0,
        hp: 0,
        maxHp: 0,
        survived: 0,
        blocked: 0,
        casts: 0,
      })),
    );
    const frames = [];
    const outcomes = [],
      progressRuns = [[], []];
    let time = 0,
      example,
      exampleSeconds;
    for (let trial = 0; trial < TRIALS; trial++) {
      const outcome = runTrial(prepared, seedSet[trial], trial === 0 ? frames : undefined, !!options.timing);
      totals[outcome.result]++;
      outcomes.push(outcome.result);
      time += outcome.time;
      outcome.teams.forEach((team, i) => {
        hp[i] += outcome.hp[i];
        progressRuns[i].push(rules.trialProgress(profiles[i], team, outcome.teams[1 - i]));
        team.forEach((a, j) => {
          if (a.hp > 0) average[i][j].survived++;
          if (options.timing) {
            const row = average[i][j];
            row.lifetime = (row.lifetime || 0) + (a.hp > 0 ? outcome.time : a.defeatedAt ?? outcome.time) / TRIALS;
            row.castTrials = (row.castTrials || 0) + Number(a.firstCast != null);
            row.firstCastTotal = (row.firstCastTotal || 0) + (a.firstCast ?? 0);
          }
          for (const c of average[i][j].counters) {
            const n = a[c.key] || 0;
            c.total += n;
            if (n > 0) c.active++;
          }
          for (const k of [
            'dealt',
            'spellDamage',
            'beamDamage',
            'viHealing',
            'shardDamage',
            'giftHealing',
            'healed',
            'overheal',
            'hp',
            'maxHp',
            'blocked',
            'casts',
            'gearMana',
            'gearBlocked',
            'gearDamage',
            'sparkTime',
            'shroudTime',
            'gunHeal',
          ])
            average[i][j][k] += a[k] / TRIALS;
        });
      });
      if (!trial) exampleSeconds = outcome.time;
      if (!trial)
        example = outcome.teams.map((team) =>
          team.map((a) => ({
            name: a.name,
            stars: a.stars,
            hp: a.hp,
            maxHp: a.maxHp,
            dealt: a.dealt,
            taken: a.taken,
            casts: a.casts,
            blocked: a.blocked,
            healed: a.healed,
            overheal: a.overheal,
            spellDamage: a.spellDamage,
            range: a.range,
            uncertain: a.skill?.uncertain,
            charmLog: a.charmLog,
            interactions: rules.effects(a),
          })),
        );
    }
    const report = {
      trials: TRIALS,
      seedSet,
      choices: profiles.map((p) => p.choices || {}),
      progress: profiles.map((p, i) => rules.summarizeProgress(p, progressRuns[i])),
      revision,
      context: options.context,
      outcomes,
      frames,
      lineups: boards.map((board, i) => describeBoard(board, profiles[i].bonuses)),
      totals,
      hp: hp.map((v) => v / TRIALS),
      time: time / TRIALS,
      example,
      exampleSeconds,
      average,
      traits: profiles.map((p) => p.summary),
      valid,
      spells: valid && spells,
      traitsEnabled: valid && options.traits !== false,
    };
    replayInputs.set(report, structuredClone(prepared));
    return report;
  }
  // Item coach experiments use the same ordering and trial seeds as the main
  // simulator. Only two cloned racks change, never a saved reference or a deck.
  function transferTargets(own, from, index) {
    const source = own[from];
    if (!Number.isInteger(from) || !Number.isInteger(index) || !source?.unit) return [];
    const item = source.equipment?.[index];
    const fixed = (s) => s.equipment?.every((e) => e?.id && !items.isGlove(e.id)) ?? true;
    if (!item?.equipable || !fixed(source) || items.describe(item, true).status !== 'active') return [];
    return own.flatMap((slot, i) =>
      i !== from && slot.unit && !slot.slotUnverified && fixed(slot) && (slot.equipment?.length || 0) < 3 &&
      !items.conflicts((slot.equipment || []).map((e) => e.id), item.id) ? [i] : [],
    );
  }
  function transferTrial(own, enemy, spells, options, { from, to, index, id }) {
    if (options?.revision !== rules.revision) throw new Error('현재 패치의 장비 효과를 먼저 확인해 주세요.');
    if (!transferTargets(own, from, index).includes(to) || own[from].equipment[index].id !== id)
      throw new Error('장비나 착용자가 바뀌었습니다. 다시 선택해 주세요.');
    if (!enemy.length) throw new Error('상대 덱에 기물을 배치하면 같은 상대와 비교할 수 있습니다.');
    const moved = own.slice();
    for (const i of [from, to]) moved[i] = { ...own[i], equipment: [...(own[i].equipment || [])] };
    const [item] = moved[from].equipment.splice(index, 1);
    moved[to].equipment.push(item);
    for (const i of [from, to]) moved[i].items = moved[i].equipment.map((e) => e.id);
    const before = compare(own, enemy, spells, options);
    const after = compare(moved, enemy, spells, options);
    const diff = difference(before, after);
    if (diff.issues.length) throw new Error('상대나 전투 조건이 달라 비교를 중단했습니다.');
    const score = (report) => ({ wins: report.totals[0], losses: report.totals[1], draws: report.totals[2] });
    const metrics = (actor) => ({
      survived: actor.survived,
      dealt: actor.dealt,
      casts: actor.casts,
      healed: actor.healed,
      blocked: actor.blocked,
    });
    return {
      trials: before.trials,
      before: score(before),
      after: score(after),
      gained: diff.gained,
      lost: diff.lost,
      outcomes: before.outcomes.map((old, i) => [old, after.outcomes[i]]),
      hpDelta: diff.delta.hp,
      actors: [from, to].map((i) => ({
        id: own[i].unit.id,
        row: own[i].row,
        column: own[i].column,
        before: metrics(before.average[0][i]),
        after: metrics(after.average[0][i]),
      })),
    };
  }

  return {
    position,
    stepToward,
    distance,
    abilityFor,
    augments, augmentKeys, augmentTargets,
    compare,
    difference,
    boardOrder,
    replay,
    // Transfer only the prepared lineup across the local worker boundary.
    // Never persist the replay cache with an experiment.
    replayInput: report => replayInputs.get(report),
    attachReplay: (report, input) => replayInputs.set(report, input),
    transferTargets,
    transferTrial,
  };
})();
if (typeof module !== 'undefined') module.exports = Battle;
