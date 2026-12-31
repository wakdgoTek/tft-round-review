const test = require('node:test');
const assert = require('node:assert/strict');
const {project,infer} = require('../review-board.js');
const units = new Map(['a','b'].map(id=>[id,{id,label:id}]));
test('vault photos stay with their exact starting marker across name edits and legacy records',()=>{
  const {savedPortrait}=require('../review-board.js');
  const jpeg='/9j/AAAA';
  const src='data:image/jpeg;base64,'+jpeg;
  const points=[{team:1,x:.14,y:.12},{team:1,x:.41,y:.12},{team:0,x:.47,y:.44},{team:1,x:.53,y:.25}];
  const read=(index,sample,changes={})=>savedPortrait([sample],1,{point:points[index],...changes},points);
  const old=[3,1,jpeg], row=[...old,3];
  assert.equal(read(1,old),src);
  assert.equal(read(3,old),null);
  assert.equal(read(3,row,{manualName:true}),src);
  assert.equal(read(1,row),null);
  assert.equal(read(3,row,{later:'opening'}),null);
  assert.equal(read(3,[3,1,'https://example.com',3]),null);
  assert.equal(read(2,[...old,2]),null);
  assert.equal(read(1,[...old,99]),null);
  assert.equal(savedPortrait([row,row],1,{point:points[3]},points),null);
  assert.equal(savedPortrait([row],1,{point:points[3]},[...points,points[3]]),null);
});
test('two unresolved wearers on the same side keep separate original photos',()=>{
  const {savedPortrait}=require('../review-board.js');
  const points=[.45,.53,.61].map(x=>({team:1,x,y:.21}));
  const rows=[[8,1,'/9j/AAAA',0],[8,1,'/9j/BBBB',2]];
  const read=(i,r=rows,p=points)=>savedPortrait(r,1,{point:p[i]},p,1);
  assert.equal(read(0),'data:image/jpeg;base64,/9j/AAAA');
  assert.equal(read(1),null);
  assert.equal(read(2,rows.slice().reverse()),'data:image/jpeg;base64,/9j/BBBB');
  assert.equal(read(0,[rows[0],rows[0]]),null);
  assert.equal(read(0,[rows[0].slice(0,3),rows[1]]),null);
  assert.equal(read(0,[rows[0],[9,1,'/9j/BBBB',2]]),null);
  for(const flags of [{later:true},{capture:2},{opening:false},{frame:'opening-alt'}]){
    const mixed=[{...points[0],...flags},...points.slice(1)];
    assert.equal(read(0,[rows[0]],mixed),null);
    assert.equal(read(1,[rows[0].slice(0,3)],mixed),null);
    const observed={points,capture:1,aspect:2};
    const h={...points[0],...flags,items:[{id:'rod'}],index:0};
    const [rack]=infer({row:{},holders:[h],observed,units})[1].unplaced;
    assert.ok(rack);
    assert.equal(savedPortrait(rows,1,rack,points,1),null);
  }
});
test('three wearer photos stay on distinct markers within a single round',()=>{
  const {savedPortrait}=require('../review-board.js');
  const points=[.4,.5,.6].map(x=>({x,y:.21,team:1}));
  const rows=['AAAA','BBBB','CCCC'].map((img,i)=>[7,1,'/9j/'+img,i]);
  const read=(i,r)=>savedPortrait(r,1,{point:points[i]},points,1);
  for(const i of [0,1,2])assert.equal(read(i,[...rows].reverse()),'data:image/jpeg;base64,'+rows[i][2]);
  for(const other of [rows[0],rows[2].slice(0,3),[9,1,'/9j/CCCC',2],[7,1,'/9j/CCCC',-1]])
    assert.equal(read(1,[rows[0],rows[1],other]),null);
  assert.equal(read(1,[...rows,rows[0]]),null);
});
test('one-pixel recovered bar can show its own indexed portrait without moving the gear edit anchor',()=>{
  const {savedPortrait,wearerAt}=require('../review-board.js');
  const p={team:1,x:.5,y:.239}, h={...p,x:.5005,items:[{id:'x',similarity:.92},{id:'y',similarity:.95}]};
  const photo=[[5,1,'/9j/AAAA',0]];
  function check(mod={},nearby=[],other=[],samples=photo){
    const raw={...h,...mod};
    const observed={capture:1,aspect:2,points:[p,...nearby],holders:[raw,...other]};
    const piece={entry:0,point:{x:raw.x,y:raw.y},estimate:true};
    return savedPortrait(samples,1,piece,observed.points,1,observed);
  }
  assert.equal(check(),'data:image/jpeg;base64,/9j/AAAA');
  for(const flags of [{x:.5015},{y:.241},{capture:2},{opening:false},{frame:'both-bars'},
     {later:true},{team:0},{items:[h.items[0]]},{items:[h.items[0],{...h.items[1],recovered:true}]}])
    assert.equal(check(flags),null);
  assert.equal(check({},[{...p,x:.501}]),null);
  assert.equal(check({},[],[{...h,x:.4995}]),null);
  assert.equal(check({},[],[],[photo[0].slice(0,3)]),null);
  const observed={capture:1,aspect:2,points:[p],holders:[h]};
  const ctx={observed,units,holders:[{...h,index:0,anchorIndex:0}],row:{stage:'3-2',teams:[[],[]]}};
  const side=infer(ctx)[1];
  const [u]=side.units;
  assert.equal(savedPortrait(photo,1,u,observed.points,1,observed),'data:image/jpeg;base64,/9j/AAAA');
  assert.deepEqual(u.point,{x:h.x,y:h.y});
  assert.equal(wearerAt({...h,capture:1,stage:'3-2',ids:['x','y']},ctx,side),u);
});

