import test from 'node:test';
import assert from 'node:assert/strict';
import worker,{Summary,valid} from './worker.mjs';

const group=[[0,0,0,0,0],[1,6,4,3,2],[0,0,0,0,0]];

test('reject unexpected fields, implausible totals and empty batches',()=>{
  assert.ok(valid(group));
  for(const bad of [null,[],{id:'a'},group.concat('id'),[group[0],group[0],group[0]],
      ...[[1,2,3,1,1],[3,0,0,0,1],[1,-1,0,0,0],[1,0,0,0,'a'],[49,0,0,0,0],[2,1,0.5,1,0]]
        .map(g=>[g,group[0],group[0]])]) assert.equal(valid(bad),false);
});

test('only aggregate snapshots in batches of ten, strip identifying headers',async()=>{
  const map=new Map();
  const storage={get:k=>structuredClone(map.get(k)),put:(k,v)=>map.set(k,structuredClone(v)),transaction:fn=>fn(storage)};
  const summary=new Summary({storage});
  const env={LIMIT:{limit:async()=>({success:true})},TOTALS:{idFromName:v=>v,get:()=>({
    fetch:(...args)=>{
      const req=new Request(...args);
      assert.equal(req.headers.get('CF-Connecting-IP'),null);
      return summary.fetch(req);
    }})}};
  const submit=async data=>{
    const body=JSON.stringify(data);
    return worker.fetch(new Request('https://example.org/v1/recognition/10',data?{method:'POST',body,
      headers:{'Content-Length':String(body.length),'Content-Type':'application/json','CF-Connecting-IP':'192.0.2.1'}}:{}),env);
  };
  assert.equal((await submit({id:1})).status,400);
  for(let n=0;n<9;n++) assert.equal((await submit(group)).status,204);
  assert.equal((await (await submit()).json()).status,'collecting');
  await submit(['edited']);
  await submit(group);
  await submit(group);
  const snap=await (await submit()).json();
  assert.equal(snap.edited,1);
  assert.equal(snap.matches,10);
  assert.deepEqual(snap.groups[1],[10,60,40,30,20]);
  assert.equal(map.size,2);
  env.LIMIT.limit=async()=>({success:false});
  assert.equal((await submit(group)).status,429);
});
