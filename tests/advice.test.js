const test = require('node:test');
const assert = require('node:assert/strict');
const coach = require('../advice.js');
const armory = require('../armory.json');
const roster = require('../catalog.json');
const lessons = require('../lesson-guide.js');
test('video analysis is conditional on fresh validated sources, matching board and stage',()=>{
  const date='2026-12-27',id='video_x1234';
  const units=['키아나','이블린','그라가스'].map(name=>({name,id:roster.units.find(u=>u.name===name).id,items:[]}));
  const card={at:155,when:'4스테이지 중반에 앞줄이 강할 때',action:'같은 탱커를 먼저 공격하세요.',topic:'position',carry:'키아나',partner:'이블린'};
  const entry={duration:810,checked:date,cards:[card]};
  const clip={id,date,views:50000,channel:'강의',title:'예시'};
  const data={patch:'19.2b',revision:roster.notes.revision,checked:date,analysisVersion:2,analysis:{[id]:entry},videos:[clip],
    decks:[{title:'키아나',strategy:'리롤',level:6,top:52,avg:4.34,games:20000,op:'A',tier:'S',units}]};
  const own=units.map(u=>({unitId:u.id,items:[]}));
  const round={state:{stage:'4-5',health:62,gold:56,level:6},boards:{own:{units:own}}};
  const get=(r=round,extra={})=>lessons.advice(r,lessons.live({...data,...extra},roster,date));
  assert.equal(get().options[0].insights[0].at,155);
  const move=get().move;
  const hidden=()=>assert.deepEqual(get().options[0].insights,[]);
  own[1].later='banner';hidden();delete own[1].later;
  for(const stage of ['3-5','4-1','5-1','']){round.state.stage=stage;hidden()}
  round.state.stage='4-5';
  for(const patch of [{at:810},{at:-1},{topic:'other'},{partner:'모르는 기물'},{action:'<script>alert(1)</script>'},
      {action:'바닥을 긁고 10렙을 가세요.'},{when:'3연패 중일 때 판단하세요.'}]){
    entry.cards=[{...card,...patch}];hidden();
  }
  entry.cards=[card];
  for(const when of ['4-1에 앞줄이 강할 때','3연승 중일 때']){
    entry.cards=[{...card,when}];
    assert.deepEqual(get({...round,streak:'2연승'}).options[0].insights,[]);
  }
  entry.cards=[card];
  clip.views=49999;hidden();clip.views=50000;
  entry.checked='2026-12-28';hidden();entry.checked=date;
  const unsupported=get(round,{analysisVersion:1});
  assert.equal(unsupported.move,move);
  assert.deepEqual(unsupported.options[0].insights,[]);
  entry.cards=[{...card,carry:'',partner:'',topic:'win_streak'}];
  data.general=[clip];data.videos=[];
  assert.equal(get().general,undefined);
  assert.equal(get({...round,streak:'2연승'}).general.at,155);
  assert.equal(get({...round,viewBlocked:true}),null);
});
test('reviewed clips require an exact patch, partners, views and visible equipment',()=>{
  const date='2026-12-27';
  const clip={id:'m9uFmPpDUww',title:'19.2b',date,views:50000,channel:'노우리'};
  const units=['세나','자야','오공'].map(name=>({
    id:roster.units.find(u=>u.name===name).id,name,items:['DA_SpearOfShojin']
  }));
  function deck(patch,video,team=units) {
    return lessons.live({patch,videos:[video],revision:roster.notes.revision,checked:date,
      decks:[{title:'세나',strategy:'리롤',level:7,top:52,avg:4.34,games:20000,op:'A',tier:'S',units:team}]},roster,date)[0];
  }
  const d=deck('19.2b',clip);
  assert.equal(d.tips[0].at,662);
  assert.deepEqual(deck('19.2c',clip).tips,[]);
  assert.deepEqual(deck('19.2b',{...clip,views:49999}).tips,[]);
  assert.deepEqual(deck('19.2b',{...clip,id:'fakeid12345'}).tips,[]);
  assert.deepEqual(deck('19.2b',clip,[units[0],units[2],{...units[1],...roster.units.find(u=>u.name==='잭스'),items:[]}]).tips,[]);
  const own=units.map(u=>({unitId:u.id,items:[]}));
  const review={boards:{own:{units:own}},state:{stage:'3-1',gold:56,health:76,level:7},streak:'3연승'};
  const plan=()=>lessons.advice(review,[d]);
  assert.equal(plan().principle.at,160);
  assert.equal(plan().options[0].missing.length,1);
  assert.equal(plan().budget.purchase,null);
  assert.doesNotMatch(plan().move,/리롤 구간/);
  own[1].items=['DA_SpearOfShojin'];
  assert.deepEqual(plan().options[0].worn,[]);
  assert.doesNotMatch(plan().move,/리롤 구간/);
  own[0].items=own[1].items;
  assert.equal(plan().options[0].worn.length,1);
  // Verifying an item does not verify the carry's star rank.
  assert.equal(plan().budget.purchase,null);
  assert.match(plan().move,/성급 확인/);
  own[0].stars=1;
  assert.match(plan().move,/리롤 구간/);
  assert.equal(plan().budget.purchase,3);
  assert.equal(plan().budget.candidate,'세나');
  review.state.gold=54;
  assert.match(plan().move,/세나.*55G/);
  review.state.gold=55;
  assert.match(plan().move,/세나.*최대 1회/);
  assert.equal(lessons.advice(review,[d,{...d,title:'대안'}]).budget.purchase,null);
  own[0].estimate=true;
  assert.equal(plan().budget.purchase,null);
  review.state.gold=52;
  assert.match(plan().move,/저축 우선.*53G/);
  review.state.gold=55;
  own[0].manualName=true;
  assert.equal(plan().budget.purchase,3);
  delete own[0].manualName;
  delete own[0].estimate;
  own[0].stars=3;
  assert.equal(plan().budget.purchase,null);
  delete own[0].stars;
  review.streak='10연패';
  assert.equal(plan().principle.at,355);
  delete review.state.health;
  assert.equal(plan().principle,undefined);
});
test('live tier evidence is patch-bound and coaching ignores late or scouted units',()=>{
  const sample = {schema:1,checked:'2026-12-27',patch:'19.2b',revision:roster.notes.revision,videos:[],
    decks:[{title:'학살자 비에고',strategy:'리롤',level:7,top:52,avg:4.34,games:20000,op:'A',tier:'S',
      units:['비에고','브라이어','아무무'].map(name=>({id:roster.units.find(u=>u.name===name).id,name,items:['DA_InfinityEdge']}))}]};
  const decks=lessons.live(sample,roster,sample.checked);
  assert.equal(decks.length,1);
  assert.equal(lessons.live(sample,roster,'2026-12-30').length,0);
  assert.equal(lessons.live(sample,roster,sample.checked,['19.2c']).length,0);
  assert.equal(lessons.live({...sample,revision:'later'},roster,sample.checked).length,0);
  const round={state:{stage:'4-2',gold:'52',health:'16 · 전투 전',level:7},
    boards:{own:{units:decks[0].units.map(u=>({unitId:u.id,items:u.items}))}}};
  const advice=lessons.advice(round,decks,{verdict:'패배',state:{stage:'4-1',health:'25 · 전투 전'}});
  assert.equal(advice.damage,9);
  assert.equal(advice.options[0].have.length,3);
  assert.match(advice.move,/생존/);
  assert.equal(lessons.advice(round,decks,{state:{stage:'3-6',health:'25'}}).damage,null);
  assert.equal(lessons.advice({...round,viewBlocked:true},decks),null);
  round.boards.own.units[0].later=true;
  round.boards.own.units[1].later=true;
  assert.deepEqual(lessons.advice(round,decks).options,[]);
});

test('deck lessons require the reviewed patch, recent notes and two high ratings',()=>{
  const issue = lessons.edition, date = issue.checked;
  const video = lessons.sources[issue.video];
  const select = (patches=[], data=issue, src=video, now=date) =>
    lessons.select(roster,patches,now,data,src);
  const cards = select(['19.2','19.1']);
  assert.equal(cards.length,6);
  for(const card of cards) {
    assert.equal(new Set(card.units.map(u=>u.id)).size,3);
    assert.equal(new Set(card.units.map(u=>[u.row,u.column].join())).size,3);
    assert.ok(card.units.every(u=>u.row>=1 && u.row<=4 && u.column>=1 && u.column<=7));
  }
  assert.ok(lessons.rank('19.10')>lessons.rank('19.9c'));
  for(const patch of ['19.2c','19.3','20.1']) assert.deepEqual(select([patch]),[]);
  assert.deepEqual(select([],issue,{...video,patch:'19.2'}),[]);
  assert.deepEqual(select([],issue,{...video,views:49999}),[]);
  assert.equal(select([],issue,{...video,views:50000}).length,6);
  assert.deepEqual(select([],issue,{...video,date:'2020-01-01'}),[]);
  assert.deepEqual(select([],issue,video,'2099-01-01'),[]);
  assert.deepEqual(lessons.select({...roster,notes:{...roster.notes,revision:'new'}},[],date),[]);
  for(const key of ['bunny','moba']) {
    assert.deepEqual(select([],{...issue,decks:[{...issue.decks[0],[key]:'B'}]}),[]);
  }
  assert.ok(lessons.basics.every(([, ,key])=>lessons.sources[key].views>=50000));
});
test('only a single confirmed PvP loss between consecutive pre-fight readings yields a damage scenario',()=>{
  const now={state:{stage:'4-2',health:'40 · 전투 전',gold:'57',level:7}};
  const lost={verdict:'패배',state:{stage:'4-1',health:'55 · 전투 전'}};
  const plan=(current=now,previous=lost)=>lessons.advice(current,[],previous);
  assert.equal(plan().budget.hits,3);
  assert.equal(plan().damage,15);
  assert.equal(plan({state:{stage:'3-6',health:'30 · 전투 전'}},
    {verdict:'패배',state:{stage:'3-5',health:'45 · 전투 전'}}).budget.hits,2);
  for(const previous of [null,{...lost,viewBlocked:true},{...lost,verdict:'승리'},{...lost,verdict:'판단 보류'},
      {...lost,verdict:undefined}, ...[{health:55},{health:'55 · 전투 후'},{healthSource:'partial'},
        {stage:'4-0'},{stage:'3-1'},{health:'40 · 전투 전'},{health:'35 · 전투 전'}]
          .map(change=>({...lost,state:{...lost.state,...change}}))]){
    assert.equal(plan(now,previous).damage,null);
    assert.equal(plan(now,previous).budget.hits,null);
  }
  for(const next of ['4-4','4-5','4-7','1-2','0-2','4-8']){
    const prior=next.slice(0,2)+(Number(next[2])-1);
    assert.equal(plan({state:{...now.state,stage:next}},{...lost,state:{...lost.state,stage:prior}}).damage,null);
  }
  for(const health of [40,'40 · 전투 중','40 · 전투 후','확인 필요','미확인','0 · 전투 전','0',null]){
    const result=plan({state:{...now.state,health}});
    assert.equal(result.damage,null);
    assert.equal(result.budget.hits,null);
    assert.ok(result.budget.current);
  }
  assert.match(plan({state:{...now.state,health:'미확인'}}).reason,/4-1 전투 전 체력은 55/);
});

