'use strict';
function deckStudy({capture,context,restore,sources}){
  let worker,seq=0;
  const root=byId('deck-study');
  const stop=()=>{seq++;worker?.terminate();worker=null;};
  const position=u=>u.row+'열 '+u.column+'칸';
  function open({entries},request,guard) {
    stop();
    const ctx=context(),draft=capture(),state=draft.current,own=state.boards[0];
    const pool=element('div','','deck-pool');
    const bar=element('div','','deck-actions'), kind=element('select'),target=element('select'),slot=element('select');
    const run=element('button','비교 시작','primary'),note=element('p'),out=element('div'),progress=element('progress');
    progress.hidden=true;
    kind.setAttribute('aria-label','비교 종류');target.setAttribute('aria-label','비교 대상');slot.setAttribute('aria-label','변경할 아이템 칸');
    for(const [k,v] of Object.entries({move:'배치 이동·교환',item:'완성 아이템 변경',combo:'3개 장비 조합',unit:'같은 코스트 기물 교체',augment:'전투 증강 비교',saved:'보관함 덱 상대',meta:'티어덱 상대'}))kind.add(new Option(v,k));
    kind.add(new Option('배치·아이템 코칭','coach'),0);
    kind.value='coach';
    own.forEach((u,i)=>target.add(new Option((ctx.units.get(u.id)?.label||'?')+' · '+position(u),i)));
    const pos=state.selected;
    target.selectedIndex=Math.max(0,own.findIndex(u=>u.row===pos.row&&u.column===pos.column));
    function reset(){
      stop();run.textContent='비교 시작';out.replaceChildren();progress.hidden=true;
      target.hidden=!['move','item','unit','combo'].includes(kind.value);
      slot.hidden=kind.value!=='item'&&kind.value!=='augment';slot.replaceChildren();
      pool.replaceChildren();
      if(kind.value==='combo'&&own[target.selectedIndex]){
        const id=own[target.selectedIndex].id,role=sources().profiles[id]?.role||'';
        const ids=(role.includes('Tank')?'GargoyleStoneplate WarmogsArmor SpiritVisage BrambleVest DragonsClaw':
          role.includes('Magic')?'SpearOfShojin JeweledGauntlet RabadonsDeathcap HandOfJustice NashorsTooth':
          'InfinityEdge LastWhisper GuinsoosRageblade Deathblade Bloodthirster').split(' ');
        const options=[...ctx.items.values()].filter(item=>item.kind==='normal'&&item.equipable&&!Gear19.isGlove(item.id));
        for(const name of ids){
          const select=element('select');
          select.setAttribute('aria-label','장비 후보 '+(pool.children.length+1));
          for(const item of options)select.add(new Option(item.name,item.id));
          select.value='DA_'+name;
          select.onchange=()=>{stop();run.textContent='비교 시작';out.replaceChildren();progress.hidden=true;};
          pool.append(select);
        }
      }
      if(kind.value==='item'){
        const items=own[target.selectedIndex]?.items||[];
        for(let i=0;i<Math.min(3,items.length+1);i++)slot.add(new Option(ctx.items.get(items[i])?.name||'빈 장비 칸',i));
      }
      if(kind.value==='augment')Battle.augmentKeys.forEach((k,i)=>slot.add(new Option('증강 '+(i+1),k)));
      note.textContent=({
        coach:'현재 보유한 장비와 기물로 이동·자리 교환과 장비 이전을 각각 최대 12개씩 탐색하고, 분야별 1위만 새로운 조건으로 재검증합니다.',
        move:'선택한 기물을 28칸에 놓아 봅니다. 기물이 있는 칸은 자리를 바꿉니다.',
        unit:'성급과 아이템을 유지하고 같은 가격의 다른 기물로 교체합니다.',
        combo:'기물에 맞춰 제안한 후보 5종을 바꿀 수 있습니다. 중복 장착을 포함해 최대 35개 조합을 시험합니다.',
        item:'다른 두 칸은 유지하고 선택한 칸에 넣을 수 있는 일반 완성 아이템을 비교합니다.',
        augment:'같은 칸의 증강만 바꿉니다. 다른 칸에서 선택한 증강은 제외합니다.',
        saved:'최근 보관한 덱 중 내 기물이 있는 덱을 최대 10개까지 상대편으로 불러옵니다.',
        meta:'전적·메타에 저장된 현재 패치의 조합을 최대 10개까지 비교합니다. 예시는 별도로 표시합니다.'
      })[kind.value]+' 각 20회 모의전이며 실제 승률과 다를 수 있습니다.';
    }
    const idle=()=>!['live','warning'].includes(byId('capture-state')?.dataset.mode);
    kind.onchange=target.onchange=reset;
    slot.onchange=()=>{stop();run.textContent='비교 시작';out.replaceChildren();progress.hidden=true;};
    bar.append(kind,target,slot,run);root.replaceChildren(bar,note,pool,progress,out);reset();
    run.onclick=guard(async()=>{
      if(run.textContent==='중지'){reset();return;}
      if(!idle())throw Error('경기 기록 중에는 비교를 쉬어 주세요.');
      const before=seq;
      if((await (await fetch('/api/experiment/status')).json()).active)throw Error('경기 기록 종료 후 사용할 수 있습니다.');
      if(before!==seq)return;
      const {profiles,revision,valid}=sources();
      if(!revision||!valid)throw Error('패치와 계산 규칙을 먼저 확인하세요.');
      const type=kind.value,i=target.selectedIndex,focus=own[i],batch=['saved','meta'].includes(type);
      if(!own.length||!batch&&!state.boards[1].length)throw Error('내 기물과 비교할 상대를 먼저 배치하세요.');
      const token=++seq, cases=[],names=[],rows=[];
      const add=(label,change)=>{
        const s=structuredClone(state);
        change(s,s.boards[0][i]);
        const checked=DeckCode.validate(s,ctx,type!=='coach');
        cases.push(type==='coach'?checked:s);names.push(label);
      };
      if(!batch)add('현재 배치',()=>{});
      if(type==='move')for(let k=0;k<28;k++){
        const row=1+Math.floor(k/7),column=k%7+1;
        if(focus.row===row&&focus.column===column)continue;
        add(position({row,column}),(s,u)=>{
          const other=s.boards[0].find(v=>v.row===row&&v.column===column);
          if(other)Object.assign(other,{row:u.row,column:u.column});
          Object.assign(u,{row,column});
        });
      }
      if(type==='combo'){
        const ids=[...new Set(Array.from(pool.children,s=>s.value).filter(Boolean))];
        for(let a=0;a<ids.length;a++)for(let b=a;b<ids.length;b++)for(let c=b;c<ids.length;c++){
          const items=[ids[a],ids[b],ids[c]];
          if(items.some((id,k)=>ctx.conflicts(items.slice(0,k),id)))continue;
          if(items.slice().sort().join() === (focus.items||[]).slice().sort().join())continue;
          add(items.map(id=>ctx.items.get(id).name).join(' · '),(_,u)=>{u.items=items;});
        }
      }
      if(type==='item')for(const item of ctx.items.values()){
        const ids=[...(focus.items||[])],index=Number(slot.value);
        if(item.kind!=='normal'||!item.equipable||ids[index]===item.id)continue;
        ids.splice(index,1);
        if(ctx.conflicts(ids,item.id))continue;
        add(item.name,(_,u)=>{u.items??=[];u.items[index]=item.id;});
      }
      if(type==='unit')for(const u of ctx.units.values()){
        if(u.cost!==ctx.units.get(focus.id)?.cost||u.id===focus.id)continue;
        add(u.label,(_,x)=>{x.id=u.id;delete x.contract;});
      }
      if(type==='augment')for(const [id,[name]] of Object.entries(Battle.augments)){
        if(Object.values(state.modifiers[0]).includes(id))continue;
        add(name,s=>{s.modifiers[0][slot.value]=id;});
      }
      if(type==='saved')for(const item of entries.filter(t=>t.roster[0].length).slice(0,10)){
        const r=await request('open',{id:item.id});
        if(token!==seq)return;
        const enemy=r.versions.at(-1).data.current;
        add(item.name,s=>{s.boards[1]=enemy.boards[0];s.modifiers[1]=enemy.modifiers[0];});
      }
      if(type==='meta'){
        const res=await fetch('/api/tft/overview?platform='+encodeURIComponent(byId('hub-platform')?.value||'KR'));
        if(!res.ok)throw Error('티어덱 목록을 불러오지 못했습니다.');
        const data=await res.json(),source=data.patches?.[draft.patch]||data.examples;
        if(source?.patch===draft.patch||source===data.patches?.[draft.patch])
          for(const d of (source?.decks||[]).slice(0,10)){
            add((source===data.examples?'예시 · ':'')+d.title,s=>{
              s.modifiers[1]={};s.boards[1]=d.units.map(u=>({id:u.id,row:u.row,column:u.column,stars:u.stars||1,items:u.items||[]}));
            });
          }
      }
      if(seq!==token)return;
      if(cases.length<(batch||type==='coach'?1:2))throw Error('비교할 후보가 없습니다.');
      run.textContent='중지';out.replaceChildren();progress.hidden=false;progress.max=cases.length;progress.value=0;
      const finish=()=>{stop();run.textContent='비교 시작';progress.hidden=true;};
      worker=new Worker('/deck-worker.js');
      worker.onerror=()=>{finish();out.textContent='비교에 실패했습니다. 데이터 버전을 확인하세요.';};
      worker.onmessage=({data:r})=>{
        if(!idle()){finish();out.textContent='경기 감지로 중단했습니다.';return;}
        if(token!==seq)return;
        if(r.error){finish();out.textContent=(names[r.i]||'코칭')+' · '+r.error;return;}
        if(r.progress){progress.max=r.progress.total;progress.value=r.progress.done;return;}
        if(r.advice){
          finish();
          out.append(element('strong','코칭 신뢰도 · '+r.advice.confidence,'coach-trust'),element('p',r.advice.note,'study-legend'));
          for(const line of r.advice.lines||[])out.append(element('p',line));
          if(r.advice.partial&&state.partial&&state.boards.flat().every(u=>u.id&&u.stars)){
            const confirm=element('button','양쪽 배치·성급·장비를 확인했어요 · 다시 비교','secondary');
            confirm.onclick=()=>{
              for(const u of state.boards.flat())delete u.slotUnverified;
              state.partial=false;
              run.click();
            };
            out.append(confirm);
          }
          for(const v of r.advice.results){
            const card=element('div','','study-coach'+(v.accepted?' recommended':''));
            const kind=v.kind==='move'?'배치':'아이템 재분배';
            card.append(element('strong',kind+' · '+v.confidence+' · '+v.count+'개 후보'));
            if(v.count){
              card.append(element('b',v.title),element('span',v.score),element('span',v.reason));
              for(const line of v.lines)card.append(element('small',line));
            }else card.append(element('span','이동 가능한 후보가 없습니다.'));
            if(v.accepted){
              const apply=element('button','실험안에 적용','primary');
              apply.onclick=guard(()=>{
                if(!idle()||(byId('deck-dialog').open===false))throw Error('경기 종료 후 비교를 다시 시작하세요.');
                const current={...state,boards:[v.own,state.boards[1]]};
                DeckCode.validate(current,ctx,true);
                restore({...draft,current,base:state},true);
                byId('deck-dialog').close();
              });
              card.append(apply);
            }
            out.append(card);
          }
          return;
        }
        progress.value=rows.push(r);
        if(rows.length!==cases.length)return;
        finish();
        const base=rows[0];
        rows.sort((a,b)=>b.wins-a.wins||b.draws-a.draws||b.margin-a.margin);
        if(!batch){
          const top=rows[0],delta=top.wins-base.wins;
          out.append(element('p',delta?names[top.i]+' 변경 시 현재보다 '+delta+'회 더 승리했습니다. 적용 후 전투 장면에서 원인을 확인하세요.':
            '현재보다 더 많이 이긴 변경안은 없습니다. 동률은 무승부 수와 양쪽 잔여 체력 차이로 정렬합니다.'));
        }
        if(!batch){
          const ai=element('button','로컬 AI로 다음 실험 추천','secondary');
          const text=element('p','선택 사항 · Ollama와 Qwen 4B가 필요합니다. 이 PC에서만 수치를 분석합니다.');
          const candidates=[base,...rows.filter(r=>r.i).slice(0,4)];
          ai.onclick=guard(async()=>{
            if(!idle())throw Error('경기 후 실행하세요.');
            ai.disabled=true;
            text.textContent='로컬 AI가 상위 변경안의 장단점을 비교하고 있습니다…';
            try{
              const res=await fetch('/api/decks',{method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({action:'coach',rows:candidates.map(({wins,margin,time,damage,casts,blocked,healed})=>
                  ({wins,margin:Math.round(margin*100),time:Math.round(time*10)/10,damage,casts,blocked,healed}))})});
              const answer=await res.json();
              if(!res.ok)throw Error(answer.error);
              const candidate=candidates[Number(answer.pick)];
              const [label,exercise]={
                casts:['평균 시전 횟수','첫 시전 전에 탈락한 기물이 줄었는지 확인하세요.'],
                damage:['평균 피해량','전투가 길어져 피해량만 늘었는지 딜러의 첫 시전과 함께 확인하세요.'],
                blocked:['평균 보호막 흡수량','주 탱커가 버티는 동안 후열의 첫 시전이 빨라졌는지 확인하세요.'],
                healed:['평균 회복량','회복으로 전열이 더 오래 버텼는지 탈락 순서를 비교하세요.'],
                margin:['잔여 체력 차(%p)','대각선으로 상대 주력 기물을 옮기고 이득이 유지되는지 비교하세요.']
              }[answer.metric];
              text.textContent='AI 추천 실험 · '+names[candidate.i]+' · 20전 중 '+base.wins+'승 → '+candidate.wins+
                '승 · '+label+' '+base[answer.metric]+' → '+candidate[answer.metric]+'. '+exercise;
            }catch(e){text.textContent=e.message;}
            finally{ai.disabled=false;}
          });
          out.append(ai,text);
        }
        if(!batch)out.append(element('p','같은 상대와 같은 조건 '+base.trials+'회 · 승리 전환은 기존 패·무가 승리로, 승리 손실은 기존 승리가 패·무로 바뀐 횟수입니다.','study-legend'));
        for(const r of rows) {
          const line=element('div','','study-result'), apply=element('button',batch?'상대로 열기':'적용');
          const gap=Math.round(r.margin*100);
          const label=element('span',names[r.i]);
          if(r.paired){
            const {gained,lost,drawSwaps}=r.paired;
            const change=element('small','승리 전환 '+gained+' · 승리 손실 '+lost+(drawSwaps?' · 패↔무 '+drawSwaps:''),'study-pair');
            if(gained>lost)change.classList.add('gain');
            if(gained<lost)change.classList.add('loss');
            label.append(change);
          }
          line.append(label,element('b',r.wins+'승 '+r.losses+'패 '+r.draws+'무'),element('small','체력 차 '+(gap>0?'+':'')+gap+'%p'));
          apply.onclick=guard(()=>{
            restore({...draft,current:cases[r.i],base:batch?null:state},true);
            byId('deck-dialog').close();
          });
          if(batch||r.i)line.append(apply);
          line.title='평균 '+r.time.toFixed(1)+'초 · 피해 '+r.damage+' · 시전 '+r.casts+' · 회복 '+r.healed+' · 보호막 흡수 '+r.blocked;
          out.append(line);
        }
      };
      const units=new Map(Array.from(ctx.units,([id,u])=>[id,u]));
      const items=new Map(Array.from(ctx.items,([id,{icon,...item}])=>[id,item]));
      worker.postMessage({cases,units,items,roles:profiles,revision,batch,coach:type==='coach'});
    });
  }
  return {open,stop};
}
