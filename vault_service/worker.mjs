import {createRemoteJWKSet,jwtVerify} from 'jose';

const keys=createRemoteJWKSet(new URL('https://www.googleapis.com/oauth2/v3/certs'));
const DAY=86400000, TERMS='vault-v1', MAX=512*1024, DAILY=64, TTL=7*DAY;
const random=()=>crypto.randomUUID().replaceAll('-','')+crypto.randomUUID().replaceAll('-','');
const valid=x=>typeof x==='string' && /^[0-9a-f]{64}$/.test(x);
const digest=async x=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(x))),
  b=>b.toString(16).padStart(2,'0')).join('');
const reply=(status,data={})=>Response.json(data,{status,headers:{'cache-control':'no-store','x-content-type-options':'nosniff'}});
const configured=env=>/^[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com$/.test(env.GOOGLE_CLIENT_ID||'');

export async function verifyGoogle(jwt,client,nonce,jwks=keys){
  const {payload:p}=await jwtVerify(jwt,jwks,{issuer:['https://accounts.google.com','accounts.google.com'],
    audience:client,algorithms:['RS256'],maxTokenAge:'5m',requiredClaims:['sub','nonce','exp','iat']});
  if(!valid(nonce)||p.nonce!==nonce||!p.sub||typeof p.sub!=='string'||p.email_verified!==true||
     (p.azp && p.azp!==client))throw Error('identity');
  return digest('google:'+p.sub);
}

export default {async fetch(req,env){
  const {pathname,search}=new URL(req.url);
  if(pathname==='/health'&&req.method==='GET')return reply(200,{ready:configured(env),terms:TERMS});
  if(req.method!=='POST'||search||!['/challenge','/login','/list','/save','/load','/logout','/delete','/check'].includes(pathname))return reply(404);
  if(!configured(env))return reply(503);
  if(req.headers.has('Origin')||req.headers.get('x-hexnote-terms')!==TERMS)return reply(403);
  if(!(await env.LIMIT.limit({key:req.headers.get('cf-connecting-ip')||'unknown'})).success)return reply(429);
  const size=Number(req.headers.get('content-length'));
  if(!Number.isSafeInteger(size)||size<1||size>(pathname==='/save'?MAX:8192))return reply(413);
  const bound=env.VAULT.get(env.VAULT.idFromName('hexnote-private-v1'));
  try{
    if(pathname==='/login'){
      const {credential,nonce}=await req.json();
      const who=await verifyGoogle(credential,env.GOOGLE_CLIENT_ID,nonce);
      return bound.fetch('https://internal/login',{method:'POST',body:JSON.stringify({who,nonce})});
    }
    if(pathname==='/challenge')return bound.fetch('https://internal/challenge');
    const raw=req.headers.get('authorization')||'';
    if(!/^Bearer [0-9a-f]{64}$/.test(raw))return reply(401);
    const headers={'x-session':await digest(raw.slice(7)),'x-match':req.headers.get('x-match')||'',
      'x-info':req.headers.get('x-info')||''};
    if(headers['x-info'].length>4096)return reply(400);
    return bound.fetch('https://internal'+pathname,{method:'POST',headers,body:req.body});
  }catch{return reply(pathname==='/login'?401:503)}
}};

export class Vault{
  constructor(ctx,env){
    this.store=ctx.storage;
    this.client=env.GOOGLE_CLIENT_ID;
    this.sql=this.store.sql;
    this.sql.exec('CREATE TABLE IF NOT EXISTS challenge(nonce TEXT PRIMARY KEY,until INTEGER);'+
      'CREATE TABLE IF NOT EXISTS members(owner TEXT PRIMARY KEY,terms TEXT,agreed INTEGER);'+
      'CREATE TABLE IF NOT EXISTS sessions(key TEXT PRIMARY KEY,owner TEXT,until INTEGER);'+
      'CREATE TABLE IF NOT EXISTS reports(owner TEXT,id TEXT,created INTEGER,info TEXT,data BLOB,PRIMARY KEY(owner,id));'+
      'CREATE INDEX IF NOT EXISTS expiry ON reports(created);'+
      'CREATE INDEX IF NOT EXISTS valid_until ON sessions(until);'+
      'CREATE INDEX IF NOT EXISTS nonce_until ON challenge(until);'+
      'CREATE TABLE IF NOT EXISTS usage(day INTEGER PRIMARY KEY,n INTEGER)');
  }
  one(sql,...args){return this.sql.exec(sql,...args).toArray()[0]}
  clean(now){
    this.sql.exec('DELETE FROM reports WHERE created<=?',now-TTL);
    this.sql.exec('DELETE FROM challenge WHERE until<=?',now);
    this.sql.exec('DELETE FROM sessions WHERE until<=?',now);
    this.sql.exec('DELETE FROM usage WHERE day<?',Math.floor(now/DAY));
    this.sql.exec('DELETE FROM members WHERE agreed<=? AND owner NOT IN (SELECT owner FROM sessions) AND owner NOT IN (SELECT owner FROM reports)',now-30*DAY);
  }
  async alarm(){
    this.clean(Date.now());
    if(this.one('SELECT 1 FROM members LIMIT 1')||this.one('SELECT 1 FROM challenge LIMIT 1'))
      await this.store.setAlarm(Date.now()+3600000);
  }
  async fetch(req){
    const path=new URL(req.url).pathname,now=Date.now(),day=Math.floor(now/DAY);
    if(path==='/challenge'){
      if(await this.store.getAlarm()===null)await this.store.setAlarm(now+3600000);
      this.sql.exec('DELETE FROM challenge WHERE until<=?',now);
      if(this.one('SELECT COUNT(*) n FROM challenge').n>=100)return reply(429);
      const nonce=random();
      this.sql.exec('INSERT INTO challenge VALUES(?,?)',nonce,now+180000);
      return reply(200,{nonce,client:this.client});
    }
    if(path==='/login'){
      const {nonce,who}=await req.json();
      const token=random(),key=await digest(token);
      return this.store.transactionSync(()=>{
        if(!valid(who)||!this.one('SELECT 1 FROM challenge WHERE nonce=? AND until>?',nonce,Date.now()))return reply(401);
        this.sql.exec('DELETE FROM challenge WHERE nonce=?',nonce);
        if(this.one('SELECT COUNT(*) n FROM members').n>=1000&&!this.one('SELECT 1 FROM members WHERE owner=?',who))return reply(429);
        this.sql.exec('INSERT OR REPLACE INTO members VALUES(?,?,?)',who,TERMS,now);
        this.sql.exec('DELETE FROM sessions WHERE owner=?',who);
        this.sql.exec('INSERT INTO sessions VALUES(?,?,?)',key,who,now+30*DAY);
        return reply(200,{token});
      });
    }
    // Read the upload before authorization so logout/deletion cannot race a pending write.
    const data=path==='/save'?await req.arrayBuffer():null;
    const key=req.headers.get('x-session'),id=req.headers.get('x-match')||'';
    const who=this.one('SELECT s.owner FROM sessions s JOIN members m ON m.owner=s.owner WHERE key=? AND until>? AND m.terms=?',key,Date.now(),TERMS)?.owner;
    if(!who)return reply(401);
    const n=this.one('SELECT n FROM usage WHERE day=?',day)?.n||0;
    const enough=n<DAILY && this.sql.databaseSize<400*1024*1024;
    if(path==='/check')return reply(200,{available:enough});
    if(path==='/list'){
      const rows=this.sql.exec('SELECT info,created FROM reports WHERE owner=? AND created>? ORDER BY created DESC',who,now-TTL).toArray();
      return reply(200,{rows,available:enough});
    }
    if(path==='/logout'){this.sql.exec('DELETE FROM sessions WHERE key=?',key);return reply(200)}
    if(path==='/delete'){
      this.store.transactionSync(()=>{
        for(const table of ['sessions','reports','members'])this.sql.exec('DELETE FROM '+table+' WHERE owner=?',who);
      });
      return reply(200);
    }
    if(!/^[0-9a-f]{32}$/.test(id))return reply(400);
    if(path==='/load'){
      const row=this.one('SELECT data FROM reports WHERE owner=? AND id=? AND created>?',who,id,now-TTL);
      return row?new Response(row.data,{headers:{'cache-control':'no-store','content-type':'application/octet-stream'}}):reply(404);
    }
    if(path!=='/save'||!data.byteLength||data.byteLength>MAX)return reply(400);
    const info=req.headers.get('x-info')||'';
    if(!/^[A-Za-z0-9+/=]{1,4096}$/.test(info))return reply(400);
    return this.store.transactionSync(()=>{
      const prior=this.one('SELECT created FROM reports WHERE owner=? AND id=?',who,id);
      if(!prior&&!enough)return reply(507);
      if(prior&&prior.created<=now-TTL)return reply(410);
      if(!prior)this.sql.exec('INSERT INTO usage VALUES(?,1) ON CONFLICT(day) DO UPDATE SET n=n+1',day);
      this.sql.exec('INSERT OR REPLACE INTO reports VALUES(?,?,?,?,?)',who,id,prior?.created??now,info,data);
      return reply(200,{available:enough&&(!!prior||n+1<DAILY),created:prior?.created??now});
    });
  }
}
