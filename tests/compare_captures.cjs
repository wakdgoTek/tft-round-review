// Offline diagnostic only. No recorded boards or personal identifiers are bundled.
'use strict';
const fs=require('node:fs'),path=require('node:path');
const data=require('../catalog.json'),armory=require('../armory.json');
const Battle=require(path.resolve(process.argv[3]||'battle.js'));
const units=new Map(data.units.map(u=>[u.id,u])),items=new Map(armory.items.map(i=>[i.id,i]));
const rows=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
function simulate(row,unknown) {
  const sides=row.teams.map(team=>team.map(u=>{
    const unit=units.get(u.id);
    if(!unit||u.items.some(id=>!items.has(id)))throw Error('패치 불일치');
    return {...u,unit,stars:u.stars||unknown,role:armory.profiles[u.id]?.role,equipment:u.items.map(id=>items.get(id))};
  }).sort(Battle.boardOrder));
  const choices=Object.fromEntries(row.augments.filter(id=>Object.hasOwn(Battle.augments,id)).slice(0,3)
    .map((id,i)=>[Battle.augmentKeys[i],id]));
  const result=Battle.compare(...sides,true,{traits:true,choices:[choices,{}],revision:data.dataRevision});
  if(!result.valid)throw Error('패치 규칙이 없습니다.');
  return (result.totals[0]+result.totals[2]/2)/result.trials;
}
function stats(subset){
  return {n:subset.length,correct:subset.filter(x=>x.p!==.5&&Number(x.p>.5)===x.won).length,
    tied:subset.filter(x=>x.p===.5).length,won:subset.filter(x=>x.won).length,
    brier:Number((subset.reduce((sum,r)=>sum+(r.p-r.won)**2,0)/subset.length).toFixed(4))};
}
for(const rank of [1,2]){
  const result=rows.map(r=>({game:r.game,stage:r.stage,won:r.won,p:simulate(r,rank)}));
  console.log('rank fallback',rank,stats(result));
  for(const g of new Set(rows.map(x=>x.game)))console.log(g,stats(result.filter(x=>x.game===g)));
  if(process.argv[4])fs.writeFileSync(process.argv[4]+rank+'.json',JSON.stringify(result));
}
