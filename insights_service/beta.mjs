// Only bounded counters are accepted. Never persist a request or network identifiers.
const DAY=86400000, KEEP=14, LIMIT=500;
const reply=status=>new Response(null,{status,headers:{'Cache-Control':'no-store'}});
const numbers=(a,length)=>Array.isArray(a)&&a.length===length&&a.every(x=>Number.isSafeInteger(x)&&x>=0);
export function validBeta(body){
  if(!Array.isArray(body)||typeof body[0]!=='string'||!/^\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(body[0]))return false;
  if(body.length===2)return Number.isInteger(body[1])&&body[1]>=1&&body[1]<=6;
  if(body.length!==3||!numbers(body[1],9)||!Array.isArray(body[2])||body[2].length!==3)return false;
  const [groups,reviews,errors,gaps,unknown,held,...flags]=body[1];
  if(!groups||groups>48||reviews+errors>groups||gaps>groups||unknown>groups||held>reviews||flags.some(n=>n>1))return false;
  let total=0;
  for(const row of body[2]){
    if(!numbers(row,9))return false;
    total+=row[0];
    for(const offset of [1,5]){
      const [bars,names,items,linked]=row.slice(offset,offset+4);
      if(bars>16*row[0]||names>bars||items>16*row[0]||linked>items)return false;
    }
  }
  return total<=groups-unknown&&total<=groups-held;
}

export async function betaRoute(req,env){
  const url=new URL(req.url);
  const read=req.method==='GET'&&url.pathname==='/v1/beta/summary';
  if(url.search||(!read && (req.method!=='POST'||url.pathname!=='/v1/beta')))return reply(404);
  if(!env.BETA_ADMIN || !/^[a-f0-9]{64}$/.test(env.BETA_ADMIN))return reply(503);
  const key=(read?'dashboard:':'beta:')+(req.headers.get('CF-Connecting-IP')||'unknown');
  if(!(await env.LIMIT.limit({key})).success)return reply(429);
  const service=()=>env.TOTALS.get(env.TOTALS.idFromName('private-beta-v1'));
  if(read){
    const supplied=req.headers.get('Authorization')||'';
    const bytes=new TextEncoder();
    if(!/^Bearer [a-f0-9]{64}$/.test(supplied)||
        !crypto.subtle.timingSafeEqual(bytes.encode(supplied),bytes.encode('Bearer '+env.BETA_ADMIN)))return reply(403);
    return service().fetch('https://internal/beta');
  }
  if(req.headers.get('X-HexNote-Consent')!=='beta-1'||req.headers.has('Origin'))return reply(403);
  const size=Number(req.headers.get('Content-Length'));
  if(!Number.isInteger(size)||size<=0||size>512||req.headers.has('Content-Encoding')||
    req.headers.get('Content-Type')!=='application/json')return reply(400);
  const raw=await req.text().catch(()=>'');
  if(raw.length!==size)return reply(400);
  let data;
  try{data=JSON.parse(raw);}catch{return reply(400);}
  if(!validBeta(data))return reply(400);
  return service().fetch('https://internal/beta',{method:'POST',body:JSON.stringify(data)});
}

function empty(){
  return {matches:0,events:Array(6).fill(0),reviews:Array(9).fill(0),
          phases:Array.from({length:3},()=>Array(9).fill(0))};
}
function add(a,b){ b.forEach((n,i)=>a[i]+=n); }
export function accumulate(day,data){
  if(day.n>=LIMIT)return false;
  const v=data[0];
  // A fabricated build number cannot create unlimited buckets.
  const key=Object.hasOwn(day.versions,v)||Object.keys(day.versions).length<8?v:'other';
  const entry=day.versions[key]??=empty();
  day.n++;
  if(data.length===2)entry.events[data[1]-1]++;
  else{
    entry.matches++;
    add(entry.reviews,data[1]);
    data[2].forEach((row,i)=>add(entry.phases[i],row));
  }
  return true;
}

const today=()=>Math.floor(Date.now()/DAY);
export async function cleanBeta(storage){
  const sql=storage.sql;
  sql.exec('DELETE FROM beta_days WHERE day<=?',today()-KEEP);
  const next=sql.exec('SELECT MIN(day) AS day FROM beta_days').one().day;
  if(next!=null)await storage.setAlarm((next+KEEP)*DAY);
}

export async function betaObject(storage,req){
  const sql=storage.sql;
  sql.exec('CREATE TABLE IF NOT EXISTS beta_days(day INTEGER PRIMARY KEY,summary TEXT NOT NULL)');
  if(req.method==='GET'){
    const rows=sql.exec('SELECT day,summary FROM beta_days WHERE day>? ORDER BY day DESC',today()-KEEP).toArray();
    return Response.json({today:today(),limit:LIMIT,days:rows.map(r=>({day:r.day,...JSON.parse(r.summary)}))},
      {headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
  }
  const data=await req.json();
  if(!validBeta(data))return reply(400);
  if(await storage.getAlarm()==null){
    await storage.put('betaOnly',true);
    await storage.setAlarm((today()+KEEP)*DAY);
  }
  const accepted=storage.transactionSync(()=>{
    const now=today();
    const row=sql.exec('SELECT summary FROM beta_days WHERE day=?',now).toArray()[0];
    const day=row?JSON.parse(row.summary):{n:0,versions:{}};
    if(!accumulate(day,data))return false;
    sql.exec('INSERT OR REPLACE INTO beta_days VALUES (?,?)',now,JSON.stringify(day));
    return true;
  });
  return reply(accepted?204:429);
}
