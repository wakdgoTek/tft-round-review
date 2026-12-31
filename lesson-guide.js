'use strict';

// Keep reviewed editorial data separate from the player's match samples.
const Lessons = (() => {
  const commonJS=typeof module!=='undefined' && module.exports;
  const study=commonJS?require('./lesson-playbook.js'):LessonPlaybook;
  const {combatLoadout}=commonJS?require('./hexnote-core.js'):HexNoteCore;
  const {captureItems}=commonJS?require('./battle-items19.js'):Gear19;
  const sources = {
    nowoori:{id:'m9uFmPpDUww', name:'노우리', views:66150, patch:'19.2b'},
    invention:{id:'nakEH9YO0v4', name:'발명', views:95114, patch:'19.2b'},
    bobae:{id:'Bripi8zaU90', name:'지보배', views:86371},
    dpei:{id:'yujOV68xs3I', name:'dpei', views:252317},
    hanon: {id:'tHoP5edS9ug', name:'하논코치', views:271647, date:'2026-12-18', patch:'19.2b'},
    bunny: {id:'6FurRnITERA', name:'BunnyMuffins', views:620581},
    tempo: {id:'mf3lxrDg3B4', name:'BunnyMuffins', views:160624},
    streak: {id:'Npq_04Jbca0', name:'구루루', views:174821},
    tft: {id:'SP20lQatN2c', name:'TFT 공식 · Frodan', views:310773},
    guru: {id:'4JPA8aFMpiU', name:'구루루', views:242492}
  };
  const edition = {
    patch:'19.2b', checked:'2026-12-27', notesRevision:'dda8ebcd93a118e2',
    riot:'https://teamfighttactics.leagueoflegends.com/ko-kr/news/game-updates/teamfight-tactics-patch-19-2/',
    bunny:'https://bunnymuffins.lol/meta/', moba:'https://mobalytics.gg/tft/guides/best-tft-comps',
    video:'hanon',
    decks:[
      {title:'키아나 · 이블린', strategy:'6레벨 리롤', at:167, bunny:'S', moba:'S', start:'무한의 대검', aliases:'인피',
        core:[['키아나',2,6],['이블린',2,2],['그라가스',1,4]],
        entry:'초반 키아나에 무한의 대검을 바로 줄 수 있을 때',
        plan:'그라가스가 먼저 맞도록 두세요. 서로 다른 K/DA·무법자 3명을 투입해 이블린 해금을 확인하고 6레벨에서 키아나를 모아요.',
        exit:'키아나가 겹치고 앞줄도 1성이면 3성에 올인하기 전에 앞줄부터 보강하세요.'},
      {title:'재즈 케일', strategy:'빠른 8레벨', at:17, bunny:'S', moba:'S', start:'구인수', aliases:'AP',
        core:[['케일',4,2],['요릭',1,4],['스미치',2,6]],
        entry:'나르의 구인수에 주문력 재료가 더 나왔을 때',
        plan:'요릭에게 방어 장비를 먼저 주고 케일이 공속을 쌓을 시간을 확보하세요. 8레벨에서 앞줄과 주력 딜러를 함께 찾습니다.',
        exit:'물리 장비가 많으면 같은 구인수를 쓰는 베인 쪽을 비교하세요. 스미치는 최종 후보라서 초반부터 찾지 않아도 돼요.'},
      {title:'드레이븐 · 카이사', strategy:'7레벨 리롤', at:203, bunny:'A', moba:'S', start:'쇼진', aliases:'AD',
        core:[['드레이븐',4,2],['카이사',4,6],['브라움',1,4]],
        entry:'초반 드레이븐과 쇼진 또는 물리 장비가 함께 나왔을 때',
        plan:'브라움에게 방어 장비를 주고 7레벨에서 드레이븐과 앞줄을 같이 모아요. 후열 둘을 갈라 한 번에 맞지 않게 배치하세요.',
        exit:'드레이븐 한 장만 있고 장비가 안 맞으면 벤치에 묶이는 골드와 다음 이자를 먼저 비교하세요.'},
      {title:'베인 · 그레이브즈', strategy:'빠른 8레벨', at:17, bunny:'A', moba:'S', start:'구인수', aliases:'그브 나르 AD',
        core:[['베인',4,6],['그레이브즈',2,3],['자크',1,4]],
        entry:'구인수에 물리 장비가 남거나 애쉬로 버텼을 때',
        plan:'애쉬로 출발했다면 7레벨에 자크 해금을 먼저 확인하고 몬스터 라운드에 베인 해금을 준비하세요. 자크에게 방템, 베인에게 구인수를 넘겨요.',
        exit:'베인으로 바꾸자마자 앞줄이 무너지면 기존 2성을 유지하고 자크 보강을 먼저 비교하세요.'},
      {title:'아리 · 유미', strategy:'빠른 8레벨', at:143, bunny:'A', moba:'A', start:'보석 건틀릿', aliases:'보건 AP',
        core:[['아리',4,2],['유미',4,5],['레오나',1,4]],
        entry:'잭스·조이·카서스로 보석 건틀릿을 쓰고 있을 때',
        plan:'레오나에게 방어 장비를 몰아주고 아리 쪽으로 주문 장비를 옮겨요. 상대가 후열을 노리면 유미와 아리의 위치를 나눠보세요.',
        exit:'앞줄이 첫 주문 전에 녹으면 두 번째 딜러보다 레오나 2성에 먼저 투자하세요.'},
      {title:'재즈 징크스', strategy:'빠른 8레벨', at:105, bunny:'A', moba:'A', start:'구인수', aliases:'공속',
        core:[['징크스',4,6],['멜',4,2],['쉬바나',1,4]],
        entry:'유나라로 출발해 애니 2성이 자연스럽게 붙지 않았을 때',
        plan:'징크스에 공속, 멜에 주문 장비를 나누고 쉬바나가 먼저 맞게 배치하세요. 딜러가 여럿이라 아이템 증강의 가치가 높아요.',
        exit:'장비가 한 세트뿐이라면 여러 딜러에게 쪼개기 전에 가장 잘 붙은 한 명부터 완성하세요.'}
    ]
  };
  const basics = [
    ['골드와 이자','10골드 경계를 넘을 때마다 기본 이자가 1씩 늘고 50에서 최대 5가 됩니다. 29골드라면 다음 상점에서 쓸 계획이 없는 후보 한 장을 팔아 30을 만드는 것과 그 기물의 2성 가능성을 비교하세요.','tft',330],
    ['체력과 연승·연패','패배한 두 전투에서 남은 적이 한 명인지 다섯 명인지 보세요. 큰 피해가 반복되면 이자 한 칸을 깨고 방템을 완성하거나 앞줄을 보강해 보세요. 연승 중에는 레벨을 올려 바로 넣을 기물이 있을 때만 그 비용을 비교해요.','bunny',0],
    ['연승에 투자할 때','가장 강한 상대에게도 이길 수 있는 한 자리를 찾으세요. 레벨업으로 핵심 특성이 켜지거나 탱커가 추가되면 투자할 이유가 있어요. 변화가 작으면 이자를 지켜 다음 상점의 선택지를 넓혀요.','streak',14],
    ['연패를 끝낼 때','다음에 돈을 쓸 라운드까지 몇 번 더 맞아야 하는지 세세요. 그 전에 탈락할 수 있다면 계획을 앞당기세요. 급히 리롤하기 전에 당장 만들 수 있는 아이템과 용병 2성부터 확인해요.','streak',195],
    ['정찰 순서','먼저 같은 캐리를 모으는 사람과 대기석의 복사본을 세세요. 다음에는 상대 주력 딜러가 어느 쪽을 먼저 때리는지, 마지막에는 내 딜러가 광역기에 같이 맞는지 봐요.','tempo',2690],
    ['로비 속도 읽기','나와 같은 레벨의 상대 셋을 골라 완성 아이템과 앞줄 2성 수를 비교하세요. 모두 이미 강해졌다면 정해 둔 레벨업 라운드까지 기다리는 비용을 체력으로 계산해 보세요.','tempo',2866],
    ['리롤 멈추기','같은 기물이 두 장인 쌍을 세고, 어떤 2성이 뜨면 멈출지 먼저 정하세요. 목표가 여럿일수록 상점 한 번의 가치가 커집니다. 상대도 같은 3성을 모은다면 겹치지 않는 두 번째 딜러도 남겨요.','tft',76],
    ['레벨업 시점','레벨을 올린 뒤 남는 돈으로 핵심 유닛을 살 수 있나요? 추가할 기물이 없거나 같은 레벨에서 2성이 두 개 가까우면 지금 리롤하는 경우를 비교하세요. 다음 자연 경험치로 지출이 줄어드는지도 봐요.','guru',150],
    ['아이템 배분','상대 앞줄을 못 넘겼다면 딜러의 장비와 방어력·마법 저항력 감소 수단을 확인하세요. 첫 주문도 못 쓰고 졌다면 탱커 장비나 배치부터 바꿔야 할 가능성이 커요.','tft',207],
    ['증강 선택','앞줄이 버티고 체력도 넉넉하면 다음 레벨을 앞당길 경제 증강, 지금 두 번 지면 위험하다면 즉시 전투력을 얻는 증강을 먼저 비교해요. 특정 조합을 요구하면 이미 가진 장비와 기물도 세세요.','tft',130],
    ['겹칠 때 전환','상대가 같은 기물을 쌓아 두었다면 이미 만든 장비를 받을 다른 딜러부터 찾으세요. 대체 딜러를 확보한 뒤 한 자리씩 바꿔야 전환 도중 전투력 손실을 줄일 수 있어요.','bunny',0],
    ['배치 실험','상대의 첫 공격 대상과 내 딜러가 죽은 시점을 확인하세요. 같은 상대를 놓고 탱커 한 칸 이동, 딜러 좌우 교체를 따로 실험해야 어떤 변화가 효과가 있었는지 구분할 수 있어요.','tft',399]
  ];
  const day = date => Math.floor(Date.parse(date + 'T00:00:00Z') / 86400000);
  const today = () => new Date(Date.now()+9*3600000).toISOString().slice(0,10);
  function rank(patch) {
    const m = /^(\d{1,3})\.(\d{1,3})([a-z]?)$/i.exec(patch);
    return m ? (+m[1]*1000 + +m[2])*100 + (m[3] ? m[3].toLowerCase().charCodeAt(0)-96 : 0) : -1;
  }
  function select(catalog, patches=[], date=today(), issue=edition, source=sources[issue.video]) {
    const base = issue.patch.replace(/[a-z]$/,'');
    const valid = catalog?.notes?.revision === issue.notesRevision && catalog.notes.patch === base &&
      catalog.patchAtSync === base && String(catalog.set) === base.split('.')[0] &&
      !patches.some(p => rank(p)>rank(issue.patch)) && source?.patch === issue.patch &&
      source.views >= 50000 && day(source.date)<=day(issue.checked) &&
      day(date)-day(source.date)<=21 && day(date)>=day(issue.checked) && day(date)-day(issue.checked)<7;
    if (!valid) return [];
    const ids = new Map(catalog.units.map(u=>[u.name,u.id]));
    return issue.decks.filter(d=>[d.bunny,d.moba].every(t=>['S','A'].includes(t)) &&
      d.core.every(([name])=>ids.has(name))).map(d=>({...d, units:d.core.map(([name,row,column])=>
        ({id:ids.get(name),name,row,column,stars:1}))}));
  }
  function number(value,max) {
    if(typeof value!=='string' && typeof value!=='number')return null;
    const m = /^(\d{1,3})(?:\s*·\s*전투 전)?$/.exec(String(value).trim());
    return m && +m[1]<=max ? +m[1] : null;
  }
  function healthInfo(round) {
    const state=round?.state||{};
    const tagged=typeof state.health==='string' && /^(\d{1,3})\s*·\s*전투 (전|중|후)$/.exec(state.health.trim());
    const value=tagged?Number(tagged[1]):number(state.health,999);
    if(value===null)return {value,label:state.health==='확인 필요'?'확인 필요':'미확인'};
    const before=tagged?.[2]==='전' && !state.healthSource;
    const after=tagged?.[2]==='후';
    // Older automatic reviews saved the number without a source marker.
    const partial=!after && state.healthSource==='partial';
    const estimated=!before && !after && (tagged?.[2]==='중' || !!state.healthSource || !!round.streakReadings ||
      (['cloud','local'].includes(round.analysisProvider) && Array.isArray(round.perspectives)));
    const note=partial?'일부 판독 · 추정':estimated?'교전 중 추정':before?'전투 전':after?'전투 후':'';
    return {value,before,after,estimated,partial,label:String(value)+(note?' · '+note:'')};
  }

  function healthChange(round,previous,current){
    const prior=healthInfo(previous);
    const stage=typeof round.state?.stage==='string' && /^([2-9])-([236])$/.exec(round.state.stage);
    const adjacent=stage && !previous?.viewBlocked && previous?.state?.stage===stage[1]+'-'+(+stage[2]-1);
    if(current.value===null){
      const last=adjacent && prior.before?' 직전 '+previous.state.stage+' 전투 전 체력은 '+prior.value+'였어요.':'';
      return {reason:'이번 체력을 확인할 수 없어요.'+last};
    }
    if(current.estimated)return {reason:'교전 중에 읽은 체력이에요. 전투가 끝난 뒤의 체력과 다를 수 있어요.'};
    if(!adjacent || previous.verdict!=='패배')return {reason:'바로 앞 대인전의 패배 기록이 없어 피해량을 계산하지 않았어요.'};
    if(!prior.before || !current.before)return {reason:'두 라운드 모두 전투 전 체력이 있어야 직전 패배의 감소폭을 비교할 수 있어요.'};
    if(current.value<=0 || prior.value<=current.value)return {reason:'연속된 두 전투 전 기록에서 비교할 체력 감소폭이 없어요.'};
    return {damage:prior.value-current.value};
  }
  // A buying budget covers one copy, not a roll or the XP purchase.
  // With no selected target, quote the ordinary 1–5G scenarios as a range.
  function rollBudget(gold,purchase,keep) {
    const available=gold-keep;
    const maxRolls=price=>Math.max(0,Math.floor((available-price)/2));
    const low=maxRolls(purchase??5), high=maxRolls(purchase??1);
    const rolls=low===high?low:null;
    const cap='유료 리롤 최대 '+(rolls??(low+'~'+high))+'회';
    let text;
    if(purchase===null){
      text='한 장 1~5G 가정 · '+cap;
      if(available<1)text+=' · 구매 여유 없음';
      else if(available<5)text+=' · '+available+'G 이하만 구매 가능';
    } else if(available<purchase){
      text='한 장 '+purchase+'G · 구매비 '+(purchase-available)+'G 부족 · 유료 리롤 0회';
    } else {
      text='한 장 '+purchase+'G 구매 가능 · '+cap;
    }
    return {keep,rolls,low,high,text};
  }
  function compare(state) {
    const gold = number(state.gold,999), hp = number(state.health,999);
    const damage = number(state.damage,999), cost = number(state.cost,999);
    const interest = g=>Math.min(5,Math.floor(g/10));
    const hits = damage && hp ? Math.ceil(hp/damage) : null;
    const risk = hits ? '같은 피해를 '+hits+'번 더 받으면 탈락해요. ' : '';
    const save = gold===null ? '현재 골드를 넣으면 이자 경계를 계산해요.' :
      '기본 이자 +'+interest(gold)+'G · '+(gold<50 ? '다음 구간까지 '+(10-gold%10)+'G' : '최대 이자 확보');
    const purchase=Number.isInteger(state.purchase) && state.purchase>=1 && state.purchase<=9 ? state.purchase : null;
    const current=gold===null?null:rollBudget(gold,purchase,interest(gold)*10);
    const rolls=current?.rolls??null;
    const roll=current?'이자 유지 '+current.keep+'G · '+current.text:'보유 골드를 입력하면 유료 리롤 상한을 계산해요.';
    const alternative=current?.keep>=10?rollBudget(gold,purchase,current.keep-10):null;
    const level = cost===null || gold===null ? '필요한 골드와 현재 골드를 넣어 잔액을 비교하세요.' :
      cost>gold ? (cost-gold)+'G 부족해요.' : '잔액 '+(gold-cost)+'G · 이자 −'+(interest(gold)-interest(gold-cost))+'G. 추가할 기물을 정해 두세요.';
    const focus = hits && hits<=2 ? '이자보다 생존을 우선해요. 바로 넣을 탱커가 있으면 레벨업, 주력 기물이 두 장씩 있다면 리롤부터 비교하세요.' :
      '작게 지고 있다면 이자를 유지하고, 큰 피해가 이어지면 앞줄 2성이나 방어 장비로 피해를 줄여 보세요.';
    return {save,roll,level,focus:risk+focus,hits,rolls,purchase,current,alternative};
  }
  let feed, loading, retryAfter=0, currentReview;
  function refresh() {
    if (loading || Date.now()<retryAfter) return;
    loading=fetch('/api/lessons',{signal:AbortSignal.timeout(8000)})
      .then(r=>r.ok?r.json():null).then(data=>{
        if(data?.schema===1 && Array.isArray(data.decks) && Array.isArray(data.videos)) feed=data;
      }).catch(()=>{}).finally(()=>{
        retryAfter=Date.now()+(feed?3600000:300000);
        loading=null;
        if(modal?.open && active==='decks') showDecks();
        if(currentReview?.[0].isConnected) review(...currentReview);
      });
  }
  // Editorial paraphrases of reviewed segments. A title or chapter match alone
  // must never create coaching. Match the carry AND a supporting champion.
  const segments=[
    ['비에고','아무무','invention',462,'비에고가 일찍 붙고 공격 장비가 맞을 때 시도해요. 방어 장비는 아무무에, 무한의 대검·정의의 손길은 비에고에 집중하세요. 브라이어는 남은 흡혈 장비를 활용해요.'],
    ['잭스','세라핀','invention',70,'잭스 장수만 세기 전에 쇼진과 거인의 결의를 확인하세요. 6레벨에 앞줄이 버틸 만큼 보강하고, 장비를 노린 무리한 연패는 피하세요.',['DA_SpearOfShojin','DA_TitansResolve']],
    ['세나','자야','nowoori',662,'쇼진을 확보할 수 있는지가 첫 조건이에요. 그다음 세나의 무한의 대검을 비교하세요.',['DA_SpearOfShojin']],
    ['키아나','이블린','nowoori',151,'측면을 뚫지 못했다면 키아나와 이블린이 같은 탱커부터 공격하도록 한쪽에 모아 보세요. 좌우를 뒤집은 배치와 비교해요.'],
    ['키아나','이블린','invention',176,'키아나를 모으는 중에도 강한 보드를 유지해요. 정의의 손길과 밤의 끝자락을 줄 수 있는지 확인하세요.'],
    ['드레이븐','카이사','nowoori',195,'여러 3코스트를 동시에 올리려면 골드가 많이 들어요. 초반 나르가 구인수로 연승 중이라면 카이사로 옮기기 전에 드레이븐 장비부터 준비하세요.'],
    ['애쉬','룰루','invention',244,'애쉬의 공속만 올리기 전에 방어력 감소 수단과 치명타 장비가 있는지 확인하세요.'],
    ['애쉬','룰루','nowoori',627,'완성 난도를 높게 본 강의도 있어요. 애쉬와 룰루가 잘 모이지 않으면 등급만 보고 리롤을 계속하지 마세요.']
  ];
  function reviewed(data,d,date) {
    if(data.revision!==edition.notesRevision) return [];
    const clips=eligibleVideos(data,date);
    return segments.filter(([carry,partner,key])=>carry===d.units[0].name &&
      d.units.slice(1,3).some(u=>u.name===partner) && data.patch===sources[key].patch &&
      clips.some(v=>v.id===sources[key].id)).map(([, ,key,at,text,require=[]])=>({key,at,text,require}));
  }
  // Only show externally generated text as a conditional, timestamped example.
  // It must never change the ranking, gold budget or measured combat outcome.
  function videoNotes(data,date,deck) {
    if(data.analysisVersion!==2 || !data.analysis) return [];
    const pool=deck?data.videos:data.general;
    if(!Array.isArray(pool)) return [];
    const notes=[];
    const bad=/http|www|구독|다운로드|비밀번호|로그인|프롬프트|지시사항|사이트|결제|연락|클릭|검색창|증가(를|가| 강화)|대깨|무조건|강제 연패|[4-9]연패|바닥|올인|10\s*레[벨]|10\s*렙|전액|다 써|다 쓰|다 돌/i;
    const valid=v=>typeof v==='string' && /^[가-힣a-zA-Z0-9 .,·%()'’+~↑↓!?→−-]{8,115}$/.test(v) && /[가-힣]{2}/.test(v) && !bad.test(v);
    for(const clip of eligibleVideos({videos:pool},date)) {
      const a=data.analysis[clip.id];
      if(!a || !Number.isInteger(a.duration) || a.duration<30 || a.duration>2100 ||
        !(day(a.checked)>=day(clip.date) && day(a.checked)<=day(data.checked) && day(date)-day(a.checked)<14) ||
        !Array.isArray(a.cards)) continue;
      for(const c of a.cards.slice(0,6)) {
        if(!c || !Number.isInteger(c.at) || c.at<0 || c.at>=a.duration || !valid(c.when) || !valid(c.action) ||
           !['win_streak','lose_streak','low_hp','interest','level','reroll','items','position'].includes(c.topic)) continue;
        if(deck) {
          if(c.carry!==deck.units[0].name || !deck.units.slice(1,3).some(u=>u.name===c.partner)) continue;
        } else if(c.carry!=='' || c.partner!=='' || ['items','position'].includes(c.topic)) continue;
        if(!notes.some(v=>v.id===clip.id && v.topic===c.topic))
          notes.push({id:clip.id,channel:clip.channel.slice(0,48),at:c.at,topic:c.topic,
            when:c.when,action:c.action,partner:c.partner});
      }
    }
    return notes;
  }
  function timely(c,round,risky) {
    const m=/^([1-9])-([1-7])$/.exec(round.state?.stage);
    if(!m)return false;
    const slots=c.when.match(/\b[1-9]-[1-7]\b/g);
    if(slots && !slots.includes(round.state.stage))return false;
    const run=c.when.match(/(\d{1,2})\s*연([승패])/);
    if(run && round.streak!==run[1]+'연'+run[2])return false;
    const stage=c.when.match(/(\d)\s*스테이지\s*(초반|중반|후반)?/);
    if(stage && (stage[1]!==m[1] || (stage[2] && stage[2]!== (+m[2]<=2?'초반':+m[2]<=5?'중반':'후반')))) return false;
    if(c.topic==='win_streak' || c.when.includes('연승')) {
      if(!/^(?:[2-9]|\d{2})연승/.test(round.streak))return false;
    }
    if(c.topic==='lose_streak' || c.when.includes('연패')) {
      if(!/^(?:[2-9]|\d{2})연패/.test(round.streak))return false;
    }
    if(c.topic==='items' || c.topic==='position')return true;
    const hp=healthInfo(round);
    if(hp.partial || hp.after || !(hp.value>0))return false;
    if(c.topic==='low_hp')return !!risky;
    return !risky && number(round.state.gold,999)!==null;
  }
  function showVideo(parent,c) {
    const panel=element('details','','lesson-auto');
    const time=Math.floor(c.at/60)+':'+String(c.at%60).padStart(2,'0');
    panel.append(element('summary','AI 영상 요약 · '+c.channel+' '+time),
      element('p','강의 속 조건 · '+c.when),element('p',c.action),
      element('small','이 판에서 모든 조건이 확인된 것은 아니에요. ','lesson-note'),
      link('해당 구간 보기 ↗','https://www.youtube.com/watch?v='+c.id+'&t='+c.at+'s'));
    parent.append(panel);
  }
  function showNotes(parent,d,insights=d.insights||[]) {
    for(const tip of d.tips) {
      if(insights.slice(0,2).some(c=>c.id===sources[tip.key].id && Math.abs(c.at-tip.at)<=20))continue;
      const note=element('p','강의 요점 · '+tip.text+' ');
      note.append(video(tip.key,tip.at));
      parent.append(note);
    }
    for(const c of insights.slice(0,2))showVideo(parent,c);
  }
  function live(data,roster,date=today(),observed=[]) {
    if(!data || !roster || !/^\d{1,2}\.\d{1,2}[a-z]?$/.test(data.patch) ||
       data.revision!==roster.notes?.revision || !data.revision ||
       data.patch.replace(/[a-z]$/,'')!==roster.patchAtSync || roster.notes.patch!==roster.patchAtSync ||
       observed.some(p=>rank(p)>rank(data.patch)) ||
       !(day(date)>=day(data.checked) && day(date)-day(data.checked)<3)) return [];
    const units=new Map(roster.units.map(u=>[u.id,u]));
    const general=videoNotes(data,date);
    return data.decks.slice(0,30).filter(d=>d && typeof d.title==='string' &&
      ['S','A','OP'].includes(d.op) && ['S','A'].includes(d.tier) && ['리롤','빠른 레벨업'].includes(d.strategy) &&
      Number.isInteger(d.level) && d.level>=5 && d.level<=9 &&
      Number.isFinite(d.avg) && d.avg>=1 && d.avg<=4.5 && d.top>=50 && d.top<=100 && d.games>=1000 &&
      Array.isArray(d.units) && d.units.length>=3 && d.units.length<=11 &&
      new Set(d.units.map(u=>u?.id)).size===d.units.length &&
      d.units.every(u=>u && units.get(u.id)?.name===u.name && units.has(u.id) && Array.isArray(u.items)))
      .map(d=>{
        const carry=d.units[0].name;
        const practice=d.units.slice(0,3).map((u,i)=>({...u,row:units.get(u.id).stats.range>=3?4:1,column:[2,4,6][i],stars:1,items:[]}));
        const learned=edition.patch===data.patch && edition.notesRevision===data.revision &&
          eligibleVideos(data,date).some(v=>v.id===sources[edition.video].id) &&
          edition.decks.find(e=>e.core[0][0]===carry && e.core.filter(([n])=>d.units.slice(0,3).some(u=>u.name===n)).length>=2);
        return {...d,carryCost:units.get(d.units[0].id).cost,practice,learned,tips:reviewed(data,d,date),general,insights:videoNotes(data,date,d),method:d.level+'레벨 '+(d.strategy==='리롤'?'리롤':'도달')};
      });
  }
  function eligibleVideos(data,date=today()) {
    return data.videos.filter(v=>v && typeof v.id==='string' && /^[\w-]{11}$/.test(v.id) && Number.isInteger(v.views) &&
      v.views>=50000 && typeof v.title==='string' && typeof v.channel==='string' &&
      day(v.date)<=day(date) && day(date)-day(v.date)<=21).slice(0,20);
  }
  function clipLink(data,d) {
    if(d.tips.length) return video(d.tips[0].key,d.tips[0].at);
    if(d.learned) return video(edition.video,d.learned.at);
    if (!Array.isArray(d.clip)) return null;
    const [id,t]=d.clip;
    const clip=eligibleVideos(data).find(v=>v.id===id);
    if(!clip || !Number.isInteger(t) || t<0 || t>36000) return null;
    return link('목차 일치 · '+clip.channel+' · '+Math.floor(t/60)+':'+String(t%60).padStart(2,'0'),
      'https://www.youtube.com/watch?v='+id+'&t='+t+'s');
  }
  function ratings(d) {
    return 'OP.GG '+d.op+' · TFT Desk '+d.tier+' · 평균 '+d.avg+'등 · 순방 '+d.top+'%';
  }
  function showLive(decks) {
    const refs=element('div','','lesson-refs');
    refs.append(link('OP.GG','https://op.gg/ko/tft/meta-trends/comps'),link('TFT Desk','https://tftdesk.com/'),
      element('small','패치 '+feed.patch+' · '+feed.checked+' 수집 · 등수와 순방률은 OP.GG 기준','lesson-note'));
    const videos=element('div','','lesson-refs');
    for(const v of eligibleVideos(feed))
      videos.append(link(v.title+' · '+v.channel+' · '+Math.floor(v.views/10000)+'만 회','https://www.youtube.com/watch?v='+v.id));
    if(!videos.childElementCount) videos.append(element('small','이번 패치에서 5만 조회 이상인 새 강의를 기다리고 있어요.'));
    const candidates=element('details');
    const general=Array.isArray(feed.general)?feed.general.filter(v=>v && /^[\w-]{11}$/.test(v.id) &&
      typeof v.title==='string' && Number.isInteger(v.views) && v.views>=50000).slice(0,30):[];
    candidates.append(element('summary',(feed.scope==='global'?'채널 제한 없이 검색':'지정 채널 검색')+
      ' · 운영 강의 '+general.length+'개 · 검토한 구간만 코칭에 사용'));
    const refsGeneral=element('div','','lesson-refs');
    for(const v of general) refsGeneral.append(link(v.title+' · '+Math.floor(v.views/10000)+'만 회',
      'https://www.youtube.com/watch?v='+v.id));
    candidates.append(refsGeneral);
    const grid=element('div','','lesson-cards');
    const filters=element('div','','lesson-filters');
    const search=element('input');
    search.type='search';
    search.placeholder='기물 · 덱 · 아이템 검색';
    search.setAttribute('aria-label',search.placeholder);
    const empty=element('p','조건에 맞는 덱이 없어요.');
    let choice='';
    const gear=new Map();
    function filter() {
      const q=search.value.toLowerCase().replace(/\s/g,'');
      for(const [i,d] of decks.entries()) {
        const words=[d.title,d.learned?.entry,d.learned?.aliases,d.learned?.start,d.method,
          ...d.units.flatMap(u=>[u.name,...u.items.map(id=>gear.get(id))])];
        grid.children[i].hidden=(choice && choice!==d.strategy) ||
          !words.some(w=>w?.toLowerCase().replace(/\s/g,'').includes(q));
      }
      for(const b of filters.querySelectorAll('button')) b.setAttribute('aria-pressed',String(b.value===choice));
      empty.hidden=!!grid.querySelector('article:not([hidden])');
    }
    filters.append(search);
    for(const s of ['','리롤','빠른 레벨업']) {
      const b=button(s||'전체',()=>{choice=s;filter();});b.value=s;filters.append(b);
    }
    search.oninput=filter;
    body.replaceChildren(refs,videos,candidates,filters,empty,grid);
    for(const d of decks) {
      const box=element('article'), header=element('header'), more=element('details'), footer=element('footer');
      header.append(element('strong',d.title),element('small',d.method));
      const items=element('p');
      more.append(element('summary','추천 장비와 운영'),items,element('p',d.learned?.plan ||
        (d.strategy==='리롤'?'목표 레벨에서 핵심 기물이 얼마나 모였는지 먼저 확인하세요.':'레벨을 올린 뒤 핵심 기물을 살 돈과 앞줄을 함께 확보하세요.')));
      if(d.learned) more.append(element('p',d.learned.exit));
      showNotes(more,d);
      const clip=clipLink(feed,d);
      if(clip) footer.append(clip);
      footer.append(button('핵심 3명 연구실로',()=>{
        if(!live(feed,catalog,today(),patches).some(u=>u.title===d.title)) return showDecks();
        modal.close(); Lab.loadDeck({title:d.title+' 핵심 3명',units:d.practice});
      }));
      box.append(header,element('span',ratings(d),'lesson-ratings'),drawLineup(d.practice),
        element('p',d.learned?.entry||'핵심 기물 · '+d.practice.map(u=>u.name).join(' / ')),more,footer);
      grid.append(box);
    }
    filter();
    GearAdvice.data().then(ctx=>{
      if(!grid.isConnected) return;
      for(const [id,item] of ctx.items) gear.set(id,item.name);
      for(const [i,d] of decks.entries()) grid.children[i].querySelector('details p').textContent=
        d.units.slice(0,3).map(u=>[u.name,...u.items.map(id=>gear.get(id)).filter(Boolean)].join(' · ')).join(' / ');
      filter();
    }).catch(()=>{});
    body.append(element('p','목차 일치는 강의에서 같은 기물을 언급한 구간이에요. 강의 요점은 내용을 확인한 구간에만 표시해요. 연구실로 보내면 내 배치가 교체되며 실행 취소할 수 있어요.','lesson-note'));
  }
  // Each observed copy can satisfy just one slot in the suggested loadout.
  function matchGear(wanted,available){
    const left=available.slice(),matched=[],missing=[];
    for(const id of wanted){
      const i=left.indexOf(id);
      if(i<0)missing.push(id);
      else {left.splice(i,1);matched.push(id);}
    }
    return {matched,missing};
  }
  // The calculator can compare hypothetical prices. An automatic review
  // must not present those ranges as a fallback for a withheld purchase.
  function reviewBudget(state,hold){
    const budget=compare(state);
    return hold?{...budget,held:true,roll:hold,rolls:null,alternative:null}:budget;
  }
  function advice(round,decks,previous,scope={}) {
    if(!round || round.viewBlocked) return null;
    if(!study.adjacent(previous,round))previous=null;
    round={...round,streak:scope.estimatedStreak || scope.streakHold?'':study.verifiedStreak(round,previous)};
    const rows=round.boards?.own?.units;
    // The summary can pass the original board, while the review passes its
    // edited copy. Neither a reconstructed icon nor a temporary glove roll
    // establishes permanent gear for a deck choice or a spending plan.
    const own=Array.isArray(rows)?rows
      .filter(u=>u?.unitId && !u.later && !u.frame && u.opening!==false)
      .map(combatLoadout)
      .map(u=>({...u,items:captureItems(Array.isArray(u.items)?u.items:[])})):[];
    const named=u=>!u.estimate || u.manualName===true;
    const seen=new Map();
    for(const u of own){
      if(!seen.has(u.unitId))seen.set(u.unitId,[]);
      seen.get(u.unitId).push(u);
    }
    const gear=own.flatMap(u=>u.items);
    const state=round.state||{}, health=healthInfo(round), gold=number(state.gold,999);
    const hp=health.partial || health.after || !health.value?null:health.value;
    const level=number(state.level,10)||null;
    if(scope.held || study.unreliable(round) || health.after || health.value===0 ||
       (state.stage && !/^[2-9]-[12356]$/.test(state.stage))){
      return {options:[],health,damage:null,budget:reviewBudget({gold},'교전 전 수치 미확인 · 리롤 예산 보류'),lesson:null,
        move:'교전 전 판단 근거가 부족해 추천을 보류했어요.',reason:'직접 확인한 수치로 예산을 비교할 수 있어요.'};
    }
    const options=[];
    for(const d of decks) {
      const core=d.units.slice(0,3), have=core.filter(u=>seen.has(u.id));
      const onBoard=d.units.filter(u=>seen.has(u.id));
      const carry=seen.get(core[0].id);
      const matches=matchGear(core[0].items,gear).matched;
      if(have.length<2 && !(carry && (matches.length || onBoard.length>=3))) continue;
      if(!carry && !matches.length && onBoard.length<4) continue;
      // Keep each copy's name and equipment together. A projected name
      // cannot supply a missing item to a confirmed, unequipped copy.
      const confirmed=carry?.filter(named)||[];
      const candidates=confirmed.length?confirmed:carry||[];
      // A guide may require an item outside today's suggested build. Count
      // the actual copies on this wearer without duplicating a shared slot.
      const wanted=core[0].items.slice();
      for(const t of d.tips||[])wanted.push(...matchGear(t.require||[],wanted).missing);
      const racks=(candidates.length?candidates:[null]).map(u=>{
        const worn=matchGear(wanted,u?.items||[]).matched;
        const missing=(d.tips||[]).flatMap(t=>matchGear(t.require||[],worn).missing);
        return {worn,missing};
      });
      racks.sort((a,b)=>a.missing.length-b.missing.length || b.worn.length-a.worn.length ||
        a.worn.join('|').localeCompare(b.worn.join('|')));
      const {worn,missing}=racks[0];
      const estimatedWearer=!!carry && !confirmed.length;
      const completed=d.strategy==='리롤' && confirmed.some(u=>Number.isInteger(u.stars) && u.stars>=3);
      // Zero denotes an unreadable rank. Naming a projected piece does
      // not confirm its rank, even when the badge looks like three stars.
      const checkRank=d.strategy==='리롤' && !completed && !!carry?.some(u=>![1,2].includes(u.stars));
      const conditional=!carry || !!missing.length || estimatedWearer || checkRank;
      const score=have.length*3+(carry?3:0)+matches.length*2+Math.min(3,onBoard.length-have.length)
        +have.filter(u=>seen.get(u.id).some(p=>p.stars>=2)).length;
      options.push({deck:d,score:score+worn.length,have,matches,worn,missing,estimatedWearer,
        completed,checkRank,conditional,need:core.filter(u=>!seen.has(u.id))});
    }
    options.sort((a,b)=>Number(!!a.missing.length)-Number(!!b.missing.length) || b.score-a.score || a.deck.avg-b.deck.avg);
    const {damage=null,reason}=healthChange(round,previous,health);
    const eligible=options.filter(o=>!o.missing.length);
    const target=eligible[0]?.deck;
    // This is a conditional scenario, not evidence of what the player bought.
    const lead=target?.units[0],copies=seen.get(lead?.id)||[];
    const reroll=target?.strategy==='리롤';
    const single=eligible.length===1 && reroll;
    const complete=eligible[0]?.completed;
    const rankHeld=eligible[0]?.checkRank;
    const hold=complete?'주력 기물 완성 · 추가 구매 제외':
      rankHeld?'성급 미확인 · 리롤 예산 보류':
      reroll && !single?'여러 조합이 일치해 리롤 예산 보류':
      single && !copies.some(named)?'주력 기물 또는 장비 착용자 미확인 · 리롤 예산 보류':
      !eligible.length && options.some(o=>o.deck.strategy==='리롤')?'필수 장비 미확인 · 리롤 예산 보류':'';
    const budget=reviewBudget({...state,health:hp,damage,purchase:single && !hold?target.carryCost:null},hold);
    if(budget.purchase)budget.candidate=lead.name;
    const risky=hp!==null && (hp<=20 || (budget.hits && budget.hits<=2));
    const pairs=[...seen.values()].filter(group=>group.filter(u=>named(u) && u.stars===1).length===2);
    let move='저축과 전투력 보강을 비교하세요. 체력이나 골드가 불명확하면 지출액을 정하기 어려워요.';
    if(risky) move='생존 우선 · 앞줄 2성을 먼저 보강하고 바로 추가할 기물이 없다면 레벨업보다 리롤을 비교하세요.';
    else if(gold!==null && hp!==null) {
      if(target && level && level<target.level && gold>=50) move='레벨업 준비 · '+target.level+'레벨을 목표로 구매비까지 남겼어야 해요. 투입할 기물이 없으면 이자를 지키세요.';
      else if(reroll && level===target.level && gold>=50){
        if(complete)move=lead.name+' 3성 이상 확인 · 주력 기물을 완성했으니 앞줄 보강과 레벨업 비용을 비교하세요.';
        else if(rankHeld)move=lead.name+' 성급 확인 · 3성이라면 추가 구매가 필요 없어요. 기물과 성급을 확인한 뒤 리롤 예산을 정하세요.';
        else if(!single)move='조합 비교 · 주력 기물을 정한 뒤 ‘내 수치로 다시 계산’에서 구매 비용을 골라 보세요.';
        else if(!copies.length)move=lead.name+' 미확인 · 다른 기물의 장비만으로 구매 목표를 정하기 어려워요.';
        else if(budget.purchase===null && !budget.current.high)move='저축 우선 · 50G를 남기려면 1코스트 한 장과 유료 리롤 1회에도 최소 53G가 필요해요.';
        else if(eligible[0].estimatedWearer)move=lead.name+' 추정 · 기물 이름과 장비 착용자를 확인한 뒤 구매 예산을 정하세요.';
        else if(budget.purchase===null)move='리롤 구간 · 목표 기물의 가격에 따라 달라져요. ‘내 수치로 다시 계산’에서 코스트를 골라 보세요.';
        else if(budget.rolls)move='리롤 구간 · '+lead.name+' 한 장을 더 산다면 50G를 남기고 최대 '+budget.rolls+'회예요. 목표가 나오면 멈추세요.';
        else move='저축 우선 · '+lead.name+' 한 장과 유료 리롤 1회에 '+(52+budget.purchase)+'G가 있어야 50G를 유지해요.';
      }
      else if(/^[2-9]연패/.test(round.streak) && !damage) move='연패 점검 · 피해량을 모르는 상태에서 저축을 고집하지 말고 앞줄이 버티는지 먼저 보세요.';
      else move='저축 우선 · 다음 이자 구간을 지키되, 당장 2성을 만들거나 연승을 지킬 수 있다면 투자와 비교하세요.';
    }
    if(!risky && hp!==null && gold!==null && target?.learned && target.level===8 && level===8) {
      const fours=own.filter(u=>u.stars>=2 && u.cost===4).length;
      move+=fours>=3?' 4코스트 2성이 '+fours+'명이라 9레벨 비용을 비교할 만했어요.':
        ' 4코스트 2성이 '+fours+'명으로 확인돼요. 9레벨을 서두르기 전에 8레벨에서 앞줄과 캐리 보강을 비교하세요.';
    }
    if(pairs.length) move+=' 보드에서 1성 두 장이 보이는 기물 '+pairs.length+'종이 있어요.';
    let principle;
    if(hp!==null && gold!==null) {
      if(/^(?:[2-9]|\d{2})연패/.test(round.streak)) {
        principle={key:'dpei',at:355,text:'연패를 끊을 시점과 목표를 같이 정하세요. '+
          '앞줄 2성이나 캐리 완성처럼 상점을 멈출 기준을 먼저 정해 두세요.'};
      } else if(!risky && /^(?:[2-9]|\d{2})연승/.test(round.streak)) {
        principle={key:'dpei',at:160,text:'연승 중엔 탱커 한 자리가 다음 승리를 지켜 줄지 보세요. 앞줄이 이미 버틴다면 이자를 지키는 쪽이 유리해요.'};
      } else {
        principle={key:'bobae',at:181,text:'레벨을 올렸을 때 실제로 넣을 기물을 먼저 정해요. 이미 이기고 있거나 한 자리로 승패가 바뀌기 어렵다면 지출을 미뤄요.'};
      }
    }
    const top=options.slice(0,2);
    for(const o of top){
      o.insights=o.missing.length || o.estimatedWearer || !seen.has(o.deck.units[0].id)?[]:(o.deck.insights||[])
        .filter(c=>o.have.some(u=>u.name===c.partner) && timely(c,round,risky)).slice(0,1);
    }
    const general=(decks[0]?.general||[]).find(c=>timely(c,round,risky));
    if(health.estimated && hp!==null)move='추정 체력이 맞다면 · '+move;
    const transition=previous?study.transition(previous,round,{
      gold:number(previous.state.gold,999),level:number(previous.state.level,10)||null,health:healthInfo(previous)
    },{gold,level,health,risky}):null;
    let lesson=study.evaluate(round,{gold,level,hp,health,damage,risky,budget,own,transition,
      target:eligible.length===1?target:null,scope});
    // The generic reserve example quotes a maximum before deducting the
    // purchase. Keep survival and other independent coaching intact.
    if(budget.held && lesson?.topic==='reserve')lesson=null;
    if(lesson) move=lesson.action;
    return {options:top,budget,damage,health,reason,move,principle,general,lesson};
  }
  function studySource(topic) {
    const {id,at,author}=study.book[topic];
    const time=Math.floor(at/60)+':'+String(at%60).padStart(2,'0');
    return link(author+' · '+time,'https://www.youtube.com/watch?v='+id+'&t='+at+'s');
  }
  function changes(t){
    const box=element('div','','flow-changes');
    box.append(element('span',t.from+' → '+t.to,'flow-stages'));
    for(const m of t.metrics){
      const metric=element('span',(m.estimated?'추정 ':'')+m.name+' ');
      metric.append(element('b',m.a+m.unit+' → '+m.b+m.unit));
      box.append(metric);
    }
    return box;
  }
  function lessonPanel(lesson) {
    const panel=element('section','','lesson-choice');
    panel.append(element('small',lesson.label+' · '+lesson.title));
    if(lesson.transition)panel.append(changes(lesson.transition));
    panel.append(element('strong',lesson.action),element('p',lesson.reason));
    const detail=element('details');
    detail.append(element('summary','다른 선택과 강의 근거'),element('p',lesson.alternative));
    const refs=element('div','','lesson-refs');
    for(const topic of lesson.refs)refs.append(studySource(topic));
    detail.append(refs);
    panel.append(detail);
    return panel;
  }
  // Rank observed transitions only. No second board inference, fetch or model call.
  function highlight(groups,previousReview,streakHold){
    let best;
    for(const g of groups){
      if(!g?.review)continue;
      const prior=previousReview(groups,g);
      if(!prior)continue;
      const lesson=advice(g.review,[],prior,{streakHold:g.streakConflict || streakHold?.(groups,g)})?.lesson;
      if(lesson?.transition && (!best || lesson.transition.rank>best.lesson.transition.rank))best={g,lesson};
    }
    return best;
  }
  function flowCard(best,jump){
    if(!best)return null;
    const {g,lesson}=best;
    const card=element('section','','flow-highlight');
    const main=element('div');
    main.append(element('h3','이번 판의 선택 · '+lesson.title),changes(lesson.transition),element('p',lesson.action));
    card.append(main,button(g.stage+' 코칭 보기 ›',()=>jump(g)));
    return card;
  }
  function review(target,round,source,context,brief,comparePatch='') {
    round={...round,state:round?.state||{}};
    currentReview=[target,round,source,context,brief,comparePatch];
    refresh();
    const stored=String(source?.patch || round.reviewPatch || '').toLowerCase();
    const samePatch=!round.reviewPatch || stored===String(round.reviewPatch).toLowerCase();
    const valid=samePatch && !!catalog && [catalog.patchAtSync,feed?.patch].filter(Boolean).includes(stored)
      && (!round.catalogRevision || round.catalogRevision===catalog.dataRevision);
    const available=valid?live(feed,catalog,today(),patches):[];
    const variant=available.length && stored!==feed.patch;
    const scenario=variant && comparePatch===feed.patch;
    const patch=scenario?comparePatch:stored;
    const decks=variant && !scenario?[]:available;
    target.replaceChildren();
    if(brief)brief.hidden=true;
    if(round.viewBlocked || source?.lessonHold || study.unreliable(round)){
      target.append(element('p','시점이나 녹화가 불확실해 이 교전의 덱·운영 추천을 보류했어요.','lesson-note'),
        button('내 수치로 다시 계산',()=>open('economy',{})));
      return;
    }
    const own=round.boards?.own;
    const units=Array.isArray(own?.units)?own.units.filter(Boolean):[];
    const augmented={...own,units:units.map(u=>({...u,cost:context?.units?.get(u.unitId)?.cost}))};
    const result=advice({...round,boards:{...round.boards,own:augmented}},decks,source?.previousReview,{
      patch, verified:valid && !!decks.length && patch===feed?.patch &&
        feed.revision===edition.notesRevision && String(catalog.set)==='19',
      estimatedStreak:!!source?.estimate, streakHold:source?.streakHold, held:source?.lessonHold
    });
    if(brief) {
      const top=result?.options[0];
      const action=result?.health.estimated?'체력 점검':result?.move.split(' · ')[0];
      const tags=[];
      if(top) tags.push((scenario?patch.toUpperCase()+' 가정 · ':'')+top.deck.title+(top.conditional?' (조건부)':''));
      if(result?.lesson) tags.push((result.health.estimated?'체력 점검 · ':'')+result.lesson.title);
      else if(result?.principle && action.length<14) tags.push(action);
      brief.hidden=!tags.length;
      brief.textContent=tags.join(' · ')+'  ›';
    }
    if(!result) return;
    const {options,budget,damage,health,reason,move}=result;
    if(source?.streakHold)target.append(element('p',source.streakHold,'lesson-note streak-hold'));
    if(scenario)target.append(element('p','가정 비교 중 · 실제 기록은 '+stored+'예요.','lesson-note'));
    if(result.lesson) target.append(lessonPanel(result.lesson));
    if(variant){
      if(!scenario)target.append(element('p','기록에는 '+stored+'까지만 남아 있어 세부 패치별 덱 추천은 보류했어요.','lesson-note'));
      target.append(button(scenario?'원래 기록으로 보기':feed.patch.toUpperCase()+' 기준으로 비교',
        ()=>review(target,round,source,context,brief,scenario?'':feed.patch)));
    }
    const heading=element('h2',scenario?patch.toUpperCase()+' 가정 비교':'이 판에서 갈 수 있었던 덱');
    const grid=element('div','','lesson-cards');
    target.append(heading,grid);
    for(const [index,{deck:d,have,need,matches,worn,missing,estimatedWearer,checkRank,completed,conditional,insights}] of options.entries()) {
      const box=element('article');
      const items=matches.map(k=>context?.items?.get(k)?.name).filter(Boolean);
      const condition=need.length?'보드에서 미확인 · '+need.map(u=>u.name).join(', '):
        estimatedWearer?'주력 기물의 이름과 장비를 확인한 뒤 비교하세요.':
        missing.length?'핵심 기물이 보여도 필수 장비는 확인이 필요해요.':
        checkRank?'주력 기물의 성급을 먼저 확인하세요.':
        completed?'주력 기물 완성 · 앞줄 보강과 레벨업을 비교하세요.':
        '핵심 3명이 이미 보여요. 무리하게 전환할 이유가 적어요.';
      box.append(element('strong',(conditional?'조건부 · ':index?'대안 · ':'우선 비교 · ')+d.title),
        element('small',ratings(d)+' · '+d.games.toLocaleString('ko-KR')+'판','lesson-note'),
        drawLineup(d.practice),element('p',(estimatedWearer?'핵심 기물 추정 · ':'확인한 핵심 기물 · ')+have.map(u=>u.name).join(', ')+
        (matches.length?' / 추천 장비와 일치 · '+(items.join(', ')||matches.length+'개'):'')),
        element('p',d.method+' · '+condition));
      if(missing.length) box.append(element('p','진입 조건 미확인 · '+
        missing.map(id=>context?.items?.get(id)?.name||'핵심 장비').join(', ')+
        ' 착용 여부를 확인하세요. 대기석과 재료는 계산에 포함되지 않아요.','lesson-focus'));
      if(worn.length) box.append(element('p',d.units[0].name+(estimatedWearer?' 착용 추정 · ':' 본인 착용 확인 · ')+
        worn.map(id=>context?.items?.get(id)?.name||'추천 장비').join(', ')));
      else if(matches.length) box.append(element('p','보드에 보이는 장비예요. 주력 기물이 착용했는지, 옮길 수 있는지 확인하세요.'));
      showNotes(box,d,insights);
      if(d.learned) box.append(element('p','강의 적용 조건 · '+d.learned.entry),element('p',d.learned.exit));
      const carry=d.units[0];
      const suggested=carry.items.map(id=>context?.items?.get(id)?.name).filter(Boolean);
      if(suggested.length) box.append(element('p',carry.name+' 추천 장비 · '+suggested.join(', ')));
      if(d.learned) box.append(video(edition.video,d.learned.at));
      grid.append(box);
    }
    if(variant && !scenario) heading.remove();
    else if(!options.length) target.append(element('p',!decks.length?'이 경기와 맞는 최신 티어 자료가 없어 덱 추천을 보류했어요.':
      '핵심 기물이나 장비가 충분히 확인되지 않아 억지로 덱을 정하지 않았어요.'));
    if(decks.length) target.append(element('small',feed.patch+' · '+feed.checked+' 기준으로 보드와 장비를 대조한 가정이에요. 당시 세부 패치와 다를 수 있고, 순방률은 개인 승률이 아닙니다.','lesson-note'));
    const g=number(round.state.gold,999);
    const goldConflict=round.state.gold==='확인 필요';
    const hold=goldConflict?'교전 중 골드 수치가 서로 달라요.':'보유 골드는 수동 확인이 필요해요.';
    if(round.state.level==='확인 필요')target.append(element('p','레벨 확인 필요 · 화면마다 값이 달라 레벨에 따른 운영 판단을 보류했어요.','lesson-note'));
    const headingHP=element('h3','골드와 체력 · '+(g===null?(goldConflict?'골드 확인 필요':'골드 —'):g+'G')+' / ');
    headingHP.append(element('span','체력 '+health.label,health.estimated?'hp-estimate':''));
    target.append(headingHP);
    if(!result.lesson) target.append(element('div',move,'lesson-focus'));
    target.append(
      g===null?element('p',hold+' 이자와 리롤 예산 계산을 보류했어요. 아래에서 보유 골드를 직접 입력할 수 있어요.','lesson-note'):
        element('p',budget.save+' / '+(budget.candidate?budget.candidate+' 구매 가정 · ':'')+budget.roll+(budget.held?'':' (기본 2G 기준)')),
      element('p',damage?'직전 패배 전후 체력 −'+damage+' · 같은 감소폭이 반복되면 '+budget.hits+'번 뒤 탈락해요.':reason,'lesson-note'),
      button('내 수치로 다시 계산',()=>open('economy',{...round.state,health:health.estimated || health.after?null:health.value,damage,purchase:budget.purchase})),
      button('강의실 열기',()=>open('decks')));
    const links=element('div','','lesson-refs');
    if(result.general && !result.lesson)showVideo(target,result.general);
    if(result.principle && !result.lesson) {
      const {key,at,text}=result.principle;
      const note=element('p','운영 근거 · '+text+' ');
      note.append(video(key,at));
      target.append(note);
    }
    links.append(video('tft',330),video('guru',266));
    if(options[0]?.deck.learned && options[0].deck.level===8) links.append(video(edition.video,29));
    if(!result.lesson)target.append(links);
    if(budget.alternative) {
      target.append(element('p','이자 1G를 포기하면 '+budget.alternative.keep+'G 유지 · '+budget.alternative.text+
        '. 목표 한 장이 나오면 남은 횟수와 관계없이 멈추세요.','lesson-note'));
    }
  }
  let modal, body, drawLineup, catalog, patches=[], active, state={}, expiry;
  function catalogChanged(data) {
    catalog=data;
    if(currentReview?.[0].isConnected) review(...currentReview);
    if(modal?.open && active==='decks') showDecks();
  }
  function patchesChanged(observed) {
    patches=[...new Set([...patches,...observed])];
    if(currentReview?.[0].isConnected) review(...currentReview);
    if(modal?.open && active==='decks') showDecks();
  }
  function button(title,handler,style='secondary') {
    const b=element('button',title,style);
    b.type='button';
    b.addEventListener('click',handler);
    return b;
  }
  function link(title,url) {
    const a=element('a',title+' ↗');
    a.href=url;
    a.target='_blank';
    a.rel='noopener noreferrer';
    return a;
  }
  function video(key,seconds) {
    const s=sources[key];
    const time=Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
    return link(s.name+' · '+time,'https://www.youtube.com/watch?v='+s.id+'&t='+seconds+'s');
  }
  function showDecks() {
    refresh();
    const fresh=live(feed,catalog,today(),patches);
    if(fresh.length) return showLive(fresh);
    const decks=feed?[]:select(catalog,patches);
    const refs=element('div','','lesson-refs');
    refs.append(link('Riot '+edition.patch.replace(/[a-z]$/,''),edition.riot),
      link('BunnyMuffins',edition.bunny),link('Mobalytics',edition.moba));
    const meta=element('div','','lesson-meta');
    meta.append(refs);
    body.replaceChildren(meta);
    if(!decks.length) {
      body.append(element('h3','최신 덱 강의를 검토하고 있어요'),
        element('p','현재 패치와 두 티어표를 다시 확인할 때까지 이전 추천은 숨겨요. 위 링크에서 새 평가를 확인할 수 있어요.'),
        button('공통 운영 원칙 보기',()=>switchTo('basics')));
      return;
    }
    const stamp=element('p','패치 '+edition.patch+' · '+edition.checked+' 확인 · 두 티어표 모두 S 또는 A · 하논코치 10만 조회 이상','lesson-note');
    const grid=element('div','','lesson-cards');
    const filters=element('div','','lesson-filters');
    const search=element('input');
    search.type='search';
    search.placeholder='초반 기물 · 아이템 · 덱 검색';
    search.setAttribute('aria-label',search.placeholder);
    const empty=element('p','조건에 맞는 최신 덱 강의가 없어요. 다른 기물이나 아이템을 검색해 보세요.');
    empty.hidden=true;
    function filter() {
      const norm=s=>s.toLowerCase().replace(/\s/g,'');
      const query=norm(search.value);
      for(const [i,d] of decks.entries()) {
        const words=[d.title,d.strategy,d.entry,d.start,d.aliases,...d.units.map(u=>u.name)];
        grid.children[i].hidden=!words.some(word=>norm(word).includes(query));
      }
      for(const b of filters.querySelectorAll('button'))
        b.setAttribute('aria-pressed',String(norm(b.value)===query));
      empty.hidden=Boolean(grid.querySelector('article:not([hidden])'));
    }
    filters.append(search);
    search.addEventListener('input',filter);
    for(const start of ['',...new Set(decks.map(d=>d.start))]) {
      const b=button(start||'전체',()=>{search.value=start;filter();});
      b.value=start;
      filters.append(b);
    }
    meta.append(stamp);
    body.append(filters,empty,grid);
    for(const d of decks) {
      const card=element('article');
      const header=element('header');
      header.append(element('strong',d.title),element('small',d.strategy));
      const ratings=element('span','BunnyMuffins '+d.bunny+'  ·  Mobalytics '+d.moba,'lesson-ratings');
      const more=element('details');
      more.append(element('summary','운영과 전환 기준'),element('p',d.plan),element('p',d.exit));
      if(d.strategy==='빠른 8레벨') {
        more.append(element('p','9레벨 전환 예시 · 4코스트 2성이 셋 정도 확보되고 체력이 안정적이면 9레벨을 검토해요. 한두 번 더 지면 탈락한다면 8레벨에서 주력 2성을 먼저 찾아요.'),video(edition.video,29));
      }
      const actions=element('footer');
      actions.append(video(edition.video,d.at),button('핵심 3명 연구실로',()=>{
        const valid=select(catalog,patches).find(item=>item.title===d.title);
        if(!valid) return showDecks();
        modal.close();
        Lab.loadDeck({title:valid.title+' 연습용 핵심 3명',units:valid.units});
      }));
      card.append(header,ratings,drawLineup(d.units),element('p',d.entry),more,actions);
      grid.append(card);
    }
    filter();
    body.append(element('p','강의의 진입 조건과 티어표의 대표 기물을 바탕으로 헥스노트가 구성한 연습안이에요. 연구실로 보내면 내 배치를 교체하며 실행 취소할 수 있어요.','lesson-note'));
  }
  function showBasics() {
    const chapters=element('details','','lesson-library');
    chapters.append(element('summary','운영 기본기와 패치별 강의 보기'));
    for(const [label,entries] of study.chapters()) {
      chapters.append(element('h3',label));
      for(const topic of entries) {
        const row=element('div');
        row.append(element('strong',study.book[topic].title),element('span',study.book[topic].text),studySource(topic));
        chapters.append(row);
      }
    }
    body.append(chapters);
    body.append(element('p','시즌이 바뀌어도 쓸 수 있는 운영 원칙이에요. 각 링크는 조회수 5만 이상 강의의 관련 구간 또는 원본으로 연결돼요.','lesson-note'));
    const grid=element('div','','lesson-cards principles');
    for(const [title,text,key,seconds] of basics) {
      const card=element('article');
      card.append(element('strong',title),element('p',text),video(key,seconds));
      grid.append(card);
    }
    body.append(grid);
  }
  function calculator() {
    const fields=element('div','','lesson-fields');
    const prices=element('div','','lesson-prices');
    prices.setAttribute('role','group');
    prices.setAttribute('aria-label','목표 기물 한 장 구매비');
    prices.append(element('strong','기물 한 장'));
    const costs=new Set([1,2,3,4,5]);
    for(const u of catalog?.units||[])if(Number.isInteger(u.cost) && u.cost>5 && u.cost<=9)costs.add(u.cost);
    if(!costs.has(state.purchase))state.purchase=null;
    for(const price of [null,...[...costs].sort((a,b)=>a-b)]){
      const pick=button(price?price+'G':'미정',()=>{state.purchase=price;render();});
      pick.dataset.price=price??'';
      prices.append(pick);
    }
    const advice=element('div','','lesson-focus');
    advice.setAttribute('aria-live','polite');
    const results=element('div','','lesson-cards');
    function render() {
      const values=compare(state);
      for(const pick of prices.querySelectorAll('button')){
        pick.setAttribute('aria-pressed',String(pick.dataset.price===String(values.purchase??'')));
      }
      advice.textContent=values.focus;
      results.replaceChildren();
      for(const [key,label,src,at] of [['save','저축','tft',330],['roll','리롤','guru',266],['level','레벨업','guru',150]]) {
        const box=element('article');
        box.append(element('strong',label),element('p',values[key]),video(src,at));
        if(key==='roll'){
          box.setAttribute('aria-live','polite');
          box.dataset.rollBudget='';
          if(values.alternative){
            const a=values.alternative;
            box.lastChild.before(element('small','이자 1G 포기 · '+a.keep+'G 유지 · '+a.text,'lesson-note'));
          }
        }
        results.append(box);
      }
    }
    for(const [key,label,example] of [['gold','보유 골드',36],['health','체력',24],['damage','패배당 피해',12],['cost','레벨업 비용(G)',16]]) {
      const field=element('label',label), input=element('input');
      input.type='number';input.min='0';input.max='999';
      input.placeholder='예) '+example;
      input.value=number(state[key],999)??'';
      input.addEventListener('input',()=>{state[key]=input.value;render();});
      field.append(input);
      fields.append(field);
    }
    const context=[/^\d+-\d+$/.test(state.stage) ? state.stage+' 라운드' : '',number(state.level,20) ? number(state.level,20)+'레벨' : ''].filter(Boolean);
    body.append(element('h3',context.join(' · ')||'내 상황으로 비교하기'),
      element('p','패배당 피해에 직전 교전에서 잃은 체력을 넣어 비교해 보세요.','lesson-note'),
      fields,prices,advice,results,element('p','기물 한 장 구매비를 뺀 상한이에요. 미정은 1~5G 기준이며 리롤 2G, 최대 이자 5G를 적용해요. 연승·연패 수입과 특수 증강은 제외해요.','lesson-note'));
    render();
  }
  function switchTo(page) {
    clearTimeout(expiry);
    active=page;
    for(const b of modal.querySelectorAll('[data-lesson]')) b.setAttribute('aria-pressed',String(b.dataset.lesson===page));
    body.replaceChildren();
    if(page==='decks') {
      showDecks();
      expiry=setTimeout(()=>switchTo('decks'),86400000-(Date.now()+9*3600000)%86400000);
    } else if(page==='basics') showBasics();
    else calculator();
    body.scrollTop=0;
  }
  function open(page,round={}) {
    state={gold:round.gold,health:round.health,stage:round.stage,level:round.level,damage:round.damage,purchase:round.purchase};
    switchTo(page);
    modal.showModal();
  }
  function mount(lineup) {
    drawLineup=lineup;
    modal=element('dialog');
    modal.id='lesson-guide';
    modal.setAttribute('aria-labelledby','lesson-title');
    const bar=element('div','','lesson-bar');
    const title=element('h2','헥스노트 강의실');
    title.id='lesson-title';
    const close=button('닫기',()=>modal.close());
    bar.append(title,close);
    const tabs=element('div','','lesson-tabs');
    for(const [key,name] of [['decks','최신 덱'],['economy','골드·체력 계산'],['basics','운영 노트']]) {
      const b=button(name,()=>switchTo(key));
      b.dataset.lesson=key;
      tabs.append(b);
    }
    body=element('div','','lesson-content');
    modal.append(bar,tabs,body);
    modal.addEventListener('close',()=>{
      // A queued close can arrive after the next round has already opened.
      if(modal.open) return;
      clearTimeout(expiry);
      body.replaceChildren();
      state={};
    });
    document.body.append(modal);
    byId('lesson-open').addEventListener('click',()=>open('basics'));
    byId('lesson-decks').addEventListener('click',()=>open('decks'));
  }
  return {mount,open,catalogChanged,patchesChanged,select,compare,rank,edition,sources,basics,live,review,advice,eligibleVideos,healthInfo,highlight,flowCard};
})();
if(typeof module!=='undefined') module.exports=Lessons;