test('pending checks prioritize wearers across both boards and respect manual skips',()=>{
  const {pendingChecks}=require('../review-board.js');
  const p=(col,n=0)=>({column:col,row:1,items:Array(n).fill('gear')});
  const teams=[{units:[p(2),p(1,2),p(4,3)]},{units:[p(5),p(3),p(1,1),p(6,3),{...p(2,3),unitId:'a'}]}];
  const snapshot=JSON.stringify(teams);
  const pending=pendingChecks(teams,(team,u)=>u.column===4?null:{
    value:u.column===6?'?':'',set(){assert.fail('navigation saved an edit');}
  });
  assert.deepEqual(pending.map(({team,u})=>[team,u.column]),[[0,1],[1,1],[1,3],[1,5],[0,2]]);
  assert.equal(JSON.stringify(teams),snapshot);
  assert.deepEqual(pendingChecks(teams,()=>null),[]);
});
test('evidence comes from recorded observations, not assigned items or user corrections',()=>{
  const {evidenceFor}=require('../review-board.js');
  const p={unitId:'a',estimate:true,detail:'다른 교전의 윤곽·색상 대조 추정',items:['x']};
  assert.deepEqual(evidenceFor(p).clues,['외형','색상','다른 교전']);
  assert.equal(evidenceFor({...p,manualName:true}),null);
  assert.equal(evidenceFor({...p,estimate:false}),null);
  assert.equal(evidenceFor({...p,unitId:''}),null);
  assert.match(evidenceFor({...p,later:'opening-alt'}).caution,/뒤에/);
  assert.match(evidenceFor({...p,detail:null}).source,/기록되지/);
  assert.deepEqual(evidenceFor({...p,detail:'시작 마나 42%'}).clues,['마나']);
});
test('a corrected opponent item is not evidence for its automatically estimated wearer',()=>{
  const {evidenceFor}=require('../review-board.js');
  const {boardAnchors,correctedRow,displayedHolders}=require('../advice.js');
  const point={team:1,x:.5,y:.239}, items=new Map(['x','y'].map(id=>[id,{id,name:id}]));
  const rack={...point,unitId:'a',items:[{id:'x'}],unitSource:'외형·시작 마나 추정'};
  function read(changes,raw=[rack]){
    const observed={aspect:2,points:[point],holders:raw};
    const {anchors,lookup}=boardAnchors(observed);
    const row=correctedRow({teams:[[],[]],gear:observed},anchors,lookup,changes,units);
    const holders=displayedHolders(anchors,lookup,observed,row,changes,{units,items,gear:{}});
    return infer({row,holders,observed,units})[1].units[0];
  }
  const load={'load:0':{ids:['y']}};
  const edit=read(load);
  assert.deepEqual(edit.items,['y']);
  assert.equal(edit.unitId,'a');
  assert.deepEqual(evidenceFor(edit).clues,[]);
  assert.match(evidenceFor(edit).source,/장비.*이름/);
  assert.deepEqual(evidenceFor(read({})).clues,['외형','마나']);
  for(const piece of [read({0:'b'}),read({0:'b'},[]),read({0:'b',...load})]){
    assert.equal(piece.unitId,'b');
    assert.equal(evidenceFor(piece),null);
  }
});
test('badge evidence is frame-local and cannot override an identified rank or a correction',()=>{
  const p={team:1,x:.5,y:.239,badge:2};
  const read=(holder={},points=[p],stars=0)=>infer({units,observed:{aspect:2,points},
    row:{teams:[[],[{id:'a',stars}]]},
    holders:[{...p,unit:units.get('a'),items:[{id:'x'}],...holder}]})[1].units[0];
  assert.equal(read().badgeStars,2);
  assert.equal(read().stars,0);
  assert.equal(read({frame:'later'}).badgeStars,undefined);
  assert.equal(read({badge:3}).badgeStars,undefined);
  assert.equal(read({},[p,p]).badgeStars,undefined);
  assert.equal(read({},[p],1).badgeStars,undefined);
  assert.equal(read({manualStars:true,stars:3}).stars,3);
});
test('naming a wearer cannot promote an obscured or unanchored badge into a simulation',()=>{
  const {rankLabel}=require('../review-board.js');
  const p={team:1,x:.5,y:.13,badge:3};
  const read=(points,holder={},stars=0)=>{
    const [u]=infer({units,observed:{aspect:2,capture:1,points},
      row:{teams:[[],[{id:'a',stars}]]},
      holders:[{...p,unit:units.get('a'),manualName:true,items:[{id:'x'}],...holder}]})[1].units;
    assert.equal(u.unitId,'a');
    assert.deepEqual(u.items,['x']);
    return u;
  };
  const hidden=[{...p,bannerOverlap:true}];
  for(const u of [read(hidden),read([p],{bannerOverlap:true}),read([]),read([{...p,capture:2}])]){
    assert.equal(rankLabel(u),'성급 미확인');
    assert.equal(u.badgeStars,undefined);
  }
  assert.equal(read([p]).badgeStars,3);
  assert.equal(read(hidden,{},2).stars,2);
  assert.equal(read(hidden,{manualStars:true,stars:1}).stars,1);
});
test('unidentified wearers expose opening clues without changing a lab or review piece',()=>{
  const {rankLabel}=require('../review-board.js');
  const raw={team:1,x:.5,y:.239,items:[{id:'x'}],openingMana:23};
  const p={team:1,x:.5,y:.239,badge:2};
  const view={number:1,view:'내 실제 교전',visibleStage:'3-2'};
  const read=({point={},holder={},piece={},views=[view],another=false,repeated=false}={})=>{
    const h={...raw,...holder};
    const observed={aspect:2,capture:1,points:[{...p,...point},...(repeated?[p]:[])],
      holders:another?[h,{...h,x:.501}]:[h]};
    const pkt={observed,units,row:{stage:'3-2',teams:[[],[]]},holders:[{...h,index:0,anchorIndex:0}]};
    const side=infer(pkt)[1];
    const u={...(side.units.find(x=>x.entry===0)||side.unplaced.find(x=>x.entry===0)),...piece};
    const before=JSON.stringify([u,pkt]);
    const label=rankLabel(u,pkt,{perspectives:views});
    assert.equal(JSON.stringify([u,pkt]),before);
    assert.equal(u.stars,0);
    assert.equal(u.badgeStars,undefined);
    return label;
  };
  assert.equal(read(),'표식 2성 추정 · 시작 마나 약 23%');
  assert.equal(read({holder:{badge:3}}),'성급 미확인 · 시작 마나 약 23%');
  assert.equal(read({holder:{openingMana:0}}),'표식 2성 추정 · 시작 마나 바가 비어 보여요');
  for(const mana of [null,undefined,101,-1,23.5,'23']){
    assert.equal(read({holder:{openingMana:mana,comparison:{openingMana:77}}}),'표식 2성 추정');
  }
  for(const opts of [{point:{bannerOverlap:true}},{point:{x:.501}},{holder:{manualGear:true}},
      {piece:{later:'opening-alt'}},{views:[]},{views:[view,view]},{views:[{...view,view:'정찰'}]},
      {point:{capture:2}},{point:{opening:false}},{holder:{bannerOverlap:true}},
      {holder:{items:[{id:'x',frame:'opening-alt'}]}},
      {views:[{...view,visibleStage:'3-3'}]},{another:true},{repeated:true},
      {holder:{items:[{id:'x',fromResult:true}]}}])assert.equal(read(opts),'성급 미확인');
  assert.equal(rankLabel({unitId:'a',badgeStars:3}),'표식 3성 추정');
  assert.equal(rankLabel({unitId:'a',badgeStars:3,stars:1}),'1성');
});
test('a named opening unit cannot borrow a star badge or banner hint from a different view',()=>{
  const {rankLabel}=require('../review-board.js');
  const p={team:1,x:.5,y:.239};
  const read=(flags,known=true)=>{
    const observed={aspect:2,capture:1,holders:[],points:[{...p,badge:3,bannerOverlap:!known,...flags}]};
    if(!known)observed.points.push({...p,capture:1});
    const row={stage:'3-2',teams:[[],[]],bodyMatches:known?[{...p,id:'a',capture:1}]:[]};
    const [u]=infer({row,holders:[],observed,units})[1].units;
    assert.equal(u.unitId,known?'a':'');
    return u;
  };
  for (const flags of [{},{capture:1}])assert.equal(rankLabel(read(flags)),'표식 3성 추정');
  for (const flags of [{capture:2},{later:true},{opening:false},{frame:'other'}]){
    assert.equal(rankLabel(read(flags)),'성급 미확인');
    assert.doesNotMatch(read(flags,false).detail,/배너/);
  }
});
test('both halves count from the frontline, without mirroring the columns',()=>{
  for(const aspect of [16/9, 21/9, 32/9]) {
    assert.deepEqual(project({team:0,x:.5-.113*.5/aspect,y:.313},aspect),{row:1,column:4});
    assert.deepEqual(project({team:1,x:.5+.107*2/aspect,y:.239},aspect),{row:1,column:6});
    assert.deepEqual(project({team:1,x:.5-.098*3.5/aspect,y:.081},aspect),{row:4,column:1});
  }
});
test('late camera frames can still map a unique lane, but not overlapping candidates',()=>{
  assert.deepEqual(project({team:1,x:.5,y:.278},2),{row:1,column:4});
  assert.equal(project({team:1,x:.5-.105*.25/2,y:.22},2),null);
  assert.equal(project({team:1,x:.5,y:.29},2),null);
});

