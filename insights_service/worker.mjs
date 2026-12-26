import {betaRoute,betaObject,cleanBeta} from './beta.mjs';
import {route,study} from './study.mjs';
// One cumulative counter set per recognizer revision. No event log or per-player keys.
export function valid(data) {
  if (!Array.isArray(data)) return false;
  if (data.length===1) return data[0]==='edited';
  if (data.length!==3) return false;
  let total=0;
  for (const group of data) {
    if (!Array.isArray(group) || group.length!==5 ||
        !group.every(n=>Number.isSafeInteger(n) && n>=0)) return false;
    const [rounds,bars,named,racks,linked]=group;
    if (bars>16*rounds || named>bars || racks>16*rounds || linked>racks) return false;
    total+=rounds;
  }
  return total>0 && total<=48;
}

export class Summary {
  constructor(ctx) { this.storage=ctx.storage; }
  async alarm() {
    if(await this.storage.get('betaOnly')===true)return cleanBeta(this.storage);
    if(await this.storage.get('studyOnly')===true)
      await this.storage.deleteAll();
  }
  async fetch(request) {
    if(new URL(request.url).pathname==='/beta')return betaObject(this.storage,request);
    if(new URL(request.url).pathname==='/study')return study(this.storage,request);
    if (request.method==='GET') {
      const snapshot=await this.storage.get('snapshot');
      return Response.json(snapshot || {status:'collecting',minimum:10}, {headers:{'Cache-Control':'no-store'}});
    }
    const data=await request.json();
    if (!valid(data)) return new Response(null,{status:400});
    await this.storage.transaction(async tx=>{
      const state=await tx.get('total') || {matches:0,edited:0,groups:Array.from({length:3},()=>Array(5).fill(0))};
      if (data.length===1) state.edited++;
      else {
        state.matches++;
        data.forEach((group,i)=>group.forEach((count,j)=>state.groups[i][j]+=count));
        // Publish only in batches so polling cannot reveal a single submission.
        if (state.matches%10===0) await tx.put('snapshot',state);
      }
      await tx.put('total',state);
    });
    return new Response(null,{status:204});
  }
}

export default {
  async fetch(request,env) {
    const url=new URL(request.url);
    if(url.pathname.startsWith('/v1/beta'))return betaRoute(request,env);
    if(url.pathname.startsWith('/v1/study/'))return route(request,env);
    if(url.pathname!=='/v1/recognition/10' || url.search || !['GET','POST'].includes(request.method))
      return new Response(null,{status:404});
    if (!(await env.LIMIT.limit({key:request.headers.get('CF-Connecting-IP') || 'unknown'})).success)
      return new Response(null,{status:429});
    const service=env.TOTALS.get(env.TOTALS.idFromName('recognition-10'));
    if(request.method==='GET') return service.fetch('https://internal/totals');
    const size=Number(request.headers.get('Content-Length'));
    if(!(size>0 && size<=256) || request.headers.get('Content-Type')!=='application/json')
      return new Response(null,{status:400});
    const data=await request.json().catch(()=>null);
    if(!valid(data)) return new Response(null,{status:400});
    return service.fetch('https://internal/totals',{method:'POST',body:JSON.stringify(data)});
  }
};
