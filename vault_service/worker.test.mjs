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
test('upload recovery follows a membership, never a session, another user or a new registration',async()=>{
  const {login,run,db}=fixture();
  const binding=async h=>(await (await run('list',h)).json()).vaultBinding;
  const first=await binding(await login());
  assert.match(first,/^[0-9a-f]{64}$/);
  assert.notEqual(first,owner);
  assert.notEqual(first,await binding(await login('e'.repeat(64))));
  assert.equal((await run('list',{'x-session':first})).status,401);
  const next=await login();
  assert.equal(first,await binding(next));
  assert.equal((await run('delete',next)).status,200);
  assert.equal(db.prepare('SELECT COUNT(*) n FROM recovery_bindings WHERE owner=?').get(owner).n,0);
  assert.notEqual(first,await binding(await login()));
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

// Admin reports are deliberately separate from the anonymous counters.
test('account metrics require separate consent, preserve ownership and exclude private saves',async()=>{
  const {run,login,db,vault}=fixture(),a=await login(),b=await login('d'.repeat(64));
  const change=async(h,p)=>(await run('participation',h,JSON.stringify(p))).json();
  const admin=async()=>(await vault.fetch(new Request('https://internal/accounts'))).json();
  const enable=h=>change(h,{accept:['account-v1']});
  const prefs=async h=>(await run('list',h)).json();
  const metric=['0.74.0',[2,2,0,1,0,0,0,0,0],[[1,5,4,3,2,5,2,4,1],[1,6,6,4,4,6,4,2,2],[0,0,0,0,0,0,0,0,0]]];
  const save=async(h,label,stats=metric)=>(await run('save',{...h,
    'x-account-stats':btoa(JSON.stringify([label,'19.2',true,stats]))},'do-not-share')).json();
  assert.equal((await prefs(a)).accountPrompt,true);
  await change(a,{seen:'review-options-v2'});
  assert.equal((await prefs(a)).accountPrompt,false);
  await change(a,{accept:['pose-v1','beta-1']});
  assert.equal((await save(a,'0123456789AB')).shared,false);
  assert.deepEqual(await admin(),{accounts:[],games:[],events:[]});
  const ca=(await enable(a)).accountCode,cb=(await enable(b)).accountCode;
  assert.match(ca,/^[0-9A-F]{12}$/);
  assert.notEqual(ca,cb);
  assert.equal((await enable(a)).accountCode,ca);
  assert.equal((await save(a,ca)).shared,false);
  const other={...a,'x-match':'c'.repeat(32)};
  assert.equal((await save(other,ca)).shared,true);
  assert.equal((await save(other,ca)).shared,true);
  assert.equal((await save({...b,'x-match':other['x-match']},ca)).shared,false);
  assert.equal((await save(b,cb,['0.74.0',[2,2,0,0,0,0,0,0,0],[[1,3,4,0,0,0,0,0,0],...metric[2].slice(1)]])).shared,false);
  db.prepare('INSERT INTO study VALUES(?,?,?,?,?,?,?,?)').run(owner,other['x-match'],Date.now(),'v1','hidden',7,4,3);
  const event=(h,c,k)=>run('incident',h,JSON.stringify([c,k]));
  assert.equal((await event(b,ca,0)).status,403);
  assert.equal((await event(a,ca,6)).status,403);
  assert.equal((await event(a,ca,2)).status,200);
  const result=await admin();
  assert.equal(result.accounts.length,2);
  assert.equal(result.games.length,1);
  assert.equal(result.games[0].samples,7);
  assert.deepEqual(result.games[0].metrics,['19.2',true,...metric]);
  assert.equal(result.events[0].kind,2);
  for(const secret of [owner,other['x-match'],'do-not-share','hidden',a['x-session']])assert.ok(!JSON.stringify(result).includes(secret));
  const next=await login();
  assert.equal((await prefs(next)).accountCode,ca);
  await change(next,{terms:'account-v1',enable:false});
  assert.deepEqual(await admin(),{accounts:[cb],games:[],events:[]});
  assert.equal((await run('load',next)).status,200);
  assert.equal((await prefs(next)).study,true);
  assert.equal((await prefs(next)).beta,true);
  const again=(await enable(next)).accountCode;
  assert.notEqual(again,ca);
  assert.equal((await save({...next,'x-match':other['x-match']},again)).shared,false);
  assert.equal((await save({...next,'x-match':'f'.repeat(32)},again)).shared,true);
  await event(next,again,1);
  db.exec('UPDATE ops_games SET created=1;UPDATE ops_events SET last=1');
  assert.equal((await admin()).games.length,0);
  await vault.alarm();
  assert.equal(db.prepare('SELECT COUNT(*) n FROM ops_events').get().n,0);
  await run('delete',next);
  assert.deepEqual((await admin()).accounts,[cb]);
});

test('account reader key cannot be replaced by capacity key, browser origin or app session',async()=>{
  const {vault}=fixture();
  const token='9'.repeat(64);
  const request=(value,headers={})=>new Request('https://vault/accounts',{headers:{authorization:'Bearer '+value,...headers}});
  const env={LIMIT:{limit:async()=>({success:true})},VAULT:{idFromName:x=>x,get:()=>({fetch:url=>vault.fetch(new Request(url))})}};
  const hash=async value=>Buffer.from(await crypto.subtle.digest('SHA-256',Buffer.from(value))).toString('hex');
  env.CAPACITY_SHA256=await hash(owner);
  assert.equal((await worker.fetch(request(token),env)).status,403);
  env.ACCOUNTS_SHA256=await hash(token);
  assert.equal((await worker.fetch(request(owner),env)).status,403);
  assert.equal((await worker.fetch(request(token,{origin:'https://bad.example'}),env)).status,403);
  assert.equal((await worker.fetch(request(token),env)).status,200);
});