test('provisional and legacy combat HP stay visible without a survival countdown',()=>{
  const lost={verdict:'패배',state:{stage:'3-1',health:'44 · 전투 전'}};
  const state={stage:'3-2',health:15,gold:58,level:7};
  for(const entry of [{state:{...state,healthSource:'combat'}},{state:{...state,healthSource:'partial'}},
      {state,streakReadings:{}},{state,perspectives:[],analysisProvider:'cloud'}]){
    const result=lessons.advice(entry,[],lost);
    assert.match(result.health.label,/15 .*추정/);
    assert.equal(result.damage,null);
    assert.equal(result.budget.hits,null);
    assert.doesNotMatch(result.reason,/탈락/);
    if(result.health.partial)assert.doesNotMatch(result.move,/생존 우선|리롤 구간/);
    else assert.match(result.move,/추정 체력이 맞다면/);
  }
  assert.match(lessons.healthInfo({state:{health:'25 · 전투 후'}}).label,/전투 후/);
});

test('round calculator handles partial evidence, survival and capped interest',()=>{
  const a=lessons.compare({gold:'36 · 전투 전',health:'24 · 전투 전',damage:12,cost:16,purchase:4});
  assert.equal(a.hits,2);
  assert.equal(a.rolls,1);
  assert.match(a.level,/잔액 20G · 이자 −1G/);
  assert.equal(lessons.compare({gold:60,purchase:4}).rolls,3);
  assert.equal(lessons.compare({gold:50}).rolls,0);
  assert.equal(lessons.compare({gold:'미확인',damage:0}).rolls,null);
  assert.equal(lessons.compare({health:50,damage:0}).hits,null);
  assert.equal(lessons.compare({gold:'36 → 18'}).rolls,null);
});
test('a one-copy reserve respects interest cliffs, free cash and uncertain targets',()=>{
  const calc=(gold,purchase)=>lessons.compare({gold,purchase});
  assert.deepEqual([1,2,3,4,5,7].map(p=>calc(60,p).rolls),[4,4,3,3,2,1]);
  assert.deepEqual([49,50,51,54,55,56].map(g=>calc(g,4).rolls),[2,0,0,0,0,1]);
  assert.match(calc(51,4).roll,/구매비 3G 부족/);
  assert.match(calc(54,4).roll,/구매 가능.*0회/);
  assert.equal(calc(9,5).alternative,null);
  assert.equal(calc(60,2).alternative.rolls,9);
  assert.equal(calc(60,2).alternative.keep,40);
  assert.match(calc(50).roll,/구매 여유 없음/);
  assert.match(calc(52).roll,/2G 이하만/);
  for(const invalid of [null,undefined,'',0,-1,2.5,100]){
    const result=calc(60,invalid);
    assert.equal(result.rolls,null);
    assert.match(result.roll,/1~5G 가정.*2~4회/);
    assert.match(result.alternative.text,/7~9회/);
  }
  assert.equal(calc('미확인',2).alternative,null);
});

test('a held or malformed balance never produces an interest or roll budget',()=>{
  for(const gold of ['확인 필요','50 → 40','미확인',[],[50],{value:50},'50 (추정)']){
    const plan=lessons.advice({state:{gold,level:7,health:60},streak:'3연승'},[]);
    assert.equal(plan.budget.current,null);
    assert.equal(plan.budget.alternative,null);
    assert.equal(plan.principle,undefined);
    assert.doesNotMatch(plan.budget.save+plan.budget.roll,/기본 이자 \+|유료 리롤 최대/);
  }
  assert.equal(lessons.compare({gold:'0'}).current.high,0);
});

test('each paid roll ceiling is maximal after reserving a copy and the interest floor',()=>{
  for(let gold=0;gold<=120;gold++)for(const purchase of [1,2,3,4,5,7]){
    const {current,alternative}=lessons.compare({gold,purchase});
    for(const b of [current,alternative].filter(Boolean)){
      assert.ok(b.rolls>=0 && Number.isInteger(b.rolls));
      if(b.keep+purchase>gold)assert.equal(b.rolls,0);
      else assert.ok(gold-2*b.rolls-purchase>=b.keep);
      assert.ok(gold-2*(b.rolls+1)-purchase<b.keep);
    }
  }
});
const items = new Map(armory.items.map(i=>[i.id,i]));
function wearer(id, ...equipment) {
  const unit=roster.units.find(u=>u.id===id);
  return {unit,profile:armory.profiles[id],items:equipment.map(k=>items.get('DA_'+k))};
}
test('only suggests an eligible ally with a free slot',()=>{
  const tank=wearer('DA_Lillia19','InfinityEdge');
  const carry=wearer('DA_Varus19');
  const plan=coach.buildPlan([tank,carry],items)[0];
  assert.match(plan.title,/릴리아 → 바루스/);
  carry.team=1;
  assert.doesNotMatch(coach.buildPlan([tank,carry],items)[0].title,/→/);
  carry.team=0;
  carry.items=[items.get('DA_ThiefsGloves')];
  assert.doesNotMatch(coach.buildPlan([tank,carry],items)[0].title,/→/);
});
test('a result supplement proves neither a wrong assignment nor a free recipient slot',()=>{
  const tank=wearer('DA_Lillia19','InfinityEdge');
  const carry=wearer('DA_Varus19','RedBuff','Deathblade','WarmogsArmor');
  carry.resultItemIndex=2;
  assert.doesNotMatch(coach.buildPlan([tank,carry],items)[0].title,/→/);
  assert.ok(!coach.buildPlan([carry],items).some(p=>p.key==='M'));
  const imported={...wearer('DA_Varus19','RedBuff','Deathblade'),slot:{slotUnverified:true}};
  assert.doesNotMatch(coach.buildPlan([tank,imported],items)[0].title,/→/);
  delete imported.slot.slotUnverified;
  assert.match(coach.buildPlan([tank,imported],items)[0].title,/릴리아 → 바루스/);
  delete carry.resultItemIndex;
  assert.ok(coach.buildPlan([carry],items).some(p=>p.key==='M'));
});
test('unknown champion cannot be assigned a role from equipment',()=>{
  const h=wearer('unknown','TitansResolve','HandOfJustice','Component_NegatronCloak');
  assert.equal(coach.assess(h.items[1],h),null);
  const plan=coach.buildPlan([{...h,location:'전열 오른쪽'}],items)[0];
  assert.match(plan.test,/적응형 투구/);
  assert.ok(plan.proof.includes(h.items[0].passive));
});
test('potential overlap, missing shred, weak evidence for damage type',()=>{
  const carry=wearer('DA_19_Ahri','Morellonomicon');
  const tank=wearer('DA_Lillia19','SunfireCape');
  const enemy={...wearer('unknown','EdgeOfNight'),team:1};
  const plans=coach.buildPlan([carry,tank,enemy],items);
  assert.ok(plans.some(p=>p.title.includes('파쇄')));
  assert.ok(plans.some(p=>p.title.includes('상처')));
  assert.ok(!plans.some(p=>p.key==='R'));
  carry.items.push(items.get('DA_VoidStaff'));
  assert.ok(!coach.buildPlan([carry,tank],items).some(p=>p.title.includes('파쇄 공급원')));
});

test('coverage counts duplicate slots and keeps unknown opponent items separate',()=>{
  const missing={team:1,items:['c']};
  const holders=[{team:0,items:['a']},{team:1,unit:{id:'b'},items:['a','a']},missing,{team:1,items:[]}];
  const result=coach.allocation(holders,1);
  assert.equal(result.total,3);
  assert.equal(result.linked,2);
  assert.deepEqual(result.unknown,[missing]);
});

test('both kinds of gloves keep their temporary rolls out of all transfer and opponent plans',()=>{
  for (const glove of ['ThiefsGloves','ThiefsGlovesRadiant']) {
    const tank=wearer('DA_Lillia19','InfinityEdge','Deathblade',glove);
    const carry=wearer('DA_Varus19',glove);
    const stats=coach.allocation([{...tank,team:0},{...tank,team:0,unit:null}],0);
    assert.equal(stats.total,2);
    assert.equal(stats.linked,1);
    assert.deepEqual(stats.unknown[0].items,[tank.items[2]]);
    assert.equal(tank.items.length,3);
    assert.ok(coach.isRoll(tank,tank.items[0]));
    assert.ok(!coach.isRoll(tank,tank.items[2]));
    assert.equal(coach.assess(tank.items[0],tank),null);
    assert.deepEqual(coach.picks(tank,items),[]);
    assert.deepEqual(coach.buildPlan([tank,{...tank,team:1}],items),[]);
    const normal=wearer('DA_Lillia19','InfinityEdge');
    assert.doesNotMatch(coach.buildPlan([normal,carry],items)[0].title,/→/);
  }
});

