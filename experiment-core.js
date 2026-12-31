'use strict';

const Experiment = (() => {
  const core = typeof module === 'undefined' ? HexNoteCore : require('./hexnote-core.js');
  const engine = typeof module === 'undefined' ? Battle : require('./battle.js');
  const rules = typeof module === 'undefined' ? Set19 : require('./battle-set19.js');
  const gear = typeof module === 'undefined' ? Gear19 : require('./battle-items19.js');
  const cell = (u) => u.row * 10 + u.column;
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  function context({ catalog: c, armory: a, rulesRevision }) {
    const version = core.version(c, a, rulesRevision);
    const valid =
      rules.assess(c, a.combatRevision).state === 'ready' &&
      !!rulesRevision &&
      core.matchingCatalog(c, a);
    const units = new Map(c.units.map((u) => [u.id, u]));
    const items = new Map(a.items.map((i) => [i.id, i]));
    return { version, valid, units, items, profiles: a.profiles, portraits: a.portraits };
  }
  const compatible = (ctx, version) =>
    ctx.valid && Object.keys(ctx.version).every((k) => version?.[k] === ctx.version[k]);
  function example(ctx, demo) {
    if (!compatible(ctx, { ...demo, rulesRevision: ctx.version.rulesRevision }))
      throw Error('예시 패치와 계산 규칙이 다릅니다. 실험을 보류합니다.');
    validate(ctx, demo.teams);
    return structuredClone(demo.teams);
  }
  const reviewDraft = core.reviewDraft;
  // Only called after both "equipment and empty slots checked" boxes.
  function confirmedDraft(teams) {
    const copy=structuredClone(teams);
    for(const u of copy.flat())delete u.slotUnverified;
    return copy;
  }
  function validate(ctx, teams) {
    if (!ctx.valid) throw Error('패치 또는 계산 규칙이 일치하지 않습니다.');
    if (!Array.isArray(teams) || teams.length !== 2) throw Error('양쪽 보드가 필요합니다.');
    for (const [i, team] of teams.entries()) {
      const side = i ? '상대' : '내';
      if (!team.length) throw Error(side + ' 덱의 시작 배치를 확인해 주세요.');
      const seen = new Set();
      for (const u of team) {
        const label = side + ' 덱 ' + u.row + '열 ' + u.column + '칸 · ';
        if (!core.cell(u.row,u.column) || seen.has(cell(u)))
          throw Error(label + '칸 범위와 중복을 확인하세요.');
        seen.add(cell(u));
        const unit = ctx.units.get(u.unitId);
        if (!unit?.stats.hp || !unit.stats.as || unit.stats.ad == null || !core.validStars(u.stars))
          throw Error(label + '기물·성급 미확인');
        const ids = u.itemIds;
        if (!Array.isArray(ids)) throw Error(label + '장비 미확인 · 없으면 장비 없음을 선택하세요.');
        if (ids.length > core.slots) throw Error(label + '장비는 최대 3개입니다.');
        for (const [index, id] of ids.entries()) {
          const item = ctx.items.get(id);
          if (gear.isGlove(id))
            throw Error(label + '도적의 장갑은 임시 장비가 매번 달라 확정 실험에서 사용할 수 없어요.');
          if (!item?.equipable || gear.describe(item, true).status === 'base')
            throw Error(label + '미지원 장비 · 효과를 검증할 수 없습니다.');
          if (gear.conflicts(ids.slice(0, index), id))
            throw Error(label + '이 장비는 함께 착용할 수 없습니다.');
        }
      }
    }
  }
  function slots(ctx, team) {
    return team
      .map((u) => ({
        ...u,
        id: u.unitId,
        unit: ctx.units.get(u.unitId),
        items: [...u.itemIds],
        equipment: u.itemIds.map((id) => ctx.items.get(id)),
        role: ctx.profiles[u.unitId]?.role,
      }))
      .sort(engine.boardOrder);
  }
  function move(own, index, row, column, kind = 'manual') {
    const next = structuredClone(own);
    const u = next[index];
    const other = next.find((v) => v.row === row && v.column === column);
    if (other) Object.assign(other, { row: u.row, column: u.column });
    Object.assign(u, { row, column });
    return { kind, index, own: next };
  }
  function carryIndex(ctx, own) {
    const score = (u) =>
      10 * (u.row >= 3) + u.itemIds.length * 2 + (ctx.units.get(u.unitId).stats.range || 0);
    return own.reduce((best, u, i) => (score(u) > score(own[best]) ? i : best), 0);
  }
  function candidates(ctx, teams) {
    validate(ctx, teams);
    const own = teams[0],
      carry = carryIndex(ctx, own),
      c = own[carry];
    const list = [];
    const empty = (row, col) => !own.some((u) => u.row === row && u.column === col);
    const columns = [1, 2, 3, 4, 5, 6, 7];
    const back = columns
      .filter((x) => empty(4, x))
      .sort((a, b) => Math.abs(b - c.column) - Math.abs(a - c.column));
    if (back.length) list.push(move(own, carry, 4, back[0], 'carry'));
    const tank = own.findIndex((u, i) => i !== carry && u.row <= 2);
    if (tank >= 0) {
      const front = columns
        .filter((x) => empty(1, x))
        .sort((a, b) => Math.abs(a - c.column) - Math.abs(b - c.column));
      if (front.length) list.push(move(own, tank, 1, front[0], 'front'));
    }
    const lineup = slots(ctx, own);
    for (const from of [carry, ...own.map((_, i) => i).filter((i) => i !== carry)]) {
      const source = lineup.findIndex((u) => cell(u) === cell(own[from]));
      for (const [idx, id] of own[from].itemIds.entries()) {
        const targets = engine.transferTargets(lineup, source, idx);
        const target = targets.find((i) => lineup[i].row >= 3) ?? targets[0];
        if (target === undefined) continue;
        const to = own.findIndex((u) => cell(u) === cell(lineup[target]));
        const next = structuredClone(own);
        next[from].itemIds.splice(idx, 1);
        next[to].itemIds.push(id);
        list.push({ kind: 'gear', index: from, to, id, own: next });
        return list;
      }
    }
    return list;
  }
  function check(ctx, teams, v) {
    validate(ctx, teams);
    validate(ctx, [v.own, teams[1]]);
    const u = v.own[v.index];
    if (!u || !teams[0][v.index] || same(v.own, teams[0])) throw Error('변경할 기물과 칸을 선택하세요.');
    const expected =
      v.kind === 'gear'
        ? candidates(ctx, teams).find((x) => x.kind === 'gear')
        : move(teams[0], v.index, u.row, u.column, v.kind);
    if (!same(expected, v)) throw Error('한 번에 위치 또는 장비 한 가지만 바꿀 수 있습니다.');
  }
  function run(ctx, teams, variants, progress = () => {}) {
    for (const v of variants) check(ctx, teams, v);
    const enemy = slots(ctx, teams[1]);
    const sim = (own) =>
      engine.compare(slots(ctx, own), enemy, true, {
        traits: true,
        choices: [{}, {}],
        revision: ctx.version.catalogRevision,
        context: JSON.stringify(ctx.version),
        timing: true,
      });
    const base = sim(teams[0]);
    progress(1);
    const carry = carryIndex(ctx, teams[0]);
    function summary(report, own) {
      const a = report.average[0].find((u) => cell(u) === cell(own[carry]));
      return {
        wins: report.totals[0],
        outcomes: report.outcomes,
        castTrials: a.castTrials,
        firstCast: a.castTrials ? a.firstCastTotal / a.castTrials : null,
        survived: a.survived,
        lifetime: a.lifetime,
        dealt: a.dealt,
        casts: a.casts,
        healed: a.healed,
      };
    }
    const results = variants.map((v, i) => {
      const report = sim(v.own),
        d = engine.difference(base, report);
      if (d.issues.length) throw Error(d.issues.join(' · '));
      progress(i + 2);
      return { variant: v, after: summary(report, v.own), gained: d.gained, lost: d.lost, report };
    });
    const best = [...results].sort(
      (a, b) => b.after.wins - a.after.wins || b.after.lifetime - a.after.lifetime,
    );
    return { base, carry, before: summary(base, teams[0]), results: best };
  }
  return { context, compatible, example, reviewDraft, confirmedDraft, validate, move, candidates, check, run, cell };
})();
if (typeof module !== 'undefined') module.exports = Experiment;
