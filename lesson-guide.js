'use strict';

// Keep reviewed editorial data separate from the player's match samples.
const Lessons = (() => {
  const sources = {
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
      source.views >= 100000 && day(source.date)<=day(issue.checked) &&
      day(date)-day(source.date)<=21 && day(date)>=day(issue.checked) && day(date)-day(issue.checked)<7;
    if (!valid) return [];
    const ids = new Map(catalog.units.map(u=>[u.name,u.id]));
    return issue.decks.filter(d=>[d.bunny,d.moba].every(t=>['S','A'].includes(t)) &&
      d.core.every(([name])=>ids.has(name))).map(d=>({...d, units:d.core.map(([name,row,column])=>
        ({id:ids.get(name),name,row,column,stars:1}))}));
  }
  function number(value,max) {
    const m = /^(\d{1,3})(?:\s*·\s*전투 전)?$/.exec(String(value).trim());
    return m && +m[1]<=max ? +m[1] : null;
  }
  function compare(state) {
    const gold = number(state.gold,999), hp = number(state.health,999);
    const damage = number(state.damage,999), cost = number(state.cost,999);
    const interest = g=>Math.min(5,Math.floor(g/10));
    const hits = damage && hp ? Math.ceil(hp/damage) : null;
    const risk = hits ? '같은 피해를 '+hits+'번 더 받으면 탈락해요. ' : '';
    const save = gold===null ? '현재 골드를 넣으면 이자 경계를 계산해요.' :
      '기본 이자 +'+interest(gold)+'G · '+(gold<50 ? '다음 구간까지 '+(10-gold%10)+'G' : '최대 이자 확보');
    const rolls = gold===null ? null : Math.floor(Math.max(0,gold-interest(gold)*10-4)/2);
    const roll = rolls===null ? '상점에 쓸 돈과 기물을 살 돈을 나눠 두세요.' :
      '현재 이자와 구매비 4G를 남기면 유료 리롤 최대 '+rolls+'회. '+(gold-interest(gold)*10<4?'구매만 해도 이자가 줄 수 있어요.':'');
    const level = cost===null || gold===null ? '필요한 골드와 현재 골드를 넣어 잔액을 비교하세요.' :
      cost>gold ? (cost-gold)+'G 부족해요.' : '잔액 '+(gold-cost)+'G · 이자 −'+(interest(gold)-interest(gold-cost))+'G. 추가할 기물을 정해 두세요.';
    const focus = hits && hits<=2 ? '이자보다 생존을 우선해요. 바로 넣을 탱커가 있으면 레벨업, 주력 기물이 두 장씩 있다면 리롤부터 비교하세요.' :
      '작게 지고 있다면 이자를 유지하고, 큰 피해가 이어지면 앞줄 2성이나 방어 장비로 피해를 줄여 보세요.';
    return {save,roll,level,focus:risk+focus,hits,rolls};
  }
  let modal, body, drawLineup, catalog, patches=[], active, state={}, expiry;
  function catalogChanged(data) {
    catalog=data;
    if(modal?.open && active==='decks') showDecks();
  }
  function patchesChanged(observed) {
    patches=[...new Set([...patches,...observed])];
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
    const decks=select(catalog,patches);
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
    body.append(element('p','시즌이 바뀌어도 쓸 수 있는 운영 원칙이에요. 각 링크는 조회수 10만 이상 강의의 관련 구간 또는 원본으로 연결돼요.','lesson-note'));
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
    const advice=element('div','','lesson-focus');
    advice.setAttribute('aria-live','polite');
    const results=element('div','','lesson-cards');
    function render() {
      const values=compare(state);
      advice.textContent=values.focus;
      results.replaceChildren();
      for(const [key,label,src,at] of [['save','저축','tft',330],['roll','리롤','guru',266],['level','레벨업','guru',150]]) {
        const box=element('article');
        box.append(element('strong',label),element('p',values[key]),video(src,at));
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
      fields,advice,results,element('p','일반 규칙을 적용한 가정입니다. 리롤 2G, 구매 예산 4G, 최대 이자 5G 기준이며 연승·연패 수입, 특수 증강과 피해 변화는 제외해요.','lesson-note'));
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
    state={gold:round.gold,health:round.health,stage:round.stage,level:round.level};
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
    modal.addEventListener('close',()=>{ clearTimeout(expiry);body.replaceChildren();state={}; });
    document.body.append(modal);
    byId('lesson-open').addEventListener('click',()=>open('basics'));
    byId('lesson-decks').addEventListener('click',()=>open('decks'));
  }
  return {mount,open,catalogChanged,patchesChanged,select,compare,rank,edition,sources,basics};
})();
if(typeof module!=='undefined') module.exports=Lessons;