const names = new Set(['DA_Lillia19','DA_Varus19']);
const rack=(team,x,...ids)=>({team,x,y:.4,items:ids.map(id=>({id}))});
test('corrections follow a rack and an item occurrence, never a holder index',()=>{
  const a=rack(0,.3,'x','y','x'), b=rack(1,.3,'x','y','x');
  const edit=coach.bindEdits([a,b],null,names);
  Object.assign(edit.changes,{0:'DA_Varus19','0-2':true,1:'?'});
  const saved=JSON.parse(JSON.stringify(edit.snapshot().data));
  const again=coach.bindEdits([b,rack(0,.3,'x','x','y')],saved,names);
  assert.deepEqual(again.changes,{0:'?',1:'DA_Varus19','1-1':true});
  assert.equal(again.snapshot().skipped,0);
  delete again.changes[1];
  delete again.changes['1-1'];
  assert.deepEqual(coach.bindEdits([a,b],again.snapshot().data,names).changes,{1:'?'});
});
test('new gear, a position change, missing unit or ambiguous detection suspends manual edits',()=>{
  const a=rack(0,.43,'x','x');
  const edit=coach.bindEdits([a],null,names);
  edit.changes[0]='DA_Lillia19';
  const saved=edit.snapshot().data;
  for(const rows of [[rack(0,.43,'x')],[rack(0,.43,'x','z')],[rack(1,.43,'x','x')],[{...a,y:.42}],[a,a],[]]){
    const restored=coach.bindEdits(rows,saved,names);
    assert.deepEqual(restored.changes,{});
    assert.equal(restored.snapshot().skipped,1);
  }
  const duplicate=coach.bindEdits([a,a],null,names);
  duplicate.changes[1]='DA_Varus19';
  assert.equal(duplicate.snapshot().ambiguous,true);
  assert.equal(duplicate.snapshot().data.records.length,0);
  assert.deepEqual(coach.bindEdits([a],saved,new Set()).changes,{});
});
test('saving a different entry retains pending corrections without applying them to an opponent',()=>{
  const a=rack(0,.42,'x'), b=rack(1,.42,'x');
  const edit=coach.bindEdits([a],null,names);
  edit.changes['0-0']=true;
  const next=coach.bindEdits([b],edit.snapshot().data,names);
  next.changes[0]='?';
  assert.equal(next.snapshot().skipped,1);
  assert.deepEqual(coach.bindEdits([a,b],next.snapshot().data,names).changes,{'0-0':true,1:'?'});
});
test('legacy, duplicate and malformed correction records cannot assign a unit',()=>{
  const a=rack(0,.3,'x');
  const edit=coach.bindEdits([a],null,names);
  edit.changes[0]='DA_Varus19';
  const [record]=edit.snapshot().data.records;
  for(const records of [[null],[record,record],[{...record,omit:['invalid']}],[{...record,unit:'bad'}]]){
    assert.deepEqual(coach.bindEdits([a],{format:2,records},names).changes,{});
  }
  assert.deepEqual(coach.bindEdits([a],{0:'DA_Lillia19'},names).changes,{});
});

test('the item coach proposes the exact occupied slots for experiments but never binds a review row',()=>{
 const front=wearer('DA_Lillia19','InfinityEdge');
 const weak={...wearer('DA_Varus19'),stars:1};
 const strong={...wearer('DA_Varus19'),stars:3};
 const team=[front,weak,strong];
 assert.equal(coach.buildPlan(team,items)[0].transfer,undefined);
 team.forEach((h,i)=>h.slot={id:h.unit.id,row:i?4:1,column:i+1});
 assert.deepEqual(coach.buildPlan(team,items)[0].transfer,{from:front.slot,to:strong.slot,item:'DA_InfinityEdge'});
 strong.items.push(items.get('DA_ThiefsGlovesRadiant'));
 assert.equal(coach.buildPlan(team,items)[0].transfer.to,weak.slot);
 weak.team=1;
 assert.equal(coach.buildPlan(team,items)[0].transfer,undefined);
});


test('point corrections follow one marker, keep independent spells and leave raw detections untouched',()=>{
  const units=new Map(roster.units.map(u=>[u.id,u]));
  const [a,b,c]=roster.units;
  const rack={team:1,x:.5,y:.24,items:[{id:'coat'}]};
  const point={team:1,x:.55,y:.24};
  const observed={aspect:2,holders:[rack],points:[point,{...rack}]};
  const {anchors,lookup}=coach.boardAnchors(observed);
  assert.equal(anchors.length,2);
  assert.equal(lookup(1,{x:.5501,y:.2399}),1);
  assert.equal(lookup(0,point),-1);
  const {changes,snapshot}=coach.bindEdits(anchors,null,units);
  changes[1]=b.id;
  const row={gear:observed,teams:[[],[{id:a.id,source:'교전 스킬 추정'}]],
    bodyMatches:[{...point,id:a.id,equipped:false},{...point,id:c.id,frame:'opening-alt'}]};
  const original=JSON.stringify(row);
  const result=coach.correctedRow(row,anchors,lookup,changes,units);
  assert.equal(JSON.stringify(row),original);
  assert.deepEqual(result.teams[1].map(u=>u.id),[a.id,b.id]);
  assert.deepEqual(result.bodyMatches.map(m=>m.id),[c.id,b.id]);
  const saved=snapshot().data;
  assert.equal(coach.bindEdits(anchors,saved,units).changes[1],b.id);
  const changed=coach.boardAnchors({...observed,holders:[rack,{...point,items:[{id:'new'}]}]});
  assert.deepEqual(coach.bindEdits(changed.anchors,saved,units).changes,{});
  assert.equal(coach.boardAnchors({...observed,points:[point,point]}).lookup(1,point),-1);
});

test('rejecting a visual name does not keep it as an inferred piece',()=>{
  const units=new Map(roster.units.map(u=>[u.id,u]));
  const p={team:0,x:.4,y:.31};
  const gear={aspect:2,holders:[],points:[p]};
  const {anchors,lookup}=coach.boardAnchors(gear);
  const id=roster.units[0].id;
  const result=coach.correctedRow({gear,bodyMatches:[{...p,id}],teams:[[{id,source:'외형·명단 대조'}],[]]},
    anchors,lookup,{0:'?'},units);
  assert.equal(result.teams[0].length,0);
  assert.equal(result.bodyMatches.length,0);
});

test('wearer edits remove the old rack-only guess from unplaced units after restoring edits',()=>{
  const units=new Map(['A','B'].map(id=>[id,{id,label:id}]));
  const point={team:1,x:.5,y:.239};
  const items=new Map([['bow',{id:'bow'}]]);
  for(const source of ['교전 장비·결과 대조','재대결 기물 추적','상대 외형 AI 추정']){
    const observed={aspect:2,points:[point],holders:[{...point,items:[{id:'bow'}],unitId:'A',unitSource:source}]};
    const row={gear:observed,teams:[[],[{id:'A',source}]]};
    const before=structuredClone(row);
    const {anchors,lookup}=coach.boardAnchors(observed);
    for(const id of ['?','B']){
      const first=coach.bindEdits(anchors,null,units,items);
      first.changes[0]=id;
      const restored=coach.bindEdits(anchors,first.snapshot().data,units,items);
      const shown=coach.correctedRow(row,anchors,lookup,restored.changes,units);
      const holders=coach.displayedHolders(anchors,lookup,observed,shown,restored.changes,{units,items,gear:{}});
      const side=require('../review-board.js').infer({row:shown,holders,observed,units})[1];
      assert.equal(side.units[0].unitId,id==='?'?'':'B');
      assert.deepEqual(side.units[0].items,['bow']);
      assert.deepEqual(side.unplaced,[],source);
      assert.deepEqual(shown.teams[1].map(u=>u.id),id==='?'?[]:['B']);
      restored.reset(0);
      assert.deepEqual(coach.correctedRow(row,anchors,lookup,restored.changes,units),before);
      assert.deepEqual(row,before);
    }
  }
});

test('wearer edits preserve independent names, a second sighting and confirmed results',()=>{
  const units=new Map([['A',{id:'A'}]]);
  const p={team:1,x:.5,y:.239},other={...p,x:.55};
  const source='교전 장비·결과 대조';
  const observed={aspect:2,points:[p,other],holders:[{...p,items:[{id:'bow'}],unitId:'A',unitSource:source}]};
  const {anchors,lookup}=coach.boardAnchors(observed);
  for(const [basis,more] of [
    ['교전 스킬 추정',{}],['최종 결과 대조',{}],['기물 외형 추정',{}],[source,{confirmed:[1]}],
    [source,{bodyMatches:[{...other,id:'A'}]}],[source,{bodyMatches:[{...p,id:'A',frame:'opening-alt'}]}]
  ]){
    const row={gear:observed,teams:[[],[{id:'A',source:basis,stars:2}]],...more};
    const shown=coach.correctedRow(row,anchors,lookup,{0:'?'},units);
    assert.deepEqual(shown.teams,row.teams);
    assert.deepEqual(shown.bodyMatches,row.bodyMatches||[]);
  }
});

test('wearer edits respect the exact marker and source even without an item rack',()=>{
  const units=new Map([['A',{id:'A'}]]);
  const p={team:1,x:.5,y:.239},source='상대 외형 AI 추정';
  const gear={aspect:2,points:[p],holders:[]};
  const {anchors,lookup}=coach.boardAnchors(gear);
  for(const field of ['bodyMatches','positionMatches']){
    for(const basis of [source,'교전 스킬 추정']){
      const row={gear,teams:[[],[{id:'A',source:basis}]], [field]:[{...p,id:'A',source}]};
      const edited=coach.correctedRow(row,anchors,lookup,{0:'?'},units);
      assert.deepEqual(edited[field],[]);
      assert.deepEqual(edited.teams[1],basis===source?[]:row.teams[1]);
    }
  }
});

test('manual loadout survives marker reordering but not a changed location, side or equipment',()=>{
  const a=rack(1,.4), b=rack(1,.6,'DA_InfinityEdge');
  const load={ids:['DA_InfinityEdge','DA_InfinityEdge'],stars:2,unit:'DA_Lillia19'};
  const edit=coach.bindEdits([a,b],null,names,items);
  edit.changes['load:0']=load;
  edit.changes[0]='DA_Lillia19';
  const saved=JSON.parse(JSON.stringify(edit.snapshot().data));
  const again=coach.bindEdits([b,a],saved,names,items);
  assert.deepEqual(again.changes,{'load:1':load,1:'DA_Lillia19'});
  for(const rows of [[a,a],[{...a,team:0}],[{...a,x:.46}],[rack(1,.4,'DA_Deathblade')]]) {
    const missing=coach.bindEdits(rows,saved,names,items);
    assert.deepEqual(missing.changes,{});
    assert.equal(missing.snapshot().skipped,1);
  }
  for(const row of [{...load,stars:7},{...load,unit:'bad'},{...load,ids:['nope']},{...load,ids:3},
    {...load,ids:['DA_ThiefsGloves','DA_InfinityEdge']},{...load,ids:Array(4).fill('DA_InfinityEdge')}]) {
    const bad=structuredClone(saved);
    bad.records[0].load=row;
    assert.deepEqual(coach.bindEdits([a],bad,names,items).changes,{});
  }
  assert.equal(coach.validEquipment([],items),true);
  assert.equal(coach.validEquipment(['DA_ThiefsGloves'],items),true);
  assert.equal(coach.validEquipment([armory.items.find(i=>!i.equipable).id],items),false);
});

test('new items stay with the observed point and manual stars cannot follow a different champion',()=>{
  const units=new Map(roster.units.map(u=>[u.id,u]));
  const point={team:1,x:.5,y:.239};
  const gear={holders:[],points:[point],aspect:2};
  const {anchors,lookup}=coach.boardAnchors(gear);
  const [a,b]=roster.units;
  const row={gear,bodyMatches:[{...point,id:a.id}],teams:[[],[{id:a.id}]]};
  const original=structuredClone(row);
  const load={stars:3,unit:a.id,ids:['DA_InfinityEdge','DA_InfinityEdge']};
  const render=(changes,r=row)=>coach.displayedHolders(anchors,lookup,gear,r,changes,{units,items,gear:armory});
  const [direct]=render({'load:0':load});
  assert.equal(direct.unit.id,a.id);
  assert.equal(direct.stars,3);
  assert.deepEqual(direct.items.map(i=>i.id),load.ids);
  const [other]=render({'load:0':load,0:b.id});
  assert.equal(other.stars,undefined);
  assert.equal(other.unit.id,b.id);
  const [late]=render({'load:0':load},{...row,bodyMatches:[{...point,id:a.id,frame:'opening-alt'}]});
  assert.equal(late.unit,undefined);
  assert.equal(late.stars,undefined);
  assert.deepEqual(row,original);
  assert.deepEqual(render({}),[]);
});

