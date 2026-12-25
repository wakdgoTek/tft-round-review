'use strict';

// Mechanics reviewed against the matching catalog snapshot. Amounts are looked
// up by effect type and occurrence (m2 = second flat magic-damage value).
const Set19 = (() => {
  const revision = '4d2133ad3abc5e9c';
  const skillRevision = 'eb9630d440da2b24';
  const traitRevision = '6a8d8866ce0e357a';
  const combatRevision = 'eb986e76478f37c2';
  const notesRevision = 'dda8ebcd93a118e2';
  // A unit fingerprint alone cannot detect an item-only patch or a season switch.
  function rosterMatches(data) {
    return (
      data?.set === 19 &&
      data.patchAtSync === '19.2' &&
      data.dataVersion === '16.24.1' &&
      data.dataRevision === revision
    );
  }
  function supports(data) {
    return (
      rosterMatches(data) && data.skillRevision === skillRevision && data.traitRevision === traitRevision
    );
  }
  function checks(data, equipment) {
    return [
      {
        key: 'roster',
        name: '기물 능력치',
        ok: rosterMatches(data),
        info: data.complete + '명 · ' + data.patchAtSync,
      },
      {
        key: 'skill',
        name: '스킬·계수',
        ok: data.skillRevision === skillRevision,
        info: '변형 포함 ' + Object.keys(data.skillChecks || {}).length + '개',
      },
      {
        key: 'trait',
        name: '특성·구간',
        ok: data.traitRevision === traitRevision,
        info: '변형 포함 ' + Object.keys(data.traitChecks || {}).length + '개',
      },
      {
        key: 'gear',
        name: '장비·역할',
        ok: equipment === null ? null : equipment === combatRevision,
        info: '능력치·고유 효과',
      },
      {
        key: 'notes',
        name: '패치 노트',
        ok: data.notes?.patch === data.patchAtSync && data.notes?.revision === notesRevision,
        info: '공지 ' + data.notes?.patch,
      },
    ];
  }
  function assess(data, equipment) {
    const basic = (reason) => ({ enabled: false, state: 'basic', text: '기본 전투 · ' + reason });
    if (!data || equipment === null) return { enabled: false, state: 'loading', text: '패치 확인 중' };
    if (!rosterMatches(data)) return basic('기물 데이터와 계산 규칙 불일치');
    if (!data.skillRevision || !data.traitRevision) return basic('스킬·특성 확인 필요');
    if (data.skillRevision !== skillRevision) return basic('스킬·계수 원본 변경');
    if (data.traitRevision !== traitRevision) return basic('특성 구간·효과 변경');
    if (!equipment) return basic('아이템 도감 확인 실패');
    if (equipment !== combatRevision) return basic('장비·역할 데이터와 계산 규칙 불일치');
    if (data.notes?.patch !== data.patchAtSync || data.notes?.revision !== notesRevision)
      return { enabled: true, state: 'saved', text: data.patchAtSync + ' 저장본 · 새 공지 검토 전' };
    return { enabled: true, state: 'ready', text: data.patchAtSync + ' · 스킬·특성 계산 가능' };
  }
  const plans = {
    Gnar: { every: 3, replace: 'p1', stackAS: 0.09 },
    Neeko: { hit: 'm1', hits: 3, killPower: 0.01, uncertain: '이전 전투 누적 주문력 제외' },
    Lillia: { heal: 'h1', area: 'm1', weaken: 5 },
    Varus: { hit: 'p1', splash: 'p2', slow: 4, projectile: true },
    Sett: { heal: 'h1', hit: 'p1', hits: 2, hpBonus: 0.3 },
    Elise: {
      transform: 'h1',
      repeatHeal: 'h2',
      hit: 'm1',
      stun: 1.5,
      aim: 'damage',
      web: true,
      uncertain: '누적 피해 1위 방향의 첫 대상 · 직선 폭 반 칸 가정',
    },
    Olaf: { onHeal: 'h1', revive: true },
    Yunara: { stackShot: 'p1' },
    Zoe: { hit: 'm1', aim: 'far', projectile: true },
    Ziggs: { onHit: 'm1', hit: 'm2', splash: 'm3', projectile: true },
    Katarina: { area: 'm1', hit: 'm2', spin: true, charm: 8 },
    Kennen: { flatReduction: 13, aura: 'm1' },
    Kayn: {
      sweep: 'p1',
      reach: 2,
      uncertain: '대상 방향 2칸 직선 · 빈칸에만 착지 · 폭은 중심선 양옆 반 칸 가정',
    },
    Kobuko: { regen: 'h1', seconds: 8 },
    Taric: { shield: 's1', friendShield: 's1', friends: 1 },
    Gragas: { regen: 'h1', buffShot: 'm1', seconds: 5, kdaBoost: 0.12 },
    Nasus: {
      regen: 'h1',
      allyRegen: 'h2',
      pulse: 'm1',
      radius: 2,
      seconds: 5,
      charmSmaller: true,
      uncertain: '장판은 자신 중심 · 매료는 장판 종료까지 가정',
    },
    Lux: { hit: 'm1', splash: 'm2', limit: 1, deathMana: 8 },
    RenataGlasc: { dot: 'm1', seconds: 15, stacks: 2, spread: 2, charm: 3, lowerStarCharm: 6 },
    Renekton: { grow: 'h1', area: 'p1', centered: true },
    Lucian: { hit: 'p1', hits: 2, projectile: true },
    Lulu: {
      alternateBuff: 'm1',
      allyHealth: 'h1',
      seconds: 5,
      hasteBase: 0.35,
      hasteRatio: [0.45, 0.55, 0.65],
      uncertain: '공격력×공속이 높은 아군 우선 · 공속 선형 감소 · 급성장 종료 시 최대 체력에 맞춰 조정',
    },
    Samira: { hit: 'p1', hits: 10, projectile: true, critCharm: 7 },
    Seraphine_Indie: {
      hit: 'm1',
      chorus: 'm2',
      bursts: 6,
      highNote: 'm3',
      uncertain: '2.5초 음파는 즉시 합산 · 추가 6발은 목표 주변 순서로 분배',
    },
    Annie: { shield: 's1', area: 'm1', flame: 2, burn: 4, uncertain: '불길은 전방 2칸 120도 가정' },
    Ashe: { shots: 6, shot: 'p1', pellets: 3, shotAS: 0.5 },
    Ezreal: { hit: 'p1', splash: 'p2', projectile: true },
    Illaoi: { heal: 'h1', area: 'm1', straight: 2, uncertain: '대상 방향으로 두 칸 투영 · 퀘스트 보상 제외' },
    Jax: { hit: 'm1', spellLeech: 0.2, speed: 0.15, edm: 'm2', beams: 2 },
    Camille: { area: 'p2', switchHit: 'p1', cone: 2, uncertain: '발차기는 전방 120도 · 최대 2칸 가정' },
    Karthus: { hit: 'm1', recast: 0.7 },
    Qiyana: { hit: 'p1', splash: 'p2', radius: 2 },
    Tristana: { area: 'p1', lastHit: 'p2', limit: 3, radius: 4, projectile: true },
    Galio: { shield: 's1', aim: 'damage', hit: 'm1', stun: 1 },
    Draven: { hit: 'p1', zone: 'p2', seconds: 3, projectile: true },
    Malzahar: { hit: 'm1', area: 'm2', bursts: 4, shred: 4 },
    Bard: { area: 'm1', falloff: 0.3, radius: 3, projectile: true },
    Braum: { shield: 's1', area: 'm1', stun: 1, centered: true },
    Briar: {
      heal: 'h1',
      area: 'p1',
      shots: 3,
      shot: 'p2',
      shotAS: 2,
      snack: true,
      reach: 3,
      cleaveShot: 'p2',
      uncertain: '가장 먼 대상 주변 빈칸으로 도약 · 강화 가르기는 대상 인접 1칸 가정',
    },
    Viego: { hit: 'p1', hits: 10, swords: true },
    Senna: { hit: 'p1', marked: 'p2', projectile: true },
    Swain: { transform: 'h1', repeatHeal: 'h2', persistent: 'm1', pulseGain: 'm2' },
    Syndra: { hit: 'm1', splash: 'm2', limit: 1, radius: 8, projectile: true },
    Amumu: { heal: 'h1', area: 'm1', radius: 12, limit: 4, stun: 1.25 },
    Ekko: { heal: 'h1', recover: 0.35, hit: 'm1' },
    Evelynn: {
      hit: 'm1',
      splash: 'm2',
      pierce: 0.35,
      veil: { seconds: 15, allies: 3, guard: 0.5 },
      uncertain: '시작 시 대상 뒤 빈칸으로 이동 · 반원은 전방 2칸 가정',
    },
    Kaisa: { every: 3, bonus: 'p1', pellets: 3, speed: 0.15 },
    KSante: { shield: 's1', hit: 'p1', stun: 1.25 },
    Tibbers: {
      shield: 's1',
      rage: { threshold: 0.3, hp: 300, ad: 1, speed: 2, seconds: 6 },
      uncertain: '분노 1회 · 보너스 선형 감소 · 분노 중 시전하면 공속만 다시 6초',
    },
    Garen: { heal: 'h1', area: 'p1', radius: 2, weaken: 4 },
    Graves: { shots: 2, shot: 'p1', pellets: 5, shotAS: 1.25 },
    Leona: {
      volley: 'm1',
      hits: 7,
      stripMR: 4,
      shield: 's1',
      beamRange: 2,
      uncertain: '주변 2칸에 빛줄기 순차 분배 가정',
    },
    Locke: {
      onHit: 'm1',
      hit: 'm3',
      nails: 'm2',
      nailCount: 3,
      mark: 0.15,
      reach: 4,
      uncertain: '대못은 같은 직선으로 3회 관통 · 매 적중 후 해당 로크의 표식 누적 가정',
    },
    Mel: { volley: 'm1', hits: 30, limit: 3, projectile: true },
    Vayne: {
      shot: 'p1',
      shots: 3,
      trueHealth: 0.015,
      tumble: { guard: 0.4, seconds: 2, cooldown: 4 },
      uncertain: '시전 또는 기본 공격 대상으로 지정될 때 발동 · 인접 빈칸으로 한 칸 이동 가정',
    },
    Shyvana: {
      shield: 's1',
      transformAt: 0.7,
      dragonHit: 'm1',
      dragonHp: 250,
      dragonSpeed: 1.5,
      dragonPeriod: 3,
    },
    Thresh: {
      heal: 'h1',
      drain: [50, 75, 1000],
      limit: 3,
      drainGuard: 0.15,
      drainSeconds: 3,
      charmPeriod: 6,
      distantCharm: 12,
      uncertain: '주변 2칸 흡수 가정 · 각 대상의 최대 체력을 3초간 나눠 이전',
    },
    Ahri: {
      fox: 'm1',
      heart: 'm2',
      projectile: true,
      radius: 2,
      flow: { start: 6, gain: 2, max: 14 },
      uncertain: '시전 후 여우불 증가 · 짝수 번째 강화 · 이동 가속 생략',
    },
    Alune: { hit: 'm1', split: 'm2', radius: 2 },
    Alistar: { heal: 'h1', missingHeal: true, area: 'm1', radius: 3, stun: 1.5 },
    Yasuo: { area: 'p1', third: 'p2', thirdArea: 'p3' },
    Wukong: { heal: 'h1', volley: 'p1', hits: 6, stripMR: 5, stripArmor: 5 },
    Aurora: {
      area: 'm1',
      secondary: 'm2',
      blast: true,
      uncertain: '후방 빈칸에서 가장 많은 적을 지나는 직선 · 즉시 복귀 · 현재 체력순',
    },
    Yone: { adaptive: true, baseAttack: 'p1', volley: 'p2', hits: 10, hit: 'p3' },
    Yorick: { heal: 'h1', area: 'm2', radius: 2, slow: 4 },
    Yuumi: { hit: 'm1', disk: true, projectile: true },
    Xayah: { hit: 'p1', hits: 30, stripArmor: 1, projectile: true },
    Zac: {
      totalHeal: 'h1',
      seconds: 2,
      landing: 'm1',
      chargeGuard: 0.15,
      liftSeconds: 0.5,
      radius: 1,
      uncertain: '2초 뒤 목표 주변에 충돌 · 도약 경로 생략 · 띄우기 0.5초 가정',
    },
    Jhin: {
      violin: 'p1',
      every: 4,
      replace: 'p2',
      violinCharm: 4,
      speedToAD: 0.8,
      finalSequence: 4,
      penetration: 0.4,
      uncertain: '13회째 공격부터 바이올린 유지 · 관통은 기본 공격만 적용',
    },
    Jinx: {
      volley: 'p1',
      projectile: true,
      missiles: true,
      limit: 3,
      uncertain: '미사일 수 미제공 · 보드 아래에서 시전당 발사 수 설정',
    },
    Kayle: { onHit: 'm1', buffAS: 0.8, seconds: 4, finish: 'm2', perAttack: 'm3' },
    Gwen: {
      onHit: 'm1',
      cleave: 'm2',
      area: 'm3',
      split: 'm4',
      snip: 50,
      uncertain: '새 대상에 접근한 뒤 가로 한 줄에 즉시 적용 · 평타 원뿔 2칸',
    },
    Nunu: { manaRegen: 10, roll: 'm1' },
    Nidalee: { form: 'm1', heal: 'h1', hit: 'm2', splash: 'm3' },
    Rell: { shield: 's1', pulse: 'm1', seconds: 4, mounted: 'm2', splitMounted: 'm3' },
    LeeSin: { hit: 'p1', second: 'p2', thirdCombo: 'p3' },
    Mordekaiser: { area: 'm1', radius: 3, slam: 'm2', slamSplash: 'm3' },
    DrMundo: {
      totalHeal: 'h1',
      periodicArea: 'm2',
      radius: 2,
      seconds: 5,
      largeHit: 'm1',
      largeThreshold: 3000,
      largeGrowth: 0.25,
    },
    MissFortune: { ricochet: 'p1', hits: 12, projectile: true },
    Vi: {
      edmHit: true,
      edmLeech: 0.15,
      uncertain: '주먹 연타는 즉시 합산 · 주변 피해는 주 대상 2칸 안에 시전당 한 번 가정',
      shield: 's1',
      shieldTime: 2,
      friendShield: 's2',
      friends: 2,
      hit: 'p1',
      hits: 5,
      splash: 'p2',
      radius: 2,
    },
    Vladimir: {
      vamp: 0.3,
      area: 'm1',
      limit: 3,
      ailmentCharm: true,
      charm: 3,
      fifth: 'm2',
      uncertain: '샹들리에 중심은 가장 가까운 대상 · 구현된 해로운 효과만 매료',
    },
    AkaliKDA: {
      skate: 'p1',
      ignite: 'p2',
      vulnerability: 0.08,
      reach: 12,
      uncertain: '직선 끝까지 질주 가정 · 점화 후에도 페인트 유지',
    },
    Akali_TrueDamage: {
      hit: 'm1',
      split: 'm2',
      radius: 2,
      slash: { tank: 1.5, guard: 0.3, seconds: 0.5 },
      uncertain: '시전 0.5초 가정 · 폭탄은 시전 시 대상 칸 기준으로 분배',
    },
    Aphelios: {
      seconds: 4,
      buffAS: 0.75,
      weapons: 'p1',
      uncertain: '착탄점에서 방사형으로 분열 · 탄환 폭은 양옆 반 칸 가정',
      primaryShot: 'p2',
      fragments: 'p3',
      count: 16,
      limit: 3,
      projectile: true,
    },
    Janna: { area: 'm1', radius: 9, limit: 3, storm: 'm2', projectile: true },
    Zeri: { hit: 'p1', hits: 6, pierce: 0.35 },
    Taliyah: { hit: 'm1', hits: 3, third: 'm2', projectile: true },
    TwistedFate: { shot: 'm1', shots: 5, shotAS: 1, cleaveShot: 'm2' },
    Teemo: {
      poison: 'm1',
      poisonTime: 15,
      spreadHit: 'm2',
      area: 'm3',
      radius: 3,
      distanceFalloff: 0.2,
      projectile: true,
      uncertain: '입소문 지속 시간 갱신 · 좀비 이동 시간 생략',
    },
    Pyke: {
      hit: 'p1',
      splash: 'p2',
      execute: [0.1, 0.1, 0.93],
      uncertain: 'X 범위는 대각선 인접 4칸 가정 · 자동 시전 후 복귀 시간 생략',
    },
    BaronNashor: { split: 'p1', split2: 'm1', radius: 12, stun: 1 },
    Rakan: {
      feathers: 'm1',
      bursts: 8,
      liftRadius: 2,
      liftSeconds: 0.5,
      uncertain: '돌진은 목표 위치 기준 · 본체 띄우기 0.5초 가정',
    },
    Sona: {
      song: 'm1',
      songMana: 'b1',
      songShield: 's1',
      split: 'm2',
      radius: 12,
      stun: 2,
      friendShield: 's2',
      shareShield: true,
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
  // Catalog tooltips use 100% AD/AP and base 1-star HP. Model the separate
  // coefficients from this revision, including the child hits, before mitigation.
  const hybrid = (ad, ap) => ({ ad, ap });
  const scaling = {
    Varus: { p1: hybrid([245, 370, 590], [30, 45, 70]), p2: { from: 'p1', ratio: 0.5 } },
    DrMundo: {
      h1: { hp: [0.12, 0.12, 1], flat: [450, 550, 3000] },
      m1: { hp: [0.03, 0.03, 1], flat: [50, 75, 1000] },
      m2: { hp: [0.01, 0.01, 0.04], ap: [12, 16, 50] },
    },
    Sett: { h1: { hp: 0.04, ap: [200, 210, 220] }, p1: { hp: 0.07 } },
    Olaf: { h1: { hp: 0.01, ap: [12, 16, 25] } },
    Yunara: { p1: hybrid([14, 21, 33], [3, 5, 7]) },
    KSante: { p2: { resists: [0.5, 0.75, 1.2] } },
    Kayn: { p1: hybrid([105, 160, 240], [15, 25, 45]) },
    Kobuko: { h1: { hp: 0.01, ap: [35, 45, 60] } },
    Gragas: { h1: { hp: 0.02, ap: [55, 60, 65] }, m1: { hp: 0.06, ap: [60, 80, 100] } },
    Renekton: { p1: { hp: 0.08, ad: [100, 145, 240] } },
    Lucian: { p1: hybrid([90, 135, 205], [8, 12, 18]) },
    Samira: { p1: hybrid([31, 47, 70], [4, 6, 9]) },
    Ezreal: { p1: hybrid([200, 300, 460], [30, 45, 70]), p2: { from: 'p1', ratio: 0.33 } },
    Camille: { p2: hybrid([195, 290, 475], [60, 90, 135]) },
    Qiyana: { p1: hybrid([210, 315, 475], [30, 45, 70]), p2: { from: 'p1', ratio: 0.5 } },
    Tristana: { p1: hybrid([140, 210, 315], [15, 20, 30]), p2: { from: 'p1', ratio: 2 } },
    Galio: { s1: { hp: 0.1, ap: [300, 350, 550] } },
    Draven: { p2: hybrid([125, 190, 300], [15, 25, 35]) },
    Braum: { s1: { hp: 0.1, ap: [275, 325, 375] } },
    Viego: { p1: hybrid([26, 40, 63], [3, 5, 7]) },
    Senna: { p1: hybrid([175, 265, 450], [25, 35, 60]), p2: { from: 'p1', ratio: 1.5 } },
    Kaisa: { p1: hybrid([35, 53, 85], [6, 9, 15]) },
    Garen: { h1: { hp: 0.12, ap: [375, 435, 1500] } },
    Graves: { p1: hybrid([42, 63, 325], [5, 7, 35]) },
    Yasuo: { p3: hybrid([180, 270, 2000], [30, 45, 200]) },
    Wukong: { h1: { hp: 0.08, ap: [400, 500, 2000] } },
    Yorick: { h1: { hp: 0.08, ap: [475, 565, 1500] } },
    Xayah: { p1: hybrid([23, 35, 150], [3, 5, 16]) },
    Zac: { h1: { hp: 0.12, ap: [475, 525, 1500] } },
    Jhin: { p2: hybrid([80, 120, 744], [14, 21, 104]) },
    Jinx: { p1: hybrid([45, 68, 350], [6, 9, 30]) },
    LeeSin: {
      p1: hybrid([200, 320, 9900], [15, 20, 660]),
      p2: { from: 'p1', ratio: 1.35 },
      p3: { from: 'p1', ratio: 2.25 },
    },
    MissFortune: { p1: hybrid([150, 225, 1337], [15, 25, 908]) },
    AkaliKDA: { p1: hybrid([70, 105, 5000], [10, 15, 999]), p2: { from: 'p1', ratio: 3.25 } },
    Aphelios: { p2: hybrid([315, 475, 8000], [60, 90, 300]), p3: { from: 'p2', ratio: [0.15, 0.15, 1] } },
    Zeri: { p1: hybrid([125, 190, 1000], [30, 45, 500]) },
  };
  // Keep base 100% separate, so a stat multiplier never compounds every tick.
  function outputScale(a, base, amp) {
    const extra = a.gear?.justice || 0;
    return 1 + (base - 1 + extra * (a.hp > a.maxHp * 0.5 ? 2 : 1)) * (1 + (amp || 0));
  }
  function attackScale(a) {
    return outputScale(a, a.adScale + (a.rageAD || 0), a.gear?.adAmp);
  }
  function powerScale(a) {
    return outputScale(a, a.ap + (a.converted || 0), a.gear?.apAmp);
  }
  function amount(a, ref) {
    if (!ref) return 0;
    const formula = a.skill.scaling?.[ref];
    if (!formula) {
      const power = a.skill.adaptive
        ? Math.max(attackScale(a), powerScale(a))
        : ref.startsWith('p')
          ? attackScale(a)
          : powerScale(a);
      return (a.skill.effects[ref] || 0) * power;
    }
    const i = Math.min(3, a.stars) - 1;
    if (formula.from)
      return amount(a, formula.from) * (Array.isArray(formula.ratio) ? formula.ratio[i] : formula.ratio);
    if (formula.resists) return (a.armor + a.mr) * formula.resists[i];
    const health = Array.isArray(formula.hp) ? formula.hp[i] : formula.hp || 0;
    const value =
      (formula.ad?.[i] || 0) * attackScale(a) +
      (formula.ap?.[i] || 0) * powerScale(a) +
      health * a.maxHp +
      (formula.flat?.[i] || 0);
    return value * (1 + (a.skill.kdaBoost || 0) * (a.bonus?.kdaStars || 0));
  }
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
    // The base card omits the two upgraded forms. Values pinned to the same 19.2 revision.
    if (rule.chorus) {
      const rank = Math.min(stars, 3) - 1;
      effects.m2 = [20, 30, 45][rank];
      effects.m3 = [45, 68, 100][rank];
    }
    return { ...rule, effects, scaling: scaling[key(unit.id)] };
  }
  const copyRules = { hp: 0.5, damage: 0.3, kinds: new Set(['normal', 'radiant', 'emblem']) };
  // The published tooltip has a '?' for the reduction. Keep this an explicit
  // per-team scenario, not an inferred patch constant.
  const edmLosses = Object.freeze({
    0: '0% · 감쇠 생략',
    10: '10%씩 감소',
    20: '20%씩 감소',
    30: '30%씩 감소',
    50: '50%씩 감소',
  });
  const indieForms = { base: '인디 · 0명', rising: '떠오르는 별 · 1~3명', superstar: '슈퍼스타 · 4명 이상' };
  const classic = { amp: [8, 20, 38], interval: 6, ampPerStep: 1, penalty: 0.1, rose: 0.08, recruit: 0.15 };
  const record = { hp: 25, amp: 5, maxKills: 999 };
  // Only the five variants present in the reviewed roster are eligible.
  const bands = {
    none: '미지정',
    Heartsteel: 'HEARTSTEEL',
    KDA: 'K/DA',
    IonicSpark: 'Ionic Spark',
    Pentakill: '펜타킬',
    TrueDamage: 'True Damage',
  };
  // 19.2 cumulative channel values in tenths of one percentage point.
  // See README for the patch notes and cumulative vs. marginal value checks.
  const mixer = (() => {
    const curves = {
      mixHp: [0, 18, 36, 52, 68, 84, 100, 116, 132, 146, 160],
      mixAd: [0, 35, 70, 102, 134, 162, 190, 215, 240, 260, 280],
      mixAp: [0, 32, 64, 94, 124, 149, 174, 197, 220, 240, 260],
      mixGold: [0, 30, 60, 86, 112, 136, 158, 180, 202, 222, 242],
    };
    const channels = Object.keys(curves);
    const limit = 10;
    const budgets = [0, 10, 16, 18];
    const presets = ['balanced', 'attack', 'magic', 'economy'];
    function resolve(tier, requested = {}) {
      const budget = budgets[tier] || 0;
      const supplied = channels.some((k) => Object.hasOwn(requested, k));
      const mode = presets.includes(requested.mixMode)
        ? requested.mixMode
        : supplied || requested.mixMode === 'manual'
          ? 'manual'
          : 'balanced';
      const stage = requested.mixStage === 5 ? 5 : 2;
      const fields = { mixMode: mode, mixStage: stage };
      const full = {},
        shared = {};
      const boost = tier === 3 ? 1.5 : 1;
      let left = budget;
      const focus = { attack: 'mixAd', magic: 'mixAp', economy: 'mixGold' }[mode];
      const core = Math.floor(budget / 3);
      for (const [i, k] of channels.entries()) {
        let n = requested[k];
        if (mode === 'balanced') n = i === 3 ? 0 : core + Number(i < budget % 3);
        if (focus)
          n = k === focus ? Math.min(limit, budget) : k === 'mixHp' ? Math.max(0, budget - limit) : 0;
        fields[k] = Number.isInteger(n) && n >= 0 ? Math.min(n, limit, left) : 0;
        left -= fields[k];
        full[k] = (curves[k][fields[k]] * boost) / 10;
        shared[k] = full[k] / 2;
      }
      return { tier, budget, left, boost, fields, full, shared };
    }
    function adjust(current, key, value) {
      if (
        !channels.includes(key) ||
        !Number.isInteger(value) ||
        value < 0 ||
        value > limit ||
        value === current.fields[key]
      )
        return current;
      const fields = { ...current.fields, mixMode: 'manual' };
      const rest = channels.filter((k) => k !== key);
      // Drag events use the same pre-drag mix so pointer speed cannot affect the result.
      for (let spill = value - fields[key] - current.left; spill > 0; spill--) {
        const largest = rest.reduce((best, k) => (fields[k] > fields[best] ? k : best));
        if (!fields[largest]) break;
        fields[largest]--;
      }
      fields[key] = value;
      return resolve(current.tier, fields);
    }
    return { channels, limit, presets, resolve, adjust };
  })();
  // Infernal Idol uses its own stage and Rock star scaling. Keep it out
  // of the champion catalog, unit cap, trait count and ordinary star multipliers.
  const idolId = 'HexNote_InfernalIdol';
  const rock = {
    hpByStage: [
      [0.75, 1.35, 2.4, 3.05, 3.75],
      [1, 1.45, 2.6, 3.85, 5.25],
      [0.8, 1.7, 3.3, 5, 6.5],
      [1.2, 3.25, 4.75, 7.5, 8.5],
    ],
    ad: [40, 60, 110, 175],
    slam: [50, 75, 115, 175],
    restore: [30, 50, 85, 120],
    beam: [0, 0, 450, 650],
    heal: [0, 0, 200, 275],
    guardSeconds: 1,
    sustain: 0.1,
    repeat: 0.18,
    period: 3,
    targets: 2,
    decay: 0.6,
  };

  function makeIdol(tier, stars, stage, cell) {
    const index = tier - 1;
    // Integer hundredths keep half-HP breakpoints stable across platforms.
    const hp = Math.round((350 * (35 * stars + Math.round(100 * rock.hpByStage[index][stage - 2]))) / 100);
    const stats = {
      hp,
      ad: rock.ad[index],
      as: 0.7,
      armor: 60,
      mr: 60,
      range: 1,
      startMana: tier >= 3 ? 30 : 0,
      maxMana: tier >= 3 ? 80 : 0,
    };
    const skill = {
      idol: true,
      effects: { p1: rock.slam[index], h1: rock.restore[index], m1: rock.beam[index], h2: rock.heal[index] },
      uncertain:
        '강타는 칸 중심 기준' +
        (tier >= 3 ? ' · 광선은 관통 시 피해 40%씩 감소 가정' : '') +
        (tier === 4 ? ' · 탄환은 총 18% 분배' : ''),
    };
    const [row, column] = cell.split('/').map(Number);
    return {
      row,
      column,
      stars: 1,
      equipment: [],
      role: 'HybridTank',
      unit: { id: idolId, label: '지옥의 우상', stats, traits: [] },
      idol: { tier, stars, stage, skill },
    };
  }
  function placeIdol(choices, requested, occupied, taken) {
    const stage = requested.rockStage;
    choices.rockStage = Number.isInteger(stage) && stage >= 2 && stage <= 6 ? stage : 4;
    const available = (cell) => !occupied.has(cell) && !taken.has(cell);
    const pos = requested.idol;
    if (pos === '' || (typeof pos === 'string' && /^[1-4]\/[1-7]$/.test(pos) && available(pos))) {
      choices.idol = pos;
      return;
    }
    for (let r = 1; r <= 4; r++)
      for (const c of [4, 3, 5, 2, 6, 1, 7]) {
        const cell = r + '/' + c;
        if (available(cell)) {
          choices.idol = cell;
          return;
        }
      }
    choices.idol = '';
  }
  const trueDamage = {
    percent: [18, 30],
    perKill: [2, 4],
    win: [15, 20],
    onLoss: (previousLosses) => 22 + 4 * previousLosses,
    onWin: (balance) => -balance / 10,
    health: [0, 2],
    xp: [0, 2],
    assistsPerHeal: 4,
  };
  const recordSides = { A: 'A면 · 추가 고정 피해', B: 'B면 · 연패 블링' };
  const favorites = {
    Sett: { text: '4초마다 최대 체력 4~8% 회복', skill: { heartRegen: 0.04 } },
    KSante: { text: '방어력·마법 저항력 +25 · 기본 공격 추가 피해', skill: { defenseHit: 'p2' } },
    Ezreal: { text: '폭발 피해 +25% · 3회마다 반경 2칸', skill: { explosion: 1.25 } },
    Yone: { text: '연속 타격 2회 추가 · 스킬 방어력 30% 무시', skill: { hits: 12, pierce: 0.3 } },
    Kayn: {
      text: '체력 70% 이하에서 한 번 0.5초간 대상 지정 제외 가정 · 이후 추가 마법 피해 35%',
      skill: { shadow: 0.35, shadowSeconds: 0.5 },
    },
    Alune: { text: '주 대상에게 추가 투사체 5발', skill: { extraVolley: 'm3' } },
    Aphelios: { text: '투척 무기 5개로 시작', skill: { startWeapons: 5 } },
    Sona: { text: '마나 재생 +2', skill: { manaRegen: 2 } },
    Emblem: { text: 'HEARTSTEEL 추가 효과 125% 적용' },
  };
  // Spell-only experiments must remain available with trait effects disabled.
  // This is a bounded sensitivity test, not a guessed attack-speed formula.
  const missileCounts = Object.freeze(
    Object.fromEntries(
      Array.from({ length: 32 }, (_, i) => [String(i + 1), i === 0 ? '1발 · 기본값' : i + 1 + '발']),
    ),
  );
  function missileChoice(value) {
    return typeof value === 'string' && Object.hasOwn(missileCounts, value) ? value : '1';
  }
  const moveRanges = Object.freeze({ 0: '이동 끄기', 1: '최대 1칸', 2: '최대 2칸 · 기본값', 3: '최대 3칸' });
  const fragmentModes = Object.freeze({ shared: '총 16발 분배', each: '대상마다 16발', off: '분열 끄기' });
  const fragmentChoice = (v) => (typeof v === 'string' && Object.hasOwn(fragmentModes, v) ? v : 'shared');
  const spellSettings = Object.freeze(['missiles', 'blinkRange', 'dashRange', 'fragments']);
  const rangeChoice = (value) =>
    typeof value === 'string' && Object.hasOwn(moveRanges, value) ? value : '2';
  function spellChoices(slots, requested = {}) {
    const units = new Set(slots.map((s) => key(s.unit.id)));
    const result = {};
    if (units.has('Viego')) result.takedowns = Number.isInteger(requested.takedowns) &&
      requested.takedowns>=0 && requested.takedowns<=historyLimits.takedowns ? requested.takedowns : 0;
    if (units.has('Aphelios')) result.fragments = fragmentChoice(requested.fragments);
    if (units.has('Jinx')) result.missiles = missileChoice(requested.missiles);
    if (units.has('Aurora')) result.blinkRange = rangeChoice(requested.blinkRange);
    if (units.has('Gwen')) result.dashRange = rangeChoice(requested.dashRange);
    return result;
  }
  function battleSkill(skill, bonus, choices) {
    if (skill?.swords) return {...skill,hits:skill.hits+Math.floor((choices?.takedowns||0)/8),
      uncertain:'입력한 교전 전 처치 관여 기준 · 검 적중 지연과 전투 중 증가 제외'};
    if (skill?.snip || skill?.blast) {
      const range = rangeChoice(choices?.[skill.snip ? 'dashRange' : 'blinkRange']);
      return {
        ...skill,
        moveRange: Number(range),
        uncertain:
          (skill.snip ? '돌진' : '점멸') + ' 거리 가정 · ' + moveRanges[range] + ' · ' + skill.uncertain,
      };
    }
    if (skill?.missiles) {
      const hits = Number(missileChoice(choices?.missiles));
      return {
        ...skill,
        hits,
        uncertain: '공속별 발사 수 미제공 · 시전마다 ' + hits + '발을 가까운 적 최대 3명에게 분배 가정',
      };
    }
    const upgrade = favorites[bonus.favorite]?.skill;
    const selected = skill && upgrade ? { ...skill, ...upgrade } : skill;
    if (skill?.fragments) {
      const mode = fragmentChoice(choices?.fragments);
      return { ...selected, fragmentMode: mode, uncertain: fragmentModes[mode] + ' · ' + skill.uncertain };
    }
    return selected;
  }
  const hypeFactors = [0, 1, 1.5, 2.5, 3];
  const highScores = [50000, 80000, 125000, 175000, 275000, 500000, 700000, 1000000];
  const historyLimits = {
    takedowns: 999,
    bling: 99999,
    losses: 99,
    freestyle: trueDamage.assistsPerHeal - 1,
    hype: 99999,
    score: 9999999,
    recordKills: record.maxKills,
  };
  const nextScore = (score) => highScores.find((goal) => goal > score) ?? null;
  const kobukoHealth = (hype) => hype * 0.75;
  const modeled = {
    Teemo_UniqueTrait: '전투 후 추정 · 하이퍼팝 기물별로 가한 피해와 받은 피해 각각 2,500마다 추가 열광 1',
    MissFortune_UniqueTrait: '전투 후 추정 · 미스 포츈 피해 3배로 합산 · 보상 제외',
    Sona_UniqueTrait: '밴드 선택 · 추가 공격력·공격 속도를 주문력으로 1 대 1 전환 가정',
    DrMundo_UniqueTrait:
      '계약 기물 피해 증폭 +5% · 처치당 가장 강한 문도 박사 체력 +25 · 이전 누적 처치 직접 입력',
    Seraphine_IndieTrait:
      '누적 3성 승급 인원 직접 선택 · 추가 음파 6발과 전체 고음 단계별 적용 · 전투 후 보상 제외',
    Rakan_UniqueTrait:
      '분신 최대 2명 · 본체 체력 50% · 피해 30% · 완성·찬란·상징 복제 · 빈칸 자동 배치 후 조정 가능',
    Arcanist: '주문력',
    Malzahar_UniqueTrait: '보유 악기당 아군 주문력 +3% · 말자하는 2배',
    Manager: '지정한 시작 칸에 공격력·주문력 +6% · 5초마다 중첩 가정',
    OceanSong: '악기 인접 아군 3초마다 체력 2% 회복 · 비치 팝은 공속·마나 추가',
    Bodyguard: '경호대 생존 중 방어력·마저',
    Choreographer: '앞줄 보호막·뒷줄 피해 증폭',
    Frontman: '체력·첫 시전 강화',
    GlitterBomb: '체력·공속 · 별 등급과 처치 관여로 전투 후 열광 추정',
    Hitmaker: '장비 수에 따른 공격력',
    DemonVision: '지옥의 우상 · 락 별 합계와 스테이지로 기본 체력 계산',
    Illbeats: '데시벨을 체력·공격력·주문력·골드에 배분 · 다른 아군은 50%',
    IonicSpark: '체력 · 4초마다 선물 가정 · 전투 밖 보상과 무대 난입 제외',
    Jazz: '활성 특성당 체력·피해 증폭',
    Juggernaut: '잃은 체력에 따른 내구력',
    KDA: '별 합계 · 마나·보호막·공속',
    Mosher: '잃은 체력에 따른 공속·흡혈',
    Pentakill: '공격력·주문력',
    Prodigy: '마나 재생',
    Renegade: '치명타 확률·배율',
    Swiftstriker: '공속 중첩',
    Trickshot: '도탄',
    Virtuosos: '피해 증폭 · 매료 6초당 +1% · 매료된 적의 피해 감소',
    Encore: '추가 투사체',
    Heartsteel: '멤버별 아군 보너스 · 3명부터 최애 1명 · 5명부터 2명',
    Amumu_UniqueTrait: '단독 배치 방어력·마저',
    Garen_UniqueTrait: '위기 보호막',
    Nunu_UniqueTrait: '매초 체력 0.8% 회복 · 5회 시전 후 공속 +125%',
    Alistar_UniqueTrait: '시작 추가 체력 450 초과 시 내구력 +15%',
    TwistedFate_UniqueTrait: '가장 가까운 아군과 공속 +15% · 화상·상처',
    Janna_UniqueTrait: '전방 같은 열의 적을 공중에 띄움 · 경로 근사',
    BaronNashor_UniqueTrait: '저지 불가 · 첫 시전 시 적 능력치 5% 흡수',
    Zeri_UniqueTrait: '첫 피해 대상의 공격력 8% 흡수',
    Gwen_UniqueTrait: '초반 안개',
    RnB: '스킬 피해 감소',
    EDM: '잭스 관통 광선 최대 2줄 · 바이 6타 및 스킬 피해 15% 회복',
    Collab: '8회 피해 후 공격력·주문력',
    Heavenscale: '배치 인원 기준 레벨 추정',
    TrueDamage: '레코드 면 선택 · 프리즘과 보상 교환 제외',
    Akali_TrueDamage_UniqueTrait: '전투 후 추정 · B면에서 처치 관여 4회당 플레이어 체력 +1 · A면 골드 미확인',
    Nidalee_UniqueTrait: '체력에 따른 형태',
    Rell_UniqueTrait: '기마 전환',
  };
  const emblems = new Map(Object.keys(thresholds).map((k) => [k.toLowerCase(), k]));
  // External board choices are not inferred from an imported screenshot.
  // Resolve the requested settings once, before starting the simulation trials.
  const giftModes = Object.freeze({
    refresh: '최근 1회만 유지',
    stack: '받을 때마다 누적',
    off: '체력만 적용',
  });
  const gifts = Object.freeze({ period: 4, health: 0.02, speed: 0.07, power: 0.25 });
  function resolveChoices(slots, counts, requested, source, reserved) {
    const choices = {};
    const occupied = new Set([...reserved, ...slots.map((s) => s.row + '/' + s.column)]);
    if (counts.IonicSpark)
      choices.gifts =
        typeof requested.gifts === 'string' && Object.hasOwn(giftModes, requested.gifts)
          ? requested.gifts
          : 'refresh';
    if (counts.EDM && slots.some((s) => key(s.unit.id) === 'Jax')) {
      const value = requested.edmLoss;
      choices.edmLoss = typeof value === 'string' && Object.hasOwn(edmLosses, value) ? value : '0';
    }
    if (counts.Malzahar_UniqueTrait) {
      const n = requested.instruments;
      choices.instruments = Number.isInteger(n) && n >= 0 && n <= 5 ? n : 0;
    }
    function historyValue(name) {
      const n = requested[name];
      choices[name] = Number.isInteger(n) && n >= 0 && n <= historyLimits[name] ? n : 0;
    }
    if (counts.TrueDamage) {
      choices.side = requested.side === 'B' ? 'B' : 'A';
      historyValue('bling');
      if (choices.side === 'B') {
        historyValue('losses');
        if (counts.Akali_TrueDamage_UniqueTrait) historyValue('freestyle');
      }
    }
    if (counts.DrMundo_UniqueTrait) historyValue('recordKills');
    if (counts.GlitterBomb || counts.Teemo_UniqueTrait || slots.some((s) => key(s.unit.id) === 'Kobuko'))
      historyValue('hype');
    if (counts.MissFortune_UniqueTrait) historyValue('score');
    if (counts.Manager) choices.spotlight = occupied.has(requested.spotlight) ? requested.spotlight : '';
    const taken = new Set();
    if (counts.OceanSong) {
      for (let i = 1; i <= Math.min(counts.OceanSong, 2); i++) {
        const key = 'beach' + i,
          cell = requested[key];
        choices[key] =
          typeof cell === 'string' && /^[1-4]\/[1-7]$/.test(cell) && !occupied.has(cell) && !taken.has(cell)
            ? cell
            : '';
        taken.add(choices[key]);
      }
    }
    if (counts.Seraphine_IndieTrait) {
      choices.indie =
        typeof requested.indie === 'string' && Object.hasOwn(indieForms, requested.indie)
          ? requested.indie
          : 'base';
    }
    if (source) {
      // Keep manual choices (including an explicit empty slot) ahead of automatic placement.
      const cells = [];
      for (let row = 1; row <= 4; row++)
        for (let col = 1; col <= 7; col++) {
          const pos = row + '/' + col;
          if (!occupied.has(pos) && !taken.has(pos))
            cells.push({ pos, d: Math.abs(row - source.row) + Math.abs(col - source.column) });
        }
      cells.sort((a, b) => a.d - b.d);
      const keys = ['clone1', 'clone2'];
      for (const k of keys) {
        const pos = requested[k];
        if (pos === '' || (cells.some((c) => c.pos === pos) && !taken.has(pos))) {
          choices[k] = pos;
          taken.add(pos);
        } else choices[k] = null;
      }
      for (const k of keys)
        if (choices[k] === null) {
          choices[k] = cells.find((c) => !taken.has(c.pos))?.pos || '';
          taken.add(choices[k]);
        }
    }
    if (counts.DemonVision) placeIdol(choices, requested, occupied, taken);
    return choices;
  }
  function lineup(slots, requested = {}, reserved = []) {
    const band =
      typeof requested.band === 'string' && Object.hasOwn(bands, requested.band) ? requested.band : 'none';
    const side = requested.side === 'B' ? 'B' : 'A';
    const ids = new Set(),
      counts = {},
      members = [],
      heart = new Set();
    for (const { unit, stars, equipment = [] } of slots) {
      const traits = new Set(unit.traits.map(key));
      if (traits.has('Sona_UniqueTrait') && band !== 'none') traits.add(band);
      for (const item of equipment) {
        if (!item.id?.endsWith('_Emblem')) continue;
        const t = emblems.get(key(item.id).replace('_Emblem', '').toLowerCase());
        if (t) traits.add(t);
        if (t === 'Heartsteel') heart.add('Emblem');
      }
      members.push(traits);
      if (traits.has('Heartsteel') && (key(unit.id) !== 'Sona' || band === 'Heartsteel'))
        heart.add(key(unit.id));
    }
    const summary = [];
    let rockStars = 0;
    for (const [k, [name, steps]] of Object.entries(thresholds)) {
      // Duplicate units grant their strongest star value once per trait.
      const unique = new Map();
      slots.forEach(({ unit, stars }, i) => {
        if (members[i].has(k)) unique.set(unit.id, Math.max(unique.get(unit.id) || 0, stars));
      });
      if (!unique.size) continue;
      const count = k === 'KDA' ? [...unique.values()].reduce((a, b) => a + b, 0) : unique.size;
      if (k === 'DemonVision') rockStars = [...unique.values()].reduce((a, b) => a + b, 0);
      const tier = steps.filter((n) => count >= n).length;
      if (tier) ids.add(k);
      counts[k] = tier;
      let effect = modeled[k] || '단계만 계산';
      if (k === 'Sona_UniqueTrait') effect = bands[band] + ' · ' + effect;
      if (k === 'Heartsteel' && tier === 4) effect += ' · 멤버 보너스 140% 추가 가정';
      if (k === 'TrueDamage' && tier)
        effect =
          recordSides[side] +
          (side === 'A' ? ' +' + trueDamage.percent[tier - 1] + '%' : ' · 추가 고정 피해 없음');
      if (k === 'KDA' && tier === 7) effect += ' · 멤버 4성 승천';
      if (k === 'RnB' && tier === 2)
        effect = '스킬 피해 -6% · 멜 피해 70% 전가 · 멜이 가한 피해의 25%만큼 렐 회복';
      if (k === 'Prodigy' && tier === 4) effect = '마나 재생 · 스킬 피해의 10%로 아군 회복';
      if (k === 'Manager' && tier >= 2) effect += ' · 마나 +8';
      if (k === 'OceanSong' && tier === 3) effect += ' · 10초마다 비치 팝 체력 20%·마나 30';
      const postcombat =
        k === 'Akali_TrueDamage_UniqueTrait' || k === 'MissFortune_UniqueTrait' || k === 'Teemo_UniqueTrait';
      summary.push({ name, count, tier, next: steps[tier], effect, postcombat });
    }
    if (counts.Akali_TrueDamage_UniqueTrait && !(counts.TrueDamage && side === 'B')) {
      const info = summary.find((t) => t.name === thresholds.Akali_TrueDamage_UniqueTrait[0]);
      info.inactiveReason = 'B면 필요';
    }
    const active = [...ids].filter((k) => !k.includes('Trait')).length;
    const stars = slots
      .map((s, i) => [i, s])
      .filter(([i]) => members[i].has('Hitmaker'))
      .sort(([, a], [, b]) => (b.equipment?.length || 0) - (a.equipment?.length || 0) || b.stars - a.stars)
      .slice(0, counts.Hitmaker || 0)
      .map(([i]) => i);
    // Resolve duplicates once. Star rank, equipment count and then board
    // placement form the model's deterministic strongest-copy tie break.
    const strongest = new Map();
    const ranked = slots
      .map((s, i) => ({ s, i }))
      .sort(
        ({ s: a }, { s: b }) =>
          b.stars - a.stars ||
          (b.equipment?.length || 0) - (a.equipment?.length || 0) ||
          a.row - b.row ||
          a.column - b.column,
      );
    ranked.forEach(({ s, i }) => {
      if (!strongest.has(s.unit.id)) strongest.set(s.unit.id, i);
    });
    // Summons inherit membership but do not increase trait thresholds or board counts.
    const boardSize = slots.length;
    const kdaStars = slots.filter(
      (slot, i) => members[i].has('KDA') && (slot.stars >= 3 || counts.KDA === 7),
    ).length;
    const sourceIndex = slots.findIndex(
      (s, i) => members[i].has('Rakan_UniqueTrait') && strongest.get(s.unit.id) === i,
    );
    const source = slots[sourceIndex];
    const choices = resolveChoices(slots, counts, requested, source, reserved);
    const mix = counts.Illbeats ? mixer.resolve(counts.Illbeats, requested) : null;
    if (mix) Object.assign(choices, mix.fields);
    if (counts.Sona_UniqueTrait) choices.band = band;
    // An emblem can belong to a weaker duplicate. Choose the strongest eligible
    // copy for each distinct champion, without changing the underlying board.
    const artists = new Map();
    if (counts.Heartsteel >= 2) {
      for (const { i, s } of ranked) {
        const id = s.unit.id;
        if (artists.has(id) || !members[i].has('Heartsteel')) continue;
        const type =
          Object.hasOwn(favorites, key(id)) &&
          (s.unit.traits.map(key).includes('Heartsteel') || (key(id) === 'Sona' && band === 'Heartsteel'))
            ? key(id)
            : 'Emblem';
        artists.set(id, { id, index: i, type, label: s.unit.label, text: favorites[type].text });
      }
      for (let n = 1; n <= Math.min(counts.Heartsteel - 1, 2); n++) {
        const k = 'favorite' + n,
          id = requested[k];
        choices[k] = artists.has(id) && id !== choices.favorite1 ? id : '';
      }
    }
    const beachCells = [choices.beach1, choices.beach2].filter(Boolean);
    const copies = [];
    for (const cloneNumber of [1, 2]) {
      const pos = choices['clone' + cloneNumber];
      if (!pos) continue;
      const [row, column] = pos.split('/').map(Number);
      copies.push({
        ...source,
        row,
        column,
        cloneNumber,
        cloneOf: sourceIndex,
        equipment: (source.equipment || []).filter((item) => copyRules.kinds.has(item.kind)),
      });
      members.push(members[sourceIndex]);
    }
    const summons = [...copies];
    const idol = choices.idol
      ? makeIdol(counts.DemonVision, rockStars, choices.rockStage, choices.idol)
      : null;
    if (counts.DemonVision) {
      const info = summary.find((t) => t.name === thresholds.DemonVision[0]);
      if (idol) {
        members.push(new Set());
        summons.push(idol);
        info.effect = '지옥의 우상 · 락 별 합계 ' + rockStars + ' · 기본 체력 ' + idol.unit.stats.hp;
        if (counts.DemonVision >= 2) info.effect += ' · 락 피해의 10% 회복';
        if (counts.DemonVision >= 3) info.effect += ' · 관통 광선';
        if (counts.DemonVision === 4) info.effect += ' · 3초마다 탄환';
      } else {
        info.inactiveReason = '우상 미배치';
        info.effect = '우상을 넣으려면 빈칸을 선택하세요.';
      }
    }
    slots = slots.concat(summons);
    const bonuses = members.map((mine, i) => {
      const value = (k, tiers, team = 0) => (counts[k] ? (mine.has(k) ? tiers[counts[k] - 1] : team) : 0);
      const first = strongest.get(slots[i].unit.id) === i;
      const mixMember = mine.has('Illbeats');
      const mixStats = mix && (mixMember ? mix.full : mix.shared);
      const composer = (choices.instruments || 0) * (mine.has('Malzahar_UniqueTrait') ? 6 : 3);
      const hypeHp = first && key(slots[i].unit.id) === 'Kobuko' ? kobukoHealth(choices.hype) : 0;
      const mogul = first && mine.has('DrMundo_UniqueTrait');
      const contracted = !!counts.DrMundo_UniqueTrait && i < boardSize && slots[i].contract === true;
      const front = slots[i].row <= 2;
      const jazz = counts.Jazz
        ? (counts.Jazz === 1 ? 1 : 1.5) * active * (counts.Jazz === 3 && mine.has('Jazz') ? 1.5 : 1)
        : 0;
      const id = slots[i].unit.id;
      const artist = artists.get(id);
      const favorite =
        artist?.index === i && (choices.favorite1 === id || choices.favorite2 === id) ? artist.type : null;
      const heartScale =
        (counts.Heartsteel === 4 && mine.has('Heartsteel') ? 2.4 : 1) * (favorite === 'Emblem' ? 1.25 : 1);
      const gift = (name, n) => (heart.has(name) ? n * heartScale : 0);
      const heartDef = gift('KSante', 8) + (favorite === 'KSante' ? 25 : 0);
      const heaven = value('Heavenscale', [2, 2, 2]) * Math.min(11, boardSize);
      const penta = value('Pentakill', [15, 35, 40]);
      const double = mine.has('Choreographer') ? 2 : 1;
      const body = value('Bodyguard', [22, 55, 105], 15);
      const hit = stars.includes(i) ? value('Hitmaker', [20, 45]) : value('Hitmaker', [12, 12]);
      return {
        producer: mine.has('Sona_UniqueTrait') ? band : null,
        favorite,
        supportPower: gift('Sona', 0.05),
        hypeHp,
        freestyle: first && choices.freestyle !== undefined && mine.has('Akali_TrueDamage_UniqueTrait'),
        hyperpop: mine.has('GlitterBomb') && i < boardSize,
        triple: mine.has('MissFortune_UniqueTrait'),
        mogul,
        contracted,
        kdaStars,
        recordHp: mogul ? choices.recordKills * record.hp : 0,
        idol: slots[i].idol,
        rockMember: !!idol && i < boardSize && mine.has('DemonVision'),
        clone: slots[i].cloneNumber ? { source: sourceIndex, damage: copyRules.damage } : null,
        indie: mine.has('Seraphine_IndieTrait') ? choices.indie : null,
        guard: mine.has('Bodyguard'),
        body,
        frontGrowth: value('Frontman', [10, 18, 25]),
        mixMember: !!mix && mixMember,
        mixGold: mixStats?.mixGold || 0,
        attackDamage:
          (slots[i].idol ? rockStars * 10 : 0) +
          (mixStats?.mixAd || 0) +
          penta +
          heaven +
          hit +
          gift('Kayn', 7),
        composer,
        spotlight: choices.spotlight === slots[i].row + '/' + slots[i].column ? counts.Manager : 0,
        beachCells: beachCells.length ? beachCells : null,
        beachTier: mine.has('OceanSong') ? counts.OceanSong : 0,
        abilityPower:
          (slots[i].idol ? rockStars * 10 : 0) +
          (mixStats?.mixAp || 0) +
          composer +
          penta +
          heaven +
          value('Arcanist', [25, 50, 80], counts.Arcanist === 1 ? 12 : counts.Arcanist === 2 ? 18 : 35) +
          gift('Alune', 7),
        armor: heartDef + heaven,
        magicResist: heartDef + heaven,
        attackSpeed:
          value('GlitterBomb', [10, 15, 20, 33]) + gift('Aphelios', 6) + (counts.Swiftstriker ? 10 : 0),
        swift: value('Swiftstriker', [5, 8, 15, 22]),
        mosh: value('Mosher', [20, 35, 55]),
        vamp: value('Mosher', [8, 10, 12]),
        omnivamp: gift('Yone', 5),
        health:
          hypeHp +
          (mogul ? choices.recordKills * record.hp : 0) +
          gift('Sett', 75) +
          (counts.Frontman ? 100 : 0) +
          value('GlitterBomb', [100, 150, 200, 350]) +
          value('IonicSpark', [100, 225, 400, 400]),
        percentHp:
          (mixStats?.mixHp || 0) +
          jazz +
          value('Frontman', [15, 22, 35]) +
          (counts.Heavenscale >= 2 ? heaven : 0),
        damageAmp:
          (contracted ? record.amp : 0) +
          jazz +
          value('Virtuosos', classic.amp) +
          (!front && counts.Choreographer ? [6, 9, 13, 18][counts.Choreographer - 1] * double : 0),
        shield: front && counts.Choreographer ? [150, 225, 375, 550][counts.Choreographer - 1] * double : 0,
        manaRegen: value('Prodigy', [2, 3, 5, 6], 1),
        critChance: value('Renegade', [15, 20, 25, 35]) + gift('Ezreal', 10),
        critPower: value('Renegade', [12, 16, 20, 22]),
        durability: value('Renegade', [0, 0, 0, 10]) + gift('Emblem', 3),
        durabilityCurve: value('Juggernaut', [
          [18, 25],
          [28, 35],
          [35, 48],
        ]),
        classic: mine.has('Virtuosos') ? counts.Virtuosos || 0 : 0,
        kda: mine.has('KDA') ? counts.KDA : 0,
        ascend: mine.has('KDA') && counts.KDA === 7 && slots[i].stars < 4,
        trick: value('Trickshot', [0.22, 0.3, 0.3]),
        bounces: value('Trickshot', [1, 1, 2]),
        encore: value('Encore', [0.25, 0.5]),
        gifts:
          mine.has('IonicSpark') && choices.gifts && choices.gifts !== 'off'
            ? {
                stack: choices.gifts === 'stack',
                stat:
                  counts.IonicSpark >= 2 ? (/^Attack/.test(slots[i].role || '') ? 'adScale' : 'ap') : null,
              }
            : null,
        edm: !!counts.EDM,
        edmLoss: Number(choices.edmLoss || 0) / 100,
        trueDamage: side === 'A' ? value('TrueDamage', trueDamage.percent) / 100 : 0,
        collab: value('Collab', [12, 25]),
        spellGuard: counts.RnB ? 0.06 : 0,
        regen: counts.Nunu_UniqueTrait ? 0.008 : 0,
        alone: value('Amumu_UniqueTrait', [[25, 40, 55, 55][slots[i].stars - 1]]),
        mist: first && mine.has('Gwen_UniqueTrait'),
        tornado: first && mine.has('Janna_UniqueTrait') ? [1.25, 1.75, 99, 99][slots[i].stars - 1] : 0,
        country: first && mine.has('Alistar_UniqueTrait'),
        tango: first && mine.has('TwistedFate_UniqueTrait'),
        bat: first && mine.has('Zeri_UniqueTrait'),
        disco: first && mine.has('Nunu_UniqueTrait'),
        unstoppable: mine.has('BaronNashor_UniqueTrait'),
        soul: counts.RnB === 2 && first && key(slots[i].unit.id) === 'Mel',
        soulTank: counts.RnB === 2 && first && key(slots[i].unit.id) === 'Rell',
        prodigyHeal: counts.Prodigy === 4 && mine.has('Prodigy'),
        courage: mine.has('Garen_UniqueTrait'),
        mount: mine.has('Rell_UniqueTrait'),
        cougar: mine.has('Nidalee_UniqueTrait'),
      };
    });
    return {
      choices,
      mix,
      progress: {
        classicTier: counts.Virtuosos || 0,
        recordTier: counts.TrueDamage || 0,
        hypeTier: counts.GlitterBomb || 0,
        extra: !!counts.Teemo_UniqueTrait,
        score: !!counts.MissFortune_UniqueTrait,
      },
      artists: [...artists.values()],
      copies,
      summons,
      idol,
      bonuses,
      summary: summary.sort((a, b) => b.tier - a.tier),
    };
  }
  // These hooks mutate trial actors only. Bonus profiles are shared by 20 trials.
  function setup(team, enemies, distance) {
    if (team.some((a) => a.skill?.rage)) {
      const leader = team
        .filter((a) => a.skill?.flame)
        .sort(
          (a, b) =>
            b.stars - a.stars ||
            b.gearCount - a.gearCount ||
            (a.team === 0 ? a.y - b.y : b.y - a.y) ||
            a.x - b.x,
        )[0];
      for (const a of team) if (a.skill?.rage) a.leader = leader;
    }
    const members = team.filter((a) => a.bonus.classic);
    if (members.length) {
      const ensemble = {
        members,
        tier: members[0].bonus.classic,
        seconds: 0,
        steps: 0,
        kills: 0,
        healing: 0,
        singers: members.filter((a) => a.skill?.ailmentCharm),
      };
      for (const a of members) a.ensemble = ensemble;
      for (const t of enemies) t.audience = ensemble;
    }
    const idol = team.find((a) => a.bonus.idol);
    if (idol) {
      idol.rockDamage = 0;
      if (idol.bonus.idol.tier >= 2) for (const a of team) if (a.bonus.rockMember) a.rockTarget = idol;
    }
    for (const a of team) {
      if (!a.bonus.clone) continue;
      const source = team[a.bonus.clone.source];
      a.hp = a.maxHp = a.startHp = source.maxHp * copyRules.hp;
      a.baseHp = source.baseHp * copyRules.hp;
      a.rawHp = source.rawHp * copyRules.hp;
    }
    for (const a of team) {
      const b = a.bonus;
      if (b.country && a.maxHp - a.baseHp > 450) {
        a.countryActive = true;
        a.durability += 0.15;
      }
      if (b.beachCells) {
        const nearby = b.beachCells.some((cell) => {
          const [row, column] = cell.split('/').map(Number);
          return distance(a, { x: column - 1, y: a.team === 0 ? 3 + row : 4 - row }) === 1;
        });
        if (nearby) {
          a.beachActive = true;
          if (b.beachTier) a.speed += b.beachTier === 1 ? 0.25 : 0.45;
        }
      }
      if (b.tornado) {
        // Odd rows are displaced by half a hex. Treat the tornado as a lane
        // hitting the caster's column plus half-offset cells on either side.
        const lane = (u) => u.x + (u.y % 2) / 2;
        for (const t of enemies) {
          if (
            !t.bonus.unstoppable &&
            !t.unstoppableUntil &&
            !t.skill?.song &&
            Math.abs(lane(a) - lane(t)) <= 0.5
          ) {
            t.stun = Math.max(t.stun, b.tornado);
            a.tornadoHits = (a.tornadoHits || 0) + 1;
          }
        }
      }
      if (b.tango) {
        const mate = team
          .filter((u) => u !== a)
          .sort((l, r) => distance(a, l) - distance(a, r) || l.y - r.y || l.x - r.x)[0];
        if (mate)
          for (const u of [a, mate]) {
            u.tango = true;
            u.speed += 0.15;
            u.partner = u === a ? mate.name : a.name;
          }
      }
      if (b.soul) a.soulmate = team.find((f) => f.bonus.soulTank);
    }
  }

  // Record only mana that actually fits, with the unmodified gain as baseline.
  function gainMana(a, amount, fromItem = false) {
    if (!(amount > 0) || a.mana >= a.maxMana) return;
    const baseline = fromItem ? a.mana : Math.min(a.maxMana, a.mana + amount);
    a.mana = Math.min(a.maxMana, a.mana + amount * (1 + (a.gear?.mana || 0)));
    if (a.mana > baseline) a.gearMana = (a.gearMana || 0) + (a.mana - baseline);
  }
  function onSecond(a, time, heal) {
    const b = a.bonus;
    if (b.spotlight && time % 5 === 0) {
      a.ap += 0.06;
      a.adScale += 0.06;
      if (b.spotlight >= 2) gainMana(a, 8);
      a.spotlightPulses = (a.spotlightPulses || 0) + 1;
    }
    if (!time) return;
    if (b.gifts && time % gifts.period === 0) {
      a.giftPulses = (a.giftPulses || 0) + 1;
      a.giftHealing += heal(a, a, a.maxHp * gifts.health) || 0;
      if (a.giftPulses === 1 || b.gifts.stack) {
        a.speed += gifts.speed;
        if (b.gifts.stat) a[b.gifts.stat] += gifts.power;
      }
    }
    if (a.beachActive && time % 3 === 0) {
      heal(a, a, a.maxHp * 0.02);
      if (b.beachTier) gainMana(a, b.beachTier === 1 ? 5 : 9);
    }
    if (b.beachTier === 3 && time % 10 === 0) {
      heal(a, a, a.maxHp * 0.2);
      gainMana(a, 30);
      a.seaWind = (a.seaWind || 0) + 1;
    }
  }
  function onCast(a, friends, enemies) {
    if (a.bonus.disco && a.casts === 5) {
      for (const f of friends) f.speed += 1.25;
      a.fever = true;
    }
    if (a.bonus.unstoppable && a.casts === 1) {
      for (const t of enemies) {
        for (const stat of ['adScale', 'ap', 'speed', 'crit']) {
          // Speed is stored relative to base AS. Steal a proportion of the
          // current multiplier, not just the bonus from equipment.
          const fraction = Math.max(0, t[stat] + (stat === 'speed' ? 1 : 0)) * 0.05;
          t[stat] -= fraction;
          a[stat] += fraction;
        }
      }
      a.orchestra = enemies.length;
    }
  }

  function onDamage(a, t, damage, spell, burn, friends, time, heal) {
    if (damage <= 0) return;
    const idol = a.rockTarget;
    if (idol?.hp > 0) {
      idol.rockDamage += damage;
      heal(idol, idol, damage * rock.sustain);
    }
    if (a.bonus.bat && !a.stolen && t.ad > 0) {
      a.stolen = t.ad * attackScale(t) * 0.08;
      t.adScale *= 0.92;
      a.adScale += a.stolen / Math.max(1, a.ad);
    }
    if (a.tango && !burn && t.burn < time + 3) {
      t.burn = time + 3;
      t.burner = a;
      t.wound = 3;
    }
    if (a.soulmate?.hp > 0) heal(a, a.soulmate, damage * 0.25);
    if (a.bonus.prodigyHeal && spell && !burn) {
      const weakest = friends.filter((f) => f.hp > 0).sort((l, r) => l.hp - r.hp)[0];
      if (weakest) heal(a, weakest, damage * 0.1);
    }
  }

  function enemyFell(friends) {
    for (const f of friends)
      if (f.hp > 0 && f.skill?.deathMana) {
        const before = f.mana;
        gainMana(f, f.skill.deathMana);
        f.deathMana = (f.deathMana || 0) + (f.mana - before);
        if (f.mana > before) f.manaEvents = (f.manaEvents || 0) + 1;
      }
  }
  function onKill(a, friends, grow, victim) {
    enemyFell(friends);
    if (a.bonus.mixGold && !a.bonus.clone && !a.bonus.idol && !victim?.bonus?.clone && !victim?.bonus?.idol)
      a.mixKills = (a.mixKills || 0) + 1;
    if (!a.bonus.contracted) return;
    a.recordKills = (a.recordKills || 0) + 1;
    const mogul = friends.find((f) => f.bonus.mogul);
    if (!mogul || mogul.hp <= 0) return;
    mogul.recordGain = (mogul.recordGain || 0) + record.hp;
    grow(mogul, record.hp);
  }

  // A-side kill credit is team-wide here. Count defeated original units once,
  // ignoring Rakan copies and the first life of a revived target.
  function recordProgress(profile, team, enemies) {
    const { side, bling, losses, freestyle } = profile.choices;
    const tier = profile.progress.recordTier - 1;
    const alive = team.some((a) => a.hp > 0);
    const draw = alive === enemies.some((t) => t.hp > 0);
    const win = !draw && alive;
    const loss = !draw && !alive;
    const defeated = enemies.filter((t) => t.hp <= 0 && !t.bonus?.clone && !t.bonus?.idol);
    const aSide = side === 'A';
    const kills = aSide ? defeated.length : 0;
    const killGain = kills * trueDamage.perKill[tier];
    const winGain = win ? (aSide ? trueDamage.win[tier] : trueDamage.onWin(bling)) : 0;
    const lossGain = loss && !aSide ? trueDamage.onLoss(losses) : 0;
    const akali = freestyle !== undefined && team.find((a) => a.bonus.freestyle);
    const assists = akali ? defeated.filter((t) => t.contributors?.has(akali)).length : 0;
    const extra = akali ? Math.floor((assists + freestyle) / trueDamage.assistsPerHeal) : 0;
    const xp = aSide ? 0 : trueDamage.xp[tier];
    const playerHp = aSide ? 0 : trueDamage.health[tier] + extra;
    return {
      gain: killGain + winGain + lossGain,
      kills,
      killGain,
      winGain,
      lossGain,
      assists,
      extra,
      xp,
      playerHp,
    };
  }

  // Count actual HP lost (no overkill or shield absorption). Compute floors and
  // milestone crossings per seed before averaging. Never persist simulated loot.
  function trialProgress(profile, team, enemies) {
    const p = profile.progress;
    if (!p || !(p.hypeTier || p.extra || p.score || p.recordTier || p.classicTier || profile.mix))
      return null;
    const result = {};
    if (p.classicTier) {
      const e = team.find((a) => a.ensemble)?.ensemble;
      const kills = e?.kills || 0;
      result.classic = {
        gain: e?.steps || 0,
        seconds: e?.seconds || 0,
        kills,
        healing: e?.healing || 0,
        expected: p.classicTier === 3 ? kills * classic.recruit : 0,
      };
    }
    if (profile.mix) {
      // Expected gold only, with no reward rolls consuming the combat RNG.
      const { fields, full, shared } = profile.mix;
      let members = 0,
        others = 0;
      for (const a of team) {
        if (a.bonus.mixMember) members += a.mixKills || 0;
        else others += a.mixKills || 0;
      }
      const payout = fields.mixStage === 5 ? 2 : 1;
      const gain = (payout * (members * full.mixGold + others * shared.mixGold)) / 100;
      // Estimate independent drops per fight before averaging across seeds.
      const noDrop = (1 - full.mixGold / 100) ** members * (1 - shared.mixGold / 100) ** others;
      result.mix = { gain, members, others, payout, atLeastOne: 1 - noDrop };
    }
    if (p.recordTier) result.bling = recordProgress(profile, team, enemies);
    if (p.hypeTier || p.extra) {
      let stars = 0,
        assists = 0,
        extra = 0;
      for (const a of team) {
        if (!a.bonus.hyperpop) continue;
        if (p.hypeTier) {
          stars += [3, 6, 12, 40][a.stars - 1];
          assists += enemies.filter((t) => t.hp <= 0 && !t.bonus?.idol && t.contributors?.has(a)).length;
        }
        if (p.extra) extra += Math.floor(a.dealt / 2500) + Math.floor(a.taken / 2500);
      }
      const factor = hypeFactors[p.hypeTier];
      result.hype = { gain: (stars + assists) * factor + extra, stars, assists, extra };
    }
    if (p.score) {
      const raw = team.reduce((n, a) => n + a.dealt, 0);
      const bonus = team.reduce((n, a) => n + (a.bonus.triple ? a.dealt * 2 : 0), 0);
      result.score = { gain: raw + bonus, raw, bonus };
    }
    return result;
  }
  function summarizeProgress(profile, runs) {
    if (!runs[0]) return {};
    const result = {};
    for (const name of Object.keys(runs[0])) {
      const start = name === 'mix' || name === 'classic' ? 0 : profile.choices[name];
      const goal = name === 'score' ? nextScore(start) : null;
      const rows = runs.map((run) => run[name]);
      const values = rows.map((row) => row.gain);
      const avg = {};
      for (const key of Object.keys(rows[0]))
        avg[key] = rows.reduce((n, row) => n + row[key], 0) / rows.length;
      result[name] = {
        start,
        ...(name === 'mix' ? profile.mix : {}),
        ...(name === 'classic' ? { tier: profile.progress.classicTier } : {}),
        ...(name === 'bling'
          ? {
              side: profile.choices.side,
              losses: profile.choices.losses,
              freestyle: profile.choices.freestyle,
            }
          : {}),
        goal,
        avg,
        min: Math.min(...values),
        max: Math.max(...values),
        reached: goal === null ? null : values.filter((n) => n + start >= goal).length,
        factor: name === 'hype' ? hypeFactors[profile.progress.hypeTier] : 1,
      };
    }
    return result;
  }
  function haste(a) {
    return a.skill.hasteBase + a.skill.hasteRatio[Math.min(3, a.stars) - 1] * powerScale(a);
  }
  // Trial counters are deliberately separate from the sample combat log.
  function counters(skill, bonus) {
    const fields = {};
    if (
      bonus.classic &&
      (skill?.charm || skill?.charmSmaller || skill?.critCharm || skill?.distantCharm || skill?.violinCharm)
    )
      fields.charms = '매료 적용·연장';
    if (bonus.gifts) fields.giftPulses = '선물 수령';
    if (skill?.fragments)
      Object.assign(fields, {
        primaryShots: '첫 탄환 발사',
        shards: '분열탄 발사',
        shardHits: '분열탄 적중',
      });
    if (skill?.sweep) Object.assign(fields, { sweepHits: '휩쓸기 적중', sweepDashes: '휩쓸기 이동' });
    if (skill?.shadow) fields.shadowCount = '그림자 암살자 변신';
    if (skill?.flame) fields.flames = '원뿔 화염 적중';
    if (skill?.web) fields.webBlocks = '거미줄 가로막힘';
    if (skill?.deathMana) fields.manaEvents = '적 탈락 마나 회복';
    if (skill?.rage) Object.assign(fields, { rageCount: '분노 발동', rageRefresh: '분노 공속 초기화' });
    if (skill?.dragonHit) fields.breaths = '용 형상 추가 타격';
    if (skill?.blast) Object.assign(fields, { blastHits: '직선 폭발 적중', blinkCasts: '점멸 후 복귀' });
    if (skill?.snack) fields.snackJumps = '간식 돌진';
    if (skill?.snip)
      Object.assign(fields, {
        snipped: '가위질 적중',
        refunds: '단일 대상 마나 반환',
        targetDashes: '새 대상 돌진',
      });
    if (bonus.edm && skill?.edm)
      Object.assign(fields, { edmBeams: '광선 발사', edmHits: '광선 적중', edmPierced: '광선 추가 관통' });
    if (skill?.missiles) Object.assign(fields, { launched: '미사일 발사', missileHits: '미사일 적중' });
    if (skill?.edmHit)
      Object.assign(fields, {
        punches: '주먹 적중',
        splashHits: '주변 피해 적중',
        shieldAllies: '보호막 지원',
      });
    if (skill?.violin) Object.assign(fields, { violinShots: '바이올린 발사', pierced: '추가 관통' });
    if (skill?.drain) fields.drainTargets = '흡수 대상 합계';
    if (skill?.fifth) fields.chandeliers = '샹들리에';
    if (skill?.skate) Object.assign(fields, { paintedTargets: '새로 칠한 적', igniteHits: '점화 적중' });
    if (skill?.veil) Object.assign(fields, { blinks: '후방 진입', veilHits: '장막 내구력 적용 타격' });
    if (skill?.fox) Object.assign(fields, { foxShots: '여우불 발사', flowCasts: '흐름 강화' });
    if (skill?.killPower) fields.flowerKills = '꽃가루 처치';
    if (skill?.beamRange) fields.beamTargets = '빛줄기 대상 합계';
    if (skill?.nails) Object.assign(fields, { nailHits: '대못 적중', warps: '순간이동' });
    if (skill?.tumble) Object.assign(fields, { rolls: '구르기', guardedHits: '내구력 적용 타격' });
    if (skill?.execute) Object.assign(fields, { reactions: '자동 시전', executions: '처형' });
    if (skill?.cone) Object.assign(fields, { hooks: '갈고리', kickHits: '발차기 적중' });
    if (skill?.slash) Object.assign(fields, { tankSlashes: '탱커 베기', blinks: '대상 뒤 이동' });
    if (skill?.poison) fields.spreads = '입소문 전파';
    if (skill?.landing) fields.landings = '충돌';
    if (skill?.alternateBuff) fields.wildTicks = '급성장 피해';
    if (skill?.idol) {
      fields.slams = '강타';
      if (bonus.idol.tier >= 3) fields.beamHits = '광선 적중';
    }
    if (bonus.idol?.tier === 4) fields.bolts = '탄환 발사';
    if (bonus.contracted) fields.recordKills = '계약 처치';
    if (bonus.tornado) fields.tornadoHits = '회오리 적중';
    if (bonus.spotlight) fields.spotlightPulses = '스포트라이트 중첩';
    if (bonus.beachTier === 3) fields.seaWind = '바닷바람';
    return Object.entries(fields).map(([key, label]) => ({ key, label, total: 0, active: 0 }));
  }
  function effects(a) {
    const result = [];
    if (a.bonus.gifts) {
      const g = a.bonus.gifts;
      const stacks = g.stack ? a.giftPulses || 0 : Math.min(1, a.giftPulses || 0);
      result.push(
        '선물 ' +
          (a.giftPulses || 0) +
          '회 · 실제 회복 ' +
          Math.round(a.giftHealing) +
          ' · 공속 +' +
          7 * stacks +
          '%' +
          (g.stat ? ' · ' + (g.stat === 'adScale' ? '공격력' : '주문력') + ' +' + 25 * stacks + '%' : ''),
      );
    }
    if (a.rageCount)
      result.push(
        a.rageStart + '초 · ' + a.rageFrom + '로 분노 · 공속 초기화 ' + (a.rageRefresh || 0) + '회',
      );
    if (a.dragon) result.push('용 형상 · 추가 타격 ' + (a.breaths || 0) + '회');
    if (a.manaEvents) result.push('적 탈락 ' + a.manaEvents + '회로 마나 +' + Math.round(a.deathMana));
    if (a.blinkCasts) result.push('점멸 후 복귀 ' + a.blinkCasts + '회 · 직선 적중 ' + a.blastHits + '명');
    if (a.targetDashes) result.push('새 대상에게 돌진 ' + a.targetDashes + '회');
    if (a.snipped) result.push('가위질 ' + a.snipped + '명 적중 · 마나 반환 ' + (a.refunds || 0) + '회');
    if (a.skill?.missiles && a.casts)
      result.push(
        '시전당 ' +
          a.skill.hits +
          '발 가정 · 발사 ' +
          a.launched +
          '발 · 적중 ' +
          (a.missileHits || 0) +
          '발',
      );
    if (a.skill?.edm && a.casts) {
      result.push('공격 속도 +' + Math.round(a.casts * a.skill.speed * 100) + '% · 강타 피해 20% 회복');
      if (a.bonus.edm)
        result.push(
          '광선 ' +
            a.edmBeams +
            '줄 · 관통마다 ' +
            Math.round(a.bonus.edmLoss * 100) +
            '% 감소 가정 · 피해 ' +
            Math.round(a.beamDamage),
        );
    }
    if (a.skill?.edmHit && a.casts)
      result.push(
        '주먹 ' +
          (a.punches || 0) +
          '회 적중 · ' +
          (a.bonus.edm ? '스킬로 실제 회복 ' + Math.round(a.viHealing) : 'EDM 미활성'),
      );
    if (a.charms) result.push('직접 매료 적용·연장 ' + a.charms + '회');
    if (a.maxViolins)
      result.push('바이올린 최대 ' + a.maxViolins + '개 · 추가 관통 ' + (a.pierced || 0) + '회');
    if (a.drained) result.push('흡수한 최대 체력 ' + Math.round(a.drained));
    if (a.skill?.skate && a.casts)
      result.push('새로 칠한 적 ' + (a.paintedTargets || 0) + '명 · 점화 적중 ' + (a.igniteHits || 0) + '회');
    if (a.skill?.veil)
      result.push(
        '장막 15초 · ' +
          (a.blinks ? '후방 진입' : '후방 빈칸 없음') +
          ' · 내구력 적용 ' +
          (a.veilHits || 0) +
          '회',
      );
    if (a.foxShots) result.push('여우불 ' + a.foxShots + '발 · 흐름 강화 ' + (a.flowCasts || 0) + '회');
    if (a.flowerKills) result.push('꽃가루 처치 ' + a.flowerKills + '회 · 주문력 +' + a.flowerKills + '%');
    if (a.skill?.nails && a.casts)
      result.push('표식 최대 ' + (a.mostMarks || 0) + '개 · 가장 먼 대상 ' + (a.farthest || 0) + '칸');
    if (a.rolls) result.push('구르기 ' + a.rolls + '회 · 빈칸 이동 ' + (a.rollSteps || 0) + '회');
    if (a.skill?.execute)
      result.push('자동 시전 ' + (a.reactions || 0) + '회 · 처형 ' + (a.executions || 0) + '회');
    if (a.kickHits || a.hooks)
      result.push('발차기 적중 ' + (a.kickHits || 0) + '회 · 갈고리 ' + (a.hooks || 0) + '회');
    if (a.skill?.slash && a.casts)
      result.push(
        '도미노처럼 쓰러뜨려 · 탱커 베기 ' +
          (a.tankSlashes || 0) +
          '회 · 대상 뒤 이동 ' +
          (a.blinks || 0) +
          '회',
      );
    if (a.whim)
      result.push('변덕쟁이 · ' + a.whim.name + ' · 공속 +' + Math.round(a.whim.speed * 100) + '%부터 감소');
    if (a.wild)
      result.push(
        '급성장 · ' +
          a.wild.name +
          ' · 체력 +' +
          Math.round(a.wild.health) +
          ' · 인접 피해 ' +
          (a.wildTicks || 0) +
          '회',
      );
    if (a.bonus.hypeHp) result.push('누적 열광 · 시작 체력 +' + a.bonus.hypeHp);
    if (a.skill?.poison) result.push('입소문 · 사망 시 전파 ' + (a.spreads || 0) + '회');
    if (a.bonus.producer && a.skill)
      result.push(
        '프로듀서 · ' +
          bands[a.bonus.producer] +
          ' · 최대 전환 주문력 +' +
          Math.round((a.maxConverted || 0) * 100) +
          '%',
      );
    if (a.bonus.producer === 'Heartsteel') result.push('HEARTSTEEL · 아군 회복·보호막 기본 +5%');
    if (a.bonus.favorite && (a.skill || a.bonus.favorite === 'Emblem'))
      result.push('최애 · ' + favorites[a.bonus.favorite].text);
    if (a.sweepHits) result.push('휩쓸기 적중 ' + a.sweepHits + '명 · 이동 ' + (a.sweepDashes || 0) + '회');
    if (a.primaryShots)
      result.push(
        '첫 탄환 ' +
          a.primaryShots +
          '발 · 분열 ' +
          (a.shards || 0) +
          '발 · 관통 포함 ' +
          (a.shardHits || 0) +
          '회 적중',
      );
    if (a.shadow)
      result.push(
        '그림자 암살자 발동 · ' + a.shadowAt + '초 · ' + a.skill.shadowSeconds + '초 대상 지정 제외 가정',
      );
    if (a.weaponCount) result.push('투척 무기 ' + a.weaponCount + '개');
    if (a.bonus.mogul)
      result.push('음반계 거물 · 이전 체력 +' + a.bonus.recordHp + ' · 이번 전투 +' + (a.recordGain || 0));
    if (a.bonus.contracted) result.push('계약 아티스트 · 피해 증폭 +5% · ' + (a.recordKills || 0) + '처치');
    if (a.skill?.largeHit)
      result.push(
        a.large ? '넘치는 기운 · 체력 +25% · 기본 공격 강화' : '넘치는 기운 미발동 · 체력 3,000 필요',
      );
    if (a.skill?.kdaBoost && a.bonus.kdaStars)
      result.push(
        '3성 이상 K/DA ' +
          a.bonus.kdaStars +
          '명 · 회복·추가 피해 +' +
          Math.round(100 * a.skill.kdaBoost * a.bonus.kdaStars) +
          '%',
      );
    if (a.skill?.landing && a.casts) result.push('2초 충전 · 내구력 +15% · 충돌 ' + (a.landings || 0) + '회');
    if (a.bonus.ascend) result.push('K/DA 별 21개 · 4성 승천 · 스킬 계수는 3성 기준');
    if (a.bonus.idol) {
      const tier = a.bonus.idol.tier;
      result.push(
        '락 별 합계 ' +
          a.bonus.idol.stars +
          ' · 시작 체력 ' +
          Math.round(a.startHp) +
          ' · 강타 ' +
          (a.slams || 0) +
          '회',
      );
      if (tier >= 3) result.push('광선 적중 ' + (a.beamHits || 0) + '명');
      if (tier === 4) result.push('탄환 발사 ' + (a.bolts || 0) + '발');
    }
    if (a.bonus.clone) result.push('분신 · 체력 50% · 피해 30% · 장비 ' + a.gearCount + '개 복제');
    if (a.bonus.indie && a.skill)
      result.push(
        indieForms[a.bonus.indie] +
          (a.bonus.indie === 'base'
            ? ''
            : a.bonus.indie === 'rising'
              ? ' · 추가 음파 6발'
              : ' · 추가 음파 6발 + 전체 고음'),
      );
    if (a.sharedShield)
      result.push(
        '마지막 합주 · ' +
          a.sharedShield.count +
          '명에게 각 ' +
          Math.round(a.sharedShield.amount) +
          ' 보호막',
      );
    if (a.bonus.composer) result.push('작곡가 · 주문력 +' + a.bonus.composer + '%');
    if (a.spotlightPulses) result.push('스포트라이트 · ' + a.spotlightPulses + '회');
    if (a.beachActive) result.push(a.bonus.beachTier ? '악기 인접 · 공속·마나·회복' : '악기 인접 · 회복');
    if (a.seaWind) result.push('바닷바람 · ' + a.seaWind + '회');
    if (a.partner) result.push('탱고 · ' + a.partner + ' · 공속 +15%');
    if (a.soulmate) result.push('멜 → 렐 · 전가한 피해 ' + Math.round(a.redirected || 0));
    if (a.tornadoHits) result.push('회오리 · ' + a.tornadoHits + '명 적중');
    if (a.bonus.country)
      result.push(
        '추가 체력 ' +
          Math.round(a.startHp - a.baseHp) +
          (a.countryActive ? ' · 내구력 +15%' : ' · 450 초과 시 강화'),
      );
    if (a.orchestra) result.push('합주 · 적 ' + a.orchestra + '명 능력치 흡수');
    if (a.stolen) result.push('첫 타격 · 공격력 ' + a.stolen.toFixed(1) + ' 흡수');
    if (a.fever) result.push('디스코 열풍 · 공속 +125%');
    return result;
  }
  return {
    supports,
    checks,
    skillRevision,
    traitRevision,
    combatRevision,
    assess,
    haste,
    kobukoHealth,
    historyLimits,
    nextScore,
    trialProgress,
    summarizeProgress,
    bands,
    recordSides,
    trueDamage,
    mixer,
    rock,
    idolId,
    battleSkill,
    indieForms,
    moveRanges,
    spellSettings,
    fragmentModes,
    edmLosses,
    missileCounts,
    spellChoices,
    classic,
    record,
    onKill,
    enemyFell,
    giftModes,
    gifts,
    notesRevision,
    revision,
    skill,
    amount,
    lineup,
    plans,
    thresholds,
    traitName: id => thresholds[key(id)]?.[0] || id,
    setup,
    gainMana,
    attackScale,
    powerScale,
    onSecond,
    onCast,
    onDamage,
    counters,
    effects,
  };
})();
if (typeof module !== 'undefined') module.exports = Set19;