test('invalid camera, mid-combat drift and ambiguous lanes have no assigned hex',()=>{
  const p={team:0,x:.5,y:.313};
  for(const sample of [p,{...p,y:.239},{...p,y:.35},{...p,x:0},{...p,x:NaN}])
    assert.equal(project(sample,2),null);
  assert.equal(project({...p,y:.518},undefined),null);
});
test('retain duplicates, body-only units, unknown markers and unlocated skill evidence separately',()=>{
  const a={team:0,x:.5,y:.518}, b={team:1,x:.5,y:.239};
  const row={teams:[[{id:'a',stars:2}],[{id:'a',source:'교전 스킬 추정'},{id:'b'}]],
    bodyMatches:[{...b,id:'b',frame:'opening-late'},{...a,equipped:true,id:'a'}]};
  const [own,other]=infer({units,row,observed:{aspect:2,points:[a,b,{...a,y:.379}]},
    holders:[{...a,unit:units.get('a'),items:[{id:'x'},{id:'x'}]}]});
  assert.equal(own.units.length,2);
  assert.equal(own.units[0].stars,2);
  assert.equal(own.units[1].unitId,'');
  assert.deepEqual(own.units[0].items,['x','x']);
  assert.equal(other.units[0].unitId,'');
  assert.deepEqual(other.unplaced.map(u=>u.unitId),['b','a']);
  assert.equal(other.unplaced[0].later,'opening-late');
  assert.ok(other.unplaced.every(u=>u.row===undefined));
});
test('a follow-up cannot erase a corrected wearer, occupy a starting cell or lend its star badge',()=>{
  const p={team:1,x:.5,y:.239}, later={...p,frame:'opening-late'};
  const rack={...p,unit:units.get('a'),items:[{id:'x'}],manualName:true,index:0};
  const observed={aspect:2,points:[p,{...later,badge:3}]};
  for(const field of ['bodyMatches','positionMatches']){
    const row={teams:[[],[{id:'b'}]],[field]:[{...later,id:'b',openingMana:55,source:'스킬'}]};
    const [own,opponent]=infer({units,observed,row,holders:[rack]});
    assert.deepEqual(opponent.units.map(u=>[u.unitId,u.items,u.badgeStars]),[['a',['x'],undefined]]);
    assert.deepEqual(opponent.unplaced.map(u=>[u.unitId,u.later]),[['b','opening-late']]);
    assert.match(opponent.unplaced[0].detail,/추가 장면.*시작 위치 미확인/);
    const draft=require('../experiment-core.js').reviewDraft({boards:{own,opponent}});
    assert.deepEqual(draft[1].map(u=>[u.unitId,u.itemIds]),[['a',['x']]]);
  }
  const [,team]=infer({units,observed:{aspect:2,points:[later]},holders:[{...rack,...later}]});
  assert.equal(team.units.length,0);
  assert.deepEqual(team.unplaced.map(u=>u.items),[['x']]);
});
test('wearer navigation fails closed after a changed frame, rack, round, coordinate or identity collision',()=>{
  const {wearerAt}=require('../review-board.js');
  const p={team:1,x:.5,y:.29};
  const h={...p,anchorIndex:0,index:0,items:[{id:'x'}]};
  const packet={units,holders:[h],row:{index:1,stage:'3-1',teams:[[],[]]},
    observed:{capture:1,aspect:2,points:[p],holders:[h]}};
  const side=infer(packet)[1];
  const target={index:1,stage:'3-1',capture:1,x:p.x,y:p.y,ids:['x']};
  assert.equal(side.unplaced.length,1);
  assert.equal(wearerAt(target,packet,side),side.unplaced[0]);
  for(const manualName of [false,true]){
    const corrected={...packet,holders:[{...h,items:[],manualGear:true,manualName}]};
    const after=infer(corrected)[1];
    assert.equal(after.units.length,0);
    assert.equal(after.unplaced.length,1);
    assert.equal(after.unplaced[0].gearConfirmed,true);
    assert.equal(wearerAt(target,corrected,after),after.unplaced[0]);
    assert.equal(infer({...corrected,holders:[{...corrected.holders[0],frame:'opening-alt'}]})[1].unplaced.length,0);
  }
  for(const change of [{index:2},{stage:'3-2'},{capture:2},{x:.501},{ids:['y']},{ids:['x','x']}]){
    assert.equal(wearerAt({...target,...change},packet,side),null);
  }
  packet.observed.points.push({...p,x:.5001});
  assert.equal(wearerAt(target,packet,side),null);
  packet.observed.points.pop();
  h.frame='opening-late';
  assert.equal(wearerAt(target,packet,side),null);
});
test('a collision does not move either unit onto an adjacent tile',()=>{
  const p={team:1,x:.5,y:.239};
  const [,team]=infer({units,row:{teams:[[],[]],bodyMatches:[{...p,id:'a'},{...p,id:'b'}]},
    observed:{aspect:2,points:[p]},holders:[]});
  assert.equal(team.units.length,0);
  assert.equal(team.unplaced.length,2);
});