test('a final-board third item belongs only to the verified wearer and intact captured pair',()=>{
  const units=new Map(roster.units.map(u=>[u.id,u]));
  const owner='DA_Draven19', other='DA_Lillia19';
  const pair=['DA_InfinityEdge','DA_Deathblade'], extra='DA_LastWhisper';
  const point={team:1,x:.5,y:.239};
  const worn=[...pair.map(id=>({id,similarity:.96})),{id:extra,similarity:0,fromResult:true}];
  const gear={aspect:2,capture:1,points:[point],
    holders:[{...point,unitId:owner,unitSource:'교전 장비·결과 대조',items:worn}]};
  const row={confirmed:[1],bars:[0,1],teams:[[],[{id:owner,stars:2,source:'최종 결과 대조'}]],gear};
  const original=structuredClone(row);
  const {anchors,lookup}=coach.boardAnchors(gear);
  const render=changes=>coach.displayedHolders(anchors,lookup,gear,row,changes,{units,items,gear:armory})[0];
  const ids=h=>h.items.map(item=>item.id);
  const automatic=render({});
  assert.equal(automatic.unit.id,owner);
  assert.deepEqual(ids(automatic),[...pair,extra]);
  assert.ok(automatic.reason.includes('최종 결과로 보완 '+items.get(extra).name));
  for(const [changes,unitId,expected] of [
    [{0:other},other,pair],
    [{0:'?'},undefined,pair],
    [{'0-0':true},undefined,[pair[1]]],
    [{'0-1':true},undefined,[pair[0]]],
    [{0:other,'load:0':{ids:[extra,'DA_WarmogsArmor'],unit:null,stars:null}},other,[extra,'DA_WarmogsArmor']]
  ]){
    const shown=render(changes);
    assert.equal(shown.unit?.id,unitId);
    assert.deepEqual(ids(shown),expected);
    assert.doesNotMatch(shown.reason,/최종 결과로 보완/);
    assert.deepEqual(render({}),automatic);
  }
  assert.deepEqual(row,original);
});

for(const [label,clue] of Object.entries({
  'result-only':{fromResult:true,similarity:0},reconstructed:{recovered:true,similarity:.67},
  'another capture':{capture:2},'explicitly later':{later:true},'not opening':{opening:false},'alternate frame':{frame:'opening-alt'}
}))
test(label+' healing is excluded from coaching and simulation until verified',()=>{
  const units=new Map(roster.units.map(u=>[u.id,u]));
  const own={team:0,x:.5,y:.518}, enemy={team:1,x:.5,y:.239};
  const pair=['DA_Deathblade','DA_InfinityEdge'],extra='DA_Bloodthirster';
  const observed={aspect:2,capture:1,points:[own,enemy],holders:[
    {...own,unitId:'DA_Varus19',items:[{id:'DA_RedBuff',similarity:.91}]},
    {...enemy,unitId:'DA_Draven19',items:[...pair.map(id=>({id,similarity:.91})),
      {id:extra,similarity:.91,...clue}]}
  ]};
  const row={gear:observed,confirmed:[1],bars:[1,1],teams:[[{id:'DA_Varus19'}],[{id:'DA_Draven19'}]]};
  const {anchors,lookup}=coach.boardAnchors(observed);
  function read(changes){
    const holders=coach.displayedHolders(anchors,lookup,observed,row,changes,{units,items,gear:armory});
    const packet={row,observed,holders,items,units};
    const [own,opponent]=require('../review-board.js').infer(packet);
    return {shown:opponent.units[0].items,linked:coach.allocation(holders,1).linked,holder:holders[1],
      plan:coach.roundPlan(packet,{verdict:'패배',factors:[{}]}),
      draft:require('../hexnote-core.js').reviewDraft({boards:{own,opponent}})[1][0].itemIds};
  }
  const inferred=read({});
  assert.doesNotMatch(inferred.plan.title,/회복 억제/);
  assert.doesNotMatch(inferred.plan.proof,/피바라기/);
  assert.deepEqual(inferred.shown,clue.recovered || clue.fromResult?[...pair,extra]:pair);
  if(clue.recovered){
    assert.deepEqual(read({'1-0':true,1:'DA_Draven19'}).draft,[pair[1]]);
    assert.deepEqual(read({'load:1':{ids:null,unit:'DA_Draven19',stars:3}}).draft,pair);
  }else if(clue.fromResult) assert.deepEqual(inferred.plan,read({'1-2':true}).plan);
  else {
    assert.deepEqual(inferred.holder.heldItemIndices,[2]);
    assert.equal(inferred.holder.slotUnverified,true);
    assert.deepEqual(read({1:'DA_Draven19'}).draft,pair);
    assert.deepEqual(read({'load:1':{ids:null,unit:'DA_Draven19',stars:3}}).draft,pair);
  }
  assert.equal(inferred.linked,2);
  assert.deepEqual(inferred.draft,pair);
  const manual=read({'load:1':{ids:[...pair,extra],unit:null,stars:null}});
  assert.match(manual.plan.title,/회복 억제/);
  assert.deepEqual(manual.draft,[...pair,extra]);
  observed.holders[1].items[2].id=pair[0];
  assert.deepEqual(read({}).draft,pair);
  const duplicate=[...pair,pair[0]];
  assert.deepEqual(read({'load:1':{ids:duplicate,unit:null,stars:null}}).draft,duplicate);
  if(!clue.fromResult && !clue.recovered){
    for(const id of ['DA_ThiefsGloves','DA_ThiefsGlovesRadiant']){
      observed.holders[1].items[2].id=id;
      assert.equal(read({}).draft,null);
      assert.equal(read({}).linked,0);
    }
    observed.holders[1].items[2]={id:extra,capture:1,similarity:.91};
    assert.deepEqual(read({}).draft,[...pair,extra]);
    assert.match(read({}).plan.title,/회복 억제/);
  }
});

test('unresolved comparison is invalidated by any local wearer or equipment edit and restored on reset',()=>{
  const units=new Map(roster.units.map(u=>[u.id,u]));
  const comparison={stage:'4-1',sharedItems:2};
  const gear={holders:[{team:1,x:.5,y:.239,items:[{id:'DA_InfinityEdge'}],comparison}],aspect:2};
  const {anchors,lookup}=coach.boardAnchors(gear);
  const render=changes=>coach.displayedHolders(anchors,lookup,gear,{teams:[[],[]]},changes,{units,items,gear:armory})[0];
  for(const changes of [{0:'?'},{0:roster.units[0].id},{'0-0':true},{'load:0':{ids:[]}}]){
    assert.equal(render(changes).comparison,null);
    assert.deepEqual(render({}).comparison,comparison);
  }
});

function hintFixture(){
  const point={team:1,x:.5,y:.29};
  const hint={id:'A',basis:'외형·장비 후보'};
  const observed={aspect:2,capture:1,points:[{...point,suggestions:[hint]}],
    holders:[{...point,items:[{id:'X'}]}]};
  const source={archived:true,frameKey:n=>n===1?'opening.7':null};
  const row={index:1,stage:'3-2',teams:[[],[]],gear:observed};
  const review={state:{stage:'3-2'},perspectives:[{number:1,view:'내 실제 교전',visibleStage:'3-2'}]};
  const units=new Map([['A',{id:'A'}]]), items=new Map([['X',{id:'X'}]]);
  const {anchors,lookup}=coach.boardAnchors(observed);
  const holders=coach.displayedHolders(anchors,lookup,observed,row,{}, {units,items,gear:{}});
  const piece=require('../review-board.js').infer({row,observed,units,holders})[1].unplaced[0];
  const ctx={observed,lookup,holders,changes:{},units,review,row,source};
  return {ctx,piece,hint};
}
test('a previous review is a manual lead only for the same unedited opening',()=>{
  const {ctx,piece}=hintFixture();
  const point=ctx.observed.points[0], rack=ctx.observed.holders[0];
  const read=()=>coach.rackHints(1,piece,ctx);
  delete point.suggestions;
  point.reviewCandidates=['A','A','missing'];
  assert.deepEqual(read(),[]);
  rack.openingMana=0;
  assert.deepEqual(read(),[{id:'A',basis:'이전 명단·마나'}]);
  ctx.observed.points.push({...point,x:.62});
  assert.deepEqual(read(),[{id:'A',basis:'이전 명단·여러 칸 가능'}]);
  ctx.changes[2]='A';
  assert.deepEqual(read(),[]);
  delete ctx.changes[2];
  ctx.review.perspectives[0].view='정찰';
  assert.deepEqual(read(),[]);
});
test('an opening rack needs a unique bar rather than a projected hex for read-only hints',()=>{
  const {ctx,piece,hint}=hintFixture();
  assert.equal(piece.row,undefined);
  const read=()=>coach.rackHints(1,piece,ctx);
  const before=JSON.stringify({piece,ctx});
  const first=read();
  assert.deepEqual(first,[hint]);
  first[0].id='changed';
  assert.deepEqual(read(),[hint]);
  assert.equal(JSON.stringify({piece,ctx}),before);
  assert.deepEqual(coach.rackHints(0,piece,ctx),[]);
  for(const delta of [{entry:1},{entry:undefined},{later:'opening-alt'},{frame:'opening-late'},
    {capture:2},{items:['Y']},{manualName:true},{gearConfirmed:true},{unitId:'A'}]){
    assert.deepEqual(coach.rackHints(1,{...piece,...delta},ctx),[]);
  }
  for(const changes of [{0:'?'},{0:'A'},{'0-0':true},{'load:0':{ids:['X']}}])
    assert.deepEqual(coach.rackHints(1,piece,{...ctx,changes}),[]);
});

