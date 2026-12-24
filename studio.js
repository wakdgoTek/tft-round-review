'use strict';
window.Studio = (()=>{
  const get=id=>document.getElementById(id);
  const paths={
    'review-tab':'M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M10 8.5l5.5 3.5-5.5 3.5z',
    'lab-tab':'M12 2 21 7v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5',
    'experiment-tab':'M9 3h6M10 3v6l-6 10q-1 2 2 2h12q3 0 2-2L14 9V3M7.5 13.5q2-1 4.5 0t4.5 0M11 17h.1',
    'hub-tab':'M3 20h18M5 16v-4M12 16V9M19 16V6M3 8l5-4 4 1 6-3',
    arrow:'M4 12h15m-6-6 6 6-6 6',
    file:'M14 3H5v18h14V8zM14 3v5h5M9 13l3-3 3 3M12 10v7'
  };
  function icon(key){
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 24 24');
    svg.setAttribute('aria-hidden','true');
    svg.classList.add('line-icon');
    const path=document.createElementNS(svg.namespaceURI,'path');
    path.setAttribute('d',paths[key]);
    svg.append(path);
    return svg;
  }
  for(const b of document.querySelectorAll('.view-nav button')) b.querySelector('span').replaceWith(icon(b.id));
  const btn=get('capture-state'), version=get('check-version'), updateBox=get('app-update');
  const expand=on=>{
    version.setAttribute('aria-expanded',String(on));
    updateBox.classList.toggle('expanded',on);
  };
  version.onclick=()=>expand(!updateBox.classList.contains('expanded'));
  document.addEventListener('click',e=>{
    if(!version.contains(e.target)&&!updateBox.contains(e.target))expand(false);
  });
  document.addEventListener('keydown',e=>{if(e.key==='Escape')expand(false);});
  btn.onclick=()=>{
    get('review-tab').click();
    get('recorder-settings').open=true;
    get('recorder-enabled').focus();
  };
  function update(r){
    version.hidden=false;
    version.textContent=r.phase==='available'?'새 버전 설치':r.phase==='error'?'업데이트 확인':'v'+r.version+'  ▾';
    version.classList.toggle('available',r.phase==='available');
  }
  let last;
  function state(data,streaming){
    last=[data,streaming];
    btn.hidden=false;
    const live=data.active||streaming;
    btn.dataset.mode=live?'live':data.enabled?'ready':'off';
    btn.textContent=streaming?'기록 중 · '+streaming.captures+'장':live?'TFT 감지':data.enabled?'자동 기록 켜짐':'자동 기록 꺼짐';
    const title=get('welcome-title');
    if (!title) return;
    title.textContent=live?'지금 경기를 기록하고 있어요':data.enabled?'첫 경기를 기다리고 있어요':'자동 기록이 꺼져 있어요';
    get('welcome-hint').textContent=live?'경기가 끝나면 왼쪽에서 저장된 라운드를 선택하세요.':
      data.enabled?'헥스노트를 켜 두고 TFT를 플레이하세요. 게임 창의 캡처는 이 PC에 저장됩니다.':
      '왼쪽에서 자동 기록을 켜거나 저장해 둔 캡처를 직접 추가하세요.';
  }
  function welcome(root){
    root.classList.remove('panel');
    root.innerHTML='<div class="landing"><div><b class="eyebrow">HEXNOTE &nbsp; / &nbsp; ROUND REVIEW</b>'+
      '<h2 id="welcome-title">한 판을 다시, 한 수 더 깊게</h2><p id="welcome-hint">예시로 복기를 둘러보거나 직접 캡처를 추가하세요.</p>'+
      '<div class="launch"><button type="button" class="primary">예시 복기 열기</button><button type="button" class="secondary">캡처 불러오기</button></div>'+
      '</div><img src="/review-mascot.webp" width="768" height="576" alt=""></div><div class="shortcuts"></div>';
    const [demo,manual]=root.querySelectorAll('button');
    demo.append(icon('arrow'));
    manual.prepend(icon('file'));
    demo.onclick=()=>get('demo').click();
    manual.onclick=()=>{
      get('manual-entry').open=true;
      get('manual-entry').querySelector('input[type=file]').click();
    };
    for(const [id,name,hint] of [['hub-tab','전적·메타','패치별 조합과 전적 찾기'],['lab-tab','덱 연구실','기물과 아이템 끌어 놓기'],['experiment-example','교전 실험','배치를 바꿔 결과 비교하기']]){
      const card=document.createElement('button');
      card.type='button';
      card.innerHTML='<strong>'+name+'</strong><small>'+hint+'</small>';
      card.prepend(icon(id==='experiment-example'?'experiment-tab':id));
      card.append(icon('arrow'));
      card.onclick=()=>get(id).click();
      root.querySelector('.shortcuts').append(card);
    }
    if(last) queueMicrotask(()=>state(...last));
  }
  function unavailable(){
    btn.dataset.mode='off';
    btn.textContent='기록 상태 확인 중';
    if(get('welcome-title')){
      get('welcome-title').textContent='기록 상태 확인 중';
      get('welcome-hint').textContent='앱 연결을 다시 확인하고 있어요.';
    }
  }
  return {state,update,welcome,unavailable};
})();