test('two matching racks keep distinct targets when one is cleared, including reversed order',()=>{
  const {wearerAt}=require('../review-board.js');
  const points=[.49,.51].map(x=>({team:1,x,y:.239}));
  const row={index:1,stage:'3-1',teams:[[],[]]};
  const racks=points.map((p,i)=>({...p,anchorIndex:i,index:i,unit:units.get('a'),items:[{id:'x'}]}));
  const observed={aspect:2,capture:1,points,holders:racks};
  for(const cleared of [0,1]) {
    const holders=racks.map((h,i)=>i===cleared?{...h,manualGear:true,items:[]}:h);
    const ctx={units,row,observed,holders};
    const [,side]=infer(ctx);
    assert.equal(side.units.length,0);
    assert.equal(side.unplaced.length,2);
    for(const [i,p] of points.entries()){
      const target={...p,index:1,stage:'3-1',capture:1,ids:['x']};
      const piece=wearerAt(target,ctx,side);
      assert.equal(piece.entry,i);
      assert.equal(piece.overlappingBars,true);
      assert.deepEqual(piece.items,i===cleared?[]:['x']);
    }
  }
});

test('a stray marker or a later sighting cannot displace an opening rack',()=>{
  const p={team:1,x:.49,y:.239}, q={team:1,x:.51,y:.239};
  const holders=[{...p,index:0,unit:units.get('a'),items:[{id:'x'}]}];
  const observed={aspect:2,capture:1,points:[p,q],holders};
  for(const bodyMatches of [[],[{...q,id:'b',frame:'opening-alt'}]]){
    const side=infer({units,observed,holders,row:{teams:[[],[]],bodyMatches}})[1];
    assert.deepEqual(side.units.map(u=>u.unitId),['a']);
    assert.ok(!side.unplaced.some(u=>u.overlappingBars));
  }
});


