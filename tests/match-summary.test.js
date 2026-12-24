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
