'use strict';

// A suggestion is a single edit to the input, never a sequence of best guesses.
const BattleCoach=(()=>{
  const study=typeof module==='undefined'?BattleStudy:require('./battle-study.js');
  const engine=typeof module==='undefined'?Battle:require('./battle.js');
  const gear=typeof module==='undefined'?Gear19:require('./battle-items19.js');
  const core=typeof module==='undefined'?HexNoteCore:require('./hexnote-core.js');
  const cell=u=>core.cell(u.row,u.column);
  const cap=12;
  function candidates(state,ctx,actors){
    const own=state.boards[0],prepared=study.prepare(own,ctx);
    const index=new Map(own.map((u,i)=>[cell(u),i]));
    const priority=own.map((_,i)=>i).sort((i,j)=>actors[j].damage-actors[i].damage||cell(own[i])-cell(own[j]));
    // Spread a bounded search across the team, rather than spending it all on the carry.
    const moves=[],racks=[],seen=new Set();
    for(const i of priority){
      const u=own[i],from=cell(u);
      const row=ctx.units.get(u.id).stats.range>=3?4:1;
      const choices=[];
      for(const to of [core.cell(row,8-u.column),core.cell(row,4),core.cell(u.row,u.column+1),
          core.cell(u.row,u.column-1),core.cell(row,1),core.cell(row,7)]){
        if(!to||to===from)continue;
        const key=[from,to].sort().join('/');
        if(seen.has(key))continue;
        seen.add(key);
        choices.push({kind:'move',from,to,i,j:index.get(to)});
      }
      moves.push(choices);
      const source=prepared.findIndex(p=>cell(p)===from);
      for(const [slot,id] of u.items.entries()){
        if(u.items.indexOf(id)!==slot)continue;
        const targets=engine.transferTargets(prepared,source,slot).map(t=>cell(prepared[t]));
        racks.push(priority.filter(j=>targets.includes(cell(own[j]))).map(j=>({
          kind:'transfer',from,to:cell(own[j]),i,j,slot,id
        })));
      }
    }
    function distribute(groups){
      const result=[];
      while(groups.some(g=>g.length)){
        for(const group of groups){
          if(group.length)result.push(group.shift());
          if(result.length===cap)return result;
        }
      }
      return result;
    }
    return [distribute(moves),distribute(racks)];
  }
  function edit(state,a){
    // Distinct slots can share an empty rack in imported lineups.
    const own=state.boards[0].map(p=>({...p,items:[...p.items]}));
    const next={...state,boards:[own,state.boards[1]]},u=own[a.i],v=own[a.j];
    if(a.kind==='move'){
      Object.assign(u,core.position(a.to));
      if(v)Object.assign(v,core.position(a.from));
    }else{
      const [item]=u.items.splice(a.slot,1);
      v.items.push(item);
    }
    return next;
  }
  function evidence(ctx,state,a,before,after){
    const name=i=>ctx.units.get(state.boards[0][i].id).label;
    const pos=n=>{const p=core.position(n);return p.row+'열 '+p.column+'칸'};
    const title=a.kind==='move'?name(a.i)+' '+pos(a.from)+(a.j==null?' → ':' ↔ '+name(a.j)+' ')+pos(a.to):
      ctx.items.get(a.id).name+' · '+name(a.i)+' '+pos(a.from)+' → '+name(a.j)+' '+pos(a.to);
    const lines=[a.i,a.j].filter(Number.isInteger).map(i=>{
      const x=before[i],y=after[i];
      return name(i)+'('+pos(x.cell)+') · 평균 피해 '+x.damage+' → '+y.damage+
        ' · 평균 생존 '+x.lifetime+' → '+y.lifetime+'초 · 시전 성공 '+x.castTrials+' → '+y.castTrials+'회';
    });
    const focus=a.kind==='move'?a.i:a.j,x=before[focus],y=after[focus];
    const delta=y.survived-x.survived;
    const reason=y.castTrials!==x.castTrials?name(focus)+'의 첫 시전 성공이 '+Math.abs(y.castTrials-x.castTrials)+'회 '+(y.castTrials>x.castTrials?'늘었어요.':'줄었어요.'):
      delta?name(focus)+'의 전투 종료 시 생존이 '+Math.abs(delta)+'회 '+(delta>0?'늘었어요.':'줄었어요.'):
      name(focus)+'의 평균 피해 변화 '+(y.damage>x.damage?'+':'')+(y.damage-x.damage)+'.';
    return {title,lines,reason};
  }
  // Do not write estimated ranks back into the recording, the lab or a shared code.
  function assessCapture(state,ctx,progress){
    let badges=0,missing=0,excluded=0;
    const known=state.boards.map(team=>team.filter(u=>{
      if(ctx.units.has(u.id))return true;
      excluded++;
      return false;
    }));
    for(const u of known.flat()){
      if(core.validStars(u.stars))continue;
      if([2,3].includes(u.badgeStars))badges++;
      else missing++;
    }
    const note='확인된 이름 '+known[0].length+' 대 '+known[1].length+' · 제외한 칸 '+excluded+
      '개 · 성급 표식 추정 '+badges+'개 · 성급 미확인 '+missing+'개';
    const report={confidence:'근거 부족 · 추천 보류',note,results:[],partial:true};
    if(known.some(t=>t.length<2)){
      report.note+=' · 양쪽에서 이름이 확인된 기물이 2개 이상 필요합니다.';
      return report;
    }
    const blocks=[2,3,4];
    const total=blocks.length*(missing||badges?2:1);
    let done=0;
    function evaluate(alternative){
      const boards=known.map(team=>team.map(u=>({...u,items:gear.captureItems(u.items),stars:core.validStars(u.stars)?u.stars:
        alternative?2:[2,3].includes(u.badgeStars)?u.badgeStars:1})));
      const totals=[0,0,0];
      for(const block of blocks){
        const r=study.simulate({...state,boards},ctx,block);
        r.totals.forEach((n,i)=>totals[i]+=n);
        progress({done:++done,total});
      }
      return totals;
    }
    const primary=evaluate(false),alternative=missing||badges?evaluate(true):null;
    const format=t=>t[0]+'승 '+t[1]+'패 '+t[2]+'무';
    const lines=['표식 반영 · 나머지 미확인 1성 가정　'+format(primary)];
    if(known.flat().some(u=>u.items.some(gear.isGlove)))lines.push('도적의 장갑이 생성하는 임시 장비는 계산에서 제외합니다.');
    if(alternative){
      lines.push('표식 포함 미확인 모두 2성 가정　'+format(alternative));
      if(Math.sign(primary[0]-primary[1])!==Math.sign(alternative[0]-alternative[1]))
        lines.push('성급 가정에 따라 우세한 쪽이 달라집니다.');
    }
    lines.push('확인한 장비만 반영한 부분 모의전입니다. 양쪽 배치와 성급, 장비를 확인해 주세요.');
    return {...report,primary,alternative,lines};
  }
  function run(state,ctx,progress=()=>{}){
    if(!state?.boards?.every(t=>t.every(u=>Array.isArray(u.items))))
      throw Error('양쪽의 장비를 확인하세요. 장비가 없으면 빈 목록으로 표시하세요.');
    if(state.partial||state.boards.flat().some(u=>u.estimate||!ctx.units.has(u.id)||!core.validStars(u.stars)))
      return assessCapture(state,ctx,progress);
    const limited=state.boards.flat().some(u=>u.items.some(id=>{
      const item=ctx.items.get(id);
      return item&&gear.describe(item,true,state.traits).status==='base';
    }));
    const simplified=!state.spells||!state.traits||limited;
    const base=study.simulate(state,ctx,0);
    const groups=candidates(state,ctx,study.detail(base,state.boards[0]));
    const total=groups.flat().length+4;
    let done=1;
    progress({done,total});
    const check=study.simulate(state,ctx,1);
    const before=study.detail(check,state.boards[0]);
    const extraBase=new Map();
    progress({done:++done,total});
    const results=groups.map((group,k)=>{
      let best;
      for(const action of group){
        const next=edit(state,action);
        const row=study.summary(study.simulate(next,ctx,0),base);
        if(!best||row.wins>best.row.wins||row.wins===best.row.wins&&row.margin>best.row.margin)
          best={row,action,next};
        progress({done:++done,total});
      }
      const result={kind:k?'transfer':'move',count:group.length,accepted:false,confidence:'보류'};
      if(best){
        // Validate exactly the discovery winner. Never rerank on the second block.
        const {next,row,action}=best;
        const report=study.simulate(next,ctx,1),verified=study.summary(report,check);
        const gain=row.wins-base.totals[0],confirmed=verified.wins-check.totals[0];
        Object.assign(result,evidence(ctx,state,action,before,study.detail(report,next.boards[0])),
          {searchWins:row.wins,verified,accepted:gain>=2&&confirmed>=2,
           score:'탐색 '+base.totals[0]+' → '+row.wins+'승 · 재검증 '+check.totals[0]+' → '+verified.wins+
             '승 · 승리 전환 '+verified.paired.gained+'회 / 손실 '+verified.paired.lost+'회'});
        if(result.accepted){
          // These trials never participate in search or selection.
          const paired=[2,3].map(block=>{
            if(!extraBase.has(block))extraBase.set(block,study.simulate(state,ctx,block));
            return study.summary(study.simulate(next,ctx,block),extraBase.get(block)).paired;
          });
          const gains=paired.map(p=>p.gained-p.lost);
          const delta=gains[0]+gains[1];
          result.extra={gains,delta};
          result.score+=' · 추가 40회 순증 '+(delta>0?'+':'')+delta+'승';
          if(delta<=0||gains.some(n=>n<0)){
            result.accepted=false;
            result.reason='추가 비교에서 이득이 유지되지 않아 적용을 보류합니다.';
          }else{
            result.confidence=!simplified&&gains.every(n=>n>=2)?'반복 확인':'조건부';
            if(simplified)result.reason+=' 일부 효과를 제외한 조건입니다.';
          }
        }else result.reason='두 번 모두 2승 이상 늘지 않아 현재 상태를 유지합니다.';
        if(result.accepted){
          Object.assign(result,{action,own:next.boards[0]});
          if(k)result.reason+=' 장비를 옮기기 전 제거 수단을 확인하세요.';
        }
      }
      progress({done:++done,total});
      return result;
    });
    return {results,trials:base.trials,searchWins:base.totals[0],checkWins:check.totals[0],
      confidence:simplified?'일부 효과 제외':'입력한 배치 기준',
      note:'20회씩 네 묶음에서 모두 2승 이상 늘면 반복 확인입니다. 추가 두 묶음에서 한 번이라도 줄거나 합산 이득이 없으면 보류합니다. 실전 승률과 다를 수 있습니다.'};
  }
  return {run};
})();
if(typeof module!=='undefined')module.exports=BattleCoach;
