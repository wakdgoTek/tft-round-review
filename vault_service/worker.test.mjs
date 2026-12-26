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
  async function login(who=owner) {
    const {nonce}=await (await run('challenge')).json();
    const data=JSON.stringify({who,nonce});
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
