import test from 'node:test';
import assert from 'node:assert/strict';
import worker from './worker.mjs';

const rows = [[32,3,-1,68,78,25,10,2,0],[42,-1,1,43,56,45,14,3,3]];
function run(data, predict, allowed = true) {
  const body = JSON.stringify(data);
  const request = new Request('https://example.org/v1/review', {method:'POST', body,
    headers:{'content-type':'application/json', 'content-length':String(body.length)}});
  return worker.fetch(request, {AI:{run:predict}, LIMIT:{limit:async()=>({success:allowed})}});
}
test('only a bounded array of numbers may reach inference',async()=>{
  for (const invalid of [[], Array(49).fill(rows[0]), [['message']], [rows[0].concat(1)],
    [{prompt:'no'}], [[32,0,0,0,0,0,0,0,4]], [[32,0,0,0,0,0,0,'1',0]]]) {
    assert.equal((await run(invalid,assert.fail)).status,400);
  }
  assert.equal((await run(rows,assert.fail,false)).status,429);
});
test('one batch, validated focus and legal drills only',async()=>{
  let calls=0;
  const reply = await run(rows, async (_model, inputs)=>{
    calls++;
    assert.deepEqual(inputs.response_format.json_schema.properties.r0.enum,['A','B']);
    return {response:{focus:'r0', r0:'B',r1:'C',other:'not returned'}};
  });
  assert.equal(calls,1);
  assert.deepEqual(await reply.json(),{picks:['B','C'],focus:0});
  assert.equal((await run(rows,async()=>({response:{focus:'r0',r0:'C',r1:'B'}}))).status,502);
  assert.equal((await run(rows,async()=>{throw Error('neuron quota');})).status,429);
});