test('unprojected wearer keeps the same edit anchor after a save, rename, gear change and reset',()=>{
  const {ctx,hint}=hintFixture();
  const {row,observed,units}=ctx;
  const comparison={index:2,stage:'4-1',capture:1};
  observed.holders[0].comparison=comparison;
  row.teams[1].push({id:'A',source:'교전 스킬 추정'});
  units.set('B',{id:'B'});
  const original=structuredClone(row);
  const items=new Map(['X','DA_InfinityEdge'].map(id=>[id,{id,equipable:true}]));
  const {anchors,lookup}=coach.boardAnchors(observed);
  const read=saved=>{
    const binding=coach.bindEdits(anchors,saved,units,items);
    const {changes}=binding;
    const shown=coach.correctedRow(row,anchors,lookup,changes,units);
    const holders=coach.displayedHolders(anchors,lookup,observed,shown,changes,{units,items,gear:{}});
    const side=require('../review-board.js').infer({row:shown,observed,units,holders})[1];
    const piece=side.unplaced.find(u=>u.entry===0);
    const context={...ctx,changes,holders};
    assert.equal(side.units.length,0);
    assert.equal(coach.editIndex(1,piece,context),0);
    assert.ok(shown.teams[1].some(u=>u.id==='A' && u.source==='교전 스킬 추정'));
    return {binding,piece,holder:holders[0],hints:coach.rackHints(1,piece,context)};
  };
  const first=read();
  assert.deepEqual(first.hints,[hint]);
  assert.deepEqual(first.holder.comparison,comparison);
  const load={unit:'B',stars:2,ids:['DA_InfinityEdge','DA_InfinityEdge']};
  Object.assign(first.binding.changes,{0:'B','load:0':load});
  const again=read(first.binding.snapshot().data);
  assert.equal(again.piece.unitId,'B');
  assert.equal(again.piece.stars,2);
  assert.deepEqual(again.piece.items,load.ids);
  assert.equal(again.holder.comparison,null);
  assert.deepEqual(again.hints,[]);
  again.binding.changes[0]='?';
  const unknown=read(again.binding.snapshot().data);
  assert.equal(unknown.piece.unitId,'');
  assert.equal(unknown.piece.stars,0);
  unknown.binding.changes['load:0']={unit:null,stars:null,ids:[]};
  const empty=read(unknown.binding.snapshot().data);
  assert.deepEqual(empty.piece.items,[]);
  assert.equal(empty.piece.gearConfirmed,true);
  empty.binding.reset(0);
  const reset=read(empty.binding.snapshot().data);
  assert.deepEqual(reset.piece,first.piece);
  assert.deepEqual(reset.holder.comparison,comparison);
  assert.deepEqual(row,original);
});

test('unprojected wearer never edits another frame, scout, collision, or stale rack',()=>{
  const {ctx,piece}=hintFixture();
  assert.equal(coach.editIndex(1,piece,ctx),0);
  for(const change of [{entry:1},{unitId:'B'},{row:null,column:null},{items:['Y']},
    {frame:'opening-alt'},{later:true},{point:{...piece.point,x:.5001}}])
    assert.equal(coach.editIndex(1,{...piece,...change},ctx),-1,JSON.stringify(change));
  assert.equal(coach.editIndex(0,piece,ctx),-1);
  for(const corrupt of [
    c=>c.observed.points.push({...c.observed.points[0],x:.5001}),
    c=>c.observed.holders.push({...c.observed.holders[0]}),
    c=>c.observed.holders[0].items[0].frame='opening-alt',
    c=>c.observed.holders[0].items[0].later=true,
    c=>c.observed.holders[0].opening=false,
    c=>c.observed.holders[0].items[0].id='Y',
    c=>c.observed.points[0].capture=2, c=>c.holders[0].later=true,
    c=>c.holders[0].opening=false, c=>c.holders[0].anchorIndex=1,
    c=>c.review.viewBlocked=true,c=>c.review.perspectives[0].view='정찰',
    c=>c.review.state.stage='4-2',c=>c.source.frameKey=()=>null
  ]){
    const {ctx,piece}=hintFixture();
    corrupt(ctx);
    ctx.lookup=coach.boardAnchors(ctx.observed).lookup;
    assert.equal(coach.editIndex(1,piece,ctx),-1,String(corrupt));
  }
});
test('reject ambiguous bars, conflicting frames, scouting, and altered rack evidence',()=>{
  for(const corrupt of [
    c=>c.observed.points.push({...c.observed.points[0],x:.5001}),
    c=>c.observed.holders.push({...c.observed.holders[0]}),
    c=>c.observed.points[0].frame='opening-late', c=>c.observed.points[0].capture=2,
    c=>c.observed.holders[0].frame='opening-alt', c=>c.holders[0].later=true,
    c=>c.holders[0].manualGear=true, c=>c.holders[0].manualStars=true,
    c=>c.holders[0].anchorIndex=1, c=>c.holders[0].items=[],
    c=>c.review.viewBlocked=true, c=>c.review.perspectives[0].view='정찰',
    c=>c.review.perspectives[0].visibleStage='4-1', c=>c.review.perspectives=[],
    c=>c.source.frameKey=()=>null
  ]){
    const {ctx,piece}=hintFixture();
    corrupt(ctx);
    ctx.lookup=coach.boardAnchors(ctx.observed).lookup;
    assert.deepEqual(coach.rackHints(1,piece,ctx),[],String(corrupt));
  }
});
test('cross-round choices require the same comparison and its own evidence gate',()=>{
  const {ctx,piece}=hintFixture();
  const read=()=>coach.rackHints(1,piece,ctx);
  const hint={id:'A',basis:'공통 스킬·장비',peer:2};
  ctx.observed.points[0].suggestions=[hint,{...hint}];
  ctx.holders[0].comparison={index:2,capture:3};
  ctx.archiveEvidence=()=>false;
  ctx.source.image=()=>'/local';
  assert.deepEqual(read(),[]);
  ctx.archiveEvidence=(holder,h)=>holder===ctx.holders[0] && h.peer===2 ? ['X'] : false;
  assert.deepEqual(read(),[hint]);
  ctx.holders[0].comparison.index=3;
  assert.deepEqual(read(),[]);
  ctx.holders[0].comparison.index=2;
  ctx.source={image:()=>null};
  assert.deepEqual(read(),[]);
  ctx.source.image=(n,index)=>n===3 && index===2?'/local':null;
  assert.deepEqual(read(),[hint]);
});
test('a readable local crop does not prove a fixed shared item or an unedited peer',()=>{
  const {ctx,piece}=hintFixture();
  const hint={id:'A',basis:'공통 스킬·장비',peer:2};
  ctx.observed.points[0].suggestions=[hint];
  const rack=ctx.observed.holders[0], shown=ctx.holders[0];
  shown.comparison={index:2,capture:1,sharedItems:1};
  ctx.source={image:()=>'/crop'};
  const read=()=>coach.rackHints(1,piece,ctx);
  assert.deepEqual(read(),[hint]);
  for(const item of [{id:'DA_ThiefsGloves'},{id:'DA_ThiefsGlovesRadiant'},
      {id:'X',recovered:true},{id:'X',fromResult:true},{id:'X',similarity:.66}]){
    rack.items=[item];shown.items=[{id:item.id}];piece.items=[item.id];
    assert.deepEqual(read(),[]);
  }
  rack.items=[{id:'X',similarity:.97}];shown.items=[{id:'X'}];piece.items=['X'];
  ctx.localEvidence=()=>false;
  assert.deepEqual(read(),[]);
  ctx.localEvidence=()=>true;
  assert.deepEqual(read(),[hint]);
  shown.comparison.sharedItems=2;
  assert.deepEqual(read(),[]);
});
test('repeated wearer evidence rejects other views and temporary rolls, but keeps both source crops',()=>{
  const item={id:'DA_InfinityEdge',similarity:.95}, point={team:1,x:.5,y:.239};
  function row(index,stage){
    return {index,stage,teams:[[],[{id:'X',source:'교전 스킬 추정'}]],
      gear:{capture:1,aspect:2,version:'v1',patch:'19.2',points:[{...point}],
        holders:[{...point,items:[{...item},{...item}]}]}};
  }
  const here=row(1,'3-1'), there=row(5,'4-2');
  for(const [a,b] of [[here,there],[there,here]]){
    a.gear.holders[0].comparison={...point,index:b.index,stage:b.stage,capture:1,
      aspect:2,sharedItems:2,currentMana:0,openingMana:0};
  }
  const rack=here.gear.holders[0],holder={...rack,items:rack.items.map(m=>items.get(m.id))};
  const hint={id:'X',basis:'공통 스킬·장비',peer:5};
  const check=peer=>coach.checkedPair(here,peer,holder,items,hint,true);
  assert.deepEqual(check(there),[item.id,item.id]);
  for(const change of [{later:true},{opening:false},{frame:'opening-alt'},{capture:2}]){
    for(const k of ['holders','points','items']){
      const other=structuredClone(there);
      Object.assign(k==='items'?other.gear.holders[0].items[0]:other.gear[k][0],change);
      assert.ok(!check(other));
    }
  }
  for(const change of [{id:'DA_ThiefsGloves'},{id:'DA_ThiefsGlovesRadiant'},
      {recovered:true},{fromResult:true},{similarity:.52}]){
    const other=structuredClone(there);
    Object.assign(other.gear.holders[0].items[0],change);
    assert.ok(!check(other));
    assert.ok(!coach.checkedPair(here,other,holder,items,hint));
  }
  const [ref]=coach.comparisonRefs({...holder,comparisonHeld:true});
  assert.equal(ref.index,there.index);
  assert.equal(ref.sharedItems,undefined);
  assert.equal(rack.comparison.sharedItems,2);
});

test('checking the peer edit store is read-only, frame-specific, and fails closed on storage errors',()=>{
  const data=new Map(),store={getItem:k=>data.get(k)??null};
  const key='hexnote.gear.game.5.v1.opening.17.racks.v3';
  const read=()=>coach.peerEdited('game.5',{capture:1,version:'v1'},'opening.17',store);
  assert.equal(read(),false);
  data.set(key.replace('17','18'),JSON.stringify({format:2,records:[{unit:'X'}]}));
  assert.equal(read(),false);
  data.set(key,JSON.stringify({format:2,records:[{unit:'?'}]}));
  assert.equal(read(),true);
  data.set(key,JSON.stringify({format:2,records:[]}));
  assert.equal(read(),false);
  data.set(key,'bad');
  assert.equal(read(),true);
  assert.equal(data.size,2);
});

test('a placed marker without gear retains its original same-round candidate',()=>{
  const {ctx,hint}=hintFixture();
  ctx.observed.holders=[];
  ctx.holders=[];
  ctx.observed.points[0].y=.239;
  ctx.lookup=coach.boardAnchors(ctx.observed).lookup;
  const piece={row:1,column:4,items:[],point:{x:.5,y:.239}};
  assert.deepEqual(coach.rackHints(1,piece,ctx),[hint]);
  assert.deepEqual(coach.rackHints(1,{...piece,row:null},ctx),[]);
});

