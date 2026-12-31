'use strict';

const test=require('node:test');
const assert=require('node:assert/strict');
const {result,analyze,turningPoints,changes,previousReview,opponentRecord}=require('../match-summary.js');

function game(index,stage,verdict,streak) {
  return {index,stage,review:verdict?{verdict,streak}:null};
}

test('missing portrait explains only a verified camera interruption immediately before the frame',()=>{
  const {portraitGuard}=require('../match-summary.js');
  const g={stage:'4-3',frames:['before-bars','both-bars','opening-late'],reviewFrames:['both-bars','opening-late'],
    frameTimes:{'before-bars':30.3,'both-bars':31.8,'opening-late':34.8},compactShopFrames:['before-bars'],
    review:{perspectives:[1,2].map(number=>({number,view:'내 실제 교전'}))}};
  assert.match(portraitGuard(g,1),/상점/);
  assert.equal(portraitGuard(g,2),'');
  assert.equal(portraitGuard({...g,compactShopFrames:['opening-late']},1),'');
  assert.equal(portraitGuard({...g,review:{viewBlocked:true}},1),'');
  assert.equal(portraitGuard({...g,frameTimes:{}},1),'');
  assert.match(portraitGuard({...g,compactShopFrames:[],viewBreaks:[30]},1),/시점/);
  assert.equal(portraitGuard({...g,compactShopFrames:[],viewBreaks:[29.79]},1),'');
});

function enemyRow(index,stage) {
  const p=(x,team=1)=>({team,x,y:.239});
  return {index,stage,bars:[1,3],teams:[[],[{id:'caster'}]],
    gear:{aspect:2,points:[p(.3,0),p(.4),p(.5),p(.6)],
      holders:[{...p(.4),unitId:'tank',items:['a']},{...p(.5),items:['b','c']},
        {...p(.6),unitId:'late',frame:'last',items:['d']}]},
    bodyMatches:[{...p(.4),id:'tank'},{...p(.5),id:'late',frame:'last'},{...p(.6,0),id:'ally'}],
    positionMatches:[{...p(.6),id:'carry'}]};
}

test('mid opponent summary counts one opening position once and ignores delayed gear and casts',()=>{
  const a=game(1,'3-1','승리'), b=game(2,'4-6','패배');
  const rows={1:enemyRow(1,a.stage),2:enemyRow(2,b.stage)};
  rows[2].gear.holders[1].items=['b'];
  const frozen=JSON.stringify(rows);
  const tally=opponentRecord([a,b],rows);
  assert.deepEqual(tally,{rounds:2,held:0,missing:0,sparse:0,bars:6,named:4,racks:4,linked:2,jump:a});
  assert.equal(opponentRecord([a,b],rows,(g,p)=>g===b&&p.x===.5).jump,b);
  assert.equal(JSON.stringify(rows),frozen);
  rows[1].bodyMatches.push({x:.4001,y:.239,team:1,id:'other'});
  const conflict=opponentRecord([a],rows);
  assert.equal(conflict.named,1);
  assert.equal(conflict.linked,0);
});

test('review priority counts fixed equipment while navigation retains every captured icon',()=>{
  const a=game(1,'3-1','승리'), b=game(2,'4-6','패배');
  const rows={1:enemyRow(1,a.stage),2:enemyRow(2,b.stage)};
  for(const row of Object.values(rows))row.gear.capture=1;
  rows[2].gear.holders[1].items=[{id:'a'},{id:'a'}];
  for(const icons of [[{id:'a'},{id:'DA_ThiefsGloves'},{id:'b'}],
                      [{id:'c'},{id:'d',recovered:true},{id:'e',fromResult:true}]]){
    rows[1].gear.holders[1].items=icons;
    const picked=opponentRecord([a,b],rows);
    assert.equal(picked.jump,b);
    assert.deepEqual(picked.wearers.map(t=>t.index),[2,1]);
    assert.deepEqual(picked.wearers[1].ids,icons.map(m=>m.id));
    assert.equal(opponentRecord([a,b],rows,g=>g===a).jump,a);
  }
});
for(const flags of [{capture:2},{later:true},{opening:false},{frame:'opening-alt'}])
test('off-frame icons cannot create a wearer or displace a better review target: '+Object.keys(flags)[0],()=>{
  const a=game(1,'3-1','승리'), b=game(2,'4-6','패배');
  const rows={1:enemyRow(1,a.stage),2:enemyRow(2,b.stage)};
  const row=rows[1], rack=row.gear.holders[1], off={id:'bow',...flags};
  row.gear.capture=rows[2].gear.capture=1;
  rows[2].gear.holders[1].items=[{id:'sword'},{id:'sword'}];
  const read=()=>opponentRecord([a],rows);
  const counts=()=>{const {named,racks,linked}=read();return [named,racks,linked];};
  rack.unitId='tank2';
  rack.items=[off];
  assert.deepEqual(counts(),[2,1,1]);
  row.bodyMatches.push({...row.gear.points[2],id:'tank2'});
  assert.deepEqual(counts(),[3,1,1]);
  row.bodyMatches.pop();
  rack.items=[{id:'bow',capture:1},off,off];
  assert.deepEqual(counts(),[3,2,2]);
  delete rack.unitId;
  const before=JSON.stringify(rows), ranked=opponentRecord([a,b],rows);
  assert.equal(ranked.jump,b);
  assert.deepEqual(ranked.wearers.map(w=>w.index),[2]);
  assert.equal(JSON.stringify(rows),before);
  rack.items=[off];
  assert.equal(read().wearers,undefined);
  for(const id of ['DA_ThiefsGloves','DA_ThiefsGlovesRadiant']){
    rack.items=[{id:'bow'},{id,...flags},{id:'sword'}];
    assert.deepEqual(counts(),[2,1,1]);
    assert.equal(read().wearers,undefined);
    rack.items=[off,{id},{id:'sword'}];
    assert.deepEqual(counts(),[2,2,1]);
    assert.equal(read().wearers,undefined);
  }
  rack.items=[{id:'bow',capture:1},{id:'bow'}];
  assert.deepEqual(read().wearers[0].ids,['bow','bow']);
});

test('legacy icon IDs can show a rack but cannot open an item correction',()=>{
  const g=game(1,'3-2','패배'), row=enemyRow(1,g.stage);
  row.gear.capture=1;
  for(const items of [[1,2],['bow'],[{id:1}],[{id:'bow'},2]]){
    row.gear.holders[1].items=items;
    const tally=opponentRecord([g],{1:row});
    assert.equal(tally.racks,2);
    assert.equal(tally.wearers,undefined);
  }
  row.gear.holders[1].items=[null,{},false,0,-1,' ',{id:'  '},{id:0}];
  assert.equal(opponentRecord([g],{1:row}).racks,1);
});

