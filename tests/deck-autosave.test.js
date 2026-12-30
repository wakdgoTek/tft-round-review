'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const source=require('node:fs').readFileSync(require.resolve('../deck-library.js'),'utf8');
const settle=()=>new Promise(resolve=>setImmediate(resolve));

// Drive the real library against versioned local storage and a virtual clock.
function editor(intercept=()=>{}){
  let time=0,key=0,season=19,value=0;
  const calls=[],timers=new Map(),nodes={},events={};
  const saved={version:0};
  const node=id=>nodes[id]??={close(){},classList:{toggle(){}}};
  const listen=(name,fn)=>{events[name]=fn;};
  const reply=(body,status=200)=>({ok:status===200,status,json:async()=>structuredClone(body)});
  const context={
    window:{addEventListener:listen},document:{getElementById:node,addEventListener:listen},
    queueMicrotask,clearTimeout:id=>timers.delete(id),
    setTimeout(fn,delay){timers.set(++key,{time:time+delay,fn});return key;},
    async fetch(url,options){
      const req=JSON.parse(options.body);
      calls.push(req);
      const send=()=>{
        if(req.action==='resume')return reply(saved);
        if(req.version!==saved.version)return reply({error:'conflict'},409);
        saved.data=req.data;
        return reply({version:++saved.version});
      };
      return (await intercept(req,send,saved,calls.length))??send();
    }
  };
  vm.runInNewContext(source,context);
  const api=context.deckLibrary({context:()=>({season}),capture:()=>({season,current:{value},base:null}),
    restore:data=>{value=data.current.value;}});
  async function wait(ms){
    const limit=time+ms;
    await settle();
    for(let n=0;timers.size;n++){
      assert.ok(n<30,'retry loop');
      const [id,t]=[...timers].sort((a,b)=>a[1].time-b[1].time)[0];
      if(t.time>limit)break;
      timers.delete(id); time=t.time; t.fn();
      await settle();
    }
    time=limit;
  }
  return {calls,saved,wait,status:node('deck-status'),warning:node('deck-warning'),retry:node('deck-recover'),
    close:()=>events.pagehide(),edit:n=>{value=n;api.changed();},start:async(next=19)=>{season=next;await api.start();}};
}

test('coalesces edits, sends no extra reads when healthy and flushes on hide',async()=>{
  const e=editor();
  await e.start();
  e.edit(1);e.edit(2);await e.wait(200);
  assert.equal(e.calls.length,1);
  e.close();await e.wait(20000);
  assert.deepEqual(e.calls.map(r=>r.action),['resume','autosave']);
  assert.equal(e.saved.data.current.value,2);
});

test('lost write, acknowledgement and startup read all recover without another edit',async()=>{
  for(const fault of ['read','write','ack','badAck']){
    const e=editor((req,send,saved,n)=>{
      if(n!==(fault==='read'?1:2))return;
      if(fault==='ack'||fault==='badAck')send();
      if(fault==='badAck')return {ok:true,json:async()=>({version:90})};
      throw TypeError('offline');
    });
    await e.start();e.edit(1);await e.wait(15000);
    assert.equal(e.saved.version,1,fault);
    assert.equal(e.saved.data.current.value,1,fault);
    assert.match(e.status.textContent,/저장됨/);
    e.edit(2);await e.wait(300);
    assert.equal(e.saved.version,2,fault);
    assert.equal(e.saved.data.current.value,2,fault);
  }
});

test('edits during reconciliation supersede the lost acknowledgement, never the other way around',async()=>{
  let release;
  const gate=new Promise(resolve=>{release=resolve;});
  const e=editor(async(req,send,saved,n)=>{
    if(n===2){send();throw TypeError('lost');}
    if(n===3)await gate;
  });
  await e.start();e.edit(1);await e.wait(1800);
  assert.equal(e.calls[2].action,'resume');
  e.edit(2);e.edit(3);await e.wait(800);
  assert.equal(e.calls.length,3);
  release();await e.wait(3000);
  assert.equal(e.saved.version,2);
  assert.equal(e.saved.data.current.value,3);
  assert.equal(e.calls.length,4);
});