test('automatic racks stay off the opening hex when their bar is missing or ambiguous',()=>{
  const p={team:1,x:.5,y:.239};
  const r={...p,unit:units.get('a'),index:0,items:[{id:'x'}]};
  function read(holder,points){
    return infer({units,row:{teams:[[],[]],bars:[0,1]},observed:{aspect:2,points},holders:[holder]})[1];
  }
  for(const [rack,points] of [[{...r,x:.51},[p]],[r,[p,p]],[r,[]],[{...r,frame:'opening-alt'},[p]]]){
    const team=read(rack,points);
    assert.equal(team.units.some(u=>u.unitId==='a'||u.items.length),false);
    assert.deepEqual(team.unplaced.map(u=>[u.unitId,u.items,u.entry]),[['a',['x'],0]]);
    assert.match(team.unplaced[0].detail,/시작 위치 미확인/);
  }
  for (const flag of ['manualName','manualStars','manualGear']){
    const t=read({...r,x:.51,[flag]:true},[p]);
    assert.equal(t.units[0].unitId,'a');
  }
  assert.equal(read({...r,x:.5004},[p]).units[0].unitId,'a');
});

test('mana evidence locates a caster without moving or duplicating a manually assigned holder',()=>{
  const p={team:1,x:.5,y:.239};
  const row={teams:[[],[{id:'a'}]],positionMatches:[{...p,id:'a',openingMana:54,source:'스킬 추정'}]};
  const observed={aspect:2,points:[p]};
  const [,team]=infer({units,row,observed,holders:[]});
  assert.equal(team.units[0].unitId,'a');
  assert.match(team.units[0].detail,/54%/);
  assert.equal(team.unplaced.length,0);
  const [,edited]=infer({units,row,observed,holders:[{...p,x:.5535,unit:units.get('a'),manualName:true,items:[{id:'x'}]}]});
  assert.equal(edited.units.filter(u=>u.unitId==='a').length,1);
  assert.deepEqual(edited.units.find(u=>u.unitId==='a').items,['x']);
});

