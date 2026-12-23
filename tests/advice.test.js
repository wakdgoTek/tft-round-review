const test = require('node:test');
const assert = require('node:assert/strict');
const coach = require('../advice.js');
const armory = require('../armory.json');
const roster = require('../catalog.json');
const items = new Map(armory.items.map(i=>[i.id,i]));
function wearer(id, ...equipment) {
  const unit=roster.units.find(u=>u.id===id);
  return {unit,profile:armory.profiles[id],items:equipment.map(k=>items.get('DA_'+k))};
}
test('only suggests an eligible ally with a free slot',()=>{
  const tank=wearer('DA_Lillia19','InfinityEdge');
  const carry=wearer('DA_Varus19');
  const plan=coach.buildPlan([tank,carry],items)[0];
  assert.match(plan.title,/릴리아 → 바루스/);
  carry.team=1;
  assert.doesNotMatch(coach.buildPlan([tank,carry],items)[0].title,/→/);
  carry.team=0;
  carry.items=[items.get('DA_ThiefsGloves')];
  assert.doesNotMatch(coach.buildPlan([tank,carry],items)[0].title,/→/);
});
test('unknown champion cannot be assigned a role from equipment',()=>{
  const h=wearer('unknown','TitansResolve','HandOfJustice','Component_NegatronCloak');
  assert.equal(coach.assess(h.items[1],h),null);
  const plan=coach.buildPlan([{...h,location:'전열 오른쪽'}],items)[0];
  assert.match(plan.test,/적응형 투구/);
  assert.ok(plan.proof.includes(h.items[0].passive));
});
test('potential overlap, missing shred, weak evidence for damage type',()=>{
  const carry=wearer('DA_19_Ahri','Morellonomicon');
  const tank=wearer('DA_Lillia19','SunfireCape');
  const enemy={...wearer('unknown','EdgeOfNight'),team:1};
  const plans=coach.buildPlan([carry,tank,enemy],items);
  assert.ok(plans.some(p=>p.title.includes('파쇄')));
  assert.ok(plans.some(p=>p.title.includes('상처')));
  assert.ok(!plans.some(p=>p.key==='R'));
  carry.items.push(items.get('DA_VoidStaff'));
  assert.ok(!coach.buildPlan([carry,tank],items).some(p=>p.title.includes('파쇄 공급원')));
});

test('coverage counts duplicate slots and keeps unknown opponent items separate',()=>{
  const missing={team:1,items:['c']};
  const holders=[{team:0,items:['a']},{team:1,unit:{id:'b'},items:['a','a']},missing,{team:1,items:[]}];
  const result=coach.allocation(holders,1);
  assert.equal(result.total,3);
  assert.equal(result.linked,2);
  assert.deepEqual(result.unknown,[missing]);
});

test('both kinds of gloves keep their temporary rolls out of all transfer and opponent plans',()=>{
  for (const glove of ['ThiefsGloves','ThiefsGlovesRadiant']) {
    const tank=wearer('DA_Lillia19','InfinityEdge','Deathblade',glove);
    const carry=wearer('DA_Varus19',glove);
    assert.ok(coach.isRoll(tank,tank.items[0]));
    assert.ok(!coach.isRoll(tank,tank.items[2]));
    assert.equal(coach.assess(tank.items[0],tank),null);
    assert.deepEqual(coach.picks(tank,items),[]);
    assert.deepEqual(coach.buildPlan([tank,{...tank,team:1}],items),[]);
    const normal=wearer('DA_Lillia19','InfinityEdge');
    assert.doesNotMatch(coach.buildPlan([normal,carry],items)[0].title,/→/);
  }
});
