'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const B = require('../battle.js'),G=require('../battle-items19.js');
const D=require('../deck-code.js'),planner=require('../planner19.js');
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