test('reserve links accept one unplaced name and only same-side editable unknowns',()=>{
  const {linksFor}=require('../review-board.js');
  const source={unitId:'a',items:[]}, target={unitId:'',items:['x']};
  const team={units:[target,{unitId:'b'},{unitId:'',later:true}],unplaced:[source,{unitId:'b',items:[]}]};
  const editor=(side,u)=>side===1 && !u.later;
  assert.deepEqual(linksFor(team,editor,1),{sources:[source],targets:[target]});
  assert.deepEqual(linksFor(team,editor,0).targets,[]);
  for(const unplaced of [[source,source],[{...source,point:{x:.5,y:.3}}],[{...source,items:['x']}]])
    assert.deepEqual(linksFor({...team,unplaced},editor,1),{sources:[],targets:[]});
});

test('ignoring every item keeps an explicit name on its observed marker',()=>{
  const point={team:1,x:.5,y:.239};
  const packet={units,row:{teams:[[],[{id:'a'}]]},observed:{aspect:2,points:[point]},
    holders:[{...point,unit:units.get('a'),items:[],reason:'직접 선택',manualName:true}]};
  const [,team]=infer(packet);
  assert.equal(team.units.length,1);
  assert.equal(team.units[0].unitId,'a');
  assert.equal(team.unplaced.length,0);
  packet.holders[0].manualName=false;
  const [,unlinked]=infer(packet);
  assert.equal(unlinked.units[0].unitId,'');
  assert.equal(unlinked.unplaced[0].unitId,'a');
});

