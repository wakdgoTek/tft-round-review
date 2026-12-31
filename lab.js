'use strict';

const Lab = (() => {
  const teamNames = ['내 덱', '상대 덱'];
  const statNames = {hp: '체력', ad: '공격력', as: '공격 속도', range: '사거리', armor: '방어력', mr: '마법 저항력', startMana: '시작 마나', maxMana: '최대 마나'};
  const itemKinds = {basic: '조합 재료', normal: '완성', radiant: '찬란한', artifact: '유물', emblem: '상징', support: '지원', spatula: '전략가', consumable: '소모품', misc: '특수'};
  const itemStats = {health: '체력', attackDamage: '공격력%', attackSpeed: '공격 속도%', abilityPower: '주문력', armor: '방어력', magicResist: '마법 저항력', mana: '마나', manaRegen: '마나 재생', critChance: '치명타%', omnivamp: '피해 흡혈%', damageAmp: '피해 증폭%', durability: '내구력%'};
  const format = new Intl.NumberFormat('ko-KR', {maximumFractionDigits: 2});
  const lookup = new Map();
  const itemLookup = new Map();
  let portraits = {};
  let portraitRoster = [];
  const localFaces = new Map();
  let profiles = {};
  let costFilter = '';
  const pages = {champ: 0, item: 0};
  function pageOf(entries, key, size) {
    const count = Math.max(1, Math.ceil(entries.length / size));
    pages[key] = Math.min(pages[key], count - 1);
    byId(key + '-prev').disabled = pages[key] === 0;
    byId(key + '-next').disabled = pages[key] >= count - 1;
    byId(key + '-page').textContent = (pages[key] + 1) + ' / ' + count;
    return entries.slice(pages[key] * size, (pages[key] + 1) * size);
  }
  function drawCosts() {
    const costs = [...new Set([...lookup.values()].map(unit => unit.cost).filter(Number.isFinite))].sort((a,b) => a-b);
    const buttons = ['', ...costs.map(String)].map(cost => {
      const button = element('button', cost || '전체');
      button.type = 'button';
      button.dataset.cost = cost;
      button.setAttribute('aria-label', cost ? cost + '코스트' : '모든 코스트');
      button.setAttribute('aria-pressed', String(cost === costFilter));
      button.addEventListener('click', () => {
        costFilter = cost;
        pages.champ = 0;
        drawCosts();
        drawOptions(byId('lab-unit').value);
        byId('cost-filter').querySelector('[aria-pressed="true"]').focus({preventScroll:true});
      });
      return button;
    });
    byId('cost-filter').replaceChildren(...buttons);
  }
  let itemVersion;
  let combatRevision = null, armoryRequest = 0;
  let draftItems = [];
  let dragSource;
  const boards = [new Map(), new Map()];
  let partial=false;
  let modifiers=[{},{}];
  const slotId = (row, column) => `${row}/${column}`;
  const percent = (value) => `${format.format(value * 100)}%`;
  let selected = {team: 0, row: 1, column: 1};
  let catalogData;
  let baseline;
  let lastResult;
  let refreshing = false;
  let ready = Promise.resolve();
  let armoryReady;
  const deckContext=()=>({season:catalogData?.set,units:lookup,items:itemLookup,portraits,portraitRoster,
    augments:Battle.augments,conflicts:Gear19.conflicts});
  function pack(state) {
    return {...state,boards:state.boards.map(t=>[...t.values()].sort(Battle.boardOrder))};
  }
  function captureDeck() {
    return {season:catalogData.set,patch:catalogData.patchAtSync,revision:simulationContext(catalogData),
      current:pack(snapshot()),base:baseline?pack(baseline.state):null};
  }
  function unpack(state){
    const valid=DeckCode.validate(state,deckContext());
    return {...valid,boards:valid.boards.map(t=>new Map(t.map(u=>[slotId(u.row,u.column),u])))};
  }
  function restoreDeck(data,undo) {
    if(data.season!==catalogData.set)throw Error('시즌이 변경되었습니다.');
    const current=unpack(data.current);
    const base=data.base?unpack(data.base):null;
    if(undo)checkpoint({...snapshot(),reference:baseline?.state||null});
    baseline=base?{state:base}:null;
    lastResult=null;
    byId('battle-results').hidden=true;
    applyState(current);
    updateBaseline();
    byId('lab-import').textContent=(data.patch!==catalogData.patchAtSync||data.revision&&data.revision!==simulationContext(catalogData))
      ? '이전 패치 배치입니다. 현재 패치 수치로 다시 계산합니다.'
      : (undo?'배치를 적용했습니다. 실행 취소로 이전 배치에 돌아갑니다.':'작업 중인 배치를 복원했습니다.');
  }
  const library=deckLibrary({context:deckContext,capture:captureDeck,restore:restoreDeck,
    experiment:deckStudy({capture:captureDeck,context:deckContext,restore:restoreDeck,
      sources:()=>({profiles,revision:ruleRevision(),valid:Set19.assess(catalogData,combatRevision).state==='ready'})})});

  function updateView(openLab) {
    selectAppView(openLab ? 'lab' : 'review');
  }

  function findUnit(id, name) {
    if (id) return lookup.get(id);
    const matches = [...lookup.values()].filter((unit) => unit.label === name || unit.name === name);
    return matches.length === 1 ? matches[0] : undefined;
  }

  function icon(url, css) {
    const image = element('img', '', css);
    image.alt = '';
    image.loading = 'lazy';
    image.draggable = false;
    const localUnit = localFaces.get(url);
    image.addEventListener('error', () => {
      if (!localUnit || localFaces.get(url) !== localUnit) {
        image.hidden = true;
        return;
      }
      const tile=GearAdvice.face({portraitRoster,portraits},localUnit);
      tile.classList.remove('advice-art');
      tile.classList.add(...image.classList);
      image.replaceWith(tile);
    });
    image.src = url;
    return image;
  }

  const history = [], redo = [];
  const pieceAt = slot => boards[slot.team].get(slotId(slot.row, slot.column));
  function snapshot() {
    return {boards: structuredClone(boards), modifiers:structuredClone(modifiers), selected: {...selected},partial,
      spells:byId('battle-spells').checked, traits:byId('battle-traits').checked};
  }
  function updateHistory() {
    byId('lab-undo').disabled = !history.length;
    byId('lab-redo').disabled = !redo.length;
    byId('battle-results').hidden = true;
  }
  function checkpoint(state=snapshot()) {
    library.changed();
    history.push(state);
    if (history.length > 40) history.shift();
    redo.length = 0;
    updateHistory();
  }
  function restore(from, to) {
    if (!from.length) return;
    const state = from.pop();
    const next=snapshot();
    if(Object.hasOwn(state,'reference')){
      next.reference=baseline?.state||null;
      baseline=state.reference?{state:state.reference}:null;
      updateBaseline();
    }
    to.push(next);
    applyState(state);
    library.changed();
    updateHistory();
    byId('lab-import').textContent = from === history ? '변경을 취소했습니다.' : '변경을 다시 적용했습니다.';
  }
  function equip(source, destination) {
    const item = itemLookup.get(source.item);
    const target = pieceAt(destination);
    const origin = source.team === undefined ? null : pieceAt(source);
    const message = byId('lab-import');
    if (!item?.equipable) { message.textContent = '도감에서만 볼 수 있는 아이템입니다.'; return; }
    if (!target?.id) { message.textContent = '배치된 챔피언 위에 아이템을 놓아 주세요.'; return; }
    if (origin === target || (source.team !== undefined && origin?.items?.[source.index] !== source.item)) return;
    if(Gear19.conflicts(target.items||[],source.item)) {message.textContent=target.items?.includes(source.item)?'이 아이템은 중복 장착할 수 없습니다.':'도적의 장갑은 혼자 3칸을 사용합니다. 기존 장비를 먼저 해제하세요.';return;}
    if (target.items?.length >= 3) { message.textContent = '장착 칸이 가득 찼습니다. 아이템을 우클릭해 해제하세요.'; return; }
    checkpoint();
    if (origin) {
      origin.items.splice(source.index, 1);
      delete origin.slotUnverified;
    }
    target.items = [...(target.items || []), source.item];
    delete target.slotUnverified;
    selectSlot(destination, true);
    message.textContent = lookup.get(target.id).label + ' · ' + item.name + (origin ? ' 이동' : ' 장착');
  }
  function bindItem(node, item, slot, index) {
    node.draggable = Boolean(item?.equipable);
    if (!node.draggable) return;
    node.addEventListener('dragstart', event => {
      event.stopPropagation();
      beginDrag(event, {item: item.id, ...slot, index});
    });
    node.addEventListener('dragend', endDrag);
  }
  function endDrag() {
    dragSource = null;
    byId('lab-boards').classList.remove('equipping');
    for (const cell of byId('lab-boards').querySelectorAll('.drag-target')) cell.classList.remove('drag-target');
  }
  function changeStars(value) {
    byId('lab-stars').value = String(value);
    const unit = pieceAt(selected);
    if (unit?.id && unit.id === byId('lab-unit').value && unit.stars !== value) {
      checkpoint();
      unit.stars = value;
      drawBoards();
      byId('lab-import').textContent = lookup.get(unit.id).label + ' · ' + value + '성 적용';
    }
    drawUnit();
  }
  byId('lab-undo').onclick = () => restore(history, redo);
  byId('lab-redo').onclick = () => restore(redo, history);
  document.addEventListener('keydown', event => {
    if (byId('lab-view').hidden || byId('deck-dialog').open || event.target.closest('input,textarea,select,[contenteditable]') || event.altKey) return;
    if (event.ctrlKey || event.metaKey) {
      if (event.key.toLowerCase() === 'z' || event.key.toLowerCase() === 'y') {
        event.preventDefault();
        byId(event.shiftKey || event.key.toLowerCase() === 'y' ? 'lab-redo' : 'lab-undo').click();
      }
    } else if (pieceAt(selected)?.id) {
      if (/^[1-4]$/.test(event.key)) changeStars(Number(event.key));
      if (event.key === 'Delete') byId('slot-clear').click();
    }
  });
  for (let level = 1; level <= 4; level++) {
    const rank = element('button', '★'.repeat(level));
    rank.type = 'button';
    rank.title = level + '성 적용 · 숫자 ' + level;
    rank.setAttribute('aria-label', level + '성');
    rank.onclick = () => changeStars(level);
    byId('rank-picker').append(rank);
  }

  function beginDrag(event, source) {
    dragSource = source;
    if (source.item) byId('lab-boards').classList.add('equipping');
    event.dataTransfer.effectAllowed = source.team === undefined ? 'copy' : 'move';
    event.dataTransfer.setData('text/plain', source.item ? 'tft-lab-item' : 'tft-lab-champion');
  }

  function placeUnit(source, destination) {
    const to = boards[destination.team];
    const toKey = slotId(destination.row, destination.column);
    if (source.team === undefined) {
      const {id, stars, items} = source;
      if (source.picker && to.get(toKey)?.id === id) return;
      checkpoint();
      to.set(toKey, {id, stars, items: [...items], row: destination.row, column: destination.column});
    } else {
      const from = boards[source.team];
      const fromKey = slotId(source.row, source.column);
      const unit = from.get(fromKey);
      if (!unit || (from === to && fromKey === toKey)) return;
      checkpoint();
      const displaced = to.get(toKey);
      if(from!==to) {
        delete unit.contract;
        if(displaced) delete displaced.contract;
      }
      from.delete(fromKey);
      if (displaced) from.set(fromKey, {...displaced, row: source.row, column: source.column});
      to.set(toKey, {...unit, row: destination.row, column: destination.column});
    }
    selectSlot(destination, source.picker === true);
    if (source.picker) {
      byId('lab-import').textContent = `${teamNames[destination.team]} ${destination.row}열 ${destination.column}칸에 ${lookup.get(source.id).label} 배치`;
    }
  }

  function combatSlots(board) {
    return [...board.values()].sort(Battle.boardOrder).map(slot=>({...slot,unit:lookup.get(slot.id),role:profiles[slot.id]?.role,
      equipment:(slot.items||[]).map(id=>itemLookup.get(id)).filter(Boolean)}));
  }

  function simulationInput() {
    const teams=boards.map(combatSlots);
    if(teams.flat().some(s=>!s.stars||!s.unit||!s.unit.stats.hp||s.unit.stats.ad===null||!s.unit.stats.as))
      throw new Error('미확인 기물이나 별 등급을 먼저 확인해 주세요.');
    if(teams.flat().some(s=>(s.items||[]).length!==s.equipment.length))
      throw new Error('현재 패치에서 읽지 못한 장비가 있어요. 도감 로딩 후 다시 시도하거나 해당 장비를 해제해 주세요.');
    return [...teams,byId('battle-spells').checked,{
      traits:byId('battle-traits').checked,choices:modifiers,revision:ruleRevision(),context:simulationContext(catalogData)
    }];
  }

  // Compare one move on demand. Rebuilding the board discards the preview,
  // including scheduled work and handlers for the previous equipment.
  function transferPanel(root,suggestion) {
    if(!ruleRevision()||boards[0].size<2)return;
    const own=combatSlots(boards[0]);
    const label=s=>s.unit.label+' '+s.stars+'성 · '+s.row+'열 '+s.column+'칸';
    const same=(s,t)=>s.row===t?.row&&s.column===t?.column;
    const options=[];
    own.forEach((slot,from)=>{
      if(!slot.unit||!slot.stars||slot.equipment.length!==(slot.items||[]).length)return;
      slot.equipment.forEach((item,index)=>{
        const targets=Battle.transferTargets(own,from,index).filter(i=>own[i].stars);
        if(!targets.length)return;
        const suggested=suggestion?.item===item.id && same(slot,suggestion.from)?
          targets.find(i=>same(own[i],suggestion.to)):undefined;
        options.push({from,index,item,targets,suggested});
      });
    });
    if(!options.length)return;
    const panel=element('section','','transfer-panel');
    const bar=element('div','','transfer-bar');
    const source=element('select'),dest=element('select');
    source.setAttribute('aria-label','이동할 내 장비와 착용자');
    dest.setAttribute('aria-label','장비를 받을 내 기물');
    options.forEach(({from,item,index},i)=>source.add(new Option(item.name+' · '+label(own[from])+' · '+(index+1)+'번',String(i))));
    const suggested=options.findIndex(o=>o.suggested!==undefined);
    const current=options.findIndex(o=>selected.team===0&&same(own[o.from],selected));
    source.selectedIndex=suggested>=0?suggested:Math.max(0,current);
    const heading=element('strong','장비 이동 실험');
    const badge=element('div','','transfer-icon'),face=element('div','','transfer-icon');
    const run=element('button','이동 전후 비교','secondary');
    run.type='button';
    const output=element('div','','transfer-output');
    output.setAttribute('aria-live','polite');
    panel.setAttribute('aria-label','장비 이동 실험');
    bar.append(heading,badge,source,element('b','→'),face,dest,run);
    panel.append(bar,output);
    root.append(panel);
    let epoch=0;
    const selectedOption=()=>options[source.selectedIndex];
    function reset(){
      epoch++;
      output.replaceChildren();
      const target=own[Number(dest.value)];
      const suggested=selectedOption().suggested===Number(dest.value);
      heading.textContent=suggested?'코치 제안 실험':'장비 이동 실험';
      face.replaceChildren();
      if(portraits[target.id])face.append(icon(portraits[target.id],'sim-face'));
      run.disabled=!boards[1].size;
      run.textContent=run.disabled?'상대 배치 필요':'20전씩 비교';
      run.title='현재 배치와 이동한 배치를 같은 상대에게 각 20회 실험합니다. 기준과 배치는 유지됩니다.';
    }
    source.onchange=()=>{
      const {item,targets,suggested}=selectedOption();
      badge.replaceChildren();
      if(item.icon)badge.append(icon(item.icon,'sim-gear'));
      dest.replaceChildren();
      for(const i of targets)dest.add(new Option(label(own[i]),String(i)));
      if(suggested!==undefined)dest.value=String(suggested);
      reset();
    };
    dest.onchange=reset;
    source.onchange();
    run.onclick=()=>{
      const {item,from,index}=selectedOption(),to=Number(dest.value);
      const ticket=++epoch;
      const live=()=>ticket===epoch&&panel.isConnected;
      run.disabled=true;
      output.replaceChildren(element('small','현재 배치와 이동한 배치를 비교하고 있습니다…'));
      setTimeout(()=>{
        if(!live())return;
        try{
          const trial=Battle.transferTrial(...simulationInput(),{from,to,index,id:item.id});
          const apply=element('button','이동 적용','secondary');
          apply.type='button';
          apply.onclick=()=>{
            if(!live())return;
            const pos=s=>({team:0,row:s.row,column:s.column});
            equip({...pos(own[from]),index,item:item.id},pos(own[to]));
            byId('lab-undo').focus({preventScroll:true});
          };
          showTransfer(output,trial,apply);
        }catch(err){output.replaceChildren(element('p',err.message,'fine'));}
        finally{run.disabled=false;}
      },0);
    };
  }

  function showTransfer(output,trial,apply){
    const {before,after,gained,lost}=trial;
    const score=s=>s.wins+'승 '+s.losses+'패 '+s.draws+'무';
    const summary=element('div','','transfer-score');
    summary.append(element('strong',score(before)+' → '+score(after)),
      element('span','새로 이긴 전투 '+gained+'회 · 놓친 승리 '+lost+'회'),apply);
    const rows=element('div','','transfer-rows');
    const n=x=>format.format(Math.round(x*10)/10);
    for(const [i,a] of trial.actors.entries()){
      const row=element('div','','transfer-row');
      const actor=element('strong',(i?'받는 ':'주는 ')+lookup.get(a.id).label+' · '+a.row+'열 '+a.column+'칸');
      if(portraits[a.id])actor.prepend(icon(portraits[a.id],'sim-face'));
      row.append(actor);
      for(const [key,text] of [['survived','생존 횟수'],['dealt','평균 피해'],['casts','평균 시전'],['healed','평균 회복'],['blocked','평균 흡수']]){
        const metric=element('span');
        metric.append(element('small',text),element('b',n(a.before[key])+' → '+n(a.after[key])));
        row.append(metric);
      }
      rows.append(row);
    }
    const strip=element('div','','transfer-pairs');
    const outcomes=['승','패','무'];
    const labels=[];
    trial.outcomes.forEach(([from,to],i)=>{
      const gain=to===0,loss=from===0;
      const state=from===to?'same':gain?'gain':loss?'loss':'draw';
      const cell=element('span',from===to?outcomes[to]:outcomes[from]+'→'+outcomes[to],state);
      cell.title=(i+1)+'전 · 이동 전 '+outcomes[from]+' · 이동 후 '+outcomes[to];
      labels.push(cell.title);
      strip.append(cell);
    });
    strip.setAttribute('role','img');
    strip.setAttribute('aria-label',labels.join(', '));
    const delta=Math.round(trial.hpDelta*10)/10;
    const hint=element('small','평균 아군 잔여 체력 '+(delta>0?'+':'')+n(delta)+'%p · 같은 상대와 각 '+trial.trials+'전 · 무는 시간 종료 또는 동시 전멸 · 이동 적용 전까지 배치와 저장한 기준을 유지합니다.');
    output.replaceChildren(summary,strip,rows,hint);
  }

  function traitChips(summary,compact=false) {
    const strip=element('div','','sim-traits');
    const active=summary.filter(t=>t.tier);
    const shown=compact ? (active.length?active:summary.slice(0,3)) : summary;
    for(const t of shown) {
      const count=t.count+(t.next?'/'+t.next:'')+(t.name==='K/DA'?'성':'');
      const chip=element('span',t.name+' '+count+(t.tier&&t.effect==='단계만 계산'?' · 단계만':t.inactiveReason?' · '+t.inactiveReason:t.postcombat?' · 집계':''),t.tier?'active':'');
      if(t.effect==='단계만 계산'||t.inactiveReason) chip.classList.add('unmodeled');
      if(t.postcombat&&!t.inactiveReason)chip.classList.add('postcombat');
      chip.title=t.tier?t.effect:'다음 단계까지 '+(t.next-t.count)+(t.name==='K/DA'?'성':'명');
      strip.append(chip);
    }
    return strip;
  }

  function classicPanel(box,heading,p,result,enemy) {
    const n=value=>format.format(value);
    const rules=Set19.classic,base=rules.amp[p.tier-1],a=p.avg;
    heading.append(element('span','클래식 · 매료'),element('strong','평균 누적 '+n(a.seconds)+'초'),
      element('span','종료 시 피해 증폭 +'+n(base+a.gain)+'%'));
    box.append(heading,element('p','기본 '+base+'% + 매료 보너스 평균 '+n(a.gain)+'%p · 전투별 보너스 '+n(p.min)+'~'+n(p.max)+'%p'));
    box.append(element('p','여러 적의 매료 시간을 합산해 '+rules.interval+'초마다 피해 증폭이 '+rules.ampPerStep+'%p씩 오른다고 가정합니다. 같은 적의 겹친 시간은 한 번만 셉니다.'));
    let explanation='매료된 적의 물리·마법 피해가 '+n(100*rules.penalty)+'% 감소합니다.';
    if(p.tier>=2)explanation+=' 매료 상태로 평균 '+n(a.kills)+'명 사망 · 장미로 실제 회복한 체력 '+n(a.healing);
    box.append(element('p',explanation));
    if(p.tier===3)box.append(element('p','사망 시 '+n(100*rules.recruit)+'%로 대기석 합류 · 평균 '+n(a.expected)+'명 예상 · 모의전투에는 미반영'));
    const timeline=element('div','','charm-chart');
    const limit=result.exampleSeconds;
    const head=element('div','','charm-band');
    head.append(element('strong','첫 전투 매료 구간'),element('span','0초 → '+n(limit)+'초'),element('span','합계'));
    timeline.append(head);
    const hint=element('p','막대에 마우스를 올리거나 Tab 키로 선택하면 매료한 기물과 시간을 볼 수 있습니다.','charm-hint');
    hint.setAttribute('aria-live','polite');
    const original=hint.textContent;
    for(const [i,target] of result.example[enemy].entries()) {
      if(!target.charmLog?.length)continue;
      const band=element('div','','charm-band');
      const unit=result.average[enemy][i];
      const name=element('span',target.name);
      name.title=unit.row+'열 '+unit.column+'칸에서 시작';
      if(portraits[unit.id])name.prepend(icon(portraits[unit.id],'sim-face'));
      const track=element('div','','charm-track');
      let total=0;
      for(const part of target.charmLog){
        const block=element('span','',part.passive?'passive':'direct');
        const text=part.source+' → '+target.name+' · '+n(part.from)+'~'+n(part.to)+'초';
        block.style.left=100*part.from/limit+'%';
        block.style.width=100*(part.to-part.from)/limit+'%';
        block.title=text;
        total+=part.to-part.from;
        track.append(block);
      }
      const text=Array.from(track.children,el=>el.title).join(' / ');
      track.tabIndex=0;
      track.setAttribute('role','img');
      track.setAttribute('aria-label',text);
      track.onfocus=()=>{hint.textContent=text;};
      track.onmouseover=event=>{hint.textContent=event.target.title||text;};
      track.onmouseleave=track.onblur=()=>{hint.textContent=original;};
      band.append(name,track,element('b',n(total)+'초'));
      timeline.append(band);
    }
    if(timeline.children.length>1)box.append(timeline,hint);
    else box.append(element('p','첫 전투에 기록된 매료 지속 구간이 없습니다.'));
    box.append(element('p','분홍색은 직접 매료, 보라색은 블라디미르의 지속 효과입니다. 0.25초마다 생존한 적을 기록해 즉시 처치된 적은 구간이 없을 수 있습니다.','fine'));
  }

  function traitProgress(card,progress,trials,result,enemy) {
    const number=n=>format.format(Math.round(n*10)/10);
    for(const [key,p] of Object.entries(progress)) {
      const isHype=key==='hype';
      const box=element('details','','sim-progress '+key);
      const heading=element('summary');
      if(key==='classic'){
        classicPanel(box,heading,p,result,enemy);
        card.append(box);
        continue;
      }
      if(key==='mix'){
        const {fields,boost,full,shared,budget,left}=p;
        const gold=n=>format.format(Math.round(n*100)/100);
        heading.append(element('span','일류 비트 · '+mixNames[fields.mixMode]),element('strong',(budget-left)+'/'+budget+' dB'+(boost>1?' ×1.5':'')),
          element('span',fields.mixGold?'기대 골드 +'+gold(p.avg.gain)+'G':'다른 아군 50%'));
        box.append(heading);
        for(const [name,v] of [['멤버',full],['다른 아군',shared]]) {
          const applied=Set19.mixer.channels.filter(k=>fields[k]).map(k=>mixLabels[k]+' +'+mixAmount(v[k])+'%');
          box.append(element('p',name+' · '+(applied.join(' · ')||'배분 없음')));
        }
        if(fields.mixGold)box.append(
          element('p','평균 처치 · 멤버 '+number(p.avg.members)+'명 · 다른 아군 '+number(p.avg.others)+'명 · 성공 시 '+p.avg.payout+'G'),
          element('p','한 번 이상 획득할 확률 약 '+number(p.avg.atLeastOne*100)+'% · 처치마다 독립적으로 추첨한다고 가정합니다.'),
          element('p','분신과 도움은 제외하고 마지막 타격만 셉니다. 예상 골드는 전투에 쓰거나 다음 판에 누적하지 않습니다.'));
        card.append(box);
        continue;
      }
      if(key==='bling'){
        const a=p.avg;
        const sign=a.gain>0?'+':'';
        heading.append(element('span','True Damage '+p.side+'면'),element('strong','평균 블링 '+sign+number(a.gain)),
          element('span',number(p.start)+' → '+number(p.start+a.gain)));
        if(a.gain<0)box.classList.add('negative');
        box.append(heading);
        if(p.side==='A'){
          box.append(element('p','팀 처치 '+number(a.kills)+'명으로 평균 +'+number(a.killGain)+' · 승리 보너스 평균 +'+number(a.winGain)),
            element('p','분신을 뺀 팀 처치 기준 추정치입니다. 아칼리 A면 골드는 수치가 확인되지 않아 제외합니다.'));
        }else{
          box.append(element('p','패배 시 22 + 이전 '+p.losses+'연패 × 4 · 승리 시 보유량의 10% 차감'),
            element('p','플레이어 체력 평균 +'+number(a.playerHp)+' · 경험치 +'+number(a.xp)+' · 전투 결과에는 미반영'));
          if(p.freestyle!==undefined)box.append(element('p','프리스타일 · 기존 '+p.freestyle+'/4 · 이번 전투 평균 '+number(a.assists)+'회 관여 · 회복량에 +'+number(a.extra)+' 포함'));
        }
        box.append(element('p','블링 변동 '+number(p.min)+' ~ '+number(p.max)+' · 프리즘·보상 교환 제외 · 자동 누적 안 됨'));
        card.append(box);
        continue;
      }
      heading.append(element('span',isHype?'하이퍼팝 열광':'8비트 점수'),element('strong','예상 평균 +'+number(p.avg.gain)));
      if(isHype) heading.append(element('span',number(p.start)+' → '+number(p.start+p.avg.gain)));
      else heading.append(element('span',p.goal?number(p.goal)+'점 도달 '+p.reached+'/'+trials:'마지막 목표 달성'));
      box.append(heading);
      const calc=isHype
        ? '(성급 '+number(p.avg.stars)+' + 처치 관여 '+number(p.avg.assists)+') × '+number(p.factor)+' + 바람잡이 '+number(p.avg.extra)
        : '팀 피해 '+number(p.avg.raw)+' + 미스 포츈 추가 점수 '+number(p.avg.bonus)+' · 전투 후 평균 '+number(p.start+p.avg.gain)+'점';
      box.append(element('p',calc),element('p','예상 증가량 '+number(p.min)+' ~ '+number(p.max)+' · 체력 피해만 집계 · 다음 전투에 자동 누적되지 않음'));
      if(isHype)box.append(element('p','한 적에게 여러 번 피해를 줘도 처치 관여는 기물당 한 번입니다. 티모를 배치하면 기물별로 가한 피해와 받은 피해를 각각 2,500 단위로 셉니다.'));
      card.append(box);
    }
  }

  // The editor and report both project the same two 4x7 boards used by the simulator.
  function rangeButton(item,a,side,result) {
    const radius=Gear19.radius(item.id);
    const start=Battle.position(side,a.row,a.column);
    const roster=new Map();
    let count=0;
    result.average.forEach((team,i)=>{
      for(const unit of team){
        const cell=Battle.position(i,unit.row,unit.column);
        const near=Battle.distance(start,cell)<=radius;
        roster.set(cell.y+'/'+cell.x,{unit,i,near});
        if(i!==side&&near)count++;
      }
    });
    const box=element('div','','gear-zone');
    const toggle=element('button','시작 범위 '+radius+'칸 · 상대 '+count+'명 ▾');
    toggle.type='button';
    toggle.setAttribute('aria-label',a.name+' · '+item.name+' 시작 범위');
    toggle.setAttribute('aria-expanded','false');
    const view=element('div','','gear-map');
    view.hidden=true;
    box.append(toggle,view);
    toggle.onclick=()=>{
      view.hidden=!view.hidden;
      toggle.setAttribute('aria-expanded',String(!view.hidden));
      toggle.textContent='시작 범위 '+radius+'칸 · 상대 '+count+'명 '+(view.hidden?'▾':'▴');
      if(view.hidden||view.children.length)return;
      const board=element('div','','cast-map');
      const caption=element('div');
      const targets=[];
      for(let y=0;y<8;y++){
        const strip=element('div');
        for(let x=0;x<7;x++){
          const tile=element('span','','cast-hex');
          const entry=roster.get(y+'/'+x);
          const near=Battle.distance(start,{x,y})<=radius;
          if(near)tile.classList.add('zone');
          if(entry){
            const {unit,i}=entry;
            tile.title=teamNames[i]+' · '+unit.name;
            const face=element('b',unit.name.slice(0,2));
            if(portraits[unit.id])face.append(icon(portraits[unit.id],'cast-face'));
            if(unit===a)tile.classList.add('casting');
            else if(i!==side&&near){
              tile.classList.add('struck');
              targets.push(unit.name);
            }else tile.classList.add(i?'foe':'ally');
            tile.append(face);
          }
          strip.append(tile);
        }
        board.append(strip);
      }
      caption.append(element('strong',item.name),element('p','보라색은 착용자, 주황색은 범위 안의 상대입니다.'),
        element('p',targets.join(' · ')||'범위 안의 상대가 없습니다.'),
        element('small','전투 전 배치입니다. 이동하거나 효과가 발동할 때 대상이 달라질 수 있습니다.'));
      view.append(board,caption);
    };
    return box;
  }

  function equipmentReport(team,actorLabel,result,side) {
    const panel=element('details','','sim-explain gear-report');
    const all=team.flatMap(a=>a.items);
    const skipped=all.filter(i=>i.status==='base').length;
    const used=all.filter(i=>i.status==='active'||i.status==='trait').length;
    const title=element('summary','장비 효과 · 고유 효과·특성 반영 '+used+'개');
    if(skipped)title.append(element('b','일부 제외 '+skipped+'개'));
    panel.append(title);
    for(const a of team) {
      if(!a.items.length)continue;
      const row=element('div','','gear-actor');
      const head=element('div','','gear-owner');
      head.append(actorLabel(a),element('small',a.row+'열 '+a.column+'칸'));
      row.append(head);
      const list=element('div');
      for(const info of a.items) {
        const item=itemLookup.get(info.id);
        const line=element('div','','gear-entry '+info.status);
        if(item?.icon)line.append(icon(item.icon,'sim-gear'));
        line.append(element('span',item?.name||info.id),element('b',info.text));
        line.title=item?.passive||info.text;
        list.append(line);
        if(info.status==='active'&&item&&Gear19.radius(info.id))list.append(rangeButton(item,a,side,result));
      }
      if(a.ignoredItems)list.append(element('b','장갑과 함께 읽힌 장비 '+a.ignoredItems+'개는 임시 장비로 보고 제외했습니다.','sim-warning'));
      const measured=[];
      for(const [k,label] of [['gearMana','추가 마나'],['gearBlocked','보호막 흡수'],['gunHeal','총검 회복'],['gearDamage','장비 피해'],['sparkTime','파쇄 범위'],['shroudTime','파열 범위']])
        if(a[k]>0)measured.push(label+' '+format.format(a[k])+(k.endsWith('Time')?'초':''));
      if(measured.length)list.append(element('strong',measured.join(' · '),'gear-values'));
      row.append(list);
      panel.append(row);
    }
    panel.append(element('p','20회 평균입니다. 추가 마나는 고유 효과로 얻어 마나통에 들어간 양만 셉니다. 장비 피해·흡수·회복은 전체 수치에 포함됩니다.','fine'));
    if(all.some(i=>i.status==='active'&&Gear19.radius(i.id)))panel.append(element('p','파쇄·파열 범위 시간은 전투 중 범위에 들어온 적별 시간을 합산합니다. 2명이 1초씩 들어오면 2초입니다.','fine'));
    return panel;
  }

  function scoreCards(result) {
    const grid=element('div','','sim-grid');
    const peak=Math.max(1,...result.average.flat().map(a=>a.dealt));
    result.average.forEach((team,i)=>{
      const card=element('section','','sim-card');
      card.append(element('h3',teamNames[i]+' · 20회 평균'));
      if(result.traits[i].length) card.append(traitChips(result.traits[i],true));
      traitProgress(card,result.progress[i],result.trials,result,1-i);
      const labels=element('div','','sim-actor sim-labels');
      for(const label of ['기물','총 피해','스킬 피해','회복','흡수','시전']) labels.append(element('span',label));
      card.append(labels);
      function actorLabel(a) {
        const name=element('span',a.name);
        if(a.id===Set19.idolId)name.classList.add('sim-idol-label');
        if(portraits[a.id] && result.valid) {
          const face=GearAdvice.face({portraitRoster,portraits},lookup.get(a.id));
          face.classList.add('sim-face');
          name.prepend(face);
        }
        return name;
      }
      for(const a of [...team].sort((a,b)=>b.dealt-a.dealt)) {
        const row=element('div','','sim-actor');
        row.append(actorLabel(a));
        for(const n of [a.dealt,a.spellDamage,a.healed,a.blocked,a.casts]) {
          row.append(element('span',format.format(Math.round(n*10)/10)));
        }
        row.style.setProperty('--amount',a.dealt/peak*100+'%');
        card.append(row);
      }
      if(result.choices[i].gifts){
        const mode=result.choices[i].gifts;
        const box=element('details','','sim-explain gift-log');
        const n=x=>format.format(Math.round(10*x)/10);
        const total=team.reduce((sum,a)=>sum+a.giftHealing,0);
        box.append(element('summary','Ionic Spark · '+Set19.giftModes[mode]+' · 선물 회복 '+n(total)));
        if(mode!=='off'){
          for(const a of team){
            const pulses=a.counters.find(c=>c.key==='giftPulses');
            if(!pulses)continue;
            const stacks=(mode==='stack'?pulses.total:pulses.active)/result.trials;
            const extra=a.giftStat?(a.giftStat==='adScale'?'공격력':'주문력')+' +'+n(100*Set19.gifts.power*stacks)+'%':'';
            const line=element('div','','gift-line');
            line.append(actorLabel(a),element('span',n(pulses.total/result.trials)+'회'),element('span','회복 '+n(a.giftHealing)),
              element('span','공속 +'+n(100*Set19.gifts.speed*stacks)+'%'),element('span',extra));
            box.append(line);
          }
          box.append(element('p','20전 평균 · 4초마다 살아 있는 멤버에게 최대 체력 2% 회복과 공속 7%를 적용하고 5명부터 역할에 따라 공격력 또는 주문력 25%를 더한다고 가정합니다.','fine'));
        }
        box.append(element('p','전투 밖 보상과 10명 무대 난입은 제외합니다. 보드 아래에서 선물 중첩 가정을 바꿀 수 있습니다.','fine'));
        card.append(box);
      }
      if(result.choices[i].missiles!==undefined){
        const row=element('div','','edm-score');
        const shots=team.flatMap(a=>a.counters).filter(c=>c.key==='missileHits').reduce((sum,c)=>sum+c.total,0);
        row.append(element('strong','징크스'),element('span','시전당 '+result.choices[i].missiles+'발 가정'),
          element('span','전투당 평균 '+format.format(shots/result.trials)+'발 적중'),element('small','공속별 발사 수 미제공'));
        card.append(row);
      }
      if(result.spells && result.choices[i].edmLoss!==undefined) {
        const edm=element('div','','edm-score');
        const total=k=>format.format(Math.round(team.reduce((sum,a)=>sum+a[k],0)*10)/10);
        edm.append(element('strong','EDM'),element('span','잭스 광선 피해 '+total('beamDamage')),element('span','바이 스킬 회복 '+total('viHealing')),
          element('small','관통당 '+result.choices[i].edmLoss+'% 감소 가정'));
        card.append(edm);
      }
      if(team.some(a=>a.items.length))card.append(equipmentReport(team,actorLabel,result,i));
      const health=element('details','','sim-explain sim-health');
      health.append(element('summary','기물별 생존 · 회복 효율'));
      const legend=element('div','','sim-actor sim-labels');
      for(const text of ['기물','생존','종료 체력','실제 회복','초과 회복','효율']) legend.append(element('span',text));
      health.append(legend);
      const rounded=n=>format.format(Math.round(n));
      for(const a of [...team].sort((x,y)=>y.survived-x.survived||y.healed-x.healed)) {
        const line=element('div','','sim-actor');
        const pool=a.healed+a.overheal;
        const end=element('span',rounded(a.hp));
        end.title='종료 시 평균 최대 체력 '+rounded(a.maxHp);
        line.append(actorLabel(a),element('span',a.survived+'/'+result.trials),end,
          element('span',rounded(a.healed)),element('span',rounded(a.overheal)),element('span',pool?Math.round(100*a.healed/pool)+'%':'—'));
        line.style.setProperty('--amount',a.survived/result.trials*100+'%');
        health.append(line);
      }
      health.append(element('p','막대는 생존한 전투 비율입니다. 종료 체력은 사망 시 0으로 셉니다. 회복 효율은 치유 감소 적용 후 아군과 자신에게 준 회복량 중 실제로 채운 비율입니다.','fine'));
      const list=result.traits[i].filter(t=>t.tier);
      const examples=result.example[i].filter(a=>a.interactions.length);
      if(list.length||examples.length) {
        const details=element('details','','sim-explain');
        details.append(element('summary',list.length?'활성 특성 '+list.length+'개 · 적용 내역':'스킬 적용 내역'));
        for(const t of list) details.append(element('p',t.name+' '+t.count+' · '+t.effect));
        if(examples.length) {
          details.append(element('h4','첫 전투에서 발동한 효과와 조건'));
          for(const a of examples) details.append(element('p',a.name+' · '+a.interactions.join(' / ')));
        }
        card.append(details);
      }
      const measured=team.filter(a=>a.counters.length);
      if(measured.length){
        const panel=element('details','','sim-explain sim-counters');
        panel.append(element('summary','스킬·특성·장비 발동 통계 · '+measured.length+'기물'));
        const keys=element('div','','counter-row counter-head');
        for(const title of ['기물','효과','발동한 전투','평균 횟수'])keys.append(element('span',title));
        panel.append(keys);
        for(const actor of measured)for(const c of actor.counters){
          const row=element('div','','counter-row');
          const name=actorLabel(actor);
          name.title=actor.name+' · '+actor.row+'열 '+actor.column+'칸';
          const count=element('span',c.active+' / '+result.trials,'counter-count');
          count.style.setProperty('--share',100*c.active/result.trials+'%');
          row.append(name,element('span',c.label),count,element('strong',format.format(c.total/result.trials)+'회'));
          panel.append(row);
        }
        panel.append(element('p','발동이 없던 전투도 평균에 포함합니다. 적중 횟수는 맞은 적마다 셉니다. 기본 공격에 붙는 효과나 자동 시전은 마나를 쓰지 않아도 발동할 수 있습니다.','fine'));
        card.append(panel);
      }
      card.append(health);
      grid.append(card);
    });
    return grid;
  }

  const rockStages={2:'2스테이지',3:'3스테이지',4:'4스테이지',5:'5스테이지',6:'6스테이지 이상'};
  const choiceLists={fragments:Set19.fragmentModes,dashRange:Set19.moveRanges,blinkRange:Set19.moveRanges,gifts:Set19.giftModes,missiles:Set19.missileCounts,edmLoss:Set19.edmLosses,rockStage:rockStages,band:Set19.bands,side:Set19.recordSides,indie:Set19.indieForms};
  const mixLabels = {mixHp:'체력',mixAd:'공격력',mixAp:'주문력',mixGold:'골드 확률'};
  const choiceNames={takedowns:'비에고 · 누적 처치 관여',fragments:'아펠리오스 · 분열탄 가정',dashRange:'그웬 · 돌진 거리 가정',blinkRange:'오로라 · 점멸 거리 가정',gifts:'Ionic Spark · 선물 가정',missiles:'징크스 · 시전당 발사 수 가정',edmLoss:'잭스 · 관통당 감소 가정',rockStage:'락 스테이지',idol:'지옥의 우상',mixMode:'일류 비트',mixStage:'골드 스테이지',...mixLabels,bling:'전투 전 블링',losses:'직전 B면 연패',freestyle:'아칼리 처치 관여',hype:'전투 전 열광',score:'전투 전 8비트 점수',band:'소나 · 참여 밴드',side:'True Damage 레코드',favorite1:'HEARTSTEEL 최애 1',favorite2:'HEARTSTEEL 최애 2',recordKills:'전투 전 계약 처치',clone1:'라칸 분신 1',clone2:'라칸 분신 2',indie:'세라핀 · 누적 3성 승급',instruments:'작곡가 악기',spotlight:'스포트라이트',beach1:'비치 팝 악기 1',beach2:'비치 팝 악기 2'};
  Battle.augmentKeys.forEach((key,i)=>choiceNames[key]='증강 '+(i+1));
  function choiceLabel(key,value) {
    if(Battle.augmentKeys.includes(key))return Battle.augments[value]?.[0]||'없음';
    if(value===undefined) return '비활성';
    if(key==='mixMode')return mixNames[value];
    if(key==='mixStage')return value===5?'5 이후':'2~4';
    if(key.startsWith('mix'))return value+' dB';
    if(key==='losses')return value+'연패';
    if(key==='freestyle')return value+'/4';
    if(key==='hype'||key==='score'||key==='bling')return format.format(value);
    if(key==='recordKills') return value+'회 · 체력 +'+format.format(value*Set19.record.hp);
    if(choiceLists[key]) return choiceLists[key][value];
    if(key.startsWith('favorite'))return value ? lookup.get(value)?.label||value : '미지정';
    if((key.startsWith('clone')||key==='idol')&&!value) return '배치 안 함';
    if(key==='instruments') return value+'개';
    return value ? value.replace('/','열 ')+'칸' : '미지정';
  }
  function moveSummon(source,coord) {
    const pos=slotId(coord.row,coord.column);
    const choices=modifiers[coord.team];
    if(source.team!==coord.team || pieceAt(coord) || Object.values(choices).includes(pos)) {
      byId('lab-import').textContent='소환물은 같은 팀의 비어 있는 칸으로 옮겨 주세요.';
      return;
    }
    checkpoint();
    choices[source.summon]=pos;
    drawBoards();
    byId('lab-import').textContent=choiceNames[source.summon]+' · '+choiceLabel(source.summon,pos)+' 이동';
  }
  function historyField(team,key,value,hint) {
    const history=element('label',choiceNames[key],'sim-history');
    const field=element('input'),limit=Set19.historyLimits[key];
    field.type='number';
    field.min='0';
    field.max=String(limit);
    field.value=String(value);
    field.dataset.choice=key;
    field.setAttribute('aria-label',teamNames[team]+' '+choiceNames[key]);
    const note=element('span',hint(value));
    field.onchange=()=>{
      const n=field.valueAsNumber;
      if(!Number.isInteger(n)||n<0||n>limit) {
        field.value=String(modifiers[team][key]??value);
        byId('lab-import').textContent=choiceNames[key]+' · 0~'+format.format(limit)+' 사이 정수를 입력해 주세요.';
        return;
      }
      if(n===modifiers[team][key])return;
      checkpoint();
      modifiers[team][key]=n;
      note.textContent=hint(n);
    };
    history.append(field,note);
    return history;
  }
  // Contracts follow their champion through moves and swaps, unlike stage effects tied to tiles.
  function contractControls(controls,team,board,kills) {
    const box=element('div','','sim-record');
    const history=historyField(team,'recordKills',kills,n=>'체력 +'+format.format(n*Set19.record.hp));
    const artists=element('div','','sim-artists');
    artists.setAttribute('role','group');
    artists.setAttribute('aria-label',teamNames[team]+' 계약 아티스트 선택');
    artists.append(element('span','계약 선택 · 피해 증폭 +5%'));
    for(const slot of [...board.values()].sort(Battle.boardOrder)) {
      const unit=lookup.get(slot.id);
      if(!unit||!slot.stars)continue;
      const button=element('button','','record-artist');
      button.type='button';
      button.title=unit.label+' · '+slot.row+'열 '+slot.column+'칸 · 계약 전환';
      button.setAttribute('aria-label',teamNames[team]+' '+button.title);
      button.setAttribute('aria-pressed',String(!!slot.contract));
      button.dataset.pos=slotId(slot.row,slot.column);
      if(portraits[slot.id])button.append(icon(portraits[slot.id],'sim-face'));
      button.append(element('span',[...unit.label].slice(0,2).join('')));
      button.onclick=()=>{
        checkpoint();
        slot.contract=!slot.contract;
        drawBoards();
        byId('lab-boards').children[team].querySelector('.record-artist[data-pos="'+button.dataset.pos+'"]')?.focus({preventScroll:true});
      };
      artists.append(button);
    }
    box.append(history,artists);
    controls.append(box);
  }
  const mixNames = {balanced:'균형',attack:'공격력',magic:'주문력',economy:'경제',manual:'직접 조절'};
  const mixAmount = n=>format.format(Math.round(n*1000)/1000);
  function mixerControls(controls,team,initial) {
    const mixer=Set19.mixer;
    const box=element('div','','beat-mixer');
    box.setAttribute('role','group');
    box.setAttribute('aria-label',teamNames[team]+' 일류 비트 믹서');
    const top=element('div','','beat-top');
    const budget=element('strong');
    budget.setAttribute('aria-live','polite');
    const stage=element('select');
    stage.dataset.choice='mixStage';
    stage.setAttribute('aria-label',teamNames[team]+' 골드 스테이지');
    stage.add(new Option('2~4 스테이지','2'));
    stage.add(new Option('5 스테이지 이후','5'));
    const modes=element('div','','beat-modes');
    const grid=element('div','','beat-faders');
    const inputs={},outputs={},buttons={};
    let current=initial,origin=null;
    function display(next) {
      current=next;
      const {fields,boost,budget:total,left,full,shared}=next;
      budget.textContent=(total-left)+'/'+total+' dB'+(boost>1?' ×1.5':'')+(left?' · 남음 '+left:'');
      budget.classList.toggle('partial',left>0);
      stage.value=String(fields.mixStage);
      stage.disabled=!fields.mixGold;
      for(const [k,button] of Object.entries(buttons))button.setAttribute('aria-pressed',String(k===fields.mixMode));
      for(const k of mixer.channels){
        inputs[k].value=String(fields[k]);
        inputs[k].setAttribute('aria-valuetext',fields[k]+' dB · 멤버 '+mixAmount(full[k])+'% · 다른 아군 '+mixAmount(shared[k])+'%');
        outputs[k].textContent=fields[k]+' dB · '+mixAmount(full[k])+'%';
        outputs[k].title='다른 아군 '+mixAmount(shared[k])+'%';
      }
    }
    function commit(next) {
      if(Object.keys(next.fields).every(k=>current.fields[k]===next.fields[k]))return;
      checkpoint();
      Object.assign(modifiers[team],next.fields);
      display(next);
    }
    stage.onchange=()=>commit(mixer.resolve(current.tier,{...current.fields,mixStage:Number(stage.value)}));
    for(const mode of [...mixer.presets,'clear']) {
      const button=element('button',mode==='clear'?'비우기':mixNames[mode]);
      button.type='button';
      button.dataset.mix=mode;
      button.onclick=()=>commit(mixer.resolve(current.tier,{mixMode:mode==='clear'?'manual':mode,mixStage:current.fields.mixStage}));
      buttons[mode]=button;
      modes.append(button);
    }
    for(const key of mixer.channels) {
      const label=element('label','','beat-track '+key);
      const input=element('input');
      input.type='range';
      input.min='0';
      input.max=String(mixer.limit);
      input.step='1';
      input.dataset.choice=key;
      input.setAttribute('aria-label',teamNames[team]+' '+mixLabels[key]+' 데시벨');
      input.oninput=()=>{
        if(!origin){origin=current;checkpoint();}
        const next=mixer.adjust(origin,key,input.valueAsNumber);
        Object.assign(modifiers[team],next.fields);
        library.changed();
        display(next);
      };
      input.onchange=input.onblur=input.onpointercancel=()=>{origin=null;};
      inputs[key]=input;
      outputs[key]=element('span');
      label.append(element('b',mixLabels[key]),outputs[key],input);
      grid.append(label);
    }
    top.append(element('b','일류 비트'),budget,stage);
    box.append(top,modes,grid,element('small','다른 아군은 50% 적용 · dB 부족 시 가장 높은 항목에서 차감'));
    display(initial);
    controls.append(box);
  }
  const settingsOpen = [false,false];
  function augmentControls(team,placed) {
    const chosen=modifiers[team];
    const active=Battle.augmentKeys.map(k=>chosen[k]).filter(Boolean);
    const panel=element('details','','augment-controls');
    panel.append(element('summary','전투 증강　'+active.length+'/3　'+active.map(id=>Battle.augments[id][0]).join(' · ')));
    const front=placed.filter(s=>s.row<=2).length;
    panel.append(element('small','전방 1~2열 '+front+'명 · 전투 효과만 계산 · 미지원 증강과 보상 제외'));
    for(const key of Battle.augmentKeys){
      const label=element('label',choiceNames[key]);
      const field=element('select');
      field.setAttribute('aria-label',teamNames[team]+' '+choiceNames[key]);
      field.dataset.augment=key;
      field.add(new Option('없음',''));
      for(const [id,[name]] of Object.entries(Battle.augments).sort((a,b)=>a[1][0].localeCompare(b[1][0],'ko'))){
        const option=new Option(name,id);
        option.disabled=active.includes(id) && chosen[key]!==id;
        field.add(option);
      }
      field.value=chosen[key]||'';
      field.onchange=()=>{
        checkpoint();
        if(field.value)chosen[key]=field.value;
        else delete chosen[key];
        drawBoards();
        const next=byId('lab-boards').children[team].querySelector('.augment-controls');
        if(next){next.open=true;next.querySelector('[data-augment="'+key+'"]').focus({preventScroll:true});}
      };
      label.append(field);
      if(field.value){
        const hits=Battle.augmentTargets(placed,team,field.value);
        const affected=placed.filter((s,i)=>hits[i]);
        const scope=!affected.length?'조건 미충족':field.value==='DA_ArcaneViktory'?'적 전체':
          affected.length===placed.length?'아군 전체':affected.map(s=>s.unit.label).join(' · ');
        label.append(element('small',scope+'　|　'+Battle.augments[field.value][1]));
      }
      panel.append(label);
    }
    return panel;
  }

  function traitControls(side,team,board,{choices,copies,artists,mix,idol}) {
    const controls=element('div','','sim-controls');
    if(mix)mixerControls(controls,team,mix);
    for(const [key,value] of Object.entries(choices)) {
      if(key.startsWith('mix'))continue;
      if(key==='takedowns'){
        controls.append(historyField(team,key,value,n=>'검 '+(10+Math.floor(n/8))+'개'));
        continue;
      }
      if(key==='bling'||key==='losses'||key==='freestyle'){
        const hint=n=>key==='losses'?'패배 시 +'+Set19.trueDamage.onLoss(n):key==='freestyle'?'체력 +1까지 '+(Set19.trueDamage.assistsPerHeal-n)+'회':
          choices.side==='B'?'승리 시 −'+format.format(-Set19.trueDamage.onWin(n)):'보유량';
        controls.append(historyField(team,key,value,hint));
        continue;
      }
      if(key==='score'||key==='hype'){
        const kobuko=[...board.values()].some(s=>s.id==='DA_Kobuko19');
        const note=n=>key==='score'
          ?(Set19.nextScore(n)?'다음 목표 '+format.format(Set19.nextScore(n)):'목표 달성')
          :(kobuko?'코부코 체력 +'+format.format(Set19.kobukoHealth(n)):'');
        controls.append(historyField(team,key,value,note));
        continue;
      }
      if(key==='recordKills') {
        contractControls(controls,team,board,value);
        continue;
      }
      const label=element('label',choiceNames[key]);
      const select=element('select');
      select.dataset.choice=key;
      select.setAttribute('aria-label',teamNames[team]+' '+choiceNames[key]);
      if(choiceLists[key]) {
        for(const [id,name] of Object.entries(choiceLists[key]))select.add(new Option(name,id));
      } else if(key.startsWith('favorite')) {
        const other=choices[key==='favorite1'?'favorite2':'favorite1'];
        select.add(new Option('미지정',''));
        for(const artist of artists) {
          if(artist.id===other)continue;
          const option=new Option(artist.label,artist.id);
          option.title=artist.text;
          select.add(option);
        }
      } else if(key==='instruments') {
        for(let n=0;n<=5;n++) select.add(new Option(n+'개',String(n)));
      } else {
        select.add(new Option(choiceLabel(key,''),''));
        for(let row=1;row<=4;row++) for(let col=1;col<=7;col++) {
          const pos=slotId(row,col),placed=board.get(pos);
          if(key==='spotlight'?!placed?.id:placed||Object.entries(choices).some(([other,v])=>other!==key&&v===pos)) continue;
          const unit=lookup.get(placed?.id);
          select.add(new Option(choiceLabel(key,pos)+(unit?' · '+unit.label:''),pos));
        }
        if(value) {
          const [r,c]=value.split('/').map(Number);
          const cell=side.querySelectorAll('.lab-cell')[(r-1)*7+c-1];
          cell.classList.add('stage-effect');
          cell.setAttribute('aria-label',cell.getAttribute('aria-label')+' · '+choiceNames[key]);
          cell.title+=' · '+choiceNames[key];
          if(key==='idol') {
            cell.classList.add('sim-idol');
            cell.querySelector('.cell-label').textContent='우상';
            cell.title='지옥의 우상 · 락 별 합계 '+idol.idol.stars+' · 기본 체력 '+format.format(idol.unit.stats.hp)+' · 빈칸으로 드래그';
            cell.setAttribute('aria-label',teamNames[team]+' '+choiceLabel(key,value)+' '+cell.title);
            cell.draggable=true;
            cell.addEventListener('dragstart',event=>beginDrag(event,{team,summon:key}));
          } else if(key.startsWith('clone')) {
            const copy=copies.find(s=>s.cloneNumber===Number(key.at(-1)));
            const image=portraits[copy.unit.id];
            if(image) cell.prepend(icon(image,'board-portrait'));
            cell.classList.add('sim-clone');
            cell.querySelector('.cell-label').textContent='분신'+copy.cloneNumber;
            cell.title=choiceNames[key]+' · '+copy.stars+'성 · 체력 50% · 피해 30% · 빈칸으로 드래그';
            if(copy.equipment.length) cell.title+=' · '+copy.equipment.map(item=>item.name).join(', ');
            cell.setAttribute('aria-label',teamNames[team]+' '+choiceLabel(key,value)+' '+cell.title);
            cell.draggable=true;
            cell.addEventListener('dragstart',event=>beginDrag(event,{team,summon:key}));
          } else if(key!=='spotlight')cell.querySelector('.cell-label').textContent='♫'+key.at(-1);
        }
      }
      select.value=String(value);
      select.onchange=()=>{
        checkpoint();
        modifiers[team][key]=(key==='instruments'||key==='rockStage')?Number(select.value):select.value;
        drawBoards();
        byId('lab-boards').children[team].querySelector('[data-choice="'+key+'"]')?.focus({preventScroll:true});
      };
      label.append(select);
      if(key==='fragments')label.append(element('small','가까운 적 최대 3명에게 발사 · 착탄점에서 방사형 관통 가정','favorite-effect'));
      if(key==='blinkRange')label.append(element('small','대상에서 멀어지는 빈칸에서 발사 후 즉시 복귀','favorite-effect'));
      if(key==='dashRange')label.append(element('small','첫 대상과 새 대상에 한 번씩 접근 · 인접하면 정지','favorite-effect'));
      if(key==='gifts')label.append(element('small','4초마다 생존 멤버 전원 · 중첩 여부 미제공','favorite-effect'));
      if(key==='missiles'){
        label.append(element('small','공속별 발사 수 미제공 · 실험값','favorite-effect'));
      }
      if(key==='edmLoss'){
        label.append(element('small','감소율 미제공 · 실험값','favorite-effect'));
      }
      if(key.startsWith('favorite')&&value) {
        const hint=element('small','','favorite-effect');
        if(portraits[value])hint.append(icon(portraits[value],'sim-face'));
        hint.append(document.createTextNode(artists.find(a=>a.id===value).text));
        label.append(hint);
        label.classList.add('has-favorite');
      }
      controls.append(label);
    }
    if(choices.idol!==undefined){
      const detail=element('div','','sim-idol-detail');
      if(idol){
        const {tier,stars}=idol.idol;
        const tooltip='별은 같은 기물 중 가장 높은 등급만 셉니다. 처음에는 4스테이지로 가정합니다.';
        const text=element('strong','락 ★'+stars+' · 기본 체력 '+format.format(idol.unit.stats.hp));
        text.title=tooltip;
        detail.append(text,element('span',['세 번째 공격에 강타','피해 비례 회복','회복 · 관통 광선','회복 · 광선 · 탄환'][tier-1]));
      }else detail.append(element('span','우상이 빠졌습니다. 소환하려면 빈칸을 선택하세요.'));
      controls.append(detail);
    }
    if(!controls.childElementCount)return;
    const fold=element('details','','lab-settings');
    fold.open=settingsOpen[team];
    const labels=Object.keys(choices).filter(k=>!k.startsWith('mix')||k==='mixMode').map(k=>choiceNames[k]).filter(Boolean);
    const header=element('summary','전투 설정');
    header.append(element('small',labels.join(' · ') || '스킬과 특성'));
    header.title=labels.join(' · ');
    fold.addEventListener('toggle',()=>{ if(fold.isConnected)settingsOpen[team]=fold.open; });
    fold.append(header,controls);
    side.append(fold);
  }

  function drawBoards() {
    const area = byId('lab-boards');
    area.replaceChildren();
    boards.forEach((board, team) => {
      const side = element('section', '', team ? 'board opponent' : 'board');
      const heading = element('h3', teamNames[team]);
      const slots = [...board.values()].filter(unit => unit.id);
      heading.append(element('small', slots.length + '기물 · 아이템 ' + slots.reduce((n,u) => n + (u.items?.length || 0), 0)));
      const flip = element('button', '↔ 좌우 반전', 'flip-board');
      flip.type = 'button';
      flip.disabled = !board.size;
      flip.setAttribute('aria-label', teamNames[team] + ' 좌우 반전');
      flip.onclick = () => {
        checkpoint();
        for(const key of ['spotlight','beach1','beach2','clone1','clone2','idol']) {
          const pos=modifiers[team][key];
          if(pos) modifiers[team][key]=pos[0]+'/'+(8-Number(pos[2]));
        }
        boards[team] = new Map([...board.values()].map(unit =>
          [slotId(unit.row, 8 - unit.column), {...unit, column: 8 - unit.column}]));
        selectSlot(selected.team === team ? {...selected, column: 8 - selected.column} : selected, true);
        byId('lab-import').textContent = teamNames[team] + ' 배치를 좌우로 뒤집었습니다.';
      };
      heading.append(flip);
      side.append(heading);
      const hex = element('div', '', 'hex-board');
      for (let row = 1; row <= 4; row++) {
        const strip = element('div', '', 'hex-row');
        strip.append(element('small', `${row}열`));
        for (let column = 1; column <= 7; column++) {
          const placed = board.get(slotId(row, column));
          const unit = lookup.get(placed?.id);
          const text = unit ? [...unit.name].slice(0, 2).join('') : placed ? '?' : '·';
          const tile = element('button', '', `hex-cell lab-cell${unit ? ' occupied' : placed ? ' unknown' : ''}`);
          tile.type = 'button';
          if (unit) {
            tile.dataset.cost = unit.cost;
            tile.append(element('small', String(unit.cost), 'board-cost'));
          }
          if (unit && portraits[unit.id]) tile.prepend(icon(portraits[unit.id], 'board-portrait'));
          tile.append(element('span', text, 'cell-label'));
          const coord = {team, row, column};
          if (unit) {
            tile.dataset.rank = placed.stars || 0;
            tile.append(element('span', placed.stars ? '★'.repeat(placed.stars) : '?', 'board-rank'));
            const gear = element('span', '', 'board-gear');
            (placed.items || []).forEach((id, index) => {
              const item = itemLookup.get(id);
              const marker = element('span', (item?.name || id).slice(0, 1), 'gear-icon');
              if (item?.icon) marker.append(icon(item.icon, 'gear-image'));
              marker.title = (item?.name || id) + ' · 드래그로 이동 · 우클릭 해제';
              bindItem(marker, item, coord, index);
              marker.addEventListener('contextmenu', event => {
                event.preventDefault();
                event.stopPropagation();
                checkpoint();
                placed.items.splice(index, 1);
                delete placed.slotUnverified;
                selectSlot(coord, true);
                byId('lab-import').textContent = (item?.name || id) + ' 해제';
              });
              gear.append(marker);
            });
            tile.append(gear);
          }
          tile.draggable = Boolean(unit);
          if (unit) tile.addEventListener('dragstart', (event) => beginDrag(event, {team, row, column}));
          tile.addEventListener('dragend', endDrag);
          tile.addEventListener('dragover', (event) => {
            if (!dragSource) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = dragSource.team === undefined ? 'copy' : 'move';
            tile.classList.add('drag-target');
          });
          tile.addEventListener('dragleave', () => tile.classList.remove('drag-target'));
          tile.addEventListener('drop', (event) => {
            if (!dragSource) return;
            event.preventDefault();
            tile.classList.remove('drag-target');
            const source = dragSource;
            endDrag();
            if (source.summon) moveSummon(source,coord);
            else if (source.item) equip(source, coord);
            else placeUnit(source, coord);
          });
          tile.title = `${row}열 ${column}칸 · ${unit ? `${unit.label} ${placed.stars || '?'}성` : placed?.unresolved || '빈 칸'}`;
          if (unit && placed.items?.length) tile.title += ' · ' + placed.items.map(id => itemLookup.get(id)?.name || id).join(', ');
          tile.setAttribute('aria-label', `${teamNames[team]} ${tile.title}`);
          tile.setAttribute('aria-pressed', String(team === selected.team && row === selected.row && column === selected.column));
          tile.addEventListener('click', () => {
            selectSlot({team, row, column});
            byId('lab-boards').querySelector('[aria-pressed="true"]').focus({preventScroll: true});
          });
          strip.append(tile);
        }
        hex.append(strip);
      }
      side.append(hex);
      if (ruleRevision() && slots.length) {
        const placed=combatSlots(board).filter(s=>s.unit && s.stars);
        const profile=Set19.lineup(placed,modifiers[team],board.keys());
        const spellChoices=Set19.spellChoices(placed,modifiers[team]);
        if(itemVersion) {
          // Preserve B-side inputs while comparing A. Only active settings reach results.
          const prior=modifiers[team];
          modifiers[team]={...profile.choices,...spellChoices};
          for(const key of Battle.augmentKeys)if(Object.hasOwn(Battle.augments,prior[key]))modifiers[team][key]=prior[key];
          if(profile.choices.side==='A'){
            if(prior.losses!==undefined)modifiers[team].losses=prior.losses;
            if(prior.freestyle!==undefined&&placed.some(s=>s.unit.id==='DA_Akali_TrueDamage19'))
              modifiers[team].freestyle=prior.freestyle;
          }
        }
        if(profile.choices.recordKills===undefined) {
          for(const slot of board.values()) delete slot.contract;
        }
        side.append(traitChips(profile.summary,true));
        if(placed.length)side.append(augmentControls(team,placed));
        const settings=byId('battle-traits').checked?{...profile,choices:{...profile.choices}}:{choices:{}};
        if(byId('battle-spells').checked)Object.assign(settings.choices,spellChoices);
        else delete settings.choices.edmLoss;
        if(Object.keys(settings.choices).length)traitControls(side,team,board,settings);
      } else modifiers[team]={};
      area.append(side);
    });
    const advice = byId('lab-advice');
    if (itemLookup.size) {
      const suggestion=GearAdvice.drawTeam(advice, boards.map(b => [...b.values()]), lookup, itemLookup, profiles, pieceAt(selected));
      transferPanel(advice,suggestion);
    }
    else advice.hidden = true;
  }

  function selectSlot(slot, keepSearch = false) {
    selected = slot;
    const current = boards[slot.team].get(slotId(slot.row, slot.column));
    draftItems = [...(current?.items || [])];
    byId('slot-title').textContent = `${teamNames[slot.team]} · ${slot.row}열 ${slot.column}칸`;
    if (!keepSearch) byId('unit-query').value = '';
    byId('lab-stars').value = current?.stars ? String(current.stars) : '1';
    drawOptions(current?.id || '');
    drawItems();
    drawBoards();
  }

  function unitTraits(unit) {
    return (unit.traits || []).map(id=>Set19.traitName(id));
  }

  function emptySlot(team, unit) {
    const ranged = unit.stats?.range >= 3;
    const rows = ranged ? [4,3,2,1] : [1,2,3,4];
    const columns = ranged ? [6,2,5,3,7,1,4] : [4,3,5,2,6,1,7];
    for (const row of rows) {
      for (const column of columns) {
        if (!boards[team].has(slotId(row,column))) return {team,row,column};
      }
    }
    return null;
  }

  function drawOptions(value) {
    const term = byId('unit-query').value.trim().toLowerCase();
    const select = byId('lab-unit');
    select.replaceChildren(new Option('기물 선택', ''));
    const matchesTerm = GearAdvice.searchFilter(term);
    const matches = [...lookup.values()].filter(unit =>
      matchesTerm(unit.label,unit.name,unit.id,unit.ability?.name,...unitTraits(unit)));
    if (value && lookup.has(value) && !matches.includes(lookup.get(value))) select.add(new Option(lookup.get(value).label, value));
    for (const unit of matches) select.add(new Option(`${unit.label} · ${unit.cost}코스트`, unit.id));
    const stillAvailable = value && [...select.options].some((option) => option.value === value);
    select.value = stillAvailable ? value : term ? select.options[1]?.value || '' : '';
    drawPortraits(matches);
    drawUnit();
    showItem();
  }

  const compactPicker = window.matchMedia('(max-height: 900px)');
  compactPicker.addEventListener('change',()=>{
    pages.champ=0;
    redrawPicker('champ');
  });
  function drawPortraits(units) {
    const picker = byId('champion-picker');
    const matching = units.filter(unit => !costFilter || String(unit.cost) === costFilter);
    const results = document.createDocumentFragment();
    if (!matching.length) results.append(element('p', '검색 결과가 없습니다.', 'fine'));
    const columns = Math.max(3, Math.floor((picker.clientWidth - 1) / 83));
    for (const unit of pageOf(matching, 'champ', columns * (compactPicker.matches ? 1 : 2))) {
      const button = element('button', '', 'champion-tile');
      button.type = 'button';
      button.draggable = true;
      button.dataset.cost = unit.cost;
      button.title = [unit.label, unit.cost+'코스트', ...unitTraits(unit), unit.ability?.name].filter(Boolean).join(' · ');
      button.setAttribute('aria-label', `${unit.label} ${unit.cost}코스트 배치`);
      if (portraits[unit.id]) button.append(icon(portraits[unit.id], 'picker-portrait'));
      button.append(element('span', unit.label), element('small', String(unit.cost), 'picker-cost'));
      const piece = {id: unit.id, stars: 1, items: [], picker: true};
      button.addEventListener('dragstart', event => beginDrag(event, piece));
      button.addEventListener('dragend', endDrag);
      button.addEventListener('click', event => {
        const team = event.shiftKey ? 1 : 0;
        const destination = event.shiftKey || event.ctrlKey ? emptySlot(team,unit) : selected;
        if (!destination) {
          byId('lab-import').textContent = teamNames[team]+'에 빈 칸이 없습니다.';
          return;
        }
        placeUnit(piece, destination);
        byId('lab-boards').querySelector('[aria-pressed="true"]')?.focus({preventScroll: true});
      });
      results.append(button);
    }
    picker.replaceChildren(results);
  }

  function drawUnit() {
    [...byId('rank-picker').children].forEach((button, i) =>
      button.setAttribute('aria-pressed', String(i + 1 === Number(byId('lab-stars').value))));
    const unit = lookup.get(byId('lab-unit').value);
    const details = byId('unit-details');
    details.replaceChildren();
    if (!unit) {
      const current = boards[selected.team].get(slotId(selected.row, selected.column));
      const hint = current?.unresolved ? `캡처 표기: ${current.unresolved}. 기물 이름과 별 등급을 선택해 주세요.` : '기물을 선택하면 저장된 기본 능력치와 스킬 수치가 표시됩니다.';
      details.append(element('p', hint, 'fine'));
      return;
    }
    const identity = element('div', '', 'unit-identity');
    if (portraits[unit.id]) identity.append(icon(portraits[unit.id], 'editor-portrait'));
    identity.append(element('strong', unit.label));
    identity.draggable = true;
    identity.title = '보드의 칸으로 끌어 배치';
    identity.addEventListener('dragstart', (event) => beginDrag(event, {id: unit.id,
      stars: Number(byId('lab-stars').value), items: [...draftItems]}));
    identity.addEventListener('dragend', endDrag);
    details.append(identity);
    const stats = element('dl', '', 'unit-stats');
    for (const [key, label] of Object.entries(statNames)) {
      const stat = element('div');
      stat.append(element('dt', label), element('dd', unit.stats[key] === null ? '미확인' : format.format(unit.stats[key])));
      stats.append(stat);
    }
    const heading = element('h3', unit.ability.name || '스킬 미확인');
    details.append(stats, heading, element('p', '기본 1성 능력치 · 스킬 수치는 제공된 별 등급 순서', 'fine'));
    const values = element('ul', '', 'detail-list');
    for (const effect of unit.ability.effects) {
      values.append(element('li', `${effect.label} · ${effect.values.map((value) => format.format(value) + (effect.percent ? '%' : '')).join(' / ')}`));
    }
    if (!values.children.length) values.append(element('li', '자동으로 읽은 스킬 수치가 없습니다.'));
    details.append(values);
    const selectedStars = Number(byId('lab-stars').value);
    const modeled=Battle.abilityFor(unit,selectedStars,ruleRevision());
    const mode=[];
    if(modeled) {
      if(modeled.hit||modeled.volley||modeled.fox) mode.push('단일·연속 타격');
      if(modeled.area||modeled.splash||modeled.split||modeled.pulse||modeled.zone) mode.push('범위 효과');
      if(modeled.alternateBuff) mode.push('변덕쟁이 공속 35% + 주문력의 '+format.format(modeled.hasteRatio[Math.min(3,selectedStars)-1]*100)+'% · 급성장 체력 5초');
      if(modeled.poison) mode.push('버섯 거리 1칸당 피해 20% 감소 · 입소문 15초 · 사망 시 주변 전파');
      if(modeled.song) mode.push('프로듀서 · 참여 밴드 직접 선택 · 추가 공격력·공속을 주문력으로 1 대 1 전환 가정');
      if(modeled.adaptive) mode.push('공격력과 주문력 중 높은 배율 적용');
      if(modeled.feathers) mode.push('깃털 8발 분배 · 본체만 2칸 띄우기');
      if(modeled.chorus) mode.push('떠오르는 별 +'+modeled.effects.m2+' × 6발 · 슈퍼스타 +'+modeled.effects.m3+' 전체');
      if(modeled.shield||modeled.friendShield) mode.push(modeled.shareShield?'생존 아군 전체에 보호막 분배':'보호막');
      if(modeled.totalHeal) mode.push(modeled.seconds+'초에 걸쳐 총 회복량 분배');
      if(modeled.spin)mode.push('자신과 인접한 적을 벤 뒤 대상 적출 · 매료 8초');
      if(modeled.charmSmaller)mode.push('장판 5초 · 최대 체력이 자신보다 낮은 적 매료');
      if(modeled.lowerStarCharm)mode.push('독소 2중첩 + 주변 2명에게 1중첩 · 매료 3초, 별 등급이 낮은 적은 6초');
      if(modeled.rage)mode.push('체력 30% 이하 또는 최강 애니 탈락 시 분노 · 체력 +300 · 공격력 +100% · 공속 +200%');
      if(modeled.web)mode.push('가장 큰 피해를 준 적 방향 · 첫 적중 대상 1.5초 기절');
      if(modeled.flame)mode.push('4초 보호막과 전방 화상·상처');
      if(modeled.deathMana)mode.push('적 탈락마다 마나 +8');
      if(modeled.dragonHit)mode.push('체력 70% 이하에서 변신 · 체력 +250 · 공속 +150% · 변신 후 3회 공격마다 1칸 추가 마법 피해');
      if(modeled.blast)mode.push('점멸 후 복귀 · 직선상 체력 상위 2명에게 강한 피해');
      if(modeled.snip)mode.push('새 대상에게 돌진 · 같은 가로줄에 추가 피해 분배 · 단일 대상이면 마나 +50');
      if(modeled.snack)mode.push('3칸 내 가장 먼 적에게 돌진 · 다음 3회 강화 공격');
      if(modeled.stackShot)mode.push('시전마다 기본 공격에 구체 1개 추가');
      if(modeled.edm)mode.push('강타 피해의 20% 회복 · 시전마다 공속 +15% · EDM 활성 시 가까운 적 최대 2명 방향으로 관통 광선');
      if(modeled.edmHit)mode.push('2초간 자신과 가까운 아군 2명에게 보호막 · 주먹 5회 · EDM 활성 시 6회 및 스킬 피해의 15% 회복');
      if(modeled.critCharm)mode.push('치명타 적중 시 7초 매료');
      if(modeled.drain)mode.push('6초마다 미매료 최원거리 적을 12초 매료 · 최대 체력 '+modeled.drain[Math.min(3,selectedStars)-1]+' × 주문력 배율 흡수 · 내구력 +15%');
      if(modeled.violin)mode.push('추가 공속 1% → 공격력 0.8% · 4번째 공격 강화 · 바이올린 4초 매료');
      if(modeled.ailmentCharm)mode.push('가까운 적 3명에게 3초 매료 · 시전 5회마다 샹들리에 · 해로운 효과 중 매료');
      if(modeled.skate)mode.push('페인트가 묻지 않은 적을 우선해 직선 질주 · 취약 8% · 3회마다 점화');
      if(modeled.veil)mode.push('장막 15초 동안 기본 공격 대상에서 제외 · 다른 아군 3명 이상 생존 시 내구력 +50% · 마법 저항력 35% 무시');
      if(modeled.flow)mode.push('여우불 6~14발 · 흐름 상태에서 하트와 대상 주변 2칸 여우불 분배');
      if(modeled.killPower)mode.push('꽃가루 처치당 이번 전투 주문력 +1%');
      if(modeled.beamRange)mode.push('빛줄기 7회 · 적중마다 마법 저항력 4 감소');
      if(modeled.nails)mode.push('4칸 안의 가장 먼 대상까지 이동 · 표식마다 해당 적에게 피해 +15%');
      if(modeled.tumble)mode.push('구르기 2초간 내구력 40% × 주문력 배율 · 재사용 4초 · 3회 강화 공격');
      if(modeled.execute)mode.push('체력이 '+format.format(100*modeled.execute[Math.min(3,selectedStars)-1])+'% × 주문력 배율 미만으로 떨어지면 추가 시전 · X 범위 처형');
      if(modeled.sweep)mode.push('2칸 직선 휩쓸기 · 최애는 체력 70% 이하에서 그림자 암살자 변신');
      if(modeled.fragments)mode.push('가까운 적 최대 3명 · 분열탄은 첫 탄환의 '+(selectedStars>=3?'100%':'15%')+' · 4초간 공격 속도 +75%');
      if(modeled.cone)mode.push('대상이 쓰러지면 다음 대상에게 갈고리');
      if(modeled.slash) mode.push('탱커 베기 +50% · 시전 중 내구력 +30% · 기본 공격 대상 지정 불가 · 반경 2칸 폭탄 분배');
      if(modeled.landing) mode.push('충전 중 내구력 +15%');
      if(modeled.largeHit) mode.push('최대 체력 3,000부터 체력 +25% · 기본 공격 강화');
      if(modeled.kdaBoost) mode.push('3성 이상 K/DA 1명당 회복·추가 피해 +12%');
      if(modeled.heal||modeled.regen||modeled.onHeal) mode.push(modeled.regen?'매초 회복':'회복');
      if(modeled.stun) mode.push('기절 '+modeled.stun+'초');
      if(modeled.onHit||modeled.every||modeled.shots||modeled.speed) mode.push('기본 공격 강화');
      if(modeled.uncertain) mode.push(modeled.uncertain);
    }
    const preview=modeled?'모의전투 '+selectedStars+'성 · '+(mode.join(' · ')||'고유 효과 근사'):'현재 데이터와 계산 규칙이 다릅니다.';
    details.append(element('p', preview, 'reason'));
    if(modeled?.scaling) {
      const info=element('details','','sim-explain');
      const index=Math.min(3,selectedStars)-1;
      info.append(element('summary',(index+1)+'성 스킬 계산식'+(selectedStars>3?' · 4성 계수 미제공':'')));
      const label=ref=>({p:'물리 피해',m:'마법 피해',s:'보호막',h:'체력 회복'}[ref[0]]+' '+ref.slice(1));
      for(const [ref,f] of Object.entries(modeled.scaling)) {
        const parts=[];
        if(f.from) parts.push(label(f.from)+' × '+format.format(Array.isArray(f.ratio)?f.ratio[index]:f.ratio));
        if(f.ad) parts.push('공격력 '+f.ad[index]+'%');
        if(f.ap) parts.push('주문력 '+f.ap[index]+'%');
        if(f.hp) parts.push('최대 체력 '+format.format((Array.isArray(f.hp)?f.hp[index]:f.hp)*100)+'%');
        if(f.flat) parts.push('고정 수치 '+format.format(f.flat[index]));
        if(f.resists) parts.push('최애 · 방어력과 마법 저항력 합계의 '+format.format(f.resists[index]*100)+'%');
        info.append(element('p',label(ref)+' · '+parts.join(' + ')));
      }
      info.append(element('p','공격력과 주문력은 각각 기본 100% 기준입니다. 피해 감소 적용 전 수치입니다.','fine'));
      details.append(info);
    }
  }

  function drawItems() {
    const select = byId('lab-item');
    const selectedId = select.value;
    const matchesItem = GearAdvice.searchFilter(byId('item-query').value);
    const kind = byId('item-kind').value;
    select.replaceChildren(new Option('아이템 선택', ''));
    const picker = byId('item-picker');
    const matching = [];
    const tiles = document.createDocumentFragment();
    for (const item of itemLookup.values()) {
      if ((!kind || kind === item.kind) && matchesItem(item.name,item.id)) {
        select.add(new Option(`${item.name} · ${itemKinds[item.kind]}`, item.id));
        matching.push(item);
      }
    }
    const columns = Math.max(3, Math.floor((picker.clientWidth + 5) / 45));
    picker.style.gridTemplateColumns = 'repeat(' + columns + ',minmax(0,1fr))';
    for (const b of byId('gear-filters').children) b.setAttribute('aria-pressed', String(b.dataset.kind === kind));
    for (const item of pageOf(matching, 'item', columns * 3)) {
      const tile = element('button', '', 'item-tile');
      tile.type = 'button';
      tile.title = item.name + (item.equipable ? ' · 드래그 장착 / 더블클릭 장착' : ' · 도감 조회');
      bindItem(tile, item);
      tile.addEventListener('dblclick', () => equip({item: item.id}, selected));
      tile.dataset.item = item.id;
      tile.setAttribute('aria-label', item.name);
      tile.addEventListener('mouseenter', () => { if (!dragSource) previewItem(item); });
      tile.addEventListener('mouseleave', () => previewItem(itemLookup.get(select.value)));
      if (item.icon) tile.append(icon(item.icon, 'item-art'));
      tile.append(element('span', item.name));
      tile.addEventListener('click', () => {
        select.value = item.id;
        showItem();
      });
      tiles.append(tile);
    }
    if ([...select.options].some(o => o.value === selectedId)) select.value = selectedId;
    if (!tiles.childElementCount) tiles.append(element('p', '표시할 아이템이 없습니다.', 'fine'));
    picker.replaceChildren(tiles);
    const equipped = byId('equipped-items');
    equipped.replaceChildren();
    draftItems.forEach((id, index) => {
      const item = itemLookup.get(id);
      const badge = element('button', '', 'equipped-item secondary');
      badge.type = 'button';
      if (item?.icon) badge.append(icon(item.icon, 'small-item-icon'));
      badge.append(element('span', `${item?.name || id} ×`));
      if (pieceAt(selected)?.id === byId('lab-unit').value && pieceAt(selected)?.items?.[index] === id) bindItem(badge, item, selected, index);
      badge.setAttribute('aria-label', `${item?.name || id} 장착 해제`);
      badge.addEventListener('click', () => { draftItems.splice(index, 1); applyItems(); });
      equipped.append(badge);
    });
    const current=pieceAt(selected);
    if(current?.slotUnverified && current.id===byId('lab-unit').value){
      const confirm=element('button','남은 칸 비어 있음','secondary');
      confirm.type='button';
      confirm.title='교전 중 확인하지 못한 장비를 제외했어요. 남은 칸이 모두 비어 있었다면 눌러 주세요.';
      confirm.onclick=()=>{
        if(pieceAt(selected)!==current)return;
        checkpoint();
        delete current.slotUnverified;
        drawBoards();
        drawItems();
      };
      equipped.append(confirm);
    }
    showItem();
  }

  function showItem() {
    const item = itemLookup.get(byId('lab-item').value);
    for (const tile of byId('item-picker').querySelectorAll('[data-item]')) {
      tile.setAttribute('aria-pressed', String(tile.dataset.item === item?.id));
    }
    byId('item-add').disabled = !item?.equipable || !byId('lab-unit').value || draftItems.length >= 3 || Gear19.conflicts(draftItems,item?.id);
    previewItem(item);
  }

  function previewItem(item) {
    const preview = byId('item-preview');
    preview.replaceChildren();
    preview.title='';
    if (!item) {
      preview.append(element('p', '아이템을 끌어 놓거나 더블클릭으로 장착하세요.', 'fine'));
      return;
    }
    if (item.icon) preview.append(icon(item.icon, 'item-icon'));
    preview.title=item.passive||item.name;
    const stats = Object.entries(item.stats).map(([key, amount]) => `${itemStats[key] || key} ${format.format(amount)}`);
    const text=element('p', [item.name, ...stats, ...(item.equipable ? [] : ['도감 조회'])].join(' · '), 'fine');
    if(item.equipable) {
      const info=Gear19.describe(item,!!ruleRevision(),byId('battle-traits').checked);
      const conflict=Gear19.conflicts(draftItems,item.id);
      text.append(element('b',conflict?(draftItems.includes(item.id)?'중복 장착 불가':'도적의 장갑은 단독 장착만 가능'):'모의전투 · '+info.text,'item-mode '+(conflict?'base':info.status)));
    }
    preview.append(text);
  }

  function applyItems() {
    const slot = boards[selected.team].get(slotId(selected.row, selected.column));
    if (slot?.id === byId('lab-unit').value) {
      checkpoint();
      slot.items = [...draftItems];
      delete slot.slotUnverified;
      drawBoards();
    }
    drawItems();
  }

  function renderRuleAudit(data,state) {
    const area=byId('rule-audit');
    if(!data)return;
    const strip=element('div','','rule-strip');
    for (const {key,name,ok,info} of Set19.checks(data,combatRevision)) {
      const card=element('div');
      card.dataset.check=key;
      card.dataset.match=String(ok);
      card.append(element('b',name),element('strong',ok===null?'대기':ok?'일치':'검토 필요'),element('small',info));
      strip.append(card);
    }
    const source=data.checksFromBundle?'배포본 기준 · 패치 갱신으로 원본을 다시 확인하세요.':'';
    const action=state.state==='basic'?'기본 공격만 계산합니다. 갱신 후에도 차이가 있으면 새 계산 규칙이 필요합니다.':
      state.state==='saved'?'공지와 다른 저장본 기준입니다. 새 공지의 변경점은 계산에 포함되지 않을 수 있습니다.':
      '원본 일치는 저장된 규칙과 비교한 결과입니다. 개별 효과와 전투 결과에는 추정치가 포함됩니다.';
    area.replaceChildren(strip,element('p',[source,action].filter(Boolean).join(' '),'fine'));
  }

  function patchHistory(data) {
    const history=element('div','','patch-history');
    const bar=element('div','','patch-categories');
    const list=element('ul','','detail-list patch-changes');
    const group=change=>change.kind||'unit';
    function draw(key) {
      for(const btn of bar.children)btn.setAttribute('aria-pressed',String(btn.dataset.kind===key));
      list.replaceChildren();
      for(const change of data.changes) {
        if(key!=='all'&&group(change)!==key)continue;
        const amounts='before' in change?' ('+(change.before??'미확인')+' → '+(change.after??'미확인')+')':'';
        list.append(element('li',change.unit+' · '+change.field+amounts));
      }
      if(!list.children.length)list.append(element('li','저장된 변경 이력이 없습니다.'));
      list.scrollTop=0;
    }
    for(const [key,name] of [['all','최근 변경 전체'],['unit','기물 카드'],['skill','스킬 원본'],['trait','특성 원본']]){
      const count=data.changes.filter(c=>key==='all'||group(c)===key).length;
      if(!count)continue;
      const button=element('button',name+' '+count,'secondary');
      button.type='button';
      button.dataset.kind=key;
      button.onclick=()=>draw(key);
      bar.append(button);
    }
    draw('all');
    if(bar.childElementCount>1) history.append(bar);
    history.append(list);
    return history;
  }

  byId('battle-compatibility').onclick=()=>{
    const panel=byId('patch-audit');
    panel.open=true;
    panel.querySelector('summary').focus({preventScroll:true});
    panel.scrollIntoView({block:'nearest'});
  };

  function showCompatibility() {
    const state = Set19.assess(catalogData, combatRevision);
    const badge = byId('battle-compatibility');
    badge.dataset.state = state.state;
    badge.textContent = state.text;
    renderRuleAudit(catalogData,state);
    for (const id of ['battle-spells', 'battle-traits']) byId(id).disabled = !state.enabled;
    byId('battle-run').disabled = state.state === 'loading';
  }

  function resetComparison() {
    history.length = redo.length = 0;
    updateHistory();
    modifiers = [{}, {}];
    baseline = lastResult = null;
    updateBaseline();
    byId('battle-results').hidden = true;
  }

  async function refreshArmory(version, force) {
    const set = catalogData.set;
    const key = set + '/' + version;
    if (itemVersion === key && !force) return;
    const request = ++armoryRequest;
    const stale = () => request !== armoryRequest || catalogData?.dataVersion !== version || catalogData.set !== set;
    try {
      const response = await fetch('/api/armory');
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (stale()) return;
      if (data.version !== version || data.set !== set) throw new Error();
      const next = data.combatRevision || '';
      if (combatRevision !== null && combatRevision !== next) resetComparison();
      combatRevision = next;
      itemVersion = key;
      portraits = data.portraits;
      portraitRoster = data.portraitRoster || [];
      localFaces.clear();
      for (const id of portraitRoster) {
        if (portraits[id] && lookup.has(id)) localFaces.set(portraits[id],lookup.get(id));
      }
      profiles = data.profiles || {};
      itemLookup.clear();
      for (const item of data.items) itemLookup.set(item.id, item);
      byId('armory-title').textContent = `아이템 도감 · ${itemLookup.size}개`;
    } catch {
      if (stale()) return;
      if (itemVersion === key) {
        byId('armory-title').textContent = '아이템 도감 재확인 실패 · 저장본 유지';
        return;
      }
      combatRevision = '';
      byId('armory-title').textContent = '현재 패치 아이템을 읽지 못했습니다 · 패치 갱신으로 재시도';
    }
    showCompatibility();
    drawItems();
    drawOptions(byId('lab-unit').value);
    drawBoards();
  }

  function externalLink(label, url) {
    const link = element('a', label);
    link.href = url;
    link.target = '_blank';
    link.rel = 'noreferrer';
    return link;
  }

  function simulationContext(data) {
    return JSON.stringify([data?.set,data?.patchAtSync,data?.dataVersion,data?.dataRevision,data?.skillRevision,data?.traitRevision,combatRevision]);
  }
  function ruleRevision() {
    return Set19.assess(catalogData,combatRevision).enabled?catalogData.dataRevision:'';
  }
  function renderData(data, force = false) {
    const changed = simulationContext(catalogData) !== simulationContext(data);
    const seasonChanged = catalogData && catalogData.set !== data.set;
    const assetsChanged = catalogData && (seasonChanged || catalogData.dataVersion !== data.dataVersion);
    if (assetsChanged) {
      combatRevision = null;
      itemVersion = null;
      portraits = {};
      portraitRoster = [];
      localFaces.clear();
      profiles = {};
      itemLookup.clear();
      window.dispatchEvent(new Event('hexnote-catalog-change'));
    }
    if (seasonChanged) {
      for (const board of boards) {
        for (const slot of board.values()) {
          slot.unresolved = slot.unresolved || lookup.get(slot.id)?.label || '이전 세트 기물';
          slot.id = undefined;
          slot.items = [];
          delete slot.slotUnverified;
        }
      }
      draftItems = [];
      pages.champ = pages.item = 0;
      costFilter = '';
      byId('unit-query').value = byId('item-query').value = '';
      byId('lab-stars').value = '1';
      byId('lab-import').textContent = '새 시즌으로 전환했습니다. 이전 배치가 남은 칸은 새 기물로 교체해 주세요.';
    }
    if (changed) {
      lookup.clear();
      for (const unit of data.units) lookup.set(unit.id, unit);
      resetComparison();
    }
    catalogData = data;
    Lessons.catalogChanged(data);
    showCompatibility();
    drawCosts();
    if (assetsChanged) drawItems();
    armoryReady=refreshArmory(data.dataVersion, force || changed).then(()=>itemVersion && library.start());
    byId('data-version').textContent = `세트 ${data.set} · ${data.complete}/${data.units.length}기물 · Data Dragon ${data.dataVersion}`;
    byId('data-status').textContent = data.updateStatus || '';
    const container = byId('patch-details');
    const latest = element('p');
    latest.append(externalLink(`공식 ${data.notes.patch} 패치 노트 ↗`, data.notes.url));
    if (data.notes.revisions.length) latest.append(document.createTextNode(` · 중간 패치 ${data.notes.revisions.join(', ')}`));
    const stamp = data.statsPublished && !Number.isNaN(Date.parse(data.statsPublished)) ? new Date(data.statsPublished).toLocaleString('ko-KR') : '미확인';
    const sources = element('p', '', 'fine');
    sources.append(document.createTextNode(`저장된 데이터 패치 ${data.patchAtSync} · 수치 제공처 수정 ${stamp} · `), externalLink('Riot 기물 목록', data.sources.roster), document.createTextNode(' · '), externalLink('스탯 원본', data.sources.stats));
    container.replaceChildren(latest, sources, patchHistory(data));
    if (data.notes.recent.length > 1) {
      const links = element('p', '', 'fine');
      for (const item of data.notes.recent.slice(1, 4)) {
        if (links.childNodes.length) links.append(document.createTextNode(' · '));
        links.append(externalLink(`${item.patch} 패치 노트`, item.url));
      }
      container.append(links);
    }
    drawOptions(byId('lab-unit').value);
    drawBoards();
  }

  async function refresh(force) {
    if (refreshing) return;
    refreshing = true;
    const button = byId('patch-refresh');
    button.disabled = true;
    if (force) byId('data-status').textContent = '패치 노트와 기물·스킬·특성 원본을 확인하고 있습니다…';
    try {
      const response = await fetch('/api/catalog/refresh', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({force})});
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      renderData(data, force);
    } catch (error) {
      byId('data-status').textContent = error.message || '업데이트 확인에 실패했습니다.';
    } finally {
      refreshing = false;
      button.disabled = false;
    }
  }

  async function importReview(review) {
    library.dismiss();
    updateView(true);
    await ready;
    checkpoint();
    modifiers=[{},{}];
    let unknown = 0;
    let missingBoards = 0;
    let laterSightings = 0;
    let rolledItems = 0;
    let hasGlove = false;
    let unverifiedSlots = 0;
    let onlyResultItems = true;
    const sameRevision = !!review.catalogRevision && !!catalogData &&
      HexNoteCore.matchesReview(HexNoteCore.version(catalogData,{}), review);
    for (const [team, key] of ['own', 'opponent'].entries()) {
      boards[team].clear();
      const board = review.boards[key];
      if (board.coverage !== '확인 가능') missingBoards += 1;
      for (const position of board.units) {
        // Direct imports can bypass the experiment's opening-draft filter.
        if (position.later || position.frame || position.opening===false) {
          laterSightings += 1;
          continue;
        }
        const {row, column, name, unitId, stars} = position;
        if (!HexNoteCore.cell(row,column)) continue;
        const unit = sameRevision ? findUnit(unitId, name) : undefined;
        const validStars = HexNoteCore.validStars(stars) ? stars : 0;
        if (!unit || !validStars) unknown += 1;
        const loadout=HexNoteCore.combatLoadout(position);
        const observed=sameRevision?(loadout.items||[]).slice(0,3):[];
        const unverified=sameRevision && loadout.slotUnverified===true;
        if(unverified){
          unverifiedSlots++;
          if(!Number.isInteger(position.resultItemIndex) || position.recoveredItemIndices?.length)onlyResultItems=false;
        }
        const items=Gear19.captureItems(observed);
        if(items.some(Gear19.isGlove))hasGlove=true;
        rolledItems+=observed.length-items.length;
        const badgeStars=!validStars&&[2,3].includes(position.badgeStars)?position.badgeStars:undefined;
        boards[team].set(slotId(row, column), {row, column, id: unit?.id, stars: validStars, badgeStars,items,
          ...(unverified?{slotUnverified:true}:{}), unresolved: unit ? '' : name});
      }
    }
    const reminders = [];
    partial=!!(unknown||missingBoards||laterSightings||hasGlove||unverifiedSlots||!sameRevision||Object.values(review.boards).some(b=>
      b.unplaced?.length||b.units.some(u=>u.estimate||(!u.items?.length&&!u.gearConfirmed))));
    if(partial)reminders.push('덱 비교에서 부분 모의전을 볼 수 있습니다.');
    if(laterSightings)reminders.push('교전 시작 위치가 확인되지 않은 기물은 시작 배치에서 제외했어요.');
    if(unverifiedSlots)reminders.push((onlyResultItems?'최종 결과에만 나온':'교전 중 확인하지 못한')+
      ' 장비를 제외했어요. 기물을 선택해 남은 장비 칸을 확인해 주세요.');
    if(rolledItems)reminders.push('도적의 장갑과 함께 보인 임시 장비 '+rolledItems+'개는 제외했습니다.');
    else if(hasGlove)reminders.push('도적의 장갑이 만드는 임시 장비 효과는 제외해요.');
    if (!sameRevision) reminders.push('복기에 기록된 기물 데이터 버전이 현재 데이터와 달라 이름을 다시 선택해 주세요.');
    if (missingBoards) reminders.push('캡처에 없는 기물이 있다면 먼저 배치에 추가해 주세요.');
    if (unknown) reminders.push(`기물 또는 별 등급 ${unknown}칸을 확인해 주세요.`);
    byId('lab-import').textContent = reminders.join(' ') || '라운드의 시작 배치를 불러왔습니다.';
    selectSlot({team: 0, row: 1, column: 1});
  }

  function updateBaseline() {
    byId('battle-reference').hidden=!baseline;
    byId('battle-run').textContent=baseline?'기준과 비교 · 20회':'모의전투 20회';
    if(!baseline) return;
    const b=baseline.result;
    byId('reference-score').textContent=!b?'비교 기준 복원됨 · 실행 시 다시 계산':'기준  '+b.totals[0]+'승 / '+b.trials+'회';
  }

  function applyState(state) {
    partial=state.partial===true;
    boards.splice(0,2,...state.boards);
    modifiers=state.modifiers;
    byId('battle-spells').checked=state.spells;
    byId('battle-traits').checked=state.traits;
    selectSlot(state.selected,true);
  }
  byId('reference-restore').onclick=()=>{
    if(!baseline) return;
    checkpoint();
    applyState(structuredClone(baseline.state));
    byId('lab-import').textContent='양쪽 기준 배치와 전투 설정을 복원했습니다. 실행 취소로 돌아갈 수 있어요.';
    byId('battle-run').focus();
  };
  byId('reference-clear').onclick=()=>{
    baseline=null;
    library.changed();
    updateBaseline();
    if(!byId('battle-results').hidden) renderBattle();
    byId('battle-run').focus();
  };

  function comparisonPanel(result,d) {
    const panel=element('section','','sim-compare');
    const top=element('div','','sim-compare-title');
    panel.append(top);
    const pin=element('button',baseline?'현재를 새 기준으로':'비교 기준 저장','secondary');
    pin.type='button';
    pin.id='reference-save';
    pin.onclick=()=>{
      baseline={result,state:snapshot()};
      library.changed();
      updateBaseline();
      renderBattle();
      byId('reference-restore').focus();
      byId('lab-boards').scrollIntoView({block:'center'});
    };
    if(!baseline) {
      top.append(element('strong','같은 상대와 내 덱의 변경 전후를 비교해 보세요.'),pin);
      return panel;
    }
    if(d.issues.length) {
      top.append(element('strong','비교 보류 · '+d.issues.join(', ')+' 변경','sim-warning'),pin);
      panel.append(element('p','조건을 기준과 맞추거나 현재 전투를 새 기준으로 저장하세요.','fine'));
      return panel;
    }
    if(!d.changes.length && !d.settings.length) {
      top.append(element('strong','기준과 같은 배치입니다. 내 기물의 위치나 성급, 장비를 바꿔 보세요.'));
      return panel;
    }
    top.append(element('strong','기준 대비  ·  '+d.before.wins+'승 → '+d.after.wins+'승'),
      element('span','새로 이긴 전투 '+d.gained+'회  ·  승리를 놓친 전투 '+d.lost+'회','sim-paired'),pin);
    const metrics=element('div','','sim-metrics');
    for(const [key,label,unit,direction] of [
      ['hp','내 남은 체력','%',1],['enemyHp','상대 남은 체력','%',-1],
      ['dealt','내 피해량',''],['healed','내 회복량',''],['blocked','내 보호막 흡수',''],['seconds','전투 시간','초'],
      ['hype','획득 열광',''],['score','획득 8비트 점수',''],
      ['sweepCoverage','케인 시전당 적중','명'],['shardDamage','아펠리오스 분열탄 피해',''],
      ['blastCoverage','오로라 시전당 적중','명'],['snipCoverage','그웬 시전당 적중','명'],
      ['giftHealing','Ionic Spark 선물 회복',''],['beamDamage','잭스 광선 피해',''],['viHealing','바이 스킬 회복',''],
      ['gearDamage','장비 피해',''],['sparkTime','파쇄 범위 누적','초'],['shroudTime','파열 범위 누적','초'],
      ['gearMana','장비 추가 마나',''],['gearBlocked','장비 보호막 흡수',''],['gunHeal','총검 회복',''],
      ['charmSeconds','매료 누적','초'],['charmAmp','매료 추가 증폭','%'],['roses','장미 실제 회복',''],
      ['idolHp','우상 최대 체력','',1],['idolDamage','우상 피해량','',1],['idolHeal','우상 회복량','',1],
      ['mix','일류 비트 기대 골드','G',1],['bling','블링 변동','',1],['playerHp','플레이어 체력 회복','',1],['xp','획득 경험치','',1]
    ]) {
      if(key==='shardDamage'&&!baseline.result.choices[0].fragments&&!result.choices[0].fragments)continue;
      if(key.endsWith('Coverage')&&!d.before[key]&&!d.after[key])continue;
      if(key==='giftHealing'&&!baseline.result.choices[0].gifts&&!result.choices[0].gifts)continue;
      if((key==='beamDamage'||key==='viHealing')&&!d.before[key]&&!d.after[key])continue;
      if((key.startsWith('gear')||key==='gunHeal'||key.endsWith('Time'))&&!d.before[key]&&!d.after[key])continue;
      if(key.startsWith('charm')&&!baseline.result.progress[0].classic&&!result.progress[0].classic)continue;
      if(key==='roses'&&!(baseline.result.progress[0].classic?.tier>=2||result.progress[0].classic?.tier>=2))continue;
      if(key.startsWith('idol')&&!d.before.idolHp&&!d.after.idolHp)continue;
      if(key==='mix'&&!baseline.result.progress[0].mix?.fields.mixGold&&!result.progress[0].mix?.fields.mixGold)continue;
      if(key==='bling'&&!baseline.result.progress[0].bling&&!result.progress[0].bling)continue;
      if((key==='playerHp'||key==='xp')&&!d.before[key]&&!d.after[key])continue;
      if((key==='hype'||key==='score') && !baseline.result.progress[0][key] && !result.progress[0][key])continue;
      const tile=element('div');
      const change=d.delta[key];
      const precision=key==='mix'||key.startsWith('charm')||key==='roses'?100:10;
      const display=n=>format.format(Math.round(n*precision)/precision||0);
      const sign=(direction||0)*Math.round(change*precision);
      const value=element('strong',(Math.round(change*precision)>0?'+':'')+display(change)+(unit==='%'?'%p':unit),sign>0?'gain':sign<0?'loss':'');
      tile.append(element('span',label),value,element('small',display(d.before[key])+unit+' → '+display(d.after[key])+unit));
      metrics.append(tile);
    }
    const explain=element('details','','sim-explain sim-changes');
    explain.open=d.changes.length+d.settings.length<=3;
    const edits=[d.changes.length?d.changes.length+'칸':'',d.settings.length?(d.settings.some(s=>Set19.spellSettings.includes(s.key))?'실험 설정 ':'특성 설정 ')+d.settings.length+'개':''].filter(Boolean);
    explain.append(element('summary','내 덱 변경 '+edits.join(' · ')+' · 기준 → 현재'));
    for(const {key,from,to} of d.settings)
      explain.append(element('p',choiceNames[key]+' · '+choiceLabel(key,from)+' → '+choiceLabel(key,to)));
    function piece(slot) {
      const info=element('span','','sim-piece');
      if(!slot) {info.textContent='빈 칸';return info;}
      if(portraits[slot.id])info.append(icon(portraits[slot.id],'sim-face'));
      info.append(document.createTextNode((lookup.get(slot.id)?.label||slot.id)+' '+slot.stars+'성'));
      if(slot.contract)info.append(element('small','계약','sim-signed'));
      for(const id of slot.items) {
        const item=itemLookup.get(id);
        if(item?.icon) {
          const face=icon(item.icon,'sim-gear');
          face.title=face.alt=item.name;
          info.append(face);
        } else info.append(document.createTextNode(' '+(item?.name||id)));
      }
      return info;
    }
    for(const {from,to} of d.changes) {
      const pos=from||to, row=element('div','','sim-change');
      row.append(element('small',pos.row+'열 '+pos.column+'칸'),piece(from),element('span','→'),piece(to));
      explain.append(row);
    }
    if(d.counterChanges.length){
      const triggers=element('details','','sim-explain sim-trigger-delta');
      triggers.append(element('summary','효과별 평균 횟수 변화 · '+d.counterChanges.length+'개'));
      for(const c of d.counterChanges){
        const row=element('div','','counter-delta');
        row.append(element('b',c.name),element('span',c.label),element('strong',format.format(c.from)+' → '+format.format(c.to)+'회'));
        triggers.append(row);
      }
      triggers.append(element('p','두 배치에 공통으로 있는 효과만 비교합니다. 같은 기물은 합산합니다.','fine'));
      panel.append(triggers);
    }
    panel.append(metrics,explain,element('p','같은 상대와 같은 난수 시드로 각각 20회 실험했습니다. 체력·피해·회복·흡수·시간은 평균입니다. 실제 승률은 다를 수 있어요.','fine'));
    return panel;
  }

  // Show only resolved hits. A ray can be aimed through a unit defeated
  // by the primary hit, so the first surviving target can have depth > 0.
  function beamPaths(frame,cells,actors,loss) {
    const paths=new Map();
    for(const u of frame.units) for(const event of u.beams||[]) {
      if(!paths.has(event.beam))paths.set(event.beam,[]);
      paths.get(event.beam).push({...event,u});
    }
    const group=element('div','','edm-paths');
    group.append(element('small','광선별 적중 순서 · 체력 피해 · 관통당 '+loss+'% 감소 가정'));
    for(const [index,path] of [...paths].sort(([i],[j])=>i-j)){
      const row=element('div','','edm-path');
      row.append(element('b','광선 '+index));
      for(const event of path.sort((a,b)=>a.depth-b.depth)) {
        const {u,damage,depth,scale}=event;
        const unit=actors[u.index],tile=cells.get(u.y+'/'+u.x);
        const hit=element('span');
        const value=format.format(Math.round(damage*10)/10);
        hit.tabIndex=0;
        if(portraits[unit.id])hit.append(icon(portraits[unit.id],'sim-face'));
        else hit.append(element('b',unit.name.slice(0,2)));
        hit.append(element('strong',value),element('small',Math.round(100*scale)+'%'));
        hit.title=unit.name+' · '+(depth+1)+'번째 · 피해 배율 '+format.format(Math.round(1000*scale)/10)+'% · 체력 피해 '+value;
        hit.setAttribute('aria-label',hit.title);
        hit.onmouseenter=hit.onfocus=()=>tile.classList.add('highlight');
        hit.onmouseleave=hit.onblur=()=>tile.classList.remove('highlight');
        row.append(hit);
      }
      group.append(row);
    }
    return group;
  }

  function shardPaths(frame,cells,actors) {
    const group=element('div','','edm-paths shard-paths');
    group.append(element('small','착탄 위치를 선택하세요. 민트색은 발사 지점, 흰색은 분열탄이 맞은 기물입니다.'));
    let clear;
    for(const origin of frame.units.filter(u=>u.emitted>0)){
      const key=origin.y+'/'+origin.x;
      const targets=frame.units.filter(u=>u.shards?.[key]);
      const row=element('div','','edm-path shard-source');
      const label=actors[origin.index].name+' · '+(origin.y+1)+'행 '+(origin.x+1)+'칸';
      const button=element('button',label+' · '+origin.emitted+'발');
      button.type='button';
      const highlight=on=>{
        cells.get(key).classList.toggle('shard-start',on);
        for(const u of targets)cells.get(u.y+'/'+u.x).classList.toggle('highlight',on);
      };
      const activate=()=>{
        clear?.();
        highlight(true);
        clear=()=>highlight(false);
      };
      button.onfocus=button.onmouseenter=activate;
      button.onblur=button.onmouseleave=()=>highlight(false);
      button.onclick=()=>{button.focus();activate();};
      row.append(button);
      if(!targets.length)row.append(element('small','추가 적중 없음'));
      const desc=[];
      for(const u of targets){
        const target=actors[u.index];
        const badge=element('span');
        if(portraits[target.id])badge.append(icon(portraits[target.id],'sim-face'));
        else badge.append(element('b',target.name.slice(0,2)));
        badge.append(element('strong',u.shards[key]+'회'));
        badge.title=target.name+' · '+(u.y+1)+'행 '+(u.x+1)+'칸 · '+u.shards[key]+'회';
        desc.push(badge.title);
        row.append(badge);
      }
      button.setAttribute('aria-label',button.textContent+' · '+(desc.join(', ')||'추가 적중 없음'));
      group.append(row);
    }
    return group;
  }

  function castViewer(result,drill) {
    const panel=element('details','',drill?'sim-explain trial-cast':'sim-explain cast-view');
    const actors=result.average.flat();
    const side=i=>i<result.average[0].length?0:1;
    const heading=element('summary',(drill?.label||'첫 모의전투')+' · 스킬 장면 '+result.frames.length+'개');
    const bar=element('div','','cast-bar');
    const filter=element('select');
    filter.setAttribute('aria-label','시전 기물 선택');
    filter.add(new Option('모든 기물',''));
    const used=new Set(result.frames.map(f=>f.actor));
    actors.forEach((a,i)=>{
      if(used.has(i))filter.add(new Option(teamNames[side(i)]+' · '+a.name+' ('+a.row+'열 '+a.column+'칸)',String(i)));
    });
    const prev=element('button','‹','secondary'),next=element('button','›','secondary');
    prev.type=next.type='button';
    prev.setAttribute('aria-label','이전 시전');
    next.setAttribute('aria-label','다음 시전');
    const seek=element('input');
    seek.type='range';
    seek.min='0';
    seek.setAttribute('aria-label','스킬 장면 탐색');
    const count=element('b');
    bar.append(filter,prev,seek,next,count);
    const body=element('div','','cast-body');
    const board=element('div','','cast-map');
    board.setAttribute('role','img');
    const info=element('div','','cast-info');
    info.setAttribute('aria-live','polite');
    body.append(board,info);
    const legend=element('p','상대는 위쪽, 내 덱은 아래쪽에서 시작합니다. 시전 직전 위치와 즉시 효과를 표시합니다. 막대는 대상별 수치 합계이며 지속 피해·지연 효과·자동 추가 시전은 제외합니다.','fine');
    panel.append(heading,bar,body,legend);
    let list;
    function draw() {
      const i=Number(seek.value),f=list[i],a=actors[f.actor];
      prev.disabled=i===0;
      next.disabled=i===list.length-1;
      count.textContent=(i+1)+' / '+list.length;
      const title=element('div','','cast-title');
      title.append(element('strong',format.format(f.time)+'초'),element('b',teamNames[side(f.actor)]+' · '+a.name),
        element('span',lookup.get(a.id)?.ability?.name||'스킬'));
      const keys=element('div','','cast-keys');
      for(const [text,cls] of [['시전','casting'],['적중','struck'],['지원','support'],['이동','landing'],['페인트','paint']]){
        if((cls==='landing'&&!f.landing)||(cls==='paint'&&!f.paint))continue;
        keys.append(element('span',text,cls));
      }
      if(f.sweep)keys.append(element('span','휩쓸기 경로','snip'));
      if(f.blast?.origin)keys.append(element('span','점멸 → 복귀','blink'));
      if(f.snip)keys.append(element('span','가위질 범위','snip'));
      const log=element('div','','cast-log');
      info.replaceChildren(title,keys,log);
      let note='';
      if(f.fragmentMode){
        const first=f.units.filter(u=>u.emitted!==undefined);
        const hits=f.units.reduce((n,u)=>n+Object.values(u.shards||{}).reduce((s,x)=>s+x,0),0);
        note=Set19.fragmentModes[f.fragmentMode]+' · 첫 탄환 '+first.length+'발 · 분열탄 '+first.reduce((s,u)=>s+u.emitted,0)+'발 · 관통 포함 '+hits+'회 적중';
      }else if(f.sweep){
        note='직선 2칸 · '+(f.landing?'빈칸으로 이동':'제자리')+(f.sweep.shadow?' · 그림자 암살자 추가 마법 피해 35%':'');
      }else if(f.blast){
        const v=f.blast, hits=f.units.filter(u=>u.blastTier);
        const place=v.origin?.split('/').map(n=>Number(n)+1);
        const where=place?place[0]+'행 '+place[1]+'칸에서 발사 후 복귀':v.range?'후퇴할 빈칸이 없어 제자리 발사':'점멸 끔 · 제자리 발사';
        note=where+' · 직선 '+hits.length+'명 · 현재 체력 상위 '+Math.min(2,hits.length)+'명 강화';
      }else if(f.snip){
        const v=f.snip;
        note='위에서 '+(v.row+1)+'행 가위질 · '+(v.range?'누적 돌진 '+v.dashes+'회':'돌진 끔')+' · 반환 마나 '+format.format(Math.round(v.refund*10)/10);
      }
      if(note)info.insertBefore(element('p',note,'cast-motion'),log);
      const cells=new Map();
      board.replaceChildren();
      for(let y=0;y<8;y++){
        const row=element('div');
        for(let x=0;x<7;x++){
          const key=y+'/'+x;
          const tile=element('span','','cast-hex');
          if(f.paint?.includes(key))tile.classList.add('paint');
          if(f.sweep?.path.includes(key))tile.classList.add('snip');
          if(f.snip?.row===y)tile.classList.add('snip');
          if(f.blast?.origin===key){
            tile.classList.add('blink');
            tile.textContent='↩';
            tile.title='점멸 발사 위치 · 시전 후 원래 칸으로 복귀';
          }
          if(f.landing===key){
            tile.classList.add('landing');
            tile.textContent='◎';
            tile.title='이동한 칸';
          }
          row.append(tile);
          cells.set(key,tile);
        }
        board.append(row);
      }
      const description=[];
      const peak=Math.max(1,...f.units.map(u=>(u.damage||0)+(u.transferred||0)+(u.absorbed||0)+(u.heal||0)+(u.shield||0)));
      for(const u of f.units){
        const unit=actors[u.index],tile=cells.get(u.y+'/'+u.x);
        const name=teamNames[side(u.index)]+' · '+unit.name;
        description.push(name+' '+(u.y+1)+'행 '+(u.x+1)+'칸');
        tile.classList.add(side(u.index)?'foe':'ally');
        const label=element('b',unit.name.slice(0,2));
        if(portraits[unit.id])label.append(icon(portraits[unit.id],'cast-face'));
        tile.append(label);
        tile.title=name;
        if(u.hits||u.transferred)tile.classList.add('struck');
        if(u.heal||u.shield)tile.classList.add('support');
        if(u.index===f.actor)tile.classList.add('casting');
        const parts=[];
        if(u.hits){
          const direct=u.missiles||u.punches||(u.splash?1:u.hits);
          parts.push((u.missiles?'미사일 ':u.punches?'주먹 ':u.splash?'주변 피해 ':'')+direct+'회 적중'+(u.ignited?' · 점화':''));
          if(u.hits>direct)parts.push('추가 타격 '+(u.hits-direct)+'회');
        }
        if(u.charmed)parts.push('매료 상태');
        if(u.emitted!==undefined)parts.push('첫 탄환 대상');
        if(u.shards)parts.push('분열탄 '+Object.values(u.shards).reduce((s,n)=>s+n,0)+'회 포함');
        if(u.blastTier)parts.push(u.blastTier==='primary'?'강화 폭발':'일반 폭발');
        const metrics=[['damage','피해'],['transferred','분담'],['absorbed','흡수'],['heal','회복'],['shield','보호막']];
        for(const [k,text] of metrics) if(u[k]>0)parts.push(text+' '+format.format(Math.round(u[k]*10)/10));
        if(!parts.length)continue;
        const line=element('div','','cast-row');
        const who=element('span',unit.name);
        const total=(u.damage||0)+(u.transferred||0)+(u.absorbed||0)+(u.heal||0)+(u.shield||0);
        line.style.setProperty('--value',100*total/peak+'%');
        line.classList.add(u.heal||u.shield?'boon':'attack');
        line.tabIndex=0;
        line.onmouseenter=line.onfocus=()=>tile.classList.add('highlight');
        line.onmouseleave=line.onblur=()=>tile.classList.remove('highlight');
        if(portraits[unit.id])who.prepend(icon(portraits[unit.id],'sim-face'));
        const value=element('strong',parts.join(' · '));
        line.append(who,value);
        line.title=name+' · 위에서 '+(u.y+1)+'행 '+(u.x+1)+'칸';
        log.append(line);
        tile.title+=' · '+parts.join(' · ');
      }
      if(f.units.some(u=>u.emitted>0))info.insertBefore(shardPaths(f,cells,actors),log);
      if(f.units.some(u=>u.beams)){
        info.insertBefore(beamPaths(f,cells,actors,result.choices[side(f.actor)].edmLoss),log);
      }
      board.setAttribute('aria-label','시전 직전 배치 · '+(note?note+' · ':'')+description.join(', '));
      if(!log.children.length)log.append(element('p','이 시점에 집계된 직접 타격이나 즉시 회복·보호막이 없습니다.','fine'));
    }
    filter.onchange=()=>{
      list=result.frames.filter(f=>filter.value===''||f.actor===Number(filter.value));
      seek.max=String(list.length-1);
      seek.value='0';
      seek.disabled=list.length===1;
      draw();
    };
    seek.oninput=draw;
    prev.onclick=()=>{seek.stepDown();draw();};
    next.onclick=()=>{seek.stepUp();draw();};
    if(drill)filter.value=String(drill.actor);
    panel.ontoggle=()=>{if(panel.open&&!list)filter.onchange();};
    return panel;
  }

  function renderBattle() {
    const panel = byId('battle-results');
    panel.hidden = false;
    const result = lastResult;
    const heading = element('h2', '모의전투 결과');
    const tiles = element('div', '', 'economy-grid');
    const [wins, losses, timeouts] = result.totals;
    for (const [label, value] of [['내 덱 승리', `${wins}/${result.trials}회`], ['상대 덱 승리', `${losses}/${result.trials}회`], ['동시 전멸·시간 종료', `${timeouts}/${result.trials}회`]]) {
      const tile = element('article', '', 'tile');
      tile.append(element('h3', label), element('p', value));
      tiles.append(tile);
    }
    const info = element('p', `평균 종료 ${format.format(result.time)}초 · 종료 시 최대 체력 대비 남은 체력 ${percent(result.hp[0])} / ${percent(result.hp[1])}`, 'reason');
    const cases=scoreCards(result);
    const modes=element('p',result.valid?
      '스킬 '+(result.spells?'켜짐':'꺼짐')+' · 특성 '+(result.traitsEnabled?'켜짐':'꺼짐')+' · 스킬 피해는 총 피해에 포함되며 흡수는 보호막으로 막은 피해입니다.':
      '패치 데이터가 달라 스킬과 특성을 제외하고 기본 전투만 계산했습니다.','fine');
    const limits=[...new Set(result.example.flat().filter(a=>a.uncertain).map(a=>a.name+' · '+a.uncertain))];
    const note=element('p',limits.join(' / '),'fine');
    const patch = element('span','패치 '+catalogData.patchAtSync+' · 저장된 데이터','sim-patch');
    heading.append(patch);
    if(catalogData.notes.patch!==catalogData.patchAtSync || (result.valid && catalogData.notes.revision!==Set19.notesRevision))
      patch.textContent+=' · 최신 공지와 차이가 있을 수 있음';
    const diff=baseline && Battle.difference(baseline.result,result);
    const pair=diff && !diff.issues.length && (diff.changes.length||diff.settings.length);
    panel.replaceChildren(heading,comparisonPanel(result,diff),tiles,info,modes,
      trialReview(result,pair?baseline.result:null,{castViewer,portraits,icon,teamNames,format,itemLookup}));
    if(result.frames.length)panel.append(castViewer(result));
    panel.append(cases,note);
  }

  async function openUnit(name, id) {
    updateView(true);
    await ready;
    const match = findUnit(id, name);
    costFilter = '';
    pages.champ = 0;
    drawCosts();
    byId('unit-query').value = match?.name || name;
    drawOptions(match?.id || '');
    byId('unit-query').focus();
  }

  byId('review-tab').addEventListener('click', () => updateView(false));
  byId('lab-tab').addEventListener('click', () => updateView(true));
  byId('patch-refresh').addEventListener('click', () => refresh(true));
  function redrawPicker(key) {
    if (key === 'champ') drawOptions(byId('lab-unit').value);
    else drawItems();
  }
  for (const key of ['champ', 'item']) {
    for (const [suffix, delta] of [['prev', -1], ['next', 1]]) {
      byId(key + '-' + suffix).addEventListener('click', () => {
        pages[key] += delta;
        redrawPicker(key);
      });
    }
    const picker = byId(key === 'champ' ? 'champion-picker' : 'item-picker');
    let previousWidth = 0;
    new ResizeObserver(() => {
      if (picker.clientWidth && previousWidth !== picker.clientWidth) {
        previousWidth = picker.clientWidth;
        redrawPicker(key);
      }
    }).observe(picker);
  }
  byId('unit-query').addEventListener('input', () => { pages.champ = 0; redrawPicker('champ'); });
  byId('lab-unit').addEventListener('change', () => {
    const unit = pieceAt(selected);
    draftItems = unit?.id === byId('lab-unit').value ? [...(unit.items || [])] : [];
    byId('lab-stars').value = String(unit?.id === byId('lab-unit').value ? unit.stars || 1 : 1);
    drawUnit();
    drawItems();
  });
  byId('lab-stars').addEventListener('change', event => changeStars(Number(event.target.value)));
  for (const [value, label] of Object.entries(itemKinds)) byId('item-kind').add(new Option(label, value));
  const filterItems = () => { pages.item = 0; drawItems(); };
  for (const kind of ['', 'normal', 'basic', 'radiant', 'artifact']) {
    const chip = element('button', itemKinds[kind] || '전체');
    chip.dataset.kind = kind;
    chip.type = 'button';
    chip.onclick = () => { byId('item-kind').value = kind; filterItems(); };
    byId('gear-filters').append(chip);
  }
  byId('item-query').addEventListener('input', filterItems);
  byId('item-kind').addEventListener('change', filterItems);
  byId('lab-item').addEventListener('change', showItem);
  byId('item-add').addEventListener('click', () => {
    if (byId('item-add').disabled) return;
    draftItems.push(byId('lab-item').value);
    applyItems();
  });
  byId('slot-apply').addEventListener('click', () => {
    const id = byId('lab-unit').value;
    if (!id) return;
    const {team, row, column} = selected;
    checkpoint();
    const current=pieceAt(selected);
    const contract=current?.id===id && !!current.contract;
    const unverified=current?.id===id && current.slotUnverified;
    boards[team].set(slotId(row, column), {id, row, column, contract, stars: Number(byId('lab-stars').value),
      ...(unverified?{slotUnverified:true}:{}), items: [...draftItems]});
    drawBoards();
    byId('lab-import').textContent = `${teamNames[team]} ${row}열 ${column}칸에 ${lookup.get(id).label} 배치`;
  });
  byId('slot-clear').addEventListener('click', () => {
    if (!pieceAt(selected)) return;
    checkpoint();
    boards[selected.team].delete(slotId(selected.row, selected.column));
    selectSlot(selected);
  });
  byId('battle-example').addEventListener('click', async () => {
    await ready;
    if (!catalogData) return;
    const candidates = [...lookup.values()].filter((unit) => unit.stats.hp && unit.stats.ad > 0);
    const fronts = candidates.filter((unit) => unit.stats.range === 1);
    const backs = candidates.filter((unit) => unit.stats.range >= 3);
    if (fronts.length < 4 || backs.length < 4) return;
    const showcase=[['세트','스웨인','직스','룰루'],['일라오이','브라움','드레이븐','카이사']]
      .map(team=>team.map(name=>candidates.find(u=>u.label===name)));
    const example = Set19.supports(catalogData) && showcase.flat().every(Boolean)
      ? showcase : [[fronts[0], fronts[2], backs[0], backs[2]], [fronts[1], fronts[3], backs[1], backs[3]]];
    checkpoint();
    modifiers=[{},{}];
    partial=false;
    example.forEach((team, index) => {
      boards[index].clear();
      team.forEach((unit, i) => {
        const row = i < 2 ? 1 : 4;
        const column = i % 2 ? 5 : 3;
        boards[index].set(slotId(row, column), {id: unit.id, row, column, stars: 2,items:[]});
      });
    });
    selectSlot({team: 0, row: 1, column: 3});
    byId('lab-import').textContent = '저장된 패치 데이터의 기물로 예시 배치를 채웠습니다.';
  });
  for(const key of ['battle-spells','battle-traits']) byId(key).onchange=()=>{
    const previous=snapshot();
    previous[key.slice('battle-'.length)]=!byId(key).checked;
    checkpoint(previous);
    drawBoards();
    if(key==='battle-traits')showItem();
  };
  byId('battle-run').addEventListener('click', () => {
    try {
      if(baseline&&!baseline.result) {
        const state=baseline.state;
        baseline.result=Battle.compare(...state.boards.map(combatSlots),state.spells,{
          traits:state.traits,choices:state.modifiers,revision:ruleRevision(),context:simulationContext(catalogData)});
        updateBaseline();
      }
      lastResult=Battle.compare(...simulationInput());
      renderBattle();
      byId('battle-results').focus();
    } catch (error) {
      byId('lab-import').textContent = error.message;
    }
  });

  selectSlot(selected);
  showCompatibility();
  ready = fetch('/api/catalog').then((response) => {
    if (!response.ok) throw new Error();
    return response.json();
  }).then(data=>{renderData(data);return armoryReady;}).catch(() => { byId('data-status').textContent = '저장된 기물 데이터를 읽지 못했습니다.'; });
  ready.then(() => refresh(false));
  setInterval(() => refresh(false), 6 * 60 * 60 * 1000);

  async function loadDeck(deck) {
    library.dismiss();
    updateView(true);
    await ready;
    checkpoint();
    modifiers[0]={};
    boards[0].clear();
    let missing = 0;
    for (const entry of deck.units || []) {
      const {row, column, id, name, stars} = entry;
      if (!Number.isInteger(row) || row < 1 || row > 4 || !Number.isInteger(column) || column < 1 || column > 7) continue;
      const known = lookup.has(id);
      if (!known) missing++;
      boards[0].set(slotId(row, column), {row, column, id: known ? id : undefined,
        stars: [1, 2, 3, 4].includes(stars) ? stars : 1, items: (entry.items || []).slice(0, 3), unresolved: known ? '' : name});
    }
    selectSlot({team: 0, row: 1, column: 4});
    byId('lab-import').textContent = `${deck.title}을(를) 내 덱으로 가져왔습니다. 배치는 연구용으로 배정했습니다.${missing ? ` 현재 세트에서 찾을 수 없는 기물 ${missing}개가 있습니다.` : ''}`;
  }

  function experimentDraft(teams,version) {
    if(!catalogData || Set19.assess(catalogData,combatRevision).state!=='ready' ||
       version.catalogRevision!==catalogData.dataRevision || version.itemRevision!==combatRevision)
      throw Error('현재 연구실의 패치와 달라 적용할 수 없습니다.');
    checkpoint();
    updateView(true);
    applyState({boards:teams.map(team=>new Map(team.map(({unitId,row,column,stars,itemIds})=>
      [slotId(row,column),{id:unitId,row,column,stars,items:[...itemIds]}]))),
      selected:{team:0,row:1,column:1},modifiers:[{},{}],spells:true,traits:true});
    byId('lab-import').textContent='교전 실험 변경안을 복사했습니다. 실행 취소로 이전 초안을 복원할 수 있습니다.';
  }
  function experimentDetail(current,base){
    return trialReview(current,base,{castViewer,portraits,icon,teamNames,format,itemLookup});
  }
  return {importReview, openUnit, loadDeck,experimentDraft,experimentDetail};
})();