test('explain the isolated rear gauge only while its automatic evidence remains valid',()=>{
  const holder={unit:roster.units[0],rearCheck:{bars:3}};
  assert.match(coach.rearNote(holder),/후열 3곳/);
  assert.equal(coach.rearNote({...holder,manualName:true}),'');
  assert.equal(coach.rearNote({...holder,manualGear:true}),'');
  assert.equal(coach.rearNote({...holder,unit:null}),'');
});

test('moving a name leaves duplicate items and omitted slots on their observed markers',()=>{
  const a=rack(1,.2,'x','x'), b=rack(1,.6);
  const id='DA_Varus19',load={unit:id,stars:2,ids:['DA_InfinityEdge','DA_InfinityEdge']};
  const state=coach.bindEdits([a,b],null,names,items);
  Object.assign(state.changes,{0:id,'0-1':true,'load:0':load});
  const before=state.snapshot().data;
  const undo=coach.exchangeNames([a,b],state.changes,names,{index:0,id},{index:1,id:''});
  assert.deepEqual(state.changes,{0:'?',1:id,'0-1':true,'load:0':{ids:load.ids,stars:null,unit:null},
    'load:1':{ids:null,stars:2,unit:id}});
  const restored=coach.bindEdits([b,a],state.snapshot().data,names,items);
  assert.equal(restored.changes[0],id);
  assert.equal(restored.changes['load:0'].stars,2);
  assert.deepEqual(restored.changes['load:1'].ids,load.ids);
  assert.equal(restored.changes['1-1'],true);
  assert.ok(undo());
  assert.deepEqual(state.snapshot().data,before);
  assert.ok(!undo());
});

test('swapping names moves only their star overrides, including an empty equipment confirmation',()=>{
  const a=rack(0,.2), b=rack(0,.4,'x');
  const aId='DA_Lillia19',bId='DA_Varus19';
  const changes={'load:0':{unit:aId,stars:3,ids:[]},'load:1':{unit:bId,stars:1,ids:null}};
  const undo=coach.exchangeNames([a,b],changes,names,{index:0,id:aId},{index:1,id:bId});
  assert.deepEqual(changes,{0:bId,1:aId,'load:0':{unit:bId,stars:1,ids:[]},'load:1':{unit:aId,stars:3,ids:null}});
  changes[1]='?';
  assert.equal(undo(),false);
  assert.equal(changes[1],'?');
});

test('reject cross-team moves, missing anchors, identical names and unknown source identities',()=>{
  const anchors=[rack(0,.2),rack(0,.4),rack(1,.6)];
  const changes={};
  const source={index:0,id:'DA_Varus19'};
  for(const target of [{index:2,id:''},{index:1,id:'?'},{index:1,id:source.id},
    {index:0,id:'DA_Lillia19'},{index:-1,id:''},{index:3,id:''}])
    assert.equal(coach.exchangeNames(anchors,changes,names,source,target),null);
  assert.equal(coach.exchangeNames(anchors,changes,names,{index:1,id:''},source),null);
  assert.deepEqual(changes,{});
});

test('Korean initials and whitespace work across name, item, skill and trait fields',()=>{
  assert.ok(coach.searchFilter('ㅍㅇㅋ')('파이크'));
  assert.ok(coach.searchFilter('ㅁㅎㅇㄷㄱ')('무한의 대검'));
  assert.ok(coach.searchFilter('ㅍㅌㅋ')('올라프','펜타킬'));
  assert.ok(coach.searchFilter('단단한바위')('크산테',null,'단단한 바위'));
  assert.ok(coach.searchFilter(' pyke ')('파이크','DA_Pyke19'));
  assert.ok(coach.searchFilter('ㄲㅊ')('까치'));
  assert.ok(!coach.searchFilter('ㅍㅇㅋ')('파이','크산테'));
  assert.ok(!coach.searchFilter('ㄱㄴ')('크산테'));
});

test('swapped visual identities retain roster ranks without mutating observed entries',()=>{
  const a='DA_Lillia19', b='DA_Varus19';
  const gear={aspect:2,holders:[{...rack(1,.3,'x'),unitId:a},{...rack(1,.6,'y'),unitId:b}]};
  const {anchors,lookup}=coach.boardAnchors(gear);
  const row={gear,teams:[[],[{id:a,source:'기물 외형 추정',stars:2},{id:b,source:'외형·마나·위치 추정',stars:3}]]};
  const edited=coach.correctedRow(row,anchors,lookup,{0:b,1:a},names);
  assert.deepEqual(edited.teams[1].map(u=>[u.id,u.stars]),[[a,2],[b,3]]);
  assert.equal(row.teams[1][0].source,'기물 외형 추정');
  assert.equal(row.gear.holders[0].unitId,a);
});

test('legacy edits migrate once, stay on their frame after renumbering, and survive undo',()=>{
  const data={format:2,records:[{unit:'DA_Lillia19',anchor:'a',omit:[]}]};
  const values=new Map([['old.1',JSON.stringify(data)]]);
  const storage={getItem:key=>values.get(key)??null,setItem:(k,v)=>values.set(k,v)};
  assert.deepEqual(coach.readEdits(storage,'opening.24','old.1'),data);
  assert.deepEqual(coach.readEdits(storage,'opening.24','old.2'),data);
  assert.equal(coach.readEdits(storage,'opening-alt.27','old.1'),null);
  assert.equal(coach.readEdits(storage,'opening.25','old.1'),null);
  assert.deepEqual(JSON.parse(values.get('old.1')),data);
  storage.setItem('opening.24',JSON.stringify({format:2,records:[]}));
  assert.deepEqual(coach.readEdits(storage,'opening.24','old.1').records,[]);
});

test('round synthesis separates conditional income, confirmed results and randomized rewards',()=>{
  const enemy={...wearer('DA_Draven19','Deathblade','InfinityEdge'),team:1};
  const row={stage:'4-2',augments:[{id:'DA_CalculatedLoss',name:'계산된 패배'},{id:'DA_Kingslayer',name:'국왕시해자'},{id:'DA_CallToChaos',name:'혼돈의 부름',since:'4-2'}]};
  const packet={row,items,holders:[wearer('DA_Lillia19','WarmogsArmor'),enemy],observed:{priority:'R'}};
  const r={factors:[{}],verdict:'패배'};
  const plan=coach.roundPlan(packet,r);
  assert.match(plan.title,/드레이븐/);
  assert.match(plan.proof,/방어력/);
  assert.match(plan.economics.join(' '),/무료 새로고침/);
  assert.doesNotMatch(plan.economics.join(' '),/6골드/);
  assert.match(coach.roundPlan(packet,{...r,verdict:'승리'}).economics.join(' '),/6골드/);
  assert.equal(coach.roundPlan(packet,{...r,verdict:'판단 보류'}).economics.length,1);
  assert.equal(coach.roundPlan(packet,{...r,viewBlocked:true}),null);
});

test('a later or detached rack is excluded from matchup advice, counts and starting corrections',()=>{
  const p={x:.5,y:.239,team:1};
  const foe={...wearer('DA_Draven19','Deathblade','InfinityEdge'),...p};
  const first={...foe,items:foe.items.map(({id})=>({id}))};
  const later={...first,frame:'opening-late'};
  const observed={aspect:2,points:[p],holders:[later,first]};
  const plan=h=>coach.roundPlan({row:{bars:[1,1]},holders:[h],items,observed},{factors:[{}]});
  assert.match(plan(foe).title,/물리 피해/);
  for(const change of [{frame:'opening-late'},{frame:'opening-late',manualName:true},{x:.51}]){
    assert.match(plan({...foe,...change}).title,/판단 보류/);
    assert.doesNotMatch(JSON.stringify(plan({...foe,...change})),/드레이븐|물리 피해/);
  }
  const {anchors,lookup}=coach.boardAnchors(observed);
  assert.equal(lookup(1,p),1);
  assert.equal(lookup(1,later),-1);
  const unitMap=new Map([[foe.unit.id,foe.unit]]);
  const edits=coach.bindEdits(anchors,null,unitMap,items);
  edits.changes[0]=foe.unit.id;
  const stored=edits.snapshot();
  assert.equal(stored.ambiguous,false);
  assert.deepEqual(coach.bindEdits([first],stored.data,unitMap,items).changes,{});
  const displayed=coach.displayedHolders(anchors,lookup,observed,null,edits.changes,
    {units:unitMap,items,gear:{}});
  const counted=coach.allocation(displayed,1);
  assert.equal(counted.total,2);
  assert.equal(counted.linked,0);
  assert.equal(counted.unknown[0].anchorIndex,1);
});
test('bar-only coaching explains missing evidence without prescribing a direction',()=>{
  const r={factors:[{}],adjustments:[{action:'왼쪽으로',condition:'오른쪽으로'}]};
  const left={team:0,x:.3,y:.32},right={team:1,x:.7,y:.22};
  const plan=(points,bars=[1,1],more={})=>coach.roundPlan({row:{bars,...more},items,holders:[],
    observed:{points,aspect:2}},r);
  for(const p of [plan([left,right]),plan([left,right],[2,2]),plan([left],[1,0]),
        plan([left,right],[2]),plan([left,right],[]),plan([left,{...right,frame:'opening'}]),
        plan([left,right],[1,1],{followup:[{frame:'opening'},{frame:'opening-late'}]})]){
    assert.match(p.title,/판단 보류/);
    assert.match(p.test,/전투 시작 화면.*첫 공격/);
    assert.doesNotMatch(JSON.stringify(p),/왼쪽|오른쪽|한 칸|undefined/);
  }
  assert.match(plan([left,right],[2,2]).proof,/달라요/);
  assert.match(plan([left],[1,0]).proof,/양쪽 전열/);
  assert.match(plan([left,right]).proof,/이동 전/);
  assert.match(plan([left,right],[1,1],{bodyMatches:[{frame:'opening'}]}).proof,/교전 도중/);
});

test('defense comparison uses fixed stats and respects slots, components and mixed damage',()=>{
  const foe={...wearer('DA_Draven19','Deathblade','InfinityEdge'),team:1,index:1};
  const tank={...wearer('DA_Lillia19','WarmogsArmor'),team:0,index:0};
  const plan=(extra=[])=>coach.roundPlan({row:{},items,holders:[tank,...extra,foe],
    observed:{priority:'R'}},{factors:[{}],verdict:'패배'});
  assert.deepEqual(plan().focus,[0,1]);
  assert.match(plan().proof,/40 → 90.*714 → 526/);
  const mage={...wearer('DA_Aurora19','RabadonsDeathcap','JeweledGauntlet'),team:1,index:2};
  assert.match(plan([mage]).proof,/피해 유형을 좁히기 어렵/);
  assert.doesNotMatch(plan([mage]).proof,/1,000/);
  mage.items=[items.get('DA_Component_NeedlesslyLargeRod'),items.get('DA_Component_TearOfTheGoddess')];
  assert.match(plan([mage]).title,/드레이븐/);
  tank.items.push(items.get('DA_BrambleVest'));
  assert.match(plan().proof,/장비를 유지/);
  tank.items=wearer('DA_Lillia19','WarmogsArmor','GargoyleStoneplate','DragonsClaw').items;
  assert.doesNotMatch(plan().proof,/1,000|덤불/);
});

