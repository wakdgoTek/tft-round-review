'use strict';
function deckLibrary({context, capture, restore, experiment}) {
  const $=id=>document.getElementById('deck-'+id);
  const dialog=$('dialog'), status=$('status'), message=$('message');
  const date=value=>new Date(value).toLocaleString('ko-KR',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
  let session, entries=[], active=null, preview=null;
  async function post(season,action,args={},keepalive=false) {
    const body=JSON.stringify({season,action,...args});
    const draft=action==='autosave'||action==='resume';
    const signal=draft?globalThis.AbortSignal?.timeout?.(8000):undefined;
    const res=await fetch('/api/decks',{method:'POST',body,headers:{'Content-Type':'application/json'},keepalive,signal});
    if(!res.ok){
      const detail=await res.json().catch(()=>null);
      throw Object.assign(Error(detail?.error||'덱 요청 실패'),{status:res.status});
    }
    return res.json();
  }
  const show=(el,text,fail=false)=>{el.textContent=text;el.classList.toggle('deck-error',fail);el.title=text;};
  function guard(fn) {
    return async function(...args) {
      try { await fn(...args); }
      catch(e){show(dialog.open?message:status,e.message,true);}
    };
  }
  function button(title,fn,cls='secondary'){
    const b=element('button',title,cls);
    b.type='button';b.onclick=guard(fn);
    return b;
  }
  const retryDelays=[1000,2500,6000];
  const conflict=()=>Object.assign(Error('다른 초안이 저장돼 있어요. 현재 배치를 새 이름으로 보관하세요.'),{status:409});
  function pause(s,error) {
    s.paused=true;
    show(status,s.version===undefined?'복원 보류':'저장 보류',true);
    $('warning').hidden=false;
    const copy=error.status===409;
    $('reason').textContent=copy?conflict().message:error.status && error.status<500?
      error.message:'자동 저장이 멈췄어요. 창을 닫기 전에 다시 시도하세요.';
    $('recover').textContent=copy?'새 이름으로 보관':'다시 시도';
    $('recover').onclick=guard(async()=>{
      if(session!==s)return;
      if(copy){
        active=null;
        $('name').value='';
        await showTab('shelf');
        $('name').focus();
        return;
      }
      $('warning').hidden=true;
      s.paused=false;
      s.failures=0;
      show(status,'다시 확인 중…');
      await flush(s);
    });
  }
  async function readDraft(s){
    const saved=await post(s.season,'resume');
    if(s!==session)return;
    if(!Number.isSafeInteger(saved?.version)||saved.version<0||Boolean(saved.version)!==Boolean(saved.data))
      throw Object.assign(Error('저장된 초안을 확인할 수 없어 덮어쓰기를 멈췄어요.'),{status:400});
    if(s.version===undefined){
      // Keep edits made while the initial read was offline, without replacing
      // an existing draft that the editor has never seen.
      if(s.data && saved.data)throw conflict();
      if(saved.data){
        try { restore(saved.data,false); }
        catch(e){ throw Object.assign(e,{status:400}); }
      }
      if(!s.data)show(status,saved.data?'✓ 초안 복원됨':'자동 저장 켜짐');
    } else if(saved.version!==s.version){
      // A dropped acknowledgement is safe to accept only for our exact next
      // snapshot, including both boards, the reference and partial evidence.
      if(saved.version!==s.version+1||JSON.stringify(saved.data)!==JSON.stringify(s.sent))throw conflict();
      if(s.data===s.sent)s.data=null;
    }
    s.version=saved.version;
    s.sent=null;
    if(!s.data)s.failures=0;
  }
  async function flush(s) {
    if(!s||s.busy||s.paused||(!s.data && s.version!==undefined))return;
    clearTimeout(s.timer);
    s.busy=true;
    try {
      const initial=s.version===undefined;
      if(initial||s.sent)await readDraft(s);
      if(session!==s)return;
      if(initial&&!s.data)return;
      // Keep the latest edit until its exact version is acknowledged.
      while(s.data) {
        s.sent=s.data;
        const res=await post(s.season,'autosave',{version:s.version,data:s.sent},true);
        if(res?.version!==s.version+1)throw Error('저장 결과를 확인할 수 없어요.');
        s.version=res.version;
        s.failures=0;
        if(s.data===s.sent)s.data=null;
        s.sent=null;
      }
      if(s===session)show(status,'✓ 자동 저장됨');
    } catch(e) {
      if(s!==session)return;
      const delay=retryDelays[s.failures];
      if(delay===undefined||(e.status && e.status<500))return pause(s,e);
      s.failures++;
      show(status,s.data?'저장 재시도 중':'초안 확인 중',true);
      s.timer=setTimeout(()=>flush(s),delay);
    } finally {s.busy=false;}
  }
  function changed(){
    const s=session;
    if(!s)return;
    queueMicrotask(()=>{
      if(s!==session||context().season!==s.season)return;
      s.data=capture();
      if(s.paused||s.busy||s.failures)return;
      show(status,'저장 중…');
      clearTimeout(s.timer);
      s.timer=setTimeout(()=>flush(s),220);
    });
  }
  window.addEventListener('pagehide',()=>flush(session));
  document.addEventListener('visibilitychange',()=>{if(document.hidden)flush(session);});
  async function start() {
    const {season}=context();
    if(session?.season===season)return;
    flush(session);
    const s=session={season,failures:0};
    $('warning').hidden=true;
    $('recover').onclick=null;
    $('name').value='';
    active=null;
    dialog.close();
    show(status,'불러오는 중…');
    await flush(s);
  }
  function roster(ids) {
    const line=element('div','','deck-roster');
    const ctx=context();
    for(const id of ids) {
      const title=ctx.units.get(id)?.label||'미확인';
      const cell=element('span',title.slice(0,2));cell.title=title;
      if(ctx.portraits[id]&&ctx.units.has(id))cell.append(GearAdvice.face(ctx,ctx.units.get(id)));
      line.append(cell);
    }
    return line;
  }
  const request=(action,args)=>post(context().season,action,args);
  async function save(existing) {
    const name=$('name').value.trim();
    if(!name)throw Error('덱 이름을 입력하세요.');
    const data=capture();
    DeckCode.validate(data.current,context());
    if(!data.current.boards.some(t=>t.length))throw Error('보관할 기물을 먼저 배치하세요.');
    const args=existing?{id:active.id,version:active.version}:{version:0};
    active=await request('save',{...args,name,data});
    $('search').value='';
    await refreshLibrary();
    show(message,name+' · v'+active.version+' 저장 완료');
  }
  function display(){
    const list=$('list');list.replaceChildren();
    const ctx=context(), q=$('search').value.trim().toLowerCase();
    $('version').hidden=!active;
    $('version').textContent=active?'v'+(active.version+1)+' 저장':'버전 저장';
    for(const item of entries) {
      const ids=item.roster.flat();
      if(![item.name,...ids.map(id=>ctx.units.get(id)?.label||'')].join(' ').toLowerCase().includes(q))continue;
      const row=element('article','','deck-entry');
      const info=element('div');
      info.append(element('strong',item.name),element('small',' v'+item.version+' · '+item.patch+' · '+date(item.updated)));
      info.append(roster(item.roster[0]));
      if(item.roster[1].length){
        const foe=roster(item.roster[1]);foe.prepend(element('small','VS'));info.append(foe);
      }
      const actions=element('div','','deck-actions');
      async function get(){return request('open',{id:item.id});}
      function open(record,v){
        restore(v.data,true);
        active=record;
        $('name').value=record.name;
        dialog.close();
      }
      actions.append(button('열기',async()=>{
        const ticket=++tabRequest;
        const r=await get();
        if(ticket===tabRequest && dialog.open)open(r,r.versions.at(-1));
      },'primary'),
        button('이력',async()=>{
          const r=await get(),versions=element('div','','deck-versions');
          for(const v of r.versions.reverse())versions.append(button('v'+v.version+' · '+date(v.updated),()=>open(r,v)));
          row.querySelector('.deck-versions')?.remove();
          row.append(versions);
        }),button('복제',async()=>{
          const r=await get();
          await request('save',{version:0,name:r.name.slice(0,40)+' 사본',data:r.versions.at(-1).data});
          await refreshLibrary();show(message,'사본을 보관했습니다.');
        }),button('삭제',()=>{
          actions.replaceChildren(button('전체 이력 삭제',async()=>{
            await request('delete',{id:item.id,version:item.version});
            if(active?.id===item.id)active=null;
            await refreshLibrary();show(message,'보관함에서 삭제했습니다. 편집 중인 초안은 유지됩니다.');
          }),button('취소',display));
        }));
      row.append(info,actions);list.append(row);
    }
    if(!list.children.length)list.append(element('p',q?'검색 결과가 없습니다.':'첫 덱에 이름을 붙여 보관하세요. 초안과 별도로 최근 20개 버전이 남습니다.','deck-empty'));
  }
  async function refreshLibrary(){
    const data=await request('list');
    entries=data.entries;
    display();
    if(data.broken)show(message,'읽을 수 없는 덱 '+data.broken+'개를 제외했습니다.',true);
  }
  function tab(id) {
    show(message,'');
    for(const key of ['shelf','share','study']){
      $(key).hidden=key!==id;
      $(key+'-tab').setAttribute('aria-pressed',String(key===id));
    }
    if(id==='share'){$('code').value='';$('preview').replaceChildren();$('apply').disabled=true;}
    if(id!=='study')experiment.stop();
  }
  let tabRequest=0;
  function dismiss(){
    // A newer import can replace the draft before the dialog's close event.
    tabRequest++;
    if(dialog.open)dialog.close();
  }
  async function showTab(id){
    if(!context().season)throw Error('기물 데이터를 불러오는 중입니다.');
    const ticket=++tabRequest;
    if(id==='study'){
      experiment.stop();
      $('study').textContent='현재 배치를 불러오고 있어요.';
    }
    tab(id);
    if(!dialog.open)dialog.showModal();
    if(id==='shelf')await refreshLibrary();
    if(id==='study'){
      const list=await request('list');
      if(ticket===tabRequest && dialog.open)await experiment.open(list,request,guard);
    }
  }
  dialog.onclose=()=>{if(!dialog.open){tabRequest++;experiment.stop();}};
  $('close').onclick=()=>dialog.close();
  for(const key of ['shelf','share','study']){
    $(key+'-tab').onclick=$(key+'-open').onclick=guard(()=>showTab(key));
  }
  $('save').onclick=guard(()=>save(false));
  $('version').onclick=guard(()=>save(true));
  $('search').oninput=display;
  $('new').onclick=guard(()=>{
    const data=capture();
    data.current={boards:[[],[]],modifiers:[{},{}],spells:true,traits:true};
    data.base=null;
    restore(data,true);active=null;$('name').value='';dialog.close();
  });
  async function copy(planner) {
    const data=capture(), t=$('code');
    const code=planner?DeckCode.plannerCode(data.current.boards[0],data.season):DeckCode.encode(data,context());
    t.value=code;t.select();$('apply').disabled=true;$('preview').replaceChildren();
    try{await navigator.clipboard.writeText(code);show(message,'코드를 복사했습니다.');}
    catch{show(message,'코드를 선택했습니다. Ctrl+C로 복사하세요.');}
  }
  $('copy').onclick=guard(()=>copy(false));
  $('planner').onclick=guard(()=>copy(true));
  $('code').oninput=()=>{$('apply').disabled=true;$('preview').replaceChildren();show(message,'');};
  $('read').onclick=guard(()=>{
    const code=$('code').value.trim(),ctx=context();
    $('code').oninput();
    if(code.startsWith('HN1.'))preview=DeckCode.decode(code,ctx);
    else {
      const own=DeckCode.fromPlanner(code,ctx);
      preview=capture();preview.current.boards[0]=own;preview.current.modifiers[0]={};
      show(message,'팀 플래너는 내 기물만 1성으로 배치합니다. 상대는 유지합니다.');
    }
    const v=$('preview');
    preview.current.boards.forEach((t,i)=>{
      v.append(element('small',(i?'상대':'내 덱')+' · '+t.length+'기물'),roster(t.map(u=>u.id)));
    });
    $('apply').disabled=false;
  });
  $('apply').onclick=guard(()=>{restore(preview,true);active=null;$('name').value='';dialog.close();});
  return {start,changed,dismiss};
}
