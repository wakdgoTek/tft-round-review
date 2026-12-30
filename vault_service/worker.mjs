import {createRemoteJWKSet,jwtVerify} from 'jose';

import * as ops from './accounts.mjs';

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

// Models are rebuilt from live, consenting samples. No persistent weights or public sample API.
const NOTICE='review-options-v1', STUDY='pose-v1', BETA='beta-1', STUDY_MAX=24*1024;
function parseStudy(packet){
  if(packet?.terms!==STUDY || !Number.isSafeInteger(packet.season) || packet.season<1 || packet.season>999 ||
     typeof packet.version!=='string' || !/^\d{1,4}\.\d{1,4}\.\d{1,4}$/.test(packet.version) ||
     !Array.isArray(packet.rows) || !packet.rows.length || packet.rows.length>12)return;
  const seen=new Set(), rows=[];
  for(const r of packet.rows){
    if(!Array.isArray(r)||r.length!==4)return;
    const [side,uid,mid,code]=r;
    if(![0,1].includes(side)||![0,1].includes(mid)||typeof uid!=='string'||!/^[a-zA-Z0-9_]{2,64}$/.test(uid)
        ||seen.has(side+uid)||typeof code!=='string'||code.length!==(side?1716:960)||!/^[A-Za-z0-9+/]+$/.test(code))return;
    const raw=atob(code);
    let norm=0;
    for(let i=0;i<raw.length;i++){const x=raw.charCodeAt(i);norm+=(x>127?x-256:x)**2}
    if(norm<400**2||norm>540**2)return;
    seen.add(side+uid);
    rows.push([side,uid,mid,code]);
  }
  return rows;
}

// Score before insertion, against earlier matches from OTHER accounts only.
// These are weak labels, never ground truth or an automatic release gate.
function compare(rows, prior){
  const banks=[new Map(),new Map()];
  for(const game of prior)for(const [side,uid,,code] of JSON.parse(game.payload)){
    const value=atob(code), bank=banks[side];
    if(!bank.has(uid))bank.set(uid,new Float32Array(value.length));
    const sum=bank.get(uid);
    for(let i=0;i<sum.length;i++){const x=value.charCodeAt(i);sum[i]+=x>127?x-256:x}
  }
  let tested=0,agree=0;
  for(const [side,uid,,code] of rows){
    const bank=banks[side];
    if(bank.size<2||!bank.has(uid))continue;
    const value=atob(code);
    let best=-Infinity,top=null;
    for(const [key,v] of bank){
      let norm=0,dot=0;
      for(let i=0;i<v.length;i++){const x=value.charCodeAt(i);dot+=v[i]*(x>127?x-256:x);norm+=v[i]*v[i]}
      const score=dot/Math.sqrt(norm||1);
      if(score===best)top=null;
      if(score>best){top=key;best=score}
    }
    tested++;
    if(top===uid)agree++;
  }
  return {tested,agree};
}

export default {async fetch(req,env){
  const {pathname,search}=new URL(req.url);
  if(pathname==='/health'&&req.method==='GET')return reply(200,{ready:configured(env),terms:TERMS});
  if(['/accounts','/capacity'].includes(pathname)&&req.method==='GET'&&!search){
    const verifier=pathname==='/accounts'?env.ACCOUNTS_SHA256:env.CAPACITY_SHA256;
    const auth=req.headers.get('authorization')||'';
    if(req.headers.has('origin')||!valid(verifier)||!/^Bearer [a-f0-9]{64}$/.test(auth)
      ||await digest(auth.slice(7))!==verifier)return reply(403);
    if(!(await env.LIMIT.limit({key:'capacity'})).success)return reply(429);
    return env.VAULT.get(env.VAULT.idFromName('hexnote-private-v1')).fetch('https://internal'+pathname);
  }
  if(req.method!=='POST'||search||!['/challenge','/login','/list','/save','/load','/logout','/delete','/check','/study','/incident','/participation'].includes(pathname))return reply(404);
  if(!configured(env))return reply(503);
  if(req.headers.has('Origin')||req.headers.get('x-hexnote-terms')!==TERMS)return reply(403);
  if(!(await env.LIMIT.limit({key:req.headers.get('cf-connecting-ip')||'unknown'})).success)return reply(429);
  const size=Number(req.headers.get('content-length'));
  if(!Number.isSafeInteger(size)||size<1||size>(pathname==='/save'?MAX:pathname==='/study'?STUDY_MAX:8192))return reply(413);
  const bound=env.VAULT.get(env.VAULT.idFromName('hexnote-private-v1'));
  try{
    if(pathname==='/login'){
      const {credential,nonce,notice}=await req.json();
      const who=await verifyGoogle(credential,env.GOOGLE_CLIENT_ID,nonce);
      return bound.fetch('https://internal/login',{method:'POST',body:JSON.stringify({who,nonce,notice:[NOTICE,ops.NOTICE2].includes(notice)?notice:undefined})});
    }
    if(pathname==='/challenge')return bound.fetch('https://internal/challenge');
    const raw=req.headers.get('authorization')||'';
    if(!/^Bearer [0-9a-f]{64}$/.test(raw))return reply(401);
    const headers={'x-session':await digest(raw.slice(7)),'x-match':req.headers.get('x-match')||'',
      'x-info':req.headers.get('x-info')||''};
    if(pathname==='/save')headers['x-account-stats']=req.headers.get('x-account-stats')||'';
    if(headers['x-info'].length>4096)return reply(400);
    return bound.fetch('https://internal'+pathname,{method:'POST',headers,body:req.body});
  }catch{return reply(pathname==='/login'?401:503)}
}};

