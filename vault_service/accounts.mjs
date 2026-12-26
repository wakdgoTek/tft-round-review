// Private, opt-in summaries. No SELECT of report bodies or private report metadata.
import {validBeta} from '../insights_service/beta.mjs';

export const SCOPE='account-v1', NOTICE2='review-options-v2';
const WEEK=7*86400000;
const code=()=>crypto.randomUUID().replaceAll('-','').slice(0,12).toUpperCase();

export function init(sql){
  sql.exec('CREATE TABLE IF NOT EXISTS ops_pref(owner TEXT PRIMARY KEY,code TEXT UNIQUE,agreed INTEGER);'+
    'CREATE TABLE IF NOT EXISTS ops_games(owner TEXT,id TEXT,created INTEGER,report TEXT,PRIMARY KEY(owner,id));'+
    'CREATE TABLE IF NOT EXISTS ops_events(owner TEXT,day INTEGER,kind INTEGER,n INTEGER,last INTEGER,PRIMARY KEY(owner,day,kind));'+
    'CREATE INDEX IF NOT EXISTS ops_expiry ON ops_games(created);'+
    'CREATE INDEX IF NOT EXISTS ops_event_expiry ON ops_events(last)');
}
export function clean(sql,now){
  sql.exec('DELETE FROM ops_games WHERE created<=?',now-WEEK);
  sql.exec('DELETE FROM ops_events WHERE last<=?',now-WEEK);
  sql.exec('DELETE FROM ops_pref WHERE owner NOT IN (SELECT owner FROM members)');
}
export function seen(sql,owner){
  sql.exec('INSERT OR IGNORE INTO ops_pref VALUES(?,NULL,0)',owner);
}
export function change(v,owner,enable){
  if(!enable){
    v.sql.exec('DELETE FROM ops_games WHERE owner=?',owner);
    v.sql.exec('DELETE FROM ops_events WHERE owner=?',owner);
    v.sql.exec('INSERT OR REPLACE INTO ops_pref VALUES(?,NULL,0)',owner);
    return '';
  }
  const existing=v.one('SELECT code FROM ops_pref WHERE owner=?',owner)?.code;
  if(existing)return existing;
  const label=code();
  v.sql.exec('INSERT INTO ops_pref VALUES(?,?,?) ON CONFLICT(owner) DO UPDATE SET code=excluded.code, agreed=excluded.agreed',
    owner,label,Date.now());
  return label;
}
export function info(v,owner){
  const pref=v.one('SELECT code FROM ops_pref WHERE owner=?',owner);
  return {accountTerms:SCOPE,accountCode:pref?.code||'',accountPrompt:!pref};
}
export function attach(v,owner,id,created,prior,raw){
  if(!raw||raw.length>1024)return false;
  let body;
  try{body=JSON.parse(atob(raw))}catch{return false}
  if(!Array.isArray(body)||body.length!==4)return false;
  const [label,patch,complete,counters]=body;
  if(typeof patch!=='string'||!/^(?:\d{1,3}\.\d{1,3}[a-z]?|na)$/.test(patch)||
    typeof complete!=='boolean'||!Array.isArray(counters)||counters.length!==3||!validBeta(counters))return false;
  const pref=v.one('SELECT code,agreed FROM ops_pref WHERE owner=?',owner);
  if(!pref?.code||pref.code!==label||created<pref.agreed)return false;
  // A private save can never become a shared report on reanalysis.
  if(prior&&!v.one('SELECT 1 FROM ops_games WHERE owner=? AND id=?',owner,id))return false;
  v.sql.exec('INSERT OR REPLACE INTO ops_games VALUES(?,?,?,?)',owner,id,created,JSON.stringify([patch,complete,...counters]));
  return true;
}
export function event(v,owner,p,now){
  if(!Array.isArray(p)||p.length!==2||!Number.isInteger(p[1])||p[1]<0||p[1]>5||
    !p[0]||p[0]!==info(v,owner).accountCode)return 403;
  const day=Math.floor(now/86400000);
  if(v.sql.databaseSize>=400*1024*1024||v.one('SELECT SUM(n) n FROM ops_events WHERE day=?',day)?.n>=200||
    v.one('SELECT SUM(n) n FROM ops_events WHERE day=? AND owner=?',day,owner)?.n>=20)return 429;
  v.sql.exec('INSERT INTO ops_events VALUES(?,?,?,1,?) ON CONFLICT(owner,day,kind) DO UPDATE SET n=n+1,last=excluded.last',owner,day,p[1],now);
  return 200;
}
export function overview(sql,now){
  const accounts=sql.exec('SELECT code FROM ops_pref WHERE code IS NOT NULL ORDER BY code').toArray().map(r=>r.code);
  const games=sql.exec('SELECT p.code,g.created,g.report,s.n samples,s.tested,s.agree FROM ops_games g '+
    'JOIN ops_pref p ON p.owner=g.owner AND p.code IS NOT NULL '+
    'LEFT JOIN study s ON s.owner=g.owner AND s.id=g.id AND s.created>? '+
    'WHERE g.created>? ORDER BY g.created DESC',now-WEEK,now-WEEK).toArray()
    .map(({report,...row})=>({...row,metrics:JSON.parse(report)}));
  const events=sql.exec('SELECT p.code,e.kind,e.n,e.last FROM ops_events e JOIN ops_pref p ON p.owner=e.owner '+
    'WHERE p.code IS NOT NULL AND e.last>? ORDER BY e.last DESC',now-WEEK).toArray();
  return {accounts,games,events};
}