test('explicitly non-opening observations never enter counts, review links or combat',()=>{
  const rv=require('../review-board.js');
  const g=game(1,'3-2','패배');
  g.reviewFrames=g.frames=['opening','opening-late'];
  g.frameTimes={opening:10,'opening-late':13};
  g.review.perspectives=[{number:1,view:'내 실제 교전'},{number:2,view:'정찰'}];
  const point={team:1,x:.5,y:.239}, units=new Map([['A',{id:'A'}]]);
  for(const flags of [{capture:2},{later:true},{opening:false}]){
    const rack={...point,...flags,items:[{id:'X'}],unitId:'A'};
    const gear={capture:1,aspect:2,holders:[rack],points:[point]};
    const row={index:1,stage:g.stage,teams:[[],[]],bars:[1,1],gear};
    const read=()=>opponentRecord([g],{1:row});
    const tally=read();
    assert.deepEqual([tally.named,tally.racks,tally.linked],[0,0,0]);
    delete rack.unitId;
    assert.equal(read().wearers,undefined);
    for(const field of ['bodyMatches','positionMatches']){
      row[field]=[{...point,...flags,id:'A'}];
      assert.equal(read().named,0);
      const [,other]=rv.infer({row,observed:gear,holders:[],units});
      assert.equal(other.units[0].unitId,'');
      delete row[field];
    }
    gear.points=[{...point,...flags}];
    assert.equal(read().sparse,1);
    gear.points=[point];
    gear.holders=[{...point,capture:1,items:[{id:'X'}]}];
    assert.equal(read().wearers.length,1);
  }
});

test('prefer an equally useful clear opponent preview without changing coverage',()=>{
  const a=game(1,'3-1','승리'), b=game(2,'4-6','패배');
  const rows={1:enemyRow(1,a.stage),2:enemyRow(2,b.stage)};
  const tally=()=>opponentRecord([a,b],rows,()=>true);
  const before=tally();
  assert.equal(before.jump,a);
  rows[1].gear.points[2].bannerOverlap=true;
  assert.deepEqual(tally(),{...before,jump:b});
  assert.equal(opponentRecord([a],rows).jump,a);
});

test('a duplicate round or reused key cannot inflate midgame coverage or queue a wrong wearer',()=>{
  const a=game(1,'3-1','패배'), b=game(2,'3-1','승리'), clean=game(3,'4-6','승리');
  const rows=Object.fromEntries([a,b,clean].map(g=>[g.index,enemyRow(g.index,g.stage)]));
  for(const r of Object.values(rows)){
    r.gear.capture=1;
    r.gear.holders[1].items=[{id:'bow'}];
  }
  const expected=opponentRecord([clean],rows);
  const flicker={...clean,index:4,review:{perspectives:[{view:'판별 불가'}]}};
  assert.deepEqual(opponentRecord([flicker,clean],rows),{...expected,missing:1});
  for(const extra of [b,{...b,review:null},{...a},{...a,stage:'1-2'}]){
    const tally=opponentRecord([a,extra,clean],rows,(g,p)=>{
      assert.equal(g,clean);
      return false;
    });
    assert.deepEqual(tally,{...expected,conflicts:extra.stage==='1-2'?1:2});
  }
});

test('wearer checks preserve duplicate items and prefer an exact saved photo over a larger rack',()=>{
  const a=game(1,'3-1','승리'), b=game(2,'4-6','패배');
  const rows={1:enemyRow(1,a.stage),2:enemyRow(2,b.stage)};
  for(const r of Object.values(rows)){
    r.gear.capture=1;
    r.gear.holders[1].items=[{id:'bow'}];
  }
  rows[1].gear.holders[1].items.push({id:'bow'});
  const read=()=>opponentRecord([a,b],rows,(g,p)=>g===b && p.x===.5);
  assert.deepEqual(read().wearers.map(w=>[w.index,w.stage,w.capture,w.x,w.ids]),
    [[2,'4-6',1,.5,['bow']],[1,'3-1',1,.5,['bow','bow']]]);
  b.reviewFailed=true;
  assert.equal(read().wearers.length,1);
  rows[1].gear.holders.push({...rows[1].gear.holders[1]});
  assert.equal(read().wearers,undefined);
  rows[1].gear.holders.pop();
  rows[1].gear.holders[1].frame='opening-late';
  assert.equal(read().wearers,undefined);
});

test('skip scouting, missing boards, duplicate coordinates, incomplete point sets and non-PvP',()=>{
  const groups=['3-1','3-2','3-3','3-4','3-5','3-6','3-7','2-1','5-1','4-1'].map((s,i)=>game(i,s,'승리'));
  const rows=groups.map(g=>enemyRow(g.index,g.stage));
  groups[0].review.viewBlocked=true;
  rows[1].stage='4-2';
  rows[2].gear.points.pop();
  rows[4].gear.points[1].x=.5;
  delete rows[5];
  rows[9].gear.aspect=null;
  assert.deepEqual(opponentRecord(groups,rows,()=>assert.fail('no preview expected')),
    {rounds:0,held:1,missing:2,sparse:3,bars:0,named:0,racks:0,linked:0,jump:null});
});

test('opponent summary validates the selected frame and allows scouting at other moments',()=>{
  const g=game(1,'3-1','승리'), row=enemyRow(1,g.stage);
  g.frames=g.reviewFrames=['opening','last'];
  g.review.perspectives=[{number:1,view:'내 실제 교전'},{number:2,view:'정찰'}];
  row.gear.capture=2;
  assert.equal(opponentRecord([g],{1:row}).held,1);
  row.gear.capture=1;
  assert.equal(opponentRecord([g],{1:row}).rounds,1);
});

