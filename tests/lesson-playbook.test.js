'use strict';
const assert=require('node:assert/strict');
const test=require('node:test');
const book=require('../lesson-playbook.js');
const lessons=require('../lesson-guide.js');
const roster=require('../catalog.json');
function unit(name,row=1,column=3,items=[]) {
  return {unitId:roster.units.find(u=>u.name===name).id,stars:1,row,column,items};
}
function round(state={},streak='',units=[]) {
  return {state:{stage:'3-1',gold:41,level:5,...state},streak,boards:{own:{units}}};
}
const plan=r=>lessons.advice(r,[]).lesson;
test('all sixteen reviewed lectures have specific, categorized links',()=>{
  const keys=book.chapters().flatMap(([,keys])=>keys);
  assert.deepEqual([...keys].sort(),Object.keys(book.book).sort());
  assert.equal(new Set(keys.map(k=>book.book[k].id)).size,16);
  for(const k of keys){
    const row=book.book[k];
    assert.match(row.id,/^[\w-]{11}$/);
    assert.ok(row.at>0 && Number.isInteger(row.at) && row.text && row.author && row.title);
  }
});
test('replay examples use just current evidence and pre-round streak',()=>{
  const r=round({},'2연승'), tip=plan(r);
  assert.equal(tip.topic,'win');
  assert.match(tip.reason,/41G.*37G.*1G 줄어요/);
  assert.equal(plan({...r,verdict:'패배',endStreak:'1연패'}).action,tip.action);
  assert.equal(plan(round({gold:44},'3연승')).reason.includes('그대로'),true);
  assert.equal(plan(round({gold:2},'3연승')).action.includes('부족'),true);
  assert.equal(plan(round({gold:10,stage:'2-5'},'2연패')).topic,'loss');
  assert.match(plan(round({gold:29})).action,/30G/);
  assert.equal(plan(round({gold:0,health:3})).topic,'empty');
  assert.equal(plan(round({gold:50})).topic,'reserve');
  assert.equal(plan(round({gold:'확인 필요',health:2,healthSource:'combat'})).topic,'risk');
  assert.doesNotMatch(plan(round({gold:'확인 필요',health:2,healthSource:'combat'})).reason,/\dG/);
  assert.equal(plan(round({health:2,healthSource:'partial'})),null);
  assert.equal(plan(round({health:'5 · 전투 후'},'4연패')),null);
  assert.equal(lessons.advice(r,[],null,{estimatedStreak:true}).lesson,null);
  assert.equal(lessons.advice(r,[],null,{held:true}).lesson,null);
});
test('a contested view, later position or missing front cannot justify a gear claim',()=>{
  const r=round({},'2연패');
  for (const frame of [{view:'정찰'},{view:'내 실제 교전',visibleStage:'4-1'}]){
    assert.equal(plan({...r,perspectives:[{view:'내 실제 교전'},frame]}),null);
  }
  assert.equal(plan({...r,perspectives:[{view:'내 준비 화면'}]}),null);
  for(const stage of ['1-2','3-4','4-7','미확인'])assert.equal(plan(round({stage},'2연승')),null);
  const f=unit('나서스'), b=unit('애쉬',4,6,['a','b']);
  assert.equal(plan(round({},'',[f,b])).topic,'gear');
  assert.equal(plan(round({},'',[{...f,later:2},b])),null);
  assert.equal(plan(round({stage:'5-1'},'',[{...f,items:['c']},b,unit('룰루',4,7)])).topic,'spread');
});
test('patch examples require verified version, high-rated matched core and sufficient facts',()=>{
  const scope={patch:'19.2b',verified:true};
  function evaluate(names,level,state,override={},change=()=>{}){
    const units=names.map(name=>unit(name));
    const deck={units:names.map((name,i)=>({name,id:units[i].unitId,items:[]})),level,
      carryCost:level===6?2:4,strategy:level===6?'리롤':'빠른 레벨업'};
    change(units);
    return lessons.advice(round({gold:56,level,health:'65 · 전투 전',...state},'',units),[deck],null,{...scope,...override}).lesson;
  }
  const ashe=['애쉬','룰루','애니'],jax=['잭스','세라핀','나서스'],vayne=['베인','자크','트위스티드 페이트'];
  assert.match(evaluate(ashe,6,{}).action,/최대 2회/);
  assert.match(evaluate(ashe,6,{gold:53}).action,/54G/);
  assert.equal(evaluate(jax,6,{}).refs[0],'jaxB');
  assert.equal(evaluate(jax,6,{stage:'2-2',level:4}).topic,'jax');
  const contest=evaluate(vayne,8,{stage:'4-1'});
  assert.equal(contest.topic,'contest');
  assert.match(contest.action,/4-1.*4-2/);
  for(const tip of [evaluate(ashe,6,{},{verified:false}),evaluate(ashe,6,{},{patch:'19.2'}),
      evaluate(jax,6,{},{patch:'19.2c'}),evaluate(ashe,6,{healthSource:'combat'}),
      evaluate(ashe,6,{},{},us=>{us[0].estimate=true;}),evaluate(ashe,6,{health:6}),
      evaluate(vayne,8,{stage:'4-1',gold:5})]){
    assert.ok(!tip?.refs.some(k=>book.book[k].patch || book.book[k].set));
  }
});