test('an appended recovered icon preserves prior manual edits at an unambiguous anchor',()=>{
  const original=rack(1,.4,'DA_Deathblade');
  const binding=coach.bindEdits([original],null,names,items);
  binding.changes[0]='DA_Lillia19';
  const saved=binding.snapshot().data;
  const updated={...original,items:[...original.items,{id:'DA_InfinityEdge',recovered:true}]};
  assert.equal(coach.bindEdits([updated],saved,names,items).changes[0],'DA_Lillia19');
  assert.deepEqual(coach.bindEdits([updated,original],saved,names,items).changes,{});
  assert.deepEqual(coach.bindEdits([{...updated,x:.6}],saved,names,items).changes,{});
});

test('refreshing an inferred rack keeps edits tied to the icons actually seen',()=>{
  const a='DA_InfinityEdge',b='DA_Deathblade',c='DA_Bloodthirster',unit='DA_Varus19';
  const pair=rack(1,.4,a,b), other=rack(0,.3,a);
  const extra={...pair,items:[...pair.items,{id:c,recovered:true}]};
  const bind=(h,data)=>coach.bindEdits([h,other],data,names,items);
  for(const ids of [null,[a,b,c]]){
    const load={ids,unit,stars:3};
    const saved=bind(pair);
    Object.assign(saved.changes,{0:unit,'load:0':load,'0-0':true});
    const updated=bind(extra,saved.snapshot().data);
    updated.changes[1]='?';
    const again=bind(rack(1,.4,b,a),JSON.parse(JSON.stringify(updated.snapshot().data)));
    assert.deepEqual(again.changes,{0:unit,'load:0':load,'0-1':true,1:'?'});
    assert.equal(again.snapshot().skipped,0);
    for(const changed of [{...pair,x:.42},{...pair,team:0},rack(1,.4,a,c),rack(1,.4,a,b,c)]){
      assert.deepEqual(bind(changed,updated.snapshot().data).changes,{1:'?'});
    }
  }
});

test('recovered exclusions distinguish duplicates, omissions of directly seen copies and result-only copies',()=>{
  const a='DA_InfinityEdge',b='DA_Deathblade', pair=rack(1,.4,a,b);
  const hint=id=>({id,recovered:true});
  const extra={...pair,items:[hint(a),...pair.items]};
  const bind=(h,data)=>coach.bindEdits([h],data,names,items);
  const edited=bind(extra);
  edited.changes['0-0']=true;
  const missing=bind(pair,edited.snapshot().data);
  assert.deepEqual(missing.changes,{});
  assert.equal(missing.snapshot().skipped,0);
  const result=bind(resultRack(a,b,a),missing.snapshot().data);
  assert.deepEqual(result.changes,{});
  result.changes['0-2']=true;
  const other=bind({...pair,items:[...pair.items,hint(b)]},result.snapshot().data);
  assert.deepEqual(other.changes,{});
  const restored=bind({...pair,items:[...pair.items,hint(a)]},other.snapshot().data);
  assert.deepEqual(restored.changes,{'0-2':true});
  assert.deepEqual(bind(resultRack(a,b,a),restored.snapshot().data).changes,{'0-2':true});
  restored.reset(0);
  assert.deepEqual(restored.snapshot().data.records,[]);
  const repeated={...pair,items:[hint(a),pair.items[0],hint(a)]};
  const multi=bind(repeated);
  Object.assign(multi.changes,{'0-1':true,'0-2':true});
  const back=bind(rack(1,.4,a),multi.snapshot().data);
  assert.deepEqual(back.changes,{'0-0':true});
  assert.deepEqual(bind(repeated,back.snapshot().data).changes,multi.changes);
});

test('a reconstructed icon alone cannot anchor an edit to an empty marker or a real item',()=>{
  const h=rack(1,.4,'DA_InfinityEdge'),only={...h,items:[{...h.items[0],recovered:true}]};
  const edit=coach.bindEdits([only],null,names,items);
  edit.changes[0]='DA_Varus19';
  assert.equal(edit.snapshot().ambiguous,true);
  for(const target of [h,rack(1,.4)]){
    assert.deepEqual(coach.bindEdits([target],edit.snapshot().data,names,items).changes,{});
  }
});

test('manual corrections stay with the same mixed-frame rack across saved reviews',()=>{
  const id='DA_Bloodthirster',unit='DA_Varus19',gear={capture:1};
  const original=rack(1,.4,id);
  const bind=(h,saved,source=gear)=>coach.bindEdits([h],saved,names,items,source);
  const correction={0:unit,'load:0':{unit,stars:2,ids:['DA_InfinityEdge']}};
  const save=h=>{
    const edit=bind(h);
    Object.assign(edit.changes,correction);
    const snapshot=edit.snapshot();
    assert.equal(snapshot.ambiguous,false);
    return JSON.parse(JSON.stringify(snapshot.data));
  };
  const direct=save(original);
  assert.deepEqual(bind({...original,items:[{id,capture:1}]},direct).changes,correction);
  for(const origin of [{capture:2},{later:true},{opening:false},{frame:'opening-alt'}]){
    const mixed={...original,items:[{id,...origin}]},saved=save(mixed);
    assert.deepEqual(bind(mixed,saved).changes,correction);
    assert.deepEqual(bind(mixed,direct).changes,{});
    const suspended=bind(original,saved);
    assert.deepEqual(suspended.changes,{});
    assert.equal(suspended.snapshot().skipped,1);
    assert.deepEqual(bind(mixed,suspended.snapshot().data).changes,correction);
    assert.deepEqual(bind({...original,items:[{id,capture:3}]},saved).changes,{});
    if(origin.capture)assert.deepEqual(bind(mixed,saved,{capture:2}).changes,{});
    assert.deepEqual(coach.bindEdits([mixed,original],saved,names,items,gear).changes,{});
  }
});

test('omitting a direct icon never targets its displaced twin after a reorder',()=>{
  const id='DA_InfinityEdge',gear={capture:1},h=rack(0,.3,id,id);
  h.items[0].capture=2;
  const first=coach.bindEdits([h],null,names,items,gear);
  first.changes['0-1']=true;
  const reordered={...h,items:h.items.slice().reverse()};
  const again=coach.bindEdits([reordered],first.snapshot().data,names,items,gear);
  assert.deepEqual(again.changes,{'0-0':true});
});

test('a later rack keeps its own checkbox edits at the same coordinates as an opening rack',()=>{
  const id='DA_InfinityEdge',gear={capture:1},first=rack(1,.3,id),frame='opening-late';
  const later={...first,frame,items:[{id,frame}]};
  const firstEdit=coach.bindEdits([later,first],null,names,items,gear);
  Object.assign(firstEdit.changes,{0:'DA_Varus19','0-0':true,1:'?'});
  const restored=coach.bindEdits([first,later],firstEdit.snapshot().data,names,items,gear);
  assert.deepEqual(restored.changes,{0:'?',1:'DA_Varus19','1-0':true});
});

test('a previously observed triple never shrinks into a reconstructed pair, even with identical IDs',()=>{
  const full=rack(1,.4,'A','B','A'), partial=structuredClone(full);
  partial.items[2].recovered=true;
  const bind=(h,saved)=>coach.bindEdits([h],saved,names,items);
  const first=bind(full);
  Object.assign(first.changes,{0:'DA_Varus19','0-2':true});
  const suspended=bind(partial,first.snapshot().data);
  assert.deepEqual(suspended.changes,{});
  assert.equal(suspended.snapshot().skipped,1);
  assert.deepEqual(bind(full,suspended.snapshot().data).changes,first.changes);
  const correction=bind(partial);
  Object.assign(correction.changes,{0:'?','0-2':true});
  const [record]=correction.snapshot().data.records;
  for(const omitRecovered of ['bad',[null],['bad'],[JSON.stringify(['A',-1])]]){
    const invalid={format:2,records:[{...record,omitRecovered}]};
    assert.deepEqual(bind(partial,invalid).changes,{});
  }
});

function resultRack(a,b,extra) {
  const h={...rack(1,.4,a,b),unitId:'DA_Varus19',unitSource:'교전 장비·결과 대조'};
  for(const item of h.items)item.similarity=.94;
  if(extra)h.items.push({id:extra,fromResult:true,similarity:0});
  return h;
}

test('final item migration accepts a format 2 captured pair without confusing identical copies',()=>{
  const a='DA_InfinityEdge',b='DA_Deathblade',unit='DA_Lillia19';
  const load={ids:['DA_WarmogsArmor'],stars:2,unit};
  // Historical payload, intentionally independent of the current writer.
  const saved={format:2,records:[{
    anchor:JSON.stringify([1,.4,.4,[a,b].sort()]),unit,omit:[JSON.stringify([a,0])],load
  }]};
  const binding=coach.bindEdits([resultRack(b,a,a)],saved,names,items);
  assert.deepEqual(binding.changes,{0:unit,'0-1':true,'load:0':load});
  assert.equal(binding.snapshot().skipped,0);
  const restored=coach.bindEdits([resultRack(a,b)],binding.snapshot().data,names,items);
  assert.deepEqual(restored.changes,{0:unit,'0-0':true,'load:0':load});
});

test('final item migration preserves newly saved corrections when the supplement disappears',()=>{
  const a='DA_InfinityEdge',b='DA_Deathblade',unit='DA_Lillia19';
  const load={ids:['DA_WarmogsArmor','DA_DragonsClaw'],stars:3,unit};
  const from=coach.bindEdits([resultRack(a,b,a)],null,names,items);
  Object.assign(from.changes,{0:unit,'0-0':true,'load:0':load});
  const saved=JSON.parse(JSON.stringify(from.snapshot().data));
  const next=coach.bindEdits([rack(0,.4,a,b),resultRack(b,a)],saved,names,items);
  assert.deepEqual(next.changes,{1:unit,'1-1':true,'load:1':load});
  assert.equal(next.snapshot().skipped,0);
  const again=coach.bindEdits([resultRack(a,b,a)],next.snapshot().data,names,items);
  assert.deepEqual(again.changes,from.changes);
});