test('opponent summary tolerates only fully legacy records without frame checks',()=>{
  const g=game(1,'4-1','패배'), row=enemyRow(1,g.stage);
  const check=extra=>opponentRecord([{...g,...extra}],{1:row});
  assert.equal(check({review:{perspectives:[]}}).rounds,1);
  assert.equal(check({review:{state:{stage:'4-2'}}}).held,1);
  for(const perspectives of [null,{},'',[{number:1,view:'내 실제 교전'}]]){
    assert.equal(check({review:{perspectives}}).held,1);
  }
  for(const k of ['frames','reviewFrames','frameTimes','compactShopFrames','unreadableFrames','captureGaps','viewBreaks']){
    assert.equal(check({[k]:k==='frameTimes'?{}:[]}).held,1,k);
  }
  row.gear.capture=1;
  const frame={frames:['opening'],reviewFrames:['opening'],frameTimes:{opening:2}};
  assert.equal(check(frame).rounds,1);
  assert.equal(check({...frame,viewBreaks:[2]}).held,1);
  assert.equal(check({...frame,compactShopFrames:['opening']}).held,1);
  assert.equal(check({...frame,unreadableFrames:['opening']}).held,1);
});

test('opponent links require normalized coordinates and one well-formed unambiguous name',()=>{
  const g=game(1,'3-5','패배');
  for(const id of [0,{},'','  ',' tank','tank ']){
    const row=enemyRow(1,g.stage);
    row.gear.holders[0].unitId=id;
    row.positionMatches[0].id=id;
    const {named,linked,racks}=opponentRecord([g],{1:row});
    assert.deepEqual([named,linked,racks],[1,0,2]);
  }
  const row=enemyRow(1,g.stage);
  const check=()=>opponentRecord([g],{1:row});
  row.gear.points[2].x=.405;
  row.gear.holders[0].x=.4025; // Ambiguous between two distinct opening points.
  row.gear.holders.push(null,{}, {team:1,x:-1,y:.2,items:['a']}, {team:1,x:.5,y:.2,items:'a'});
  assert.deepEqual([check().named,check().linked,check().racks],[2,0,2]);
  row.gear.holders={};
  assert.equal(check().racks,0);
  row.gear.holders=Array(17).fill({team:1,x:.5,y:.2,items:['a']});
  assert.equal(check().sparse,1);
  row.gear.holders=[];
  row.gear.points[2].y=1.01;
  assert.equal(check().sparse,1);
});

test('count only recorded PvP rounds and distinguish missing reports from undecided verdicts',()=>{
  const groups=[game(1,'1-2','승리'),game(2,'2-1','승리'),game(3,'2-4','패배'),
    game(4,'3-3','보류'),game(5,'4-2'),game(6,'4-7','승리'),game(7,'5-1','패배'),game(8,null,'승리')];
  assert.deepEqual(groups.map(result),['other','승리','other','unknown','pending','other','패배','승리']);
  const data=analyze(groups);
  assert.deepEqual([data.wins,data.losses,data.unknown],[1,1,2]);
  assert.deepEqual(data.segments[1].list.map(g=>g.stage),['3-3','4-2']);
  assert.deepEqual(data.segments.map(s=>[s.wins,s.losses,s.unknown]),[[1,0,0],[0,0,2],[0,1,0]]);
});

test('select the longest observed streak changes once and keep focus rounds unique',()=>{
  const focus=game(4,'4-3','승리','3연패');
  focus.review.coachFocus=true;
  const data=analyze([game(1,'2-5','패배','2연승'),game(2,'3-3','패배','5연승'),game(3,'3-6','보류','9연승'),focus]);
  assert.deepEqual(data.key.map(k=>k.title),['5연승 후 패배','3연패 후 승리','첫 패배 기록']);
  assert.equal(new Set(data.key.map(k=>k.g.index)).size,3);
});

test('never infer a reversal from gaps, end streaks or unreviewed rounds',()=>{
  const loss=game(3,'3-3','패배');
  loss.review.endStreak='3연승';
  const data=analyze([game(1,'2-1','승리'),game(2,'2-2','승리'),loss,game(4,'3-5')]);
  assert.deepEqual(data.key.map(k=>k.title),['첫 패배 기록']);
  assert.deepEqual(analyze([]).key,[]);
});

test('a late first recording needs consistent opening readings to claim a streak reversal',()=>{
  const g=fight(1,'4-2','승리');
  Object.assign(g.review,{analysisProvider:'cloud',streak:'4연패'});
  for(const readings of [{opening:-4,last:1},{first:-4,opening:-3,last:1},null]){
    g.review.streakReadings=readings;
    assert.deepEqual(analyze([g]).key.map(k=>k.title),['마지막 승패 기록']);
  }
  g.review.streakReadings={first:-4,opening:-4,last:1};
  const before=JSON.stringify(g);
  assert.equal(analyze([g]).key[0].title,'4연패 후 승리');
  for(const change of [{streakEstimate:{verdict:'승리'}},{captureGaps:[{after:1,seconds:4}]},
      {review:{...g.review,viewBlocked:true}},{review:{...g.review,perspectives:[{number:1,view:'정찰'}]}},
      {review:{...g.review,factors:[{captureNumber:2}]}}]){
    const result=analyze([{...g,...change}]);
    assert.equal(result.wins,1);
    // The verdict stays on the timeline but this is not a recommended replay.
    assert.equal(result.rounds.length,1);
    assert.deepEqual(result.key,[]);
  }
  assert.equal(JSON.stringify(g),before);
});

test('verified adjacent evidence can veto an otherwise consistent reversal',()=>{
  const a=fight(1,'3-1','승리'),b=fight(2,'3-2','승리');
  Object.assign(b.review,{streak:'2연패',streakReadings:{first:-2,opening:-2}});
  assert.deepEqual(analyze([a,b]).key.map(k=>k.title),['마지막 승패 기록']);
  a.review.verdict='패배';
  assert.equal(analyze([a,b]).key[0].title,'2연패 후 승리');
});

test('two names for one instant or a reading after the end cannot confirm a streak',()=>{
  const {streakHold}=require('../match-summary.js');
  const g=fight(1,'4-2','승리');
  g.frames.push('last');
  g.reviewFrames.push('last');
  g.review.perspectives.push({number:2,view:'내 결과 화면',visibleStage:g.stage});
  Object.assign(g.review,{analysisProvider:'cloud',streak:'4연패',streakReadings:{first:-4,opening:-4,last:1}});
  for(const opening of [1,5,7]){
    g.frameTimes={first:1,opening,last:5};
    assert.ok(streakHold([g],g));
    assert.equal(analyze([g]).wins,1);
    assert.ok(!analyze([g]).key.some(k=>k.title.includes('4연패')));
  }
  g.frameTimes.opening=2;
  assert.equal(analyze([g]).key[0].title,'4연패 후 승리');
  delete g.frameTimes;
  assert.equal(analyze([g]).key[0].title,'4연패 후 승리');
});

