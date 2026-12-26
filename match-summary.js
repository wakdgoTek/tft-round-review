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
      if(i+1!==number && !(later && between(times[k])))continue;
      if(!frames.includes(k) || missing.includes(k) || warnings.has(k))return null;
      if(!views.length)continue;
      const rows=views.filter(v=>v?.number===i+1);
      if(rows.length!==1 || rows[0].view!=='내 실제 교전' ||
          (rows[0].visibleStage!=null && rows[0].visibleStage!=='' && rows[0].visibleStage!==g.stage))return null;
    }
    return target;
  }
  function result(g) {
    if(!g.review)return 'pending';
    if(g.stage && !combat(g))return 'other';
    const verdict=g.review.verdict==='판단 보류' ? g.streakEstimate?.verdict : g.review.verdict;
    return ['승리','패배'].includes(verdict)?verdict:'unknown';
  }
  // Report only observed problems. Sparse JPEGs, normal scouting during
  // planning and unrecorded turns do not establish a capture outage.
  function checks(groups) {
    const issues=new Map();
    const first=groups.findIndex(g=>g.stage);
    const last=groups.findLastIndex(g=>g.stage);
    groups.forEach((g,i)=>{
      const reasons=[];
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
  function count(list){
    const wins=list.filter(g=>result(g)==='승리').length;
    const losses=list.filter(g=>result(g)==='패배').length;
    return {wins,losses,unknown:list.length-wins-losses};
  }
  function analyze(groups){
    const rounds=groups.filter(combat);
    const segments=['초반','중반','후반'].map((title,i)=>{
      const list=rounds.filter(g=>{
        const stage=Number(g.stage.split('-')[0]);
        return (stage===2 ? 0 : stage<=4 ? 1 : 2)===i;
      });
      return {title,range:['2단계','3~4단계','5단계 이후'][i],list,...count(list)};
    });
    const key=[];
    function choose(g,title){
      if(g && !key.some(k=>k.g.index===g.index) && key.length<3)key.push({g,title});
    }
    for(const [after,before] of [['패배','승'],['승리','패']]){
      const pattern=new RegExp('^(\\d+)연'+before+'$');
      const amount=g=>Number(pattern.exec(g.review?.streak||'')?.[1]||0);
      const g=rounds.filter(r=>result(r)===after && amount(r)>=2).sort((a,b)=>amount(b)-amount(a))[0];
      if(g)choose(g,amount(g)+'연'+before+' 후 '+after);
    }
    choose(rounds.find(g=>g.review?.coachFocus),'AI 추천');
    choose(rounds.find(g=>result(g)==='패배'),'첫 패배 기록');
    choose([...rounds].reverse().find(g=>['승리','패배'].includes(result(g))),'마지막 승패 기록');
    return {rounds,segments,key,...count(rounds)};
  }
  function progress(matches,id){
    const at=matches.findIndex(m=>m.id===id);
    if(at<0 || !matches[at].patch)return null;
    const patch=matches[at].patch;
    const sample=matches.slice(at).filter(m=>m.patch===patch && m.status==='complete' &&
      !m.autoPending && typeof m.midgame==='string' && /^[WL-]{10}$/.test(m.midgame) &&
      m.midgame.replaceAll('-','').length>=3).slice(0,6);
    if(sample.length<2 || sample[0].id!==id)return null;
    const stages=['3-1','3-2','3-3','3-5','3-6','4-1','4-2','4-3','4-5','4-6'];
    const losses=stages.map((stage,i)=>({stage,n:sample.filter(m=>m.midgame[i]==='L').length,
      seen:sample.filter(m=>m.midgame[i]!=='-').length})).filter(r=>r.n>=2 && r.n*2>r.seen);
    losses.sort((a,b)=>b.n-a.n || a.seen-b.seen);
    const series=sample.reverse().map(m=>({wins:m.midgame.split('W').length-1,
      total:m.midgame.replaceAll('-','').length}));
    return {series,focus:losses[0]};
  }

  function growthCard(history){
    const box=element('section','','growth-card');
    box.append(element('h3','중반 교전 · 같은 패치 '+history.series.length+'판'));
    const graph=element('div','','growth-bars');
    history.series.forEach(({wins,total},i)=>{
      const col=element('div');
      const bar=element('meter');
      bar.min=0;bar.max=total;bar.value=wins;
      bar.setAttribute('aria-label',wins+'승 / '+total+'회');
      col.append(element('small',i===history.series.length-1?'선택한 판':(history.series.length-1-i)+'판 전'),
        bar,element('strong',wins+'승 / '+total+'회'));
      graph.append(col);
    });
    box.append(graph);
    const f=history.focus;
    if(f){
      box.append(element('p',f.stage+'에서 판정된 '+f.seen+'판 중 '+f.n+'판 패배 · '+
        (f.stage[0]==='3'?'이 구간 직전의 1성 전열과 남은 부품을 확인하세요. 리롤과 조립 중 하나만 바꿔 비교해 보세요.':
        '상대 화력이 몰린 쪽과 내 주력 딜러가 겹쳤는지 확인하세요. 같은 장비로 딜러 위치만 바꿔 비교해 보세요.')));
    }
    box.append(element('small','3~4단계 승패 판정이 3개 이상인 경기만 표시 · 시점 보류, 수신 공백, 중복 번호와 연승 기반 추정은 제외합니다.'));
    return box;
  }
  function make(groups,active,open,inspect,history){
    const data=analyze(groups);
    if(!data.rounds.length)return null;
    const page=element('section','','match-overview');
    const head=element('div','','match-heading');
    head.append(element('h2','경기 요약'),element('strong',data.wins+'승 '+data.losses+'패'),
      element('span','결과 미확인 '+data.unknown+'개'));
    const estimates=data.rounds.filter(g=>g.streakEstimate).length;
    if(estimates)head.append(element('small','다음 라운드로 추정한 '+estimates+'건 포함','streak-note'));
    const issues=checks(groups);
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
    for(const [stage,entries] of stages){
      const row=element('div','','map-row');
      row.append(element('strong',stage+'단계'));
      for(const g of entries){
        const b=jump(g,g.stage,'map-jump');
        b.style.gridColumn=String(pvpSlots.indexOf(Number(g.stage.split('-')[1]))+2);
        const tone=result(g);
        const label=g.review?.viewBlocked?'시점 보류':tone==='pending'?'미분석':tone==='unknown'?'보류':g.streakEstimate?tone+' 추정':tone;
        b.append(element('small',label));
        b.title=[g.stage,label,g.streakEstimate?.streak||g.review?.endStreak].filter(Boolean).join(' · ');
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
    if(history)page.append(growthCard(history));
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
  return {analyze,make,result,checks,evidenceFrame,frameWarnings,progress};
})();
if(typeof module!=='undefined')module.exports=MatchSummary;