test('explicit empty gear and corrected stars survive board import without changing original evidence',()=>{
  const p={team:1,x:.5,y:.239};
  const row={teams:[[],[{id:'a',stars:1}]],bodyMatches:[{...p,id:'a'}]};
  const [own,opponent]=infer({units,row,observed:{aspect:2,points:[p]},holders:[{...p,unit:units.get('a'),
    items:[],manualGear:true,manualStars:true,stars:2,index:0}]});
  const draft=require('../experiment-core.js').reviewDraft({boards:{own,opponent}});
  assert.equal(draft[1].length,1);
  assert.equal(draft[1][0].stars,2);
  assert.deepEqual(draft[1][0].itemIds,[]);
  assert.equal(row.teams[1][0].stars,1);
});

test('inspection tracks the health bar and the whole item row at different resolutions',()=>{
  const {region}=require('../review-board.js');
  const p={x:.5,y:.25};
  for(const scale of [1,2,3]){
    const [x,y,w,h]=region(p,1920*scale,804*scale,2);
    assert.equal(w,h);
    assert.ok(x<=(960-45)*scale && (x+w)>=(960+40)*scale);
    assert.ok(y<=201*scale && (y+h)>=(201+30)*scale);
  }
  for(const x of [0,1])for(const y of [0,1])for(const lens of [0,1,2]){
    const [l,t,w,h]=region({x,y},1920,1080,lens);
    assert.ok(l>=0 && t>=0 && l+w<=1920 && t+h<=1080 && w===h);
  }
});

test('coaching prioritizes unresolved racks and never moves a unit onto an occupied cell',()=>{
  const {practice}=require('../review-board.js');
  const u=(column,id)=>({row:4,column,unitId:id,name:id,items:['a','b']});
  const board=[{units:[u(1,'Lux'),{...u(3,'Tank'),items:[]}]},
    {units:[u(1,'Senna'),{...u(6,'Other'),items:[]}]}].map(b=>({...b,captureNumber:1,coverage:'확인 가능'}));
  const views=[{number:1,beforeMovement:true,view:'내 실제 교전'}];
  assert.match(practice(board),/시작 위치가 불확실/);
  assert.match(practice(board,views),/4칸으로/);
  board[1].units[0].recoveredItemIndices=[1];
  assert.doesNotMatch(practice(board,views),/4칸으로/);
  delete board[1].units[0].recoveredItemIndices;
  board[1].units[0].later='opening-late';
  assert.doesNotMatch(practice(board,views),/칸으로/);
  board[1].units[0].unitId='';
  assert.match(practice(board),/착용자가 미확인/);
  board[1].units=[];
  assert.equal(practice(board),'');
});

