'use strict';

// All holder decisions stay on the device. A cloud priority is a question to check,
// never a claim that an item caused the outcome.
const GearAdvice = (() => {
  const core=typeof module==='undefined'?HexNoteCore:require('./hexnote-core.js');
  const usable=h=>!h.frame && !h.later && h.opening!==false;
  // Normalize spaces and Korean initials the same way in both editors.
  function searchFilter(query) {
    const key=value=>String(value??'').normalize('NFC').replace(/\s+/gu,'').toLowerCase();
    const q=key(query);
    if(!q)return ()=>true;
    const initial=/^[ㄱ-ㅎ]+$/u.test(q);
    const consonants='ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ';
    return (...values)=>values.some(value=>{
      const s=key(value);
      if(s.includes(q))return true;
      return initial && s.replace(/[가-힣]/gu,ch=>consonants[Math.floor((ch.charCodeAt(0)-44032)/588)]).includes(q);
    });
  }

  const code = item => item.id.replace(/^DA_/, '');
  const isGlove = core.isGlove;
  const hasGloves = holder => Boolean(holder.items?.some(isGlove));
  const isRoll = (holder,item) => hasGloves(holder) && !isGlove(item);
  const inSet = (id, list) => list.split(' ').includes(id);
  const classOf = r => r?.role || '';
  const roleName = role => {
    const type = role.startsWith('Attack') ? '물리' : role.startsWith('Magic') ? '마법' : '혼합';
    for (const [key, name] of Object.entries({Tank:'탱커', Marksman:'원거리 딜러', Fighter:'전사', Caster:'스킬 딜러', Assassin:'암살자', Specialist:'전문가'})) {
      if (role.includes(key)) return type + ' ' + name;
    }
    return '역할 미확인';
  };
  function purpose(item) {
    const k = code(item);
    if (inSet(k, 'LastWhisper Evenshroud')) return '파열';
    if (inSet(k, 'VoidStaff IonicSpark')) return '파쇄';
    if (inSet(k, 'RedBuff SunfireCape Morellonomicon')) return '상처';
    if (inSet(k, 'BlueBuff SpearOfShojin NashorsTooth')) return '마나';
    if (inSet(k, 'Bloodthirster HandOfJustice HextechGunblade')) return '회복';
    if (inSet(k, 'InfinityEdge JeweledGauntlet')) return '스킬 치명타';
    return '';
  }

  function assess(item, holder) {
    const role = classOf(holder.profile);
    if (!role || item.kind !== 'normal' || isGlove(item) || isRoll(holder,item)) return null;
    const id = code(item), tank = role.includes('Tank'), melee = /Fighter|Assassin/.test(role);
    const magic = role.startsWith('Magic'), attack = role.startsWith('Attack');
    const mana = holder.unit.stats.maxMana;
    const rate = (value, why) => ({value, why});
    if (purpose(item) === '마나') {
      if (role.includes('Specialist')) return null;
      if (role.includes('Manaless') || mana === 0) return rate(-3,'마나를 쓰지 않아 마나 회복 효과를 활용하기 어렵습니다.');
      if (!mana || mana <= 10) return null;
      if (role.includes('Caster')) return rate(3, '스킬이 핵심입니다. 첫 시전 뒤 다음 시전까지 마나를 얼마나 빨리 다시 채우는지 보세요.');
      if (tank) return rate(0,'첫 시전이 늦다면 도움이 되지만, 방어 아이템 한 자리를 포기합니다.');
      return rate(1,'마나 회복과 기본 공격 피해 중 어느 쪽이 부족한지 비교하세요.');
    }
    if (inSet(id, 'Evenshroud IonicSpark SunfireCape')) {
      return holder.unit.stats.range > 2 && !tank ? rate(-2,'적과 거리가 벌어지면 근접 범위 효과가 닿지 않습니다.') :
        rate(3,'적과 붙어 있을 때 범위 효과가 오래 유지됩니다. 상대 주 탱커와 맞닿는 쪽에 두세요.');
    }
    if (inSet(id,'WarmogsArmor BrambleVest DragonsClaw GargoyleStoneplate SteadfastHeart ProtectorsVow SpiritVisage')) {
      if (tank) return rate(3,'첫 공격을 버티는 시간을 늘려 후열이 공격할 시간을 확보합니다.');
      return melee ? rate(1,'근접 생존에는 유리하지만 공격력이나 회복을 얻을 자리가 줄어듭니다.') :
        rate(-2,'후열이 직접 공격받지 않는 교전이라면 방어 능력치보다 딜러의 공격 기회가 더 중요합니다.');
    }
    if (inSet(id, 'TitansResolve SteraksGage Bloodthirster HandOfJustice')) {
      if (melee) return rate(3, id === 'TitansResolve' ? '직접 공격하고 맞는 전사는 중첩을 쌓기 좋습니다.' : '근접 교전에서 공격과 생존을 함께 챙길 수 있습니다.');
      if (tank && !inSet(id, 'TitansResolve SteraksGage')) return rate(0,'피해 기반 회복은 실제 피해량이 낮을수록 효율이 떨어집니다.');
    }
    if (id === 'GuinsoosRageblade') return role.includes('Marksman') ? rate(3,'긴 교전에서 강화된 기본 공격을 반복하기 좋습니다.') :
      tank ? rate(-2,'주 탱커가 버티지 못한다면 공격 속도 중첩을 활용하기 어렵습니다.') : rate(1,'공격 속도가 누적되기 전에 끝나는 교전에서는 즉시 효과와 비교하세요.');
    if (id === 'Morellonomicon' || id === 'RedBuff') return rate(1,'여러 적에게 피해를 주는 기물일수록 상처를 넓게 적용할 수 있습니다.');
    if (id === 'AdaptiveHelm') return rate(tank || melee || role.includes('Caster') ? 2 : 1,'역할에 따라 얻는 추가 효과와 필요한 마나를 함께 보세요.');
    if (tank && inSet(id,'RabadonsDeathcap ArchangelsStaff Deathblade InfinityEdge JeweledGauntlet GiantSlayer')) {
      if (magic && holder.profile.scaling?.includes('AP') && id === 'RabadonsDeathcap') return rate(1,'주문력 계수가 있습니다. 생존 스킬도 강해지는지 확인하세요.');
      return rate(-1,'주 탱커라면 첫 시전 전에 버틸 방어 능력치를 먼저 확보하세요.');
    }
    const classes = item.classes || [];
    const single = classes.length === 1 && classes[0];
    if (single === 'Attack' && magic && inSet(id, 'InfinityEdge Deathblade LastWhisper KrakensFury')) {
      return rate(-2,'공격력 위주 장비입니다. 마법 중심 기물은 스킬 계수와 아군 물리 딜러의 유무를 같이 보세요.');
    }
    if (single === 'Magic' && attack && inSet(id, 'JeweledGauntlet RabadonsDeathcap ArchangelsStaff VoidStaff')) {
      return rate(-2,'주문력 위주 장비입니다. 물리 스킬의 공격력 계수를 우선 비교하세요.');
    }
    if (attack && single === 'Attack' && !tank) return rate(3,'물리 중심 역할과 맞습니다. 적 방어력이 높을 때는 파열 적용도 확인하세요.');
    if (magic && single === 'Magic' && !tank) return rate(3,'마법 중심 역할과 맞습니다. 시전 횟수가 부족하면 마나 장비를 먼저 비교하세요.');
    if (tank && single === 'Tank') return rate(2,'전열에서 공격을 받으며 버티는 역할과 맞습니다.');
    return null;
  }

  function holderTitle(h) {
    return h.unit ? h.unit.label + (h.stars ? ' ' + h.stars + '성' : '') : h.location;
  }

  function buildPlan(holders, catalog, priority) {
    // A rolled item is visible this round but cannot be redistributed. Do not
    // count it as a fixed damage type, component, or spare recipient slot.
    const permanent = holders.map(core.combatLoadout).filter(h=>usable(h) && !hasGloves(h) && !h.unknownEquipment);
    const ours = permanent.filter(h => !h.team), enemies = permanent.filter(h => h.team);
    const pairs = ours.flatMap(h => h.items.map(item => ({h,item})));
    const worn = pairs.map(p => p.item);
    const count = back => pairs.filter(p => p.h.back === back && p.item.kind === 'normal').length;
    const front = count(false), back = count(true);
    const options = [];
    const add = (key, title, proof, advice, test, transfer) => options.push({key, title, proof, advice, test, ...(transfer ? {transfer} : {})});
    for (const {item,h} of pairs) {
      const fit = assess(item,h);
      if (!fit || fit.value >= 1) continue;
      const other = ours.filter(b => b !== h && !b.slotUnverified && !b.slot?.slotUnverified &&
        validEquipment([...b.items.map(i=>i.id),item.id],catalog))
        .map(b => ({b, fit:assess(item,b)})).filter(x=>x.fit && x.fit.value>=2)
        .sort((a,b)=>b.fit.value-a.fit.value || (b.b.stars||0)-(a.b.stars||0))[0];
      const move = other ? holderTitle(other.b) + '에 넘기는 안을 비교하세요. ' + other.fit.why :
        '같은 장비를 더 잘 활용하는 기물이 있거나, 다른 재료를 쓸 수 있었는지 비교하세요.';
      add('M',item.name + ' · ' + holderTitle(h) + (other ? ' → ' + holderTitle(other.b) : ''),
        roleName(classOf(h.profile)) + ' · ' + h.unit.ability.name + ' · ' + fit.why,
        move,'실제로 옮길 수 있는 경우에만 적용하세요. 장비를 뺀 기물의 생존 시간도 함께 비교하세요.',
        other && h.slot && other.b.slot ? {item:item.id,from:h.slot,to:other.b.slot} : null);
    }
    for (const {h,item} of pairs) {
      if (h.unit || h.manualName || item.kind!=='normal') continue;
      if (h.back && item.classes?.length===1 && item.classes[0]==='Tank') {
        add('M',holderTitle(h)+' · '+item.name+'의 착용자 확인',item.passive,
          '후열에서 공격받지 않은 기물이라면 먼저 공격받는 탱커에게 주는 안과 비교해 보세요.',
          '교전 중 밀려난 전열이거나 상대가 후열부터 노렸다면 유지할 이유가 있습니다. 기물 이름을 지정해 다시 확인하세요.');
      }
    }
    for (const tag of ['파열','파쇄','상처']) {
      const sources = pairs.filter(p => purpose(p.item) === tag);
      if (sources.length < 2) continue;
      if(new Set(sources.map(s=>s.h)).size===1){
        add('D',holderTitle(sources[0].h)+' · '+tag+' 중복 확인',sources.map(p=>p.item.name).join(' / '),
          '한 기물에 두 효과가 보입니다. 같은 대상에게 겹친다면 제작 시점에 한 자리를 생존 또는 피해 장비로 바꿔 비교하세요.',
          '효과 범위와 발동 조건이 다르면 첫 대상과 주변 적에게 적용되는 시간을 따로 확인하세요.');
        continue;
      }
      add('D',tag + ' 적용 대상 비교', sources.map(p=>holderTitle(p.h)+' · '+p.item.name).join(' / '),
        '같은 적을 계속 맞힌다면 효과 범위가 겹칠 수 있습니다. 한쪽을 다른 대상에 닿도록 배치하거나 다른 장비와 비교하세요.',
        '서로 다른 적에게 적용한다면 두 장비를 모두 유지할 이유가 있습니다.');
    }
    for (const kind of ['Attack','Magic']) {
      const tag = kind === 'Attack' ? '파열' : '파쇄';
      const carry = ours.find(h => classOf(h.profile).startsWith(kind) && !classOf(h.profile).includes('Tank') && h.items.length);
      if (!carry || worn.some(i => purpose(i) === tag)) continue;
      const picks = (kind === 'Attack' ? ['LastWhisper','Evenshroud'] : ['VoidStaff','IonicSpark']).map(k=>catalog.get('DA_'+k));
      if (picks.some(p=>!p)) continue;
      add('B',holderTitle(carry)+' · '+tag+' 공급원 확인',
        roleName(carry.profile.role)+' 중심이라면 '+tag+'가 중요합니다. 확인한 아군 장비에서는 찾지 못했습니다.',
        '원거리 딜러에게 '+picks[0].name+', 전열 탱커에게 '+picks[1].name+' 중 하나를 주고 어느 쪽이 주 공격 대상에게 먼저 '+tag+' 효과를 거는지 비교하세요.',
        '이미 특성이나 스킬로 충분히 적용 중이라면 중복보다 다른 장비를 우선하세요.');
    }
    for (const h of ours) {
      const find = name => h.items.find(i=>code(i)===name);
      const titan = find('TitansResolve'), hand = find('HandOfJustice');
      const helm = find('AdaptiveHelm');
      if (titan && hand) {
        const proof = titan.name+' · '+titan.passive;
        const role = classOf(h.profile);
        const condition = role.includes('Tank') ? '탱커라면 첫 스킬 전에 쓰러지는지 확인하세요. 피해량이 낮으면 흡혈 효율도 낮아집니다.' :
          '직접 맞으면서 피해를 넣는 전사라면 두 장비를 유지할 이유가 있습니다. 정의의 손길은 피해를 줘야 회복하므로 집중 공격에 먼저 쓰러지면 효율이 떨어집니다.';
        let alternative = '앞줄에서 혼자 공격받았다면 옆 탱커를 한 칸 앞으로 보내세요. 중첩이 늦어지는 대신 첫 스킬까지 버티는지 비교하세요.';
        if (find('Component_NegatronCloak') && catalog.get('DA_AdaptiveHelm')?.recipe?.includes('DA_Component_NegatronCloak')
          && catalog.get('DA_AdaptiveHelm').recipe.includes('DA_Component_TearOfTheGoddess')) {
          alternative = '눈물이 더 있었다면 망토와 합쳐 적응형 투구를 비교하세요. 탱커·전사라면 양쪽 저항력을 얻지만, 후열 마나 장비에 쓸 눈물을 포기합니다.';
        }
        if (helm) alternative = helm.name+' · '+helm.passive+' 첫 시전 전에 쓰러졌다면 옆 탱커가 먼저 공격받는 배치와 비교하세요.';
        add('F',holderTitle(h)+' · 거인의 결의와 정의의 손길',proof,condition,alternative);
      }
      const tear=find('Component_TearOfTheGoddess');
      if (tear && find('Morellonomicon')) {
        const mana=catalog.get('DA_SpearOfShojin'), shred=catalog.get('DA_VoidStaff');
        if (mana?.recipe.includes(tear.id) && shred?.recipe.includes(tear.id)) {
          add('C',holderTitle(h)+' · 상처를 더 넓게 걸려면',
            '모렐로노미콘 · '+find('Morellonomicon').passive,
            '여신의 눈물에 대검을 더해 쇼진의 창을 만들면 마나를 쓰는 광역 딜러가 스킬로 더 많은 대상에게 상처를 걸 기회를 늘립니다.',
            '이미 시전이 충분하고 마법 저항력 감소가 부족하다면 곡궁과 조합해 공허의 지팡이도 비교하세요. 다른 기물의 파쇄가 같은 대상에 닿는지 먼저 확인하세요.');
        }
      }
    }
    const their = enemies.flatMap(h=>h.items).filter(i=>i.kind==='normal' && i.classes?.length===1);
    const ad = their.filter(i=>i.classes[0]==='Attack'), ap = their.filter(i=>i.classes[0]==='Magic');
    if (Math.max(ad.length,ap.length)>=2 && ad.length!==ap.length) {
      const phys = ad.length>ap.length;
      const answer = catalog.get(phys?'DA_BrambleVest':'DA_DragonsClaw');
      const stat = phys ? '방어력' : '마법 저항력';
      if (answer) add('R', '상대 '+(phys?'물리':'마법')+' 피해에 대비', '상대 공격형 장비 중 물리 계열 '+ad.length+'개 · 마법 계열 '+ap.length+'개. '+(phys?ad:ap).map(i=>i.name).join(', '),
        '실제 주력 피해도 같은 유형이면 첫 공격을 받는 탱커에 '+answer.name+'처럼 '+stat+'을 올리는 장비를 비교하세요.',
        '아이템 종류만으로 피해 비율은 알 수 없습니다. 실제 딜러의 스킬 피해 유형이 다르면 판단을 바꾸세요.');
    }
    const component = worn.find(i=>i.kind==='basic');
    if (component) {
      const combos=[...catalog.values()].filter(i=>i.kind==='normal' && i.recipe?.includes(component.id));
      const byType = ['Tank','Attack','Magic'].map(k=>combos.find(i=>i.classes?.length===1 && i.classes[0]===k) || combos.find(i=>i.classes?.includes(k)));
      const examples=[...new Set(byType.filter(Boolean))].map(i=>{
        const needed=[...i.recipe]; needed.splice(needed.indexOf(component.id),1);
        const extra=catalog.get(needed[0]);
        return extra ? extra.name+' → '+i.name : '';
      }).filter(Boolean);
      if (examples.length) add('C',component.name+' · 다음 조합 선택',holderTitle(pairs.find(p=>p.item===component).h)+'에서 재료를 확인했습니다. 추가 재료가 있을 때의 후보입니다.',
        examples.join('  /  '),'먼저 무너진 쪽이 전열이면 생존, 전열이 버텨도 적이 남았다면 주 딜러의 피해나 마나를 보강하세요.');
    }
    if (front>=2 && front>back) add('B','다음 완성템은 후열도 비교', '확인된 일반 완성템은 전열 '+front+'개, 후열 '+back+'개입니다.',
      '전열이 충분히 버티는데 적 탱커가 남았다면 다음 재료를 주 딜러에 투자하세요. 물리 딜러는 공격력과 파열, 마법 딜러는 시전 주기와 파쇄를 확인하세요.',
      '근접 딜러 중심 조합이거나 후열 아이콘이 가려졌다면 개수만으로 배분을 바꾸지 마세요.');
    if (front && !options.some(p=>p.key==='F')) {
      const h=ours.filter(h=>h.back===false && h.items.length).sort((a,b)=>b.items.length-a.items.length)[0];
      const titan = h.items.some(i=>code(i)==='TitansResolve');
      add('F',holderTitle(h)+' · '+(titan?'중첩을 쌓을 시간':'첫 스킬까지 생존'), h.items.map(i=>i.name).join(' · '),
        titan?'거인의 결의는 공격하거나 피해를 받을 때 중첩됩니다. 너무 늦게 맞으면 중첩이 느리고, 혼자 집중 공격을 받으면 효과를 보기 전에 쓰러질 수 있습니다.':'이 기물이 실제로 첫 타깃이 되는지 보세요. 다른 기물이 먼저 무너진다면 탱커를 상대 전열과 마주 보게 옮겨 보세요.',
        '배치 한 칸만 바꾸고, 첫 스킬 시점과 후열이 공격받기 시작하는 순서를 비교하세요.');
    }
    if (back && !front) add('B','후열의 공격 시간 확인','후열 일반 완성템 '+back+'개를 확인했고 전열 완성템은 미확인입니다.',
      '후열이 두 번째 스킬을 쓰기 전에 전열이 무너진다면 다음 장비는 탱커의 생존에 투자하는 안을 비교하세요.',
      '후열에 바로 진입하는 적이 문제라면 전열에 더 투자하기 전에 측면 보호부터 실험하세요.');
    const order = key => key==='M' ? 0 : key==='D' ? 1 : key===priority ? 2 : key==='F' && options.some(p=>p.title.includes('정의의 손길')) ? 3 : 4;
    return options.sort((a,b)=>order(a.key)-order(b.key));
  }
  // Keep the model's positional drill as an alternative. Match the saved
  // evidence again on every edit, without a second network request.
  function defenseCheck(tank,phys,items){
    const stat=phys?'방어력':'마법 저항력';
    const key=phys?'armor':'magicResist';
    const answer=items.get(phys?'DA_BrambleVest':'DA_DragonsClaw');
    const ids=tank.items.map(i=>i.id);
    const fallback='장비를 유지하고 '+holderTitle(tank)+'를 옆으로 한 칸 옮겨 집중 공격을 분산해 보세요.';
    if(tank.slotUnverified || !answer || ids.includes(answer.id) || !validEquipment([...ids,answer.id],items))
      return (ids.includes(answer?.id)?answer.name+' 장착 추정. ':'')+fallback;
    const base=tank.unit.stats?.[phys?'armor':'mr'];
    const bonus=answer.stats?.[key];
    const current=tank.items.reduce((n,item)=>n+(item.stats?.[key]||0),base);
    if(![base,current,bonus].every(Number.isFinite) || current<0 || bonus<=0)return fallback;
    const damage=n=>Math.round(100000/(100+n));
    return '빈칸과 재료가 있다면 '+answer.name+' 추가 시 '+stat+' '+current+' → '+(current+bonus)+
      ', 피해 1,000 기준 받는 양은 약 '+damage(current)+' → '+damage(current+bonus)+
      '입니다. 기본 능력치와 장비 고정 수치만 계산했습니다. 관통·특성·추가 효과는 제외했습니다.';
  }

  // A detected bar count is not a roster size. Even perfect agreement with
  // the points cannot certify a complete, pre-movement board.
  function checkOpening(row,observed) {
    const bars=row.bars;
    const points=Array.isArray(observed.points)?observed.points:[];
    const valid=bars.length===2 && [0,1].every(i=>Number.isInteger(bars[i]) && bars[i]>=0);
    const count=valid?'감지한 체력바는 아군 '+bars[0]+'개, 상대 '+bars[1]+'개예요. ':'';
    const mixed=points.some(p=>p?.frame) || row.followup?.length ||
      row.bodyMatches?.some(m=>m.frame) || row.positionMatches?.some(m=>m.frame);
    const located=team=>points.filter(p=>p?.team===team && Number.isFinite(p.x) && Number.isFinite(p.y)
      && p.x>0 && p.x<1 && p.y>0 && p.y<1).length;
    const reason=mixed?'교전 도중 찍힌 장면이 포함돼 있어요.':
      !valid || bars.includes(0)?'양쪽 전열을 함께 확인하기 어려워요.':
      bars.some((n,i)=>located(i)!==n)?'체력바 수와 위치를 대조할 수 있는 기물 수가 달라요.':
      '체력바만으로는 이동 전 배치를 확인할 수 없어요.';
    return {title:'전열 이동 방향 판단 보류',proof:count+reason,
      test:'전투 시작 화면에서 양쪽 전열을 비교하세요. 첫 공격이 탱커와 후열 중 누구에게 닿았는지 확인해 보세요.'};
  }

  function roundPlan({row,holders,items,observed},review) {
    if(!row || review.viewBlocked || !review.factors?.length)return null;
    const current=holders.filter(h=>usable(h) && (!Array.isArray(observed.points) || core.openingRack(h,observed)));
    const complete=current.length===holders.length;
    holders=current.map(core.combatLoadout);
    const stable=holders.filter(h=>!hasGloves(h) && !h.unknownEquipment && h.items.length);
    const ours=stable.filter(h=>!h.team);
    const foes=stable.filter(h=>h.team);
    const priority=!complete || holders.some(h=>h.manualGear || h.manualName || h.slotUnverified) ? null : observed.priority;
    const options=buildPlan(holders,items,priority);
    const mismatch=ours.some(h=>h.items.some(i=>assess(i,h)?.value<0));
    const plan=options.find(p=>p.key!=='M' || mismatch);
    const pierce=options.find(p=>p.key==='B' && p.title.includes('공급원'));
    const durable=foes.find(h=>h.unit && classOf(h.profile).includes('Tank') && h.items.length>=2);
    const heal=foes.find(h=>h.unit && h.items.some(i=>purpose(i)==='회복'));
    const wounds=ours.find(h=>h.items.some(i=>purpose(i)==='상처'));
    const finished=h=>h.items.filter(i=>i.kind==='normal' || i.kind==='radiant');
    const byGear=(a,b)=>finished(b).length-finished(a).length || b.items.length-a.items.length;
    const offense=h=>finished(h).filter(i=>!i.classes?.includes('Tank') ||
      i.classes.some(c=>classOf(h.profile).startsWith(c))).length;
    const threats=foes.filter(h=>h.unit && /^(Attack|Magic)/.test(classOf(h.profile)) &&
      !classOf(h.profile).includes('Tank')).sort((a,b)=>offense(b)-offense(a)||byGear(a,b));
    const threat=threats[0];
    const tank=ours.filter(h=>h.unit && classOf(h.profile).includes('Tank')).sort(byGear)[0];
    const carry=ours.filter(h=>h.unit && !classOf(h.profile).includes('Tank')).sort(byGear)[0];
    const kit=h=>h.items.map(x=>x.name).join(' · ');
    const spell=h=>h.unit.ability?.name || '첫 스킬';
    const augments=(row.augments||[]).map(a=>a.name);
    const has=id=>(row.augments||[]).some(a=>a.id===id);
    const economics=[];
    if(has('DA_CalculatedLoss') && review.verdict==='패배')
      economics.push('계산된 패배로 패배 시 +2골드와 무료 새로고침 1회. 유료 리롤 전에 무료 횟수부터 확인하세요.');
    if(has('DA_Kingslayer') && review.verdict==='승리')
      economics.push('국왕시해자 승리 보상은 상대 체력이 더 높았다면 6골드, 아니면 1골드입니다. 체력 비교 전에는 6골드를 예산에 넣지 마세요.');
    if(has('DA_CallToChaos') && row.augments.some(a=>a.id==='DA_CallToChaos' && a.since===row.stage))
      economics.push('혼돈의 부름은 실제 보상을 확인한 뒤 반영하세요. 무작위 보상은 합산하지 않았습니다.');
    const first=review.adjustments?.[0];
    let title=first?.action, proof=first?.condition || first?.reason, test='', targets=[];
    const role=classOf(threat?.profile);
    const phys=role.startsWith('Attack'),magic=role.startsWith('Magic');
    const danger=threat && (phys || magic) && offense(threat)>=2;
    const mixed=danger && threats.some(h=>offense(h)===offense(threat) &&
      classOf(h.profile).startsWith(phys?'Magic':'Attack'));
    const usePlan=()=>{
      title=plan.title; proof=plan.proof+' '+plan.advice; test=plan.test;
      targets=ours.filter(h=>h.unit && (plan.title.includes(holderTitle(h)) || plan.proof.includes(holderTitle(h))));
    };
    if(plan && ['M','D'].includes(plan.key)){
      usePlan();
    } else if(heal && wounds && review.verdict==='패배'){
      targets=[wounds,heal];
      title=holderTitle(heal)+' 회복 억제 · 상처 적용 시점';
      proof=kit(heal)+' 확인. '+holderTitle(wounds)+'의 '+wounds.items.find(i=>purpose(i)==='상처').name+' 효과가 적의 첫 회복보다 빨리 적용되는지 확인하세요. 닿지 않으면 같은 측면으로 옮겨 첫 회복 전후의 체력을 비교하세요.';
    } else if(durable && pierce && review.verdict!=='패배'){
      targets=[durable];
      title=holderTitle(durable)+' 돌파 · '+pierce.title;
      proof='상대 장비 추정 '+kit(durable)+'. '+pierce.advice+' '+pierce.test;
    } else if(danger && tank && (priority==='R' || review.verdict!=='승리' || !carry)){
      targets=[tank,threat];
      title=holderTitle(threat)+' 상대 · '+holderTitle(tank)+'의 첫 시전 확인';
      proof='상대 '+spell(threat)+' · '+kit(threat)+' 추정. ';
      if(mixed){
        const second=threats.find(h=>classOf(h.profile).startsWith(phys?'Magic':'Attack'));
        targets.push(second);
        proof+=holderTitle(second)+'도 공격 장비 수가 같아 피해 유형을 좁히기 어렵습니다. 장비를 유지하고 전열 한 칸만 바꿔 보세요.';
      } else proof+='주로 '+(phys?'물리':'마법')+' 피해를 받았다면 '+defenseCheck(tank,phys,items);
      test=spell(tank)+' 전에 쓰러졌다면 전열 한 칸만 바꿔 첫 시전 여부를 비교하세요. 이미 버텼다면 후열이 먼저 노출되는지 보세요.';
    } else if(plan && (priority==='C' || priority==='R') && plan.key===priority){
      usePlan();
    } else if(carry && tank && carry.unit?.stats?.maxMana>0){
      targets=[carry,tank,threat];
      const gap=Math.max(0,carry.unit.stats.maxMana-(carry.unit.stats.startMana||0));
      title=holderTitle(carry)+' · '+spell(carry)+' 시전 기회'+(threat?' / 상대 '+holderTitle(threat):'');
      proof=kit(carry)+' 장착 추정. 기본 마나 기준 첫 시전까지 '+gap+'이 필요합니다. 장비·특성 보정 전 수치예요. '+holderTitle(tank)+' 위치만 한 칸 바꿔 후열이 공격받기 전 시전 횟수를 비교하세요.';
    } else if(plan){
      usePlan();
    } else if(threat){
      targets=[threat];
      title=holderTitle(threat)+' · '+spell(threat)+' 대응';
      proof=kit(threat)+' 확인. 상대 첫 시전 때 주 딜러가 맞는다면 후열만 반대편으로 옮겨 피해 대상이 달라지는지 비교하세요.';
    } else if(Array.isArray(row.bars)){
      ({title,proof,test}=checkOpening(row,observed));
    }
    const focus=targets.filter(h=>h?.unit && Number.isInteger(h.index)).map(h=>h.index);
    return title?{title,proof,test,focus,augments,economics}:null;
  }

  function picks(h, catalog) {
    const role=classOf(h.profile);
    if (!role || hasGloves(h)) return [];
    const magic=role.startsWith('Magic');
    let ids;
    if (role.includes('Tank')) ids='GargoyleStoneplate WarmogsArmor SpiritVisage BrambleVest DragonsClaw';
    else if (/Fighter|Assassin/.test(role)) ids=magic ? 'HandOfJustice TitansResolve JeweledGauntlet' : 'Bloodthirster TitansResolve SteraksGage';
    else if (role.includes('Marksman')) ids=magic ? 'GuinsoosRageblade NashorsTooth JeweledGauntlet' : 'GuinsoosRageblade LastWhisper Deathblade';
    else if (role.includes('Caster')) ids=magic ? 'SpearOfShojin JeweledGauntlet RabadonsDeathcap' : 'SpearOfShojin InfinityEdge Deathblade';
    else return [];
    return ids.split(' ').map(k=>catalog.get('DA_'+k)).filter(i=>i && !h.items.some(t=>t.id===i.id) &&
      !(purpose(i)==='마나' && (h.unit.stats.maxMana<=10 || role.includes('Manaless')))).slice(0,3);
  }

  function art(url, name) {
    const img=element('img','','advice-art');
    img.alt=name;
    img.title=name;
    img.src=url;
    img.onerror=()=>{img.hidden=true;};
    return img;
  }

  function chip(item,temporary=false) {
    const badge=element('span','','advice-chip');
    if (item.icon) badge.append(art(item.icon,item.name));
    badge.append(element('span',item.name));
    if (temporary) badge.append(element('small','임시','rolled-gear'));
    badge.title=item.passive || item.name;
    return badge;
  }

  function planCard(plan, priority) {
    const card=element('article','','advice-plan');
    card.append(element('strong',(priority && plan.key===priority?'AI가 고른 점검 항목 · ':'')+plan.title),
      element('p',plan.proof,'fine'),element('p',plan.advice),element('p',plan.test,'fine'));
    return card;
  }
  function unitDetail(h, catalog) {
    const area=element('div','','advice-unit');
    if (h.unit) {
      const s=h.unit.stats, mana=s.maxMana>0?' · 시작 마나 '+s.startMana+'/'+s.maxMana:'';
      const evidence=h.unit.ability.effects?.find(e=>e.label.includes('피해') && e.values?.[h.stars-1]!=null);
      area.append(element('strong',holderTitle(h)+' · '+roleName(classOf(h.profile))),
        element('p',h.unit.ability.name+' · 사거리 '+s.range+mana+(evidence?' · '+evidence.label+' 표기값 '+evidence.values[h.stars-1]+(evidence.percent?'%':''):''),'fine'));
    }
    if (hasGloves(h)) area.append(element('p','도적의 장갑으로 나온 임시 장비는 다른 기물에게 옮길 수 없어 배분 제안에서 제외했습니다.','fine'));
    for (const [index,item] of h.items.entries()) {
      const row=element('div','','advice-effect');
      row.append(chip(item,isRoll(h,item)));
      const reason=index===h.resultItemIndex?'최종 결과에서만 확인돼 교전 조언과 실험에서 제외했어요.':
        h.recoveredItemIndices?.includes(index)?'가려진 아이콘을 추정했어요. 직접 확인하기 전에는 조언과 실험에서 제외해요.':assess(item,h)?.why;
      const copy=element('div');
      if (reason) copy.append(element('p',reason));
      const labels={armor:'방어력',magicResist:'마법 저항력',health:'체력',abilityPower:'주문력',attackDamage:'공격력',attackSpeed:'공격 속도',manaRegen:'마나 재생',critChance:'치명타 확률'};
      const stats=Object.entries(item.stats||{}).filter(([k])=>labels[k]).map(([k,v])=>labels[k]+' +'+v+(['attackDamage','attackSpeed','critChance'].includes(k)?'%':''));
      copy.append(element('p',item.passive || stats.join(' · ') || '효과 정보 미확인','fine'));
      row.append(copy);
      area.append(row);
    }
    const worn=core.combatLoadout(h);
    const ideas=picks(worn,catalog);
    if (ideas.length) {
      const list=element('div','','advice-icons');
      list.append(element('small', worn.items.length>=3?'교체 비교 후보':'역할별 비교 후보'));
      for (const item of ideas) {
        const c=chip(item);
        const recipe=item.recipe?.map(id=>catalog.get(id)?.name).filter(Boolean).join(' + ');
        if (recipe) c.title=recipe+' · '+c.title;
        list.append(c);
      }
      area.append(list);
    }
    return area;
  }

  function drawTeam(root, teams, units, items, profiles, selected) {
    root.replaceChildren();
    const holders=teams.flatMap((team,index)=>team.map(slot=>({
      team:index, unit:units.get(slot.id), profile:profiles[slot.id], stars:slot.stars,
      back:slot.row ? slot.row>2 : undefined, location:slot.row+'열 '+slot.column+'칸',
      items:(slot.items||[]).map(k=>items.get(k)).filter(Boolean),slot
    }))).filter(h=>h.unit);
    const current=holders.find(h=>h.slot===selected) || holders.find(h=>!h.team && h.items.length) || holders[0];
    root.hidden=!current;
    if (!current) return;
    const plans=buildPlan(holders,items);
    const details=element('details','','advice-drawer');
    const head=element('summary');
    head.append(element('strong','아이템 코치'),element('span',plans[0]?.title || holderTitle(current)+' · '+roleName(classOf(current.profile))));
    details.append(head);
    if (plans[0]) details.append(planCard(plans[0]));
    details.append(unitDetail(current,items));
    if (plans[1]) details.append(planCard(plans[1]));
    if (plans.length>2) {
      const more=element('details','','advice-drawer');
      more.append(element('summary','추가 점검 항목 · '+(plans.length-2)));
      for (const p of plans.slice(2)) more.append(planCard(p));
      details.append(more);
    }
    details.append(element('p','역할·스킬과 장비 효과를 대조한 연습 제안입니다. 특성·증강과 실제 스킬 대상은 직접 확인하세요.','fine'));
    details.open=root.dataset.expanded==='1';
    details.ontoggle=()=>{if (root.contains(details)) root.dataset.expanded=details.open?'1':'0';};
    root.append(details);
    return plans.find(p=>p.transfer)?.transfer;
  }

  let request;
  function data() {
    return request ??= Promise.all(['/api/catalog','/api/armory'].map(url=>fetch(url).then(r=>r.json()))).then(([roster,gear])=>{
      if (roster.set!==gear.set || roster.dataVersion!==gear.version) throw new Error();
      return {roster,gear,units:new Map(roster.units.map(u=>[u.id,u])),items:new Map(gear.items.map(i=>[i.id,i]))};
    }).catch(error=>{request=null;throw error;});
  }
  if (typeof window!=='undefined') window.addEventListener('hexnote-catalog-change',()=>{request=null;});

  async function historyPanel(root,game) {
    try {
      const {roster,gear,units,items}=await data();
      if (game.patch!==roster.patchAtSync) return;
      const team=game.units.map(u=>({...u,row:null,column:null}));
      drawTeam(root,[team],units,items,gear.profiles||{});
    } catch {root.hidden=true;}
  }

  function face(gear, unit) {
    const keys=gear.portraitRoster || [];
    const index=keys.indexOf(unit.id);
    if (index<0) {
      const image=element('img','','advice-art');
      image.alt=unit.label;
      image.draggable=false;
      image.onerror=()=>{image.hidden=true;};
      image.src=gear.portraits[unit.id];
      return image;
    }
    const tile=element('span','','advice-art local-face');
    tile.setAttribute('role','img');
    tile.setAttribute('aria-label',unit.label);
    tile.style.backgroundSize='1200% '+(Math.ceil(keys.length/12)*100)+'%';
    tile.style.backgroundPosition=(index%12*100/11)+'% '+(Math.floor(index/12)*100/Math.max(1,Math.ceil(keys.length/12)-1))+'%';
    return tile;
  }

  function lineup(teams, gear, units, items, isFinal=false, confirmed=[]) {
    const view=element('div','','recognized-teams');
    for (const [index,side] of teams.entries()) {
      const team=element('div','','recognized-team');
      const heading=element('div','','advice-title');
      heading.append(element('strong',isFinal ? (index?'마지막 상대 후보 · 최종 덱':'내 최종 덱') : (index?'상대':'내')+(confirmed.includes(index)?' 덱 · 결과 대조':' 기물 후보')),
        element('small',side.length ? side.length+'명' : '미확인'));
      team.append(heading);
      const tiles=element('div','','recognized-list');
      if (isFinal || confirmed.includes(index)) tiles.classList.add('confirmed-list');
      for (const u of side) {
        const unit=units.get(u.id);
        if (!unit) continue;
        const tile=element(u.entry!=null?'button':'div','','recognized-tile');
        if (u.entry!=null) {
          tile.type='button';
          tile.dataset.entry=String(u.entry);
        }
        const portrait=gear.portraits?.[u.id];
        if (portrait) tile.append(face(gear,unit));
        if (u.stars>1) tile.append(element('small','★'.repeat(Math.min(4,u.stars)),'recognized-stars'));
        tile.append(element('span',unit.label));
        const equipment=element('div','','recognized-items');
        const names=[];
        for (const id of u.items||[]) {
          const item=items.get(id);
          if (!item) continue;
          if (item.icon) equipment.append(art(item.icon,item.name));
          names.push(item.name);
        }
        if (names.length) tile.append(equipment);
        tile.title=[unit.label,u.source,...names].join(' · ');
        if (!isFinal && !confirmed.includes(index)) tile.append(element('small',u.source));
        tiles.append(tile);
      }
      if (!side.length) tiles.append(element('small','이름을 대조할 근거가 부족합니다.','fine'));
      team.append(tiles);
      view.append(team);
    }
    return view;
  }

  function witnessStages(holder) {
    return [holder.witness,holder.secondWitness].filter(Boolean).map(w=>w.stage).join(' · ');
  }

  function evidenceCrop(source,point,caption,compact=false) {
    const url=source.image(point.capture,point.index,point.frame);
    if (!url || !point.aspect) return null;
    const box=element('div','','gear-zoom');
    const crop=element('div');
    crop.style.backgroundImage='url("'+url+'")';
    const scale=compact?804:1206;
    crop.style.backgroundPosition=((compact?40:68)-point.x*point.aspect*scale)+'px '+
      ((compact?10:20)-point.y*scale)+'px';
    crop.setAttribute('role','img');
    crop.setAttribute('aria-label',caption+' 체력 막대 아래 장비와 기물');
    box.append(crop,element('span',caption));
    return box;
  }

  function comparisonRefs(holder) {
    if(!holder || holder.frame || holder.manualName || holder.manualGear)return [];
    if(!holder.unit){
      const ref=holder.comparison;
      if(!ref)return [];
      // Keep both original crops available for manual inspection, but never
      // claim a shared loadout after a conflicting edit or weak item read.
      return [holder.comparisonHeld?{...ref,sharedItems:undefined}:ref];
    }
    if(holder.rearCheck?.followup)return [holder.rearCheck.followup];
    return holder.witness?[holder.witness,holder.secondWitness].filter(Boolean):[];
  }

  function rearNote(holder) {
    if(!holder?.unit || holder.frame || !holder.rearCheck || holder.manualName || holder.manualGear)return '';
    const {bars,followup}=holder.rearCheck;
    const clue=followup?'배너가 사라진 뒤에도 같은 위치에서 비슷한 외형을 확인했어요.':
      '후열 '+bars+'곳 중 이곳만 시작 마나가 0으로 보였어요.';
    return '상대 스킬 기록에서 원거리 후보는 '+holder.unit.label+' 하나였어요. '+clue;
  }

  const comparisonNote=n=>n?'완성 장비 '+n+'개가 같고 외형이 비슷해요. 같은 상대나 기물인지는 확인이 필요해요.':
    '비교용 원본이에요. 두 교전의 고정 장비가 같은지 확인하지 못해 이름 추천에서 제외했어요.';

  // Only mount comparison crops for the selected holder. Witness URLs
  // stay local and use the capture number of their own round.
  function boardComparison(holder,observed,source) {
    const refs=comparisonRefs(holder);
    if(!source?.image || !refs.length)return null;
    const row=element('div','','board-comparison');
    const label=(stage,mana)=>stage+(Number.isFinite(mana)?' · '+mana+'%':'');
    const here=evidenceCrop(source,{...observed,x:holder.x,y:holder.y},
      label('현재',holder.openingMana??holder.comparison?.currentMana),true);
    if(!here)return null;
    row.append(here);
    for(const ref of refs){
      const there=evidenceCrop(source,ref.frame?{...ref,capture:observed.capture}:ref,ref.frame?(holder.witness?.frame?'후속 장면':'배너 후'):label(ref.stage,ref.openingMana),true);
      if(!there)continue;
      if(ref.sharedItems)there.title='완성 장비 '+ref.sharedItems+'개 일치';
      row.append(there);
    }
    if(row.childElementCount===1)return null;
    if(!holder.unit)row.append(element('small',comparisonNote(refs[0].sharedItems)));
    else if(holder.reason==='정지 위치·후속 외형·마나 추정')
      row.append(element('small','바로 다음 캡처에서 위치와 장비 아이콘이 유지됐고 외형과 마나가 일치했어요.'));
    else if(holder.reason==='재대결 외형·시작 마나 추정')
      row.append(element('small','같은 상대와 다시 만난 것으로 추정되는 두 교전의 외형과 시작 마나를 대조했어요.'));
    else if(holder.reason==='교전 간 외형·장비 대조')
      row.append(element('small','시작 마나 비율과 외형을 비교한 후보입니다. 상대 플레이어는 다를 수 있어요.'));
    return row;
  }

  function allocation(holders,side) {
    const racks=holders.map(core.fixedLoadout).filter(h=>h.team===side && h.items.length && usable(h));
    const total=racks.reduce((n,h)=>n+h.items.length,0);
    const unknown=racks.filter(h=>!h.unit);
    const linked=total-unknown.reduce((n,h)=>n+h.items.length,0);
    return {racks,total,linked,unknown};
  }

  function rosterEvidence(root,result,holders,gear,units,items,source) {
    const row=result.row;
    const head=element('div','','advice-title');
    const checked=row.confirmed?.length===2;
    head.append(element('h2','교전 기물'),element('small',checked?'마지막 교전 · 결과 대조':'자동 추정 · 일부 누락 가능'));
    root.append(head);
    const sides=row.teams.map((_,i)=>allocation(holders,i));
    const poses=(row.bodyMatches||[]).filter(m=>m.source!=='직접 선택').filter(m=>!m.equipped ||
      holders.some(h=>h.team===m.team && h.unit?.id===m.id && h.reason===(m.source||'기물 외형 추정')));
    const teams=row.teams.map((entries,side)=>{
      const visible=new Map(entries.filter(u=>!['기물 외형 추정','외형·마나·위치 추정','전용 장비 대조'].includes(u.source) ||
        poses.some(m=>m.team===side && m.id===u.id)).map(u=>[u.id,{...u}]));
      const extra=[];
      for (const h of holders.filter(h=>h.team===side && usable(h) && (h.items.length || h.manualStars || h.manualGear))) {
        if (!h.unit) continue;
        const uid=h.unit.id;
        const prev=visible.get(uid);
        const u={...prev,id:uid,stars:h.stars,source:h.reason,items:h.items.map(i=>i.id),entry:h.index};
        if (prev?.entry!=null) extra.push(u);
        else visible.set(uid,u);
      }
      return [...visible.values(),...extra];
    });
    const view=lineup(teams,gear,units,items,false,row.confirmed);
    const jump=index=>{
      const entry=root.querySelectorAll('.advice-entry')[index];
      if (!entry) return;
      entry.open=true;
      entry.querySelector('summary').focus({preventScroll:true});
      entry.scrollIntoView({block:'nearest'});
    };
    sides.forEach(({total,linked,unknown},i)=>{
      const team=view.children[i];
      const stats=team.querySelector('.advice-title small');
      const bodies=poses.filter(m=>m.team===i).length;
      if (bodies) stats.textContent+=' · 외형 추정 '+bodies+'명';
      const separate=holders.filter(h=>h.team===i && !usable(h)).reduce((n,h)=>n+core.fixedLoadout(h).items.length,0);
      if(total)stats.textContent+=' · 착용자 연결 '+linked+'/'+total+'개';
      if(separate)stats.textContent+=' · 위치 미확인 장비 '+separate+'개';
      if(!total && !separate)stats.textContent+=' · 장비 미감지';
      stats.title='교전 시작 때 확인한 고정 장비 중 착용자를 연결한 개수예요. 임시 장비와 보완 추정은 제외해요. 정답률과 다릅니다.';
      team.querySelectorAll('.recognized-tile').forEach(tile=>{
        if (tile.dataset.entry!=null) tile.onclick=()=>jump(Number(tile.dataset.entry));
      });
      if (!unknown.length) return;
      const pending=element('div','','unbound-items');
      pending.append(element('small','착용자 미확인'));
      for (const h of unknown) {
        const button=element('button','','unbound-rack');
        button.type='button';
        button.title=h.location+' · '+h.items.map(i=>i.name).join(', ')+' · 캡처 확인';
        button.setAttribute('aria-label',button.title);
        for (const item of h.items) button.append(item.icon?art(item.icon,item.name):element('small',item.name));
        button.onclick=()=>jump(h.index);
        pending.append(button);
      }
      team.append(pending);
    });
    root.append(view);
    if (poses.length && source?.image && row.gear?.aspect) {
      const detail=element('details','','body-evidence');
      const recovered=poses.filter(m=>m.frame).length;
      const after=recovered?' · 배너 후 '+recovered+'명':'';
      detail.append(element('summary','외형으로 찾은 기물 '+poses.length+'명'+after+' · 원본 확인'));
      detail.ontoggle=()=>{
        if (!detail.open || detail.childElementCount>1) return;
        const strip=element('div','','gear-compare');
        for (const m of poses) {
          const label=(m.team?'상대':'아군')+' · '+(units.get(m.id)?.label||'미확인');
          const crop=evidenceCrop(source,{...row.gear,x:m.x,y:m.y,frame:m.frame},label+(m.frame?' · 배너 후':''));
          if (crop) strip.append(crop);
        }
        if (recovered) detail.append(element('p','배너가 사라진 뒤 같은 교전에서 확인한 이름입니다. 이동했을 수 있어 시작 위치와 장비는 연결하지 않았습니다.','fine'));
        detail.append(strip,element('small','체력바 아래의 윤곽과 색을 대조한 추정입니다. 기물이 겹치면 잘못 연결될 수 있습니다.','fine'));
      };
      root.append(detail);
    }
    const tracked=holders.filter(h=>h.reason==='재대결 기물 추적' && h.witness && h.unit);
    if (tracked.length) {
      const matches=tracked.map(h=>h.unit.label+' ('+witnessStages(h)+')').join(', ');
      root.append(element('p','재대결 추정 · '+matches+' — 장비를 누르면 현재 교전과 같은 상대가 등장한 것으로 추정되는 장면을 비교할 수 있어요.','fine'));
    }
    const text=checked?'마지막 교전의 명단을 경기 결과와 대조했어요. 기물 위치와 장비 착용자는 다를 수 있어요.':
      '체력 막대는 아군 '+row.bars[0]+'개, 상대 '+row.bars[1]+'개를 감지했어요. 장비나 미확인 아이콘을 눌러 착용자를 확인하세요.';
    root.append(element('p',text,'fine'));
    if (row.recoveredFrom) root.append(element('p',
      '캡처 '+row.recoveredFrom+'에서 장비가 다 보이지 않아 같은 교전의 캡처 '+row.gear.capture+'로 다시 읽었습니다.','fine'));
    if (result.final?.own?.length) {
      const more=element('details','','advice-drawer final-lineup');
      more.append(element('summary','경기 종료 시점의 덱과 장비 보기'),
        element('p','마지막 교전들과 장비·기물이 일치하는 경기 결과입니다. 중간 라운드와 구성이나 착용자가 다를 수 있습니다.','fine'),
        lineup([result.final.own,result.final.opponent||[]],gear,units,items,true));
      root.append(more);
    }
  }

  // Row order can change after recognition. Only replay edits on a unique
  // match in the same capture. Item occurrences distinguish identical copies.
  // A correction follows a specific observation, never a grid index that
  // might be reassigned when a new recognizer or camera projection is loaded.
  function boardAnchors(observed) {
    const nearby=(a,b)=>!a.frame && !b.frame && a.team===b.team && Math.abs(a.x-b.x)*observed.aspect<.006 && Math.abs(a.y-b.y)<.006;
    const points=(observed.points||[]).filter(p=>core.openingPoint(p,observed));
    const extras=points.filter(p=>!observed.holders.some(h=>nearby(p,h))).map(p=>({...p,items:[]}));
    const anchors=observed.holders.concat(extras);
    function lookup(team,point) {
      if(!point)return -1;
      const target={...point,team};
      const index=anchors.findIndex(a=>nearby(a,target));
      if(index===-1 || !core.openingPoint(anchors[index],observed) ||
         anchors.some((a,i)=>i!==index && nearby(a,target)))return -1;
      return index;
    }
    return {anchors,lookup};
  }

  const independentNames=new Set(['교전 스킬 추정','최종 결과 대조','경기 결과','스킬·보유 기록',
    '승리·보유 기록','특성·보유 기록','특성 조합']);

  function correctedRow(row,anchors,lookup,changes,units) {
    if(!row)return row;
    const offset=row.gear?.holders?.length||0;
    const corrected=anchors.map((anchor,i)=>({anchor,i,id:changes[i]})).filter(c=>
      c.id && !c.anchor.later && lookup(c.anchor.team,c.anchor)===c.i);
    if(!corrected.length)return row;
    const keep=m=>m.frame || m.later || !changes[lookup(m.team,m)];
    const bodyMatches=(row.bodyMatches||[]).filter(keep);
    const positionMatches=(row.positionMatches||[]).filter(keep);
    const marks=[...(row.bodyMatches||[]),...(row.positionMatches||[])];
    const teams=row.teams.map((team,side)=>{
      // An item/appearance pass can add a name to the roster solely from
      // this marker. Rejecting it must not create a second, unplaced unit.
      const replaced=new Map();
      function reject(id,source){
        if(!replaced.has(id))replaced.set(id,new Set());
        if(source)replaced.get(id).add(source);
      }
      for(const {anchor,i,id} of corrected){
        if(anchor.team!==side)continue;
        if(i<offset && anchor.unitId && anchor.unitId!==id)reject(anchor.unitId,anchor.unitSource);
        for(const m of marks)if(!m.frame && !m.later && m.team===side && lookup(side,m)===i && m.id!==id)reject(m.id,m.source);
      }
      const supported=new Set(corrected.filter(c=>c.anchor.team===side).map(c=>c.id));
      for(const m of [...bodyMatches,...positionMatches])if(m.team===side)supported.add(m.id);
      for(const h of anchors)if(h.team===side && h.unitId && keep(h))supported.add(h.unitId);
      const result=team.filter(u=>{
        const sources=replaced.get(u.id);
        if(!sources || supported.has(u.id) || row.confirmed?.includes(side) || independentNames.has(u.source))return true;
        if(sources.size)return !sources.has(u.source);
        // Legacy appearance marks sometimes lack their own source label.
        return !/^(기물 외형 추정|외형·|전용 장비 대조|교전 간 외형·장비 대조)/.test(u.source);
      }).map(u=>({...u}));
      for(const {anchor,i,id} of corrected){
        if(anchor.team!==side || !units.has(id))continue;
        if(i>=offset)bodyMatches.push({team:side,x:anchor.x,y:anchor.y,id,source:'직접 선택',equipped:false});
        const found=result.find(u=>u.id===id);
        if(found)found.source='직접 선택';
        else result.push({id,source:'직접 선택'});
      }
      return result;
    });
    return {...row,teams,bodyMatches,positionMatches};
  }

  // Store only explicit equipment and rank choices. null means unknown or
  // unchanged, while [] means the user checked that no fixed items were worn.
  function validEquipment(ids,items) {
    if(!Array.isArray(ids) || ids.length>3 || !items)return false;
    const rules=typeof Gear19!=='undefined' ? Gear19 :
      typeof require==='function' ? require('./battle-items19.js') : null;
    if(!rules)return false;
    return ids.every((id,i)=>items.get(id)?.equipable && !rules.conflicts(ids.slice(0,i),id));
  }
  function validLoadout(load,units,items) {
    return load && (load.ids===null || validEquipment(load.ids,items)) &&
      (load.stars===null ? load.unit===null : [1,2,3,4].includes(load.stars) && units.has(load.unit)) &&
      (load.ids!==null || load.stars!==null);
  }

  // Mirror lineup_review.finish_items. Only an appended result item may
  // disappear without changing the two icons actually seen in this frame.
  function resultItem(h) {
    const [a,b,extra]=h.items;
    if(h.frame || h.later || h.items.length!==3 || !h.unitId || extra.fromResult!==true ||
       extra.similarity!==0 || extra.recovered || a.id===b.id || hasGloves(h))return null;
    return [a,b].every(m=>!m.fromResult && !m.recovered && typeof m.id==='string' && !m.id.includes('Component_') &&
      Number.isFinite(m.similarity) && m.similarity>=.76 && m.similarity<=1) ? extra : null;
  }

  function displayedHolders(anchors,lookup,observed,row,changes,{units,items,gear}) {
    const holders=[];
    const marks=[...(row?.bodyMatches||[]),...(row?.positionMatches||[])].filter(m=>core.openingPoint(m,observed));
    anchors.forEach((h,i)=>{
      const load=changes['load:'+i];
      const extra=i>=observed.holders.length;
      if(extra && !load && (row || !changes[i]))return;
      const manualGear=Array.isArray(load?.ids);
      // Catalogue lookup drops per-icon provenance. Check it while the raw
      // slot index is still available, keeping later racks editable as such.
      const heldItemIndices=[];
      if(!manualGear && core.openingPoint(h,observed)){
        const uncertainGlove=hasGloves(h) && h.items.some(m=>isGlove(m) && !core.openingPoint(m,observed));
        h.items.forEach((m,j)=>{
          if(uncertainGlove || !core.openingPoint(m,observed))heldItemIndices.push(j);
        });
      }
      const held=heldItemIndices.length>0;
      const excluded=h.items.some((m,j)=>!m.fromResult && changes[i+'-'+j]);
      // A newly added rack can inherit only one existing observation at
      // this exact marker. A later banner frame cannot identify a wearer.
      const direct=extra ? marks.filter(m=>lookup(m.team,m)===i) : [];
      const mark=direct.length===1 ? direct[0] : null;
      const unit=units.get(changes[i] ?? (excluded ? '' : h.unitId || mark?.id));
      const manualStars=Boolean(unit && load?.unit===unit.id && load.stars);
      if(extra && !manualGear && !manualStars && row)return;
      const team=row?.teams[h.team]||[];
      const named=unit ? team.filter(u=>u.id===unit.id) : [];
      const stars=manualStars ? load.stars : named.length===1 ? named[0].stars : undefined;
      const back=h.back ?? (h.team===0 && h.y>.41);
      const location=(h.team?'상대':back?'아군 후열':'아군 전열')+' '+(h.x<.46?'왼쪽':h.x>.54?'오른쪽':'중앙');
      // The result-only third item belongs to one end-board owner. A correction
      // to that name or either observed icon invalidates the supplement.
      const resultEligible=!manualGear && !excluded && !held && !!unit && unit.id===h.unitId &&
        row?.confirmed?.includes(h.team) && core.openingRack(h,observed) &&
        !!resultItem(h);
      const visible=manualGear?[]:h.items.filter((m,j)=>!heldItemIndices.includes(j) && !changes[i+'-'+j] && (!m.fromResult || resultEligible));
      const recovered=visible.filter(m=>m.recovered).map(m=>items.get(m.id)?.name).filter(Boolean);
      const fromResult=visible.filter(m=>m.fromResult).map(m=>items.get(m.id)?.name).filter(Boolean);
      const reason=(changes[i]==='?'?'이름 미확인으로 남김':changes[i]?'직접 선택':
        manualGear && unit?'장비 수정 · 착용자 추정':h.unitSource || mark?.source || '체력 막대')+
        (held?' · 다른 장면의 장비 제외':'')+
        (recovered.length?' · 아이콘 보완 추정 '+recovered.join(', '):'')+
        (fromResult.length?' · 최종 결과로 보완 '+fromResult.join(', '):'');
      const ids=manualGear ? load.ids : visible.map(m=>m.id);
      // Indices refer to visible catalogue entries, not the original order
      // before exclusions. A name or star edit does not verify the gear.
      const displayed=[], recoveredItemIndices=[];
      ids.forEach((id,j)=>{
        const item=items.get(id);
        if(!item)return;
        if(visible[j]?.recovered)recoveredItemIndices.push(displayed.length);
        displayed.push(item);
      });
      // resultItem validates that a supplement is always the final slot.
      const supplement=visible.at(-1);
      const resultItemIndex=supplement?.fromResult && items.get(supplement.id) ? displayed.length-1 : undefined;
      const opening=core.openingRack({...h,unit,manualName:!!changes[i],manualGear,manualStars},observed);
      holders.push({...h,back,unit,stars,anchorIndex:i,index:holders.length,reason,opening,manualName:!!changes[i],
        manualGear,manualStars,resultEligible,unknownEquipment:!manualGear && !ids.length,profile:gear.profiles?.[unit?.id],location,
        ...(held?{slotUnverified:true,heldItemIndices}:{}),
        ...(manualGear || excluded || held || changes[i] ? {witness:null,secondWitness:null,comparison:null,rearCheck:null}:{}),
        items:displayed,resultItemIndex,recoveredItemIndices:recoveredItemIndices.length?recoveredItemIndices:undefined});
    });
    return holders;
  }

  function bindEdits(holders, saved, units, items, gear) {
    // Count even an unreadable second strip at the same spot. It must not
    // make the other strip look like a uniquely identified correction.
    const points=holders.map(h=>JSON.stringify([h.team,h.x,h.y,h.frame||null]));
    const counts=new Map();
    for(const p of points)counts.set(p,(counts.get(p)||0)+1);
    const racks=holders.map((h,i)=>{
      const ids=h.items.map(m=>m.id);
      if (counts.get(points[i])!==1 || ![0,1].includes(h.team) || ![h.x,h.y].every(v=>Number.isFinite(v)&&v>=0&&v<=1) ||
          ids.some(id=>typeof id!=='string'||!id)) return null;
      // An opening rack can contain individual icons from other frames.
      // Scope corrections to those sources. A whole later rack already
      // has its own frame key and keeps its editable checkboxes.
      const opening=core.openingPoint(h,gear);
      const origins=h.items.map(m=>!opening || core.openingPoint(m,gear)?null:
        JSON.stringify([m.id,m.capture??null,m.frame||null,m.later||null,m.opening===false,!!m.recovered,!!m.fromResult]));
      const held=origins.filter(Boolean).sort();
      const key=values=>JSON.stringify([h.team,h.x,h.y,[...values].sort(),...(h.frame?[h.frame]:[]),
        ...(held.length?[held]:[])]);
      const extra=resultItem(h);
      if(h.items.some(m=>m.fromResult) && (!extra || !units.has(h.unitId)))return null;
      // The anchor must survive a reconstruction appearing *and* disappearing.
      // Never reduce an entirely inferred rack to an unrelated bare marker.
      const observed=h.items.filter(m=>!m.recovered && !m.fromResult).map(m=>m.id);
      if(ids.length && !observed.length)return null;
      // Count directly seen and reconstructed copies independently. Preserve
      // raw indices so an omission still addresses the right checkbox.
      const keys=h.items.map((m,j)=>JSON.stringify([m.id,h.items.slice(0,j)
        .filter((n,k)=>n.id===m.id && !!n.recovered===!!m.recovered && origins[k]===origins[j]).length]));
      const slots=keys.map((k,j)=>h.items[j].recovered || origins[j]?null:k);
      const recovered=keys.map((k,j)=>h.items[j].recovered && !origins[j]?k:null);
      return {anchor:key(observed),slots,recovered,observedCount:observed.length,
        result:extra && JSON.stringify([h.unitId,extra.id]),legacy:extra && key(ids)};
    });
    const changes={};
    const pendingResults=new Map();
    const pendingRecovered=new Map();
    const records=saved?.format===2&&Array.isArray(saved.records)?saved.records:[];
    const unmatched=records.slice();
    // A hidden inferred copy might not exist in the current reading. Check
    // its saved occurrence independently instead of accepting arbitrary keys.
    function validRecoveredSlot(key){
      if(typeof key!=='string' || key.length>256)return false;
      try{
        const [id,n]=JSON.parse(key);
        return typeof id==='string' && !!id && [0,1].includes(n) && JSON.stringify([id,n])===key;
      }catch{return false;}
    }
    racks.forEach((r,i)=>{
      if(!r)return;
      // Old full anchors are readable only while all three IDs still match.
      // Never guess whether a missing third icon was a real observation.
      const matches=records.filter(e=>e?.anchor===r.anchor ||
        (r.legacy && e?.anchor===r.legacy && e.observedTriple===undefined));
      if(matches.length!==1)return;
      const edit=matches[0];
      if(edit.unit!==null && edit.unit!=='?' && !units.has(edit.unit))return;
      const slots=r.result && edit.anchor!==r.legacy ? r.slots.slice(0,2) : r.slots;
      if(!Array.isArray(edit.omit)||!edit.omit.every(k=>typeof k==='string' && slots.includes(k)))return;
      if(edit.omitRecovered!==undefined && (!Array.isArray(edit.omitRecovered) ||
          !edit.omitRecovered.every(validRecoveredSlot) ||
          ![1,2].includes(r.observedCount)))return;
      if(edit.omitResult!==undefined && (typeof edit.omitResult!=='string' ||
          edit.omitResult.length>256 || r.observedCount!==2))return;
      if(edit.load!==undefined) {
        if(!validLoadout(edit.load,units,items))return;
        changes['load:'+i]=edit.load;
      }
      if(edit.unit)changes[i]=edit.unit;
      for(const slot of edit.omit)changes[i+'-'+r.slots.indexOf(slot)]=true;
      for(const slot of edit.omitRecovered||[]){
        const index=r.recovered.indexOf(slot);
        if(index>=0)changes[i+'-'+index]=true;
        else {
          if(!pendingRecovered.has(i))pendingRecovered.set(i,[]);
          pendingRecovered.get(i).push(slot);
        }
      }
      if(edit.omitResult){
        if(edit.omitResult===r.result)changes[i+'-2']=true;
        else pendingResults.set(i,edit.omitResult);
      }
      unmatched.splice(unmatched.indexOf(edit),1);
    });
    function snapshot(){
      const rows=[],replaced=new Set();
      let ambiguous=false;
      racks.forEach((r,i)=>{
        const unit=changes[i]||null;
        const omitted=holders[i].items.map((_,j)=>!!changes[i+'-'+j]);
        const load=changes['load:'+i];
        if(!unit&&!load&&!omitted.some(Boolean)&&!pendingResults.has(i)&&!pendingRecovered.has(i))return;
        if(load && !validLoadout(load,units,items)){ambiguous=true;return;}
        if(!r){ambiguous=true;return;}
        // A supplemented copy can have the same ID as a captured icon.
        // Its exclusion belongs only to this exact result owner and item.
        const omit=r.slots.filter((slot,j)=>slot && !(r.result && j===2) && omitted[j]);
        const omitRecovered=r.recovered.filter((slot,j)=>slot && omitted[j]).concat(pendingRecovered.get(i)||[]);
        const omitResult=r.result && omitted[2] ? r.result : pendingResults.get(i);
        rows.push({anchor:r.anchor,unit,omit,...(load ? {load} : {}),
          ...(omitRecovered.length ? {omitRecovered} : {}),
          ...(r.observedCount===3 ? {observedTriple:true} : {}),...(omitResult ? {omitResult} : {})});
        replaced.add(r.anchor);
      });
      const missing=unmatched.filter(e=>!replaced.has(e?.anchor));
      return {data:{format:2,records:rows.concat(missing)},ambiguous,skipped:missing.length};
    }
    function reset(i) {
      pendingResults.delete(i);
      pendingRecovered.delete(i);
      delete changes[i];
      delete changes['load:'+i];
      holders[i].items.forEach((_,j)=>delete changes[i+'-'+j]);
    }
    return {changes,snapshot,reset};
  }

  // Change only the two identities in one local write. The item observations,
  // manual equipment and omitted copies stay on the same health bars.
  function exchangeNames(anchors,changes,units,from,to) {
    const a=from.index,b=to.index;
    if(!Number.isInteger(a)||!Number.isInteger(b)||a===b||!anchors[a]||!anchors[b]||
       anchors[a].team!==anchors[b].team||!units.has(from.id)||from.id===to.id||
       (to.id!==''&&!units.has(to.id)))return null;
    const loadA=changes['load:'+a],loadB=changes['load:'+b];
    const keys=[a,b,'load:'+a,'load:'+b];
    const previous=keys.map(k=>changes[k]);
    const set=(key,value)=>{if(value)changes[key]=value;else delete changes[key];};
    function move(index,gear,incoming,id) {
      set(index,id||'?');
      const ids=gear?.ids??null;
      const stars=id && incoming?.unit===id ? incoming.stars : null;
      set('load:'+index,ids!==null || stars ? {ids,stars,unit:stars?id:null} : null);
    }
    move(a,loadA,loadB,to.id);
    move(b,loadB,loadA,from.id);
    const applied=keys.map(k=>changes[k]);
    return ()=>{
      if(keys.some((k,i)=>changes[k]!==applied[i]))return false;
      keys.forEach((k,i)=>set(k,previous[i]));
      return true;
    };
  }

  function editKeys(sourceKey,observed,frame) {
    const base=sourceKey && 'hexnote.gear.'+sourceKey+'.'+observed.version+'.';
    const key=base && base+observed.capture;
    const oldKey=key && key+'.racks.v2';
    return {key,oldKey,editKey:base && frame ? base+frame+'.racks.v3' : oldKey};
  }

  // Read only corrections already bound to the exact observation. Browsing
  // a summary must never migrate a legacy edit or change recognition totals.
  function reviewedWearers(targets,record,rows,frameOf,units,items,storage) {
    const done=new Set(), rounds=new Map();
    for(const target of targets){
      try{
        const {index,stage,capture,x,y,ids}=target;
        if(!rounds.has(index)){
          rounds.set(index,null);
          const matches=record.groups.filter(g=>g.index===index);
          const g=matches[0], row=rows[index], gear=row?.gear;
          if(matches.length!==1 || !gear || row.index!==index || row.stage!==g.stage ||
             g.error || g.reviewFailed || g.captureUnavailable || g.review?.viewBlocked)continue;
          const frame=frameOf(g,gear.capture);
          if(!frame)continue;
          const {editKey}=editKeys(record.id+'.'+index,gear,frame);
          const raw=(storage||localStorage).getItem(editKey);
          if(!raw)continue;
          const {anchors,lookup}=boardAnchors(gear);
          const {changes}=bindEdits(anchors,JSON.parse(raw),units,items,gear);
          rounds.set(index,{gear,lookup,changes,stage:g.stage});
        }
        const entry=rounds.get(index);
        if(!entry || entry.stage!==stage || entry.gear.capture!==capture)continue;
        const i=entry.lookup(1,{x,y}), h=entry.gear.holders[i];
        if(!h || h.frame || h.x!==x || h.y!==y || !core.openingRack(h,entry.gear) ||
            h.items.length!==ids.length || h.items.some((m,j)=>m.id!==ids[j]))continue;
        if(entry.changes[i])done.add(target);
      }catch{
        // Missing, unreadable or ambiguous edits remain in the review queue.
      }
    }
    return done;
  }

  function readEdits(storage,editKey,oldKey) {
    const saved=storage.getItem(editKey);
    if(saved!==null || editKey===oldKey)return JSON.parse(saved);
    // Earlier versions only recorded the capture number. On first read,
    // preserve the old data and bind its copy to one named frame only.
    const old=storage.getItem(oldKey);
    if(!old || storage.getItem(oldKey+'.frame'))return null;
    const prior=JSON.parse(old);
    if(prior?.format!==2 || !Array.isArray(prior.records) || !prior.records.length)return null;
    storage.setItem(editKey,old);
    storage.setItem(oldKey+'.frame',editKey);
    return prior;
  }

  // Check the peer without migrating or rewriting any prior correction.
  function peerEdited(key,gear,frame,storage) {
    if(!frame || !key || !gear)return true;
    try{
      const keys=editKeys(key,gear,frame);
      const get=k=>(storage||localStorage).getItem(k);
      const raw=get(keys.editKey);
      if(raw!=null){
        const saved=JSON.parse(raw);
        return saved?.format!==2 || !Array.isArray(saved.records) || saved.records.length!==0;
      }
      return !!(get(keys.oldKey) && !get(keys.oldKey+'.frame')) || Object.keys(JSON.parse(get(keys.key))||{}).length!==0;
    }catch{return true;}
  }

  // Validate the two stored observations, not just a matching stage or
  // champion name. Never create an identity, training vote or item link here.
  function checkedPair(row,peer,holder,items,hint,local=false) {
    if(!row?.gear || !peer?.gear || holder?.team!==1 || holder.unit || holder.manualName ||
        holder.manualGear || !Array.isArray(holder.items) || !holder.comparison ||
        !row.gear.version || !row.gear.patch ||
        row.gear.patch!==peer.gear.patch || row.gear.version!==peer.gear.version ||
        (hint && (hint.basis!=='공통 스킬·장비' || hint.peer!==peer.index)))return false;
    const ref=holder.comparison;
    if(![ref.currentMana,ref.openingMana].every(n=>Number.isInteger(n)&&n>=0&&n<=100) ||
        Math.abs(ref.currentMana-ref.openingMana)>4)return false;
    function rackAt(r,link){
      const gear=r.gear;
      if(!core.openingPoint(link,gear) || link.index!==r.index || link.stage!==r.stage ||
          link.capture!==gear.capture || link.aspect!==gear.aspect ||
          !Number.isFinite(gear.aspect) || gear.aspect<1.25 || gear.aspect>3.75 ||
          ![link.x,link.y].every(v=>Number.isFinite(v)&&v>=0&&v<=1) ||
          ![gear.holders,gear.points,r.teams?.[1],r.bodyMatches??[],r.positionMatches??[]].every(Array.isArray))return null;
      const at=p=>p?.team===1 && !p.frame && Math.abs(p.x-link.x)*gear.aspect<.006 && Math.abs(p.y-link.y)<.006;
      const racks=gear.holders.filter(at), points=gear.points.filter(at);
      const h=racks[0], spells=hint?r.teams[1].filter(u=>u?.id===hint.id):[];
      if(racks.length!==1 || points.length!==1 || h.x!==link.x || h.y!==link.y ||
          !core.openingPoint(h,gear) || !core.openingPoint(points[0],gear) ||
          !Array.isArray(h.items) || !h.items.length || h.items.length>3 ||
          h.items.some(m=>!items.has(m?.id) || m.id.endsWith('_Emblem')) || hasGloves(h))return null;
      const marks=[...(r.bodyMatches||[]),...(r.positionMatches||[])];
      if(r===row && (h.unitId || marks.some(at)))return null;
      if(hint && (h.unitId || spells.length!==1 || spells[0].source!=='교전 스킬 추정' ||
          gear.holders.some(a=>a?.team===1 && a.unitId===hint.id) ||
          marks.some(m=>m?.team===1 && (m.id===hint.id || at(m)))))return null;
      const ranks=[h.badge,points[0].badge,spells[0]?.stars].filter(v=>v!=null && v!==0);
      if(ranks.some(v=>![1,2,3,4].includes(v) || v!==ranks[0]))return null;
      const ids=h.items.filter(m=>core.openingPoint(m,gear) && !m.id.startsWith('DA_Component_') &&
        Number.isFinite(m.similarity) && m.similarity>=.76 && m.similarity<=1 && !m.fromResult && !m.recovered).map(m=>m.id);
      return {h,ids,rank:ranks[0]};
    }
    const other=rackAt(peer,ref), back=other?.h.comparison;
    if(!other)return false;
    // Only a two-way reference can support a caster hint. One-way pairs
    // can describe shared items, without showing the other wearer's name.
    if(hint && (!back || back.sharedItems!==ref.sharedItems || back.openingMana!==ref.currentMana ||
        back.currentMana!==ref.openingMana))return false;
    const here=rackAt(row,hint?back:{index:row.index,stage:row.stage,capture:row.gear.capture,
      aspect:row.gear.aspect,x:holder.x,y:holder.y});
    if(!here || here.h.comparison!==ref || (here.rank && other.rank && here.rank!==other.rank) ||
        holder.items.length!==here.h.items.length || holder.items.some((m,i)=>m.id!==here.h.items[i].id))return false;
    const common=[];
    for(const id of here.ids){
      const i=other.ids.indexOf(id);
      if(i>=0){other.ids.splice(i,1);common.push(id);}
    }
    return common.length>=(hint||local?1:2) && common.length===ref.sharedItems && common;
  }

  // A bar can be unique even when the perspective prevents assigning a hex.
  // Validate the original observation separately from the edited display.
  function openingMarker(team,piece,{observed,lookup,holders,review,row,source}){
    const {aspect,capture}=observed;
    const current=p=>p && p.opening!==false && !p.frame && !p.later && (p.capture==null || p.capture===capture);
    const valid=p=>current(p) && [p.x,p.y].every(v=>Number.isFinite(v) && v>=0 && v<=1);
    if(![0,1].includes(team) || !current(piece) || (piece.team!=null && piece.team!==team) ||
        !valid(piece.point) || !Number.isFinite(aspect) || aspect<1.25 || aspect>3.75 ||
        !Number.isInteger(capture) || capture<1 || !Array.isArray(observed.points) ||
        review.viewBlocked || source?.lessonHold)return;
    const index=lookup(team,piece.point);
    if(index<0)return;
    const near=p=>p?.team===team && !p.frame && Math.abs(p.x-piece.point.x)*aspect<.006 &&
      Math.abs(p.y-piece.point.y)<.006;
    // lookup checks for one anchor, not for two bars pointing at that anchor.
    const points=observed.points.filter(near), point=points[0];
    if(points.length!==1 || !valid(point) || lookup(team,point)!==index)return;
    const anchor=observed.holders[index], holder=holders[piece.entry];
    if(anchor){
      if(!Number.isInteger(piece.entry) || holder?.index!==piece.entry || holder.anchorIndex!==index ||
          !valid(anchor) || !valid(holder) || holder.team!==team || anchor.team!==team ||
          holder.x!==piece.point.x || holder.y!==piece.point.y || anchor.x!==holder.x || anchor.y!==holder.y ||
          ![piece.items,anchor.items,holder.items].every(Array.isArray) ||
          !anchor.items.length || anchor.items.length>3 || !anchor.items.every(current) ||
          piece.items.length!==holder.items.length || piece.items.some((id,i)=>id!==holder.items[i]?.id))return;
    }else if(!piece.row || piece.entry!=null || piece.items?.length)return;
    const views=review.perspectives;
    if((source?.archived && (!source.frameKey || !views?.length)) ||
        (source?.frameKey && !source.frameKey(capture)) ||
        (row?.stage && review.state?.stage && review.state.stage!==row.stage))return;
    if(views!=null && !Array.isArray(views))return;
    if(views?.length){
      const seen=views.filter(v=>v?.number===capture);
      if(seen.length!==1 || seen[0].view!=='내 실제 교전' ||
          (seen[0].visibleStage && seen[0].visibleStage!==(row?.stage || review.state?.stage)))return;
    }
    return {index,point,anchor,holder,views,current};
  }

  function editIndex(team,piece,ctx) {
    if(!piece?.point || piece.frame || piece.later)return -1;
    const {lookup,holders,changes}=ctx;
    if(piece.row){
      const index=lookup(team,piece.point);
      return piece.entry!=null && holders[piece.entry]?.anchorIndex!==index ? -1 : index;
    }
    // An unresolved identity at one bar is not editable. Independently
    // observed racks may share a projected hex, but never a correction.
    const separate=piece.overlappingBars===true && piece.row===null && piece.column===null;
    if(team!==1 || !piece.estimate || (!separate && ('row' in piece || 'column' in piece)))return -1;
    const marker=openingMarker(team,piece,ctx);
    if(!marker?.anchor || !marker.views?.length)return -1;
    const {index,anchor,holder}=marker;
    if(separate && (marker.point.x!==anchor.x || marker.point.y!==anchor.y))return -1;
    if(!core.openingRack(anchor,ctx.observed) || (holder.unit?.id||'')!==piece.unitId ||
        anchor.items.some(m=>typeof m.id!=='string' || !m.id.trim()) ||
        (anchor.items.some(m=>m.fromResult) && !resultItem(anchor)))return -1;
    const ids=changes['load:'+index]?.ids ?? anchor.items.filter((m,j)=>
      !changes[index+'-'+j] && (!m.fromResult || holder.resultEligible)).map(m=>m.id);
    return ids.length===piece.items.length && ids.every((id,j)=>piece.items[j]===id) ? index : -1;
  }

  function rackHints(team,piece,ctx){
    if(!piece || piece.unitId || piece.manualName || piece.gearConfirmed)return [];
    const marker=openingMarker(team,piece,ctx);
    if(!marker)return [];
    const {observed,holders,changes,units,row,source,archiveEvidence}=ctx;
    const {index,point,anchor,holder,views,current}=marker;
    if(changes[index] || changes['load:'+index])return [];
    if(anchor && (holder.unit || anchor.unitId || holder.manualName || holder.manualGear || holder.manualStars ||
        piece.items.length!==anchor.items.length ||
        piece.items.some((id,i)=>changes[index+'-'+i] || id!==anchor.items[i]?.id)))return [];
    const hints=Array.isArray(point.suggestions)?point.suggestions:[];
    const prior=team===1 && !hints.length && !point.bannerOverlap && Array.isArray(point.reviewCandidates)
      && point.reviewCandidates.length<=3 ? point.reviewCandidates : [];
    if(!hints.length && !prior.length)return [];
    const suggestions=[];
    if(prior.length && anchor && holder && views?.length && !Object.keys(changes).length &&
       Number.isInteger(anchor.openingMana) && anchor.openingMana>=0 && anchor.openingMana<=100){
      for(const id of new Set(prior)){
        if(!units.has(id) || holders.some(h=>h.team===team && h.unit?.id===id) ||
           row?.teams?.[team]?.some(u=>u.id===id) ||
           [row?.bodyMatches,row?.positionMatches].some(ms=>ms?.some(m=>m.team===team && m.id===id)))continue;
        const shared=observed.points.some(p=>p!==point && !p.frame && p.team===team &&
          Array.isArray(p.reviewCandidates) && p.reviewCandidates.includes(id));
        suggestions.push({id,basis:shared?'이전 명단·여러 칸 가능':'이전 명단·마나'});
      }
    }
    for(const hint of hints){
      if(!current(hint) || !units.has(hint.id) || typeof hint.basis!=='string' || !hint.basis.trim() ||
          suggestions.some(v=>v.id===hint.id))continue;
      const {id,basis,peer}=hint;
      if(peer==null){
        if(basis!=='공통 스킬·장비')suggestions.push({id,basis});
        continue;
      }
      const ref=holder?.comparison;
      if(!Number.isInteger(peer) || peer<1 || peer===row?.index || basis!=='공통 스킬·장비' ||
          !ref || ref.index!==peer || ref.frame || ref.later || !Number.isInteger(ref.capture) || ref.capture<1)continue;
      if(source?.archived===true){
        if(archiveEvidence?.(holder,hint))suggestions.push({id,basis,peer});
      }else{
        const direct=anchor?.items.filter(m=>!m.recovered && !m.fromResult &&
          (m.similarity==null || (Number.isFinite(m.similarity) && m.similarity>=.76 && m.similarity<=1)));
        if(!direct?.length || hasGloves(anchor) || direct.length<(ref.sharedItems??1) ||
           (ctx.localEvidence && !ctx.localEvidence(holder,hint)))continue;
        if(source?.image?.(ref.capture,peer))suggestions.push({id,basis,peer});
      }
    }
    return suggestions;
  }

  async function review(root,review,source) {
    root.textContent=source?.archived?'저장된 배치와 아이템을 불러오는 중…':'녹화 화면에서 기물과 장비 대조 중…';
    try {
      const result=await source?.recognize?.().catch(()=>null);
      const observed=result?.row?.gear || review.gear || await source?.read?.();
      if (!observed || (!result?.row && !observed.holders?.length && !observed.points?.length)) {
        root.textContent='아군 아이템을 식별할 근거가 부족해 배분 판단을 보류했습니다.';
        return;
      }
      const savedData=result?.dictionary;
      let ctx=await data().catch(error=>{if(!savedData)throw error;});
      if(savedData && (!ctx || ctx.roster.dataRevision!==savedData.roster.dataRevision ||
          ctx.gear.version!==observed.version || ctx.roster.patchAtSync!==observed.patch)){
        const {gear,roster}=savedData;
        ctx={roster,gear,units:new Map(roster.units.map(u=>[u.id,u])),
             items:new Map(gear.items.map(i=>[i.id,i]))};
      }
      const {units,items,gear,roster}=ctx;
      if (observed.version!==gear.version || observed.patch!==roster.patchAtSync) {
        root.textContent='기록 당시와 현재 장비 패치가 달라 아이템 비교를 보류했습니다.';
        return;
      }
      const frame=source?.frameKey?.(observed.capture);
      if(source?.frameKey && !frame){
        root.textContent='실제 교전 장면인지 확인할 수 없어 기물과 장비 표시를 보류했어요. 원본 캡처를 확인하세요.';
        return;
      }
      const {key,oldKey,editKey}=editKeys(source?.key,observed,frame);
      let saved, legacy=false, volatile=!editKey;
      try {
        if(editKey){
          const storage=source?.editStore||localStorage;
          saved=readEdits(storage,editKey,oldKey);
          legacy=!saved && Object.keys(JSON.parse(storage.getItem(key))||{}).length>0;
        }
      } catch {volatile=true;}
      const {anchors,lookup}=boardAnchors(observed);
      const {changes,snapshot,reset:resetRack}=bindEdits(anchors,saved,units,items,observed);
      let holders;
      const editContext=()=>({observed,lookup,holders,changes,units,review,row:result?.row,source,archiveEvidence,
        localEvidence:result?.localPeer?localEvidence:null});
      function exchange(team,from,to) {
        if(!from.row || !to.row)return null;
        const identify=piece=>({index:editIndex(team,piece,editContext()),id:piece.unitId});
        const revert=exchangeNames(anchors,changes,units,identify(from),identify(to));
        if(!revert)return null;
        function commit(){
          store();
          draw();
          return !volatile && !snapshot().ambiguous;
        }
        return {saved:commit(),undo:()=>revert() && commit()};
      }
      const hints=(team,piece)=>rackHints(team,piece,editContext());
      function editor(team,piece) {
        const index=editIndex(team,piece,editContext());
        if(index<0)return null;
        const key='load:'+index;
        const load=changes[key]||null;
        const suggestions=hints(team,piece);
        return {value:changes[index]||'', load, suggestions,
          setLoad(next) {
            if(next!==null && !validLoadout(next,units,items))return;
            if(next)changes[key]=next;
            else delete changes[key];
            store();
            draw();
            return !volatile && !snapshot().ambiguous;
          },
          apply(id) {
            if(id && id!=='?' && !units.has(id))return;
            if(id)changes[index]=id;
            else delete changes[index];
            store();
            draw();
            return !volatile && !snapshot().ambiguous;
          }
        };
      }
      function archiveEvidence(holder,hint){
        if(source?.archived!==true || volatile || legacy || !holder?.comparison || holder.unit ||
            Object.keys(changes).length)return false;
        return checkedPair(result?.row,result?.archivedPeer?.(holder.comparison),holder,items,hint);
      }
      function localEvidence(holder,hint){
        if(volatile || legacy || Object.keys(changes).length || !holder?.comparison)return false;
        return checkedPair(result.row,result.localPeer(holder.comparison),holder,items,hint,true);
      }
      function store(){
        if(!editKey)return;
        try {
          (source?.editStore||localStorage).setItem(editKey,JSON.stringify(snapshot().data));
          if(Object.keys(changes).length) source?.edited?.();
          volatile=false;
          legacy=false;
        } catch {volatile=true;}
      }
      function draw() {
        root.replaceChildren();
        const row=correctedRow(result?.row,anchors,lookup,changes,units);
        holders=displayedHolders(anchors,lookup,observed,row,changes,{units,items,gear});
        if(result?.localPeer)for(const h of holders){
          if(h.comparison && !h.unit)h.comparisonHeld=!localEvidence(h);
        }
        source?.onWearerEdits?.(units,items);
        source?.onFormation?.({row, holders, observed, gear, roster, units, items, editor, exchange, archiveEvidence,rackHints:hints});
        if (row) rosterEvidence(root,{...result,row},holders,gear,units,items,source);
        const priority=Object.keys(changes).length||holders.some(h=>hasGloves(h)||!usable(h)||h.slotUnverified||h.recoveredItemIndices?.length)?null:observed.priority;
        const plans=buildPlan(holders,items,priority);
        const title=element('div','','advice-title');
        title.append(element('h2','아이템 배분'),element('small',observed.patch+' 패치 · 캡처 '+observed.capture+' · 아이콘 추정'));
        root.append(title);
        const status=snapshot();
        const count=anchors.filter((h,i)=>changes[i]||changes['load:'+i]||h.items.some((_,j)=>changes[i+'-'+j])).length;
        if(count||legacy||status.skipped||volatile&&key){
          const notes=[];
          if(count)notes.push('직접 수정 '+count+'명 · '+(volatile||status.ambiguous?'일부는 현재 화면에만 적용':
            source?.editStore?'이 창을 닫거나 새로고침하면 수정이 초기화돼요':'이 기기에 저장됨'));
          if(legacy)notes.push('이전 버전의 수정은 장비 위치를 확인할 수 없어 적용하지 않았습니다. 원본을 보고 다시 지정해 주세요.');
          if(status.skipped)notes.push('위치나 장비가 달라진 수정 '+status.skipped+'건은 적용을 보류했습니다.');
          if(volatile&&key)notes.push('저장소를 사용할 수 없어 수정 내용이 유지되지 않을 수 있습니다.');
          const feedback=element('p',notes.join(' '),'fine gear-edits');
          feedback.setAttribute('role','status');
          root.append(feedback);
        }
        if (plans.length) root.append(planCard(plans[0],priority));
        else root.append(element('p','현재 확인된 장비만으로는 배분 변경을 권할 근거가 부족합니다. 기물 행을 열어 역할과 조합 후보를 확인하세요.','fine'));
        const entries=element('div','','advice-entries');
        holders.forEach(h=>{
          const i=h.anchorIndex;
          const box=element('details','','advice-entry');
          box.open=active===i;
          const head=element('summary');
          const image=source?.image?.(observed.capture,null,h.frame || undefined);
          if (image && observed.aspect) {
            const crop=element('span','','holder-crop');
            const x=h.x*observed.aspect*354, y=h.y*354;
            crop.style.backgroundImage='url("'+image+'")';
            crop.style.backgroundPosition=(22-x)+'px '+(-y+1)+'px';
            head.append(crop);
          }
          if (h.unit && gear.portraits?.[h.unit.id]) head.append(face(gear,h.unit));
          head.append(element('strong',h.unit?(h.team?'상대 · ':'아군 · ')+h.unit.label:h.location));
          if (h.unit) {
            const witness=h.witness && !changes[i]?' · '+witnessStages(h)+' 대조':'';
            head.append(element('span',h.reason+' · '+h.location+witness,'recognized-basis'));
          }
          const badges=element('span','','advice-icons');
          for (const item of h.items) badges.append(chip(item,isRoll(h,item)));
          head.append(badges,element('small','확인 ›'));
          if(!usable(h))head.append(element('small',h.frame?'추가 장면 · 시작 배치에서 제외':'위치 미확인 · 배치 조언에서 제외','recognized-basis'));
          box.append(head);
          const edit=element('div','','advice-edit');
          const select=element('select');
          select.setAttribute('aria-label',h.location+' 기물 지정');
          select.add(new Option('자동 · '+(units.get(h.unitId)?.label || h.location),''));
          select.add(new Option('이름 미확인으로 두기','?'));
          const changed=!!changes[i]||!!changes['load:'+i]||anchors[i].items.some((_,j)=>changes[i+'-'+j]);
          // Keep the board's evidence checks even when the wearer has no projected
          // hex or saved portrait. Reordering options must never select a name.
          const candidates=h.unit || changed ? [] : hints(h.team,{
            entry:h.index,point:{x:h.x,y:h.y},items:h.items.map(m=>m.id)
          }).slice(0,3);
          for(const {id,basis} of candidates){
            const option=new Option(units.get(id).label+' · 추정 후보 · '+basis,id);
            option.dataset.wearerHint='true';
            select.add(option);
          }
          for (const u of [...units.values()].sort((a,b)=>a.label.localeCompare(b.label,'ko'))) {
            if(!candidates.some(hint=>hint.id===u.id))select.add(new Option(u.label,u.id));
          }
          select.value=changes[i]||'';
          select.onchange=()=>{active=i; if(select.value) changes[i]=select.value;else delete changes[i];store();draw();};
          if(changed){
            head.insertBefore(element('span','수정됨','gear-edited'),badges);
            const reset=element('button','자동 인식으로 복원','gear-reset');
            reset.type='button';
            reset.onclick=()=>{
              resetRack(i);
              active=i;store();draw();
              root.querySelector('.advice-entry[open] select')?.focus({preventScroll:true});
            };
            edit.append(reset);
          }
          edit.append(select);
          if(h.manualGear)edit.append(element('small',h.items.length?'배치에서 장비 직접 수정':'장비 없음으로 확인'));
          else anchors[i].items.forEach((match,j)=>{
            const k=i+'-'+j, label=element('label','','check'), check=element('input');
            check.type='checkbox';
            const otherFrame=h.heldItemIndices?.includes(j);
            check.disabled=otherFrame || (!!match.fromResult && !h.resultEligible);
            check.checked=!check.disabled && !changes[k];
            check.onchange=()=>{active=i; if (check.checked) delete changes[k];else changes[k]=true;store();draw();};
            const origin=otherFrame?'장면 불일치 · 교전 장비에서 제외':match.fromResult?(check.disabled?'최종 결과 · 연결 보류':'최종 결과로 보완'):
              match.recovered?'아이콘 보완 추정':'화면에서 감지';
            label.append(check,document.createTextNode((items.get(match.id)?.name||'알 수 없음')+' · '+origin));
            edit.append(label);
          });
          if (source?.image && observed.aspect) {
            const inspect=element('div','','gear-compare');
            const show=()=>{
              if (!box.open || inspect.childElementCount) return;
              const here=evidenceCrop(source,{...observed,x:h.x,y:h.y,frame:h.frame},h.frame?'추가 장면':'현재 교전');
              if (here) {
                inspect.append(here);
                for (const ref of comparisonRefs(h)) {
                  const label=ref.sharedItems ? ' · 장비 '+ref.sharedItems+'개 일치' : h.team?' 재대결 후보':' 아군 배치 대조';
                  const mana=Number.isFinite(ref.openingMana)?' · 시작 마나 '+ref.openingMana+'%':'';
                  const there=evidenceCrop(source,ref.frame?{...ref,capture:observed.capture}:ref,ref.frame?(h.witness?.frame?'같은 교전 · 후속 장면':'같은 교전 · 배너 후'):ref.stage+label+mana);
                  if (there) {
                    inspect.append(there);
                    if(!h.unit)inspect.append(element('span',comparisonNote(ref.sharedItems)));
                  }
                }
              }
              if (h.unit && !changes[i]) {
                if(rearNote(h))inspect.append(element('span',rearNote(h)));
                if(h.reason==='교전 간 외형·장비 대조')
                  inspect.append(element('span','다른 교전에서 비슷한 외형과 장비를 찾았습니다. 같은 상대라는 뜻은 아닙니다.'));
                const stats=h.unit.stats;
                const mana=h.openingMana!=null?' · 화면 '+h.openingMana+'% / 기본 '+stats.startMana+'⁄'+stats.maxMana:'';
                inspect.append(element('span',h.unit.label+' · '+h.reason+mana));
              }
            };
            box.addEventListener('toggle',show);
            show();
            box.append(inspect);
          }
          box.append(edit,unitDetail(h,items));
          entries.append(box);
        });
        root.append(entries);
        if (plans.length>1) {
          const more=element('details','','advice-drawer');
          more.append(element('summary','다른 배분과 조건 비교 · '+(plans.length-1)));
          for (const plan of plans.slice(1)) more.append(planCard(plan,priority));
          root.append(more);
        }
        root.append(element('p','잘못 읽은 이름이나 아이템은 행을 열어 수정할 수 있습니다. 유사도는 정답 확률이 아닙니다. 위치는 이동 후일 수 있고, 가려진 장비는 누락될 수 있습니다.','fine'));
      }
      let active=-1;
      draw();
    } catch {root.textContent='아이템 근거를 불러오지 못했습니다. 경기가 끝난 뒤 다시 확인하세요.';}
  }
  return {data,drawTeam,roundPlan,review,boardComparison,comparisonRefs,rearNote,historyPanel,assess,buildPlan,picks,allocation,face,isRoll,bindEdits,boardAnchors,correctedRow,validEquipment,displayedHolders,exchangeNames,searchFilter,readEdits,rackHints,editIndex,reviewedWearers,peerEdited,checkedPair};
})();
if (typeof module!=='undefined') module.exports=GearAdvice;
