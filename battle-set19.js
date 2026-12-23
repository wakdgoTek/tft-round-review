'use strict';

// Mechanics reviewed against the matching catalog snapshot. Amounts are looked
// up by effect type and occurrence (m2 = second flat magic-damage value).
const Set19 = (() => {
  const revision = '4d2133ad3abc5e9c';
  const plans = {
    Gnar: { every: 3, replace: 'p1', stackAS: 0.09 },
    Neeko: { hit: 'm1', hits: 3 },
    Lillia: { heal: 'h1', area: 'm1', weaken: 5 },
    Varus: { hit: 'p1', splash: 'p2', slow: 4, projectile: true },
    Sett: { heal: 'h1', hit: 'p1', hits: 2, hpBonus: 0.3 },
    Elise: { transform: 'h1', repeatHeal: 'h2', hit: 'm1', stun: 1.5, aim: 'damage' },
    Olaf: { onHeal: 'h1', revive: true },
    Yunara: { stackShot: 'p1' },
    Zoe: { hit: 'm1', aim: 'far', projectile: true },
    Ziggs: { onHit: 'm1', hit: 'm2', splash: 'm3', projectile: true },
    Katarina: { area: 'm1', hit: 'm2', charm: 8 },
    Kennen: { flatReduction: 13, aura: 'm1' },
    Kayn: { area: 'p1', radius: 2, limit: 2 },
    Kobuko: { regen: 'h1', seconds: 8 },
    Taric: { shield: 's1', friendShield: 's1', friends: 1 },
    Gragas: { regen: 'h1', buffShot: 'm1', seconds: 5 },
    Nasus: { regen: 'h1', allyRegen: 'h2', pulse: 'm1', radius: 2, seconds: 5 },
    Lux: { hit: 'm1', splash: 'm2', limit: 1, killMana: 8 },
    RenataGlasc: { dot: 'm1', seconds: 15, stacks: 2, spread: 2, charm: 3 },
    Renekton: { grow: 'h1', area: 'p1' },
    Lucian: { hit: 'p1', hits: 2, projectile: true },
    Lulu: { alternateBuff: 'm1', allyHealth: 'h1', seconds: 5 },
    Samira: { hit: 'p1', hits: 10, projectile: true },
    Seraphine_Indie: { hit: 'm1' },
    Annie: { shield: 's1', area: 'm1', burn: 4 },
    Ashe: { shots: 6, shot: 'p1', pellets: 3, shotAS: 0.5 },
    Ezreal: { hit: 'p1', splash: 'p2', projectile: true },
    Illaoi: { heal: 'h1', area: 'm1', radius: 2, limit: 2 },
    Jax: { hit: 'm1', spellLeech: 0.2, speed: 0.15, edm: 'm2' },
    Camille: { area: 'p2', switchHit: 'p1' },
    Karthus: { hit: 'm1', recast: 0.7 },
    Qiyana: { hit: 'p1', splash: 'p2', radius: 2 },
    Tristana: { area: 'p1', lastHit: 'p2', limit: 3, radius: 4, projectile: true },
    Galio: { shield: 's1', aim: 'damage', hit: 'm1', stun: 1 },
    Draven: { hit: 'p1', zone: 'p2', seconds: 3, projectile: true },
    Malzahar: { hit: 'm1', area: 'm2', bursts: 4, shred: 4 },
    Bard: { area: 'm1', falloff: 0.3, radius: 3, projectile: true },
    Braum: { shield: 's1', area: 'm1', stun: 1 },
    Briar: { heal: 'h1', area: 'p1', shots: 3, shot: 'p2', shotAS: 2 },
    Viego: { hit: 'p1', hits: 10 },
    Senna: { hit: 'p1', marked: 'p2', projectile: true },
    Swain: { transform: 'h1', repeatHeal: 'h2', persistent: 'm1', pulseGain: 'm2' },
    Syndra: { hit: 'm1', splash: 'm2', limit: 1, radius: 8, projectile: true },
    Amumu: { heal: 'h1', area: 'm1', radius: 12, limit: 4, stun: 1.25 },
    Ekko: { heal: 'h1', recover: 0.35, hit: 'm1' },
    Evelynn: { hit: 'm1', splash: 'm2', pierce: 0.35 },
    Kaisa: { every: 3, bonus: 'p1', pellets: 3, speed: 0.15 },
    KSante: { shield: 's1', hit: 'p1', stun: 1.25 },
    Tibbers: { shield: 's1', enrage: 0.3 },
    Garen: { heal: 'h1', area: 'p1', radius: 2, weaken: 4 },
    Graves: { shots: 2, shot: 'p1', pellets: 5, shotAS: 1.25 },
    Leona: { volley: 'm1', hits: 7, stripMR: 4, shield: 's1' },
    Locke: { onHit: 'm1', hit: 'm3', area: 'm2', bursts: 3, aim: 'far' },
    Mel: { volley: 'm1', hits: 30, limit: 3, projectile: true },
    Vayne: { shot: 'p1', shots: 3, trueHealth: 0.015 },
    Shyvana: { shield: 's1', transformAt: 0.7, dragonHit: 'm1' },
    Thresh: { heal: 'h1', drain: 50, limit: 3 },
    Ahri: { fox: 'm1', heart: 'm2', projectile: true },
    Alune: { hit: 'm1', split: 'm2', radius: 2 },
    Alistar: { heal: 'h1', missingHeal: true, area: 'm1', radius: 3, stun: 1.5 },
    Yasuo: { area: 'p1', third: 'p2', thirdArea: 'p3' },
    Wukong: { heal: 'h1', volley: 'p1', hits: 6, stripMR: 5, stripArmor: 5 },
    Aurora: { area: 'm1', weak: 'm2', radius: 4 },
    Yone: { baseAttack: 'p1', volley: 'p2', hits: 10, hit: 'p3' },
    Yorick: { heal: 'h1', area: 'm2', radius: 2, slow: 4 },
    Yuumi: { hit: 'm1', disk: true, projectile: true },
    Xayah: { hit: 'p1', hits: 30, stripArmor: 1, projectile: true },
    Zac: { regen: 'h1', seconds: 2, area: 'm1', stun: 0.5 },
    Jhin: { violin: 'p1', every: 4, replace: 'p2' },
    Jinx: { volley: 'p1', projectile: true, uncertain: '미사일 수 미제공 · 1발 기준' },
    Kayle: { onHit: 'm1', buffAS: 0.8, seconds: 4, finish: 'm2', perAttack: 'm3' },
    Gwen: { onHit: 'm1', cleave: 'm2', area: 'm3', split: 'm4' },
    Nunu: { manaRegen: 10, roll: 'm1' },
    Nidalee: { form: 'm1', heal: 'h1', hit: 'm2', splash: 'm3' },
    Rell: { shield: 's1', pulse: 'm1', seconds: 4, mounted: 'm2', splitMounted: 'm3' },
    LeeSin: { hit: 'p1', second: 'p2', thirdCombo: 'p3' },
    Mordekaiser: { area: 'm1', radius: 3, slam: 'm2', slamSplash: 'm3' },
    DrMundo: { regen: 'h1', pulse: 'm2', radius: 2, seconds: 5, largeHit: 'm1' },
    MissFortune: { ricochet: 'p1', hits: 12, projectile: true },
    Vi: {
      edmHit: true,
      shield: 's1',
      shieldTime: 2,
      friendShield: 's2',
      friends: 2,
      hit: 'p1',
      hits: 5,
      splash: 'p2',
      radius: 2,
    },
    Vladimir: { vamp: 0.3, area: 'm1', limit: 3, radius: 8, charm: 3, fifth: 'm2' },
    AkaliKDA: { area: 'p1', radius: 2, thirdArea: 'p2' },
    Akali_TrueDamage: { hit: 'm1', split: 'm2', radius: 2 },
    Aphelios: { weapons: 'p1', area: 'p2', limit: 3, radius: 9, projectile: true },
    Janna: { area: 'm1', radius: 9, limit: 3, storm: 'm2', projectile: true },
    Zeri: { hit: 'p1', hits: 6, pierce: 0.35 },
    Taliyah: { hit: 'm1', hits: 3, third: 'm2', projectile: true },
    TwistedFate: { shot: 'm1', shots: 5, shotAS: 1, cleaveShot: 'm2' },
    Teemo: { poison: 'm1', area: 'm3', radius: 3, falloff: 0.1, projectile: true },
    Pyke: { hit: 'p1', splash: 'p2', execute: [0.1, 0.1, 0.93] },
    BaronNashor: { split: 'p1', split2: 'm1', radius: 12, stun: 1 },
    Rakan: { split: 'm1', bursts: 8 },
    Sona: {
      song: 'm1',
      songShield: 's1',
      split: 'm2',
      radius: 12,
      stun: 2,
      friendShield: 's2',
      friends: 28,
      shieldTime: 5,
    },
    Smeech: { timer: 4, shield: 's1', shieldTime: 3, area: 'p1', radius: 2, hit: 'p2', hits: 4 },
  };
  const thresholds = {
    Akali_TrueDamage_UniqueTrait: ['프리스타일', [1]],
    Alistar_UniqueTrait: ['컨트리', [1]],
    Amumu_UniqueTrait: ['이모코어', [1]],
    Arcanist: ['비전 마법사', [2, 4, 6]],
    BaronNashor_UniqueTrait: ['원 몬스터 밴드', [1]],
    Bodyguard: ['경호대', [2, 4, 6]],
    Choreographer: ['안무가', [2, 3, 4, 5]],
    Collab: ['콜라보', [3, 5]],
    DemonVision: ['락', [3, 4, 5, 7]],
    DrMundo_UniqueTrait: ['음반계 거물', [1]],
    EDM: ['EDM', [2]],
    Encore: ['앙코르', [2, 4]],
    Frontman: ['프론트맨', [2, 4, 6]],
    Garen_UniqueTrait: ['신스웨이브', [1]],
    GlitterBomb: ['하이퍼팝', [2, 3, 4, 5]],
    Gwen_UniqueTrait: ['선율의 심장', [1]],
    Heartsteel: ['HEARTSTEEL', [1, 3, 5, 7]],
    Heavenscale: ['고풍', [2, 3, 4]],
    Hitmaker: ['스타 제조기', [2, 4]],
    Illbeats: ['일류 비트', [2, 3, 4]],
    IonicSpark: ['Ionic Spark', [3, 5, 7, 10]],
    Janna_UniqueTrait: ['바람의 축복', [1]],
    Jazz: ['재즈', [2, 3, 4]],
    Juggernaut: ['전쟁기계', [2, 4, 6]],
    KDA: ['K/DA', [3, 5, 7, 10, 13, 15, 21]],
    Malzahar_UniqueTrait: ['작곡가', [1]],
    Manager: ['매니저', [2, 3, 4]],
    MissFortune_UniqueTrait: ['8비트', [1]],
    Mosher: ['학살자', [2, 4, 6]],
    Nidalee_UniqueTrait: ['마리아치', [1]],
    Nunu_UniqueTrait: ['디스코', [1]],
    OceanSong: ['비치 팝', [3, 5, 7]],
    Pentakill: ['펜타킬', [3, 5, 7]],
    Prodigy: ['신동', [2, 3, 4, 5]],
    Rakan_UniqueTrait: ['보이 밴드', [1]],
    Rell_UniqueTrait: ['비트의 대가', [1]],
    Renegade: ['무법자', [2, 3, 4, 5]],
    RnB: ['R&B', [1, 2]],
    Seraphine_IndieTrait: ['인디', [1]],
    Sona_UniqueTrait: ['프로듀서', [1]],
    Swiftstriker: ['신속타격대', [2, 3, 4, 5]],
    Teemo_UniqueTrait: ['바람잡이', [1]],
    Trickshot: ['재주꾼', [2, 3, 4]],
    TrueDamage: ['True Damage', [3, 5]],
    TwistedFate_UniqueTrait: ['탱고', [1]],
    Virtuosos: ['클래식', [2, 4, 6]],
    Zeri_UniqueTrait: ['고스족', [1]],
  };
  const key = (id) => id.replace(/^DA_/, '').replace('19', '').replace(/^_/, '');
  const effectKeys = { '마법 피해': 'm', '물리 피해': 'p', '체력 계열': 'h', 보호막: 's', '추가 효과': 'b' };
  function skill(unit, stars) {
    const rule = plans[key(unit.id)];
    if (!rule) return null;
    const effects = {},
      counts = {};
    for (const e of unit.ability.effects) {
      const kind = effectKeys[e.label];
      if (!kind || e.percent || !e.values.length) continue;
      counts[kind] = (counts[kind] || 0) + 1;
      effects[kind + counts[kind]] = e.values[Math.min(stars, e.values.length) - 1];
    }
    return { ...rule, effects };
  }
  const modeled = {
    Arcanist: '주문력',
    Bodyguard: '경호대 생존 중 방어력·마저',
    Choreographer: '앞줄 보호막·뒷줄 피해 증폭',
    Frontman: '체력·첫 시전 강화',
    GlitterBomb: '체력·공속',
    Hitmaker: '장비 수에 따른 공격력',
    IonicSpark: '체력',
    Jazz: '활성 특성당 체력·피해 증폭',
    Juggernaut: '잃은 체력에 따른 내구력',
    KDA: '별 합계 · 마나·보호막·공속',
    Mosher: '잃은 체력에 따른 공속·흡혈',
    Pentakill: '공격력·주문력',
    Prodigy: '마나 재생',
    Renegade: '치명타 확률·배율',
    Swiftstriker: '공속 중첩',
    Trickshot: '도탄',
    Virtuosos: '피해 증폭',
    Encore: '추가 투사체',
    Heartsteel: '멤버별 기본 보너스',
    Amumu_UniqueTrait: '단독 배치 방어력·마저',
    Garen_UniqueTrait: '위기 보호막',
    Nunu_UniqueTrait: '초당 아군 회복',
    Gwen_UniqueTrait: '초반 안개',
    RnB: '스킬 피해 감소',
    EDM: '잭스·바이 강화',
    Collab: '8회 피해 후 공격력·주문력',
    Heavenscale: '배치 인원 기준 레벨 추정',
    TrueDamage: 'A면 가정 · 추가 고정 피해',
    Nidalee_UniqueTrait: '체력에 따른 형태',
    Rell_UniqueTrait: '기마 전환',
  };
  const emblems = new Map(Object.keys(thresholds).map((k) => [k.toLowerCase(), k]));
  function lineup(slots) {
    const ids = new Set(),
      counts = {},
      members = [],
      heart = new Set();
    for (const { unit, stars, equipment = [] } of slots) {
      const traits = new Set(unit.traits.map(key));
      for (const item of equipment) {
        if (!item.id?.endsWith('_Emblem')) continue;
        const t = emblems.get(key(item.id).replace('_Emblem', '').toLowerCase());
        if (t) traits.add(t);
        if (t === 'Heartsteel') heart.add('Emblem');
      }
      members.push(traits);
      if (traits.has('Heartsteel')) heart.add(key(unit.id));
    }
    const summary = [];
    for (const [k, [name, steps]] of Object.entries(thresholds)) {
      // Duplicate units grant their strongest star value once per trait.
      const unique = new Map();
      slots.forEach(({ unit, stars }, i) => {
        if (members[i].has(k)) unique.set(unit.id, Math.max(unique.get(unit.id) || 0, stars));
      });
      if (!unique.size) continue;
      const count = k === 'KDA' ? [...unique.values()].reduce((a, b) => a + b, 0) : unique.size;
      const tier = steps.filter((n) => count >= n).length;
      if (tier) ids.add(k);
      counts[k] = tier;
      summary.push({ name, count, tier, next: steps[tier], effect: modeled[k] || '단계만 계산' });
    }
    const active = [...ids].filter((k) => !k.includes('Trait')).length;
    const stars = slots
      .map((s, i) => [i, s])
      .filter(([i]) => members[i].has('Hitmaker'))
      .sort(([, a], [, b]) => (b.equipment?.length || 0) - (a.equipment?.length || 0) || b.stars - a.stars)
      .slice(0, counts.Hitmaker || 0)
      .map(([i]) => i);
    const bonuses = members.map((mine, i) => {
      const value = (k, tiers, team = 0) => (counts[k] ? (mine.has(k) ? tiers[counts[k] - 1] : team) : 0);
      const front = slots[i].row <= 2;
      const jazz = counts.Jazz
        ? (counts.Jazz === 1 ? 1 : 1.5) * active * (counts.Jazz === 3 && mine.has('Jazz') ? 1.5 : 1)
        : 0;
      const heartDef = heart.has('KSante') ? 8 : 0;
      const heaven = value('Heavenscale', [2, 2, 2]) * Math.min(11, slots.length);
      const penta = value('Pentakill', [15, 35, 40]);
      const double = mine.has('Choreographer') ? 2 : 1;
      const body = value('Bodyguard', [22, 55, 105], 15);
      const hit = stars.includes(i) ? value('Hitmaker', [20, 45]) : value('Hitmaker', [12, 12]);
      return {
        guard: mine.has('Bodyguard'),
        body,
        frontGrowth: value('Frontman', [10, 18, 25]),
        attackDamage: penta + heaven + hit + (heart.has('Kayn') ? 7 : 0),
        abilityPower:
          penta +
          heaven +
          value('Arcanist', [25, 50, 80], counts.Arcanist === 1 ? 12 : counts.Arcanist === 2 ? 18 : 35) +
          (heart.has('Alune') ? 7 : 0),
        armor: heartDef + heaven,
        magicResist: heartDef + heaven,
        attackSpeed:
          value('GlitterBomb', [10, 15, 20, 33]) +
          (heart.has('Aphelios') ? 6 : 0) +
          (counts.Swiftstriker ? 10 : 0),
        swift: value('Swiftstriker', [5, 8, 15, 22]),
        mosh: value('Mosher', [20, 35, 55]),
        vamp: value('Mosher', [8, 10, 12]),
        omnivamp: heart.has('Yone') ? 5 : 0,
        health:
          (heart.has('Sett') ? 75 : 0) +
          (counts.Frontman ? 100 : 0) +
          value('GlitterBomb', [100, 150, 200, 350]) +
          value('IonicSpark', [100, 225, 400, 400]),
        percentHp: jazz + value('Frontman', [15, 22, 35]) + (counts.Heavenscale >= 2 ? heaven : 0),
        damageAmp:
          jazz +
          value('Virtuosos', [8, 20, 38]) +
          (!front && counts.Choreographer ? [6, 9, 13, 18][counts.Choreographer - 1] * double : 0),
        shield: front && counts.Choreographer ? [150, 225, 375, 550][counts.Choreographer - 1] * double : 0,
        manaRegen: value('Prodigy', [2, 3, 5, 6], 1),
        critChance: value('Renegade', [15, 20, 25, 35]) + (heart.has('Ezreal') ? 10 : 0),
        critPower: value('Renegade', [12, 16, 20, 22]),
        durability: value('Renegade', [0, 0, 0, 10]) + (heart.has('Emblem') ? 3 : 0),
        durabilityCurve: value('Juggernaut', [
          [18, 25],
          [28, 35],
          [35, 48],
        ]),
        classic: counts.Virtuosos && mine.has('Virtuosos'),
        kda: mine.has('KDA') ? counts.KDA : 0,
        trick: value('Trickshot', [0.22, 0.3, 0.3]),
        bounces: value('Trickshot', [1, 1, 2]),
        encore: value('Encore', [0.25, 0.5]),
        edm: !!counts.EDM,
        trueDamage: value('TrueDamage', [0.18, 0.3]),
        collab: value('Collab', [12, 25]),
        spellGuard: counts.RnB ? 0.06 : 0,
        regen: counts.Nunu_UniqueTrait ? 0.008 : 0,
        alone: value('Amumu_UniqueTrait', [[25, 40, 55, 55][slots[i].stars - 1]]),
        mist: mine.has('Gwen_UniqueTrait'),
        courage: mine.has('Garen_UniqueTrait'),
        mount: mine.has('Rell_UniqueTrait'),
        cougar: mine.has('Nidalee_UniqueTrait'),
      };
    });
    return { bonuses, summary: summary.sort((a, b) => b.tier - a.tier) };
  }
  return { revision, skill, lineup, plans, thresholds };
})();
if (typeof module !== 'undefined') module.exports = Set19;
