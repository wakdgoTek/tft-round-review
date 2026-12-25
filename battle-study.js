'use strict';

// Shared by the Windows lab worker and the standalone offline study worker.
// A case compares a complete lineup on each side. Row 1 always faces the enemy.
const BattleStudy = (() => {
  const engine = typeof module === 'undefined' ? Battle : require('./battle.js');
  const core = typeof module === 'undefined' ? HexNoteCore : require('./hexnote-core.js');
  const gear = typeof module === 'undefined' ? Gear19 : require('./battle-items19.js');
  const round = n => Math.round(n * 10) / 10;
  function prepare(team, {units, items, roles}) {
    if (!Array.isArray(team) || team.length === 0 || team.length > core.capacity)
      throw Error('양쪽에 확인된 기물이 필요합니다.');
    const seen = new Set();
    return team.map(u => {
      const cell = core.cell(u.row,u.column);
      if (!cell || seen.has(cell)) throw Error('기물 위치 또는 중복 칸을 확인하세요.');
      seen.add(cell);
      const unit = units.get(u.id);
      if (!unit || !core.validStars(u.stars)) throw Error('기물과 성급을 확인하세요.');
      const ids = u.items === undefined ? [] : u.items;
      if (!Array.isArray(ids) || ids.length > core.slots) throw Error('착용 장비를 확인하세요.');
      const equipment = ids.map((id,k) => {
        const item = items.get(id);
        if (!item?.equipable || gear.conflicts(ids.slice(0,k),id)) throw Error('착용할 수 없는 장비 조합입니다.');
        return item;
      });
      return {...u,unit,role:roles[u.id]?.role,equipment};
    }).sort(engine.boardOrder);
  }
  function simulate(s,ctx,seedBlock=0) {
    if (!ctx.revision || s.boards?.length!==2) throw Error('계산 규칙과 양쪽 배치를 확인하세요.');
    const [own,enemy]=s.boards.map(t=>prepare(t,ctx));
    const result=engine.compare(own,enemy,s.spells,{
      traits:s.traits, choices:s.modifiers, revision:ctx.revision, timing:true,seedBlock
    });
    if (!result.valid) throw Error('패치와 전투 규칙이 일치하지 않습니다.');
    return result;
  }
  function summary(report,base) {
    const [wins,losses,draws]=report.totals;
    const metric=key=>round(report.average[0].reduce((n,a)=>n+a[key],0));
    const result={wins,losses,draws,trials:report.trials,margin:report.hp[0]-report.hp[1],
      time:report.time,damage:metric('dealt'),casts:metric('casts'),blocked:metric('blocked'),healed:metric('healed')};
    if (base) {
      const d=engine.difference(base,report);
      if (d.issues.length) throw Error('비교 조건 불일치 · '+d.issues.join(' · '));
      const same=report.outcomes.filter((winner,i)=>winner===base.outcomes[i]).length;
      result.paired={gained:d.gained,lost:d.lost,same,drawSwaps:report.trials-same-d.gained-d.lost};
    }
    return result;
  }
  // Match by cell and ID, then restore input order for side-by-side rows.
  function detail(report,team) {
    return team.map(u=>{
      const a=report.average[0].find(p=>p.id===u.id && p.row===u.row && p.column===u.column);
      if (!a) throw Error('전투 기록과 기물 위치가 다릅니다.');
      return {id:a.id,cell:core.cell(u.row,u.column),damage:Math.round(a.dealt),survived:a.survived,
        casts:round(a.casts),lifetime:round(a.lifetime),castTrials:a.castTrials,
        firstCast:a.castTrials?round(a.firstCastTotal/a.castTrials):null};
    });
  }
  function run(data,emit) {
    let base;
    for (const [i,s] of data.cases.entries()) {
      try {
        const report=simulate(s,data);
        const row={i,...summary(report,base)};
        if(data.details) {
          row.champions=detail(report,s.boards[0]);
          row.outcomes=report.outcomes;
        }
        if(!data.batch && i===0)base=report;
        emit(row);
      } catch(error) {
        emit({i,error:error.message});
        break;
      }
    }
  }
  return {simulate,summary,prepare,detail,run};
})();
if(typeof module!=='undefined')module.exports=BattleStudy;
