'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const B = require('../battle.js'),G=require('../battle-items19.js');
const D=require('../deck-code.js'),planner=require('../planner19.js');
const study=require('../battle-study.js');
const coach=require('../battle-coach.js');
test('glove rolls are removed only from capture simulations and never mutate the raw rack',()=>{
  const ids=['DA_SteadfastHeart','DA_Quicksilver','DA_ThiefsGloves'];
  assert.deepEqual(G.captureItems(ids),['DA_ThiefsGloves']);
  assert.equal(ids.length,3);
  assert.deepEqual(G.captureItems(ids.slice(0,2)),ids.slice(0,2));
  assert.ok(G.conflicts(ids.slice(0,2),ids[2]));
});
test('a saved lab draft retains an unverified equipment slot until it is resolved',()=>{
  const draft=snapshot().current;
  const holder=draft.boards[0][0];
  holder.slotUnverified=true;
  const saved=D.validate(JSON.parse(JSON.stringify(draft)),ctx);
  assert.equal(saved.boards[0][0].slotUnverified,true);
  assert.deepEqual(saved.boards[0][0].items,holder.items);
  const source={id:'DA_Varus19',stars:2,row:4,column:4,items:['DA_RedBuff']};
  const targets=unit=>{
    const slots=study.prepare([unit,source],{...ctx,roles:require('../armory.json').profiles});
    const from=slots.findIndex(u=>u.id===source.id);
    return B.transferTargets(slots,from,0).map(i=>slots[i].id);
  };
  assert.deepEqual(targets(saved.boards[0][0]),[]);
  assert.throws(()=>D.encode({...snapshot(),current:saved},ctx),/장비 칸/);
  delete holder.slotUnverified;
  assert.deepEqual(targets(holder),[holder.id]);
  assert.equal(D.encode({...snapshot(),current:draft},ctx),D.encode(snapshot(),ctx));
  assert.ok(!Object.hasOwn(D.validate(draft,ctx).boards[0][0],'slotUnverified'));
});
test('capture uncertainty survives restore and only permits a sensitivity comparison',()=>{
  const data={...ctx,roles:require('../armory.json').profiles,revision:require('../catalog.json').dataRevision};
  const unit=(column,stars)=>({id:'DA_Sett19',stars,row:1,column,items:[]});
  const state={partial:true,boards:[[unit(1,2),unit(3,1)],[{...unit(2,0),badgeStars:3},unit(4,0)]],
    traits:true,spells:true,modifiers:[{},{}]};
  const saved=D.validate(state,ctx);
  assert.equal(saved.partial,true);
  assert.equal(saved.boards[1][0].badgeStars,3);
  const result=coach.run(saved,data);
  assert.equal(result.partial,true);
  assert.deepEqual(result.results,[]);
  assert.equal(saved.boards[1][0].stars,0);
  for(const [name,ranks] of [['primary',[3,1]],['alternative',[2,2]]]){
    const copy=structuredClone(saved);
    copy.boards[1].forEach((u,i)=>u.stars=ranks[i]);
    const trials=[2,3,4].flatMap(b=>study.simulate(copy,data,b).outcomes);
    assert.deepEqual(result[name],[0,1,2].map(n=>trials.filter(v=>v===n).length));
  }
  state.boards[1][1].id='';
  assert.equal(coach.run(state,data).primary,undefined);
});
test('coaching holds the enemy, item inventory and seed pairs fixed, with separate verification',()=>{
  const data={...ctx,roles:require('../armory.json').profiles,revision:require('../catalog.json').dataRevision};
  const own=[{id:'DA_Braum19',stars:2,row:1,column:4,items:['DA_InfinityEdge']},
    {id:'DA_Draven19',stars:2,row:4,column:5,items:[]}];
  const enemy=[{...own[0],column:5,items:[]},{...own[1],column:4}];
  const s={boards:[own,enemy],modifiers:[{},{}],traits:true,spells:true};
  const old=structuredClone(s),base=study.simulate(s,data),verify=study.simulate(s,data,1);
  assert.equal(base.seedSet.some(n=>verify.seedSet.includes(n)),false);
  assert.equal(B.replay(verify,0).result,verify.outcomes[0]);
  const events=[],a=coach.run(s,data,e=>events.push(e));
  assert.deepEqual(s,old);
  assert.equal(events.at(-1).done,events.at(-1).total);
  for(const pick of a.results){
    assert.ok(pick.accepted&&pick.count<=12);
    assert.ok(pick.extra.delta>0&&pick.extra.gains.every(n=>n>=0));
    assert.equal(pick.confidence,pick.extra.gains.every(n=>n>=2)?'반복 확인':'조건부');
    assert.deepEqual(pick.own.flatMap(u=>u.items),['DA_InfinityEdge']);
    const changed=study.simulate({...s,boards:[pick.own,enemy]},data,1);
    assert.deepEqual(study.summary(changed,verify),pick.verified);
    assert.ok(pick.verified.wins>=a.checkWins+2&&pick.searchWins>=a.searchWins+2);
  }
  assert.deepEqual(a.results[1].own.map(u=>u.items),[[],['DA_InfinityEdge']]);
  const fixed={...s,boards:[[own[1]],[{...enemy[0],stars:1}]]};
  const held=coach.run(fixed,data);
  assert.equal(held.results[1].count,0);
  assert.equal(held.results[1].action,undefined);
  assert.throws(()=>coach.run({...s,boards:[[{...own[0],items:null}],enemy]},data),/장비/);
});
test('paired worker compares fixed trials, separates duplicate champions and isolates opponent batches',()=>{
  const base=snapshot().current;
  const u=base.boards[0][0];
  base.boards[0].push({...u,column:1,items:[]});
  base.boards[1]=[{...u,stars:4}];
  const run=(cases,batch=false)=>{
    const results=[];
    study.run({...ctx,roles:require('../armory.json').profiles,revision:require('../catalog.json').dataRevision,
      cases,batch,details:true},row=>results.push(row));
    return results;
  };
  const changed=structuredClone(base);
  changed.boards[0][0].stars=1;
  const [a,b,c]=run([base,structuredClone(base),changed]);
  assert.equal(a.error,undefined);
  assert.equal(a.trials,20);
  assert.deepEqual(a.champions.map(p=>p.cell),[2,1]);
  assert.deepEqual(a.outcomes,b.outcomes);
  assert.deepEqual(b.paired,{gained:0,lost:0,same:20,drawSwaps:0});
  assert.equal(c.paired.gained-c.paired.lost,c.wins-a.wins);
  assert.equal(Object.values(c.paired).reduce((x,y)=>x+y),20);
  changed.boards[1][0].column=3;
  assert.match(run([base,changed])[1].error,/상대/);
  assert.equal(run([base,changed],true)[1].trials,20);
  assert.equal(run([base,changed],true)[1].paired,undefined);
  changed.boards[0][0].column=1;
  assert.match(run([changed])[0].error,/중복/);
});
const ctx={season:19,units:new Map(require('../catalog.json').units.map(x=>[x.id,x])),
  items:new Map(require('../armory.json').items.map(x=>[x.id,x])),conflicts:G.conflicts,augments:B.augments};