test('a result view under another slot cannot corroborate a pre-combat streak',()=>{
  const {streakHold}=require('../match-summary.js');
  const g=fight(1,'4-2','승리');
  g.reviewFrames.push('middle');
  g.frames.push('middle');
  const vote={number:2,view:'내 준비 화면',visibleStage:g.stage};
  g.review.perspectives.push(vote);
  Object.assign(g.review,{streak:'4연패',streakReadings:{opening:-4,middle:-4}});
  assert.equal(streakHold([g],g),'');
  vote.view='내 결과 화면';
  assert.ok(streakHold([g],g));
  vote.view='판별 불가';
  vote.basis='종료 무렵 연속 기록 표시 · 4연패';
  assert.ok(streakHold([g],g));
  assert.ok(!analyze([g]).key.some(k=>k.title.includes('4연패')));
  assert.equal(analyze([g]).wins,1);
});

test('an end frame cannot turn an adjacent win into a winning comeback or a loss into a broken win streak',()=>{
  for(const [verdict,sign] of [['승리',1],['패배',-1]])for(const left of [1,2])for(const right of [1,2]){
    const a=fight(1,'3-1',verdict),b=fight(2,'3-2',verdict);
    for(const [g,slot] of [[a,left],[b,right]]){
      g.frames.push('last');
      g.reviewFrames.push('last');
      g.review.perspectives.push({number:2,view:'내 실제 교전',visibleStage:g.stage});
      g.review.factors[0].captureNumber=slot;
    }
    a.review.endStreak=sign===1?'1연승':'1연패';
    b.review.streak=sign===1?'4연패':'4연승';
    b.review.streakReadings={first:-4*sign,opening:-4*sign,last:sign};
    const rows=[a,b],before=JSON.stringify(rows);
    const result=analyze(rows);
    assert.deepEqual([result.wins,result.losses],sign===1?[2,0]:[0,2]);
    assert.ok(!result.key.some(k=>k.title.includes('연')));
    if(left===2 || right===2)assert.equal(previousReview(rows,b),undefined);
    assert.equal(JSON.stringify(rows),before);
  }
});

test('a disputed streak is neither carried into the next lesson nor allowed to hide valid level and HP data',()=>{
  const {streakHold}=require('../match-summary.js');
  const lessons=require('../lesson-guide.js');
  const a=fight(1,'3-1','승리'), b=fight(2,'3-2','패배',{level:5,health:'71 · 전투 전'}),
    c=fight(3,'3-3','패배',{level:5,health:'69 · 전투 전'});
  Object.assign(b.review,{streak:'3연패',endStreak:'4연패',streakReadings:{first:-3,opening:-3,last:-4}});
  Object.assign(c.review,{streak:'4연패',streakReadings:{first:-4,opening:-4}});
  const rows=[a,b,c];
  assert.ok(streakHold(rows,b));
  assert.equal(streakHold([b,c],b),'');
  const prior=previousReview(rows,c);
  assert.equal(prior.streak,'');
  assert.equal(prior.state.health,'71 · 전투 전');
  assert.equal(b.review.streak,'3연패');
  assert.equal(lessons.highlight(rows,previousReview),undefined);
  c.review.state.level=6;
  assert.equal(lessons.highlight(rows,previousReview).lesson.topic,'slot');
  a.review.verdict='패배';
  assert.equal(streakHold(rows,b),'');
  assert.equal(previousReview(rows,c),b.review);
  b.streakConflict=true;
  assert.ok(streakHold(rows,b));
  assert.equal(previousReview(rows,c).streak,'');
});

test('offline scripts can load the verifier after the summary without a module loader',()=>{
  const vm=require('node:vm'),fs=require('node:fs');
  const context=vm.createContext({g:game(1,'3-1','패배','2연승')});
  const load=file=>vm.runInContext(fs.readFileSync(require.resolve(file),'utf8'),context);
  const title=()=>vm.runInContext('MatchSummary.analyze([g]).key[0].title',context);
  load('../match-summary.js');
  assert.equal(title(),'첫 패배 기록');
  load('../lesson-playbook.js');
  assert.equal(title(),'2연승 후 패배');
  context.g.review.streakReadings={opening:2,last:-1};
  assert.equal(title(),'첫 패배 기록');
});

test('explicit streak estimates count only on pending verdicts with a PvP review',()=>{
  const rounds=[game(1,'2-1','판단 보류'),game(2,'2-2','패배'),game(3,'2-3'),game(4,'2-4','판단 보류')];
  for (const g of rounds) g.streakEstimate={verdict:'승리'};
  assert.deepEqual(rounds.map(result),['승리','패배','pending','other']);
  assert.equal(analyze(rounds).wins,1);
  assert.equal(rounds[0].review.verdict,'판단 보류');
});

test('recording checks group multiple issues once, without changing results',()=>{
  const {checks}=require('../match-summary.js');
  const groups=[game(1,'2-2','승리'),game(2,'2-3','패배'),game(3,'3-1'),game(4,'3-5')];
  groups[0].captureGaps=[{after:12,seconds:8.5}];
  groups[0].unreadableFrames=['first','first'];
  groups[1].review.viewBlocked=true;
  groups[2].error='error';
  groups[3].captureUnavailable=true;
  const before=JSON.stringify(groups);
  assert.deepEqual([...checks(groups)],[
    [1,['수신 공백 8.5초','읽기 실패 1장']],[2,['시점 보류']],[3,['분석 실패']],[4,['캡처 확인 필요']]
  ]);
  assert.equal(JSON.stringify(groups),before);
});
test('local and cloud fights without evidence can be inspected, including older recordings',()=>{
  const {checks}=require('../match-summary.js');
  const groups=['local','cloud','local','cloud','openai'].map((analysisProvider,i)=>({
    index:i+1,stage:['3-1','3-2','3-7','3-5','3-6'][i],review:{analysisProvider,verdict:'판단 보류',factors:i===3?[{}]:[]}
  }));
  assert.deepEqual([...checks(groups)],[[1,['교전 미확인']],[2,['교전 미확인']]]);
});

