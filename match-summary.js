'use strict';

// Local match summary. Never infer a streak by adjoining two non-consecutive captures.
const MatchSummary = (() => {
  const pvpSlots=[1,2,3,5,6];
  function combat(g) {
    const m=/^(\d+)-(\d+)$/.exec(g.stage||'');
    return m && +m[1]>=2 && pvpSlots.includes(+m[2]);
  }
  // frameTimes are relative to one recorded group. Never merge missing
  // timestamps, round times to whole seconds or compare different groups.
  function frameWarnings(g) {
    const warnings=new Map();
    const frames=Array.isArray(g?.frames)?g.frames:[];
    const slots=Array.isArray(g?.reviewFrames)?g.reviewFrames:[];
    const views=Array.isArray(g?.review?.perspectives)?g.review.perspectives:[];
    const moment=name=>{
      const t=g.frameTimes?.[name];
      return Number.isFinite(t) && t>=0?t:name;
    };
    const own=new Set(), other=new Set(), scout=new Set();
    const compact=new Set((Array.isArray(g?.compactShopFrames)?g.compactShopFrames:[]).map(moment));
    for(const v of views){
      if(!Number.isInteger(v?.number) || v.number<1 || v.number>slots.length)continue;
      const name=slots[v.number-1];
      if(typeof name!=='string')continue;
      const key=moment(name);
      if(v.view==='내 실제 교전')own.add(key);
      if(v.view==='정찰')scout.add(key);
      if(['정찰','내 준비 화면','내 결과 화면'].includes(v.view) ||
          (typeof v.visibleStage==='string' && /^[1-9]-[1-9]$/.test(v.visibleStage) &&
            g.stage && v.visibleStage!==g.stage))other.add(key);
    }
    for(const name of frames){
      const key=moment(name);
      if(own.has(key) && other.has(key))warnings.set(name,'판정 보류');
      else if(scout.has(key))warnings.set(name,'정찰 추정');
      else if(compact.has(key))warnings.set(name,'상점 접힘');
    }
    return warnings;
  }
  // Cached comparisons can point into a different round. Check its own
  // camera flags, including other slot names for the same frame.
  function evidenceFrame(g,number,later) {
    if(!g || g.captureUnavailable || g.review?.viewBlocked)return null;
    const {frames,reviewFrames:slots,frameTimes:times={},compactShopFrames:blocked=[],
      unreadableFrames:missing=[],viewBreaks:breaks=[],captureGaps:gaps=[]}=g;
    const views=g.review?.perspectives??[];
    if(![frames,slots,blocked,missing,breaks,gaps,views].every(Array.isArray) ||
       ![frames,slots,blocked,missing].every(list=>list.every(k=>typeof k==='string')) ||
       !times || typeof times!=='object' || Array.isArray(times))return null;
    const stage=g.review?.state?.stage;
    if(/^[1-9]-[1-9]$/.test(stage) && stage!==g.stage)return null;
    if(later && number==null)number=g.review?.factors?.[0]?.captureNumber;
    if(!Number.isInteger(number) || number<1 || number>slots.length)return null;
    const base=slots[number-1], target=later||base;
    const warnings=frameWarnings(g);
    if(warnings.has(base) || warnings.has(target))return null;
    const valid=t=>Number.isFinite(t) && t>=0;
    if(!Object.values(times).every(valid) || !breaks.every(valid))return null;
    const start=times[base], end=times[target];
    if(later && (!valid(start) || !valid(end) || end-start<1 || end-start>4.65))return null;
    if(gaps.length){
      const stamps=slots.map(k=>times[k]).concat(end);
      if(!stamps.every(valid))return null;
      const lo=Math.min(...stamps),hi=Math.max(...stamps);
      if(gaps.some(c=>!valid(c?.after) || (lo<=c.after && c.after<hi)))return null;
    }
    const between=t=>valid(t) && start<=t && t<=end;
    if([base,target].some(k=>!frames.includes(k) || missing.includes(k) || blocked.includes(k)) ||
       breaks.some(between) || blocked.some(k=>between(times[k]) || (later && !valid(times[k]))))return null;
    // For a later crop require every reviewed slot along the path. Iterating
    // only the available perspectives would skip a missing assessment.
    for(const [i,k] of slots.entries()){
      // Slot order is not chronological. An undated review could fall inside
      // the span, so only an explicit combat assessment can clear it.
      const undated=later && !valid(times[k]);
      if(i+1!==number && !undated && !(later && between(times[k])))continue;
      if(!frames.includes(k) || missing.includes(k) || warnings.has(k))return null;
      if(!views.length && !undated)continue;
      const rows=views.filter(v=>v?.number===i+1);
      if(rows.length!==1 || rows[0].view!=='내 실제 교전' ||
          (rows[0].visibleStage!=null && rows[0].visibleStage!=='' && rows[0].visibleStage!==g.stage))return null;
    }
    return target;
  }
  // A valid combat board can still lack a portrait. Only describe the
  // recorded two-second guard, never assume a missing photo was scouting.
  function portraitGuard(g,number) {
    const slot=evidenceFrame(g,number);
    const start=slot && g.frameTimes?.[slot];
    if(!Number.isFinite(start))return '';
    const recent=t=>Number.isFinite(t) && t>=0 && t>=start-2 && t<=start;
    if(g.viewBreaks?.some(recent))
      return '교전 직전에 시점이 바뀌어 사진을 보관하지 않았어요. 착용자가 불확실하면 미확인으로 남겨 두세요.';
    if(g.compactShopFrames?.some(name=>recent(g.frameTimes[name])))
      return '교전 직전에 상점이 접혀 있어 기물 사진을 제외했어요. 착용자가 불확실하면 미확인으로 남겨 두세요.';
    return '';
  }
  function result(g) {
    if(!g.review)return 'pending';
    if(g.stage && !combat(g))return 'other';
    const verdict=g.review.verdict==='판단 보류' ? g.streakEstimate?.verdict : g.review.verdict;
    return ['승리','패배'].includes(verdict)?verdict:'unknown';
  }
  // Retain every source segment for navigation. A repeated round number
  // represents one scoring slot, never several separate wins or losses.
  function duplicateInfo(groups){
    const slots=new Map(), info=new Map();
    for(const g of groups){
      if(!combat(g))continue;
      if(!slots.has(g.stage))slots.set(g.stage,[]);
      slots.get(g.stage).push(g);
    }
    for(const rows of slots.values()){
      if(rows.length<2)continue;
      const verified=rows.filter(g=>['승리','패배'].includes(g.review?.verdict) && usableRecord(groups,g,true));
      rows.forEach((g,i)=>info.set(g,{number:i+1,label:(i+1)+'/'+rows.length,
        counted:verified.length===1 && verified[0]===g}));
    }
    return info;
  }
  function uniqueIndex(groups,g){
    return Number.isSafeInteger(g.index) && g.index>0 && groups.filter(row=>row.index===g.index).length===1;
  }
  function duplicateLabels(groups){
    const labels=new Map();
    for(const [g,info] of duplicateInfo(groups)){
      if(uniqueIndex(groups,g))labels.set(g.index,info);
    }
    return labels;
  }
  // Report only observed problems. Sparse JPEGs, normal scouting during
  // planning and unrecorded turns do not establish a capture outage.
  function checks(groups,duplicates=duplicateInfo(groups)) {
    const issues=new Map();
    const first=groups.findIndex(g=>g.stage);
    const last=groups.findLastIndex(g=>g.stage);
    groups.forEach((g,i)=>{
      const reasons=[];
      const repeated=duplicates.get(g);
      if(repeated && uniqueIndex(groups,g))
        reasons.push('번호 중복 '+repeated.label+' · '+(repeated.counted?'결과 반영':'집계 제외'));
      const gaps=Array.isArray(g.captureGaps) ? g.captureGaps.filter(gap=>
        Number.isFinite(gap?.after) && gap.after>=0 && Number.isFinite(gap.seconds) && gap.seconds>0) : [];
      if(gaps.length)reasons.push('수신 공백 '+(gaps.length===1?gaps[0].seconds+'초':gaps.length+'회'));
      const unreadable=new Set(Array.isArray(g.unreadableFrames)?g.unreadableFrames:[]);
      if(unreadable.size)reasons.push('읽기 실패 '+unreadable.size+'장');
      else if(g.captureUnavailable)reasons.push('캡처 확인 필요');
      else if(!g.review && (g.reviewFailed || g.error))reasons.push('분석 실패');
      if(combat(g)){
        if(g.review?.viewBlocked)reasons.push('시점 보류');
        else if(['local','cloud'].includes(g.review?.analysisProvider) && !g.review.factors?.length)
          reasons.push('교전 미확인');
      }
      if(!g.stage && (first<0 || (i>first && i<last)))reasons.push('번호 미확인');
      if(reasons.length)issues.set(g.index,reasons);
    });
    return issues;
  }
  function count(list,duplicates){
    const scored=list.filter(g=>duplicates.get(g)?.counted!==false);
    const wins=scored.filter(g=>result(g)==='승리').length;
    const losses=scored.filter(g=>result(g)==='패배').length;
    return {wins,losses,unknown:new Set(list.map(g=>g.stage)).size-wins-losses};
  }
  // A saved coach flag only ranks usable evidence. It cannot certify a
  // viewpoint, undo a failed reanalysis or resolve a reused round number.
  function usableFight(groups,g,forHighlight=false){
    return groups.filter(other=>other.stage===g.stage).length===1 && usableRecord(groups,g,forHighlight);
  }
  function usableRecord(groups,g,forHighlight){
    const r=g.review;
    if(!r || !/^[2-9]-[12356]$/.test(g.stage) || r.viewBlocked || g.captureUnavailable ||
       g.error || g.reviewFailed || g.streakEstimate ||
       (g.captureGaps!=null && (!Array.isArray(g.captureGaps) || g.captureGaps.length)))return false;
    if(g.index!=null && !uniqueIndex(groups,g))return false;
    if(/^[1-9]-[1-9]$/.test(r.state?.stage) && r.state.stage!==g.stage)return false;
    const modern=['local','cloud'].includes(r.analysisProvider);
    // Old outcome-only summaries have no frame references to validate.
    if(!modern && !r.factors?.length && !r.perspectives?.length)return true;
    if(!Array.isArray(r.factors) || !evidenceFrame(g,r.factors[0]?.captureNumber))return false;
    if(!forHighlight)return true;
    // The headline covers the whole round. A growth cell only links a
    // specific checked frame, which can be safe even in a mixed review.
    return Array.isArray(r.perspectives) && r.perspectives.length>0 &&
      r.perspectives.every(v=>v && v.view!=='정찰' && (!v.visibleStage || v.visibleStage===g.stage));
  }
  function analyze(groups){
    const rounds=groups.filter(combat);
    const duplicates=duplicateInfo(groups);
    const observed=rounds.filter(g=>['승리','패배'].includes(g.review?.verdict) && usableFight(groups,g,true));
    const segments=['초반','중반','후반'].map((title,i)=>{
      const list=rounds.filter(g=>{
        const stage=Number(g.stage.split('-')[0]);
        return (stage===2 ? 0 : stage<=4 ? 1 : 2)===i;
      });
      return {title,range:['2단계','3~4단계','5단계 이후'][i],list,...count(list,duplicates)};
    });
    const key=[];
    function choose(g,title){
      if(g && !key.some(k=>k.g.index===g.index) && key.length<3)key.push({g,title});
    }
    const streaks=new Map();
    for(const g of observed)if(g.review.streak && !streakHold(groups,g))streaks.set(g,g.review.streak);
    for(const [after,before] of [['패배','승'],['승리','패']]){
      const pattern=new RegExp('^(\\d+)연'+before+'$');
      const amount=g=>Number(pattern.exec(streaks.get(g)||'')?.[1]||0);
      const g=observed.filter(r=>result(r)===after && amount(r)>=2).sort((a,b)=>amount(b)-amount(a))[0];
      if(g)choose(g,amount(g)+'연'+before+' 후 '+after);
    }
    const focus=observed.find(g=>g.review.coachFocus===true && g.review.factors?.length);
    const drill=focus?.review.factors?.[0]?.title;
    choose(focus,['전열 조정','첫 타깃 확인','후열 분산','측면 보호'].includes(drill)?drill:'코칭 추천');
    choose(observed.find(g=>result(g)==='패배'),'첫 패배 기록');
    choose(observed.at(-1),'마지막 승패 기록');
    return {rounds,segments,key,duplicates,...count(rounds,duplicates)};
  }
  function reviewStart(groups){
    const {rounds,key}=analyze(groups);
    const direct=key.filter(k=>k.g.review.factors?.length);
    const highlight=direct.find(k=>k.g.review.coachFocus===true) || direct[0];
    // A good board with no verdict is still worth opening, but should not
    // be presented as a confirmed turning point or a win/loss recommendation.
    const initial=highlight?.g || rounds.find(g=>g.review?.factors?.length && usableFight(groups,g,true)) ||
      key[0]?.g || groups.find(g=>g.review && !g.review.viewBlocked && !g.reviewFailed && !g.error) ||
      groups.find(g=>g.review) || groups.find(g=>g.error) || groups.find(g=>g.stage) || groups[0];
    return {initial,highlight};
  }
  const middleStages=[3,4].flatMap(stage=>pvpSlots.map(n=>stage+'-'+n));
  function usableSummary(m){
    return m?.status==='complete' && !m.autoPending && typeof m.midgame==='string' &&
      /^[WL-]{10}$/.test(m.midgame) && m.midgame.replaceAll('-','').length>=3;
  }
  function currentRound(groups,stage,outcome){
    const g=groups.find(g=>g.stage===stage);
    return g && outcome!=='-' && g.review?.verdict===(outcome==='W'?'승리':'패배') &&
      usableFight(groups,g)?g:null;
  }
  // A comparison needs two real fight views. Never filter or sort the
  // source groups first: an intervening unidentified group breaks the pair.
  function turningPoints(groups){
    function duplicates(key){
      const seen=new Set(), repeated=new Set();
      for(const g of groups){
        if(seen.has(g[key]))repeated.add(g[key]);
        seen.add(g[key]);
      }
      return repeated;
    }
    const repeats=duplicates('stage'), reused=duplicates('index');
    function fight(g){
      const r=g.review;
      if(!/^[2-9]-[12356]$/.test(g.stage) || !Number.isSafeInteger(g.index) || g.index<1 ||
          repeats.has(g.stage) || reused.has(g.index) || g.error || g.reviewFailed ||
          g.streakEstimate || !['승리','패배'].includes(r?.verdict) ||
          [g.captureGaps,g.viewBreaks,g.unreadableFrames].some(v=>v!=null && (!Array.isArray(v) || v.length)))return null;
      const views=r.perspectives, slot=r.factors?.[0]?.captureNumber;
      if(!Array.isArray(views) || !views.length || views.length!==g.reviewFrames?.length ||
          views.some((v,i)=>v?.number!==i+1 || v.view==='정찰' || (v.visibleStage && v.visibleStage!==g.stage)))return null;
      const frame=evidenceFrame(g,slot);
      return frame?{g,frame}:null;
    }
    const pairs=[];
    let previous;
    for(const g of groups){
      const current=fight(g);
      if(previous && current && previous.g.index+1===g.index &&
          previous.g.stage[0]===g.stage[0] && Number(previous.g.stage[2])+1===Number(g.stage[2]) &&
          previous.g.review.verdict!==g.review.verdict){
        pairs.push([previous,current]);
      }
      previous=current;
    }
    return pairs;
  }
  function adjacentReview(groups, current){
    const previous=groups[groups.indexOf(current)-1];
    if(!previous || !Number.isSafeInteger(previous.index) || previous.index<1 || previous.index+1!==current.index ||
       !/^[2-9]-[236]$/.test(current.stage) ||
       previous.stage!==current.stage[0]+'-'+(Number(current.stage[2])-1))return;
    for(const g of [previous,current]){
      const views=g.review?.perspectives;
      if(!g.review || g.review.viewBlocked || g.review.state?.stage!==g.stage ||
          g.error || g.reviewFailed || g.captureUnavailable || g.streakEstimate ||
          [g.captureGaps,g.viewBreaks,g.unreadableFrames,g.compactShopFrames].some(v=>v!=null && (!Array.isArray(v)||v.length)) ||
          !Array.isArray(views) || !Array.isArray(g.reviewFrames) || views.length!==g.reviewFrames.length ||
          !views.some((v,i)=>v?.view==='내 실제 교전' && g.reviewFrames[i]!=='last') ||
          views.some((v,i)=>v?.number!==i+1 || v.view==='정찰' || (v.visibleStage && v.visibleStage!==g.stage)) ||
          groups.some(other=>other!==g && (other.index===g.index || other.stage===g.stage)))return;
      // A different combat view cannot validate the selected capture.
      // Older reports without a frame reference retain the checks above.
      if(['local','cloud'].includes(g.review.analysisProvider) || Object.hasOwn(g.review,'factors')){
        const factors=g.review.factors;
        const slot=Array.isArray(factors) && evidenceFrame(g,factors[0]?.captureNumber);
        if(!slot || slot==='last')return;
      }
    }
    return previous.review;
  }
  // A missing comparison must not make a contradictory streak more credible.
  // A rejected pair can veto a claim, never establish a transition or damage.
  function streakHold(groups,g){
    const r=g?.review;
    if(!r?.streak || r.streak==='미확인')return '';
    const conflict='직전 교전과 연속 기록이 달라 연승·연패를 조언에서 제외했어요.';
    const uncertain='교전 전 연속 기록이 불확실해 연승·연패를 조언에서 제외했어요.';
    if(g.streakConflict)return conflict;
    // Offline pages load the verifier after this script.
    const study=typeof module!=='undefined' && module.exports && typeof require==='function'
      ?require('./lesson-playbook.js'):typeof LessonPlaybook!=='undefined'?LessonPlaybook:null;
    if(!study || study.unreliable(r) || (r.state?.stage && r.state.stage!==g.stage) ||
        [g.captureGaps,g.viewBreaks,g.unreadableFrames,g.compactShopFrames]
          .some(v=>v!=null && (!Array.isArray(v)||v.length)) || !study.verifiedStreak(r))return uncertain;
    if(Array.isArray(g.reviewFrames) && Array.isArray(r.perspectives) && r.perspectives.some(v=>{
      const slot=Number.isInteger(v?.number) && g.reviewFrames[v.number-1];
      return slot && slot!=='last' && (v.view==='내 결과 화면' || String(v.basis).startsWith('종료 무렵 연속 기록 표시'));
    }))return uncertain;
    // Multiple names can point to one image. Only compare times inside this
    // group. Older archives have no timestamps and keep the reading checks.
    if(g.frameTimes && r.streakReadings){
      const times=Object.keys(r.streakReadings).filter(k=>k!=='last').map(k=>g.frameTimes[k]);
      const end=g.frameTimes.last;
      if(times.some(t=>Number.isFinite(t) && Number.isFinite(end) && t>=end) ||
          (times.every(Number.isFinite) && new Set(times).size<2))return uncertain;
    }
    const prior=adjacentReview(groups,g);
    if(prior)return study.verifiedStreak(r,prior)?'':conflict;
    // Late starts without a previous fight keep their independent HUD readings.
    const earlier=groups[groups.indexOf(g)-1];
    if(earlier?.review && !earlier.streakEstimate && earlier.stage===earlier.review.state?.stage &&
        study.adjacent(earlier.review,r) && !study.verifiedStreak(r,earlier.review))return uncertain;
    return '';
  }
  function previousReview(groups,current){
    const prior=adjacentReview(groups,current);
    if(!prior?.streak)return prior;
    // Do not pass a disputed opening to the next round's coaching. Keep the
    // independently observed result, health, level and gold on the same review.
    const earlier=groups[groups.indexOf(current)-1];
    return streakHold(groups,earlier)?{...prior,streak:''}:prior;
  }
  const hudFields=[['gold','골드',0,999],['level','레벨',1,10],['health','체력',0,999]];
  const absent=value=>value==null || value==='' || value==='미확인';
  function changes(pair,readings){
    function reading(value,min,max){
      if(typeof value==='string' && /^(0|[1-9]\d{0,2})$/.test(value))value=Number(value);
      return Number.isInteger(value) && min<=value && value<=max?value:null;
    }
    const valid=Array.isArray(readings) && readings.length===2 && pair.every(({g},i)=>
      readings[i]?.stage===g.stage && readings[i].index===g.index && readings[i].verdict===g.review.verdict);
    return hudFields.map(([key,label,min,max])=>{
      const flags={};
      const [before,after]=pair.map(({g},i)=>{
        const saved=g.review.state?.[key];
        if(saved==='확인 필요')flags[i?'afterHold':'beforeHold']=true;
        if(key==='health' && reading(saved,min,max)!=null &&
           (g.review.state.healthSource || ['local','cloud'].includes(g.review.analysisProvider))){
          flags[i?'afterEstimate':'beforeEstimate']=true;
        }
        if(!valid || !absent(saved))return reading(saved,min,max);
        const n=reading(readings[i].values?.[key],min,max);
        if(n!=null)flags[i?'afterEstimate':'beforeEstimate']=true;
        return n;
      });
      const delta=before==null || after==null?null:after-before;
      return {label,before,after,delta,...flags};
    });
  }
  function progress(matches,id,groups){
    // History is newest first. Never reach forward from a selected older game.
    const at=matches.findIndex(m=>m.id===id);
    const selected=matches[at];
    if(!usableSummary(selected) || !selected.patch)return null;
    const prior=[], ids=new Set([id]);
    const start=Date.parse(selected.started);
    for(let i=at+1;i<matches.length;i++){
      const m=matches[i];
      if(!usableSummary(m) || m.patch!==selected.patch || m.id==null || ids.has(m.id))continue;
      if(Number.isFinite(start) && !(Date.parse(m.started)<start))continue;
      prior.push(m.midgame);
      ids.add(m.id);
      if(prior.length===5)break;
    }
    if(!prior.length)return null;
    const rounds=middleStages.map((stage,i)=>{
      const losses=prior.filter(line=>line[i]==='L').length;
      const wins=prior.filter(line=>line[i]==='W').length;
      const seen=losses+wins;
      const value=selected.midgame[i];
      const now=groups && !currentRound(groups,stage,value)?'-':value;
      let trend='';
      if(now!=='-' && losses>=2 && losses>wins)trend=now==='L'?'반복 패배':'이번엔 승리';
      else if(now==='L' && wins>=2 && wins>losses)trend='이번엔 패배';
      return {stage,seen,losses,now,trend};
    });
    const focus=rounds.filter(r=>r.trend==='반복 패배')
      .sort((a,b)=>b.losses-a.losses || a.seen-b.seen)[0];
    const current=rounds.map(r=>r.now).join('');
    const series=[...prior.reverse(),current].map(line=>({wins:line.split('W').length-1,
      total:line.replaceAll('-','').length}));
    return {series,rounds,focus};
  }

  function growthCard(history,groups,jump){
    const box=element('section','','growth-card');
    const head=element('div','','growth-heading');
    head.append(element('h3','중반 교전 비교'),element('small','같은 패치 · 이전 기록 '+(history.series.length-1)+'판과 비교'));
    box.append(head);
    const f=history.focus;
    if(f){
      box.append(element('p',f.stage+' 반복 패배 · '+(f.stage[0]==='3'?
        '전열이 1성이었는지, 조합할 부품이 남았는지 확인하세요. 전열 보강과 아이템 완성 중 하나만 바꿔 비교해 보세요.':
        '상대 화력이 몰린 쪽과 내 주력 딜러가 겹쳤는지 확인하세요. 같은 장비로 딜러 위치만 바꿔 비교해 보세요.')));
    }
    function roundCell(r){
      const g=currentRound(groups,r.stage,r.now);
      const cell=g?jump(g,'','growth-cell'):element('div','','growth-cell');
      const label=r.now==='W'?'승리':r.now==='L'?'패배':'미확인';
      const wins=r.seen-r.losses;
      const old=r.seen?'이전 '+r.seen+'판 중 '+(wins>r.losses?wins+'승':r.losses+'패'):'이전 기록 없음';
      const note=r.seen<2?'비교 기록 부족':'';
      const title=element('span','','growth-stage');
      title.append(element('strong',r.stage));
      if(g)title.append(element('small','복기 ›'));
      const now=element('strong',r.trend||'이번 '+label,'growth-result');
      if(r.trend)cell.classList.add('growth-trend');
      const mark=element('span',r.now==='W'?'✓':r.now==='L'?'×':'–');
      mark.setAttribute('aria-hidden','true');
      now.prepend(mark);
      cell.append(title,element('small',old,'growth-old'),now);
      if(note)cell.append(element('span',note,'growth-thin'));
      if(g)cell.setAttribute('aria-label',[r.stage+' 복기 열기',old,r.trend||'이번 '+label,note].filter(Boolean).join(' · '));
      return cell;
    }
    for(const stage of ['3','4']){
      const rows=history.rounds.filter(r=>r.stage[0]===stage);
      if(rows.every(r=>!r.seen && r.now==='-')){
        box.append(element('small',stage+'단계 미확인 · 비교 기록 부족','growth-empty'));
        continue;
      }
      const grid=element('div','','growth-rounds');
      grid.append(...rows.map(roundCell));
      box.append(grid);
    }
    const totals=element('details','','growth-totals');
    totals.append(element('summary','경기별 승수와 비교 기준'));
    const graph=element('div','','growth-bars');
    history.series.forEach(({wins,total},i)=>{
      const col=element('div');
      const bar=element('meter');
      bar.min=0;bar.max=total||1;bar.value=wins;
      bar.setAttribute('aria-label',wins+'승 / '+total+'회');
      col.append(element('small',i===history.series.length-1?'선택한 판':'이전 기록 '+(i+1)),
        bar,element('strong',total?wins+'승 / '+total+'회':'미확인'));
      graph.append(col);
    });
    totals.append(graph,element('small','오래된 기록부터 표시해요. 중반 승패가 3회 이상 확인된 이전 경기 중 최대 5판에서 같은 라운드만 비교해요. 미확인은 제외하고, 이전 승리나 패배가 2회 이상이면서 과반일 때만 반복이나 변화를 표시해요.'));
    box.append(totals);
    return box;
  }
  function turnCard(groups,active,jump,preview,readTurn){
    const pairs=turningPoints(groups);
    if(!pairs.length)return element('small','승패 전환 비교 · 비교할 수 있는 연속 교전이 없어요. 같은 단계에서 승패가 바뀌고 두 교전의 화면이 확인돼야 해요.','turn-empty');
    const card=element('details','','turn-card');
    card.append(element('summary','승패 전환 비교 · '+pairs.length+'쌍'));
    const select=element('select');
    select.setAttribute('aria-label','비교할 두 교전 선택');
    const label=({g})=>g.stage+' '+g.review.verdict;
    pairs.forEach(pair=>select.append(element('option',pair.map(label).join(' → '))));
    select.selectedIndex=Math.max(0,pairs.findIndex(pair=>pair.some(({g})=>g.index===active)));
    if(pairs.length>1)card.append(select);
    const body=element('div','','turn-body');
    card.append(body);
    let request;
    function reset(){
      request?.abort();
      request=null;
      body.replaceChildren();
    }
    function draw(){
      reset();
      const pair=pairs[select.selectedIndex];
      const rounds=element('div','','turn-rounds');
      for(const side of pair){
        const b=jump(side.g,'','turn-open');
        b.setAttribute('aria-label',label(side)+' 복기 열기');
        b.append(element('strong',label(side)+' ›'));
        const src=preview?.(side.g,side.frame);
        if(src){
          const img=element('img');
          img.alt=side.g.stage+' 교전 미리보기';
          img.onerror=()=>img.replaceWith(element('small','미리보기 없음'));
          img.src=src;
          b.append(img);
        }
        rounds.append(b);
      }
      const status=element('small','','turn-status');
      status.setAttribute('role','status');
      const values=element('div','','turn-values');
      body.append(rounds,status,values);
      showReadings(values,changes(pair));
      body.append(element('p','두 교전에서 달라 보이는 점을 하나 골라 보세요. 라운드를 눌러 전열과 주력 기물의 위치를 비교할 수 있어요.'));
      if(!readTurn || !pair.some(({g})=>hudFields.some(([k])=>absent(g.review.state?.[k]))))return;
      const controller=request=new AbortController();
      status.append(element('progress'),' 이 PC에서 누락된 수치를 읽고 있어요.');
      const current=()=>controller===request && card.open && card.isConnected;
      readTurn(pair[0].g,controller.signal).then(data=>{
        if(!current())return;
        const metrics=changes(pair,data);
        if(!metrics.some(m=>m.beforeEstimate || m.afterEstimate)){
          status.textContent='재판독 불가 · 두 시점에서 일치한 추가 수치가 없어요.';
          return;
        }
        showReadings(values,metrics);
        status.textContent='추정은 교전 중 두 장 이상에서 일치한 값이에요. 이 비교에만 표시해요.';
      }).catch(()=>{
        if(current())status.textContent='재판독 불가 · 기존 기록만 표시해요.';
      });
    }
    // Keep the normal summary image-free. Only fetch the two small local
    // previews when this comparison is opened, never the entire gallery.
    card.ontoggle=()=>card.open?draw():reset();
    select.onchange=draw;
    return card;
  }
  function showReadings(box,metrics){
    box.replaceChildren();
    const missing=[];
    function cell(value,estimated,held){
      if(held)return element('span','확인 필요','turn-held');
      return element('span',estimated?value+' (추정)':String(value??'기록 없음'),estimated?'turn-estimate':'');
    }
    for(const {label,before,after,delta,beforeEstimate,afterEstimate,beforeHold,afterHold} of metrics){
      if(before==null && after==null && !beforeHold && !afterHold){
        missing.push(label);
        continue;
      }
      const row=element('div','','turn-reading');
      const difference=delta==null?'비교 불가':delta===0?'같음':delta>0?'+'+delta:String(delta);
      row.append(element('strong',label),cell(before,beforeEstimate,beforeHold),
        element('span','→'),cell(after,afterEstimate,afterHold),cell(difference,delta!=null && (beforeEstimate || afterEstimate)));
      box.append(row);
    }
    const notes=[];
    if(metrics.some(m=>m.beforeHold||m.afterHold))notes.push('확인 필요 · 교전 중 수치가 달라 비교에서 뺐어요.');
    if(missing.length)notes.push(missing.join('·')+' 기록 없음');
    if(missing.length<metrics.length)notes.push('화면에서 읽은 값은 실제와 다를 수 있어요.');
    box.append(element('small',notes.join(' · ')));
  }
  // Count only unambiguous links at opening markers. A skill, later portrait,
  // match-end roster or an edited board cannot locate a champion here.
  function opponentRecord(groups,rows,hasPhoto=()=>false){
    const core=typeof module==='undefined'?HexNoteCore:require('./hexnote-core.js');
    const tally={rounds:0,held:0,missing:0,sparse:0,bars:0,named:0,racks:0,linked:0,jump:null};
    // Count before filtering failed views. A repeated key can otherwise
    // send the wearer navigator to a different frame in the same match.
    const indices=new Map(), stages=new Map();
    for(const g of groups){
      indices.set(g.index,(indices.get(g.index)||0)+1);
      const views=g.review?.perspectives;
      if(!Object.hasOwn(rows||{},g.index) && Array.isArray(views) && views.length &&
         views.every(v=>v?.view==='판별 불가' && !v.visibleStage))continue;
      stages.set(g.stage,(stages.get(g.stage)||0)+1);
    }
    let priority=-1;
    const wearers=[];
    const coordinate=x=>Number.isFinite(x) && x>=0 && x<=1;
    const validId=id=>typeof id==='string' && id.length>0 && id.trim()===id;
    // Older summaries use bare IDs. They can count as a visible icon but
    // cannot identify the editable item slots for a wearer check.
    const iconId=id=>validId(id) || (Number.isSafeInteger(id) && id>0);
    const frames=['frames','reviewFrames','frameTimes','compactShopFrames','unreadableFrames','captureGaps','viewBreaks'];
    for(const g of groups){
      if(!/^[34]-[12356]$/.test(g.stage))continue;
      if(indices.get(g.index)>1 || stages.get(g.stage)>1){
        tally.conflicts=(tally.conflicts||0)+1;
        continue;
      }
      if(g.review?.viewBlocked){tally.held++;continue;}
      const row=rows?.[g.index], gear=row?.gear;
      if(!Number.isSafeInteger(g.index) || g.index<1 ||
          !g.review || typeof g.review!=='object' || Array.isArray(g.review) || g.error || !gear ||
          row.stage!==g.stage || (row.index!=null && row.index!==g.index)){
        tally.missing++;continue;
      }
      // Legacy summaries may contain no camera metadata at all. Never apply
      // that exception to a partial or malformed frame record.
      const views=g.review.perspectives, stage=g.review.state?.stage;
      if(g.captureUnavailable || g.reviewFailed || (/^[1-9]-[1-9]$/.test(stage) && stage!==g.stage) ||
          (Object.hasOwn(g.review,'perspectives') && !Array.isArray(views)) ||
          ((views?.length || frames.some(k=>Object.hasOwn(g,k))) && !evidenceFrame(g,gear.capture))){
        tally.held++;continue;
      }
      const enemy=p=>p?.team===1 && core.openingPoint(p,gear) && coordinate(p.x) && coordinate(p.y);
      const list=a=>Array.isArray(a)?a.filter(enemy):[];
      const bars=row.bars?.[1],points=list(gear.points);
      const racks=[];
      for(const h of list(gear.holders)){
        if(!Array.isArray(h.items) || !h.items.length)continue;
        const items=h.items.filter(m=>iconId(m) || (iconId(m?.id) && core.openingPoint(m,gear)));
        const intact=items.length===h.items.length;
        // Never promote glove rolls to independent items when the glove
        // belongs to a later frame. A partial strip cannot key an edit.
        if(!items.length || (!intact && h.items.some(m=>core.isGlove(m) && !core.openingPoint(m,gear))))continue;
        racks.push({x:h.x,y:h.y,unitId:h.unitId,items,intact});
      }
      const near=(a,b)=>Math.abs(a.x-b.x)*gear.aspect<.006 && Math.abs(a.y-b.y)<.006;
      if(!Number.isInteger(bars) || bars<1 || bars>16 || bars!==points.length || racks.length>16 ||
          !Number.isFinite(gear.aspect) || gear.aspect<1.25 || gear.aspect>3.75 ||
          points.some(p=>points.filter(q=>near(p,q)).length!==1)){
        tally.sparse++;continue;
      }
      const marks=[...list(row.bodyMatches),...list(row.positionMatches)];
      tally.rounds++;
      tally.bars+=bars;
      tally.racks+=racks.length;
      for(const p of points){
        const onPoint=v=>near(v,p)&&points.filter(q=>near(v,q)).length===1;
        const at=racks.filter(onPoint);
        const ids=new Set([...marks.filter(onPoint).map(m=>m.id),...at.map(h=>h.unitId)]
          .filter(validId));
        const named=ids.size===1 && at.length<=1;
        if(named)tally.named++;
        if(named && validId(at[0]?.unitId)){tally.linked++;continue;}
        if(named && !at.length)continue;
        // Prefer the most informative fixed rack. Keep the original IDs below
        // so opening an edit still targets the exact same observation.
        const fixed=at.length===1?core.captureItems(at[0].items).filter(m=>m && !m.fromResult && !m.recovered):[];
        const score=(hasPhoto(g,p,gear.points)?4:0)+Math.min(3,fixed.length)
          -(p.bannerOverlap===true ? .5 : 0);
        // Navigate by the original observation, never by a rounded hex or a predicted name.
        const rack=at[0];
        if(at.length===1 && rack.intact && !ids.size && !rack.unitId && rack.items.length<=3 &&
           rack.items.every(m=>validId(m?.id)) && Number.isInteger(gear.capture) && gear.capture>0){
          wearers.push({index:g.index,stage:g.stage,capture:gear.capture,x:rack.x,y:rack.y,
            ids:rack.items.map(m=>m.id),score});
        }
        if(score>priority){priority=score;tally.jump=g;}
      }
    }
    if(wearers.length)tally.wearers=wearers.sort((a,b)=>b.score-a.score);
    return tally;
  }

  function showOpponentRecord(page,tally,open,check){
    const {rounds,held,missing,sparse,bars,named,racks,linked,jump}=tally;
    const conflicts=tally.conflicts||0;
    if(!page || !(rounds+held+missing+sparse+conflicts) || page.querySelector('.mid-opponent'))return;
    const card=element('details','','mid-opponent');
    let update;
    card.append(element('summary','중반 상대 기록 · '+(rounds?rounds+'개 교전':'확인 자료 부족')));
    if(rounds){
      const line=element('div');
      line.append(element('strong','이름 연결 '+named+'/'+bars),
        element('strong',racks?'착용자 연결 '+linked+'/'+racks:'착용 장비 미확인'));
      if(check && tally.wearers?.length){
        const b=element('button','착용자 확인 '+tally.wearers.length+'곳 ›','secondary');
        b.type='button';
        b.title='보관한 사진이 있는 장비부터 한 곳씩 확인해요. 직접 수정한 곳도 포함해요.';
        const original=tally.wearers;
        let order=original;
        update=done=>{
          const pending=original.filter(t=>!done.has(t));
          order=pending.concat(original.filter(t=>done.has(t)));
          b.textContent=pending.length===original.length?'착용자 확인 '+original.length+'곳 ›':
            pending.length?'남은 착용자 '+pending.length+'곳 ›':'검토한 착용자 '+original.length+'곳 ›';
          b.title='이름을 지정하거나 미확인으로 표시한 곳은 뒤에서 다시 볼 수 있어요. 자동 연결 수는 그대로예요.';
        };
        b.onclick=()=>check(0,order);
        line.append(b);
      }else if(jump){
        const b=element('button',jump.stage+' 배치 확인 ›','secondary');
        b.type='button';
        b.onclick=()=>open(jump);
        line.append(b);
      }
      card.append(line,element('small','3~4단계 교전 시작 화면에서 자동으로 연결한 수예요. 실제 정답률과 다를 수 있어요.'));
    }
    const skipped=[conflicts&&'번호 중복 '+conflicts+'구간',held&&'시점 보류 '+held,
      missing&&'배치 기록 없음 '+missing,sparse&&'위치 자료 부족 '+sparse].filter(Boolean);
    if(skipped.length)card.append(element('small','제외한 교전 · '+skipped.join(' · ')));
    page.querySelector('.round-map')?.before(card);
    return update;
  }

  function make(groups,active,open,inspect,history,preview,readTurn,flowCard,captureWindow){
    const data=analyze(groups);
    if(!data.rounds.length)return null;
    const page=element('section','','match-overview');
    const head=element('div','','match-heading');
    head.append(element('h2','경기 요약'),element('strong',data.wins+'승 '+data.losses+'패'),
      element('span','결과 미확인 '+data.unknown+'개'));
    if(captureWindow)head.append(element('small','기록된 구간만 집계','streak-note'));
    const estimates=data.rounds.filter(g=>g.streakEstimate && !data.duplicates.has(g)).length;
    if(estimates)head.append(element('small','다음 라운드로 추정한 '+estimates+'건 포함','streak-note'));
    if(data.duplicates.size)head.append(element('small','번호 중복 · 확인된 승패가 하나일 때만 집계해요.','streak-note'));
    const issues=checks(groups,data.duplicates);
    if(issues.size && inspect){
      const check=element('button','기록 점검 '+issues.size,'check-recording');
      check.type='button';
      check.title='확인할 구간만 모아 원본 캡처와 오류를 봅니다';
      check.onclick=inspect;
      head.append(check);
    }
    page.append(head);
    const strips=element('div','','stage-strips');
    for (const s of data.segments){
      const card=element('section','','stage-card');
      const title=element('div','','stage-card-head');
      title.append(element('strong',s.title),element('small',s.range));
      const bar=element('div','','stage-bar');
      for(const [n,tone] of [[s.wins,'win'],[s.losses,'loss'],[s.unknown,'missing']]){
        const span=element('span','',tone);
        span.style.flex=String(n);
        bar.append(span);
      }
      const stats=element('div','','stage-total');
      if(s.list.length)stats.append(element('span',s.wins+'승','won'),element('span',s.losses+'패','lost'),
        element('small','미확인 '+s.unknown));
      else stats.append(element('small','기록 없음'));
      card.append(title,bar,stats);
      strips.append(card);
    }
    page.append(strips);
    if(flowCard)page.append(flowCard);
    const timeline=element('section','','round-map');
    const legend=element('div','','map-legend');
    legend.append(element('h3','라운드 흐름'),element('small','칸을 누르면 해당 교전이 열립니다'));
    timeline.append(legend);
    const stages=new Map();
    for(const g of data.rounds){
      const stage=g.stage.split('-')[0];
      if(!stages.has(stage))stages.set(stage,[]);
      stages.get(stage).push(g);
    }
    function jump(g,text,css){
      const b=element('button',text,css);
      b.type='button';
      b.dataset.result=result(g);
      b.dataset.index=g.index;
      b.setAttribute('aria-current',String(active===g.index));
      b.onclick=()=>open(g);
      return b;
    }
    // Sort display copies only. Navigation and consecutive-round checks
    // must continue to use the original capture order.
    for(const [stage,entries] of [...stages].sort(([a],[b])=>Number(a)-Number(b))){
      const row=element('div','','map-row');
      row.append(element('strong',stage+'단계'));
      for(const g of entries.sort((a,b)=>Number(a.stage.split('-')[1])-Number(b.stage.split('-')[1]))){
        const repeated=data.duplicates.get(g);
        const b=jump(g,repeated?g.stage+' ('+repeated.label+')':g.stage,'map-jump');
        b.style.gridColumn=String(pvpSlots.indexOf(Number(g.stage.split('-')[1]))+2);
        b.style.gridRow=String(repeated?.number??1);
        const excluded=repeated?.counted===false;
        if(excluded)b.dataset.result='unknown';
        const tone=b.dataset.result;
        const label=excluded?'집계 제외':g.review?.viewBlocked?'시점 보류':tone==='pending'?'미분석':tone==='unknown'?'보류':g.streakEstimate?tone+' 추정':tone;
        b.append(element('small',label));
        b.title=[g.stage,!excluded && label,!excluded && (g.streakEstimate?.streak||g.review?.endStreak)].filter(Boolean).join(' · ');
        if(issues.has(g.index)){
          b.classList.add('has-issue');
          b.title+=' · '+issues.get(g.index).join(' · ');
          b.setAttribute('aria-label',b.title);
        }
        row.append(b);
      }
      timeline.append(row);
    }
    page.append(timeline);
    page.append(turnCard(groups,active,jump,preview,readTurn));
    if(history)page.append(growthCard(history,groups,jump));
    if(data.key.length){
      const section=element('section','','key-rounds');
      section.append(element('h3','다시 볼 교전'));
      const links=element('div','','moment-list');
      for(const {g,title} of data.key){
        const b=jump(g,'','moment');
        b.append(element('strong',g.stage),element('span',title+(g.streakEstimate?' 추정':'')),element('span','›'));
        links.append(b);
      }
      section.append(links);
      page.append(section);
    }
    page.append(element('small','저장된 플레이어 간 교전만 집계합니다. 보류·미분석은 승패에서 제외하며 연속 기록은 화면에서 추정합니다.','overview-note'));
    return page;
  }
  return {analyze,make,result,checks,duplicateLabels,reviewStart,evidenceFrame,frameWarnings,progress,turningPoints,changes,previousReview,streakHold,
    opponentRecord,showOpponentRecord,portraitGuard};
})();
if(typeof module!=='undefined')module.exports=MatchSummary;
