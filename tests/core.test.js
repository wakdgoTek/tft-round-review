'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const C=require('../hexnote-core');
const E=require('../experiment-core');
const D=require('../deck-code');
const gear=require('../battle-items19');
const c=require('../catalog.json'),a=require('../armory.json');
const v=C.version(c,a,'test');
const piece={id:'DA_Draven19',cell:1,stars:2,items:['DA_InfinityEdge','DA_InfinityEdge']};

test('all 28 row-major cells round-trip, same champion at different stars, no aliasing',()=>{
  const source=Array.from({length:28},(_,i)=>({...piece,cell:i+1,stars:1+i%4,items:[...piece.items]}));
  const team=C.fromCells(source,'row-major');
  assert.deepEqual(C.toCells(team),source);
  assert.deepEqual(C.position(8),{row:2,column:1});
  assert.deepEqual(C.position(28),{row:4,column:7});
  for(const [r,col] of [[5,1],[0,1],[1,8],['1',2],[2,1.5]])assert.equal(C.cell(r,col),null);
  team[0].itemIds.pop();
  assert.equal(source[0].items.length,2);
  assert.throws(()=>C.fromCells(source));
  for(const change of [{cell:29},{cell:0},{cell:1.2},{stars:0},{items:null},{items:['__proto__']},{items:Array(4).fill('DA_X')}]){
    assert.equal(C.readCells([{...piece,...change}]),null);
  }
  assert.equal(C.readCells([piece,piece]),null);
});
test('legacy unknown gear cannot be exported as unequipped and unobserved boards stay missing',()=>{
  const u={unitId:piece.id,row:2,column:2,items:[],stars:2};
  const own={coverage:'일부 확인',units:[u]};
  const draft=()=>E.reviewDraft({boards:{own,opponent:{coverage:'미확인',units:[u]}}});
  assert.equal(C.toCells(draft()[0]),null);
  assert.deepEqual(draft()[1],[]);
  u.gearConfirmed=true;
  assert.deepEqual(C.toCells(draft()[0])[0].items,[]);
  u.itemNames=['장비'];assert.equal(C.toCells(draft()[0]),null);
});
test('reconstructed slots stay unverified, preserving real duplicates and never promoting possible glove rolls',()=>{
  const captured={items:['DA_A','DA_B','DA_A'],recoveredItemIndices:[0]};
  const clean=C.combatLoadout(captured);
  assert.deepEqual(clean,{items:['DA_B','DA_A'],slotUnverified:true});
  assert.deepEqual(C.combatLoadout(clean),clean);
  assert.deepEqual(captured.items,['DA_A','DA_B','DA_A']);
  for(const glove of ['DA_ThiefsGloves','DA_ThiefsGlovesRadiant']){
    const ids=['DA_A',glove,'DA_B'];
    for(const slots of [ids,ids.map(id=>({id}))]){
      const rack={items:slots,recoveredItemIndices:[1]};
      assert.deepEqual(C.combatLoadout(rack),{items:[],slotUnverified:true});
      assert.deepEqual(C.combatLoadout({...rack,recoveredItemIndices:[2]}).items,slots.slice(0,2));
    }
  }
});
test('opening drafts exclude later sightings and their gear on both sides',()=>{
  const opening={row:1,column:4,unitId:piece.id,items:[...piece.items],stars:2,manualName:true};
  const later={...opening,unitId:'DA_Later',later:'opening-late',items:['DA_X']};
  const legacy={...opening,unitId:'DA_Legacy',frame:'opening-alt',items:['DA_Y']};
  const marker={row:2,column:2,unitId:'',items:[],estimate:true};
  const review={boards:{
    own:{coverage:'일부 확인',units:[later,opening,legacy,marker]},
    opponent:{coverage:'확인 가능',units:[legacy,{...later,later:true}]}
  }};
  const before=JSON.stringify(review);
  const expected=[[{row:1,column:4,unitId:piece.id,stars:2,itemIds:piece.items},
    {row:2,column:2,unitId:'',stars:0,itemIds:null}],[]];
  assert.deepEqual(C.reviewDraft(review),expected);
  assert.deepEqual(E.reviewDraft(review),expected);
  assert.equal(JSON.stringify(review),before);
});
test('opening drafts keep a real glove once and never turn its rolls into equipped slots',()=>{
  for(const glove of ['DA_ThiefsGloves','DA_ThiefsGlovesRadiant']){
    const u={row:4,column:1,stars:2,unitId:piece.id,items:['DA_InfinityEdge',glove,'DA_Deathblade']};
    const own={units:[{...u,opening:false},u]};
    const opponent={units:[{...u,itemNames:['검','장갑','검']}]};
    const before=structuredClone({own,opponent});
    const draft=()=>E.reviewDraft({boards:{own,opponent}});
    assert.deepEqual(draft().map(b=>b.map(p=>p.itemIds)),[[[glove]],[[glove]]]);
    assert.deepEqual({own,opponent},before);
    u.recoveredItemIndices=[1];
    assert.equal(draft()[0][0].itemIds,null);
    assert.equal(draft()[0][0].slotUnverified,true);
    u.recoveredItemIndices=[2];
    assert.deepEqual(draft()[0][0].itemIds,[glove]);
    assert.equal(draft()[0][0].slotUnverified,true);
  }
});
test('cross-client HN1 reads legacy wire format and preserves three legal duplicates',()=>{
  const ctx={season:c.set,units:new Map(c.units.map(x=>[x.id,x])),items:new Map(a.items.map(x=>[x.id,x])),conflicts:gear.conflicts};
  const p={...piece,items:Array(3).fill(piece.items[0]),nickname:'PRIVATE',...C.position(1)};
  const code=C.encodeDeck(c.set,v.patch,{boards:[[p],[]],modifiers:[{},{}],traits:true,spells:true});
  const restored=D.decode(code,ctx);
  assert.deepEqual(restored.current.boards[0][0].items,p.items);
  assert.equal(D.encode(restored,ctx),code);
  assert.ok(!Buffer.from(code.slice(4),'base64url').toString().includes('PRIVATE'));
  assert.throws(()=>D.decode(code,{...ctx,season:c.set+1}));
  assert.throws(()=>D.encode({...restored,season:c.set+1},ctx));
});
test('season transition checks set, patch, data and catalog independently of current rules',()=>{
  assert.ok(C.matchingCatalog(c,a));
  assert.ok(!C.matchingCatalog(c,{...a,set:c.set+1}));
  assert.ok(!C.matchingCatalog(c,{...a,version:'other'}));
  assert.ok(C.matchesReview(v,{catalogRevision:v.catalogRevision},c.dataVersion));
  for(const diff of [{set:c.set+1},{patch:'other'},{dataVersion:'other'},{catalogRevision:'other'}]){
    assert.ok(!C.sameCohort(v,{...v,...diff}));
    assert.ok(!C.matchesReview(v,diff));
  }
  assert.ok(!C.sameCohort({},{}));
  const next={...c,set:c.set+1,patchAtSync:'next.1',dataVersion:'next-data',dataRevision:'next-cat'};
  const nextGear={...a,set:next.set,version:'next-data'};
  assert.ok(C.matchingCatalog(next,nextGear));
  assert.equal(E.context({catalog:next,armory:nextGear,rulesRevision:'old'}).valid,false);
});
