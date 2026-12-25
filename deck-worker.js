'use strict';
importScripts('/hexnote-core.js','/battle-set19.js','/battle-items19.js','/battle.js','/battle-study.js','/battle-coach.js');
self.onmessage=({data})=>{
  if(!data.coach)return BattleStudy.run(data,row=>postMessage(row));
  try{postMessage({advice:BattleCoach.run(data.cases[0],data,p=>postMessage({progress:p}))})}
  catch(e){postMessage({error:e.message})}
};
