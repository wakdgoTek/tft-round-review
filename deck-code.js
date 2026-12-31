'use strict';
const DeckCode = (() => {
  const core = typeof module === 'undefined' ? HexNoteCore : require('./hexnote-core.js');
  const planner = typeof module === 'undefined' ? Planner19 : require('./planner19.js');
  const keys = new Set(('takedowns rockStage idol gifts edmLoss instruments side bling losses freestyle recordKills hype score spotlight '+
    'beach1 beach2 clone1 clone2 indie band favorite1 favorite2 mixMode mixStage mixHp mixAd mixAp mixGold fragments '+
    'missiles blinkRange dashRange augment1 augment2 augment3').split(' '));
  function check(ok, reason='잘못된 덱 형식입니다. 원본 코드를 확인하세요.') {
    if (!ok) throw Error(reason);
  }
  const bounded=(x,min,max)=>Number.isInteger(x)&&x>=min&&x<=max;
  function validate(s,ctx,sharing=false) {
    const pair=x=>Array.isArray(x)&&x.length===2;
    check(pair(s?.boards)&&pair(s.modifiers)&&typeof s.traits==='boolean'&&typeof s.spells==='boolean');
    const boards=s.boards.map((team,side)=>{
      check(Array.isArray(team)&&team.length<=core.capacity);
      const seen=new Set();
      return team.map(u=>{
        check(u&&core.cell(u.row,u.column)&&(u.stars===0||core.validStars(u.stars)));
        const pos=core.cell(u.row,u.column);
        check(!seen.has(pos),'한 칸에 두 기물이 있습니다.');
        seen.add(pos);
        const out={row:u.row,column:u.column,stars:u.stars,items:[]};
        if(!u.stars&&[2,3].includes(u.badgeStars))out.badgeStars=u.badgeStars;
        if (u.id) {
          check(ctx.units.has(u.id),'현재 시즌에 없는 기물입니다.');
          out.id=u.id;
        } else {
          check(!sharing,'미확인 기물을 먼저 지정해 주세요.');
          out.unresolved=String(u.unresolved||'미확인').slice(0,100);
        }
        if(sharing)check(u.stars>0,'공유 전에 성급을 지정하세요.');
        if(u.contract===true)out.contract=true;
        if(u.slotUnverified===true){
          // HN1 has no unknown-slot field. Don't silently export it as empty.
          check(!sharing,'공유 전에 '+(side?'상대 덱':'내 덱')+' '+u.row+'열 '+u.column+'칸의 남은 장비 칸을 확인하세요.');
          out.slotUnverified=true;
        }
        check(u.items===undefined||Array.isArray(u.items)&&u.items.length<=core.slots);
        for(const id of u.items||[]) {
          check(ctx.items.get(id)?.equipable && !ctx.conflicts(out.items,id),'사용할 수 없는 아이템 조합입니다.');
          out.items.push(id);
        }
        return out;
      });
    });
    const modifiers=s.modifiers.map(side=>{
      check(side&&typeof side==='object'&&!Array.isArray(side));
      const seen=new Set(), result={};
      for(const [key,val] of Object.entries(side)) {
        check(keys.has(key)&&(typeof val==='string'&&val.length<=140||bounded(val,0,9999999)));
        if(key.startsWith('augment')) {
          check(Object.hasOwn(ctx.augments,val)&&!seen.has(val),'지원되지 않거나 중복된 증강입니다.');
          seen.add(val);
        }
        result[key]=val;
      }
      return result;
    });
    const t=s.selected;
    const selected=t&&bounded(t.team,0,1)&&bounded(t.row,1,4)&&bounded(t.column,1,7)
      ? {team:t.team,row:t.row,column:t.column} : {team:0,row:1,column:1};
    return {boards,modifiers,selected,spells:s.spells,traits:s.traits,...(s.partial===true?{partial:true}:{})};
  }
  function encode(data,ctx) {
    const s=validate(data.current,ctx,true);
    check(data.season===ctx.season,'현재 시즌의 덱만 공유할 수 있습니다.');
    return core.encodeDeck(data.season,data.patch,s);
  }
  function decode(code,ctx) {
    check(/^HN1\.[\w-]{1,60000}$/.test(code));
    let raw;
    try {
      const bytes=atob(code.slice(4).replaceAll('-','+').replaceAll('_','/'));
      raw=JSON.parse(new TextDecoder('utf8',{fatal:true}).decode(Uint8Array.from(bytes,c=>c.charCodeAt(0))));
    } catch {check(false);}
    check(Array.isArray(raw)&&raw.length===6);
    const [season,patch,teams,modifiers,spells,traits]=raw;
    check(season===ctx.season,'다른 시즌의 덱은 현재 보드에 적용할 수 없습니다.');
    check(typeof patch==='string'&&patch.length<=32&&Array.isArray(teams)&&teams.length===2);
    const boards=teams.map(t=>{
      check(Array.isArray(t)&&t.length<=core.capacity);
      return t.map(row=>{
        check(Array.isArray(row)&&row.length===6);
        const [id,r,column,stars,items,contract]=row;
        return {id,row:r,column,stars,items,contract};
      });
    });
    check(boards.some(t=>t.length));
    return {season,patch,current:validate({boards,modifiers,spells,traits},ctx,true)};
  }
  function plannerCode(units,season) {
    check(season===19 && units.length && units.every(u=>Object.hasOwn(planner,u.id)),'세트 19의 확인된 내 기물이 필요합니다.');
    const ids=[...new Set(units.map(u=>planner[u.id]))];
    check(ids.length<=10,'팀 플래너는 서로 다른 기물 10종까지 지원합니다.');
    return '02'+ids.map(n=>n.toString(16).padStart(3,'0')).join('').padEnd(30,'0')+'TFTSet19';
  }
  function fromPlanner(code,ctx) {
    check(ctx.season===19&&/^02[0-9a-f]{30}TFTSet19$/i.test(code),'세트 19 팀 플래너 또는 HN1 코드를 입력하세요.');
    const units=[],taken=new Set();
    for(const hex of code.slice(2,32).match(/.../g)) {
      const n=parseInt(hex,16);
      if(!n)continue;
      const id=Object.keys(planner).find(key=>planner[key]===n);
      check(ctx.units.has(id)&&!taken.has(id),'알 수 없거나 중복된 기물 코드입니다.');
      taken.add(id);
      const back=ctx.units.get(id).stats.range>2;
      const index=units.filter(u=>back?u.row>=3:u.row<=2).length;
      units.push({id,stars:1,items:[],row:back?4-Math.floor(index/7):1+Math.floor(index/7),column:[4,3,5,2,6,1,7][index%7]});
    }
    check(units.length);
    return units;
  }
  return {validate,encode,decode,plannerCode,fromPlanner};
})();
if(typeof module!=='undefined')module.exports=DeckCode;
