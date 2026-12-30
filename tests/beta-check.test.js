'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {describe,coverage}=require('../beta-check.js');

const ready={enabled:true,volatile:true,autoAnalyze:true,provider:'builtin'};
test('cloud account checks do not promise recording before sign-in or suggest local storage',()=>{
  for(const [vault,labels] of [
    [{connected:false},['Google 로그인 필요','보관함 미연결']],
    [{connected:true,available:false},['자동 기록 대기','서버 보관 중지']],
    [{connected:true,available:false,checkPending:true},['자동 기록 대기','연결 재확인 대기']],
    [{connected:true,available:true},['자동 기록 켜짐','서버 보관 가능']]
  ]){
    const result=describe({...ready,vault,archiveNotice:'private-test-value'});
    assert.deepEqual(result.checks.slice(0,2).map(c=>c.label),labels);
    assert.doesNotMatch(JSON.stringify(result),/private-test-value|폴더/);
  }
});
test('beta report never copies user input, credentials, file paths, match ids or raw errors',()=>{
  const secret='private-test-value';
  const record={id:secret,groups:[{index:9,stage:secret,error:secret,frames:[secret]}]};
  const d=describe({...ready,archiveNotice:secret,message:secret,captureError:secret,localKey:secret},record,9,null,secret,secret);
  assert.equal(d.text.includes(secret),false);
  assert.match(d.text,/번호 미확인/);
  assert.equal(d.jump,record.groups[0]);
  assert.equal(d.checks.filter(x=>!x.ok).length,2);
});
test('board counts are displayed squares and named wearers, without benched names or inferred identities',()=>{
  const metrics=coverage([{units:[{unitId:'a',items:['x','y']},{unitId:'b'}]},{units:[{unitId:'',items:['z']}],unplaced:[{unitId:'c'}]}]);
  assert.deepEqual(metrics,[[2,2],[0,1],[1,2]]);
  const record={status:'complete',groups:[{index:1,stage:'3-1',review:{}}]};
  assert.match(describe(ready,record,1,metrics,'0.65.0','상대 기물').text,/착용자 1\/2/);
  record.groups[0].review.viewBlocked=true;
  assert.doesNotMatch(describe(ready,record,1,metrics).text,/보드 이름/);
});
test('beta status separates a dropped feed, archive issues and unavailable settings',()=>{
  const d=describe({...ready,active:true,captureSignal:{state:'stalled'},lowSpace:true,provider:'openai',keyReady:false});
  assert.deepEqual(d.checks.map(c=>c.label),['화면 수신 지연','저장 공간 부족','분석 설정 확인']);
  assert.match(describe(null).text,/연결 확인 중/);
  assert.doesNotMatch(describe(ready).text,/선택 구간/);
  assert.match(describe({...ready,active:true,matches:[{status:'recording',captures:14}]}).text,/14장/);
});
test('failed capture reasons are categorized without including raw text',()=>{
  for(const [source,label] of [['임시 메모리','캡처 한도 도달'],['저장 공간','저장 공간 부족'],['기록 파일','저장 접근 오류']]){
    const d=describe({...ready,captureError:source+' /private/'});
    assert.equal(d.checks[0].label,label);
    assert.doesNotMatch(d.text,/private/);
  }
});