test('a different baseline or a newer foreign version cannot be claimed as our acknowledgement',async()=>{
  for(const mode of ['baseline','advanced','refused']){
    const e=editor((req,send,saved,n)=>{
      if(n!==2)return;
      saved.version=mode==='advanced'?2:1;
      saved.data={...req.data,base:mode==='baseline'?{comparison:true}:null};
      if(mode==='refused')return send();
      throw TypeError('offline');
    });
    await e.start();e.edit(1);await e.wait(2000);
    e.edit(2);await e.wait(30000);e.close();await settle();
    assert.equal(e.warning.hidden,false);
    assert.match(e.retry.textContent,/새 이름/);
    assert.equal(e.saved.data.current.value,1);
    assert.equal(e.calls.filter(r=>r.action==='autosave').length,1);
  }
});

test('stops retrying a prolonged outage and preserves the latest edit for manual recovery',async()=>{
  let offline=true;
  const e=editor(req=>{if(offline&&req.action==='autosave')throw TypeError('offline');});
  await e.start();e.edit(1);await e.wait(60000);
  e.edit(2);await e.wait(60000);
  assert.equal(e.calls.filter(r=>r.action==='autosave').length,4);
  assert.equal(e.warning.hidden,false);
  offline=false;
  await e.retry.onclick();
  assert.equal(e.warning.hidden,true);
  assert.equal(e.saved.version,1);
  assert.equal(e.saved.data.current.value,2);
});

test('a late startup read cannot overwrite unsaved edits or silently replace another draft',async()=>{
  const e=editor((req,send,saved,n)=>{
    if(n===1){Object.assign(saved,{version:1,data:{season:19,current:{value:42}}});throw TypeError('offline');}
  });
  await e.start();e.edit(1);await e.wait(10000);
  assert.equal(e.saved.data.current.value,42);
  assert.equal(e.warning.hidden,false);
  assert.equal(e.calls.length,2);
});

test('a successful read retry or acknowledged edit leaves future saves enabled',async()=>{
  for(const failAt of [1,2]){
    const e=editor((req,send,saved,n)=>{if(n===failAt){send();throw TypeError('offline');}});
    await e.start();
    if(failAt===2)e.edit(1);
    await e.wait(5000);
    e.edit(5);await e.wait(300);
    assert.equal(e.saved.data.current.value,5);
    assert.equal(e.saved.version,failAt);
  }
});

test('a late recovery read cannot apply a prior season draft or resume its pending writes',async()=>{
  let release;
  const gate=new Promise(resolve=>{release=resolve;});
  const e=editor(async(req,send,saved,n)=>{
    if(n===2)throw TypeError('offline');
    if(n===3){
      await gate;
      return {ok:true,json:async()=>({version:0})};
    }
  });
  await e.start();e.edit(1);await e.wait(1400);
  assert.equal(e.calls[2].action,'resume');
  await e.start(20);
  e.edit(2);await e.wait(300);
  release();await e.wait(10000);
  assert.deepEqual(e.calls.filter(r=>r.action==='autosave').map(r=>r.season),[19,20]);
  assert.equal(e.saved.data.season,20);
  assert.equal(e.saved.data.current.value,2);
  assert.equal(e.warning.hidden,true);
  assert.match(e.status.textContent,/저장됨/);
});

test('rejects invalid readback versions and never writes through a local validation error',async()=>{
  for(const error of [{version:1},{version:-1},{version:0,data:{current:{}}},null]){
    const e=editor(()=>({ok:true,json:async()=>error}));
    await e.start();e.edit(1);await e.wait(10000);e.close();await settle();
    assert.equal(e.calls.length,1);
    assert.equal(e.warning.hidden,false);
    assert.equal(e.saved.version,0);
  }
  const e=editor(req=>req.action==='autosave'?{ok:false,status:400,json:async()=>({error:'invalid'})}:undefined);
  await e.start();e.edit(1);await e.wait(60000);
  assert.equal(e.calls.length,2);
  assert.equal(e.warning.hidden,false);
});
