const test = require('node:test');
const assert = require('node:assert/strict');
const {project,infer} = require('../review-board.js');
const units = new Map(['a','b'].map(id=>[id,{id,label:id}]));
test('both halves count from the frontline, without mirroring the columns',()=>{
  for(const aspect of [16/9, 21/9, 32/9]) {
    assert.deepEqual(project({team:0,x:.5-.113*.5/aspect,y:.313},aspect),{row:1,column:4});
    assert.deepEqual(project({team:1,x:.5+.107*2/aspect,y:.239},aspect),{row:1,column:6});
    assert.deepEqual(project({team:1,x:.5-.098*3.5/aspect,y:.081},aspect),{row:4,column:1});
  }
});
test('invalid camera, mid-combat drift and ambiguous lanes have no assigned hex',()=>{
  const p={team:0,x:.5,y:.313};
  for(const sample of [p,{...p,y:.239},{...p,y:.35},{...p,x:0},{...p,x:NaN}])
    assert.equal(project(sample,2),null);
  assert.equal(project({...p,y:.518},undefined),null);
});
test('retain duplicates, body-only units, unknown markers and unlocated skill evidence separately',()=>{
  const a={team:0,x:.5,y:.518}, b={team:1,x:.5,y:.239};
  const row={teams:[[{id:'a',stars:2}],[{id:'a',source:'교전 스킬 추정'},{id:'b'}]],
    bodyMatches:[{...b,id:'b',frame:'opening-late'},{...a,equipped:true,id:'a'}]};
  const [own,other]=infer({units,row,observed:{aspect:2,points:[a,b,{...a,y:.379}]},
    holders:[{...a,unit:units.get('a'),items:[{id:'x'},{id:'x'}]}]});
  assert.equal(own.units.length,2);
  assert.equal(own.units[0].stars,2);
  assert.equal(own.units[1].unitId,'');
  assert.deepEqual(own.units[0].items,['x','x']);
  assert.equal(other.units[0].unitId,'b');
  assert.equal(other.unplaced[0].unitId,'a');
  assert.equal(other.unplaced[0].row,undefined);
});
test('a collision does not move either unit onto an adjacent tile',()=>{
  const p={team:1,x:.5,y:.239};
  const [,team]=infer({units,row:{teams:[[],[]],bodyMatches:[{...p,id:'a'},{...p,id:'b'}]},
    observed:{aspect:2,points:[p]},holders:[]});
  assert.equal(team.units.length,0);
  assert.equal(team.unplaced.length,2);
});