test('temporary rolls and off-opening pieces cannot mark a backliner as a two-item threat',()=>{
  const {practice}=require('../review-board.js');
  const side=(name,change={})=>({coverage:'확인 가능',captureNumber:1,
    units:[{row:4,column:1,unitId:name,name,items:['a','b'],...change},
      {row:1,column:2,unitId:'Tank',name:'Tank',items:[]}]});
  const views=[{number:1,beforeMovement:true,view:'내 실제 교전'}];
  for(const change of [{items:['a','DA_ThiefsGloves','b']},{items:['DA_ThiefsGlovesRadiant','b']},
      {opening:false},{frame:'opening-late'}]){
    for(const teams of [[side('Lux',change),side('Senna')],[side('Lux'),side('Senna',change)]]){
      assert.equal(practice(teams,views),'');
      assert.equal(practice(teams),'');
    }
  }
  assert.match(practice([side('Lux'),side('Senna',{items:['a','a']})],views),/칸으로/);
});
test('check the wearer of two fixed items before a glove with two temporary rolls',()=>{
  const {practice}=require('../review-board.js');
  const u={unitId:'',row:4,column:1,items:['DA_ThiefsGloves','a','b']};
  const v={unitId:'',row:4,column:2,items:['c','c']};
  const teams=[{units:[u]},{units:[v]}];
  assert.match(practice(teams),/상대 4열 2칸/);
  v.unitId='enemy';
  assert.match(practice(teams),/도적의 장갑/);
  assert.doesNotMatch(practice(teams),/장비 3개/);
});
test('front-row practice requires one complete opening and a stable one-hex gap',()=>{
  const {practice}=require('../review-board.js');
  const side=(...cols)=>({coverage:'확인 가능',captureNumber:2,units:cols.map(column=>({
    row:1,column,unitId:'u'+column,name:'기물'+column,items:[]}))});
  const views=[{number:2,beforeMovement:true,view:'내 실제 교전'}];
  const boards=[side(1,2),side(5,6)];
  assert.match(practice(boards,views),/오른쪽.*2칸의 기물2만 3칸으로/);
  assert.match(practice([...boards].reverse(),views),/왼쪽.*5칸의 기물5만 4칸으로/);
  for(const v of [[],[...views,...views],[{...views[0],beforeMovement:false}],[{...views[0],view:'정찰'}]]){
    assert.equal(practice(boards,v),'');
  }
  for(const changed of [{coverage:'일부 확인'},{captureNumber:3},{unplaced:[{}]}]){
    assert.equal(practice([boards[0],{...boards[1],...changed}],views),'');
  }
  // Mean difference alone would pick right. Dropping the outlier flips it.
  assert.equal(practice([side(4,5),side(3,7)],views),'');
  assert.equal(practice([side(4,5),side(4,5)],views),'');
  assert.equal(practice([side(1,1),side(6,7)],views),'');
  for(const change of [{estimate:true},{later:'opening'},{row:4},{column:8}]){
    const enemy=side(5,6);
    Object.assign(enemy.units[0],change);
    assert.equal(practice([boards[0],enemy],views),'');
  }
});

test('a consciously unknown wearer is not requested a second time or used as a verified opening',()=>{
  const {practice}=require('../review-board.js');
  const unit=(name,column)=>({name,unitId:name,row:4,column,items:['a','b']});
  const unknown={...unit('',3),items:['a','b','c'],manualName:true};
  const other=unit('',6);
  const boards=[{units:[unit('carry',1),unit('tank',2),unknown]},
    {units:[unit('foe',1),unit('tank',2),other]}];
  assert.match(practice(boards),/상대 4열 6칸/);
  other.manualName=true;
  assert.equal(practice(boards),'');
  delete unknown.manualName;
  assert.match(practice(boards),/내 덱 4열 3칸/);
});
