// The patch and queue are deliberately fixed. Never mix dictionary revisions.
const path='/v1/study/19.2';
const day=86400000;
const status=n=>new Response(null,{status:n});
export function validStudy(data) {
  if(!Array.isArray(data)||data.length!==2||![1090,1100].includes(data[0]))return false;
  const rows=data[1];
  if(!Array.isArray(rows)||!rows.length||rows.length>80)return false;
  const totals=[0,0,0],keys=new Set(),units=new Map();
  for(const row of rows){
    if(!Array.isArray(row)||row.length!==7||!row.every(n=>Number.isSafeInteger(n)&&n>=0))return false;
    const [kind,a,b,c,n,top,win]=row,key=row.slice(0,4).join('.');
    if(keys.has(key)||a>=94||n<1||n>8||top>Math.min(4,n)||n-top>4||win>Math.min(top,1))return false;
    keys.add(key);
    if(kind===0){
      if(!(a<b&&b<c&&c<94))return false;
      for(let i=0;i<3;i++)totals[i]+=row[4+i];
      for(const u of [a,b,c]){
        const v=units.get(u)||[0,0,0,0];
        for(let i=0;i<3;i++)v[i]+=row[4+i];
        units.set(u,v);
      }
    }else if(kind!==1||c!==0||b>=183)return false;
  }
  for(const [kind,u,,,n,t,w] of rows)if(kind){
    const v=units.get(u);
    if(!v||n>v[0]||t>v[1]||w>v[2]||n-t>v[0]-v[1]||(v[3]+=n)>3*v[0])return false;
  }
  return totals.join()==='8,4,1';
}

export async function route(request,env){
  const url=new URL(request.url);
  if(url.search||![path,path+'/1090',path+'/1100'].includes(url.pathname))return status(404);
  if(!(await env.LIMIT.limit({key:request.headers.get('CF-Connecting-IP')||'unknown'})).success)return status(429);
  const stub=q=>env.TOTALS.get(env.TOTALS.idFromName('study-19.2-'+q));
  if(request.method==='GET'&&url.pathname!==path)
    return stub(url.pathname.split('/').pop()).fetch('https://internal/study');
  if(request.method!=='POST'||url.pathname!==path)return status(405);
  const n=Number(request.headers.get('Content-Length'));
  if(request.headers.get('X-HexNote-Consent')!=='study-1')return status(403);
  if(!(n>0&&n<=4096)||request.headers.get('Content-Type')!=='application/json')return status(400);
  const data=await request.json().catch(()=>null);
  if(!validStudy(data))return status(400);
  return stub(data[0]).fetch('https://internal/study',{method:'POST',body:JSON.stringify(data)});
}

export async function study(storage,request) {
  const sql=storage.sql;
  sql.exec('CREATE TABLE IF NOT EXISTS tally(k TEXT PRIMARY KEY,n INTEGER,t INTEGER,w INTEGER)');
  sql.exec('CREATE TABLE IF NOT EXISTS seen(digest TEXT PRIMARY KEY,day INTEGER)');
  if(request.method==='GET'){
    return Response.json(await storage.get('published')||{minimum:10,status:'collecting'},
      {headers:{'Cache-Control':'no-store'}});
  }
  const data=await request.json();
  if(!validStudy(data))return status(400);
  const [queue,rows]=data;
  const canonical=JSON.stringify(rows.sort((a,b)=>a.join().localeCompare(b.join())));
  const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(canonical));
  const digest=Array.from(new Uint8Array(hash),v=>v.toString(16).padStart(2,'0')).join('');
  if(!await storage.getAlarm()){
    await storage.put('studyOnly',true);
    await storage.setAlarm(Date.now()+90*day);
  }
  const today=Math.floor(Date.now()/day);
  const result=storage.transactionSync(()=>{
    if(sql.exec('SELECT 1 FROM seen WHERE digest=?',digest).toArray().length)return 0;
    if(sql.exec('SELECT count(*) AS n FROM seen WHERE day=?',today).one().n>=80)return -1;
    sql.exec('INSERT INTO seen VALUES (?,?)',digest,today);
    for(const r of rows)sql.exec('INSERT INTO tally VALUES (?,?,?,?) ON CONFLICT(k) DO UPDATE SET n=n+excluded.n,t=t+excluded.t,w=w+excluded.w',
      r.slice(0,4).join('.'),...r.slice(4));
    return sql.exec('SELECT count(*) AS n FROM seen').one().n;
  });
  if(result<0)return status(429);
  if(result&&result%10===0){
    const top=kind=>sql.exec('SELECT k,n,t,w FROM tally WHERE k LIKE ? AND n>=10 ORDER BY n DESC,k LIMIT 100',kind+'.%').toArray();
    await storage.put('published',{queue,patch:'19.2',lobbies:result,cores:top(0),items:top(1)});
  }
  return status(204);
}