test('a wrong early stage and a real later fight share one score, but both remain accessible',()=>{
  const {checks,duplicateLabels,reviewStart}=require('../match-summary.js');
  const early=game(2,'3-3','판단 보류'), late=fight(9,'3-3','패배');
  Object.assign(early.review,{analysisProvider:'local',factors:[]});
  Object.assign(late.review,{analysisProvider:'cloud',coachFocus:true});
  const groups=[game(1,'1-1'),early,game(3,null),game(4,'1-3'),game(5,'1-4'),
    game(6,'2-1','승리'),game(7,'3-1'),game(8,'3-2'),late,game(10,'3-4')];
  const saved=JSON.stringify(groups), data=analyze(groups);
  assert.deepEqual([data.wins,data.losses,data.unknown],[1,1,2]);
  assert.deepEqual(data.rounds.map(g=>g.index),[2,6,7,8,9]);
  assert.deepEqual(data.key.map(k=>k.g.index),[6]);
  assert.equal(reviewStart(groups).highlight,undefined);
  assert.deepEqual([...duplicateLabels(groups)],[
    [2,{number:1,label:'1/2',counted:false}],[9,{number:2,label:'2/2',counted:true}]]);
  assert.deepEqual(checks(groups).get(2),['번호 중복 1/2 · 집계 제외','교전 미확인']);
  assert.deepEqual(checks(groups).get(9),['번호 중복 2/2 · 결과 반영']);

  // Render the real timeline with a minimal offline element factory.
  const vm=require('node:vm'), fs=require('node:fs'), opened=[], nodes=[];
  function element(tag,text,css){
    const node={tag,text,css,children:[],style:{},dataset:{},classList:{add(){}},
      setAttribute(k,v){this[k]=v;},append(...items){this.children.push(...items);}};
    nodes.push(node);
    return node;
  }
  const context=vm.createContext({element});
  vm.runInContext(fs.readFileSync(require.resolve('../match-summary.js'),'utf8'),context);
  vm.runInContext('MatchSummary.make',context)(groups,9,g=>opened.push(g));
  const rows=nodes.filter(n=>n.css==='map-row');
  assert.deepEqual(rows.map(n=>n.children[0].text),['2단계','3단계']);
  const buttons=rows[1].children.slice(1);
  assert.deepEqual(buttons.map(n=>n.text),['3-1','3-2','3-3 (1/2)','3-3 (2/2)']);
  assert.deepEqual(buttons.slice(2).map(b=>[b.style.gridRow,b.dataset.result]),[['1','unknown'],['2','패배']]);
  buttons.slice(2).forEach(b=>b.onclick());
  assert.deepEqual(opened,[early,late]);
  assert.equal(JSON.stringify(groups),saved);
});

test('conflicting or repeated verdicts cannot multiply wins, losses or recommendations',()=>{
  const {duplicateLabels}=require('../match-summary.js');
  for(const verdict of ['승리','패배']){
    const a=fight(1,'3-3',verdict), b=fight(2,'3-3','패배');
    a.review.coachFocus=true;
    const data=analyze([a,b]);
    for(const tally of [data,data.segments[1]])assert.deepEqual([tally.wins,tally.losses,tally.unknown],[0,0,1]);
    assert.deepEqual(data.key,[]);
    a.review.perspectives[0].view='정찰';
    assert.equal(analyze([a,b]).losses,1);
  }
  const legacy=game(2,'3-3','패배');
  assert.equal(analyze([game(1,'3-3'),legacy]).losses,1);
  assert.equal(duplicateLabels([{stage:'3-3'},{stage:'3-3'}]).size,0);
  assert.equal(duplicateLabels([game(2,'3-3'),legacy]).size,0);
  assert.equal(duplicateLabels([game(1,'1-1'),game(2,'1-1')]).size,0);
});

test('normal scouting, sparse saves, non-PvP holds and pregame do not trigger false warnings',()=>{
  const {checks}=require('../match-summary.js');
  const groups=[game(1,null),game(2,'2-1','승리'),game(3,null),game(4,'2-4','보류'),game(5,null)];
  Object.assign(groups[1],{frameTimes:{first:0,last:55},viewBreaks:[19],compactShopFrames:['planning'],
    captureGaps:[null,{after:-1,seconds:10},{after:3,seconds:0}]});
  groups[3].review.viewBlocked=true;
  assert.deepEqual([...checks(groups)],[[3,['번호 미확인']]]);
  assert.deepEqual([...checks([groups[0]])],[[1,['번호 미확인']]]);
});

const {evidenceFrame}=require('../match-summary.js');
test('the gallery and recognizer share same-instant conflict rules',()=>{
  const {frameWarnings}=require('../match-summary.js');
  const frames=['opening','both-bars','opening-alt'];
  for(const item of require('./frame-aliases.json')){
    const perspectives=item.views.map((view,i)=>({number:i+1,view,visibleStage:item.stages?.[i]||''}));
    const frameTimes=Object.fromEntries(item.time.map((t,i)=>[frames[i],t]));
    const g={stage:'3-2',frames,reviewFrames:frames,frameTimes,review:{perspectives}};
    const warnings=frameWarnings(g);
    assert.deepEqual(frames.map((_,i)=>evidenceFrame(g,i+1)),frames.map((k,i)=>item.use[i]?k:null),item.case);
    assert.deepEqual(frames.flatMap((k,i)=>warnings.get(k)==='판정 보류'?[i+1]:[]),item.hold,item.case);
  }
});

test('unreviewed aliases carry the warning and cannot become follow-up evidence',()=>{
  const {frameWarnings}=require('../match-summary.js');
  const g={stage:'3-2',frames:['opening','both-bars','opening-alt','opening-late'],
    reviewFrames:['opening','both-bars'],frameTimes:{opening:2,'both-bars':3,'opening-alt':3,'opening-late':4},
    review:{perspectives:[{number:1,view:'내 실제 교전'},{number:2,view:'정찰'}]}};
  assert.equal(frameWarnings(g).get('opening-alt'),'정찰 추정');
  assert.equal(evidenceFrame(g,1,'opening-alt'),null);
  assert.equal(evidenceFrame(g,1,'opening-late'),null);
  assert.equal(evidenceFrame(g,1),'opening');
  const incomplete={...g,review:{perspectives:g.review.perspectives.slice(0,1)}};
  assert.equal(evidenceFrame(incomplete,1,'opening-late'),null);
  assert.equal(evidenceFrame(incomplete,1),'opening');
  assert.equal(evidenceFrame({...g,reviewFrames:[{},'both-bars']},1),null);
  assert.equal(frameWarnings({...g,compactShopFrames:['opening'],review:{}}).get('opening'),'상점 접힘');
});
const replay={
  stage:'3-1',frames:['opening','both-bars','opening-alt','middle'],reviewFrames:['opening','middle'],
  frameTimes:{opening:5,'both-bars':5,'opening-alt':7,middle:12},
  review:{factors:[{captureNumber:1}],perspectives:[
    {number:1,view:'내 실제 교전',visibleStage:'3-1'},{number:2,view:'정찰'}]}
};
test('a witness uses its own reviewed combat frame, never a blocked, aliased or missing capture',()=>{
  assert.equal(evidenceFrame(replay,1),'opening');
  assert.equal(evidenceFrame(replay,2),null);
  for(const change of [
    {compactShopFrames:['both-bars']},{unreadableFrames:['opening']},{captureUnavailable:true},
    {frames:['middle']},{viewBreaks:[5]},{stage:'4-1'},{review:{viewBlocked:true}},
    {captureGaps:[{after:5}]},{reviewFrames:['opening','both-bars']},
    {review:{perspectives:[{number:2,view:'내 실제 교전'}]}}
  ])assert.equal(evidenceFrame({...replay,...change},1),null);
  assert.equal(evidenceFrame({...replay,review:{},frameTimes:undefined},1),'opening');
  assert.equal(evidenceFrame(undefined,1),null);
  assert.equal(evidenceFrame(replay,'1'),null);
});

