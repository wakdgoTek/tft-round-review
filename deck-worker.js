'use strict';
importScripts('/hexnote-core.js','/battle-set19.js','/battle-items19.js','/battle.js');
self.onmessage=({data})=>{
  const {cases,units,items,roles,revision}=data;
  const prepare=team=>team.map(u=>{
    if(!units.has(u.id)||!u.stars)throw Error('알 수 없는 기물 또는 성급');
    return {...u,unit:units.get(u.id),role:roles[u.id]?.role,equipment:(u.items||[]).map(id=>items.get(id))};
  }).sort(Battle.boardOrder);
  for(let i=0;i<cases.length;i++) {
    try{
      const s=cases[i];
      const report=Battle.compare(...s.boards.map(prepare),s.spells,{traits:s.traits,choices:s.modifiers,revision});
      const [wins,losses,draws]=report.totals;
      const metric=key=>Math.round(report.average[0].reduce((n,a)=>n+a[key],0)*10)/10;
      postMessage({i,wins,losses,draws,margin:report.hp[0]-report.hp[1],time:report.time,
        damage:metric('dealt'),casts:metric('casts'),blocked:metric('blocked'),healed:metric('healed')});
    }catch(e){postMessage({i,error:e.message});}
  }
};