function snapshot(){
  return {season:19,patch:'19.2',current:{boards:[[{id:'DA_Sett19',row:1,column:2,stars:3,
    items:['DA_InfinityEdge','DA_InfinityEdge']}],[]],modifiers:[{augment1:'DA_TheDrop'},{}],traits:true,spells:true}};
}
test('code includes battle inputs but not notes or account fields',()=>{
  const data=snapshot(),original=D.encode(data,ctx);
  data.note='private';
  data.current.boards[0][0].source='private';
  assert.equal(D.encode(data,ctx),original);
  const other=D.decode(original,ctx);
  assert.deepEqual(other.current.boards,snapshot().current.boards);
  assert.deepEqual(other.current.modifiers,data.current.modifiers);
  assert.throws(()=>D.decode(original,{...ctx,season:20}));
  assert.throws(()=>D.decode('HN1.abc',ctx));
  data.current.modifiers[1].constructor='evil';
  assert.throws(()=>D.encode(data,ctx));
});
test('reject duplicate cells, bad equipment and unresolved occupants',()=>{
  const d=snapshot(),t=d.current.boards[0],u=t[0];
  t.push(u);assert.throws(()=>D.encode(d,ctx));t.pop();
  u.items.push('DA_ThiefsGloves');assert.throws(()=>D.encode(d,ctx));u.items.pop();
  u.stars=0;assert.throws(()=>D.encode(d,ctx));
});
test('planner roundtrip covers the full bundled roster and standard 10-slot layout',()=>{
  assert.equal(ctx.units.size,Object.keys(planner).length);
  for(const id of ctx.units.keys())assert.equal(D.fromPlanner(D.plannerCode([{id}],19),ctx)[0].id,id);
  const example='0240f4034213fc3fe3e93ee3f3449412TFTSet19';
  assert.equal(D.plannerCode(D.fromPlanner(example,ctx),19),example);
  assert.throws(()=>D.fromPlanner(example.replace('40f','fff'),ctx));
});
test('blocked melee can detour without crossing a blocked cell',()=>{
  const a={x:3,y:4},t={x:3,y:2},occupied=new Set(['4/3','3/2','3/3','2/3']);
  const next=B.stepToward(a,t,1,occupied);
  assert.ok(next);
  assert.equal(B.distance(a,next),1);
  assert.equal(B.distance(t,next),2);
  assert.ok(!occupied.has(next.y+'/'+next.x));
  for(let i=0;i<7;i++)occupied.add('3/'+i);
  assert.equal(B.stepToward(a,t,1,occupied),null);
});
function unit(id,items=[],column=4){
  return {row:1,column,stars:2,unit:ctx.units.get(id),equipment:items.map(id=>ctx.items.get(id))};
}
test('only a requested replay yields positions per tick and the same winner',()=>{
  const report=B.compare([unit('DA_Braum19')],[unit('DA_Sett19')],true,{timing:true});
  assert.equal(report.timeline,undefined);
  const r=B.replay(report,4);
  assert.equal(r.timeline[0].units.length,2);
  assert.equal(r.timeline.at(-1).t,r.seconds);
  assert.equal(r.result,report.outcomes[4]);
  assert.ok(r.timeline.length>1);
});
test('artifacts, support auras and cumulative Viego swords',()=>{
  const foe=unit('DA_Sett19');
  const ranged=B.compare([unit('DA_Varus19',['DA_Artifact_RapidFireCannon'])],[foe],false);
  assert.equal(ranged.example[0][0].range,ctx.units.get('DA_Varus19').stats.range+1);
  const base=unit('DA_Viego19');
  const casts=n=>B.compare([base],[foe],true,{choices:[{takedowns:n},{}]}).frames.find(x=>x.actor===0);
  assert.equal(casts(0).units[1].hits,10);
  assert.equal(casts(16).units[1].hits,12);
  const extra=unit('DA_Braum19',['DA_ZekesHerald'],3);
  const report=B.compare([base,extra],[foe],true);
  assert.equal(report.average[0][1].items[0].status,'active');
  assert.ok(G.conflicts(['DA_ZekesHerald'],'DA_ZekesHerald'));
});