test('post-banner comparisons cannot cross a viewpoint change or an interruption',()=>{
  const follow=g=>evidenceFrame({...replay,reviewFrames:['opening'],...g},undefined,'opening-alt');
  assert.equal(follow({}),'opening-alt');
  assert.equal(follow({viewBreaks:[6]}),null);
  assert.equal(follow({captureGaps:[{after:5}]}),null);
  assert.equal(follow({captureGaps:[{after:7}]}),'opening-alt');
  assert.equal(follow({compactShopFrames:['opening-alt']}),null);
  assert.equal(follow({frameTimes:{opening:5}}),null);
  assert.equal(evidenceFrame(replay,1,'middle'),null);
});

test('a later rack cannot skip an undated scout by relying on review slot order',()=>{
  const frames=['opening','both-bars','opening-late'];
  for(const slots of [frames,['both-bars','opening-late','opening'],['opening-late','opening','both-bars']]){
    const number=slots.indexOf('opening')+1;
    const check=(time,view)=>{
      const frameTimes={opening:1,'opening-late':3};
      if(time!=null)frameTimes['both-bars']=time;
      const perspectives=slots.map((k,i)=>({number:i+1,view:k==='both-bars'?view:'내 실제 교전'}))
        .filter(v=>v.view);
      const g={stage:'3-1',frames,reviewFrames:slots,frameTimes,review:{perspectives}};
      if(time==null)assert.equal(evidenceFrame(g,number),'opening');
      return evidenceFrame(g,number,'opening-late');
    };
    for(const time of [undefined,1,2,3])assert.equal(check(time,'정찰'),null);
    assert.equal(check(undefined,null),null);
    assert.equal(check(undefined,'내 실제 교전'),'opening-late');
    for(const time of [0,4])assert.equal(check(time,'정찰'),'opening-late');
  }
});

test('undated secondary frames need an explicit, unique combat assessment',()=>{
  const frames=['opening','both-bars','opening-late'];
  const g={stage:'3-1',frames,reviewFrames:frames,frameTimes:{opening:1,'opening-late':3}};
  const views=frames.map((_,i)=>({number:i+1,view:'내 실제 교전'}));
  const check=(perspectives,more={})=>evidenceFrame({...g,...more,review:{perspectives}},1,'opening-late');
  assert.equal(check([]),null);
  assert.equal(check([...views,views[1]]),null);
  assert.equal(check([views[0],{...views[1],visibleStage:'3-2'},views[2]]),null);
  assert.equal(check(views,{unreadableFrames:['both-bars']}),null);
  assert.equal(check([], {frameTimes:{...g.frameTimes,'both-bars':2}}),'opening-late');
});

test('progress uses previous matches on the same patch with known outcomes only',()=>{
  const {progress}=require('../match-summary.js');
  const row=(id,midgame,patch='19.2')=>({id,midgame,patch,status:'complete'});
  const data=[row(4,'WWWWWWWWWW'),row(3,'WLW-------'),row(2,'LLLLLLLLLL','19.1'),
    row(1,'LLLW------'),row(0,'LL--------')];
  const comparison=progress(data,3);
  assert.deepEqual(comparison.series,[{wins:1,total:4},{wins:2,total:3}]);
  assert.equal(comparison.focus,undefined);
  assert.deepEqual(comparison.rounds[1],{stage:'3-2',seen:1,losses:1,now:'L',trend:''});
  assert.equal(progress(data,1),null);
  data[3].autoPending=true;
  assert.equal(progress(data,3),null);
});

test('the selected game can break a run of losses without inheriting loss advice',()=>{
  const {progress}=require('../match-summary.js');
  const row=(id,midgame)=>({id,midgame,patch:'19.2',status:'complete'});
  const data=[row(3,'WLL-W-----'),row(2,'LLWLL-----'),row(1,'LLWLL-----')];
  const {rounds,focus}=progress(data,3);
  assert.deepEqual(rounds.slice(0,5).map(r=>r.trend),['이번엔 승리','반복 패배','이번엔 패배','','이번엔 승리']);
  assert.deepEqual(focus,{stage:'3-2',seen:2,losses:2,now:'L',trend:'반복 패배'});
  assert.deepEqual(rounds[3],{stage:'3-5',seen:2,losses:2,now:'-',trend:''});
  assert.equal(rounds[5].seen,0);
  data[0].midgame='WWL-W-----';
  assert.equal(progress(data,3).focus,undefined);
});

test('count distinct earlier games only, with at most five usable summaries',()=>{
  const {progress}=require('../match-summary.js');
  const row=(id,midgame='LLL-------')=>({id,midgame,patch:'19.2',status:'complete',
    started:new Date(1000*id).toISOString()});
  const data=[row(10),row(11),row(10),row(9),row(9),{...row(8),autoPending:true},
    {...row(7),patch:'19.1'},row(6,'LL--------'),row(5,'LLLxxx----'),row(4),row(3),row(2),row(1),row(0,'WWW-------')];
  const answer=progress(data,10);
  assert.equal(answer.series.length,6);
  assert.deepEqual(answer.rounds[0],{stage:'3-1',seen:5,losses:5,now:'L',trend:'반복 패배'});
  assert.equal(progress(data,11).series.length,6);
  assert.equal(progress(data,0),null);
  assert.equal(progress(data,5),null);
});

