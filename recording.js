'use strict';

const RecordingView = (() => {
  const panel = byId('recorder-panel');
  const vaultDialog=byId('vault-dialog');
  const agree=byId('vault-agree'), googleLogin=byId('vault-google');
  const quick=byId('vault-quick'),quickGoogle=byId('quick-google'),openLogin=byId('vault-open');
  document.querySelectorAll('#vault-dialog details p').forEach(p=>byId('quick-policy').append(p.cloneNode(true)));
  function consentOptions(container,allButton,otherButton,already=[]){
    const slot=byId(container);
    slot.replaceChildren(byId('login-consents').content.cloneNode(true));
    for(const input of slot.querySelectorAll('input[value]')){
      if(already.includes(input.value))input.closest('label').remove();
    }
    const all=slot.querySelector('.accept-all');
    const choices=[...slot.querySelectorAll('input[value]')];
    const picker=slot.querySelector('.choose-options');
    const available=choices.map(c=>c.value);
    const isUpgrade=container==='upgrade-consents';
    picker.hidden=choices.length<2;
    const labels={'pose-v1':'기물 인식 학습용 외형 특징값(7일)','beta-1':'익명 오류·인식 통계(14일)','account-v1':'관리자에게 계정 코드별 경기·인식·표본 수·오류 공유(7일)'};
    slot.querySelector('.consent-summary').textContent='동의 시 다음 경기부터 자동 전송 · '+available.map(t=>labels[t]).join(' · ');
    if(isUpgrade)allButton.textContent=choices.length>1?'모두 동의하고 참여':'동의하고 참여';
    const selected=()=>choices.filter(c=>c.checked).map(c=>c.value);
    const sync=()=>{
      const count=selected().length;
      all.checked=count===choices.length;
      all.indeterminate=count>0 && !all.checked;
      const manual=picker.open || count>0;
      allButton.hidden=manual;
      if(isUpgrade)otherButton.hidden=!manual;
      else otherButton.textContent=count?'선택한 항목에 동의하고 Google로 시작':'추가 동의 없이 Google로 시작';
    };
    picker.ontoggle=sync;
    const set=on=>{choices.forEach(c=>c.checked=on);sync();};
    all.onchange=()=>set(all.checked);
    choices.forEach(c=>c.onchange=sync);
    set(false);
    return {selected,available,reset:()=>{
      slot.querySelectorAll('details').forEach(d=>d.open=false);
      set(false);
    },lock:busy=>slot.querySelector('fieldset').disabled=busy};
  }
  const quickAll=byId('quick-all'),customAll=byId('vault-all');
  const quickChoices=consentOptions('quick-consents',quickAll,quickGoogle);
  const customChoices=consentOptions('custom-consents',customAll,googleLogin);
  let loginPoll,loginPending=false;
  const editMemory=new Map();
  const editStore={getItem:key=>editMemory.get(key)??null,setItem:(key,value)=>editMemory.set(key,value)};
  const vaultStatus=message=>{
    byId('vault-message').textContent=message;
    byId('vault-progress').textContent=message;
  };
  async function accountRequest(action,fields={}){
    const response=await fetch('/api/account',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action,...fields}),keepalive:action==='notice-seen'});
    const r=await response.json();
    if(!response.ok)throw Error(r.error||'계정 연결에 실패했어요.');
    return r;
  }
  async function account(action,fields={}){
    try{
      await accountRequest(action,fields);
      if(action==='logout'||action==='delete'){location.reload();return;}
      await refresh();
    }catch(e){vaultStatus(e.message);}
  }
  const upgrade=byId('upgrade-options'),saveOptions=byId('upgrade-save');
  let lastNotice='',savingOptions=false;
  function offerOptions(data){
    const v=data.vault,id=v?.optionNotice;
    if(!id || id===lastNotice || !v.connected || v.busy || v.pendingUploads || data.active || data.analysis ||
        data.unitPending || data.queued?.length || data.matches?.some(m=>m.status==='recording') ||
        document.hidden || !document.hasFocus() || !panel.getClientRects().length ||
        document.querySelector('dialog[open]') || document.activeElement?.matches('input,textarea,select'))return;
    const enabled=[];
    if(v.study)enabled.push('pose-v1');
    if(data.betaConsent)enabled.push('beta-1');
    if(v.accountCode)enabled.push('account-v1');
    if(enabled.length===3)return;
    const existing=byId('upgrade-existing'),problem=byId('upgrade-problem');
    existing.hidden=!enabled.length;
    existing.textContent=enabled.length?'기존 참여 설정은 유지돼요.':'';
    byId('upgrade-title').textContent=v.onlyAccount?'관리자에게 계정별 진단을 공유할까요?':'앱 개선에 참여할까요?';
    const acceptAll=byId('upgrade-all');
    const options=consentOptions('upgrade-consents',acceptAll,saveOptions,v.onlyAccount?['pose-v1','beta-1']:enabled);
    acceptAll.disabled=false;
    const update=()=>{saveOptions.disabled=savingOptions || !options.selected().length;};
    byId('upgrade-consents').onchange=update;
    problem.textContent='';
    update();
    upgrade.showModal();
    lastNotice=id;
    // Record display separately from grants, even when dismissed with Escape.
    const acknowledge=()=>accountRequest('notice-seen',{id}).then(()=>true).catch(()=>{
      problem.textContent='안내 확인을 저장하지 못했어요. 연결이 복구되면 다시 표시될 수 있어요.';
      return false;
    });
    let receipt=acknowledge();
    acceptAll.onclick=saveOptions.onclick=async event=>{
      if(event.currentTarget.hidden)return;
      const optIns=event.currentTarget===acceptAll?options.available:options.selected();
      if(!optIns.length || savingOptions)return;
      acceptAll.disabled=savingOptions=true;
      options.lock(true);
      byId('upgrade-close').disabled=byId('upgrade-skip').disabled=true;
      update();
      try{
        if(!await receipt)receipt=acknowledge();
        if(!await receipt)return;
        await accountRequest('notice-accept',{id,optIns});
        upgrade.close();
        await refresh();
      }catch(e){
        problem.textContent=e.message||'선택을 저장하지 못했어요. 다시 시도하세요.';
      }finally{
        acceptAll.disabled=savingOptions=false;
        byId('upgrade-close').disabled=byId('upgrade-skip').disabled=false;
        options.lock(false);
        update();
      }
    };
  }
  byId('upgrade-close').onclick=byId('upgrade-skip').onclick=()=>upgrade.close();
  upgrade.oncancel=e=>{if(savingOptions)e.preventDefault();};
  window.addEventListener('focus',()=>{
    if(currentState?.vault?.optionNotice && !upgrade.open)refresh();
  });
  function participationState(data){
    if(!data.vault)return;
    const count=Number(!!data.vault.study)+Number(!!data.betaConsent)+Number(!!data.vault.accountCode);
    byId('participation-state').textContent=['꺼짐','1개 켜짐','2개 켜짐','모두 켜짐'][count];
  }
  function showAccount(data){
    const v=data.vault;
    byId('vault').hidden=!v;
    byId('developer-stats').hidden=!!v;
    byId('meta-settings').hidden=false;
    byId('beta-open').hidden=!!v;
    if(!v)return;
    const profile=byId('settings-profile');
    const vault=byId('vault');
    if(v.connected && vault.parentElement!==profile)profile.append(vault);
    if(!v.connected && vault.parentElement===profile)panel.prepend(vault);
    panel.classList.toggle('needs-login',!v.connected);
    if(!byId('account-diagnostics').contains(opt)){
      byId('account-diagnostics').append(opt.closest('section'));
      byId('account-beta-info').append(byId('beta-policy'));
      byId('account-meta').append(byId('meta-settings'));
    }
    participationState(data);
    byId('account-code').textContent=v.accountCode||'';
    byId('account-label').hidden=!v.accountCode;
    byId('account-status').textContent=v.accountMessage||'';
    const share=byId('account-toggle');
    share.textContent=v.accountCode?'공유 해제 및 진단 기록 삭제':'동의하고 계정별 진단 공유';
    share.onclick=async()=>{
      share.disabled=true;
      try{await account('participation',{terms:'account-v1',enable:!v.accountCode});}
      finally{share.disabled=false;}
    };
    if(!optSaving)optState();
    clearTimeout(loginPoll);
    if(v.busy)loginPoll=setTimeout(refresh,850);
    if(v.connected || v.busy){quickChoices.reset();customChoices.reset();}
    customChoices.lock(v.busy);
    const personal=!!v.quickStart && !v.busy && !v.connected;
    const launch=typeof data.tftStartup==='boolean';
    quick.hidden=!personal;
    byId('quick-launch').hidden=!launch;
    byId('quick-manual').hidden=launch;
    byId('vault-cancel').hidden=!v.busy || vaultDialog.open;
    byId('setup-notice').textContent=v.setupNotice||'';
    openLogin.hidden=v.connected || v.busy;
    openLogin.classList.toggle('custom-login',personal);
    openLogin.textContent=personal?'공용 PC · 로그인 옵션 직접 선택':v.restoring?'직접 로그인':'Google로 계속하기';
    byId('vault-account').hidden=!v.connected;
    if(!syncingVault)syncVault.textContent=v.available?'보관함 새로고침':'다시 연결';
    byId('study-panel').hidden=!v.connected || v.busy;
    byId('study-state').textContent=v.study?'참여 중':'꺼짐';
    byId('study-message').textContent=v.studyMessage||'';
    byId('study-toggle').textContent=v.study?'참여 해제 및 내 표본 삭제':'동의하고 참여하기';
    byId('study-toggle').onclick=async()=>{
      const button=byId('study-toggle');
      button.disabled=true;
      try{await account('participation',{terms:'pose-v1',enable:!v.study});}
      finally{button.disabled=false;}
    };
    byId('vault-state').textContent=v.busy?'브라우저에서 로그인 중':v.restoring?'보관함 다시 연결 중':v.pendingUploads?
      (v.connected?'복기 저장 대기 중':'같은 Google 계정으로 다시 연결하세요'):v.connected?
      (v.available?'연결됨 · 7일 보관':v.checkPending && data.enabled?'연결 재확인 대기':'서버 보관 중지'):'로그인 후 자동 기록';
    byId('vault-open').disabled=v.busy;
    googleLogin.disabled=customAll.disabled=!agree.checked||v.busy||loginPending;
    vaultStatus(v.busy?'기본 브라우저에서 Google 계정을 선택하세요.':data.archiveNotice||
      (v.restoring?'저장된 로그인 정보를 확인하고 있어요. 연결 후 자동 기록이 시작돼요.':''));
    if(v.connected && !v.busy && vaultDialog.open)vaultDialog.close();
  }
  quickAll.onclick=quickGoogle.onclick=async event=>{
    if(event.currentTarget.hidden)return;
    const optIns=event.currentTarget===quickAll?quickChoices.available:quickChoices.selected();
    if(loginPending || quick.hidden || !currentState?.vault?.quickStart || currentState.vault.busy)return;
    quickAll.disabled=quickGoogle.disabled=loginPending=true;
    try{
      await account('login',{terms:'vault-v1',agree:true,remember:true,quickStart:'personal-v1',
        autoLaunch:typeof currentState.tftStartup==='boolean',optIns});
    }finally{quickAll.disabled=quickGoogle.disabled=loginPending=false;}
  };
  byId('vault-cancel').onclick=()=>account('cancel');
  byId('vault-open').onclick=()=>{
    quickChoices.reset();
    customChoices.reset();
    agree.checked=byId('vault-remember').checked=false;
    googleLogin.disabled=customAll.disabled=true;
    vaultDialog.showModal();
  };
  agree.onchange=()=>{googleLogin.disabled=customAll.disabled=!agree.checked||currentState?.vault?.busy||loginPending;};
  byId('vault-close').onclick=()=>vaultDialog.close();
  vaultDialog.onclose=()=>{customChoices.reset();if(currentState?.vault?.busy)account('cancel');};
  customAll.onclick=googleLogin.onclick=async event=>{
    if(event.currentTarget.hidden || !agree.checked || loginPending || !vaultDialog.open)return;
    const optIns=event.currentTarget===customAll?customChoices.available:customChoices.selected();
    googleLogin.disabled=customAll.disabled=loginPending=true;
    try{
      await account('login',{terms:'vault-v1',agree:true,remember:byId('vault-remember').checked,optIns});
    }finally{
      loginPending=false;
      agree.onchange();
    }
  };
  const syncVault=byId('vault-sync');
  let syncingVault=false;
  syncVault.onclick=async()=>{
    if(syncingVault)return;
    const previous=currentState?.vault;
    syncingVault=syncVault.disabled=true;
    syncVault.textContent='확인 중…';
    try{
      await account('refresh');
      const current=currentState?.vault;
      if(current?.connected && current.viewSession===previous?.viewSession &&
          current.listRevision>previous?.listRevision && !currentState.archiveNotice){
        vaultStatus('보관함 목록을 새로 불러왔어요.');
      }
    }finally{
      syncingVault=syncVault.disabled=false;
      syncVault.textContent=currentState?.vault?.available?'보관함 새로고침':'다시 연결';
    }
  };
  const retryButton=byId('upload-retry'), discardButton=byId('upload-discard');
  let sendingUpload=false;
  function showUpload(data){
    const v=data.vault;
    const waiting=!!v?.pendingUploads;
    byId('pending-upload').hidden=!waiting;
    byId('archive-alert').textContent=waiting?'':data.archiveNotice||'';
    byId('archive-alert').hidden=waiting||!data.archiveNotice;
    if(!waiting)return;
    byId('pending-title').textContent=v.pendingBoards?'배치와 복기 저장 대기 중':'복기 저장 대기 중';
    byId('pending-message').textContent=data.archiveNotice||'저장할 때까지 앱을 열어 주세요. 새 경기 기록은 잠시 멈춰요.';
    byId('pending-retry').textContent=!v.connected?'경기를 기록한 Google 계정으로 다시 로그인하세요.':
      v.uploadBlocked?'자동 저장을 계속할 수 없어요.':sendingUpload||v.retrying?'저장 확인 중…':
      v.retryAfter>0?v.retryAfter+'초 후 자동으로 다시 시도해요.':'자동으로 다시 시도하고 있어요.';
    retryButton.hidden=!v.connected||v.uploadBlocked;
    discardButton.hidden=v.connected&&!v.uploadBlocked;
    retryButton.disabled=discardButton.disabled=!!(sendingUpload||v.retrying||v.busy);
  }
  async function resolveUpload(action){
    if(sendingUpload||!currentState?.vault?.pendingUploads)return;
    if(action==='discard'&&!confirm('서버 저장을 확인하지 못한 복기를 삭제할까요? 저장되지 않은 내용은 복구할 수 없어요.'))return;
    sendingUpload=true;
    showUpload(currentState);
    let error='';
    try{await accountRequest(action,action==='discard'?{confirm:'DISCARD'}:{});}
    catch(e){error=e.message;}
    finally{
      sendingUpload=false;
      await refresh();
      if(error && currentState?.vault?.pendingUploads)byId('pending-retry').textContent=error;
    }
  }
  retryButton.onclick=()=>resolveUpload('retry');
  discardButton.onclick=()=>resolveUpload('discard');
  byId('vault-out').onclick=()=>{
    if(!currentState?.vault?.pendingUploads)return account('logout');
    if(confirm('서버 저장이 끝나지 않았어요. 저장되지 않은 복기를 버리고 로그아웃할까요?'))
      account('logout',{discardPending:true});
  };
  byId('vault-delete').onclick=()=>{
    if(confirm('헥스노트 계정과 서버에 보관한 모든 복기를 영구 삭제할까요? 복구할 수 없어요. Google 계정은 유지됩니다.'))
      account('delete',{confirm:'DELETE'});
  };
  const matchSelect = byId('recording-match');
  const savedDate = new Intl.DateTimeFormat('ko-KR', {
    year:'2-digit',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false,
  });
  const historyMore = byId('history-more');
  const latestMatch = byId('latest-match');
  let includeHistory = false;
  let refreshId = 0;
  let detailId = 0;
  let detailPending, detailScope, detailRetry, detailRevision=0;
  // One successful vault listing may replace the boards without changing
  // the recording ID, number of rounds or recognition inputs.
  function listingRevision(row){
    const v=currentState?.vault;
    return row?.archived && v?.connected && Number.isSafeInteger(v.listRevision) ? v.listRevision : 0;
  }
  const status = byId('recorder-status');
  const startup = byId('tft-startup');
  let startupRevision = 0;
  startup?.addEventListener('change', async () => {
    const wanted = startup.checked;
    const info = byId('tft-startup-info');
    startup.disabled = true;
    startupRevision++;
    try {
      const response = await fetch('/api/tft-startup', {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({enabled:wanted})
      });
      const result = await response.json();
      if (!response.ok || result.enabled !== wanted) throw new Error(result.error || '설정을 저장하지 못했어요.');
      info.textContent = wanted ? '감지기가 대기 중이에요. 다음 Windows 로그인부터도 TFT가 켜질 때 앱을 최소화해 실행해요.' :
        '자동 실행을 껐어요. 감지기가 곧 종료됩니다. 다음에 켜면 Windows 시작 앱에 다시 등록돼요.';
    } catch (err) {
      startup.checked = !wanted;
      info.textContent = err.message || '자동 실행 설정을 확인해 주세요.';
    } finally {
      startupRevision++;
      startup.disabled = false;
    }
  });
  const analysisStatus = byId('recording-analysis-status');
  const analyzeMatch = byId('recorder-analyze-match');
  const recoveryPanel = byId('builtin-recovery');
  const recoverBuiltin = byId('recover-builtin');
  const keyField = byId('recorder-key');
  const matchStates = {recording: '기록 중', interrupted: '중단됨', complete: '완료'};
  const frameLabels = {
    'before-bars': '양 진영 후보 직전', 'both-bars': '양 진영 후보', 'combat-sample': '전환 후 추가 표본',
    first: '구간 시작', planning: '전투 직전 후보', opening: '전투 전환 후보',
    'opening-alt': '전환 직후', 'opening-late': '전환 다음', middle: '구간 중간', last: '구간 후반',
  };
  let match;
  let activeIndex;
  // Follow only an untouched automatic placeholder, never a manual selection.
  let waitingForReview=false;
  const stayOnRound=()=>{waitingForReview=false;};
  report.addEventListener('pointerdown',stayOnRound,true);
  report.addEventListener('keydown',stayOnRound,true);
  let issues=new Map();
  let repeatedRounds=new Map();
  let unitKey, unitRequest;
  function workLabel(id) {
    if(!id || !currentState)return '';
    const {analysis,unitPending,active,queued}=currentState;
    if(analysis?.match===id){
      if(analysis.phase==='snapshot')return '경기 종료 정보 저장 중';
      if(analysis.phase==='units')return '기물·장비 대조 중';
      return analysis.builtin?'기본 복기 진행 중':'복기 진행 중';
    }
    if(unitPending===id)return active?'현재 경기 종료 후 기물·장비 대조 재개':'기물·장비 대조 대기 중';
    return queued?.includes(id)?'분석 대기 중':'';
  }
  function reportOnly(record){
    if(record.archived!==true || !detailScope || match?.id!==record.id ||
        match.evidenceKey!==record.evidenceKey)return false;
    const row=currentState?.matches.find(r=>r.id===record.id);
    return row?.archived===true && row.boardUnavailable===true && row.hasBoards!==true &&
      !row.uploadPending && !row.previousReview && row.started===record.started &&
      row.evidenceKey===record.evidenceKey && reviewScope(row)===detailScope;
  }
  function editFrame(round,number){
    const slot=MatchSummary.evidenceFrame(round,number);
    if(!Object.hasOwn(frameLabels,slot))return null;
    const time=round.frameTimes?.[slot];
    return slot+'.'+(Number.isFinite(time)?time:'legacy');
  }
  // Reuse only the dictionary maps actually checked by GearAdvice for
  // this response. A round without equipment never calls its draw callback.
  let wearerContext;
  function currentWearers(record){
    const ref=wearerContext;
    if(!ref || ref.request!==unitRequest || ref.session!==currentState?.vault?.viewSession ||
       ref.scope!==detailScope || ref.id!==record.id || ref.started!==record.started ||
       ref.key!==record.evidenceKey || (!ref.key && ref.record!==record) || reportOnly(record))return null;
    if(ref.scope && reviewScope(currentState?.matches.find(r=>r.id===record.id))!==ref.scope)return null;
    return ref;
  }
  function samePortraitPacket(record,summary){
    return record.archived && currentState?.vault && typeof record.portraitKey==='string' &&
      /^[a-f0-9]{64}$/.test(record.portraitKey) && record.portraitKey===summary?.portraitKey;
  }
  function showWearers(record,overview,notice,request,summary){
    const photos=samePortraitPacket(record,summary) && Array.isArray(record.samples)?record.samples.slice(0,12):[];
    const hasPhoto=(g,point,points)=>photos.length && ReviewBoard.savedPortrait(
      photos.filter(s=>Array.isArray(s)&&s[0]===g.index),1,{point},points,summary.groups[g.index]?.gear?.capture);
    const tally=MatchSummary.opponentRecord(record.groups,summary.groups,hasPhoto);
    function checkWearer(position,order){
      const target=order?.[position];
      if(!target || match?.id!==record.id || match.evidenceKey!==record.evidenceKey ||
          (match!==record && !record.evidenceKey))return;
      const hits=match.groups.filter(g=>g.index===target.index && g.stage===target.stage);
      if(hits.length!==1 || !hits[0].review || hits[0].review.viewBlocked || hits[0].reviewFailed)return;
      // Keep this pass stable. Opening the summary again can reorder it.
      showRound(hits[0],true,false,{target,position,total:order.length,go:n=>checkWearer(n,order)});
    }
    const update=MatchSummary.showOpponentRecord(overview,tally,g=>showRound(g),checkWearer);
    if(!update)return;
    const session=currentState?.vault?.viewSession, scope=detailScope;
    const refresh=(units,items)=>update(GearAdvice.reviewedWearers(tally.wearers,record,
      summary.groups,editFrame,units,items,currentState?.vault?editStore:null));
    const cached=currentWearers(record);
    if(cached)refresh(cached.units,cached.items);
    if(notice)notice.wearerEdits=(units,items)=>{
      if(request!==unitRequest || match?.id!==record.id || match.evidenceKey!==record.evidenceKey ||
         scope!==detailScope || session!==currentState?.vault?.viewSession || !report.contains(notice))return;
      wearerContext={request,summary,session,scope,id:record.id,started:record.started,
        key:record.evidenceKey,record:record.evidenceKey?null:record,units,items};
      refresh(units,items);
    };
  }
  async function recognize(record,round,notice,overview) {
    // Keep a single request across rounds, but never reuse another frame
    // selection just because it had the same number of reviewed rounds.
    if (record.status !== 'complete' || !round.review?.factors?.length) return null;
    // The archive explicitly omitted the board. A retry cannot rebuild it
    // without images, but the report can still contain direct gear readings.
    if(reportOnly(record)){
      unitKey=unitRequest=wearerContext=null;
      notice.textContent='복기만 저장됐어요. 경기 요약과 코칭을 확인하세요.';
      return null;
    }
    const work=workLabel(record.id);
    if(work){
      notice.textContent=work;
      return null;
    }
    const key = record.id+'.'+(record.evidenceKey || record.groups.filter(g=>g.review).length)+'.'+(record.portraitKey||'');
    if (key !== unitKey || !unitRequest) {
      if(currentState?.active && !record.archived){
        notice.dataset.resume='true';
        notice.textContent='게임 기록 중 · 종료 후 기물 자동 대조';
        return null;
      }
      unitKey = key;
      wearerContext=null;
      unitRequest = fetch('/api/recordings/' + record.id + '/units')
        .then(r => r.ok ? r.json() : null).catch(()=>null);
    }
    const request=unitRequest;
    const summary = await request;
    // A pending read can have subscribers from several rounds. Only the
    // mounted one may consume a failed request and offer a retry.
    if(request!==unitRequest || !report.contains(notice))return null;
    if (!summary?.groups || (record.evidenceKey && record.evidenceKey!==summary.evidenceKey)){
      unitRequest=null;
      if(currentState?.active) {
        notice.dataset.resume='true';
        notice.textContent='게임 기록 중 · 종료 후 기물 자동 대조';
      } else {
        const retry=button('기물 다시 확인',async()=>{
          retry.disabled=true;
          const scope=detailScope;
          try{
            const ready=await showMatch();
            if(!report.contains(notice) || match?.id!==record.id || activeIndex!==round.index ||
                match.evidenceKey!==record.evidenceKey)return;
            if(!ready){
              // A transient detail failure leaves the existing DOM in place.
              // Keep one user-requested retry on this exact view, never on a
              // subsequent round, account or revision.
              if(scope && scope===detailScope && detailRetry?.scope===scope)notice.retryScope=scope;
              return;
            }
            const current=match.groups.find(g=>g.index===round.index);
            if(current)showRound(current,false);
          }finally{
            retry.disabled=false;
          }
        });
        retry.title='현재 PC에서 저장된 기물 분석 결과를 다시 확인합니다. AI 요청은 하지 않습니다.';
        notice.append(element('small','기물 대조 미완료'),retry);
      }
      return null;
    }
    if(overview && request===unitRequest && activeIndex===round.index && match?.id===record.id){
      showWearers(record,overview,notice,request,summary);
    }
    // Reuse a single recognition response for both ends. Local frames may
    // still be readable after a wearer edit invalidated the comparison.
    const archived=record.archived===true;
    function comparisonPeer(ref){
      if(request!==unitRequest || match?.id!==record.id || match.evidenceKey!==record.evidenceKey ||
          (archived && (!currentState?.vault?.connected || !record.evidenceKey || match.archived!==true)) ||
          (!archived && (match.archived || (!record.evidenceKey && record!==match))) ||
          activeIndex!==round.index || !Number.isInteger(ref?.index) || ref.index===round.index ||
          Math.abs(ref.index-round.index)>12 ||
          ref.stage===round.stage || record.previousReview || record.boardUnavailable)return null;
      for(const index of [round.index,ref.index]){
        const groups=record.groups.filter(g=>g.index===index);
        const g=groups[0], row=summary.groups[index];
        if(groups.length!==1 || g.error || g.reviewFailed || !row?.gear || row.index!==index ||
            row.stage!==g.stage || !/^[2-9]-[12356]$/.test(g.stage) ||
            !Array.isArray(g.review?.perspectives) || !g.review.perspectives.length ||
            !MatchSummary.evidenceFrame(g,row.gear.capture))return null;
        if(!archived){
          if(GearAdvice.peerEdited(record.id+'.'+index,row.gear,editFrame(g,row.gear.capture),
              currentState?.vault?editStore:null))return null;
          continue;
        }
        // An edited comparison is no longer the pair that produced the hint.
        const prefix='hexnote.gear.'+record.id+'.'+index+'.';
        for(const [key,value] of editMemory){
          if(!key.startsWith(prefix))continue;
          try{if(JSON.parse(value)?.records?.length!==0)return null;}
          catch{return null;}
        }
      }
      return summary.groups[ref.index];
    }
    return {row:summary.groups[round.index], final:summary.final,dictionary:summary.dictionary,
      ...(archived?{archivedPeer:comparisonPeer}:{localPeer:comparisonPeer}),
      samePortraitPacket:samePortraitPacket(record,summary)};
  }
  let currentState, connected=false;
  const beta=byId('beta-check'), topic=byId('beta-topic'), preview=byId('beta-preview');
  const copied=byId('beta-result'), jump=byId('beta-jump');
  for(const label of BetaCheck.topics)topic.add(new Option(label,label));
  function inspect(){
    const record=connected && !currentState.historyUnavailable && match?.id===matchSelect.value &&
      currentState.matches.some(m=>m.id===match.id) ? match:null;
    const notice=report.querySelector('.unit-notice');
    const board=record && notice?.roundKey===record.id+'.'+activeIndex ? notice.boardCounts:null;
    const index=record && (board || report.querySelector('.round-navigation')) ? activeIndex:null;
    const summary=BetaCheck.describe(connected?currentState:null,record,index,board,
      byId('check-version').dataset.installed,topic.value);
    byId('beta-health').replaceChildren(...summary.checks.map(c=>element('span',c.label,c.ok?'ok':'warn')));
    byId('beta-tip').textContent=summary.checks.find(c=>!c.ok)?.tip ||
      (currentState?.active?summary.checks[0].tip:workLabel(record?.id)?summary.checks.at(-1).tip:
      record?.status==='complete'?'라운드를 선택하고 양쪽 배치와 아이템을 확인하세요.':summary.checks[0].tip);
    jump.hidden=!summary.jump || record?.status!=='complete' || !!currentState?.active;
    jump.onclick=()=>{
      const g=match?.groups.find(r=>r.index===summary.jump?.index);
      if(!g || record?.id!==match.id || currentState?.active || !connected){inspect();return;}
      beta.close();
      filterRounds('');
      showRound(g);
    };
    preview.value=summary.text;
    copied.textContent='';
  }
  const opt=byId('beta-auto'), optStatus=byId('beta-send-state');
  let optRevision=0,optSaving=false;
  function optState(){
    opt.checked=Boolean(currentState?.betaConsent);
    opt.disabled=!!currentState?.vault && (!currentState.vault.connected || currentState.vault.busy);
    if(opt.disabled){
      optStatus.textContent='로그인할 때 익명 오류 통계 전송을 선택할 수 있어요.';
      return;
    }
    optStatus.textContent=opt.checked ? currentState.betaNotice || '동의 후 시작하는 경기부터 전송합니다.' : '자동 전송 꺼짐';
  }
  opt.onchange=async()=>{
    const wanted=opt.checked;
    optSaving=opt.disabled=true;
    optRevision++;
    try{
      const response=await fetch('/api/beta-consent',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({betaV1:wanted})});
      const reply=await response.json();
      if(!response.ok || reply.betaConsent!==wanted)throw Error(reply.error||'설정을 확인하지 못했어요.');
      currentState.betaConsent=wanted;
      currentState.betaNotice='';
      optState();
      participationState(currentState);
    }catch(e){
      opt.checked=Boolean(currentState?.betaConsent);
      optStatus.textContent=e.message || '설정을 확인하지 못했어요. 잠시 후 다시 확인하세요.';
    }finally{optRevision++;optSaving=opt.disabled=false;}
  };
  byId('beta-open').onclick=()=>{
    if(!optSaving)optState();
    topic.value=match?.status==='complete'?'복기 결과':'첫 실행';
    inspect();
    beta.showModal();
  };
  topic.onchange=inspect;
  byId('beta-close').onclick=()=>beta.close();
  byId('beta-copy').onclick=async()=>{
    const text=preview.value;
    try{
      await navigator.clipboard.writeText(text);
      if(beta.open && text===preview.value)copied.textContent='복사했어요';
    }catch{
      if(!beta.open || text!==preview.value)return;
      preview.focus();
      preview.select();
      copied.textContent='Ctrl+C로 복사하세요';
    }
  };
  let displayVersion = '';
  let listVersion = '';
  let previousRows = '';
  let saving = false;
  let settingsDirty = false, metaDirty = false;
  const provider = byId('ai-provider');

  function showProvider() {
    byId('builtin-help').hidden = provider.value !== 'builtin';
    const local = provider.value === 'local';
    byId('openai-settings').hidden = provider.value !== 'openai';
    byId('cloud-ai-help').hidden = provider.value !== 'cloud';
    byId('local-ai-help').hidden = !local;
  }
  provider.addEventListener('change', () => {
    settingsDirty = true;
    showProvider();
  });

  function updateLatest() {
    const latest = currentState?.matches.find(row => row.status === 'complete');
    latestMatch.hidden = !latest || latest.id === matchSelect.value || currentState.active;
    latestMatch.dataset.id = latest?.id || '';
    latestMatch.textContent = '최근 경기 열기 · ' + (latest?.rounds || 0) + '구간';
  }

  async function refresh() {
    if (saving) return;
    const request = ++refreshId;
    const revision = startupRevision, betaRevision=optRevision;
    try {
      const response = await fetch('/api/recordings' + (includeHistory ? '?history=all' : ''));
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!data.available || request !== refreshId) return;
      if (data.enabled && data.vault?.checkPending)
        data.archiveNotice='연결이 끊겨 새 경기 기록이 대기 중이에요. TFT 창이 열려 있으면 자동으로 다시 확인해요.';
      if (startup && !startup.disabled && revision === startupRevision) {
        byId('tft-startup-option').hidden = typeof data.tftStartup !== 'boolean';
        startup.checked = data.tftStartup === true;
      }
      const total = data.total ?? data.matches.length;
      const current = matchSelect.value;
      if (!includeHistory && current && total > data.matches.length &&
          !data.matches.some(row => row.id === current)) {
        includeHistory = true;
        return refresh();
      }
      byId('history-warning').textContent = data.historyUnavailable ? '기록 폴더를 열 수 없습니다. 다시 확인 중입니다.' :
        data.unreadable ? '읽지 못한 경기 ' + data.unreadable + '개가 있습니다. 원본은 그대로 보관합니다.' : '';
      if (data.historyUnavailable) data.matches = currentState?.matches || [];
      if(betaRevision!==optRevision || optSaving){
        data.betaConsent=currentState?.betaConsent;
        data.betaNotice=currentState?.betaNotice;
      }
      if(currentState?.vault?.connected && (!data.vault?.connected ||
          currentState.vault.viewSession!==data.vault.viewSession)){
        ++detailId;
        clearDetail('보관함 연결이 바뀌었어요.');
        editMemory.clear();
        location.reload();
        return;
      }
      currentState = data;
      showAccount(data);
      if(beta.open && !optSaving)optState();
      connected=true;
      showUpload(data);
      if (data.active || data.matches.some(m=>m.status==='recording'))
        window.dispatchEvent(new Event('experiment-recording'));
      panel.hidden = false;
      offerOptions(data);
      byId('recorder-enabled').checked = data.enabled;
      if (!settingsDirty) byId('recorder-auto').checked = data.autoAnalyze;
      if (!settingsDirty) byId('share-stats').checked = Boolean(data.shareStats);
      byId('memory-policy').hidden = !data.volatile;
      if (!metaDirty) byId('study-consent').checked = Boolean(data.studyConsent);
      byId('study-notice').textContent = data.studyNotice || '';
      if (!settingsDirty) provider.value = data.provider || 'openai';
      showProvider();
      const keyless = data.provider !== 'openai';
      byId('cloud-offer').hidden = !!(data.vault && !data.vault.connected) ||
        data.provider === 'cloud' && data.enabled && data.autoAnalyze;
      byId('api-settings').hidden = keyless;
      byId('hub-openai-settings').hidden = keyless;
      byId('recorder-forget').hidden = keyless || !data.localKey;
      keyField.placeholder = data.savedKey ? '이 PC에 저장된 키 있음' : data.keyReady ? '설정된 키 사용 중' : 'sk-…';
      configured = keyless || data.keyReady;
      const guide = byId('first-match-guide');
      const showGuide = (!data.vault || data.vault.available) && !data.active && !total && data.enabled && data.volatile && !data.historyUnavailable;
      const ready=data.vault?.available && data.autoAnalyze && data.provider==='builtin';
      byId('first-match-label').textContent=ready?'준비 완료 · TFT를 시작하세요':'첫 경기 준비 · 3단계';
      if (showGuide && guide.hidden) guide.open = !ready;
      guide.hidden = !showGuide;
      const streaming = data.matches.find(match => match.status === 'recording');
      const captureState = Studio.state(data,streaming);
      analyzeMatch.textContent = data.provider==='builtin' ? '남은 라운드 복기' : '남은 라운드 AI 분석';
      const mode=byId('capture-state').dataset.mode;
      const keyHint=!keyless && data.autoAnalyze && !data.keyReady ? '설정에서 OpenAI API 키를 입력해 주세요.' : '';
      status.textContent = [data.archiveNotice ? '' : ['live','warning','review'].includes(mode) ? captureState : '',
        data.message, keyHint].filter(Boolean).join(' ');
      if (data.historyUnavailable) return;
      historyMore.hidden = total <= data.matches.length;
      byId('history-count').textContent = total ? (historyMore.hidden ? total : data.matches.length + '/' + total) + '판' : '';
      const rows = JSON.stringify(data.matches);
      if (rows !== previousRows) {
        previousRows = rows;
        matchSelect.replaceChildren(new Option('저장된 경기 선택', ''));
        for (const match of data.matches) {
          const started = Date.parse(match.started);
          const date = Number.isFinite(started) ? savedDate.format(started) : '시간 미확인';
          const captureCount = match.archived ? ` · 복기 ${match.analyzed}개` :
            Number.isInteger(match.captures) ? ` · 캡처 ${match.captures}장` : '';
          const state = match.uploadPending ? '저장 대기' : match.partialReview ? '부분 기록' :
            match.previousReview ? '이전 배치 보관' : match.boardUnavailable ? '복기만 보관' : match.archived ? '보관됨' : match.recoveredEnd ? '종료 복구' : matchStates[match.status];
          const label=match.uploadPending || match.partialReview || match.recoveredEnd || match.boardUnavailable || match.previousReview ? state :
            match.archived || match.status==='complete' ? match.rounds+' 라운드' : state;
          const option=new Option(`${date}  ·  ${label}`, match.id);
          option.title=`${date} · ${state} · ${match.rounds}구간${captureCount}`;
          matchSelect.add(option);
        }
        matchSelect.value = data.matches.some((row) => row.id === current) ? current : data.matches[0]?.id || '';
      }
      updateLatest();
      const summary = data.matches.find((row) => row.id === matchSelect.value);
      const listRevision=listingRevision(summary);
      const version = JSON.stringify([summary, listRevision, data.analysis, data.queued, workLabel(summary?.id), data.keyReady, data.provider]);
      if (version !== listVersion || !match) {
        const scope=reviewScope(summary);
        if(scope && detailRetry?.scope===scope &&
            (data.active || (listRevision===detailRetry.revision && performance.now()<detailRetry.next)))return;
        if(!await showMatch() || request!==refreshId)return;
        if(match?.id===summary?.id)listVersion=version;
      }
      // A game can end without changing this older match's summary. Resume
      // its deferred unit pass once, without dismissing a draft or modal.
      const notice=report.querySelector('.unit-notice');
      const resumeRetry=notice?.retryScope && !detailRetry && notice.retryScope===detailScope &&
        detailScope===reviewScope(summary) && notice.roundKey===match?.id+'.'+activeIndex;
      if(request===refreshId && !data.active && !busy() && match?.id===summary?.id &&
          (notice?.dataset.resume==='true' || resumeRetry) && !document.querySelector('dialog[open]') &&
          !report.querySelector('input:focus,select:focus,textarea:focus,.move-name[aria-expanded=true]')){
        const current=match.groups.find(g=>g.index===activeIndex);
        if(current){
          delete notice.retryScope;
          showRound(current,false);
        }
      }
    } catch {
      if (!panel.hidden && request === refreshId) {
        status.textContent = '자동 기록 상태를 확인할 수 없습니다. 잠시 후 다시 확인합니다.';
        connected=false;
        Studio.unavailable();
      }
    }
  }

  async function saveSettings({includeKey = false, forget = false, applyStats = false, metaOnly = false} = {}) {
    if(saving)return;
    saving = true;
    const button = byId(metaOnly?'meta-save':'recorder-save');
    button.disabled = true;
    let failed;
    try {
      const response = await fetch('/api/recordings', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({
          enabled: byId('recorder-enabled').checked, autoAnalyze: includeKey ? byId('recorder-auto').checked : currentState.autoAnalyze,
          provider: includeKey ? provider.value : currentState.provider,
          apiKey: includeKey && provider.value === 'openai' ? keyField.value.trim() : '',
          rememberKey: includeKey && provider.value === 'openai' && byId('recorder-remember-key').checked,
          shareStats: applyStats && !currentState.vault ? byId('share-stats').checked : undefined,
          studyConsentV1: metaOnly || (applyStats && !currentState.vault) ? byId('study-consent').checked : undefined,
          forgetKey: forget,
        }),
      });
      if (!response.ok) throw new Error((await response.json()).error || '설정을 저장하지 못했습니다.');
      if(metaOnly || (applyStats && !currentState.vault))metaDirty=false;
      if(!metaOnly)settingsDirty=false;
      if (includeKey || forget) {
        keyField.value = '';
        byId('recorder-remember-key').checked = false;
      }
    } catch (error) {
      failed = error.message;
    } finally {
      saving = false;
      button.disabled = false;
      const feedback=byId('settings-feedback');
      if (failed) (metaOnly ? byId('study-notice') : feedback).textContent = failed;
      else {
        await refresh();
        if(metaOnly)byId('study-notice').textContent = '연구 설정을 저장했어요.';
        else feedback.textContent='설정을 저장했어요.';
      }
    }
  }

  async function loadCaptures(selectedMatch, round, names) {
    if (byId('submit').disabled) return;
    if (captures.length && !window.confirm('현재 선택한 캡처를 이 구간의 기록으로 바꿀까요?')) return;
    try {
      const files = await Promise.all(names.sort((a, b) => frameOrder(round, a, b)).map(async (frame) => {
        const response = await fetch(frameUrl(selectedMatch, round, frame));
        if (!response.ok) throw new Error('기록한 캡처를 읽지 못했습니다.');
        return new File([await response.blob()], (round.stage || round.index)+'-'+frame+'.jpg', {type: 'image/jpeg'});
      }));
      for (const capture of captures) URL.revokeObjectURL(capture.url);
      captures = [];
      addFiles(files);
      form.elements.namedItem('stage').value = round.stage || '';
      form.elements.namedItem('patch').value = selectedMatch.patch || '';
      byId('match').value = new Date(selectedMatch.started).toLocaleString('ko-KR');
      setStatus('자동 기록의 캡처를 불러왔습니다. 필요한 경우 시점을 지정하고 라운드 분석을 누르세요.');
    } catch (error) {
      setStatus(error.message, true);
    }
  }

  function frameOrder(round, a, b) {
    const seconds = round.frameTimes || {};
    const slots = Object.keys(frameLabels);
    return (seconds[a] ?? slots.indexOf(a)) - (seconds[b] ?? slots.indexOf(b));
  }

  function frameUrl(selectedMatch, round, frame) {
    return '/api/recordings/' + selectedMatch.id + '/' + round.index + '/' + frame + '.jpg';
  }

  function button(text, action) {
    const node = element('button', text, 'secondary');
    node.type = 'button';
    node.addEventListener('click', action);
    return node;
  }

  function compareStreak(record,round) {
    const estimate=round.streakEstimate;
    const other=estimate ? record.groups.find(g=>g.index===estimate.index) : round;
    if (!other) return;
    const dialog=element('dialog','','rack-dialog streak-dialog');
    dialog.setAttribute('aria-label','연속 기록 비교');
    const header=element('header');
    const title=element('div');
    title.append(element('strong',round.stage+' · '+(estimate?.verdict || round.review.verdict)+' 추정'),
      element('small',estimate?'다음 대인전의 연속 기록과 비교':'같은 라운드의 시작과 종료 표시 비교'));
    header.append(title,button('닫기',()=>dialog.close()));
    const cards=element('div','','streak-cards');
    function card(group,end,label) {
      const panel=element('section');
      const caption=element('small');
      const image=element('canvas');
      image.width=264; image.height=120;
      image.setAttribute('aria-label','상점 옆 연속 기록 영역');
      const readings=group.review.streakReadings;
      const slots=(readings ? Object.keys(readings) : group.reviewFrames || [])
        .filter(k=>(k==='last')===end && Object.hasOwn(frameLabels,k) && group.frames.includes(k) &&
          !group.compactShopFrames?.includes(k) && !group.unreadableFrames?.includes(k))
        .sort((a,b)=>frameOrder(group,a,b));
      const phase=end?'종료 무렵':group===round?'교전 전':'시작';
      panel.append(element('small',group.stage+' · '+phase),element('strong',label,
        label.endsWith('승')?'won':'lost'),image,caption);
      // Decode one requested frame per side. Keep only the counter crop.
      let cursor=0, request=0;
      function draw() {
        const slot=slots[cursor];
        const id=++request;
        image.hidden=true;
        caption.textContent=slot?'표시 읽는 중…':'비교할 장면 없음';
        if (!slot) return;
        const img=new Image();
        img.onload=()=>{
          if (!dialog.open || id!==request) return;
          const h=img.naturalHeight, scale=h/804;
          image.getContext('2d').drawImage(img,img.naturalWidth/2+35*scale,644*scale,
            88*scale,40*scale,0,0,image.width,image.height);
          image.hidden=false;
          caption.textContent=(readings || end?'':'후보 · ')+frameLabels[slot];
        };
        img.onerror=()=>{if(id===request)caption.textContent='원본을 불러올 수 없어요';};
        img.src=frameUrl(record,group,slot);
      }
      if(slots.length>1){
        const cycle=button('',()=>{
          cursor=(cursor+1)%slots.length;
          cycle.textContent='다른 장면 · '+(cursor+1)+'/'+slots.length;
          draw();
        });
        cycle.textContent='다른 장면 · 1/'+slots.length;
        panel.append(cycle);
      }
      cards.append(panel);
      draw();
    }
    dialog.append(header,cards,element('small',estimate?
      '종료 표시를 읽지 못해 바로 다음 교전의 시작 표시를 사용했어요. 화면 추정치는 실제 승패와 다를 수 있어요.':
      '상점 옆 불꽃 색과 숫자를 비교했어요. 이전 버전의 기록은 표시를 읽은 정확한 장면 대신 후보를 보여줘요.'));
    if(estimate) dialog.append(button(other.stage+' 라운드 열기',()=>{
      dialog.close();
      if (match===record) showRound(other);
      else if (match?.id===record.id) {
        const target=match.groups.find(g=>g.index===other.index && g.stage===other.stage);
        if(target)showRound(target);
      }
    }));
    dialog.onclose=()=>dialog.remove();
    document.body.append(dialog);
    dialog.showModal();
    card(round,false,round.review.streak);
    card(other,!estimate,estimate?.streak || round.review.endStreak);
  }

  function busy() {
    return Boolean(workLabel(match?.id));
  }

  async function queueReview(index, builtin = false) {
    if (!match || match.id!==matchSelect.value || detailRetry || busy() || recoverBuiltin.disabled) return;
    if (!builtin && provider.value !== currentState?.provider) {
      Studio.openSettings(true);
      byId('settings-feedback').textContent = '분석 설정을 먼저 저장해 주세요.';
      analysisStatus.textContent = '분석 설정을 먼저 저장해 주세요.';
      return;
    }
    const keyless = builtin || currentState?.provider !== 'openai';
    const key = keyless ? '' : keyField.value.trim() || byId('api-key').value.trim();
    if (!keyless && !key && !currentState?.keyReady) {
      Studio.openSettings(true);
      byId('settings-feedback').textContent = 'OpenAI API 키를 입력한 뒤 다시 분석해 주세요.';
      keyField.focus();
      analysisStatus.textContent = 'OpenAI API 키를 입력한 뒤 다시 분석해 주세요.';
      return;
    }
    try {
      recoverBuiltin.disabled = true;
      analysisStatus.textContent = builtin ? '기본 복기 요청 중입니다.' : '복기 요청 중입니다.';
      const response = await fetch('/api/recordings/' + match.id + '/review', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(builtin ? {builtin:true} : {round: index, apiKey: key}),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'AI 분석을 시작하지 못했습니다.');
      listVersion = '';
      await refresh();
    } catch (error) {
      analysisStatus.textContent = error.message;
    } finally {
      recoverBuiltin.disabled = false;
    }
  }

  function roundVersion(round) {
    const outcomes=match.groups.map(g=>[g.index,g.stage,MatchSummary.result(g),g.review?.streak,
      g.review?.endStreak,g.review?.coachFocus,g.streakEstimate,issues.get(g.index),
      g.streakConflict,g.review?.streakReadings,g.review?.factors?.[0]?.captureNumber,g.reviewFrames,
      g.review?.state,Boolean(g.error || g.reviewFailed)]);
    const activeRound=currentState?.analysis?.match===match.id ? currentState.analysis.round : null;
    return JSON.stringify([match.id, match.status, match.archived, detailRevision, match.evidenceKey, match.portraitKey, reportOnly(match),
      round, outcomes, workLabel(match.id), activeRound]);
  }

  function openInitial(round){
    if(!round)return;
    waitingForReview=!!match.autoPending && !round.review;
    showRound(round,false);
  }

  function showRound(round, focus = true, openCoaching = false, wearerCheck = null) {
    if(focus)stayOnRound();
    activeIndex = round.index;
    displayVersion = roundVersion(round);
    const selectedMatch = match;
    const uniqueRound=Number.isInteger(round.index) && round.index>0 &&
      selectedMatch.groups.filter(g=>g.index===round.index).length===1;
    const label = round.stage ? round.stage + ' 라운드' : '시간 구간 ' + round.index;
    const evidence = section(round.review && !match.archived ? '저장된 원본 캡처' : label, 'recording-evidence');
    const navigation = element('div', '', 'round-navigation');
    const preview=(g,frame)=>!selectedMatch.archived && Object.hasOwn(frameLabels,frame)
      ? frameUrl(selectedMatch,g,frame)+'?preview=1' : null;
    const readTurn=selectedMatch.archived || selectedMatch.autoPending || selectedMatch.recoveredEnd
      ? null : async (g,signal)=>{
        if(currentState?.active)throw new Error();
        const response=await fetch('/api/recordings/'+selectedMatch.id+'/'+g.index+'/turn',{signal});
        if(!response.ok)throw new Error();
        return (await response.json()).rounds;
      };
    const finished=selectedMatch.status==='complete' && !selectedMatch.autoPending && !selectedMatch.recoveredEnd;
    const flow=finished?Lessons.flowCard(Lessons.highlight(selectedMatch.groups,MatchSummary.previousReview,MatchSummary.streakHold),
      g=>showRound(g,true,true)):null;
    const overview = selectedMatch.status==='complete'
      ? MatchSummary.make(selectedMatch.groups, round.index, g=>showRound(g),()=>filterRounds('check',true),
          MatchSummary.progress(currentState?.matches || [],selectedMatch.id,selectedMatch.groups),preview,readTurn,flow,
          captureWindow(selectedMatch)) : null;
    // Some rounds have no gear panel and never enter recognize().
    if(overview && (!round.review?.factors?.length || round.review.viewBlocked ||
        !['cloud','local'].includes(round.review.analysisProvider))){
      const cached=currentWearers(selectedMatch);
      if(cached)showWearers(selectedMatch,overview,null,cached.request,cached.summary);
    }
    if(!inFilter(round)) filterRounds('');
    const checking=activeFilter==='check';
    if(checking){
      const notice=element('div','','check-reasons');
      notice.append(element('strong',label));
      for(const reason of issues.get(round.index))notice.append(element('span',reason));
      evidence.append(notice);
    }
    function refreshNav() {
      const rounds=selectedMatch.groups.filter(inFilter);
      const current=rounds.findIndex(item=>item.index===round.index);
      const back=button('‹',()=>showRound(rounds[current-1]));
      const next=button('›',()=>showRound(rounds[current+1]));
      back.setAttribute('aria-label','이전 라운드');
      next.setAttribute('aria-label','다음 라운드');
      back.disabled=current<=0;
      next.disabled=current<0 || current===rounds.length-1;
      navigation.replaceChildren(back,element('span',(current+1)+' / '+rounds.length),next);
    }
    navigation.addEventListener('round-filter',refreshNav);
    refreshNav();
    evidence.append(navigation);
    if (!round.review) {
      const running = currentState?.analysis?.match === match.id && currentState.analysis.round === round.index;
      const notice = element('div', '', 'analysis-notice');
      notice.setAttribute('role', 'status');
      notice.dataset.failed = String(Boolean(round.error && !running));
      if(match.archived && match.partialReview){
        const t=round.elapsedSeconds;
        const when=Number.isFinite(t)&&t>=0 ? ' · 기록 시작 후 '+Math.floor(t/60)+'분 '+Math.floor(t%60)+'초' : '';
        notice.append(element('strong','부분 기록'+when),
          element('p','이 경기의 라운드를 분석하지 못해 확인 가능한 구간 정보만 남겼어요. 원본 사진은 보관하지 않아 다시 분석할 수 없어요.'));
      }else{
        notice.append(element('strong', match.archived ? '이 구간은 분석 결과가 없습니다' : running ? 'AI가 이 라운드를 분석하고 있습니다' : round.error ? '복기를 만들지 못했습니다' : '캡처 저장됨 · 복기 전'));
        notice.append(element('p', match.archived ? '원본 사진이 없어 재분석할 수 없어요. 복기가 완료된 다른 라운드를 선택하세요.' : running ? '완료되면 이 자리에 승패 요인과 다음 선택이 표시됩니다.' :
          round.error || '분석하면 승패 요인과 다음 선택을 이 자리에서 볼 수 있어요.'));
      }
      evidence.append(notice);
    }
    const missing = new Set(round.unreadableFrames || []);
    const names = match.archived ? [] : round.frames.filter(name=>!missing.has(name)).sort((a, b) => frameOrder(round, a, b));
    if (missing.size && names.length) {
      const note=element('p','복기할 때 읽지 못한 캡처 '+missing.size+'장을 제외했습니다.','fine skipped-frames');
      note.title=[...missing].map(name=>frameLabels[name] || name).join(' · ');
      evidence.append(note);
    }
    const viewer = element('div', '', 'capture-viewer');
    const hero = element('img');
    const full = element('a');
    full.target = '_blank';
    full.rel = 'noopener';
    full.append(hero);
    full.addEventListener('click', (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      zoom(source.frames, names.indexOf(viewer.dataset.current), label, index => {
        if (viewer.isConnected) jumpFrame(names[index]);
      });
    });
    const caption = element('strong');
    const roundKey = selectedMatch.id + '/' + round.index;
    const previous = report.querySelector('.capture-viewer');
    const sameRound = previous?.dataset.round === roundKey;
    const selectedFrames = new Set(sameRound ? (previous.dataset.picks || '').split(',').filter(name => names.includes(name)) : []);
    viewer.dataset.round = roundKey;
    const manual = button('선택한 장면으로 수동 복기 (0/3)', () => loadCaptures(selectedMatch, round, [...selectedFrames]));
    manual.disabled = true;
    const pick = button('수동 복기에 포함', () => {
      const name = viewer.dataset.current;
      if (selectedFrames.has(name)) selectedFrames.delete(name);
      else if (selectedFrames.size < 3) selectedFrames.add(name);
      selectFrame(name);
    });
    const strip = element('div', '', 'capture-strip');
    // Most rounds are reviewed on the board. Decode the gallery only
    // when the viewer is opened, with one full image for the active frame.
    let mounted = false;
    function showImages() {
      if (mounted || !names.length) return;
      mounted = true;
      hero.src = full.href;
      for (const tile of strip.children) {
        const image = tile.querySelector('img');
        image.src = frameUrl(selectedMatch, round, tile.dataset.frame) + '?preview=1';
      }
    }
    const shortcuts = element('div', '', 'frame-shortcuts');
    const flagged = MatchSummary.frameWarnings(round);
    let basis;
    function jumpFrame(name) {
      selectFrame(name);
      const tile = [...strip.children].find(b=>b.dataset.frame===name);
      if (tile) strip.scrollLeft = tile.offsetLeft-strip.offsetLeft-(strip.clientWidth-tile.offsetWidth)/2;
    }
    const goBasis = button('교전 근거 보기', () => jumpFrame(basis));
    goBasis.hidden = true;
    shortcuts.append(goBasis);
    const flaggedNames = names.filter(name=>flagged.has(name));
    if (flaggedNames.length) {
      const caution = button('시점 확인 · ' + flaggedNames.length + '장', () => {
        const next = (flaggedNames.indexOf(viewer.dataset.current)+1)%flaggedNames.length;
        jumpFrame(flaggedNames[next]);
      });
      caution.classList.add('frame-caution');
      caution.title = '시점이나 라운드 확인이 필요한 장면을 차례로 봅니다.';
      shortcuts.append(caution);
    }
    if (round.viewBreaks?.length) {
      const mark = element('small', '상점 접힘 감지 · ' + round.viewBreaks[0] + '초');
      mark.title = '구간 시작 후 처음 감지한 시각입니다. 정찰 또는 공동 선택 중일 수 있습니다.';
      shortcuts.append(mark);
    }
    const gaps = Array.isArray(round.captureGaps) ? round.captureGaps.filter(g =>
      Number.isFinite(g?.after) && Number.isFinite(g.seconds) && g.seconds > 0) : [];
    if (gaps.length) {
      const edges = new Set();
      for (const gap of gaps) {
        edges.add(names.filter(n => round.frameTimes?.[n] <= gap.after).at(-1));
        edges.add(names.find(n => round.frameTimes?.[n] > gap.after));
      }
      const targets = [...edges].filter(Boolean);
      const label = gaps.length === 1 ? '수신 공백 · '+gaps[0].seconds+'초' : '수신 공백 · '+gaps.length+'회';
      const mark = targets.length > 1 ? button(label, () => {
        jumpFrame(targets[(targets.indexOf(viewer.dataset.current)+1) % targets.length]);
      }) : element('small', label);
      mark.classList.add('frame-caution');
      mark.title = gaps.map(g=>g.after+'초 이후 '+g.seconds+'초간 화면 수신 중단').join(' · ')+
        (targets.length > 1 ? '. 눌러서 공백 전후의 저장 장면을 확인하세요.' : '.');
      shortcuts.append(mark);
    }
    if (round.stageRechecked) {
      const mark = element('small', '라운드 번호 재확인');
      mark.title = '번호가 한 번 가려져 앞뒤 두 장의 일치 여부를 확인했습니다.';
      shortcuts.append(mark);
    }
    function markBasis(number) {
      const name = round.reviewFrames?.[number-1];
      if (round.review?.viewBlocked || !names.includes(name) || flagged.has(name)) return;
      const follow = !viewer.dataset.current || viewer.dataset.current === basis;
      basis = name;
      goBasis.hidden = false;
      shortcuts.hidden = false;
      for (const tile of strip.children) tile.classList.toggle('frame-basis', tile.dataset.frame===name);
      if (viewer.dataset.current) selectFrame(follow ? name : viewer.dataset.current);
    }
    function selectFrame(name) {
      viewer.dataset.current = name;
      viewer.dataset.picks = [...selectedFrames].join(',');
      pick.disabled = !selectedFrames.has(name) && selectedFrames.size >= 3;
      pick.textContent = selectedFrames.has(name) ? '선택 해제' : '이 장면을 수동 복기에 포함';
      pick.setAttribute('aria-pressed', String(selectedFrames.has(name)));
      manual.disabled = !selectedFrames.size;
      manual.textContent = '선택한 장면으로 수동 복기 (' + selectedFrames.size + '/3)';
      full.href = frameUrl(selectedMatch, round, name);
      hero.dataset.preview = full.href + '?preview=1';
      if (mounted && hero.src !== full.href) hero.src = full.href;
      hero.alt = label + ' · ' + frameLabels[name];
      full.setAttribute('aria-label', hero.alt + ' 원본 열기');
      const seconds = round.frameTimes?.[name];
      caption.textContent = frameLabels[name] + (Number.isFinite(seconds) ? ' · ' + seconds + '초' : '');
      caption.dataset.caution = String(flagged.has(name));
      if (flagged.get(name)==='판정 보류') caption.textContent += ' · 판정 보류 · 같은 순간의 시점이나 라운드 정보가 달라 교전 근거에서 제외했어요.';
      else if (flagged.has(name)) caption.textContent += ' · ' + flagged.get(name) + ' · 실제 교전인지 확인하세요';
      else if (basis===name) caption.textContent += ' · 교전 근거';
      for (const tile of strip.children) tile.setAttribute('aria-pressed', String(tile.dataset.frame === name));
    }
    for (const name of names) {
      const tile = button('', () => selectFrame(name));
      tile.dataset.frame = name;
      if (flagged.has(name)) tile.classList.add('frame-caution');
      const image = element('img');
      image.alt = '';
      image.decoding = 'async';
      image.fetchPriority = 'low';
      image.onerror = () => { image.hidden = true; };
      const inputNumber = round.reviewFrames?.indexOf(name) ?? -1;
      const hint = flagged.get(name) || (inputNumber >= 0 ? '분석 #' + (inputNumber + 1) : '');
      tile.append(image, element('span', frameLabels[name] + (hint ? ' · ' + hint : '')));
      strip.append(tile);
    }
    if (names.length) {
      markBasis(round.review?.gear?.capture || round.review?.factors?.[0]?.captureNumber);
      const prior = (sameRound && previous.dataset.analyzed && previous.dataset.current) || basis || (sameRound && previous.dataset.current);
      if (round.review) viewer.dataset.analyzed = '1';
      const clear = name => names.includes(name) && !flagged.has(name);
      selectFrame(names.includes(prior) ? prior : ['both-bars', 'opening', 'middle'].find(clear) || names.find(clear) || names[0]);
      shortcuts.hidden = !basis && shortcuts.childElementCount===1;
      viewer.append(shortcuts,full, caption, strip, pick);
      evidence.append(viewer);
    }
    for (const chip of byId('recording-rounds').children) {
      chip.setAttribute('aria-pressed', String(chip.dataset.index === String(round.index)));
    }
    const actions = element('div', '', 'recording-actions');
    if (!round.review && !selectedMatch.archived && selectedMatch.status !== 'recording') {
      const analyze = button(round.error ? '분석 다시 시도' : '이 라운드 분석', () => queueReview(round.index));
      analyze.disabled = !!busy();
      actions.append(analyze);
    }
    const source = {
      ...(currentState?.vault?{editStore}:{}),
      archived:selectedMatch.archived,
      patch:selectedMatch.patch, status:selectedMatch.status, key:uniqueRound?selectedMatch.id + '.' + round.index:null,
      frames:names.map(name=>({
        name:frameLabels[name]||name, url:frameUrl(selectedMatch,round,name), seconds:round.frameTimes?.[name],
        warning:flagged.get(name), get basis(){return name===basis;}
      }))
    };
    if (names.length) actions.append(manual);
    if (!round.review && names.length && selectedMatch.status === 'complete') {
      const unknown = () => ({coverage:'미확인',units:[]});
      actions.append(button('이 교전 실험하기', () => ExperimentView.review({
        boards:{own:unknown(),opponent:unknown()}, state:{stage:round.stage||label}, verdict:'미확인'
      },null,false,source)));
    }
    evidence.insertBefore(actions, viewer.parentNode === evidence ? viewer : null);
    if (round.review) {
      const unitNotice=element('span','','unit-notice');
      unitNotice.setAttribute('role','status');
      unitNotice.roundKey=selectedMatch.id+'.'+round.index;
      let portraitCapture;
      const crops=uniqueRound && selectedMatch.archived && currentState?.vault && !round.review.viewBlocked &&
        !round.error && !round.reviewFailed &&
        Array.isArray(selectedMatch.samples) ? selectedMatch.samples.slice(0,12).filter(
          sample=>Array.isArray(sample)&&sample[0]===round.index) : [];
      renderReport(round.review, null, false, {
        savedPortrait:crops.length ? (team,u,points,gear)=>portraitCapture ?
          ReviewBoard.savedPortrait(crops,team,u,points,portraitCapture,gear) : null : null,
        portraitGuard:number=>MatchSummary.portraitGuard(round,number),
        ...source, evidence:selectedMatch.archived?null:evidence, navigation, overview, wearerCheck,
        openEvidence:checking && !wearerCheck, onCapture:markBasis, onEvidence:showImages,
        estimate:round.streakEstimate,openCoaching,
        lessonHold:!!(round.captureUnavailable || round.reviewFailed || round.error ||
          [round.viewBreaks,round.captureGaps,round.unreadableFrames,round.compactShopFrames]
            .some(v=>v!=null && (!Array.isArray(v)||v.length))),
        previousReview:MatchSummary.previousReview(selectedMatch.groups,round),
        streakHold:MatchSummary.streakHold(selectedMatch.groups,round),
        compareStreak:selectedMatch.archived?null:()=>compareStreak(selectedMatch,round),
        edited: () => {
          if (!selectedMatch.archived && (currentState?.shareStats || currentState?.betaConsent)) fetch('/api/quality-edit',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({match:selectedMatch.id})}).catch(()=>{});
        },
        onWearerEdits:(units,items)=>unitNotice.wearerEdits?.(units,items),
        unitNotice, recognize: async () => {
          const result=await recognize(selectedMatch, round, unitNotice, overview);
          const capture=result?.row?.gear?.capture;
          portraitCapture=crops.length && result?.samePortraitPacket &&
            MatchSummary.evidenceFrame(round,capture) ? capture : null;
          return result;
        },
        archivedFollowup: (row, slot) => {
          const n=row?.gear?.capture;
          return selectedMatch.archived===true && !round.error && !round.reviewFailed &&
            row?.index===round.index && row.stage===round.stage && /^[1-9]-[1-9]$/.test(round.stage) &&
            ['opening','opening-alt','opening-late','both-bars'].includes(slot) &&
            Array.isArray(round.review.perspectives) && round.review.perspectives.length>0 &&
            !!MatchSummary.evidenceFrame(round,n) && MatchSummary.evidenceFrame(round,n,slot)===slot;
        },
        frameKey: number => uniqueRound ? editFrame(round,number) : null,
        read: async () => {
          if(!uniqueRound || selectedMatch.archived || currentState?.active || !round.review.factors?.length)return null;
          const res = await fetch('/api/recordings/' + selectedMatch.id + '/' + round.index + '/gear');
          if (!res.ok) throw new Error();
          return res.json();
        },
        image: selectedMatch.archived?null:(n,index,slot) => {
          const group=index==null ? round : selectedMatch.groups.find(g=>g.index===index);
          const frame=MatchSummary.evidenceFrame(group,n,slot);
          return Object.hasOwn(frameLabels,frame) ? frameUrl(selectedMatch,group,frame) : null;
        }
      });
      if (selectedMatch.archived) navigation.classList.add('archive-navigation');
      // The original viewer remains mounted while switching review tabs.
      listSelection();
    } else {
      report.replaceChildren(evidence);
      showImages();
      if (overview) {
        const summary=element('details','','pending-overview');
        summary.append(element('summary','경기 요약'),overview);
        report.prepend(summary);
      }
      listSelection();
    }
    if (focus) report.focus({preventScroll:true});
    if (focus && report.getBoundingClientRect().top < 0) report.scrollIntoView({block:'start'});
  }

  const filters = byId('round-filter');
  let activeFilter = '';
  function listSelection() {
    const list=byId('recording-rounds');
    const active=list.querySelector('[aria-pressed="true"]');
    if(!active || active.hidden)return;
    if(list.scrollWidth>list.clientWidth+1){
      const x=active.getBoundingClientRect().left-list.getBoundingClientRect().left;
      if(x<0 || x+active.offsetWidth>list.clientWidth)
        list.scrollLeft+=x+(active.offsetWidth-list.clientWidth)/2;
    }
    const diff=active.getBoundingClientRect().top-list.getBoundingClientRect().top;
    if(diff<0 || diff+active.offsetHeight>list.clientHeight)
      list.scrollTop+=diff-list.clientHeight/2+active.offsetHeight/2;
  }
  // A narrow window uses a horizontal timeline. Keep the same round in view
  // when switching between the vertical and horizontal lists.
  new ResizeObserver(listSelection).observe(byId('recording-rounds'));
  function listedResult(round){
    return round.review && repeatedRounds.get(round.index)?.counted===false ?
      'unknown' : MatchSummary.result(round);
  }
  function inFilter(round) {
    return activeFilter==='check' ? issues.has(round.index) :
      !activeFilter || listedResult(round)===activeFilter;
  }
  function filterRounds(filter,select=false) {
    if(select)stayOnRound();
    const leaving=activeFilter==='check' && filter!=='check';
    activeFilter=filter;
    const list=byId('recording-rounds');
    for(const b of filters.children)b.setAttribute('aria-pressed',String(b.dataset.filter===filter));
    let shown=0;
    for(const chip of list.querySelectorAll('button')){
      const reasons=issues.get(Number(chip.dataset.index));
      chip.hidden=filter==='check' ? !reasons : !!filter && chip.dataset.result!==filter;
      if(filter==='check' && reasons){
        chip.lastChild.textContent=reasons[0].split(/ [0-9]/)[0];
        chip.setAttribute('aria-label',chip.dataset.label+' · '+reasons.join(' · '));
      } else {
        chip.lastChild.textContent=chip.dataset.detail;
        chip.setAttribute('aria-label',chip.dataset.label);
      }
      if(!chip.hidden)shown++;
    }
    list.querySelector('p')?.remove();
    if(!shown)list.append(element('p','해당하는 라운드가 없습니다.','fine'));
    const nav=report.querySelector('.round-navigation');
    if(nav && report.querySelector('.recording-evidence,.archive-navigation'))nav.dispatchEvent(new Event('round-filter'));
    if(select && shown) {
      const selected=list.querySelector('button[aria-pressed="true"]:not([hidden])');
      if(!selected || filter==='check' || leaving) (selected || list.querySelector('button:not([hidden])')).click();
    }
    listSelection();
  }
  for(const b of filters.children)b.onclick=()=>filterRounds(b.dataset.filter,true);
  document.addEventListener('keydown',event=>{
    if(event.altKey||event.ctrlKey||event.shiftKey||event.metaKey||byId('review-view').hidden ||
       event.target.closest('input,textarea,select,dialog,[contenteditable]'))return;
    const direction=event.key==='ArrowLeft'?'이전':event.key==='ArrowRight'?'다음':null;
    if(!direction)return;
    const btn=report.querySelector('.round-navigation button[aria-label="'+direction+' 라운드"]');
    if(btn&&!btn.disabled){event.preventDefault();btn.click();}
  });
  function resetFilter(){
    activeFilter='';
    filters.hidden=true;
  }

  function captureWindow(record){
    const t=record.captureDelaySeconds;
    if(record.status!=='complete' || !Number.isInteger(t) || t<90 || t>10800)return '';
    const elapsed=Math.floor(t/60)+'분'+(t%60?' '+t%60+'초':'');
    return '경기 진입 약 '+elapsed+' 뒤부터 기록했어요.';
  }

  // A retry may keep the open view only while this exact completed record
  // is still listed in the same login session. Never persist a fallback.
  function reviewScope(row) {
    const vault=currentState?.vault;
    if(!row || row.status!=='complete' || !row.evidenceKey || currentState.historyUnavailable ||
       (vault && (!vault.connected || !vault.viewSession || vault.busy)) ||
       (vault && row.archived && !Number.isFinite(row.expires)) ||
       (row.expires!=null && (!Number.isFinite(row.expires) || row.expires*1000<=Date.now())))return null;
    return JSON.stringify([vault?.viewSession,row.id,row.started,row.evidenceKey,!!row.archived,
      row.expires,row.rounds,row.analyzed,!!row.previousReview,!!row.boardUnavailable]);
  }

  // A verified migration changes the detail key, never the vault's original
  // key. Require both the previous detail proof and a fresh 503 confirmation
  // from the same vault. This exception never applies to /units or to edits.
  function sameDetailEvidence(row,entry){
    if(entry!==undefined && (!entry || row.id!==entry.id || row.started!==entry.started ||
        row.expires!==entry.expires || row.evidenceKey!==entry.evidenceKey))return false;
    if(row.evidenceKey===match.evidenceKey)return true;
    const proof=match.legacyEvidence;
    return !!proof && !!entry && row.archived===true && match.archived===true &&
      row.hasBoards===true && !row.boardUnavailable && !row.previousReview && !row.uploadPending &&
      !row.partialReview && !match.partialReview &&
      typeof row.started==='string' && !!row.started && row.started===match.started &&
      row.patch===match.patch && row.rounds===match.groups.length &&
      row.expires===proof.expires && proof.viewSession===currentState.vault.viewSession &&
      typeof match.evidenceKey==='string' && /^[a-f0-9]{64}$/.test(match.evidenceKey) &&
      typeof row.evidenceKey==='string' && /^[a-f0-9]{64}$/.test(row.evidenceKey) &&
      row.evidenceKey===proof.evidenceKey;
  }

  function clearDetail(message) {
    if(report.querySelector('.recording-evidence,.archive-navigation')){
      if(dialog.open)dialog.close();
      for(const d of document.querySelectorAll('.original-dialog[open]'))d.close();
      report.replaceChildren(element('p',message,'empty'));
    }
    match=null;
    repeatedRounds.clear();
    stayOnRound();
    unitKey=unitRequest=wearerContext=activeIndex=detailScope=detailRetry=null;
    detailRevision=0;
    displayVersion=listVersion='';
    resetFilter();
    byId('recording-rounds').replaceChildren();
    analyzeMatch.hidden=recoveryPanel.hidden=byId('match-storage').hidden=byId('coach-focus').hidden=true;
    byId('coach-focus').onclick=null;
    analysisStatus.textContent='';
    analysisStatus.classList.remove('analysis-failed');
  }

  // The vault request timeout can outlast a poll. Share that one read so
  // slow connections neither duplicate downloads nor starve the response.
  async function showMatch() {
    const id=matchSelect.value;
    const summary=currentState?.matches.find(r=>r.id===id);
    const scope=reviewScope(summary);
    const revision=listingRevision(summary);
    const key=JSON.stringify([id,scope,summary,revision]);
    if(detailPending?.key===key)return detailPending.read;
    const pending={key,read:loadDetail(id,scope,revision)};
    detailPending=pending;
    try{return await pending.read;}
    finally{if(detailPending===pending)detailPending=null;}
  }

  async function loadDetail(matchId,scope,revision) {
    const request = ++detailId;
    const list = byId('recording-rounds');
    if(match && match.id!==matchId)clearDetail('선택한 경기를 불러오고 있어요.');
    recoveryPanel.hidden = true;
    byId('coach-focus').hidden = true;
    const storage=byId('match-storage');
    storage.hidden=true;
    if (!matchId) {
      clearDetail('저장된 경기를 선택해 주세요.');
      return;
    }
    let transient=false, archiveEntry;
    try {
      const response = await fetch(`/api/recordings/${matchId}`).catch(error=>{
        transient=true;
        throw error;
      });
      if(response.status===503){
        const error=await response.json();
        transient=!!currentState?.vault && error?.viewSession===currentState.vault.viewSession;
        if(transient)archiveEntry=error.archiveEntry;
      }
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (matchId !== matchSelect.value || request !== detailId) return;
      if(data?.id!==matchId || !Array.isArray(data.groups))throw new Error();
      const switched = match?.id !== data.id;
      if(activeIndex && !data.groups.some(g=>g.index===activeIndex))
        clearDetail('현재 기록에서 볼 수 있는 라운드를 확인하고 있어요.');
      detailRetry=null;
      detailScope=scope;
      // Switch the detail and item lookup together only after a successful
      // read. A temporary 503 can keep the previous verified view intact.
      if(revision!==detailRevision){
        detailRevision=revision;
        unitKey=unitRequest=wearerContext=null;
      }
      if (switched) {
        activeIndex = null;
        stayOnRound();
        resetFilter();
        if (data.status === 'recording' && report.querySelector('.recording-evidence,.archive-navigation'))
          report.replaceChildren(element('p', '경기 기록 중입니다. 종료 후 복기를 확인하세요.', 'empty'));
      }
      match = data;
      issues=match.status==='recording' ? new Map() : MatchSummary.checks(match.groups);
      const check=filters.querySelector('[data-filter="check"]');
      check.hidden=!issues.size;
      check.setAttribute('aria-label','기록 점검 '+issues.size+'구간');
      if(!issues.size && activeFilter==='check')activeFilter='';
      const {initial,highlight} = match.status==='recording'?{}:MatchSummary.reviewStart(match.groups);
      const focus = byId('coach-focus');
      focus.hidden = !highlight;
      focus.onclick = null;
      if (highlight) {
        focus.textContent = highlight.g.stage + ' · ' + highlight.title;
        focus.title = '먼저 볼 라운드 열기 · ' + focus.textContent;
        focus.onclick = () => showRound(highlight.g);
      }
      const labeled = match.groups.filter(r => r.stage);
      const missing = match.groups.length-labeled.length;
      const progress = match.partialReview ? match.groups.length+'구간 보관' :
        '복기 생성 '+labeled.filter(r => r.review).length + '/' + labeled.length +
        (missing ? ' · 번호 미확인 '+missing+'구간' : '');
      const pending = workLabel(match.id);
      const waitingForKey = !match.recoveredEnd && match.autoPending && currentState?.provider === 'openai' && !currentState?.keyReady ? '자동 분석이 API 키를 기다리고 있습니다.' : '';
      const recovery = match.recoveredEnd ? '경기 종료 확인 · 기록 중단 전 장면만 복기할 수 있어요' : '';
      const savedRow = currentState?.matches.find(r=>r.id===match.id);
      const until = Number.isFinite(savedRow?.expires) ? new Date(savedRow.expires*1000).toLocaleString('ko-KR',
        {month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})+' 만료' : '';
      const saved = savedRow?.uploadPending ? '서버 저장 확인 전 · 앱을 열어 두세요' :
        savedRow?.previousReview ? ['서버에는 재분석 전 복기와 배치가 남아 있어요',until].filter(Boolean).join(' · ') :
        savedRow?.partialReview ? ['부분 기록 보관',until].filter(Boolean).join(' · ') :
        savedRow?.boardUnavailable && (!match.archived || reportOnly(match)) ?
          ['복기만 저장됨 · 전체 배치 없음',until].filter(Boolean).join(' · ') :
        currentState?.vault && (match.archived || savedRow?.savedReview) ?
        [savedRow?.hasBoards?'서버 저장 완료':'복기 서버 저장 완료','기물 사진 '+(match.samples?.length??savedRow?.sampleCount??0)+'장',until].filter(Boolean).join(' · ') :
        match.archived ? '보관된 복기 · 사진 제외' :
        savedRow?.hasBoards ? '배치·장비·복기 저장 완료' :
        savedRow?.savedReview ? '완료된 조언 저장됨' : '';
      const coverage=captureWindow(match);
      const showProgress=pending || recovery || match.analysisError || waitingForKey || match.autoPending || missing;
      analysisStatus.textContent = [coverage,showProgress ? [progress,pending,recovery,match.analysisError,waitingForKey]
        .filter(Boolean).join(' · ') : ''].filter(Boolean).join(' ');
      storage.hidden=match.status==='recording' || (!saved && !labeled.length);
      storage.querySelector('summary').textContent=saved ? '보관 정보' : '기록 정보';
      storage.querySelector('p').textContent=[saved,progress].filter(Boolean).join(' · ');
      if(switched)storage.open=false;
      if (match.analysisError?.includes('새 키')) byId('recorder-settings').open = true;
      analysisStatus.classList.toggle('analysis-failed', Boolean(match.analysisError && !pending));
      analyzeMatch.hidden = match.archived || match.status === 'recording' || !match.groups.some((round) => round.stage && !round.review);
      analyzeMatch.disabled = !!busy();
      const missingKey = currentState?.provider === 'openai' && !currentState.keyReady;
      recoveryPanel.hidden = analyzeMatch.hidden || match.status !== 'complete' || !!busy() ||
        currentState?.provider === 'builtin' || !(match.analysisError || missingKey || labeled.some(r=>r.error && !r.review));
      recoverBuiltin.textContent = '남은 '+labeled.filter(r=>!r.review).length+'개 구간 기본 복기';
      list.replaceChildren();
      repeatedRounds = MatchSummary.duplicateLabels(match.groups);
      for (const round of match.groups) {
        const occurrence = repeatedRounds.get(round.index);
        const name = occurrence ? round.stage + ' (' + occurrence.label + ')' : round.stage || '구간 ' + round.index;
        const chip = button(name, () => showRound(round));
        chip.dataset.index = round.index;
        chip.dataset.result = listedResult(round);
        chip.title = name + ' · ' + (round.review ? '복기 열기' : match.archived ? '미분석' : '캡처 보기');
        chip.setAttribute('aria-label', chip.title);
        chip.setAttribute('aria-pressed', String(round.index === activeIndex));
        if (round.review) {
          const excluded = occurrence?.counted===false;
          const streak = !excluded && (round.streakEstimate?.streak || round.review.endStreak);
          const verdict=chip.dataset.result;
          const label = excluded?'집계 제외':round.review.viewBlocked?'시점 보류':verdict==='unknown'?'보류':
            verdict==='other'?'복기':round.streakEstimate?verdict+' 추정':verdict;
          chip.append(element('span', [label,streak && streak!=='미확인'?streak:''].filter(Boolean).join(' · ')));
          chip.title = [name,chip.lastChild.textContent,'복기 열기'].join(' · ');
          chip.setAttribute('aria-label', chip.title);
        }
        else if (round.error) {
          chip.classList.add('round-failed');
          chip.append(element('span', ' !'));
          chip.setAttribute('aria-label', name + ' · 분석 실패, 오류 보기');
        }
        if(!round.review && !round.error) chip.append(element('span',match.archived?'미분석':'캡처'));
        chip.dataset.label=chip.getAttribute('aria-label');
        chip.dataset.detail=chip.lastChild.textContent;
        list.append(chip);
      }
      filters.hidden=!match.groups.length;
      if(match.groups.length) filterRounds(activeFilter);
      if(waitingForReview && !match.autoPending){
        stayOnRound();
        if(highlight && match.status==='complete' && !document.querySelector('dialog[open]') &&
            report.querySelector('.recording-evidence,.archive-navigation')){
          showRound(highlight.g,false);
        }
      }else if (!activeIndex && (report.querySelector('.empty') || (switched && report.querySelector('.recording-evidence,.archive-navigation'))) && match.status !== 'recording') {
        openInitial(initial);
      }
      const active = match.groups.find((round) => round.index === activeIndex);
      if (active && report.querySelector('.recording-evidence,.archive-navigation') &&
          displayVersion !== roundVersion(active)) {
        showRound(active, false);
      }
      return true;
    } catch {
      if (request !== detailId || matchId !== matchSelect.value) return;
      listVersion = '';
      const row=currentState?.matches.find(r=>r.id===matchId);
      if(transient && scope && scope===reviewScope(row)){
        const keep=scope===detailScope && match?.id===matchId && match.status==='complete' &&
          sameDetailEvidence(row,archiveEntry) &&
          !!row.archived===!!match.archived && activeIndex &&
          report.querySelector('.recording-evidence,.archive-navigation');
        const wait=detailRetry?.scope===scope && revision===detailRetry.revision
          ? Math.min(300000,Math.max(14000,detailRetry.wait*2)) : 0;
        if(!keep)clearDetail('경기 기록을 다시 확인하고 있어요.');
        detailRetry={scope,revision,wait,next:performance.now()+wait};
        analyzeMatch.hidden=true;
        analysisStatus.classList.add('analysis-failed');
        analysisStatus.textContent=(keep?'마지막으로 불러온 복기를 보고 있어요. ':'')+
          (currentState.active?'게임이 끝나면 다시 확인할게요.':'연결을 다시 확인할게요.');
        return;
      }
      clearDetail('선택한 기록을 확인하고 있어요.');
      list.replaceChildren(element('p', '기록을 읽지 못했습니다. 잠시 후 다시 확인합니다.', 'fine'));
    }
  }

  byId('enable-cloud').addEventListener('click', async () => {
    if (saving) return;
    provider.value = 'cloud';
    byId('recorder-enabled').checked = byId('recorder-auto').checked = true;
    showProvider();
    await saveSettings({includeKey: true});
  });
  byId('recorder-enabled').addEventListener('change', () => saveSettings());
  byId('share-stats').addEventListener('change', () => { settingsDirty = true; });
  byId('study-consent').addEventListener('change', () => { metaDirty = true; });
  byId('meta-save').onclick=()=>saveSettings({metaOnly:true});
  byId('recorder-auto').addEventListener('change', () => { settingsDirty = true; });
  byId('recorder-save').addEventListener('click', () => saveSettings({includeKey: true,applyStats: true}));
  byId('recorder-forget').addEventListener('click', () => saveSettings({forget: true}));
  analyzeMatch.addEventListener('click', () => queueReview(null));
  recoverBuiltin.addEventListener('click', () => queueReview(null, true));
  async function openSelectedMatch() {
    updateLatest();
    if(!await showMatch())return;
    if (match?.id !== matchSelect.value || match.status === 'recording' ||
        (activeIndex && report.querySelector('.recording-evidence,.archive-navigation'))) return;
    const {initial:round} = MatchSummary.reviewStart(match.groups);
    openInitial(round);
  }
  const dialog = byId('capture-zoom');
  const zoomImage = byId('zoom-image');
  const zoomError = byId('zoom-error');
  const previousFrame = byId('zoom-prev');
  const nextFrame = byId('zoom-next');
  const basisFrame = byId('zoom-basis');
  let gallery;
  function zoom(frames, index, label, onClose) {
    if (!frames[index] || dialog.open) return;
    gallery = {frames, label, onClose, basis:frames.findIndex(f=>f.basis && !f.warning)};
    displayFrame(index);
    dialog.showModal();
  }
  function displayFrame(index) {
    const frame = gallery?.frames[index];
    if (!frame || index===gallery.index) return;
    gallery.index = index;
    const clock = Number.isFinite(frame.seconds) ? frame.seconds+'초' : '';
    const title = [gallery.label, frame.name, clock, index===gallery.basis?'교전 근거':''].filter(Boolean).join(' · ');
    byId('zoom-caption').textContent = zoomImage.alt = title;
    byId('zoom-index').textContent = (index+1)+' / '+gallery.frames.length;
    const warning = byId('zoom-warning');
    warning.hidden = !frame.warning;
    warning.textContent = frame.warning ? frame.warning+' · 실제 상대인지 확인하세요' : '';
    previousFrame.disabled = index===0;
    nextFrame.disabled = index===gallery.frames.length-1;
    basisFrame.hidden = gallery.basis < 0 || index===gallery.basis;
    zoomError.hidden = true;
    // Never show the previous image with the new frame's perspective label.
    zoomImage.style.visibility = 'hidden';
    zoomImage.hidden = false;
    zoomImage.src = frame.url;
  }
  zoomImage.onload = () => { zoomImage.style.visibility = ''; };
  zoomImage.onerror = () => {
    if (!gallery) return;
    zoomImage.hidden = true;
    zoomError.hidden = false;
  };
  previousFrame.onclick = () => displayFrame(gallery.index-1);
  nextFrame.onclick = () => displayFrame(gallery.index+1);
  basisFrame.onclick = () => displayFrame(gallery.basis);
  document.addEventListener('keydown', e => {
    if (!dialog.open || !gallery || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const target = {ArrowLeft:gallery.index-1, ArrowRight:gallery.index+1, Home:0, End:gallery.frames.length-1}[e.key];
    if (!Number.isInteger(target)) return;
    e.preventDefault();
    e.stopPropagation();
    displayFrame(target);
  }, true);
  byId('zoom-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    const closed = gallery;
    gallery = null;
    zoomImage.removeAttribute('src');
    closed?.onClose?.(closed.index);
  });
  historyMore.addEventListener('click', () => {
    includeHistory = true;
    refresh();
  });
  latestMatch.addEventListener('click', () => {
    matchSelect.value = latestMatch.dataset.id;
    openSelectedMatch();
  });
  matchSelect.addEventListener('change', openSelectedMatch);
  refresh();
  setInterval(refresh, 7000);

  return {zoom, open: async (id) => {
    selectAppView('review');
    await refresh();
    if (currentState && currentState.total > currentState.matches.length &&
        !currentState.matches.some(row => row.id === id)) {
      includeHistory = true;
      await refresh();
    }
    if (![...matchSelect.options].some((option) => option.value === id)) return;
    matchSelect.value = id;
    await openSelectedMatch();
    panel.scrollIntoView({block: 'start'});
  }};
})();
