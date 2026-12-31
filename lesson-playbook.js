'use strict';

// Original teaching summaries, grouped by scope. Links only open on request.
// Do not treat an example from a previous season as a current level or deck rule.
const LessonPlaybook=(()=>{
  const book={
    start:{id:'dG4wLj3ZBLw',author:'라이엇 01',at:572,title:'첫 배치',text:'앞에 버틸 기물을 두고 주력 딜러가 안전하게 공격할 시간을 확보해요.'},
    income:{id:'oEXJVvKR5tI',author:'라이엇 02',at:425,title:'라운드 수입',text:'상점을 돌리거나 기물을 사기 전에 다음 라운드로 넘어갈 잔액과 추가 수입을 비교해요.'},
    mix:{id:'kPYBNeYH43M',author:'라이엇 03',at:326,title:'앞줄 장비',text:'전열이 먼저 무너지면 앞쪽 기물에 체력과 방어 장비를 배분해요.'},
    augment:{id:'kPYBNeYH43M',author:'라이엇 03',at:497,title:'증강 선택',text:'현재 조합에서 부족한 생존력이나 피해량을 먼저 파악한 뒤 그 부분을 채울 증강을 골라요.'},
    tempo:{id:'PDutWmndD6I',author:'라이엇 04',at:588,title:'후반 보강',text:'후반에 덱을 통째로 바꾸는 비용과 지금의 주력 탱커나 딜러를 강화하는 비용을 비교해요.'},
    shop:{id:'bwi-zIliC1I',author:'라이엇 05',at:424,title:'탈락 직전의 지출',text:'한 번 더 지면 위험할 때는 남길 이자보다 이번 전투에 쓸 장비와 즉시 강해질 구매를 우선해요.'},
    economy:{id:'4p6QWL8Dwfs',author:'뚜빠',at:200,title:'이자와 구매 예산',text:'기본 규칙에서 50G면 이자 상한에 도달해요. 그 위의 돈에서 구매비를 먼저 빼고 리롤 예산을 정해요.'},
    stage:{id:'xh11kN-KkR4',author:'스웅2',at:169,title:'연속 결과의 가치',text:'잔액만 보지 말고 연승·연패 수입과 다음 교전에서 잃을 체력도 함께 살펴요.'},
    manage:{id:'rhATLGLr9QQ',author:'실력과운',at:322,title:'한 자리의 가치',text:'초반에 경험치를 사기 전, 한 자리가 늘면 누구를 넣고 무엇이 강해지는지 확인해요.'},
    late:{id:'rhATLGLr9QQ',author:'실력과운',at:777,title:'후반 지출',text:'다음 레벨을 노리기 어렵고 탈락이 가깝다면 현재 레벨에서 전투력을 올릴 방법을 먼저 찾아요.'},
    shift:{id:'TPedoNgG2P0',author:'성문04',at:182,title:'체력 지키기',text:'초반에 바로 쓸 수 있는 완성 장비가 있다면 조합 확정을 기다리는 동안 잃을 체력과 비교해요.'},
    scout:{id:'Ofdc4pFY1jw',author:'스웅2',at:131,title:'정찰 순서',text:'상대가 모은 기물과 이미 장착한 아이템을 함께 봐야 조합이 겹치는지 판단하기 쉬워요.'},
    compound:{id:'yujOV68xs3I',author:'dpei',at:92,title:'이자를 포기할 조건',text:'50G를 유지하는 이득과 지금 강해져 지킬 수 있는 연승 수입과 체력을 비교해요.'},
    rebound:{id:'yujOV68xs3I',author:'dpei',at:355,title:'반등 계획',text:'연패 중에는 어느 기물이 붙으면 전투력이 회복되는지와 그때 쓸 돈을 정해 둬요.'},
    loss:{id:'QDZZ_ZUN36A',author:'Tactician’s Institute',at:237,title:'연패 중 페어 보존',text:'다음 상점 한 장으로 2성이 될 주력 기물을 이자 때문에 팔면 반등 비용이 커질 수 있어요.'},
    open:{id:'hB5uzHsGrcU',author:'BunnyMuffins',at:1102,title:'유연한 첫 장비',text:'초반에 여러 조합이 돌려 쓸 수 있는 강한 장비를 만들면 나중에 방향을 바꾸기 쉬워요.'},
    items:{id:'BpFL4kmfp1Q',author:'dpei',at:170,title:'장비 집중',text:'여러 기물에 하나씩 흩기 전에 주력 탱커와 주력 딜러의 장비부터 완성해요.'},
    shred:{id:'BpFL4kmfp1Q',author:'dpei',at:40,title:'딜러가 때려도 안 녹을 때',text:'내 주력 피해 유형에 맞춰 상대 방어력이나 마법 저항력을 낮출 수 있는지 점검해요.'},
    position:{id:'TXhQgEB6NS4',author:'dpei',at:458,title:'후열 분산',text:'후반 광역 공격에 여러 기물이 동시에 맞으면 딜러를 나눠 놓고, 보호가 필요하면 간격을 다시 좁혀요.'},
    tank:{id:'TXhQgEB6NS4',author:'dpei',at:125,title:'첫 공격 유도',text:'상대 진입 위치에 맞춰 가장 오래 버티는 탱커가 먼저 맞도록 배치를 비교해요.'},
    opener19:{id:'hB5uzHsGrcU',author:'BunnyMuffins',at:1666,set:19,title:'세라핀 시작 조건',text:'세라핀을 활용하는 리롤은 초반 보상 조건과 주문력 장비를 갖출 수 있는지 확인하고 진입해요.'},
    slowB:{id:'4p6QWL8Dwfs',author:'뚜빠',at:319,patch:'19.2b',title:'애쉬 리롤',text:'애쉬·룰루·애니가 모였을 때 6레벨에서 핵심 2코스트를 더 찾는 예시예요.'},
    jaxB:{id:'4p6QWL8Dwfs',author:'뚜빠',at:383,patch:'19.2b',title:'잭스 리롤',text:'잭스와 세라핀이 모이고 장비도 맞을 때 6레벨에서 2코스트를 더 찾는 선택을 비교해요.'},
    shiftB:{id:'TPedoNgG2P0',author:'성문04',at:59,patch:'19.2b',title:'잭스와 세라핀 전환',text:'케넨·릴리아에 잭스가 붙는 출발이라면 눈물·대검 보유 여부와 세라핀 해금 조건을 점검해요.'},
    contested:{id:'632b8ZySvgo',author:'手刃猫咪TFT',at:157,patch:'19.2b',title:'경쟁이 있는 4코스트',text:'같은 4코스트를 여러 명이 노리고 있다면 4-1에 먼저 찾는 쪽의 이득을 비교해요.'},
    waitB:{id:'632b8ZySvgo',author:'手刃猫咪TFT',at:180,patch:'19.2b',title:'경쟁이 적은 4코스트',text:'체력이 충분하고 같은 덱이 적으면 4-2까지 기다려 살 돈과 리롤 예산을 더 확보할 수 있어요.'}
  };
  function chapters(){
    const keys=Object.keys(book);
    return [['운영 기본기',keys.filter(k=>!book[k].patch && !book[k].set)],
      ['세트 19 · 시작 조건',keys.filter(k=>book[k].set===19)],
      ['19.2B · 해당 패치에서만 쓰는 예시',keys.filter(k=>book[k].patch==='19.2b')]];
  }
  function unreliable(round){
    const frames=round.perspectives;
    if(frames!=null && !Array.isArray(frames))return true;
    return Array.isArray(frames) && frames.length>0 &&
      (!frames.some(v=>v?.view==='내 실제 교전') ||
       frames.some(v=>!v || v.view==='정찰'||v.visibleStage && v.visibleStage!==round.state?.stage));
  }
  function adjacent(previous,round){
    const stage=round.state?.stage;
    return !!previous && !previous.viewBlocked && !unreliable(previous) &&
      !round.viewBlocked && !unreliable(round) && typeof stage==='string' &&
      /^[2-9]-[236]$/.test(stage) && previous.state?.stage===stage[0]+'-'+(Number(stage[2])-1);
  }
  function streakValue(label){
    const m=/^([1-9]\d?)연(승|패)$/.exec(label);
    return m?Number(m[1])*(m[2]==='승'?1:-1):null;
  }
  // The final read belongs to the outcome, so it cannot establish the opening streak.
  function verifiedStreak(round,previous){
    const value=streakValue(round.streak);
    if(!value)return '';
    if(Object.hasOwn(round,'streakReadings')){
      const readings=round.streakReadings;
      if(!readings || typeof readings!=='object' || Array.isArray(readings))return '';
      const votes=Object.entries(readings).filter(([key])=>key!=='last');
      if(votes.length<2 || votes.some(([,v])=>v!==value))return '';
    }
    if(adjacent(previous,round)){
      const end=streakValue(previous.endStreak);
      const sign=previous.verdict==='승리'?1:previous.verdict==='패배'?-1:0;
      if((end && value!==end) || (sign && sign!==Math.sign(value)))return '';
      const start=streakValue(previous.streak);
      if(start && sign && value!==(sign===Math.sign(start)?start+sign:sign))return '';
    }
    return round.streak;
  }
  // A balance difference includes income, sales and purchases. Never turn it into
  // a roll count. These options use the previous result, never the current one.
  function transition(previous,round,prior,now){
    if(!adjacent(previous,round) || prior.health.after || prior.health.value===0 ||
       now.health.after || now.health.value===0 || now.health.partial || prior.health.partial)return null;
    const start=streakValue(verifiedStreak(previous)), current=streakValue(round.streak);
    const lost=previous.verdict==='패배', won=previous.verdict==='승리';
    const levelled=prior.level && now.level && now.level===prior.level+1;
    if(prior.level && now.level && (now.level<prior.level || now.level>prior.level+1))return null;
    const gold=now.gold, before=prior.gold;
    const balance=before!==null && gold!==null;
    const hp=now.health.value, oldHP=prior.health.value;
    // Older reports may have a number but no measurement time. Only two
    // explicit pre-combat readings bound the change to the previous fight.
    const hasHP=Number.isFinite(oldHP) && Number.isFinite(hp);
    const estimatedHP=!(prior.health.before && now.health.before);
    const metrics=[];
    const metric=(name,a,b,unit,estimated=false)=>{
      if(a!==null && b!==null)metrics.push({name,a,b,unit,estimated});
    };
    metric('레벨',prior.level,now.level,'');
    metric('골드',before,gold,'G');
    if(hasHP)metric('체력',oldHP,hp,'',estimatedHP);
    const base={from:previous.state.stage,to:round.state.stage,metrics};
    function entry(topic,rank,title,action,reason,alternative,refs){
      return {...base,topic,rank,title,action,reason,alternative,refs};
    }
    if(gold===0 || now.risky)return null;
    if(lost && hasHP && oldHP-hp>=10 && (!current||current<0)){
      return entry('recover',5,'체력 하락 후 보강',
        '앞줄이 먼저 무너졌다면 다음 레벨을 기다리기 전에 탱커 장비와 바로 완성할 2성을 확인하세요.',
        (estimatedHP?'두 화면에서 읽힌 체력 차이가 '+(oldHP-hp)+'예요. 실제 피해량은 확정할 수 없어요.':
          '직전 패배 전후로 체력이 '+(oldHP-hp)+' 줄었어요.')+
        (balance && before>gold?' 잔액 차이만으로 리롤 횟수는 알 수 없어요.':''),
        '탱커가 버텼다면 리롤을 더 하기 전에 딜러의 첫 스킬 시점과 공격 대상을 점검하세요.',
        ['rebound','mix','tank']);
    }
    if(levelled){
      const keep=balance && before>=50 && gold>=50;
      return entry('slot',keep?4:3,keep?'이자를 지키며 레벨 상승':'늘어난 한 자리',
        '이미 '+now.level+'레벨이에요. 다음 경험치를 사기 전, 새 자리에 탱커를 넣을 때와 특성을 완성할 때를 비교하세요.',
        (keep?'두 교전 모두 기본 이자 상한인 50G 이상을 기록했어요. ':'')+
        '레벨은 올랐지만 경험치를 직접 샀는지는 확인할 수 없어요.',
        '앞줄이 충분히 버티면 딜러를 강화하는 특성을, 딜러가 먼저 공격받으면 옆을 지킬 기물을 우선하세요.',
        ['manage','tank']);
    }
    if(balance && before-gold>=10 && prior.level && now.level===prior.level){
      return entry('balance',4,'잔액 감소 후 멈출 기준',
        '같은 레벨에서 잔액이 줄었어요. 한 번 더 돌리기 전에 한 장만 사면 강해질 기물이 있는지 보세요.',
        '잔액은 '+(before-gold)+'G 줄었어요. 수입과 매매가 섞여 있어 실제로 쓴 돈이나 리롤 횟수는 알 수 없어요.',
        '핵심 2성이 완성됐다면 추가 지출을 멈추고 이자를 회복하세요. 미완성이라면 다음 구매비부터 남겨 두세요.',
        ['economy','loss']);
    }
    if((won||lost) && start && current && Math.sign(start)!==Math.sign(current) && Math.abs(start)>=2){
      return lost?entry('break',3,'연승이 끊긴 다음 교전',
        '연승을 지키기 위한 지출은 잠시 멈추고, 방금 진 상대에게만 약한 배치였는지 확인하세요.',
        previous.streak+' 뒤 첫 패배예요. 한 번의 패배로 조합 전체가 약하다고 단정하기는 일러요.',
        '다음 상대도 같은 방향으로 들어온다면 탱커를 옮겨 막고, 여러 상대에게 밀린다면 전투력 보강을 비교하세요.',
        ['scout','tank']):entry('return',3,'연패를 끊은 다음 교전',
        '방금 이긴 보드를 유지하면서 이자를 다시 모아도 되는지 다음 상대의 앞줄과 비교하세요.',
        previous.streak+' 뒤 첫 승리예요. 한 번 이겼다고 안정된 것은 아니에요.',
        '다음 상대가 강하면 구매비를 남겨 두고 바로 2성이 되는 기물부터 확인하세요.',
        ['rebound','compound']);
    }
    if(won && start>=2 && current===start+1){
      return entry('defend',2,'연승 중 약한 쪽 점검',
        '직전 교전은 이겼어요. 상대가 내 딜러 쪽으로 들어올 때 먼저 맞을 탱커가 있는지 보세요.',
        previous.streak+'에서 '+round.streak+'까지 이어졌어요. 이미 이긴 배치가 다음 상대에게도 통하는지 살펴볼 차례예요.',
        '위치 조정으로 막을 수 있다면 골드를 아끼고, 탱커가 실제로 부족할 때만 한 자리 보강을 비교하세요.',
        ['scout','tank']);
    }
    if(lost && start<=-2 && current===start-1){
      return entry('stabilize',3,'연패 중 장비 점검',
        '다음 리롤 전에 지금 완성할 수 있는 방어 장비로 앞줄을 더 버티게 할 수 있었는지 확인하세요.',
        previous.streak+'에서 '+round.streak+'까지 이어졌어요. 남은 재료와 대기석은 기록에서 확정할 수 없어요.',
        '앞줄이 충분히 버틴다면 딜러에게 장비를 집중하고 피해 유형에 맞는 저항력 감소 수단을 확인하세요.',
        ['shift','items','shred']);
    }
    return null;
  }
  // Only the recorded state and first reliable board count. Never read the
  // result, an end-of-match lineup, the bench or a guessed amount of spending.
  function evaluate(round,facts) {
    const {gold:g,level,hp,health,budget,damage,risky,scope={},own,target}=facts;
    const stage=round.state?.stage;
    if (scope.held || round.viewBlocked || typeof stage!=='string' || !/^[2-9]-[12356]$/.test(stage) ||
        unreliable(round) ||
        health.after || health.value===0) return null;
    const phase=Number(stage[0]);
    const inFront=u=>u.row===1 || u.row===2;
    const front=own.filter(inFront);
    const back=own.filter(u=>u.row===3 || u.row===4);
    const worn=group=>group.reduce((n,u)=>n+(Array.isArray(u.items)?u.items.length:0),0);
    const phaseName=stage+' 기준';
    const streak=scope.estimatedStreak ? null : /^([2-9]|[1-9]\d)연(승|패)$/.exec(round.streak);
    const seen=own.filter(u=>!u.estimate || u.manualName);
    const pairs=[...new Set(seen.filter(u=>u.stars===1 && seen.filter(p=>p.unitId===u.unitId && p.stars===1).length===2).map(u=>u.unitId))];
    const safeHp=hp!==null && !health.partial;
    const interest=n=>Math.min(5,Math.floor(n/10));
    const base=g===null?'':g+'G에서 기본 이자 +'+interest(g)+'G';
    const economy=g===null?'':base+'예요. '+(g===50?'상한에 딱 맞아요.':g>50?'50G를 남기면 '+(g-50)+'G를 쓸 수 있어요.':'다음 이자까지 '+(10-g%10)+'G예요.');
    function rateAfter(n){
      const lost=interest(g)-interest(g-n);
      return (g-n)+'G가 남고 기본 이자는 '+(lost?lost+'G 줄어요.':'그대로예요.');
    }
    function choose(topic,title,text,reason,alternative,refs,patch=false) {
      const estimate=health.estimated && safeHp;
      const evidence=[phaseName];
      if(streak)evidence.push(streak[0]);
      if(safeHp)evidence.push((estimate?'교전 중 추정 ':'')+'체력 '+hp);
      if(g!==null)evidence.push(g+'G');
      return {topic,title,label:patch?'패치 '+scope.patch:'운영 기본기',
        action:(estimate?'추정 체력이 맞다면 · ':'')+text,reason:evidence.join(' · ')+'. '+reason,
        alternative,refs};
    }
    if(g===0){
      return choose('empty','추가 지출 없이 보강',
        '기록된 잔액으로는 유료 리롤이 어려워요. 가진 장비와 배치를 먼저 점검하세요.',
        '탱커가 먼저 쓰러졌다면 방어 장비를, 딜러가 먼저 맞았다면 반대쪽 배치를 비교하세요.',
        '다음 수입이 들어오면 바로 2성이 되는 기물을 먼저 확인하세요. 0G만으로 이미 쓴 돈이나 리롤 횟수는 알 수 없어요.',
        ['tank','items']);
    }
    if(risky && safeHp){
      const threat=damage?'직전 패배로 체력이 '+damage+' 줄었어요.':'다음 패배에 대비해 전투력을 먼저 확보할 구간이에요.';
      const afford=g!==null && g>=4;
      return choose('risk','생존 우선',
        '생존 우선 · '+(afford?'즉시 들어갈 기물이 없다면 앞줄 2성을 노리는 리롤부터 비교하세요.':'남은 장비와 앞줄 배치부터 점검하세요.'),
        threat+(afford?' 2G 기물 한 장과 유료 리롤 한 번이면 '+rateAfter(4):''),
        '바로 투입할 탱커가 있고 레벨업 비용도 감당할 수 있다면 확정 보강이 먼저예요. 피해가 줄면 추가 지출을 멈추세요.',
        [phase>=5?'late':'tempo','shop']);
    }
    // Require a unique current deck, corroborating core units, and exact patch
    // provenance. The live deck list has already been checked against the feed.
    const core=target?.units.slice(0,3)||[];
    const lead=seen.find(u=>u.unitId===core[0]?.id);
    const matching=core.filter(c=>seen.some(u=>u.unitId===c.id));
    if(scope.verified && scope.patch==='19.2b' && lead && matching.length>=2 &&
       safeHp && !health.estimated && g!==null && level!==null) {
      const has=id=>matching.some(c=>c.id===id);
      const jax=lead.unitId==='DA_Jax19' && has('DA_Seraphine19_Indie');
      const ashe=lead.unitId==='DA_Ashe19' && (has('DA_Lulu19')||has('DA_Annie19'));
      if((jax||ashe) && target.strategy==='리롤' && target.level===6 &&
          level===6 && lead.stars<3 && g>=50 && budget.purchase===2){
        return choose('slow','6레벨 리롤 예산',
          budget.rolls?'50G와 '+core[0].name+' 한 장 값을 빼면 유료 리롤 최대 '+budget.rolls+'회예요. 목표가 나오면 멈추세요.':
            '50G를 지키면서 한 번 돌리고 한 장 사려면 54G가 필요해요. 지금은 구매부터 확인하세요.',
          matching.map(u=>u.name).join('·')+' 확인. 다른 사람이 같은 기물을 모으는지도 살펴보세요.',
          '다른 기물까지 사면 예산이 줄어요. 경쟁이 심하면 3성을 고집할 때와 레벨을 올릴 때를 비교하세요.',
          [jax?'jaxB':'slowB','economy'],true);
      }
      if(jax && phase===2 && level<6 && target.strategy==='리롤'){
        return choose('jax','세라핀과 잭스 출발',
          '잭스와 세라핀이 보였어요. 남은 장비가 두 기물과 맞는지부터 확인하세요.',
          '장비와 해금 조건까지 맞았을 때 유리한 출발이에요. 장비 대기석은 확인할 수 없어요.',
          '조건이 어긋났다면 지금 강한 2성에게 범용 장비를 주고 다른 조합을 열어 두세요.',
          ['shiftB','opener19','open'],true);
      }
      if(stage==='4-1' && level===8 && target.level===8 && target.strategy==='빠른 레벨업' &&
         lead.stars===1 && target.carryCost===4 && g>=6){
        return choose('contest','4-1과 4-2 비교',
          core[0].name+' 경쟁자가 많았다면 4-1에 먼저 찾고, 겹치지 않고 체력도 넉넉했다면 4-2까지 기다리는 선택을 비교하세요.',
          '8레벨에서 4코스트 주력이 1성이었어요. 다른 플레이어의 보유 수는 확인되지 않아요.',
          '리롤 한 번과 한 장 구매에 6G를 쓰면 '+rateAfter(6)+' 앞줄이 먼저 무너지면 탱커 보강도 비교하세요.',
          ['contested','waitB','scout'],true);
      }
    }
    if(g!==null && safeHp && target && level && g>=50 &&
        (level<target.level || (target.strategy==='리롤' && level===target.level))) return null; // retain the price calculator, even for unknown prices
    if(facts.transition){
      const t=facts.transition;
      return {...choose(t.topic,t.title,t.action,t.reason,t.alternative,t.refs),transition:t};
    }
    if(streak?.[2]==='패'){
      return choose('loss','연패를 끊을 준비',
        '2성이 가까운 앞줄을 남기고, 다음 상점에서 찾을 기물과 멈출 조건을 정하세요.',
        (pairs.length?'보드에 같은 1성이 두 장인 기물이 '+pairs.length+'종 있어요. ':'')+
        '이자 때문에 반등에 쓸 기물을 팔면 다음에 다시 찾아야 해요.',
        g!==null && g>=4?'예를 들어 유료 리롤 한 번과 2G 기물 한 장이면 '+rateAfter(4)+' 지금 당장 보강되지 않으면 기다리세요.':
          '큰 패배가 반복된다면 완성할 수 있는 장비부터 쓰세요. 연패 횟수만 보고 계속 지는 선택은 위험해요.',
        ['loss','rebound']);
    }
    if(streak?.[2]==='승' && (level===null || level<10)){
      const short=g!==null && g<4;
      const expensive=g!==null && g>=4 && interest(g)>interest(g-4);
      return choose('win','연승 유지 비용',
        short?'경험치 구매에 필요한 4G가 부족해요. 지금은 상대 배치를 보고 딜러를 보호하세요.':
          expensive?'기본 이자 1G를 포기할 만큼 강한 기물을 바로 넣을 수 있었는지 확인하세요.':
          '상대를 정찰하고, 한 자리가 전투를 바꿀 때만 경험치를 사세요.',
        g!==null && g>=4?'경험치 한 번을 4G에 사면 '+rateAfter(4)+' 한 번으로 레벨이 오르는지도 확인하세요.':
          '지금 이길 수 있는 배치라면 불필요한 상점 새로고침을 줄일 수 있어요.',
        '추가할 유닛이 없으면 지금 가진 장비로 승리를 지키고 다음 이자를 챙기세요. 이 구간의 승리가 보장되는 것은 아니에요.',
        ['compound',phase===2?'manage':'scout']);
    }
    // An unnamed wearer can disprove a gap without establishing a unit or a role.
    if(front.length && back.length && worn(back)>=2 && !worn((facts.opening||own).filter(inFront))){
      return choose('gear','앞줄 장비 점검',
        '다음 공격 장비를 만들기 전에 앞줄 생존 시간을 확인하세요.',
        '식별한 후열에는 장비가 '+worn(back)+'개 보이고 앞줄 장비는 확인되지 않아요. 가려진 장비가 있을 수 있어요.',
        '이미 앞줄이 버틴다면 상대의 방어력이나 회복을 줄이는 수단이 있는지 살펴보세요.',
        ['items','mix',stage==='2-1'||stage==='3-2'||stage==='4-2'?'augment':'shred']);
    }
    if(phase>=4 && back.length>=2 && back.every(u=>u.column<=3||u.column>=5) &&
        (back.every(u=>u.column<=3)||back.every(u=>u.column>=5)) && worn(back)>=2){
      return choose('spread','후열 위치 비교',
        '광역 공격에 두 딜러가 같이 맞았다면 보조 딜러만 반대편으로 옮겨 비교하세요.',
        '잡힌 후열 '+back.length+'명이 '+(back[0].column<=3?'왼쪽':'오른쪽')+'에 몰려 있어요. 교전 중 움직인 위치일 수 있어요.',
        '오히려 주요 딜러가 단독으로 노출됐다면 분산보다 보호 기물을 가까이 두는 편이 나을 수 있어요.',
        ['position','scout']);
    }
    if(g===null || health.partial) return null;
    if(phase>=4 && level===8 && front.length && back.length && g>=8 && safeHp){
      return choose('cap','다음 레벨의 한 자리',
        '탱커와 딜러를 먼저 확인한 뒤, 한 자리를 추가할 가치가 있으면 레벨업하세요.',
        economy+' 2성 직전인 핵심 기물이 있다면 지금 레벨에서 보강하는 선택과 비교하세요.',
        '경험치를 산 뒤에도 넣을 기물의 구매비가 필요해요. 핵심 기물이 붙고 앞줄이 버티면 유료 리롤을 멈추세요.',
        ['tempo',phase>=5?'late':'manage']);
    }
    if(g>0 && g<50 && g%10===9){
      return choose('threshold','다음 이자까지 1G',
        '쓰지 않을 후보를 팔아 '+(g+1)+'G를 만들 수 있었는지 확인하세요.',
        base+'예요. 잔액이 1G 늘면 기본 이자도 1G 늘어요.',
        '승리 보상 등으로 이미 경계를 넘기거나 핵심 기물이 한 장만 더 있으면 2성이 될 때는 억지로 팔지 마세요.',
        ['income','loss']);
    }
    if(phase===2 && g!==null){
      return choose('opener','첫 전투력 확보',
        '상점에 바로 2성이 되는 기물이 있는지 먼저 보고, 지금 쓸 수 있는 완성 장비를 확인하세요.',
        economy,'연승을 노리기 어렵다면 쓰지 않을 후보만 정리하세요. 다음 조합에 유연하게 쓸 장비는 초반 2성에게 맡기는 방법도 있어요.',
        ['shift','open',stage==='2-1'?'manage':'start']);
    }
    if(g>=50 && (!target || !safeHp || level===null)){
      const max=Math.floor((g-50)/2);
      return choose('reserve','구매비부터 남기기',
        '기본 이자를 지키려면 상점을 새로고침하기 전에 기물 살 돈을 따로 남기세요.',
        economy+(max?' 구매비를 빼기 전에는 유료 리롤 최대 '+max+'회예요.':' 지금 리롤하면 이자가 줄어요.'),
        '연속으로 크게 지고 있다면 50G 유지보다 2성 보강을 먼저 비교하세요. 핵심 기물 가격을 모르면 횟수를 확정할 수 없어요.',
        ['economy','stage']);
    }
    return null;
  }
  return {book,chapters,evaluate,unreliable,adjacent,verifiedStreak,transition};
})();
if(typeof module!=='undefined')module.exports=LessonPlaybook;