test('ties, sparse results and missing current evidence never trigger a loss drill',()=>{
  const {progress}=require('../match-summary.js');
  const row=(id,midgame)=>({id,midgame,patch:'x',status:'complete'});
  const data=[row(5,'LLLLLLLLLL'),row(4,'LLL----LLL'),row(3,'LLL----LLL'),
    row(2,'W--L---LLL'),row(1,'W------LLL')];
  const group=(stage,index)=>({stage,index,review:{verdict:'패배'}});
  const groups=[group('3-1',1),group('3-2',2),group('3-2',3),
    {...group('3-3',4),captureGaps:[{}]},group('3-5',5),group('3-6',6),
    {...group('4-3',7),streakEstimate:{verdict:'패배'}},
    {stage:'4-5',index:8,review:{verdict:'패배',viewBlocked:true}},
    {stage:'4-6',index:9,review:{verdict:'승리'}}];
  const view=progress(data,5,groups);
  assert.equal(view.focus,undefined);
  assert.deepEqual(view.rounds.map(r=>r.now),['L','-','-','L','L','-','-','-','-','-']);
  assert.ok(view.rounds.every(r=>r.trend===''));
  assert.deepEqual(view.series.at(-1),{wins:0,total:3});
  assert.equal(view.rounds[0].seen,4);
  assert.equal(view.rounds[3].seen,1);
});

test('a cached summary cannot revive a scout frame when drilling into a match',()=>{
  const {progress}=require('../match-summary.js');
  const rows=[3,2,1].map(id=>({id,patch:'19.2',status:'complete',midgame:'LLL-------'}));
  const current={...replay,reviewFrames:['opening','both-bars'],
    review:{...replay.review,analysisProvider:'local',verdict:'패배'}};
  const unsafe=progress(rows,3,[current]);
  assert.equal(unsafe.rounds[0].now,'-');
  assert.equal(unsafe.focus,undefined);
  const clear=progress(rows,3,[{...current,frameTimes:{...current.frameTimes,'both-bars':6}}]);
  assert.equal(clear.focus.stage,'3-1');
});

function fight(index,stage,verdict,state={}){
  return {index,stage,frames:['first','opening'],reviewFrames:['opening'],
    review:{verdict,state:{stage,...state},factors:[{captureNumber:1}],
      perspectives:[{number:1,view:'내 실제 교전',visibleStage:stage}]}};
}

test('the first review, shortcut and key rounds reject a stale focus without losing manual navigation',()=>{
  const {reviewStart}=require('../match-summary.js');
  for(const provider of ['cloud','local','openai']){
    const loss=fight(1,'3-1','패배'), next=fight(2,'3-2','패배');
    loss.review.analysisProvider=next.review.analysisProvider=provider;
    loss.review.coachFocus=true;
    loss.review.factors[0].title='전열 조정';
    const r=loss.review;
    const good=reviewStart([loss,next]);
    assert.equal(good.initial,loss);
    assert.deepEqual(good.highlight,{g:loss,title:'전열 조정'});
    for(const bad of [
      {...loss,reviewFailed:true}, {...loss,captureUnavailable:true}, {...loss,error:'failed'},
      {...loss,captureGaps:[{after:2,seconds:7}]}, {...loss,unreadableFrames:['opening']},
      {...loss,streakEstimate:{verdict:'패배'}}, {...loss,compactShopFrames:['opening']},
      {...loss,review:{...r,viewBlocked:true}}, {...loss,review:{...r,perspectives:[]}},
      {...loss,review:{...r,factors:[]}}, {...loss,review:{...r,state:{stage:'4-1'}}},
      {...loss,review:{...r,perspectives:[{number:1,view:'정찰'}]}},
      {...loss,reviewFrames:['opening','first'],review:{...r,perspectives:[
        ...r.perspectives,{number:2,view:'정찰'}]}}
    ]){
      const groups=[bad,next], saved=JSON.stringify(groups);
      const {initial,highlight}=reviewStart(groups);
      assert.equal(initial,next);
      assert.deepEqual(highlight,{g:next,title:'첫 패배 기록'});
      assert.deepEqual(analyze(groups).rounds,groups);
      assert.deepEqual(analyze(groups).key,[highlight]);
      assert.equal(JSON.stringify(groups),saved);
      assert.equal(reviewStart([bad]).highlight,undefined);
    }
  }
});

test('choose a verified turning point over a held outcome and keep a usable board when it is all we have',()=>{
  const {reviewStart}=require('../match-summary.js');
  const unclear=fight(1,'2-3','판단 보류'), win=fight(2,'3-1','승리'), loss=fight(3,'3-2','패배');
  Object.assign(unclear.review,{analysisProvider:'cloud',coachFocus:true});
  Object.assign(loss.review,{streak:'3연승',streakReadings:{first:3,opening:3}});
  const before=JSON.stringify(unclear);
  assert.deepEqual(reviewStart([unclear,win,loss]),{initial:loss,highlight:{g:loss,title:'3연승 후 패배'}});
  assert.deepEqual(reviewStart([unclear]),{initial:unclear,highlight:undefined});
  assert.equal(JSON.stringify(unclear),before);
  assert.equal(reviewStart([]).initial,undefined);
  assert.equal(reviewStart([game(1,'2-1','승리')]).highlight,undefined);
  for(const extra of [{...loss,index:10},{...loss,stage:'2-6'}]){
    assert.equal(reviewStart([unclear,win,loss,extra]).initial,win);
  }
});

test('growth drills require an unambiguous, usable fight even when a cached loss matches',()=>{
  const {progress}=require('../match-summary.js');
  const rows=[3,2,1].map(id=>({id,patch:'19.2',status:'complete',midgame:'LWW-------'}));
  for(const provider of ['local','cloud']){
    const loss=fight(10,'3-1','패배'), win=fight(11,'3-2','승리');
    loss.review.analysisProvider=win.review.analysisProvider=provider;
    const report=loss.review;
    const healthy=progress(rows,3,[loss,win]);
    assert.equal(healthy.focus.stage,'3-1');
    assert.deepEqual(healthy.series.at(-1),{wins:1,total:2});
    for(const bad of [
      [{...loss,reviewFailed:true}],
      [{...loss,error:'분석 실패'}],
      [fight(10,'2-6','승리'),loss],
      [{...loss,review:{...report,factors:[]}}],
      [{...loss,review:{...report,factors:[{}]}}],
      [{...loss,review:{...report,factors:[],perspectives:[{number:1,view:'정찰'}]}}]
    ]){
      const view=progress(rows,3,[...bad,win]);
      assert.equal(view.focus,undefined);
      assert.deepEqual(view.rounds[0],{stage:'3-1',seen:2,losses:2,now:'-',trend:''});
      assert.deepEqual(view.series.at(-1),{wins:1,total:1});
    }
  }
});