export class Vault{
  constructor(ctx,env){
    this.store=ctx.storage;
    this.client=env.GOOGLE_CLIENT_ID;
    this.sql=this.store.sql;
    ops.init(this.sql);
    this.sql.exec('CREATE TABLE IF NOT EXISTS challenge(nonce TEXT PRIMARY KEY,until INTEGER);'+
      'CREATE TABLE IF NOT EXISTS members(owner TEXT PRIMARY KEY,terms TEXT,agreed INTEGER);'+
      'CREATE TABLE IF NOT EXISTS recovery_bindings(owner TEXT PRIMARY KEY,binding TEXT);'+
      'CREATE TABLE IF NOT EXISTS sessions(key TEXT PRIMARY KEY,owner TEXT,until INTEGER);'+
      'CREATE TABLE IF NOT EXISTS reports(owner TEXT,id TEXT,created INTEGER,info TEXT,data BLOB,PRIMARY KEY(owner,id));'+
      'CREATE INDEX IF NOT EXISTS expiry ON reports(created);'+
      'CREATE INDEX IF NOT EXISTS valid_until ON sessions(until);'+
      'CREATE INDEX IF NOT EXISTS nonce_until ON challenge(until);'+
      'CREATE TABLE IF NOT EXISTS seen_notice(owner TEXT PRIMARY KEY,version TEXT);'+
      'CREATE TABLE IF NOT EXISTS diagnostics_consent(owner TEXT PRIMARY KEY,terms TEXT,agreed INTEGER);'+
      'CREATE TABLE IF NOT EXISTS participation(owner TEXT PRIMARY KEY,terms TEXT,agreed INTEGER);'+
      'CREATE TABLE IF NOT EXISTS study(owner TEXT,id TEXT,created INTEGER,model TEXT,payload TEXT,n INTEGER,tested INTEGER,agree INTEGER,PRIMARY KEY(owner,id));'+
      'CREATE INDEX IF NOT EXISTS by_model ON study(model,created);'+
      'CREATE TABLE IF NOT EXISTS usage(day INTEGER PRIMARY KEY,n INTEGER)');
  }
  one(sql,...args){return this.sql.exec(sql,...args).toArray()[0]}
  clean(now){
    this.sql.exec('DELETE FROM reports WHERE created<=?',now-TTL);
    this.sql.exec('DELETE FROM study WHERE created<=?',now-TTL);
    this.sql.exec('DELETE FROM challenge WHERE until<=?',now);
    this.sql.exec('DELETE FROM sessions WHERE until<=?',now);
    this.sql.exec('DELETE FROM usage WHERE day<?',Math.floor(now/DAY));
    this.sql.exec('DELETE FROM members WHERE agreed<=? AND owner NOT IN (SELECT owner FROM sessions) AND owner NOT IN (SELECT owner FROM reports)',now-30*DAY);
    this.sql.exec('DELETE FROM participation WHERE owner NOT IN (SELECT owner FROM members)');
    this.sql.exec('DELETE FROM diagnostics_consent WHERE owner NOT IN (SELECT owner FROM members)');
    this.sql.exec('DELETE FROM recovery_bindings WHERE owner NOT IN (SELECT owner FROM members)');
    ops.clean(this.sql,now);
    this.sql.exec('DELETE FROM seen_notice WHERE owner NOT IN (SELECT owner FROM members)');
  }
  async alarm(){
    this.clean(Date.now());
    if(this.one('SELECT 1 FROM members LIMIT 1')||this.one('SELECT 1 FROM challenge LIMIT 1'))
      await this.store.setAlarm(Date.now()+3600000);
  }
  async fetch(req){
    const path=new URL(req.url).pathname,now=Date.now(),day=Math.floor(now/DAY);
    if(path==='/accounts')return reply(200,ops.overview(this.sql,now));
    if(path==='/capacity'){
      // Operational counters only. Never read account identifiers, payloads or report metadata.
      return reply(200,{day,used:this.one('SELECT n FROM usage WHERE day=?',day)?.n||0,
        limit:DAILY,...this.one('SELECT COALESCE(SUM(n),0) samples,COALESCE(SUM(tested),0) tested,COALESCE(SUM(agree),0) agree FROM study WHERE created>?',now-TTL),
        bytes:this.one('SELECT COALESCE(SUM(length(data)),0) n FROM reports WHERE created>?',now-TTL).n,
        retained:this.one('SELECT COUNT(*) n FROM reports WHERE created>?',now-TTL).n});
    }
    if(path==='/challenge'){
      if(await this.store.getAlarm()===null)await this.store.setAlarm(now+3600000);
      this.sql.exec('DELETE FROM challenge WHERE until<=?',now);
      if(this.one('SELECT COUNT(*) n FROM challenge').n>=100)return reply(429);
      const nonce=random();
      this.sql.exec('INSERT INTO challenge VALUES(?,?)',nonce,now+180000);
      return reply(200,{nonce,client:this.client});
    }
    if(path==='/login'){
      const {nonce,who,notice}=await req.json();
      const token=random(),key=await digest(token);
      return this.store.transactionSync(()=>{
        if(!valid(who)||!this.one('SELECT 1 FROM challenge WHERE nonce=? AND until>?',nonce,Date.now()))return reply(401);
        this.sql.exec('DELETE FROM challenge WHERE nonce=?',nonce);
        if(this.one('SELECT COUNT(*) n FROM members').n>=1000&&!this.one('SELECT 1 FROM members WHERE owner=?',who))return reply(429);
        this.sql.exec('INSERT OR REPLACE INTO members VALUES(?,?,?)',who,TERMS,now);
        this.sql.exec('DELETE FROM sessions WHERE owner=?',who);
        this.sql.exec('INSERT INTO sessions VALUES(?,?,?)',key,who,now+30*DAY);
        // An interactive sign-in already displayed the same optional choices.
        if(notice===ops.NOTICE2)ops.seen(this.sql,who);
        if(notice===NOTICE||notice===ops.NOTICE2)this.sql.exec('INSERT OR REPLACE INTO seen_notice VALUES(?,?)',who,NOTICE);
        return reply(200,{token});
      });
    }
    // Read the upload before authorization so logout/deletion cannot race a pending write.
    const data=['/save','/participation','/study','/incident'].includes(path)?await req.arrayBuffer():null;
    const key=req.headers.get('x-session'),id=req.headers.get('x-match')||'';
    const who=this.one('SELECT s.owner FROM sessions s JOIN members m ON m.owner=s.owner WHERE key=? AND until>? AND m.terms=?',key,Date.now(),TERMS)?.owner;
    if(!who)return reply(401);
    const n=this.one('SELECT n FROM usage WHERE day=?',day)?.n||0;
    const enough=n<DAILY && this.sql.databaseSize<400*1024*1024;
    const consent=this.one('SELECT agreed FROM participation WHERE owner=? AND terms=?',who,STUDY);
    if(path==='/participation'||path==='/study'||path==='/incident'){
      if(!data.byteLength||data.byteLength>STUDY_MAX)return reply(413);
      let packet;
      try{packet=JSON.parse(new TextDecoder().decode(data))}catch{return reply(400)}
      if(path==='/incident')return reply(ops.event(this,who,packet,now));
      if(path==='/participation'){
        // Seeing or closing the dialog grants no permission.
        if(packet?.seen!==undefined){
          if(![NOTICE,ops.NOTICE2].includes(packet.seen)||Object.keys(packet).length!==1)return reply(400);
          if(packet.seen===ops.NOTICE2)ops.seen(this.sql,who);
          this.sql.exec('INSERT OR REPLACE INTO seen_notice VALUES(?,?)',who,NOTICE);
          return reply(200,{seen:packet.seen});
        }
        // Login grants are additive. An unchecked box must not delete earlier samples.
        // This database stores the preference only. Anonymous counters use a separate service.
        if(Array.isArray(packet?.accept)){
          const terms=packet.accept;
          if(Object.keys(packet).length!==1 || terms.length<1 || terms.length>3 ||
              new Set(terms).size!==terms.length || terms.some(t=>t!==STUDY&&t!==BETA&&t!==ops.SCOPE))return reply(400);
          return this.store.transactionSync(()=>{
            if(terms.includes(STUDY)&&!consent)
              this.sql.exec('INSERT OR REPLACE INTO participation VALUES(?,?,?)',who,STUDY,Date.now());
            if(terms.includes(BETA))
              this.sql.exec('INSERT OR REPLACE INTO diagnostics_consent VALUES(?,?,?)',who,BETA,Date.now());
            return reply(200,{accepted:terms,...(terms.includes(ops.SCOPE)?{accountCode:ops.change(this,who,true)}:{})});
          });
        }
        if(typeof packet?.enable!=='boolean'||Object.keys(packet).length!==2)return reply(400);
        if(packet.terms===ops.SCOPE)return this.store.transactionSync(()=>
          reply(200,{accountCode:ops.change(this,who,packet.enable)}));
        if(packet.terms===BETA){
          if(packet.enable)this.sql.exec('INSERT OR REPLACE INTO diagnostics_consent VALUES(?,?,?)',who,BETA,Date.now());
          else this.sql.exec('DELETE FROM diagnostics_consent WHERE owner=?',who);
          return reply(200,{beta:packet.enable});
        }
        if(packet.terms!==STUDY)return reply(400);
        return this.store.transactionSync(()=>{
          if(packet.enable){
            if(!consent)this.sql.exec('INSERT OR REPLACE INTO participation VALUES(?,?,?)',who,STUDY,Date.now());
          }else{
            this.sql.exec('DELETE FROM participation WHERE owner=?',who);
            this.sql.exec('DELETE FROM study WHERE owner=?',who);
          }
          return reply(200,{study:packet.enable});
        });
      }
      if(!consent||!/^[0-9a-f]{32}$/.test(id))return reply(403);
      const report=this.one('SELECT created FROM reports WHERE owner=? AND id=?',who,id);
      if(!report||report.created<=consent.agreed||report.created<=now-TTL)return reply(403);
      if(this.sql.databaseSize>=400*1024*1024)return reply(507);
      if(this.one('SELECT 1 FROM study WHERE owner=? AND id=?',who,id))return reply(409);
      const rows=parseStudy(packet);
      if(!rows)return reply(400);
      const model=STUDY+'-'+packet.season+'-'+packet.version;
      const prior=this.sql.exec('SELECT payload FROM study WHERE model=? AND owner<>? AND created>? AND created<? ORDER BY created DESC LIMIT 6',
        model,who,now-TTL,report.created).toArray();
      const {tested,agree}=compare(rows,prior);
      this.sql.exec('INSERT INTO study VALUES(?,?,?,?,?,?,?,?)',who,id,report.created,model,JSON.stringify(rows),rows.length,tested,agree);
      return reply(200,{accepted:rows.length});
    }
    if(path==='/check')return reply(200,{available:enough});
    if(path==='/list'){
      const rows=this.sql.exec('SELECT info,created FROM reports WHERE owner=? AND created>? ORDER BY created DESC',who,now-TTL).toArray();
      const beta=!!this.one('SELECT 1 FROM diagnostics_consent WHERE owner=? AND terms=?',who,BETA);
      const seen=this.one('SELECT 1 FROM seen_notice WHERE owner=? AND version=?',who,NOTICE);
      if(!seen && consent && beta)this.sql.exec('INSERT OR REPLACE INTO seen_notice VALUES(?,?)',who,NOTICE);
      // Scope the retry of an unsent review to one membership, even across
      // account deletion. This opaque value cannot authorize any requests.
      let vaultBinding=this.one('SELECT binding FROM recovery_bindings WHERE owner=?',who)?.binding;
      if(!vaultBinding){
        vaultBinding=random();
        this.sql.exec('INSERT INTO recovery_bindings VALUES(?,?)',who,vaultBinding);
      }
      return reply(200,{rows,vaultBinding,available:enough,...ops.info(this,who),study:!!consent,studyTerms:STUDY,beta,betaTerms:BETA,
        pendingNotice:!seen && !(consent && beta)?NOTICE:null});
    }
    if(path==='/logout'){this.sql.exec('DELETE FROM sessions WHERE key=?',key);return reply(200)}
    if(path==='/delete'){
      this.store.transactionSync(()=>{
        for(const table of ['ops_pref','ops_games','ops_events','sessions','reports','study','participation','diagnostics_consent','seen_notice','recovery_bindings','members'])this.sql.exec('DELETE FROM '+table+' WHERE owner=?',who);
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
      const shared=ops.attach(this,who,id,prior?.created??now,prior,req.headers.get('x-account-stats'));
      return reply(200,{available:enough&&(!!prior||n+1<DAILY),created:prior?.created??now,shared});
    });
  }
}