test('final item migration rejects an ambiguous, moved or genuinely changed captured pair',()=>{
  const a='DA_InfinityEdge',b='DA_Deathblade',c='DA_LastWhisper';
  const plain=resultRack(a,b),full=resultRack(a,b,c);
  const from=coach.bindEdits([full],null,names,items);
  Object.assign(from.changes,{0:'?','0-0':true});
  const saved=from.snapshot().data;
  for(const rows of [[full,full],[plain,full],[plain,plain],[{...plain,frame:'opening-alt'}],
      [{...full,frame:'opening-alt'}],[{...full,team:0}],[{...plain,x:.42}],
      [resultRack(a,c)],[resultRack(a,c,b)],[rack(1,.4,a,b,c)]]){
    const next=coach.bindEdits(rows,saved,names,items);
    assert.deepEqual(next.changes,{},JSON.stringify(rows));
    assert.equal(next.snapshot().skipped,1);
  }
});

test('final item migration never transfers exclusion of a supplemented copy to its observed twin',()=>{
  const a='DA_InfinityEdge',b='DA_Deathblade',full=resultRack(a,b,a);
  const from=coach.bindEdits([full],null,names,items);
  from.changes['0-2']=true;
  const saved=from.snapshot().data;
  assert.deepEqual(coach.bindEdits([resultRack(b,a,a)],saved,names,items).changes,{'0-2':true});
  assert.deepEqual(coach.bindEdits([resultRack(b,a)],saved,names,items).changes,{});
});

test('a rejected supplement survives an unrelated save and is scoped to its item and wearer',()=>{
  const a='DA_InfinityEdge',b='DA_Deathblade',c='DA_LastWhisper';
  const full=resultRack(a,b,a), other=rack(0,.3,a);
  const bind=(h,saved)=>coach.bindEdits([h,other],saved,names,items);
  const from=bind(full);
  from.changes['0-2']=true;
  const hidden=bind(resultRack(a,b),from.snapshot().data);
  hidden.changes[1]='?';
  const next=hidden.snapshot().data;
  for(const h of [resultRack(a,b,c),{...full,unitId:'DA_Lillia19'}]){
    assert.deepEqual(bind(h,next).changes,{1:'?'});
  }
  assert.deepEqual(bind(full,next).changes,{1:'?','0-2':true});
  hidden.reset(0);
  assert.deepEqual(bind(full,hidden.snapshot().data).changes,{1:'?'});
});

test('legacy full racks require the exact three items before migration; observed triples stay distinct',()=>{
  const a='DA_InfinityEdge',b='DA_Deathblade',full=resultRack(a,b,a),pair=resultRack(a,b);
  const direct=rack(1,.4,a,b,a);
  const saved={format:2,records:[{anchor:JSON.stringify([1,.4,.4,[a,b,a].sort()]),
    unit:'?',omit:[JSON.stringify([a,1])]}]};
  const read=(h,data)=>coach.bindEdits([h],data,names,items);
  assert.deepEqual(read(pair,saved).changes,{});
  const known=read(full,saved);
  assert.deepEqual(known.changes,{0:'?','0-2':true});
  assert.deepEqual(read(pair,known.snapshot().data).changes,{0:'?'});
  const real=read(direct);
  real.changes[0]='?';
  assert.deepEqual(read(full,real.snapshot().data).changes,{});
  const prior=read(pair);
  prior.changes[0]='?';
  for(const bad of [{recovered:true},{similarity:.1},{fromResult:true}]){
    const invalid=structuredClone(full);
    Object.assign(invalid.items[0],bad);
    assert.deepEqual(read(invalid,prior.snapshot().data).changes,{});
  }
  const both={format:2,records:saved.records.concat(prior.snapshot().data.records)};
  assert.deepEqual(read(full,both).changes,{});
});

test('wearer queue respects explicit unknown, exact saved frame, rack and unique round',()=>{
  const id=armory.items.find(i=>i.kind==='normal').id;
  const point={x:.5,y:.4,team:1};
  const gear={version:'v',aspect:2,capture:1,points:[point],holders:[rack(1,.5,id)]};
  const g={index:1,stage:'3-1'}, rows={1:{...g,gear}};
  const target={...g,...point,capture:1,ids:[id]};
  const binding=coach.bindEdits(coach.boardAnchors(gear).anchors,null,names,items);
  binding.changes[0]='?';
  const saved=JSON.stringify(binding.snapshot().data);
  const storage={getItem:k=>k==='hexnote.gear.demo.1.v.opening.10.racks.v3'?saved:null};
  const check=(t=target,groups=[g],frame='opening.10')=>coach.reviewedWearers([t],
    {id:'demo',groups},rows,()=>frame,names,items,storage).has(t);
  assert.equal(check(),true);
  assert.equal(check(target,[g,g]),false);
  assert.equal(check(target,[g],'opening.11'),false);
  for(const stale of [{stage:'4-1'},{x:.51},{ids:['stale']},{capture:2}])
    assert.equal(check({...target,...stale}),false);
  gear.holders[0].items[0].capture=2;
  assert.equal(check(),false);
  gear.holders[0].items[0].capture=1;
  assert.equal(check(),true);
});

test('different bars projected to one hex stay out of combat after naming or clearing the rack',()=>{
  const rv=require('../review-board.js');
  const {ctx}=hintFixture();
  const {units,observed,row}=ctx;
  const items=new Map([['X',{id:'X',equipable:true}]]);
  observed.aspect=2.3881;
  const first={team:1,x:.6031,y:.0721},second={team:1,x:.6167,y:.1119};
  observed.points=[first,second];
  observed.holders=[{...first,items:[{id:'X'}]}];
  assert.deepEqual(rv.project(first,observed.aspect),rv.project(second,observed.aspect));
  const {anchors,lookup}=coach.boardAnchors(observed);
  const target={index:1,stage:row.stage,capture:1,x:first.x,y:first.y,ids:['X']};
  const read=(changes)=>{
    const shown=coach.correctedRow(row,anchors,lookup,changes,units);
    const holders=coach.displayedHolders(anchors,lookup,observed,shown,changes,{units,items,gear:{}});
    const pkt={row:shown,holders,observed,units};
    const [own,opponent]=rv.infer(pkt);
    assert.deepEqual(opponent.units,[]);
    assert.deepEqual(require('../experiment-core.js').reviewDraft({boards:{own,opponent}})[1],[]);
    const piece=rv.wearerAt(target,pkt,opponent);
    assert.ok(piece);
    assert.equal(piece.row,null);
    assert.equal(piece.column,null);
    return {piece,opponent,context:{...ctx,holders,changes,lookup}};
  };
  for(const source of ['bodyMatches','positionMatches']){
    delete row.bodyMatches;
    delete row.positionMatches;
    row[source]=[{...second,id:'A',source:'기물 외형 추정'}];
    const before=read({});
    const snapshot=structuredClone(row);
    const after=read({0:'A','load:0':{unit:'A',stars:2,ids:[]}});
    for(const {piece,context} of [before,after,read({0:'?'})]){
      assert.equal(coach.editIndex(1,piece,context),0);
      assert.equal(coach.editIndex(1,piece,{...context,review:{viewBlocked:true}}),-1);
      assert.equal(coach.editIndex(1,{...piece,entry:1},context),-1);
      assert.equal(coach.editIndex(1,{...piece,point:second},context),-1);
      assert.equal(coach.editIndex(1,{...piece,items:['stale']},context),-1);
    }
    assert.equal(after.piece.unitId,'A');
    assert.equal(after.piece.stars,2);
    assert.deepEqual(after.piece.items,[]);
    assert.deepEqual(read({}).opponent,before.opponent);
    assert.deepEqual(row,snapshot);
  }
});

test('a second projected name at the same raw bar never unlocks a conflicting rack',()=>{
  const {ctx}=hintFixture();
  const {observed,row,holders,units}=ctx;
  for(const p of [observed.points[0],observed.holders[0],holders[0]])p.y=.239;
  row.bodyMatches=[{...observed.points[0],id:'A'}];
  const opponent=require('../review-board.js').infer({row,observed,holders,units})[1];
  assert.equal(opponent.units.length,0);
  const piece=opponent.unplaced.find(p=>p.entry===0);
  assert.equal(coach.editIndex(1,piece,ctx),-1);
});

test('declining a wearer never moves detached gear onto the board or creates a counter-build',()=>{
  const rv=require('../review-board.js');
  const foe=wearer('DA_Draven19','Deathblade','InfinityEdge');
  const units=new Map([[foe.unit.id,foe.unit]]);
  const point={team:1,x:.5,y:.239};
  const raw={...point,items:foe.items.map(m=>({id:m.id})),unitId:foe.unit.id};
  const row={bars:[1,1],teams:[[],[]]}, review={factors:[{}]};
  const read=(points,id)=>{
    const observed={aspect:2,capture:1,points,holders:[raw]};
    const {anchors,lookup}=coach.boardAnchors(observed);
    const edits=coach.bindEdits(anchors,null,units,items);
    if(id)edits.changes[0]=id;
    const {changes}=coach.bindEdits(anchors,edits.snapshot().data,units,items);
    const holders=coach.displayedHolders(anchors,lookup,observed,row,changes,{units,items,gear:armory});
    const packet={row,observed,holders,units,items};
    return {rack:holders[0],count:coach.allocation(holders,1),side:rv.infer(packet)[1],
      plan:coach.roundPlan(packet,review)};
  };
  for(const points of [[],[{...point,x:.393}],[point,{...point,x:.5002}],
      [{...point,later:true}],[{...point,opening:false}],[{...point,capture:2}]]){
    const blocked=read(points,'?');
    assert.equal(blocked.rack.manualName,true);
    assert.equal(blocked.rack.opening,false);
    assert.equal(blocked.count.total,0);
    assert.match(blocked.plan.title,/판단 보류/);
    assert.doesNotMatch(JSON.stringify(blocked.plan),/드레이븐|물리 피해/);
    assert.equal(blocked.side.units.some(u=>u.items.length),false);
    assert.equal(blocked.side.unplaced[0].items.length,2);
  }
  const kept=read([point],'?');
  assert.equal(kept.count.total,2);
  assert.equal(kept.count.linked,0);
  assert.equal(kept.side.units[0].unitId,'');
  assert.doesNotMatch(JSON.stringify(kept.plan),/드레이븐/);
  assert.equal(read([],foe.unit.id).count.linked,2);
  assert.equal(read([point],'').side.units[0].unitId,foe.unit.id);
});

test('unknown backline armor still counts, but a deliberate skip ends the identity prompt',()=>{
  const tank=[...items.values()].find(i=>i.kind==='normal' && i.classes?.join()==='Tank');
  const h={team:0,location:'아군 후열',back:true,items:[tank]};
  assert.match(coach.buildPlan([h],items)[0].title,/착용자 확인/);
  const marked={...h,manualName:true};
  const plans=coach.buildPlan([marked],items);
  assert.doesNotMatch(JSON.stringify(plans),/착용자 확인|이름을 지정/);
  assert.ok(plans.some(p=>p.proof.includes('완성템 1개')));
  assert.equal(coach.allocation([marked],0).linked,0);
});
