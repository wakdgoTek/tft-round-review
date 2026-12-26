import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {generateKeyPair,SignJWT} from 'jose';
import worker,{Vault,verifyGoogle} from './worker.mjs';

const id='b'.repeat(32), owner='a'.repeat(64), client='123-test.apps.googleusercontent.com';
function fixture(){
  const db=new DatabaseSync(':memory:');
  const store={sql:{databaseSize:0,exec(sql,...args){
    if(sql.includes(';'))return db.exec(sql);
    const q=db.prepare(sql);
    const rows=q.all(...args.map(a=>a instanceof ArrayBuffer?new Uint8Array(a):a));
    return {toArray:()=>rows};
  }},getAlarm:async()=>null,setAlarm:async()=>{},transactionSync:fn=>fn()};
  const vault=new Vault({storage:store},{GOOGLE_CLIENT_ID:client});
  const run=(path,headers={},body='{}')=>vault.fetch(new Request('https://internal/'+path,{method:'POST',headers,body}));
  async function login(who=owner,notice) {
    const {nonce}=await (await run('challenge')).json();
    const data=JSON.stringify({who,nonce,notice});
    const {token}=await (await run('login',{},data)).json();
    assert.equal((await run('login',{},data)).status,401);
    const hash=Buffer.from(await crypto.subtle.digest('SHA-256',Buffer.from(token))).toString('hex');
    return {'x-session':hash,'x-match':id,'x-info':'e30='};
  }
  return {db,run,login,vault,store};
}
test('Google signature, audience, nonce, issuer and verified email are mandatory',async()=>{
  const {publicKey,privateKey}=await generateKeyPair('RS256');
  const claims={nonce:owner,sub:'one',email_verified:true,aud:client,iss:'https://accounts.google.com'};
  const sign=p=>new SignJWT(p).setProtectedHeader({alg:'RS256'}).setIssuedAt().setExpirationTime('1m').sign(privateKey);
  assert.equal((await verifyGoogle(await sign(claims),client,owner,publicKey)).length,64);
  for(const diff of [{aud:'other'},{iss:'invalid'},{nonce:'bad'},{email_verified:false},{azp:'other'}])
    await assert.rejects(verifyGoogle(await sign({...claims,...diff}),client,owner,publicKey));
});
test('no provider or no consent fails closed before storage',async()=>{
  const req=()=>new Request('https://unit/challenge',{method:'POST',body:'{}'});
  assert.equal((await worker.fetch(req(),{})).status,503);
  assert.equal((await worker.fetch(req(),{GOOGLE_CLIENT_ID:client})).status,403);
});
test('exact user scope, one-time login, account removal, logout and rotation',async()=>{
  const {login,run}=fixture(), a=await login(),b=await login('e'.repeat(64));
  assert.equal((await run('save',a,'report')).status,200);
  assert.equal((await run('load',b)).status,404);
  assert.equal((await (await run('list',b)).json()).rows.length,0);
  assert.equal(await (await run('load',a)).text(),'report');
  const next=await login();
  assert.equal((await run('load',a)).status,401);
  assert.equal((await run('delete',next)).status,200);
  assert.equal((await run('list',next)).status,401);
  assert.equal((await run('load',await login())).status,404);
  assert.equal((await run('logout',b)).status,200);
  assert.equal((await run('list',b)).status,401);
});
test('capacity and size caps do not double count updates or extend expiry',async()=>{
  const {login,run,db,vault}=fixture(),a=await login();
  assert.equal((await run('save',a,new Uint8Array(524289))).status,400);
  const first=await (await run('save',a)).json();
  db.exec('UPDATE usage SET n=64');
  assert.equal((await run('save',{...a,'x-match':'d'.repeat(32)})).status,507);
  const next=await (await run('save',a)).json();
  assert.equal(first.created,next.created);
  assert.equal(next.available,false);
  db.exec('UPDATE reports SET created=1');
  assert.equal((await run('load',a)).status,404);
  await vault.alarm();
  assert.equal(db.prepare('SELECT count(*) n FROM reports').get().n,0);
});
test('capacity is admin-only and reports counts without identifiers or data',async()=>{
  const {login,run,vault}=fixture(), a=await login();
  const read=secret=>new Request('https://vault/capacity',{headers:{authorization:'Bearer '+secret}});
  const env={LIMIT:{limit:async()=>({success:true})},VAULT:{idFromName:x=>x,get:()=>({fetch:url=>vault.fetch(new Request(url))})}};
  assert.equal((await worker.fetch(read(owner),env)).status,403);
  env.CAPACITY_SHA256=Buffer.from(await crypto.subtle.digest('SHA-256',Buffer.from(owner))).toString('hex');
  assert.equal((await worker.fetch(read('c'.repeat(64)),env)).status,403);
  await run('save',a,'private');
  await run('save',a,'updated');
  const count=async()=> (await worker.fetch(read(owner),env)).json();
  const expected={day:Math.floor(Date.now()/86400000),used:1,limit:64,retained:1,samples:0,tested:0,agree:0,bytes:7};
  assert.deepEqual(await count(),expected);
  await run('delete',a);
  assert.deepEqual(await count(),{...expected,retained:0,bytes:0});
});