test('compare direct reversals within the first game, in original order without changing key rounds',()=>{
  const groups=[fight(8,'3-1','승리'),fight(9,'3-2','패배'),fight(10,'3-3','승리'),
    fight(11,'3-5','패배'),fight(12,'3-6','패배'),fight(13,'4-1','승리')];
  const before=JSON.stringify(groups), key=analyze(groups).key;
  const pairs=turningPoints(groups);
  assert.deepEqual(pairs.map(p=>p.map(s=>s.g.index)),[[8,9],[9,10]]);
  assert.equal(pairs[0][1].g,groups[1]);
  assert.equal(pairs[0][1].frame,'opening');
  assert.deepEqual(analyze(groups).key,key);
  assert.equal(JSON.stringify(groups),before);
  assert.equal(turningPoints([fight(11,'3-3','승리'),fight(12,'3-4','패배')]).length,0);
  assert.equal(turningPoints([fight(11,'3-1','승리'),fight(12,'4-2','패배')]).length,0);
});

test('intervening groups, duplicated indexes or stages invalidate affected sides even outside the pair',()=>{
  const a=fight(1,'3-1','승리'), b=fight(2,'3-2','패배'), c=fight(3,'3-3','승리');
  for(const groups of [[b,a],[a,{index:8},b],[a,{...b,index:3}],[a,{...c,index:2}],
    [a,b,c,fight(5,'3-2','승리')],[a,b,c,fight(2,'4-1','승리')]]){
    assert.deepEqual(turningPoints(groups),[]);
  }
  assert.equal(turningPoints([a,b,c,{...a,index:7}]).length,1);
});

test('a change of result never connects estimates, gaps, ambiguous views or failed recordings',()=>{
  const a=fight(1,'3-1','승리'), b=fight(2,'3-2','패배');
  const scout={number:2,view:'정찰'};
  for(const change of [
    {review:null},{review:{...a.review,verdict:'판단 보류'},streakEstimate:{verdict:'승리'}},
    {streakEstimate:{verdict:'승리'}},{captureGaps:[{after:5}]},{unreadableFrames:['first']},
    {viewBreaks:[8]},{captureUnavailable:true},{error:'error'},{reviewFailed:true},
    {compactShopFrames:['opening']},{frames:[]},{review:{...a.review,viewBlocked:true}},
    {review:{...a.review,state:{stage:'4-1'}}},{review:{...a.review,perspectives:[]}},
    {review:{...a.review,factors:[]}},{review:{...a.review,perspectives:[{number:1,view:'내 준비 화면'}]}},
    {reviewFrames:['opening','first'],review:{...a.review,perspectives:[...a.review.perspectives,scout]}}
  ])assert.deepEqual(turningPoints([{...a,...change},b]),[]);
  assert.deepEqual(turningPoints([a,{...b,review:{...b.review,verdict:'판단 보류'}}]),[]);
});

test('a damage comparison never jumps a gap, duplicate stage, or estimated outcome',()=>{
  const first=fight(1,'2-5','패배',{health:74,healthSource:'partial'});
  const last=fight(2,'2-6','승리',{health:59,healthSource:'combat'});
  assert.equal(previousReview([first,last],last),first.review);
  assert.equal(previousReview([first,last],first),undefined);
  for(const change of [{index:4},{captureGaps:[{}]},{viewBreaks:[1]},{captureUnavailable:true},
      {streakEstimate:{}},{reviewFailed:true},{compactShopFrames:['opening']},{review:{...first.review,viewBlocked:true}},
      {review:{...first.review,perspectives:[{view:'정찰'}]}},{review:{...first.review,perspectives:[{visibleStage:'3-1'}]}}]){
    assert.equal(previousReview([{...first,...change},last],last),undefined);
  }
  assert.equal(previousReview([first,last,{...first}],last),undefined);
  assert.equal(previousReview([first,{},last],last),undefined);
  const hp=changes(turningPoints([first,last])[0])[2];
  assert.ok(hp.beforeEstimate && hp.afterEstimate);
  assert.equal(hp.delta,-15);
});

test('compare individual HUD values without coercing absent gold, levels or health into zero',()=>{
  const compare=(before,after)=>changes(turningPoints([
    fight(1,'2-5','패배',before),fight(2,'2-6','승리',after)])[0]);
  assert.deepEqual(compare({gold:'미확인',level:'6',health:82},{gold:0,level:7,health:'71'}),[
    {label:'골드',before:null,after:0,delta:null},
    {label:'레벨',before:6,after:7,delta:1},
    {label:'체력',before:82,after:71,delta:-11}]);
  for(const gold of ['',null,'4.5','36 · 전투 전',true,NaN,1.5,-1,[],undefined]){
    const fields=compare({gold,level:0},{gold:'7',level:11});
    assert.ok(fields.every(v=>v.delta===null));
  }
  assert.equal(compare({gold:0},{gold:'0'})[0].delta,0);
});

test('in-fight estimates are temporary, scoped to both selected rounds and cannot override a saved zero',()=>{
  const pair=turningPoints([fight(7,'3-1','승리',{gold:0,level:'7 · 전투 전'}),
    fight(8,'3-2','패배',{gold:'미확인',level:8})])[0];
  const before=JSON.stringify(pair);
  const extra=pair.map(({g},i)=>({index:g.index,stage:g.stage,verdict:g.review.verdict,
    values:{gold:24+i,level:9,health:i?66:80}}));
  const row=changes(pair,extra);
  assert.deepEqual(row[0],{label:'골드',before:0,after:25,afterEstimate:true,delta:25});
  assert.equal(row[1].before,null);
  assert.equal(row[1].after,8);
  assert.equal(row[2].delta,-14);
  assert.ok(row[2].beforeEstimate && row[2].afterEstimate);
  for(const stale of [[],extra.slice(1),extra.slice().reverse(),[extra[0],{...extra[1],stage:'3-5'}],
    [extra[0],{...extra[1],verdict:'승리'}]])assert.deepEqual(changes(pair,stale),changes(pair));
  assert.equal(JSON.stringify(pair),before);
});
