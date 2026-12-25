import test from 'node:test';
import assert from 'node:assert/strict';
import worker,{Summary,valid} from './worker.mjs';

const group=[[0,0,0,0,0],[1,6,4,3,2],[0,0,0,0,0]];

test('study requires explicit consent, validates lobby totals, deduplicates, caps and expires',async()=>{
  const {DatabaseSync}=await import('node:sqlite');
  const db=new DatabaseSync(':memory:'), saved=new Map();
  let alarm=0;
  const storage={
    sql:{exec:(s,...args)=>{
      const rows=db.prepare(s).all(...args);
      return {one:()=>rows[0],toArray:()=>rows};
    }},
    get:k=>saved.get(k),put:(k,v)=>saved.set(k,v),getAlarm:()=>alarm,setAlarm:v=>alarm=v,
    transactionSync:fn=>fn(),deleteAll:()=>{db.exec('DROP TABLE tally; DROP TABLE seen');saved.clear();}
  };
  const obj=new Summary({storage});
  const env={LIMIT:{limit:async()=>({success:true})},TOTALS:{idFromName:x=>x,get:()=>({
    fetch:(...args)=>obj.fetch(new Request(...args))})}};
  const submit=(data,consent=true)=>{
    const body=JSON.stringify(data);
    return worker.fetch(new Request('https://example.test/v1/study/19.2'+(data?'':'/1090'),data?{
      method:'POST',body,headers:{'Content-Length':String(body.length),'Content-Type':'application/json',
      'X-HexNote-Consent':consent?'study-1':''}}:{}),env);
  };
  const lobby=n=>[1090,[[0,1,2,3,8,4,1],[1,1,n,0,1,1,0]]];
  assert.equal((await submit(lobby(0),false)).status,403);
  for(const bad of [{riotId:'x'},lobby(183),[1090,[[0,1,2,3,8,5,1]]],lobby(0).concat('account')])
    assert.equal((await submit(bad)).status,400);
  for(let i=0;i<9;i++)assert.equal((await submit(lobby(i))).status,204);
  await submit(lobby(0));
  assert.equal((await (await submit()).json()).status,'collecting');
  await submit(lobby(9));
  const published=await (await submit()).json();
  assert.equal(published.lobbies,10);
  assert.equal(published.cores[0].n,80);
  assert.deepEqual(published.items,[]);
  for(let i=10;i<80;i++)await submit(lobby(i));
  assert.equal((await submit(lobby(80))).status,429);
  assert.ok(alarm>Date.now());
  await obj.alarm();
  assert.equal((await (await submit()).json()).status,'collecting');
  db.close();
});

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
