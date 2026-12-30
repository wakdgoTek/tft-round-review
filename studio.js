'use strict';
window.Studio = (()=>{
  const get=id=>document.getElementById(id);
  const paths={
    'review-tab':'M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M10 8.5l5.5 3.5-5.5 3.5z',
    'lab-tab':'M12 2 21 7v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5',
    'experiment-tab':'M9 3h6M10 3v6l-6 10q-1 2 2 2h12q3 0 2-2L14 9V3M7.5 13.5q2-1 4.5 0t4.5 0M11 17h.1',
    'hub-tab':'M3 20h18M5 16v-4M12 16V9M19 16V6M3 8l5-4 4 1 6-3',
    arrow:'M4 12h15m-6-6 6 6-6 6',
    settings:'M9 4.7 10 2h4l1 2.7 2 .9 2.6-.9 2 3.6-2 2.3v2.8l2 2.3-2 3.6-2.6-.9-2 .9-1 2.7h-4l-1-2.7-2-.9-2.6.9-2-3.6 2-2.3v-2.8l-2-2.3 2-3.6 2.6.9zM15.6 12a3.6 3.6 0 1 1-7.2 0 3.6 3.6 0 1 1 7.2 0',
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
  updateBox.querySelector('.review-utilities').addEventListener('click',e=>{
    if(!e.target.closest('button'))return;
    expand(false);
    if(e.target.id==='demo')get('review-tab').click();
  },true);
  document.addEventListener('click',e=>{
    if(!version.contains(e.target)&&!updateBox.contains(e.target))expand(false);
  });
  document.addEventListener('keydown',e=>{if(e.key==='Escape')expand(false);});
  const preferences=get('recording-preferences');
  function openSettings(advanced=false){
    if(!get('vault').hidden && !get('vault-open').hidden){
      get('review-tab').click();
      get(get('vault-quick').hidden?'vault-open':'quick-google').focus();
      return;
    }
    if(advanced)get('recorder-settings').open=true;
    if(!preferences.open){
      get('settings-feedback').textContent='';
      preferences.showModal();
    }
    if(advanced)get('ai-provider').focus();
  }
  get('preferences-close').onclick=()=>preferences.close();
  btn.onclick=()=>openSettings();
  function update(r){
    version.dataset.installed=r.version;
    version.hidden=false;
    version.textContent=r.phase==='available'?'새 버전 설치':r.phase==='error'?'업데이트 확인':'•••';
    version.title='앱 메뉴 · v'+r.version;
    updateBox.classList.add('has-updater');
    version.classList.toggle('available',r.phase==='available');
  }
  let last;
  function captureInfo(data,streaming){
    if(data.vault && !data.vault.available && !data.active){
      const login=!data.vault.connected;
      if(data.vault.busy)return {mode:'idle',label:'로그인 중',title:'Google 계정을 선택하세요',
        detail:'기본 브라우저에서 로그인 중',hint:'로그인이 끝나면 이 화면에서 연결 상태를 확인할 수 있어요.'};
      const hint=login?'왼쪽 보관함에서 Google로 로그인하면 새 경기를 기록합니다.':'연결과 무료 한도를 확인하세요. PC에는 저장하지 않아요.';
      return {mode:login?'idle':'warning',label:login?'로그인 필요':'보관 대기',detail:hint,
        title:login?'내 복기 보관함을 연결하세요':'서버 보관을 기다리고 있어요',hint};
    }
    const signal=data.active && data.captureSignal;
    const saved=streaming ? streaming.rounds+'구간 · 캡처 '+streaming.captures+'장 저장' : '';
    if(signal && ['stalled','reconnecting'].includes(signal.state)){
      const reconnect=signal.state==='reconnecting';
      const label=reconnect?'캡처 재연결 중':'화면 수신 지연';
      const age=signal.received?'마지막 화면 수신 후 ':'첫 화면 대기 ';
      const hint=age+signal.seconds+'초 경과. TFT 창이 최소화됐다면 다시 열어 주세요.';
      return {mode:'warning',label,hint,title:reconnect?'게임 창에 다시 연결하고 있어요':'게임 화면을 기다리고 있어요',
              detail:[label,hint,saved].filter(Boolean).join(' · ')};
    }
    if(streaming) return {mode:'live',label:'기록 중 · '+streaming.captures+'장',detail:'기록 중 · '+saved,
      title:'지금 경기를 기록하고 있어요',hint:'경기가 끝나면 왼쪽에서 저장된 라운드를 선택하세요.'};
    if(data.active){
      const pending=signal?.state==='receiving';
      const hint=pending?'화면을 받고 있어요. 첫 구간을 확인하고 있습니다.':'TFT 창을 찾았습니다. 첫 캡처를 기다리는 중입니다.';
      return {mode:'live',label:pending?'화면 수신 중':'TFT 감지',detail:hint,title:'첫 구간을 확인하고 있어요',hint};
    }
    if(data.enabled) return {mode:'ready',label:'자동 기록 켜짐',detail:'다음 TFT 경기를 기다리는 중입니다.',
      title:data.vault?.available && data.autoAnalyze?'준비 완료 · TFT를 시작하세요':'첫 경기를 기다리고 있어요',hint:data.vault?'경기 후 서버 저장이 끝날 때까지 앱을 열어 두세요. 복기와 기물 부분 사진은 7일간 보관됩니다.':'경기가 끝나면 분석을 마칠 때까지 앱을 열어 두세요. 사진을 제외한 배치와 조언이 이 PC에 저장됩니다.'};
    return {mode:'off',label:'자동 기록 꺼짐',detail:'자동 기록이 꺼져 있습니다.',
      title:'자동 기록이 꺼져 있어요',hint:'오른쪽 위 설정에서 자동 기록을 켜거나 캡처를 직접 추가하세요.'};
  }
  function state(data,streaming){
    last=[data,streaming];
    btn.hidden=false;
    const info=captureInfo(data,streaming);
    if(data.archiveNotice){
      const retry=data.enabled && data.vault?.checkPending;
      info.mode='warning';
      info.label=retry?'기록 연결 대기':data.vault?'서버 보관 대기':'복기 저장 오류';
      info.title=retry?'서버 연결을 다시 확인할게요':data.vault?'내 복기 보관함을 확인하세요':'저장 위치를 확인해 주세요';
      info.hint=info.detail=data.archiveNotice;
    } else if(data.enabled && data.captureError){
      info.mode='warning';
      info.label='기록 오류';
      info.title='자동 기록을 다시 시도하고 있어요';
      info.hint=info.detail=data.captureError;
    } else if(data.enabled && data.lowSpace){
      if(info.mode!=='warning'){
        info.mode='warning';
        info.label='저장 공간 부족';
      }
      const hint='기록 드라이브의 여유 공간이 512MB 미만입니다. 저장이 중단될 수 있어요.';
      info.hint+=' '+hint;
      info.detail+=' '+hint;
    }
    if(!data.active && info.mode==='ready' && (data.analysis || data.unitPending || data.queued?.length)){
      info.label='복기 분석 중';
      info.detail=info.hint='배치와 장비 대조가 끝날 때까지 앱을 닫거나 새 기록을 시작하지 마세요.';
      info.title='이전 경기를 분석하고 있어요';
      info.mode='review';
    }
    btn.dataset.mode=info.mode;
    if(btn.textContent!==info.label) btn.replaceChildren(info.label,icon('settings'));
    btn.title=info.detail+' · 기록 및 계정 설정';
    btn.setAttribute('aria-label',info.label+' · 기록 및 계정 설정');
    const title=get('welcome-title');
    if(title){
      title.textContent=info.title;
      get('welcome-hint').textContent=info.hint;
    }
    return info.detail;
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
    last=null;
    btn.title='자동 기록 설정';
    btn.setAttribute('aria-label','기록 상태 확인 중 · 자동 기록 설정');
    btn.textContent='기록 상태 확인 중';
    if(get('welcome-title')){
      get('welcome-title').textContent='기록 상태 확인 중';
      get('welcome-hint').textContent='앱 연결을 다시 확인하고 있어요.';
    }
  }
  return {state,update,welcome,unavailable,openSettings};
})();
