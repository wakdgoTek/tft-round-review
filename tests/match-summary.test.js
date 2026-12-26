'use strict';

const test=require('node:test');
const assert=require('node:assert/strict');
const {result,analyze}=require('../match-summary.js');

function game(index,stage,verdict,streak) {
  return {index,stage,review:verdict?{verdict,streak}:null};
}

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
    index:i+1,stage:i===2?'3-7':'3-1',review:{analysisProvider,verdict:'판단 보류',factors:i===3?[{}]:[]}
  }));
  assert.deepEqual([...checks(groups)],[[1,['교전 미확인']],[2,['교전 미확인']]]);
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

test('progress uses previous matches on the same patch with known outcomes only',()=>{
  const {progress}=require('../match-summary.js');
  const row=(id,midgame,patch='19.2')=>({id,midgame,patch,status:'complete'});
  const data=[row(4,'WWWWWWWWWW'),row(3,'WLW-------'),row(2,'LLLLLLLLLL','19.1'),
    row(1,'LLLW------'),row(0,'LL--------')];
  assert.deepEqual(progress(data,3),{series:[{wins:1,total:4},{wins:2,total:3}],
    focus:{stage:'3-2',n:2,seen:2}});
  assert.equal(progress(data,1),null);
  data[3].autoPending=true;
  assert.equal(progress(data,3),null);
});