test('separate consent, new games only, bounded study, withdrawal and cross-account shadow scoring',async()=>{
  const {login,run,db,vault}=fixture(),a=await login(),b=await login('e'.repeat(64));
  const terms='pose-v1', change=(h,enable)=>run('participation',h,JSON.stringify({enable,terms}));
  const vec=n=>Buffer.alloc(720,n).toString('base64');
  const rows=[[0,'DA_A',1,vec(19)],[0,'DA_B',0,vec(237)]];
  const send=(h,r=rows)=>run('study',h,JSON.stringify({terms,season:19,version:'16.24.1',rows:r}));
  await run('save',a);
  assert.equal((await send(a)).status,403);
  assert.equal((await run('participation',a,'{"enable":true}')).status,400);
  for(const h of [a,b])assert.equal((await change(h,true)).status,200);
  assert.equal((await send(a)).status,403);
  db.exec('UPDATE participation SET agreed=1');
  assert.equal((await send(b)).status,403);
  for(const bad of [[],[rows[0],rows[0]],[[0,'bad name',1,vec(19)]],[[1,'DA_A',0,vec(19)]],[[0,'DA_A',0,vec(0)]]])
    assert.equal((await send(a,bad)).status,400);
  assert.equal((await send(a)).status,200);
  assert.equal((await send(a)).status,409);
  const other={...a,'x-match':'d'.repeat(32)};
  await run('save',other);
  await send(other);
  assert.equal(db.prepare('SELECT SUM(tested) n FROM study').get().n,0);
  db.exec('UPDATE study SET created=created-1000');
  await run('save',b);
  assert.equal((await send(b)).status,200);
  assert.equal(db.prepare('SELECT SUM(agree) n FROM study').get().n,2);
  await change(a,false);
  assert.equal((await send(a)).status,403);
  assert.equal((await run('load',a)).status,200);
  assert.equal(db.prepare('SELECT COUNT(*) n FROM study').get().n,1);
  db.exec('UPDATE study SET created=1');
  await vault.alarm();
  assert.equal(db.prepare('SELECT COUNT(*) n FROM study').get().n,0);
  await run('delete',b);
  assert.equal(db.prepare('SELECT COUNT(*) n FROM participation').get().n,0);
});

test('login choices are validated atomically, isolated and independent on withdrawal',async()=>{
  const {login,run,db}=fixture();
  const a=await login(),b=await login('f'.repeat(64));
  const change=(h,p)=>run('participation',h,JSON.stringify(p));
  const prefs=async h=>{const r=await (await run('list',h)).json();return [r.study,r.beta]};
  const both=['pose-v1','beta-1'];
  assert.equal((await change({}, {accept:both})).status,401);
  for(const accept of [true,[],['beta-1','beta-1'],['pose-v1','bad'],[1],null])
    assert.equal((await change(a,{accept})).status,400);
  assert.deepEqual(await prefs(a),[false,false]);
  assert.deepEqual((await (await change(a,{accept:both})).json()).accepted,both);
  assert.deepEqual(await prefs(a),[true,true]);
  assert.deepEqual(await prefs(b),[false,false]);
  await change(b,{accept:['beta-1']});
  assert.deepEqual(await prefs(b),[false,true]);
  const same=await login();
  assert.deepEqual(await prefs(same),[true,true]);
  await change(same,{terms:'beta-1',enable:false});
  assert.deepEqual(await prefs(same),[true,false]);
  await change(same,{accept:['beta-1']});
  await change(same,{terms:'pose-v1',enable:false});
  assert.deepEqual(await prefs(same),[false,true]);
  await run('delete',same);
  assert.deepEqual(await prefs(await login()),[false,false]);
  assert.equal(db.prepare('SELECT COUNT(*) n FROM diagnostics_consent').get().n,1);
});

test('upgrade dialog is per account and independent of both grants',async()=>{
  const {login,run,db}=fixture(),version='review-options-v1';
  const list=async h=>(await run('list',h)).json();
  const send=(h,data)=>run('participation',h,JSON.stringify(data));
  const a=await login(),b=await login('e'.repeat(64),version);
  assert.equal((await list(a)).pendingNotice,version);
  assert.equal((await list(b)).pendingNotice,null);
  assert.equal((await send(a,{seen:'wrong'})).status,400);
  assert.equal((await send(a,{seen:version,accept:['beta-1']})).status,400);
  assert.equal((await list(a)).pendingNotice,version);
  assert.equal((await send(a,{seen:version})).status,200);
  const again=await login();
  const saved=await list(again);
  assert.deepEqual([saved.pendingNotice,saved.study,saved.beta],[null,false,false]);
  const c=await login('c'.repeat(64));
  await send(c,{accept:['pose-v1']});
  assert.equal((await list(c)).pendingNotice,version);
  await send(c,{accept:['beta-1']});
  assert.equal((await list(c)).pendingNotice,null);
  await send(c,{terms:'beta-1',enable:false});
  assert.equal((await list(c)).pendingNotice,null);
  await run('delete',again);
  assert.equal(db.prepare('SELECT COUNT(*) n FROM seen_notice').get().n,2);
  assert.equal((await list(await login())).pendingNotice,version);
});
