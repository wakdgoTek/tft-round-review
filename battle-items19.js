'use strict';

// Only passives reviewed for the pinned armory. Base stats stay in armory.json.
// Each entry describes the ordinary and radiant item, plus a concise UI label.
const Gear19 = (() => {
  const core = typeof module === 'undefined' ? HexNoteCore : require('./hexnote-core.js');
  const effects = {
    GargoyleStoneplate: [{ plate: 10 }, { plate: 20 }, '공격 대상 지정 수에 따라 방어력·마법 저항력 증가'],
    BrambleVest: [
      { hp: 0.06, bramble: 100, basicGuard: 0.05 },
      { hp: 0.12, bramble: 200, basicGuard: 0.1 },
      '체력 증가·기본 공격 피해 감소·2초마다 반격',
    ],
    RabadonsDeathcap: [{ apAmp: 0.15 }, { apAmp: 0.3 }, '추가 주문력 증폭'],
    Deathblade: [{ adAmp: 0.15 }, { adAmp: 0.3 }, '추가 공격력 증폭'],
    Morellonomicon: [{ morello: 0.01 }, { morello: 0.02 }, '피해 후 10초 화상·상처'],
    RedBuff: [{ red: 0.01 }, { red: 0.02 }, '적중 후 5초 화상·상처'],
    SunfireCape: [{ hp: 0.08, sun: 0.01 }, { hp: 0.16, sun: 0.02 }, '체력 증가·2초마다 근처 적 화상·상처'],
    SteraksGage: [{ sterak: 0.4, fade: 4 }, { sterak: 0.8, fade: 6 }, '체력 60%에서 감소하는 보호막'],
    IonicSpark: [{ spark: 1.5 }, { spark: 3 }, '주변 2칸 파쇄·마나 소모 시 반격'],
    Evenshroud: [
      { aura: 2, shroud: 15, shroudTime: 15 },
      { aura: 3, shroud: 50, shroudTime: 20 },
      '주변 파열·전투 초반 방어력 및 마법 저항력',
    ],
    HandOfJustice: [
      { justice: 0.18, drain: 0.12 },
      { justice: 0.35, drain: 0.25 },
      '체력에 따라 공격력·주문력 또는 흡혈 강화',
    ],
    EdgeOfNight: [{ edge: 0.15 }, { edge: 1 }, '체력 40%에서 해제·회복·1초 은신 가정'],
    GiantSlayer: [{ tankAmp: 0.15 }, { tankAmp: 0.3 }, '탱커 추가 피해 증폭'],
    TitansResolve: [
      { titan: 0.02, titanHp: 0.15 },
      { titan: 0.04, titanHp: 0.3 },
      '공격·피격 중첩과 최대 체력·저지 불가',
    ],
    VoidStaff: [{ shred: 5 }, { shred: Infinity }, '적중 후 마법 저항력 감소'],
    GuinsoosRageblade: [{ rage: 0.07 }, { rage: 0.16 }, '매초 공격 속도 증가'],
    SteadfastHeart: [{ heart: 0.05 }, { heart: 0.1 }, '체력 구간별 내구력'],
    NashorsTooth: [{ nashor: 2 }, { nashor: 4 }, '기본 공격·치명타 마나'],
    ArchangelsStaff: [{ angel: 0.2 }, { angel: 0.4 }, '5초마다 주문력 증가'],
    HextechGunblade: [{ gun: 0.2 }, { gun: 0.4 }, '체력 비율이 가장 낮은 다른 아군 회복'],
    InfinityEdge: [{ precision: 1 }, { precision: 1 }, '스킬 치명타·추가 정밀'],
    JeweledGauntlet: [{ precision: 1 }, { precision: 1 }, '스킬 치명타·추가 정밀'],
    SpearOfShojin: [{ shojin: 5 }, { shojin: 10 }, '기본 공격 마나'],
    Quicksilver: [{ quick: 18, haste: 0.03 }, { quick: 45, haste: 0.06 }, '초반 저지 불가·매초 공속'],
    ProtectorsVow: [
      { start: 20, vow: 0.2, vowMana: 15 },
      { start: 40, vow: 0.5, vowMana: 30 },
      '시작 마나·체력 40% 보호막과 마나',
    ],
    DragonsClaw: [{ hp: 0.09, claw: 0.025 }, { hp: 0.28, claw: 0.05 }, '체력 증가·2초마다 회복'],
    WarmogsArmor: [{ hp: 0.18 }, { hp: 0.36 }, '최대 체력 증가'],
    AdaptiveHelm: [
      { mana: 0.15, helm: 35, offense: 10 },
      { mana: 0.3, helm: 85, offense: 35 },
      '마나 획득·역할별 능력치',
    ],
    SpiritVisage: [{ visage: 0.02 }, { visage: 0.04 }, '매초 잃은 체력 비례 회복'],
    LastWhisper: [{ sunder: 3 }, { sunder: Infinity }, '적중 후 방어력 감소'],
    Crownguard: [
      { crown: 0.2, received: 0.2 },
      { crown: 0.3, received: 0.5 },
      '시작 보호막·받는 회복 및 보호막 증가',
    ],
    KrakensFury: [{ kraken: 0.035, fury: 0.15 }, { kraken: 0.07, fury: 0.3 }, '기본 공격 중첩·15회 공속'],
    StrikersFlail: [{ flail: 0.05 }, { flail: 0.1 }, '치명타 후 5초간 피해 증폭'],
    BlueBuff: [{ start: 10 }, { start: 20 }, '시작 마나'],
    Bloodthirster: [{ blood: 0.25, vamp: 0.15 }, { blood: 0.5, vamp: 0.3 }, '체력 50% 보호막과 추가 흡혈'],
  };
  // Only fixed, documented effects for this armory. Keep duplicate rules separate.
  const special={
    DA_RanduinsOmen:[{randuin:40},'시작 시 1칸 이내 방어력·마저 +40'],
    DA_ZekesHerald:[{zeke:.33},'같은 열 2칸 내 공격 속도 +33%'],
    DA_ChaliceOfPower:[{chalice:.25},'같은 열 2칸 내 주문력 +25%, 마나 재생 +1'],
    DA_Artifact_RapidFireCannon:[{cannon:1},'사거리 +1, 직접 처치 시 +1'],
    DA_Artifact_NavoriFlickerblade:[{navori:.04},'공격마다 공속 +4%, 3회마다 공격력·주문력 +2%'],
    DA_Artifact_SnipersFocus:[{sniper:.4},'4칸 이상 피해 증폭 +40%'],
    DA_Artifact_MogulsMail:[{mail:1},'피해 시 양 저항력 +1, 체력 +3 · 35중첩, 골드 제외'],
    DA_Artifact_HellfireHatchet:[{hatchet:.03},'기본 공격 추가 피해와 잃은 체력 비례 공격 속도'],
    DA_Artifact_Manazane:[{manazane:22},'첫 시전 후 5초에 걸쳐 마나 110'],
    DA_Artifact_GoldCollector:[{collector:.12},'기본 공격·스킬로 체력 12% 미만 처형 · 골드 제외'],
    DA_Artifact_TitanicHydra:[{hydra:.02},'대상과 인접 적에게 최대 체력·공격력 비례 피해'],
  };
  function lookup(id) {
    if(Object.hasOwn(special,id))return {values:special[id][0],label:special[id][1]};
    const match = /^DA_([A-Za-z]+?)(_?Radiant)?$/.exec(id);
    const row = match && Object.hasOwn(effects, match[1]) ? effects[match[1]] : null;
    return row && { values: row[match[2] ? 1 : 0], label: row[2] };
  }
  function radius(id) {
    const v = lookup(id)?.values;
    return v?.aura || (v?.spark || v?.sun ? 2 : v?.bramble ? 1 : 0);
  }
  function countAura(a, enemies, step, distance) {
    const g = a.gear;
    for (const t of enemies) {
      if (t.hp <= 0) continue;
      const gap = distance(a, t);
      if (g.spark && gap <= 2) a.sparkTime += step;
      if (g.aura && gap <= g.aura) a.shroudTime += step;
    }
  }
  function isGlove(id) {
    return id === 'DA_ThiefsGloves' || id === 'DA_ThiefsGlovesRadiant';
  }
  // A capture can show the two temporary rolls beside the glove. They do
  // not represent independently equipped or transferable inventory.
  function captureItems(ids) {
    const glove=ids.find(isGlove);
    return glove?[glove]:[...ids];
  }
  function conflicts(ids, id) {
    // Set 19 crafted and radiant items may repeat. Passive stacking is handled by plan().
    return core.equipmentConflict(ids,id,isGlove,key=>!Object.hasOwn(special,key) && !!lookup(key));
  }
  function fixedSlot(slot) {
    if (!slot.equipment || slot.equipment.length < 2) return slot;
    const glove = slot.equipment.find((item) => isGlove(item.id));
    return glove ? { ...slot, equipment: [glove], ignoredItems: slot.equipment.length - 1 } : slot;
  }
  function describe(item, valid, traits = true) {
    if (!valid) return { status: 'base', text: '패치 확인 전 · 기본 수치만' };
    if (item.kind === 'basic') return { status: 'basic', text: '기본 수치' };
    if (item.kind === 'emblem')
      return { status: traits ? 'trait' : 'base', text: traits ? '특성 인원 반영' : '특성 꺼짐' };
    const row = lookup(item.id);
    if (row) return { status: 'active', text: row.label };
    if (item.id?.includes('ThiefsGloves')) return { status: 'base', text: '무작위 아이템 제외' };
    return {
      status: 'base',
      text: Object.keys(item.stats || {}).length ? '기본 수치만' : '고유 효과 미반영',
    };
  }
  function plan(slot, enabled) {
    if (!enabled) return null;
    let g;
    for (const item of slot.equipment || []) {
      const row = lookup(item.id);
      if (!row) continue;
      g ??= {};
      for (const [key, value] of Object.entries(row.values)) {
        g[key] = [
          'quick',
          'shred',
          'sunder',
          'sun',
          'red',
          'morello',
          'edge',
          'aura',
          'shroudTime',
          'fade',
        ].includes(key)
          ? Math.max(g[key] || 0, value)
          : (g[key] || 0) + value;
      }
      if (row.values.nashor) g.critMana = (g.critMana || 0) + 2;
    }
    if (!g) return null;
    if (g.helm) {
      if (/^(Magic|Attack|Hybrid)(Tank|Fighter)(?:_|$)/.test(slot.role || '')) g.resists = g.helm;
      else g.power = g.offense;
    }
    return g;
  }
  function onSecond(a, time, heal) {
    const g = a.gear;
    if (!time || !g) return;
    a.speed += (g.rage || 0) + (g.haste || 0);
    if (g.angel && time % 5 === 0) {
      a.ap += g.angel;
      a.angelTicks = (a.angelTicks || 0) + 1;
    }
    if (g.claw && time % 2 === 0) heal(a, a, g.claw * a.maxHp);
    if (g.visage) heal(a, a, g.visage * (a.maxHp - a.hp));
  }
  function titan(a, grow) {
    const g = a.gear;
    if (!g?.titan || a.titanStacks >= 25 || a.hp <= 0) return;
    a.titanStacks = (a.titanStacks || 0) + 1;
    a.ap += g.titan;
    a.adScale += g.titan;
    if (a.titanStacks === 25) {
      grow(a, g.titanHp * a.maxHp);
      a.unstoppableUntil = Infinity;
    }
  }
  function onAttack(a, grow, addMana) {
    const g = a.gear;
    if (!g) return;
    titan(a, grow);
    if(g.navori){
      a.speed+=g.navori;
      if(a.attacks%3===0){a.adScale+=.02;a.ap+=.02;}
    }
    if (g.kraken && a.attacks <= 15) {
      a.adScale += g.kraken;
      a.krakenStacks = a.attacks;
      if (a.attacks === 15) a.speed += g.fury;
    }
    if (g.shojin) addMana(a, g.shojin, true);
  }

  function defend(t, before, time, shield, grow, addMana, heal) {
    const g = t.gear;
    if (!g || t.hp <= 0 || before <= t.hp) return;
    // A lethal hit never revives the wearer. Check against the same max HP
    // before Titan's final stack changes the health pool.
    if(g.mail && (t.mailStacks||0)<35){
      t.mailStacks=(t.mailStacks||0)+1;
      t.armor+=1;t.mr+=1;grow(t,3);
    }
    if (g.sterak && !t.sterakUsed && t.hp <= t.maxHp * 0.6) {
      t.sterakUsed = 1;
      shield(t, t.maxHp * g.sterak, time + g.fade, t, true, g.fade);
    }
    if (g.vow && !t.vowUsed && t.hp <= t.maxHp * 0.4) {
      t.vowUsed = 1;
      shield(t, t.maxHp * g.vow, Infinity, t, true);
      addMana(t, g.vowMana, true);
    }
    if (g.blood && !t.bloodUsed && t.hp <= t.maxHp * 0.5) {
      t.bloodUsed = 1;
      shield(t, t.maxHp * g.blood, Infinity, t, true);
      t.leech += g.vamp;
    }
    if (g.edge && !t.edgeUsed && t.hp <= t.maxHp * 0.4) {
      t.edgeUsed = 1;
      t.hiddenUntil = time + 1;
      t.stun = t.slow = t.shred = t.sunder = t.burn = t.wound = t.weaken = t.charm = 0;
      t.dots = [];
      t.fires = t.infection = null;
      t.painted = false;
      const start = t.hp;
      heal(t, t, (t.maxHp - t.hp) * g.edge);
      t.edgeHeal = t.hp - start;
    }
    titan(t, grow);
  }
  function onHit(event, crit, damage, time, team, heal, addMana) {
    const { actor: a, target: t } = event,
      g = a.gear;
    if (!g || event.burn || event.itemDamage) return;
    if (g.red) ignite(a, t, time, 5, g.red);
    if (g.nashor && event.primary && !event.bounce) addMana(a, g.nashor + (crit > 1 ? g.critMana : 0), true);
    if (g.flail && crit > 1) {
      const stacks = time < a.flailEnd ? a.flailStacks : 0;
      a.flailStacks = Math.min(4, stacks + 1);
      a.flailPeak = Math.max(a.flailPeak || 0, a.flailStacks);
      a.flailEnd = time + 5;
    }
    if (damage <= 0) return;
    if (g.morello) ignite(a, t, time, 10, g.morello);
    if (g.shred) t.shred = Math.max(t.shred, time + g.shred);
    if (g.sunder) t.sunder = Math.max(t.sunder || 0, time + g.sunder);
    if (g.gun) {
      let lowest;
      for (const ally of team)
        if (ally !== a && ally.hp > 0 && (!lowest || ally.hp / ally.maxHp < lowest.hp / lowest.maxHp))
          lowest = ally;
      if (lowest) {
        const prev = lowest.hp;
        heal(a, lowest, g.gun * damage);
        a.gunHeal = (a.gunHeal || 0) + lowest.hp - prev;
      }
    }
  }
  // Reapplying the same burn refreshes the end, never the tick clock. A short
  // radiant burn must not erase a longer ordinary burn underneath it.
  function ignite(a, t, time, duration, rate) {
    const fires = (t.fires ??= {});
    const key = rate > 0.01 ? 'hot' : 'normal';
    const until = time + duration;
    if (!fires[key] || fires[key].until < until) fires[key] = { source: a, rate, until };
    t.wound = Math.max(t.wound || 0, duration);
  }
  function wound(t, time) {
    return Math.max(
      0,
      t.burn - time,
      (t.fires?.hot?.until || 0) - time,
      (t.fires?.normal?.until || 0) - time,
    );
  }
  function burnTick(t, time, queue) {
    const fire =
      t.fires?.hot?.until >= time ? t.fires.hot : t.fires?.normal?.until >= time ? t.fires.normal : null;
    if (!fire && !(t.burn >= time)) return;
    queue.push({
      actor: fire?.source || t.burner,
      target: t,
      amount: t.maxHp * (fire?.rate || 0.01),
      spell: !fire,
      periodic: true,
      kind: 'pure',
      burn: true,
      itemDamage: !!fire,
    });
  }
  function sunfire(a, enemies, time, distance) {
    let target,
      best = Infinity;
    for (const t of enemies) {
      const gap = distance(a, t);
      if (t.hp <= 0 || gap > 2) continue;
      const score = (wound(t, time) > 0 ? 3 : 0) + gap;
      if (score < best) {
        target = t;
        best = score;
      }
    }
    if (target) ignite(a, target, time, 10, a.gear.sun);
  }
  function setup(team, enemies, distance) {
    for(const source of team){
      const g=source.gear;
      if(!g?.randuin&&!g?.zeke&&!g?.chalice)continue;
      for(const ally of team){
        if(g.randuin&&distance(source,ally)<=1){ally.armor+=g.randuin;ally.mr+=g.randuin;}
        if(source.y!==ally.y||Math.abs(source.x-ally.x)>2)continue;
        if(g.zeke)ally.speed+=g.zeke;
        if(g.chalice){ally.ap+=g.chalice;ally.manaRegen+=1;}
      }
    }
    const auras = team.filter((a) => a.gear?.aura || a.gear?.spark);
    if (auras.length) for (const t of enemies) t.auras = auras;
  }
  function nearby(t, kind, distance) {
    return t.auras?.some(
      (a) =>
        a.hp > 0 &&
        (kind === 'mr' ? a.gear.spark && distance(a, t) <= 2 : a.gear.aura && distance(a, t) <= a.gear.aura),
    );
  }
  function resist(a, enemies, time) {
    const g = a.gear;
    if (!g?.plate && !g?.shroud) return;
    let current = time < g.shroudTime ? g.shroud : 0;
    if (g.plate) {
      let count = 0;
      for (const enemy of enemies) if (enemy.hp > 0 && enemy.focus === a && !(a.hiddenUntil > time)) count++;
      current += count * g.plate;
      a.platePeak = Math.max(a.platePeak || 0, count);
    }
    const delta = current - (a.gearResist || 0);
    a.armor += delta;
    a.mr += delta;
    a.gearResist = current;
  }
  function retaliate(actor, target, amount, q) {
    q.push({ actor, target, amount, kind: 'mr', spell: false, itemDamage: true, periodic: true });
  }
  function spark(t, spent, q, distance) {
    if (!t.auras || !(spent > 0)) return;
    for (const a of t.auras) {
      if (a.hp <= 0 || !a.gear.spark || distance(a, t) > 2) continue;
      retaliate(a, t, spent * a.gear.spark, q);
      a.sparkHits = (a.sparkHits || 0) + 1;
    }
  }
  function bramble(t, enemies, time, queue, distance) {
    if (t.brambleReady > time) return;
    t.brambleReady = time + 2;
    let fired = false;
    for (const enemy of enemies) {
      if (enemy.hp <= 0 || distance(t, enemy) > 1) continue;
      retaliate(t, enemy, t.gear.bramble, queue);
      fired = true;
    }
    if (fired) t.brambleProcs = (t.brambleProcs || 0) + 1;
  }
  function counters(g) {
    const labels = [];
    if (g?.spark) labels.push(['sparkHits', '이온 충격기 반격']);
    if (g?.plate) labels.push(['platePeak', '가고일 최대 중첩']);
    if (g?.bramble) labels.push(['brambleProcs', '덤불 조끼 반격']);
    if (g?.sterak) labels.push(['sterakUsed', '스테락 보호막']);
    if (g?.edge) labels.push(['edgeUsed', '밤의 끝자락 발동']);
    if (g?.red || g?.morello || g?.sun) labels.push(['burnTicks', '장비 화상 피해']);
    if (g?.angel) labels.push(['angelTicks', '대천사 중첩']);
    if (g?.kraken) labels.push(['krakenStacks', '크라켄 중첩']);
    if (g?.titan) labels.push(['titanStacks', '거인의 결의 중첩']);
    if (g?.blood) labels.push(['bloodUsed', '피바라기 보호막']);
    if (g?.vow) labels.push(['vowUsed', '수호자의 맹세 보호막']);
    if (g?.flail) labels.push(['flailPeak', '철퇴 최대 중첩']);
    return labels.map(([key, label]) => ({ key, label, total: 0, active: 0 }));
  }
  return {
    effects,
    describe,
    isGlove,
    captureItems,
    conflicts,
    fixedSlot,
    plan,
    onSecond,
    onAttack,
    defend,
    onHit,
    counters,
    radius,
    countAura,
    wound,
    burnTick,
    sunfire,
    setup,
    nearby,
    resist,
    spark,
    bramble,
  };
})();
if (typeof module !== 'undefined') module.exports = Gear19;
