'use strict';
const assert=require('node:assert/strict');
const test=require('node:test');
const book=require('../lesson-playbook.js');
const lessons=require('../lesson-guide.js');
const summary=require('../match-summary.js');
const roster=require('../catalog.json');
function unit(name,row=1,column=3,items=[]) {
  return {unitId:roster.units.find(u=>u.name===name).id,stars:1,row,column,items};
}
function round(state={},streak='',units=[]) {
  return {state:{stage:'3-1',gold:41,level:5,...state},streak,boards:{own:{units}}};
}
const plan=r=>lessons.advice(r,[]).lesson;
function group(index,stage,extra,streak,verdict='승리'){
  const review={...round({stage,...extra},streak),verdict,
    perspectives:[{view:'내 실제 교전',number:1,visibleStage:stage}]};
  return {index,stage,review,reviewFrames:['opening']};
}
test('streak checks ignore current results and block contradictory history and readings',()=>{
  const current={...round({stage:'3-2',gold:41,health:'42 · 전투 전'},'2연승'),
    streakReadings:{first:2,middle:2,last:-1}};
  const a=plan(current);
  assert.equal(a.topic,'win');
  assert.deepEqual(plan({...current,verdict:'승리',endStreak:'3연승',
    streakReadings:{first:2,middle:2,last:3}}),a);
  for(const readings of [{first:-2,middle:-2},{first:2,last:2},{first:2,middle:'2'},null,[2,2]]){
    const result=lessons.advice({...current,streakReadings:readings},[]);
    assert.doesNotMatch(result.move,/연승 유지|1G를 포기/);
    assert.notEqual(result.lesson?.topic,'win');
    assert.notEqual(result.principle?.key,'dpei');
  }
  const lost=group(1,'3-1',{health:'55 · 전투 전'},'1연패','패배').review;
  const result=lessons.advice(current,[],lost);
  assert.equal(result.damage,13);
  assert.doesNotMatch(result.move,/연승/);
  for(const p of [{...lost,verdict:'승리',endStreak:'1연승'},{...lost,verdict:'승리',streak:'3연승'}])
    assert.notEqual(lessons.advice(current,[],p).lesson?.topic,'win');
});
test('same-stage transitions use observed level and balance without fabricating XP or damage',()=>{
  const a=group(13,'3-2',{level:5,gold:50,health:94,healthSource:'combat'},'2연승');
  const b=group(14,'3-3',{level:6,gold:50,health:94,healthSource:'combat'},'3연승');
  const rows=[a,b],copy=JSON.stringify(rows);
  const selected=lessons.highlight(rows,summary.previousReview);
  assert.equal(selected.g,b);
  assert.equal(selected.lesson.topic,'slot');
  assert.equal(selected.lesson.transition.metrics[2].estimated,true);
  assert.match(selected.lesson.reason,/직접 샀는지는 확인할 수 없어요/);
  assert.equal(JSON.stringify(rows),copy);
  const unknown=lessons.advice({...b.review,verdict:'판단 보류',endStreak:'미확인'},[],a.review);
  assert.deepEqual(unknown.lesson,selected.lesson);
  for(const invalid of [
    [a,{...b,stage:'3-5',review:{...b.review,state:{...b.review.state,stage:'3-5'}}}],
    [a,{...b,index:20}],[a,b,{...a,index:6}],[a,{...b,streakEstimate:{}}],[a,{...b,captureGaps:[{}]}],
    [a,{...b,reviewFrames:['last']}],[a,{...b,reviewFrames:[]}],
    [a,{...b,review:{...b.review,perspectives:[{view:'정찰',number:1}]}}],
    [a,{...b,review:{...b.review,perspectives:[{view:'내 실제 교전',number:2}]}}]
  ])assert.equal(lessons.highlight(invalid,summary.previousReview),undefined);
});
test('falling estimated HP only supports a caution, a known risk still takes priority',()=>{
  const first=group(1,'5-1',{gold:45,level:7,health:49,healthSource:'combat'},'1연패','패배').review;
  const now=group(2,'5-2',{gold:28,level:7,health:36,healthSource:'combat'},'2연패').review;
  const result=lessons.advice(now,[],first);
  assert.equal(result.lesson.topic,'recover');
  assert.match(result.lesson.reason,/실제 피해량은 확정할 수 없어요/);
  assert.equal(result.damage,null);
  assert.equal(result.budget.hits,null);
  const change=patch=>lessons.advice({...now,state:{...now.state,...patch}},[],first);
  assert.equal(change({health:17}).lesson.topic,'risk');
  assert.equal(change({gold:0}).lesson.topic,'empty');
  assert.equal(change({health:48}).lesson.topic,'balance');
  assert.equal(change({health:'2 · 전투 후'}).health.after,true);
  assert.equal(change({health:'2 · 전투 후'}).lesson,null);
  assert.equal(change({healthSource:'partial'}).lesson.transition,undefined);
  assert.equal(change({level:5}).lesson.transition,undefined);
});
test('only two explicit pre-combat readings confirm HP loss in coaching and the summary',()=>{
  const old='80 · 전투 전', current='65 · 전투 전';
  for(const [from,to] of [[80,65],[old,65],[80,current],[old,current]]){
    const a=group(1,'3-1',{health:from},'','패배'), b=group(2,'3-2',{health:to});
    const result=lessons.advice(b.review,[],a.review);
    const {lesson}=lessons.highlight([a,b],summary.previousReview);
    const known=from===old && to===current;
    assert.deepEqual(result.lesson,lesson);
    assert.equal(lesson.topic,'recover');
    assert.equal(lesson.transition.metrics.find(m=>m.name==='체력').estimated,!known);
    assert.equal(result.damage,known?15:null);
    if(known)assert.match(lesson.reason,/직전 패배 전후로 체력이 15 줄었어요/);
    else {
      assert.match(lesson.reason,/체력 차이가 15예요. 실제 피해량은 확정할 수 없어요/);
      assert.doesNotMatch(lesson.reason,/직전 패배 전후/);
      assert.equal(result.budget.hits,null);
    }
  }
});
test('damage coaching needs the selected fight in both rounds, not just another valid perspective',()=>{
  for(const provider of ['local','cloud']){
    const pair=[group(1,'3-1',{gold:51,health:'82 · 전투 전'},'','패배'),
      group(2,'3-2',{gold:37,health:'68 · 전투 전'})];
    for(const g of pair){
      g.frames=['first','opening'];
      g.reviewFrames=['first','opening'];
      Object.assign(g.review,{analysisProvider:provider,factors:[{captureNumber:2}],
        perspectives:[{number:1,view:'내 준비 화면'},{number:2,view:'내 실제 교전',visibleStage:g.stage}]});
    }
    const pick=rows=>lessons.highlight(rows,summary.previousReview);
    assert.match(pick(pair).lesson.reason,/직전 패배 전후로 체력이 14 줄었어요/);
    for(const i of [0,1])for(const change of [
      g=>{g.frames=['first'];},
      g=>{delete g.review.factors;},
      g=>{g.review.factors=[];},
      g=>{g.review.factors[0].captureNumber=3;},
      g=>{g.review.factors[0].captureNumber=1;},
      g=>{
        g.frames[1]=g.reviewFrames[1]='last';
        g.review.perspectives[0].view='내 실제 교전';
      }
    ]){
      const rows=structuredClone(pair);
      change(rows[i]);
      assert.equal(summary.previousReview(rows,rows[1]),undefined);
      assert.equal(pick(rows),undefined);
    }
  }
});
test('missing HP leaves level comparisons intact without estimating a health change',()=>{
  for(const [from,to] of [[undefined,65],[80,'확인 필요'],[null,null]]){
    const a=group(1,'3-1',{health:from,level:5},'','패배'), b=group(2,'3-2',{health:to,level:6});
    const result=lessons.advice(b.review,[],a.review);
    assert.equal(result.damage,null);
    assert.equal(result.lesson.topic,'slot');
    assert.deepEqual(result.lesson.transition.metrics.map(m=>m.name),['레벨','골드']);
    assert.doesNotMatch(result.lesson.reason,/체력 차이|직전 패배 전후/);
  }
});
test('only previously observed outcomes support win and loss transitions without HUD amounts',()=>{
  for(const [verdict,first,second,expected] of [
    ['승리','2연승','3연승','defend'],['승리','2연패','1연승','return'],
    ['패배','2연승','1연패','break'],['패배','2연패','3연패','stabilize']
  ]){
    const before={state:{stage:'3-5'},streak:first,verdict};
    const now={state:{stage:'3-6'},streak:second};
    const tip=lessons.advice(now,[],before).lesson;
    assert.equal(tip.topic,expected);
    assert.deepEqual(tip.transition.metrics,[]);
    assert.equal(lessons.advice(now,[],{...before,verdict:'판단 보류'}).lesson?.transition,undefined);
    assert.equal(lessons.advice(now,[],{...before,viewBlocked:true}).lesson?.transition,undefined);
  }
});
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
test('temporary and unverified Shojin cannot qualify Senna for a lesson or a reroll budget',()=>{
  const shojin='DA_SpearOfShojin',edge='DA_InfinityEdge';
  const names=['세나','자야','오공'];
  const deck={units:names.map(name=>({id:unit(name).unitId,name,items:[shojin]})),
    level:7,strategy:'리롤',carryCost:3,tips:[{require:[shojin]}]};
  const advise=(carry,other={})=>{
    const r=round({level:7,gold:56,health:76},'3연승',[
      {...unit('세나',4,2),estimate:true,manualName:true,...carry},
      {...unit('자야',4,6),...other},unit('오공')]);
    const before=structuredClone(r);
    const result=lessons.advice(r,[deck]);
    assert.deepEqual(r,before);
    return result;
  };
  function unverified(result){
    assert.deepEqual(result.options[0].matches,[]);
    assert.deepEqual(result.options[0].worn,[]);
    assert.deepEqual(result.options[0].missing,[shojin]);
    assert.equal(result.budget.purchase,null);
    assert.doesNotMatch(result.move,/리롤 구간/);
  }
  for(const glove of ['DA_ThiefsGloves','DA_ThiefsGlovesRadiant']){
    const mixed={items:[shojin,glove,edge],recoveredItemIndices:[2]};
    unverified(advise(mixed));
    unverified(advise(require('../hexnote-core.js').combatLoadout(mixed)));
    unverified(advise({},mixed));
    unverified(advise({...mixed,recoveredItemIndices:[1]}));
  }
  unverified(advise({items:[edge,shojin],recoveredItemIndices:[1]}));
  unverified(advise({items:[edge,'DA_Deathblade',shojin],resultItemIndex:2}));
  for(const actual of [{items:[shojin],gearConfirmed:true},{items:[shojin,shojin],recoveredItemIndices:[1]}]){
    const result=advise(actual);
    assert.deepEqual(result.options[0].worn,[shojin]);
    assert.equal(result.budget.purchase,3);
    assert.match(result.move,/리롤 구간/);
  }
  deck.units[0].items=[shojin,shojin];
  deck.tips[0].require=[shojin,shojin];
  const partial=advise({items:[shojin,shojin],recoveredItemIndices:[1]});
  assert.deepEqual(partial.options[0].matches,[shojin]);
  assert.deepEqual(partial.options[0].worn,[shojin]);
  assert.deepEqual(partial.options[0].missing,[shojin]);
  assert.equal(partial.budget.purchase,null);
  assert.equal(advise({items:[shojin]},{unitId:deck.units[0].id,items:[shojin]}).budget.purchase,null);
  assert.equal(advise({items:[shojin,shojin],gearConfirmed:true}).budget.purchase,3);
});
const shojin='DA_SpearOfShojin',edge='DA_InfinityEdge';
function sennaAdvice(copies,wanted=[edge,shojin]){
  const deck={units:['세나','자야','오공'].map(name=>({id:unit(name).unitId,name,items:wanted})),
    level:7,strategy:'리롤',carryCost:3,tips:[{require:[shojin]}]};
  const own=copies.map((c,i)=>({...unit('세나',4,i+1,[shojin]),stars:2,...c}));
  const r=round({level:7,gold:57,health:70},'',[...own,unit('자야'),unit('오공')]);
  const before=structuredClone(r);
  const result=lessons.advice(r,[deck]);
  assert.deepEqual(r,before);
  return result;
}
test('a completed carry or unreadable rank cannot prompt another purchase in either marker order',()=>{
  for(const copies of [[{stars:3},{}],[{},{stars:3}],[{estimate:true,manualName:true,stars:0,badgeStars:3}]]){
    const a=sennaAdvice(copies);
    assert.equal(a.budget.purchase,null);
    assert.doesNotMatch(a.move,/리롤 구간|한 장을 더/);
    assert.match(a.move,/3성|성급/);
  }
  assert.equal(sennaAdvice([{stars:3,later:true},{}]).budget.purchase,3);
  for(const stars of [null,undefined,'2',-1,1.5]){
    const a=sennaAdvice([{stars}]);
    assert.equal(a.budget.purchase,null);
    assert.match(a.move,/성급/);
  }
});
test('an estimated wearer cannot lend required items to a confirmed copy in either order',()=>{
  const weak={estimate:true},confirmed={items:[]};
  for(const copies of [[weak,confirmed],[confirmed,weak]]){
    const a=sennaAdvice(copies);
    assert.equal(a.budget.purchase,null);
    assert.deepEqual(a.options[0].missing,[shojin]);
    assert.deepEqual(a.options[0].matches,[shojin]);
    assert.deepEqual(a.options[0].worn,[]);
  }
  assert.equal(sennaAdvice([{...weak,manualName:true},confirmed]).budget.purchase,3);
});
test('matching a required item on one verified copy outranks a tie on a different item',()=>{
  const a=sennaAdvice([{items:[edge]},{}]),b=sennaAdvice([{}, {items:[edge]}]);
  assert.deepEqual(a,b);
  assert.deepEqual(a.options[0].worn,[shojin]);
  assert.equal(a.budget.purchase,3);
  assert.equal(a.budget.rolls,2);
});
test('a recommended build is not the set of items eligible to satisfy a lesson requirement',()=>{
  const a=sennaAdvice([{items:[edge]},{}],[edge]);
  assert.deepEqual(a.options[0].missing,[]);
  assert.deepEqual(a.options[0].worn,[shojin]);
  assert.deepEqual(a.options[0].matches,[edge]);
  assert.equal(a.budget.purchase,3);
  assert.equal(sennaAdvice([{items:[shojin],resultItemIndex:0}],[edge]).budget.purchase,null);
});
test('a single projected wearer stays available for comparison without directing a reroll',()=>{
  const a=sennaAdvice([{estimate:true}]);
  assert.equal(a.options[0].estimatedWearer,true);
  assert.equal(a.budget.purchase,null);
  assert.match(a.move,/착용자/);
  assert.doesNotMatch(a.move,/리롤 구간/);
});
test('holding a carry purchase also removes both roll ceilings from the automatic review',()=>{
  for(const [copy,why] of [
    [{stars:0},/성급/],[{stars:undefined},/성급/],[{stars:3},/완성/],
    [{estimate:true},/착용자/],[{recoveredItemIndices:[0]},/장비/],
    [{resultItemIndex:0},/장비/],[{items:[]},/장비/],
  ]){
    const result=sennaAdvice([copy]);
    assert.match(result.budget.save,/기본 이자 \+5G/);
    assert.equal(result.budget.purchase,null);
    assert.equal(result.budget.rolls,null);
    assert.equal(result.budget.alternative,null);
    assert.match(result.budget.roll,why);
    assert.doesNotMatch([result.budget.roll,result.move,result.lesson?.reason].join(' '),/유료 리롤 최대/);
  }
  const direct=sennaAdvice([{}]);
  assert.equal(direct.budget.rolls,2);
  assert.equal(direct.budget.alternative.rolls,7);
  // The standalone calculator is explicitly requested, not a recommendation.
  assert.match(lessons.compare({gold:57}).roll,/1~3회/);
  assert.match(lessons.compare({gold:57}).alternative.text,/6~8회/);
});
test('unusable pre-combat evidence cannot present an alternate spending ceiling',()=>{
  for(const state of [{health:'32 · 전투 후'},{health:0},{stage:'3-4'}]){
    const {budget}=lessons.advice(round({gold:57,...state}),[]);
    assert.equal(budget.alternative,null);
    assert.doesNotMatch(budget.roll,/유료 리롤 최대/);
    assert.match(budget.roll,/보류/);
  }
});
test('an absent carry or multiple matching builds cannot revive a withheld roll count',()=>{
  const names=['세나','자야','오공'];
  const deck={units:names.map(name=>({id:unit(name).unitId,name,items:[shojin]})),
    strategy:'리롤',level:7,carryCost:3};
  const state={level:7,gold:57,health:70};
  const allies=[unit('자야',4,6,[shojin]),unit('오공')];
  const missing=lessons.advice(round(state,'',allies),[deck]);
  assert.equal(missing.options[0].conditional,true);
  assert.match(missing.move,/세나.*미확인/);
  for(const stars of [0,2,3]){
    const own=[{...unit('세나',4,1),stars},...allies];
    const result=lessons.advice(round(state,'',own),[deck,{...deck,title:'대안'}]);
    assert.equal(result.budget.purchase,null);
    assert.equal(result.budget.alternative,null);
    assert.doesNotMatch([result.budget.roll,result.move,result.lesson?.reason].join(' '),/유료 리롤 최대|리롤 구간/);
  }
});
test('frontline equipment rules out a missing-gear lesson even when its wearer is unnamed',()=>{
  const front=unit('나서스'),back=unit('애쉬',4,6,['a','b']);
  const rack={row:2,column:1,unitId:'',estimate:true,items:['DA_BrambleVest']};
  const topic=change=>plan(round({},'',[front,back,{...rack,...change}]))?.topic;
  for(const change of [{},{manualName:true},{gearConfirmed:true},{unitId:front.unitId},
      {items:['DA_BrambleVest','b'],recoveredItemIndices:[1]}]){
    assert.notEqual(topic(change),'gear');
  }
  for(const change of [{items:[]},{items:null},{resultItemIndex:0},{recoveredItemIndices:[0]},
      {frame:'opening-late'},{later:true},{opening:false},{row:3},
      {items:['DA_ThiefsGloves','a','b'],recoveredItemIndices:[0]}]){
    assert.equal(topic(change),'gear');
  }
});
test('unnamed equipment cannot supply a deck match, a purchase, or a level-up lesson',()=>{
  const back=unit('애쉬',4,6),state={stage:'4-1',level:8,gold:57,health:70};
  const deck={units:['애쉬','룰루','애니'].map(name=>({id:unit(name).unitId,name,items:[shojin]})),
    strategy:'리롤',level:8,carryCost:2};
  const rack={row:1,column:2,unitId:'',manualName:true,estimate:true,items:[shojin,'b']};
  const baseline=lessons.advice(round(state,'',[back]),[deck]);
  for(const row of [1,4]){
    const r=round(state,'',[back,{...rack,row}]),before=structuredClone(r);
    assert.deepEqual(lessons.advice(r,[deck]),baseline);
    assert.deepEqual(r,before);
  }
});
test('coaching counts the glove once and excludes later-frame equipment from backline totals',()=>{
  const front=unit('나서스'),back=unit('애쉬',4,6,['a','b']);
  for(const changed of [{items:['a','DA_ThiefsGloves','b']},{recoveredItemIndices:[1]},
      {resultItemIndex:1},{frame:'opening-late'},{opening:false}]){
    assert.notEqual(plan(round({},'',[front,{...back,...changed}]))?.topic,'gear');
  }
  assert.equal(plan(round({},'',[front,{...back,gearConfirmed:true}])).topic,'gear');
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
