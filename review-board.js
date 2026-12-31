'use strict';

const ReviewBoard = (() => {
  const core=typeof module==='undefined'?HexNoteCore:require('./hexnote-core.js');
  const sides = ['own', 'opponent'];
  const titles = ['내 덱', '상대 덱'];
  // Health bar centres in the standard camera, as fractions of image height.
  // Columns run screen-left to right on BOTH sides. Reject movement past the
  // midline, distant samples and ambiguous lanes instead of clamping an edge.
  const lanes = [
    [[.313,.113,-.5],[.379,.117,0],[.448,.120,-.5],[.518,.124,0]],
    [[.239,.107,0],[.189,.104,-.5],[.137,.101,0],[.081,.098,-.5]]
  ];
  function project(point, aspect) {
    const {team,x,y} = point;
    if (![0,1].includes(team) || ![x,y,aspect].every(Number.isFinite) || aspect<1.25 || aspect>3.75) return null;
    const candidates=[];
    for (const [i,[center,pitch,shift]] of lanes[team].entries()) {
      const dy=y-center;
      const reach=team ? (dy>0 ? (i===0 ? .048 : .037) : .024) : (i===3 ? .04 : .028);
      if (Math.abs(dy)>reach) continue;
      const raw = (x-.5)*aspect/pitch + 4-shift;
      const column = Math.round(raw);
      if (column>=1 && column<=7 && Math.abs(column-raw)<.36)
        candidates.push({row:i+1,column});
    }
    return candidates.length===1 ? candidates[0] : null;
  }

  // The camera can map two separate bars to the same cell. Establish this
  // from the opening evidence before a name edit hides a matching mana hint
  // or an empty loadout makes two occupants appear identical.
  function overlappingRacks(row,observed,units) {
    const {aspect,points,holders}=observed;
    const overlaps=new Set();
    if(!Array.isArray(holders) || !holders.length || !Array.isArray(points))return overlaps;
    const opening=p=>p?.team===1 && core.openingPoint(p,observed);
    const markers=new Map();
    for(const p of points){
      if(!opening(p))continue;
      const pos=project(p,aspect);
      if(!pos)continue;
      const key=pos.row*10+pos.column;
      if(!markers.has(key))markers.set(key,[]);
      markers.get(key).push(p);
    }
    for(const [key,bars] of markers){
      if(bars.length<2)continue;
      const at=(p,m)=>opening(m) && m.x===p.x && m.y===p.y;
      const rack=p=>holders.some(h=>at(p,h) && h.items?.length);
      const identified=p=>[row?.bodyMatches,row?.positionMatches].some(list=>
        list?.some(m=>at(p,m) && units.has(m.id)));
      // A second bare detection alone is insufficient. Require separate
      // observations at both points and at least one real rack.
      if(bars.some(a=>rack(a) && bars.some(b=>
          (Math.abs(a.x-b.x)*aspect>=.006 || Math.abs(a.y-b.y)>=.006) &&
          (rack(b) || identified(b)))))overlaps.add(key);
    }
    return overlaps;
  }

  // Never substitute the match-end roster for a round or attach a skill-only
  // identification to the nearest open square. Keep those candidates separate.
  function infer({row,holders,observed,units}) {
    return sides.map((side,team)=>{
      const overlapping=team===1 ? overlappingRacks(row,observed,units) : new Set();
      const found = new Map(), conflicts = new Set(overlapping);
      const unplaced = [];
      const entries = row?.teams?.[team] || [];
      function add(point,id,items,detail,entry,holder) {
        // Preserve explicitly labelled later views as unplaced. An unlabelled
        // observation from another capture cannot borrow this board's cells.
        if(!holder && !point.frame && !core.openingPoint(point,observed))return;
        // Rounding two observations to the same hex is not evidence that
        // they share a wearer. Keep the original rack available for review.
        const unanchored=point.frame || (holder && !core.openingRack(holder,observed));
        const pos = unanchored ? null : project(point,observed.aspect);
        if(point.frame)detail='추가 장면 · '+detail;
        if(unanchored)detail+=' · 시작 위치 미확인';
        const unit = units.get(id);
        const stars = id && entries.filter(e=>e.id===id).length===1 ? entries.find(e=>e.id===id).stars : 0;
        const piece = {...pos,unitId:unit?.id||'',name:unit?.label||'미확인 기물',stars:stars||0,
          items,detail,entry,estimate:true,later:point.frame,point:{x:point.x,y:point.y}};
        // The reserve can include a rack from another capture at the same
        // coordinates. Retain the exclusion when projecting to a UI piece.
        if(!point.frame && !core.openingPoint(point,observed))piece.opening=false;
        if(team===1 && !unit && !point.frame && !unanchored && (observed.points||[]).some(p=>
          p.team===1 && p.bannerOverlap===true && core.openingPoint(p,observed) && p.x===point.x && p.y===point.y)){
          piece.detail='전투 시작 배너와 겹친 위치예요. 체력 막대는 보이지만 기물 이름은 확인하지 못했어요.';
        }
        if(holder?.manualName)piece.manualName=true;
        if(holder?.manualStars)piece.stars=holder.stars;
        if(unit && !piece.stars && !unanchored && !point.bannerOverlap && core.openingPoint(point,observed)){
          const matching=(observed.points||[]).filter(p=>core.openingPoint(p,observed) && p.team===team&&
            Math.abs(p.x-point.x)<.001&&Math.abs(p.y-point.y)<.001);
          // Naming a rack is not a rank correction. The simulator also uses
          // this hint, so require a single visible bar in the same opening.
          if(matching.length===1 && !matching[0].bannerOverlap){
            const rank=matching[0].badge;
            const hint=rank||holder?.badge;
            if([2,3].includes(hint) && (!holder?.badge || hint===holder.badge))piece.badgeStars=hint;
          }
        }
        if(holder?.manualGear)piece.gearConfirmed=true;
        if(holder?.slotUnverified)piece.slotUnverified=true;
        if(Number.isInteger(holder?.resultItemIndex))piece.resultItemIndex=holder.resultItemIndex;
        if(holder?.recoveredItemIndices?.length && !holder.manualGear)
          piece.recoveredItemIndices=[...holder.recoveredItemIndices];
        if(!pos){
          // An explicit empty loadout still belongs to its original rack.
          // Keep its control available for undo without assigning a hex.
          if(unit || items.length || (holder?.manualGear && !point.frame && Number.isInteger(entry)))
            unplaced.push(piece);
          return;
        }
        const k=pos.row*10+pos.column, old=found.get(k);
        if (old && (old.unitId!==piece.unitId || (old.items.length && items.length))) conflicts.add(k);
        if (conflicts.has(k)) {
          if (old) unplaced.push({...old,row:null,column:null});
          if(overlapping.has(k))piece.overlappingBars=true;
          unplaced.push({...piece,row:null,column:null});
          found.delete(k);
        } else if (!old || items.length) found.set(k,piece);
      }
      for (const h of holders) {
        // Removing the last incorrect item must not clear an independently
        // corrected name at this marker.
        if (h.team!==team || (!h.items.length && !h.manualName && !h.manualGear && !h.manualStars && !h.slotUnverified)) continue;
        add(h,h.unit?.id,h.items.map(i=>i.id),h.reason||'장비 아이콘',h.index,h);
      }
      for (const m of row?.bodyMatches||[]) {
        if (m.team!==team || m.equipped || !units.has(m.id)) continue;
        add(m,m.id,[],m.source || (m.frame?'배너 이후 외형 추정':'기물 외형 추정'));
      }
      for (const m of row?.positionMatches||[]) {
        if (m.team!==team || !units.has(m.id) || holders.some(h=>h.team===team && core.openingPoint(h,observed) && h.unit?.id===m.id)) continue;
        add(m,m.id,[],m.source+' · 시작 마나 '+m.openingMana+'%');
      }
      for (const p of observed.points||[]) {
        if (!core.openingPoint(p,observed) || p.team!==team) continue;
        const pos=project(p,observed.aspect);
        if (!pos) continue;
        const key=pos.row*10+pos.column;
        if (!found.has(key) && !conflicts.has(key)) add(p,'',[],'체력 막대');
      }
      const placed=[...found.values()];
      const linked=[...placed,...unplaced].map(p=>p.unitId);
      for(const u of entries) {
        const i=linked.indexOf(u.id);
        if(i>=0){linked.splice(i,1);continue;}
        if(!units.has(u.id)) continue;
        unplaced.push({unitId:u.id,name:units.get(u.id).label,stars:u.stars||0,items:[],detail:u.source});
      }
      return {units:placed,unplaced,coverage:placed.length?'일부 확인':'미확인',source:'교전 중 위치 추정'};
    });
  }

  // The second icon pass can recover the bar one normalized pixel away
  // from the saved rack. Reconcile the indexed portrait only, never the
  // correction anchor, projected hex, rank or evidence for a name.
  function recoveredMarker(u,p,gear) {
    if(!u?.estimate || !Number.isInteger(u.entry) || p.team!==1 || !core.openingPoint(p,gear) ||
        !Array.isArray(gear?.holders) || !Array.isArray(gear.points) ||
        !Number.isFinite(gear.aspect) || gear.aspect<1.25 || gear.aspect>3.75)return false;
    const {x,y}=u.point, w=Math.round(804*gear.aspect);
    if(![x,y].every(Number.isFinite) || Math.abs(Math.round(x*w)-Math.round(p.x*w))>1 ||
        Math.abs(Math.round(y*804)-Math.round(p.y*804))>1)return false;
    const nearby=(a,b)=>a?.team===1 && core.openingPoint(a,gear) &&
      Math.abs(a.x-b.x)*gear.aspect<.006 && Math.abs(a.y-b.y)<.006;
    const holders=gear.holders.filter(h=>nearby(h,p));
    const h=holders[0];
    if(holders.length!==1 || h.x!==x || h.y!==y || !Array.isArray(h.items) ||
        h.items.length<2 || h.items.length>3 || h.manualGear || h.manualName ||
        !h.items.every(m=>m?.id && core.openingPoint(m,gear) && !m.fromResult && !m.recovered &&
          Number.isFinite(m.similarity) && m.similarity>=.76 && m.similarity<=1))return false;
    const markers=gear.points.filter(q=>nearby(q,h));
    if(markers.length!==1 || markers[0]!==p)return false;
    const pos=project(p,gear.aspect), anchor=project(h,gear.aspect);
    return pos?.row===anchor?.row && pos?.column===anchor?.column;
  }

  // A vault crop belongs to a single starting marker, never to a name.
  // Older archives used the first central point on each side in array order.
  function savedPortrait(crops,team,u,points,capture,gear) {
    if(![0,1].includes(team)||!u?.point||!core.openingPoint(u,{capture})||
       !Array.isArray(points)||!Array.isArray(crops))return null;
    const rows=crops.filter(row=>Array.isArray(row)&&row[1]===team);
    if(!rows.length||rows.length>(team===1?3:2)||!Number.isSafeInteger(rows[0][0])||rows[0][0]<1)return null;
    const eligible=p=>p?.team===team && Number.isFinite(p.x) && Number.isFinite(p.y)
      && p.x>.30 && p.x<.70 && p.y>.07 && p.y<.57;
    // A legacy photo has no ordinal. Never advance it to the next eligible
    // point when the original marker is invalid, missing or ambiguous.
    if(rows.length>1 && (rows.some(r=>r[0]!==rows[0][0] || r.length!==4 ||
        !Number.isSafeInteger(r[3]) || r[3]<0 || r[3]>=points.length)
        || new Set(rows.map(r=>r[3])).size!==rows.length))return null;
    for(const row of rows){
      const point=row.length===3 ? points.find(eligible) :
        row.length===4 && Number.isInteger(row[3]) && row[3]>=0 ? points[row[3]] : null;
      if(!eligible(point)||!core.openingPoint(point,{capture})||
          points.filter(p=>p?.team===team && p.x===point.x && p.y===point.y).length!==1)continue;
      if((point.x!==u.point.x || point.y!==u.point.y) &&
          !(row.length===4 && Number.isSafeInteger(capture) && capture>0 &&
            gear?.capture===capture && gear.points===points && recoveredMarker(u,point,gear)))continue;
      const jpeg=row[2];
      if(typeof jpeg==='string'&&/^\/9j\/[A-Za-z0-9+/]{1,12000}={0,2}$/.test(jpeg))
        return 'data:image/jpeg;base64,'+jpeg;
    }
    return null;
  }

  // A bare marker edited by the player is represented as a body match.
  // Use its label only for display, never as a new coaching confidence flag.
  function selectedName(u) {
    return u.manualName || (u.estimate && !u.later && u.entry==null && u.detail==='직접 선택');
  }
  function evidenceFor(u) {
    if(!u?.estimate || !u.unitId || selectedName(u))return null;
    // The edit description contains "장비" but the corrected loadout is not
    // a second observation of the wearer's identity.
    const source=u.gearConfirmed?'수정한 장비로 기물 이름까지 확인할 수는 없어요.':
      typeof u.detail==='string'?u.detail.trim():'';
    const clues=[];
    if(!u.gearConfirmed)for(const [pattern,label] of [
      [/윤곽|외형/,'외형'],[/색상/,'색상'],[/교전 간|다른 교전|재대결/,'다른 교전'],
      [/마나/,'마나'],[/스킬/,'스킬'],[/장비/,'장비'],[/위치/,'위치']
    ])if(pattern.test(source))clues.push(label);
    return {clues,source:source||'세부 인식 근거가 기록되지 않았어요.',
      caution:u.later?'뒤에 찍힌 화면에서 찾았어요. 이동했을 수 있어 시작 배치와 모의전에서 제외했어요.':
        '교전 중 관찰한 위치예요. 전투 시작 배치와 다를 수 있어요.'};
  }

  // Only unlocated roster evidence can be linked to a marker. Never
  // transfer a conflicting position, a loadout, or a name already in use.
  function linksFor(side,editor,team) {
    const names=new Set(side.units.map(u=>u.unitId));
    const sources=side.unplaced.filter(u=>u.unitId && !u.point && !u.items.length &&
      !names.has(u.unitId) && side.unplaced.filter(v=>v.unitId===u.unitId).length===1);
    const targets=sources.length ? side.units.filter(u=>!u.unitId && editor(team,u)) : [];
    return {sources,targets};
  }

  // Navigation is read-only. Keep explicit "unknown" corrections out of the queue.
  function pendingChecks(teams,editor) {
    const pending=[];
    teams.forEach((side,team)=>{
      for(const u of side.units){
        if(u.unitId)continue;
        const edit=editor(team,u);
        if(edit && !edit.value)pending.push({team,u});
      }
    });
    return pending.sort((a,b)=>(b.u.items?.length||0)-(a.u.items?.length||0) ||
      b.team-a.team || a.u.row-b.u.row || a.u.column-b.u.column);
  }

  function button(text,action,css='secondary') {
    const b=element('button',text,css);
    b.type='button';
    b.addEventListener('click',action);
    return b;
  }
  // All views follow the detected bar, never a projected hex centre.
  // The item detector searches between +4 and +30 at a height of 804.
  const lenses=[['주변',224,68],['기물',132,24],['장비',94,26]];
  function region(point,width,height,lens) {
    const [,span,above]=lenses[lens], scale=height/804;
    const size=Math.min(width,height,span*scale);
    const left=Math.max(0,Math.min(width-size,point.x*width-size/2));
    const top=Math.max(0,Math.min(height-size,point.y*height-above*scale));
    return [left,top,size,size];
  }

  function fullOpening(teams,views){
    const number=teams[0].captureNumber;
    if(!Number.isInteger(number) || number<1 || !Array.isArray(views))return false;
    const frames=views.filter(v=>v?.number===number);
    if(frames.length!==1 || frames[0].view!=='내 실제 교전' || frames[0].beforeMovement!==true)return false;
    return teams.every(side=>{
      if(side.captureNumber!==number || side.coverage!=='확인 가능' || side.unplaced?.length)return false;
      const cells=new Set();
      for(const u of side.units){
        const key=u.row*10+u.column;
        if(u.estimate || u.later || u.frame || u.opening===false || !Number.isInteger(u.row) || u.row<1 || u.row>4 ||
           !Number.isInteger(u.column) || u.column<1 || u.column>7 || cells.has(key))return false;
        cells.add(key);
      }
      return cells.size>0;
    });
  }

  // Use board coordinates only. Columns are screen-relative on both sides
  // and alternate rows have a half-hex offset. A one-hex gap must survive
  // dropping any one frontliner, otherwise one outlier could dictate the move.
  function frontDrill(teams){
    const fronts=teams.map(side=>side.units.filter(u=>u.row<=2));
    if(fronts.some(group=>group.length<2))return '';
    const centers=fronts.map((group,t)=>{
      const xs=group.map(u=>u.column+lanes[t][u.row-1][2]);
      const sum=xs.reduce((a,b)=>a+b,0);
      return [sum/xs.length,...xs.map(x=>(sum-x)/(xs.length-1))];
    });
    const [ours,theirs]=centers;
    const step=Math.sign(theirs[0]-ours[0]);
    if(!step || ours.some(x=>(theirs[0]-x)*step<1) || theirs.some(x=>(x-ours[0])*step<1))return '';
    const canMove=u=>{
      const col=u.column+step;
      return u.unitId && u.name && col>=1 && col<=7 && !teams[0].units.some(p=>p.row===u.row && p.column===col);
    };
    const pick=fronts[0].filter(canMove).sort((a,b)=>a.row-b.row || step*(b.column-a.column))[0];
    if(!pick)return '';
    const where=pick.row+'열 '+pick.column+'칸';
    return '시작 배치에서 상대 전열 중심이 더 '+(step>0?'오른쪽':'왼쪽')+'에 있어요. 덱 연구실에서 '+
      where+'의 '+pick.name+'만 '+(pick.column+step)+'칸으로 옮겨 원래 배치와 비교하세요. 후열이 첫 스킬을 쓰기 전에 공격받는지 살펴보세요.';
  }

  function fixedCount(piece){
    return core.fixedLoadout(piece).items?.length||0;
  }
  function rackLabel(piece){
    if(piece.items.some(core.isGlove))return fixedCount(piece)?'도적의 장갑':'도적의 장갑 추정';
    if(fixedCount(piece)<piece.items.length)return '장비 '+piece.items.length+'개 · 추정 포함';
    return '장비 '+piece.items.length+'개';
  }
  function nextWearer(teams){
    let next;
    for(const [team,side] of teams.entries())for(const piece of side.units){
      if(piece.unitId || piece.manualName || !piece.items?.length)continue;
      if(!next || fixedCount(piece)>fixedCount(next.piece))next={team,piece};
    }
    return next;
  }
  function practice(teams,views,todo=nextWearer(teams)){
    const own=teams[0].units, enemy=teams[1].units;
    if(!own.length || !enemy.length)return '';
    const unresolved=todo?.piece;
    if(unresolved){
      const team=own.includes(unresolved)?'내 덱':'상대';
      return team+' '+unresolved.row+'열 '+unresolved.column+'칸 · '+rackLabel(unresolved)+
        ' · 착용자가 미확인입니다. 이 칸의 이름과 장비를 먼저 확인한 뒤 배분을 비교하세요.';
    }
    // Leave a deliberately unknown rack unresolved, without prompting for
    // it again or treating the opening as fully verified.
    if([own,enemy].some(side=>side.some(u=>!u.unitId && u.items?.length) ||
        side.filter(u=>u.unitId).length<Math.max(2,.7*side.length)))return '';
    const verified=fullOpening(teams,views);
    const backline=side=>side.map(core.fixedLoadout).filter(u=>u.unitId && u.row>=3 && !u.later &&
      !u.frame && u.opening!==false && u.items?.length>=2);
    const threats=backline(enemy),focus=backline(own);
    if(!threats.length || focus.length!==1)return verified?frontDrill(teams):'';
    const carry=focus[0];
    const lane=threats.filter(u=>Math.abs(u.column-carry.column)<=1);
    if(!lane.length)return verified?frontDrill(teams):'';
    if(!verified)return '시작 위치가 불확실해요. '+carry.name+'의 장비를 고정하고 첫 스킬을 쓰기 전에 공격받았는지 확인하세요.';
    const choices=[1,2,3,4,5,6,7].filter(col=>!own.some(u=>u.row===carry.row && u.column===col)
      && threats.every(u=>Math.abs(u.column-col)>1));
    if(!choices.length)return '';
    const col=choices.sort((a,b)=>Math.abs(a-carry.column)-Math.abs(b-carry.column))[0];
    return '후열 장비 기물 '+carry.name+'과 상대 '+lane[0].name+'의 가로 위치가 가깝습니다. 덱 연구실에서 장비를 고정하고 '+
      carry.name+'만 '+carry.row+'열 '+carry.column+'칸에서 '+col+'칸으로 옮겨 첫 스킬 전 생존 여부를 비교하세요.';
  }
  function wearerAt(target,packet,side) {
    if(!target || !packet?.row || packet.row.index!==target.index || packet.row.stage!==target.stage ||
       packet.observed.capture!==target.capture || !Array.isArray(target.ids))return null;
    const hits=packet.holders.filter(h=>h.team===1 && !h.frame && h.x===target.x && h.y===target.y);
    if(hits.length!==1)return null;
    const h=hits[0], raw=packet.observed.holders[h.anchorIndex];
    if(!raw || !Number.isInteger(h.index) || raw.frame || raw.team!==1 || raw.x!==h.x || raw.y!==h.y ||
       !core.openingRack(raw,packet.observed) || raw.items.length!==target.ids.length ||
       raw.items.some((m,i)=>m.id!==target.ids[i]))return null;
    const pieces=[...side.units,...side.unplaced].filter(u=>!u.later && u.entry===h.index &&
      u.point?.x===h.x && u.point?.y===h.y);
    return pieces.length===1 ? pieces[0] : null;
  }

  // Read-only clues for the person checking a rack. Never put an unidentified
  // bar's estimates on the piece: the lab and simulator read its rank fields.
  function rankLabel(u,context,review) {
    if(u.stars)return u.stars+'성';
    const unknown='성급 미확인';
    if(u.unitId)return [2,3].includes(u.badgeStars)?'표식 '+u.badgeStars+'성 추정':unknown;
    const gear=context?.observed,h=context?.holders?.[u.entry];
    if(!u.estimate || u.later || u.frame || !u.point || !u.items?.length || !h || h.frame || h.later ||
        h.unit || h.manualName || h.manualStars || h.manualGear || !Number.isInteger(h.anchorIndex) ||
        !gear || !Number.isFinite(gear.aspect) || gear.aspect<1.25 || gear.aspect>3.75 ||
        !Number.isInteger(gear.capture) || gear.capture<1 || ![0,1].includes(h.team) ||
        !Array.isArray(gear.holders) || !Array.isArray(gear.points) ||
        review?.viewBlocked || !Array.isArray(review?.perspectives))return unknown;
    const views=review.perspectives.filter(p=>p?.number===gear.capture);
    if(views.length!==1 || views[0].view!=='내 실제 교전' ||
       (views[0].visibleStage && views[0].visibleStage!==context.row?.stage))return unknown;
    const raw=gear.holders?.[h.anchorIndex];
    const same=p=>p && !p.frame && !p.later && p.team===h.team &&
      Math.abs(p.x-h.x)*gear.aspect<.006 && Math.abs(p.y-h.y)<.006;
    if(!same(raw) || raw.unitId || raw.x!==u.point.x || raw.y!==u.point.y ||
       raw.x!==h.x || raw.y!==h.y || gear.holders.filter(same).length!==1 ||
       !Array.isArray(raw.items) || raw.items.length!==u.items.length ||
       raw.items.some((m,i)=>!m || m.fromResult || m.id!==u.items[i]))return unknown;
    const points=gear.points.filter(same);
    if(points.length!==1 || points[0].x!==h.x || points[0].y!==h.y ||
        [raw,points[0],...raw.items].some(m=>m.frame || m.later || m.bannerOverlap || m.opening===false ||
          m.manualName || m.manualGear || m.manualStars || (m.capture!=null && m.capture!==gear.capture)))return unknown;
    const rank=points[0].badge;
    const label=[2,3].includes(rank) && (raw.badge==null || raw.badge===rank)?'표식 '+rank+'성 추정':unknown;
    const mana=raw.openingMana;
    if(h.team!==1 || !Number.isInteger(mana) || mana<0 || mana>100)return label;
    return label+' · '+(mana?'시작 마나 약 '+mana+'%':'시작 마나 바가 비어 보여요');
  }

  function mount(root,review,{entry,example,source,heading,info,nav,sections}) {
    let context, selected, inferred=false, waiting=false, dragging;
    const links=[];
    const original=sides.map(side=>review.boards[side]);
    let teams=original.map(b=>({...b,units:b.coverage==='미확인'?[]:b.units,unplaced:[]}));
    const compact=['cloud','local'].includes(review.analysisProvider);
    const shell=element('div','','arena-layout');
    const arena=element('section','','panel arena');
    const grid=element('div','','arena-grid');
    const aside=element('div','','arena-insights');
    const detail=element('section','','arena-inspect arena-detail');
    const tabs=element('nav','','review-tabs');
    tabs.setAttribute('aria-label','복기 항목');
    const more=element('details','','review-more');
    const summary=element('summary','더보기');
    const options=element('div','','review-options');
    more.append(summary,options);
    more.onkeydown=e=>{
      if(e.key==='Escape'){more.open=false;summary.focus();}
    };
    more.onfocusout=e=>{if(!more.contains(e.relatedTarget))more.open=false;};
    const toolbar=element('div','','arena-tools');
    const legend=element('div','','arena-legend');
    const tray=element('div','','arena-reserve');
    const reserveButtons=new Map();
    const check=source?.wearerCheck;
    const checkBar=element('div','','wearer-nav');
    if(check){
      const {position,total,go}=check;
      const prev=button('‹',()=>go(position-1));
      const next=button('다음 ›',()=>go(position+1));
      prev.disabled=position===0;
      next.disabled=position+1===total;
      prev.setAttribute('aria-label','이전 착용자');
      next.setAttribute('aria-label','다음 착용자');
      checkBar.append(prev,element('strong','중반 상대 장비 '+(position+1)+' / '+total),next);
      if(total===1){prev.hidden=true;next.hidden=true;}
      aside.prepend(checkBar);
    }
    const title=element('h2',compact?'교전 배치':'전투 시작 배치');
    const state=element('small');
    const label=element('div','','arena-title');
    label.append(title,state);
    const compare=button('원본 대조',()=>activate(source.evidence),'secondary arena-compare');
    compare.hidden=true;
    if(source?.evidence)label.append(compare);
    if(source?.unitNotice)label.append(source.unitNotice);
    const gearPanel=element('section','','panel gear-review');
    const pages=[];
    function activate(which) {
      endDrag();
      if(which!==source?.overview)source?.overview?.querySelector('.turn-card[open]')?.removeAttribute('open');
      if(which===source?.evidence)source.onEvidence?.();
      for(const [page,b] of pages) {
        page.hidden=page!==which;
        b.setAttribute('aria-pressed',String(page===which));
      }
      const selected=options.querySelector('[aria-pressed="true"]');
      summary.textContent=selected?.textContent||'더보기';
      more.classList.toggle('active',!!selected);
      more.open=false;
    }
    function tab(name,page,secondary=false) {
      const b=button(name,()=>{
        activate(page);
        if(secondary)summary.focus({preventScroll:true});
      });
      (secondary?options:tabs).append(b);
      pages.push([page,b]);
      page.hidden=true;
    }
    const gearEnabled=compact && !review.viewBlocked && Boolean(review.gear || source?.recognize);
    tab('배치',shell);
    if(source?.overview) tab('경기 요약',source.overview);
    if(gearEnabled) tab('기물·장비',gearPanel);
    const coaching=element('section','','panel lesson-coaching');
    const lessonBrief=button('',()=>activate(coaching));
    lessonBrief.hidden=true;
    lessonBrief.className='secondary lesson-brief';
    lessonBrief.title='덱·운영 코칭에서 근거 확인';
    if(!review.viewBlocked) {
      tab('덱·운영 코칭',coaching);
      info.append(lessonBrief);
    }
    if(!review.viewBlocked) for(const [name,page] of sections) tab(name,page,true);
    if(source?.evidence) tab('원본 캡처',source.evidence,true);
    if(options.childElementCount)tabs.append(more);
    const top=element('div','','review-top');
    if(nav) top.append(nav);
    top.append(heading);
    const drill=element('section','','arena-drill');
    aside.append(info,drill,detail);
    arena.append(label,grid,legend,toolbar);
    shell.append(arena,aside);
    root.replaceChildren(top,tabs,...pages.map(([p])=>p));
    activate(source?.openCoaching && !review.viewBlocked ? coaching :
      source?.openEvidence && source.evidence ? source.evidence : shell);
    const toLab=button('덱 연구실로',()=>Lab.importReview(copy()));
    const experiment=button('이 교전 실험하기',()=>ExperimentView.review(copy(),entry,example,source),'primary');
    const actions=element('div','','arena-buttons');
    actions.append(experiment,toLab);
    toolbar.append(actions);
    function copy(){
      // The saved review remains immutable when the lab or experiment edits a draft.
      const rev=inferred ? context.roster.dataRevision : review.catalogRevision;
      const boards=Object.fromEntries(sides.map((s,i)=>[s,{...teams[i],units:teams[i].units.map(core.combatLoadout)}]));
      return {...review,catalogRevision:rev,boards};
    }
    function describe(u) {
      const itemNames=(u.items||[]).map(id=>context?.items.get(id)?.name||id);
      return [u.name,rankLabel(u,context,review),...(itemNames.length?itemNames:u.itemNames||[]),u.detail].filter(Boolean).join(' · ');
    }
    function rackIcons(target,u,style){
      if(!u.items?.length)return;
      const rack=element('span','',style);
      for(const id of u.items.slice(0,3)){
        const item=context?.items.get(id);
        const badge=element('span',(item?.name||'?')[0],'gear-icon');
        badge.title=item?.name||'장비 미확인';
        if(item?.icon){
          const img=element('img','','gear-image');
          img.alt='';
          img.onerror=()=>img.remove();
          img.src=item.icon;
          badge.append(img);
        }
        rack.append(badge);
      }
      target.append(rack);
    }
    function face(unit) {
      if (!unit || !context?.gear.portraits?.[unit.id]) return null;
      const icon=GearAdvice.face(context.gear,unit);
      icon.classList.remove('advice-art');
      icon.classList.add('board-portrait');
      return icon;
    }
    const localFrame=url=>/^\/api\/recordings\/[a-z0-9]+\/\d+\/[a-z-]+\.jpg$/.test(url);
    // A second image can establish an inventory without establishing a
    // wearer or an opening hex. Keep this caption out of every board model.
    function laterGear(body,{row,items,observed}){
      const n=observed.capture;
      if(!Array.isArray(row.followupGear) || !Number.isInteger(n) || n<1 ||
         !Number.isInteger(row.index) || row.index<1 || row.gear?.capture!==n ||
         !/^[2-9]-[12356]$/.test(row.stage) || review.viewBlocked || source?.lessonHold ||
         source?.status!=='complete' || !Array.isArray(review.perspectives) ||
         (review.state?.stage && review.state.stage!==row.stage))return;
      const views=review.perspectives.filter(v=>v?.number===n);
      if(views.length!==1 || views[0].view!=='내 실제 교전' ||
         (views[0].visibleStage && views[0].visibleStage!==row.stage))return;
      const key=ids=>JSON.stringify([...ids].sort());
      const seen=new Set((Array.isArray(row.followup)?row.followup:[])
        .filter(m=>Array.isArray(m?.items)).map(m=>key(m.items)));
      let displayed=0;
      for(const entry of row.followupGear){
        const ids=entry?.items,slot=entry?.frame;
        if(!Array.isArray(ids) || ids.length<2 || ids.length>3 ||
           !['opening','opening-alt','opening-late','both-bars'].includes(slot) ||
           Object.keys(entry).some(k=>k!=='frame' && k!=='items') ||
           ids.some(id=>typeof id!=='string' || !items.get(id)?.name || id.startsWith('DA_Component_') ||
             Gear19.isGlove(id)) || !GearAdvice.validEquipment(ids,items) || seen.has(key(ids)))continue;
        if(source.archived===true){
          if(!source.archivedFollowup?.(row,slot))continue;
        }else{
          const url=source.image?.(n,null,slot);
          if(typeof url!=='string' || !localFrame(url) || !url.endsWith('/'+row.index+'/'+slot+'.jpg') ||
             source.key!==url.split('/')[3]+'.'+row.index)continue;
        }
        seen.add(key(ids));
        const line=element('small','배너 이후 · 상대 장비 추정 · ','round-later later-gear');
        ids.forEach((id,i)=>{
          const item=items.get(id);
          if(i)line.append(' · ');
          if(typeof item.icon==='string' && item.icon.startsWith('/item-art/')){
            const img=element('img');
            img.width=img.height=16;img.alt='';img.loading='lazy';
            img.onerror=()=>img.remove();
            img.src=item.icon;
            line.append(img);
          }
          line.append(item.name);
        });
        line.append(' · 착용자 미확인');
        body.append(line);
        if(++displayed===2)break;
      }
    }
    function crop(u,team) {
      if(!u.point || !inferred || u.opening===false) return null;
      if(source?.archived){
        const url=source.savedPortrait?.(team,u,context.row?.gear?.points,context.row?.gear);
        if(!url)return null;
        const image=element('img','','board-portrait sprite-crop saved-portrait');
        image.alt=image.title='보관한 기물 사진 · 주변 기물이 함께 보일 수 있어요';
        image.onerror=()=>image.remove();
        image.src=url;
        return image;
      }
      if(!source?.image)return null;
      const {aspect,capture}=context.observed;
      const url=source.image(capture,null,u.later || undefined);
      if(!localFrame(url)) return null;
      const box=element('span','','board-portrait sprite-crop');
      const w=804*aspect, size=64;
      box.style.backgroundImage='url("'+url+'")';
      box.style.backgroundSize=(100*w/size)+'% '+(80400/size)+'%';
      box.style.backgroundPosition=(100*(u.point.x*w-32)/(w-size))+'% '+(100*(u.point.y*804+20)/(804-size))+'%';
      box.title='체력 막대 아래 원본 일부 · 주변 기물이 섞일 수 있어요';
      return box;
    }
    function unplacedPhoto(side,team) {
      // Some real opening bars fall between hexes. Show the saved image
      // separately without inventing an extra piece or snapping to a cell.
      if(!inferred || !source?.archived || !source.savedPortrait)return null;
      const points=context.row?.gear?.points||[];
      const seen=[...side.units,...side.unplaced];
      const missing=points.filter(p=>p.team===team && source.savedPortrait(team,{point:p},points) &&
        !seen.some(u=>u.point && !u.later && u.opening!==false &&
          ((u.point.x===p.x && u.point.y===p.y) || (recoveredMarker(u,p,context.row.gear) &&
            source.savedPortrait(team,u,points,context.row.gear)))));
      if(!missing.length)return null;
      const band=element('div','','reserve-row crop-only');
      band.append(element('small',titles[team]+' · 위치를 확인하지 못한 사진'));
      for(const point of missing)band.append(crop({point},team));
      return band;
    }
    function tileAt(team,u) {
      return grid.querySelector('.'+(team?'enemy':'ally')+' button[data-row="'+u.row+'"][data-column="'+u.column+'"]');
    }
    function jumpTo(team,piece) {
      let tile;
      if(piece.row)tile=tileAt(team,piece);
      else if(!piece.later && Number.isInteger(piece.entry) && piece.point){
        // The editor redraws the board and replaces the reserve buttons.
        // A name or item may have changed; neither identifies this marker.
        const hits=teams[team].unplaced.filter(u=>!u.later && u.entry===piece.entry &&
          u.point?.x===piece.point.x && u.point?.y===piece.point.y);
        if(hits.length===1)tile=reserveButtons.get(hits[0]);
      }
      if(tile) {
        tile.focus({preventScroll:true});
        tile.click();
      }
    }
    function inspectTarget(team,piece){
      jumpTo(team,piece);
      detail.scrollIntoView({block:'nearest'});
    }
    function coachTargets(plan){
      const links=element('div','','coach-targets');
      for(const index of plan.focus.slice(0,3)){
        const h=context.holders[index];
        if(!h?.unit)continue;
        const piece=teams[h.team].units.find(p=>p.entry===index && p.unitId===h.unit.id);
        if(!piece)continue;
        const action=button('',()=>inspectTarget(h.team,piece),'coach-target');
        action.dataset.side=h.team;
        action.title=titles[h.team]+' · '+describe(piece);
        const portrait=face(h.unit);
        if(portrait)action.append(portrait);
        action.append(element('span',(h.team?'상대 ':'내 ')+h.unit.name));
        for(const item of core.fixedLoadout(h).items.slice(0,3)){
          if(!item.icon)continue;
          const icon=element('img','','coach-item');
          icon.alt=item.name;
          icon.src=item.icon;
          icon.onerror=()=>icon.remove();
          action.append(icon);
        }
        links.append(action);
      }
      return links;
    }
    function applyName(team,u,edit,id,undo=false) {
      const saved=edit.apply(id);
      jumpTo(team,u);
      const note=element('p',saved?(id==='?'?(source?.editStore?'이 창에서만 미확인으로 남겼어요':'이 기기에서 미확인으로 남겼어요'):
        id?(source?.editStore?'이 창에서만 이름 수정됨':'이 기기에 저장됨'):
        '자동 인식으로 복원됨'):'현재 화면에만 적용됨','edit-feedback');
      note.setAttribute('role','status');
      if(!undo && id!==edit.value)note.append(button('되돌리기',()=>applyName(team,u,edit,edit.value,true)));
      detail.prepend(note);
    }
    function applyLoad(team,u,edit,next,undo=false) {
      const saved=edit.setLoad(next);
      if(saved===undefined)return;
      jumpTo(team,u);
      const note=element('p',saved ? (next?(source?.editStore?'이 창에서만 장비·성급 수정됨':'장비·성급 저장됨'):
        '장비·성급 수정 취소됨') : '현재 화면에만 적용됨','edit-feedback');
      note.setAttribute('role','status');
      if(!undo)note.append(button('되돌리기',()=>applyLoad(team,u,edit,edit.load,true)));
      detail.prepend(note);
    }

    function evidenceViews(u,holder) {
      if(!inferred || !u.point || !source?.image)return [];
      const views=[];
      const add=(point,label,mana)=>{
        if(![point.x,point.y].every(v=>Number.isFinite(v) && v>=0 && v<=1))return;
        const url=source.image(point.frame?context.observed.capture:point.capture,point.index,point.frame);
        if(!localFrame(url) || views.some(v=>v.url===url))return;
        views.push({point,label,url,mana});
      };
      add({...u.point,capture:context.observed.capture,frame:u.later},u.later?'배너 후':'현재 교전',
          holder?.openingMana??holder?.comparison?.currentMana);
      if(views.length)for(const ref of GearAdvice.comparisonRefs(holder)){
        if(ref.frame || Number.isInteger(ref.index))add(ref,ref.frame?'배너 후':ref.stage,ref.openingMana);
      }
      return views;
    }

    function inspectOriginal(views,u,team,edit) {
      const modal=element('dialog','','rack-dialog original-dialog');
      modal.setAttribute('aria-label','기물 원본 확대');
      modal.style.setProperty('--panes',views.length);
      const heading=element('header');
      const title=element('div');
      title.append(element('strong',u.name),element('small',titles[team]+(u.row?' · '+u.row+'열 '+u.column+'칸':' · 위치 미확인')));
      const portrait=face(context.units.get(u.unitId));
      if(portrait)heading.append(portrait);
      const controls=element('div','','rack-filters');
      controls.setAttribute('role','group');
      controls.setAttribute('aria-label','확대 범위');
      const close=()=>modal.close();
      heading.append(title,controls,button('닫기',close));
      const strip=element('div','','original-strip');
      let lens=1;
      // Manual picks never change the reference round. Don't offer an
      // unavailable peer as evidence, even if its URL was valid at first.
      const picks=element('div','','original-picks');
      const choices=[];
      if(edit && !edit.value && !u.unitId){
        const placed=new Set(teams[team].units.map(piece=>piece.unitId));
        for(const hint of edit.suggestions.slice(0,3)){
          const unit=context.units.get(hint.id);
          const peer=hint.peer==null?0:views.findIndex(v=>v.point.index===hint.peer);
          if(!unit || placed.has(hint.id) || peer<0)continue;
          const pick=button('',()=>{
            close();
            applyName(team,u,edit,hint.id);
          },'original-pick');
          const portrait=face(unit);
          if(portrait)pick.append(portrait);
          const label=element('span');
          label.append(element('strong',unit.label),element('small',hint.basis));
          pick.append(label);
          pick.title=unit.label+' · '+hint.basis+' 후보를 현재 칸에만 적용';
          pick.setAttribute('aria-label',pick.title);
          pick.disabled=true;
          picks.append(pick);
          choices.push({pick,peer});
        }
      }
      // Load only on demand. Switching lenses redraws the same local images.
      const panes=views.map(({point,label,url,mana},i)=>{
        const card=element('figure');
        const caption=element('figcaption',label);
        if(!i)for(const id of (u.items||[]).slice(0,3)){
          const item=context.items.get(id);
          if(!item?.icon)continue;
          const icon=element('img');
          icon.alt=icon.title=item.name;
          icon.onerror=()=>icon.remove();
          icon.src=item.icon;
          caption.append(icon);
        }
        const badges=[];
        if(Number.isFinite(mana))badges.push('마나 '+mana+'%');
        if(point.sharedItems)badges.push('장비 '+point.sharedItems+'개 일치');
        caption.append(element('small',badges.join(' · ')));
        const frame=element('div','','original-frame');
        const marker=element('i');
        marker.hidden=true;
        marker.setAttribute('aria-hidden','true');
        const canvas=element('canvas');
        canvas.width=canvas.height=432;
        canvas.setAttribute('role','img');
        canvas.setAttribute('aria-label',label+' 기물과 장비');
        const status=element('span','원본 불러오는 중');
        status.setAttribute('role','status');
        const image=new Image();
        const draw=()=>{
          if(!image.naturalWidth || !modal.open || !modal.isConnected)return;
          const box=region(point,image.naturalWidth,image.naturalHeight,lens);
          const ctx=canvas.getContext('2d');
          ctx.drawImage(image,...box,0,0,canvas.width,canvas.height);
          marker.style.left=100*(point.x*image.naturalWidth-box[0])/box[2]+'%';
          marker.style.top=100*(point.y*image.naturalHeight-box[1])/box[3]+'%';
          marker.hidden=false;
          canvas.dataset.ready='true';
          status.hidden=true;
          for(const {pick,peer} of choices){
            pick.disabled=!(panes[0].canvas.dataset.ready && panes[peer].canvas.dataset.ready);
          }
        };
        image.onload=draw;
        image.onerror=()=>{status.textContent='원본을 읽지 못했어요';};
        frame.append(canvas,marker,status);
        card.append(frame,caption);
        strip.append(card);
        return {draw,image,url,canvas};
      });
      function zoom(i){
        lens=i;
        for(const [j,b] of [...controls.children].entries())b.setAttribute('aria-pressed',String(j===lens));
        for(const pane of panes)pane.draw();
      }
      lenses.forEach(([label],i)=>controls.append(button(label,()=>zoom(i))));
      const footer=element('footer');
      const across=views.slice(1).some(v=>!v.point.frame);
      footer.append(element('small',across && team?'비슷한 모습과 장비를 비교하세요. 다른 상대일 수 있어요.':
        views.some(v=>v.point.frame)?'배너가 사라진 뒤 기물이 이동했을 수 있어요.':'체력 막대 아래의 장비와 외형을 확인하세요.'));
      if(edit)footer.append(button('이름 수정',()=>{
        close();
        const panel=detail.querySelector('.piece-editor');
        if(panel?.hidden)detail.querySelector('.move-name')?.click();
        panel?.querySelector('input')?.focus();
      }),button('장비·성급 수정',()=>{close();loadDialog(u,team,edit);},'primary'));
      modal.append(heading,strip);
      if(choices.length){
        picks.prepend(element('small','후보 선택'));
        modal.append(picks);
        if(choices.some(v=>v.peer))footer.firstChild.textContent='두 교전의 스킬 기록과 장비가 겹쳐요. 실제 착용자를 확인한 뒤 현재 칸에만 적용하세요.';
      }
      modal.append(footer);
      modal.addEventListener('close',()=>{
        for(const {image} of panes){
          image.onload=image.onerror=null;
          image.removeAttribute('src');
        }
        modal.remove();
      },{once:true});
      root.append(modal);
      modal.showModal();
      zoom(lens);
      for(const {image,url} of panes)image.src=url;
    }

    function loadDialog(u,team,edit) {
      // Keep the draft separate until confirmation. Mount inside this report
      // so a change of round cannot write through a stale modal.
      const modal=element('dialog','','rack-dialog');
      modal.setAttribute('aria-label','장비·성급 수정');
      const close=()=>modal.close();
      modal.addEventListener('close',()=>modal.remove(),{once:true});
      const heading=element('header');
      const portrait=face(context.units.get(u.unitId));
      const evidence=crop(u,team);
      if(portrait)heading.append(portrait);
      if(evidence)heading.append(evidence);
      const title=element('div');
      const position=u.row?u.row+'열 '+u.column+'칸':'위치 미확인';
      title.append(element('strong',u.name),element('small',titles[team]+' · '+position+' · 이 라운드만 수정'));
      if(Number.isInteger(u.resultItemIndex))title.append(element('small',
        (u.resultItemIndex+1)+'번은 최종 결과에서만 확인했어요. 장비를 수정하면 저장한 조합으로 실험해요.'));
      if(u.recoveredItemIndices?.length)title.append(element('small',
        u.recoveredItemIndices.map(i=>i+1).join(', ')+'번은 아이콘 추정이라 조언과 실험에서 뺐어요. 장비를 수정하면 저장한 조합을 사용해요.'));
      heading.append(title,button('닫기',close));

      const {items}=context;
      const glove=u.items.find(id=>Gear19.isGlove(id));
      const draft=glove ? [glove] : [...u.items];
      let selectedSlot=draft.length<3 ? draft.length : 0;
      let changed=false, stars=edit.load?.unit===u.unitId ? edit.load.stars : null;
      const rank=element('div','','rack-stars');
      rank.append(element('strong','성급'));
      if(u.unitId) {
        const buttons=[null,1,2,3,4].map(n=>button(n ? '★'.repeat(n) : '자동',()=>{
          stars=n;
          updateStars();
        }));
        function updateStars() {
          buttons.forEach((b,i)=>{
            b.setAttribute('aria-label',i ? i+'성' : '자동 성급');
            b.setAttribute('aria-pressed',String(i===(stars||0)));
          });
        }
        updateStars();
        rank.append(...buttons);
      } else rank.append(element('small','이름을 먼저 지정하면 성급도 고칠 수 있어요.'));

      const rack=element('div','','rack-slots');
      const note=element('small','','rack-message');
      note.setAttribute('role','status');
      const query=element('input');
      query.type='search';
      query.placeholder='전체 아이템 검색 · 초성 가능';
      query.setAttribute('aria-label','복기 아이템 검색');
      const search=element('div','','rack-search');
      let page=0;
      const prev=button('‹',()=>list(page-1));
      const next=button('›',()=>list(page+1));
      prev.setAttribute('aria-label','이전 아이템 목록');
      next.setAttribute('aria-label','다음 아이템 목록');
      const count=element('small');
      count.setAttribute('aria-live','polite');
      search.append(query,prev,count,next);
      const filters=element('div','','rack-filters');
      const results=element('div','','rack-results');
      const categories={normal:'완성',basic:'재료',radiant:'찬란한',artifact:'유물',emblem:'상징',other:'기타'};
      let kind='normal';
      for(const [id,label] of Object.entries(categories)){
        const b=button(label,()=>{kind=id;query.value='';list();});
        b.dataset.kind=id;
        filters.append(b);
      }
      function icon(b,item){
        if(item?.icon){
          const img=element('img');
          img.alt='';
          img.onerror=()=>img.remove();
          img.src=item.icon;
          b.append(img);
        }
        b.append(element('span',item?.name||'＋ 추가'));
      }
      function choose(item) {
        const next=[...draft];
        next[selectedSlot]=item.id;
        if(!GearAdvice.validEquipment(next,items)){
          note.textContent=next.some(Gear19.isGlove) ? '도적의 장갑은 단독으로 장착합니다. 다른 장비를 먼저 빼세요.' : '중복 착용할 수 없는 조합입니다.';
          return;
        }
        const adding=selectedSlot===draft.length;
        draft[selectedSlot]=item.id;
        changed=true;
        if(adding)selectedSlot=Math.min(draft.length,2);
        slots();
      }
      function slots(){
        rack.replaceChildren();
        for(let i=0;i<3;i++) {
          const item=items.get(draft[i]);
          const cell=element('div');
          const b=button('',()=>{selectedSlot=i;slots();},'rack-slot');
          b.setAttribute('aria-pressed',String(i===selectedSlot));
          b.setAttribute('aria-label',(i+1)+'번 장비 · '+(item?.name||'추가'));
          b.disabled=i>draft.length;
          if(!b.disabled)icon(b,item);
          else b.textContent='—';
          cell.append(b);
          if(item){
            const remove=button('×',()=>{
              draft.splice(i,1);
              changed=true;
              selectedSlot=Math.min(i,draft.length);
              slots();
            },'rack-remove');
            remove.setAttribute('aria-label',item.name+' 빼기');
            cell.append(remove);
          }
          rack.append(cell);
        }
        note.textContent=draft.some(Gear19.isGlove) ? '도적의 장갑은 고정 장비만 표시합니다.' :
          changed&&!draft.length ? '고정 장비 없음으로 반영합니다.' :
          (selectedSlot+1)+'번 칸에 넣을 아이템을 선택하세요.';
      }
      function list(requested=0){
        const text=query.value.trim();
        const matchesItem=GearAdvice.searchFilter(text);
        for(const b of filters.children)b.setAttribute('aria-pressed',String(!text&&kind===b.dataset.kind));
        const matching=[...items.values()].filter(item=>{
          const category=Object.hasOwn(categories,item.kind)?item.kind:'other';
          return item.equipable && (text ? matchesItem(item.name,item.id) : category===kind);
        });
        const size=(innerWidth<=560?4:6)*(innerHeight<=670?2:3);
        const pages=Math.max(1,Math.ceil(matching.length/size));
        page=Math.min(pages-1,Math.max(0,requested));
        prev.disabled=page===0;
        next.disabled=page===pages-1;
        count.textContent=(page+1)+' / '+pages;
        results.replaceChildren();
        for(const item of matching.slice(page*size,(page+1)*size)){
          const category=Object.hasOwn(categories,item.kind)?item.kind:'other';
          const b=button('',()=>choose(item),'rack-item');
          b.dataset.item=item.id;
          b.setAttribute('aria-label',item.name);
          b.title=item.name+' · '+(item.passive||categories[category]);
          icon(b,item);
          results.append(b);
        }
        if(!results.childElementCount)results.append(element('small','검색 결과가 없습니다.'));
        results.scrollTop=0;
      }
      query.oninput=()=>list();
      query.onkeydown=e=>{
        if(e.key==='Enter'&&!e.isComposing&&prev.disabled&&next.disabled&&results.querySelectorAll('button').length===1)results.querySelector('button').click();
      };
      const footer=element('footer');
      const reset=button('장비·성급 복원',()=>{close();applyLoad(team,u,edit,null);});
      reset.hidden=!edit.load;
      const empty=button('장비 없음',()=>{draft.length=0;selectedSlot=0;changed=true;slots();});
      const save=button('이 라운드에 적용',()=>{
        const ids=changed ? draft.slice() : edit.load?.ids??null;
        if(ids!==null && !GearAdvice.validEquipment(ids,items)){
          note.textContent='함께 장착할 수 없는 장비를 먼저 빼세요.';
          return;
        }
        const next=ids!==null||stars ? {ids,stars,unit:stars?u.unitId:null} : null;
        close();
        if(JSON.stringify(next)!==JSON.stringify(edit.load))applyLoad(team,u,edit,next);
      },'primary');
      footer.append(reset,empty,save);
      slots();
      list();
      modal.append(heading,rank,rack,note,search,filters,results,footer);
      shell.append(modal);
      modal.showModal();
      query.focus({preventScroll:true});
    }
    function endDrag() {
      dragging=null;
      for(const tile of grid.querySelectorAll('.can-link,.link-focus'))tile.classList.remove('can-link','link-focus');
    }
    function connect(team,sourcePiece,target) {
      endDrag();
      const link=links[team];
      if(!link.sources.includes(sourcePiece) || !link.targets.includes(target))return;
      const edit=context.editor(team,target);
      if(edit)applyName(team,target,edit,sourcePiece.unitId);
    }
    function destinations(team,from) {
      const pieces=links[team].movable;
      if(!from.unitId || !pieces.includes(from))return [];
      return pieces.filter(p=>p.unitId!==from.unitId);
    }
    function exchange(team,from,to) {
      endDrag();
      if(!destinations(team,from).includes(to))return;
      const result=context.exchange(team,from,to);
      if(!result)return;
      jumpTo(team,to);
      const note=element('p',(to.unitId?'이름 교환':'이름 이동')+
        ' · 장비는 기존 칸에 유지'+(result.saved?(source?.editStore?' · 이 창에서만 유지':''):' · 현재 화면에만 적용'),'edit-feedback');
      note.setAttribute('role','status');
      note.append(button('되돌리기',()=>{
        const saved=result.undo();
        jumpTo(team,from);
        const message=element('p',saved?'두 칸의 이름을 되돌렸어요':'현재 화면에서 되돌렸어요','edit-feedback');
        message.setAttribute('role','status');
        detail.prepend(message);
      }));
      detail.prepend(note);
    }
    function linkChoices(team,u,targets=links[team].targets,move=false) {
      const choices=element('div','','link-choices');
      choices.append(element('strong',move?'이름을 옮길 칸 선택 · 이름이 있으면 서로 교환합니다. 장비는 각 칸에 남습니다.':'이 기물이 보이는 칸을 선택하세요'));
      for(const p of targets){
        const tile=tileAt(team,p);
        const name=p.row+'열 '+p.column+'칸';
        const choice=button('',()=>move?exchange(team,u,p):connect(team,u,p),'link-choice');
        const image=crop(p,team);
        if(image)choice.append(image);
        else if(move && p.unitId){
          const portrait=face(context.units.get(p.unitId));
          if(portrait)choice.append(portrait);
        }
        if(move)choice.append(element('strong',p.unitId?p.name:'?'));
        choice.append(element('span',name));
        const rack=tile.querySelector('.board-gear');
        if(rack){
          const icons=rack.cloneNode(true);
          icons.className='link-gear';
          for(const img of icons.querySelectorAll('img'))img.onerror=()=>img.remove();
          choice.append(icons);
        }
        choice.title=tile.title;
        choice.setAttribute('aria-label',u.name+(move?(p.unitId?' 교환 · ':' 이동 · '):' 연결 · ')+tile.title);
        choice.onmouseenter=choice.onfocus=()=>tile.classList.add('link-focus');
        choice.onmouseleave=choice.onblur=()=>tile.classList.remove('link-focus');
        choices.append(choice);
      }
      return choices;
    }
    function editPanel(u,team,edit) {
      const panel=element('section','','piece-editor');
      const head=element('div','','piece-tools');
      head.append(element('strong',u.unitId?'기물 수정':'기물 확인'));
      const apply=id=>applyName(team,u,edit,id);
      const remaining=teams[team].units.filter(p=>p!==u && !p.unitId && context.editor(team,p));
      const queue=pendingChecks(teams,(t,p)=>teams[t].units!==original[t].units && context.editor(t,p));
      if(queue.length){
        const index=queue.findIndex(item=>item.u===u);
        const next=queue[(index+1)%queue.length];
        const last=next.u===u;
        const skip=button(index<0?'미확인 보기 ›':last?'건너뛰기':'건너뛰기 ›',()=>{
          if(last){
            selected.setAttribute('aria-pressed','false');
            selected.focus({preventScroll:true});
            selected=null;
            detail.replaceChildren(element('strong','미확인으로 남겼어요'),element('p','나중에 물음표를 눌러 다시 확인할 수 있어요.'));
            return;
          }
          jumpTo(next.team,next.u);
          detail.querySelector('.skip-unknown')?.focus();
        },'secondary skip-unknown');
        skip.title=last?'저장 없이 닫기':'저장 없이 '+titles[next.team]+' '+next.u.row+'열 '+next.u.column+'칸 보기';
        head.append(skip);
      }
      if(edit.value)head.append(button('자동 복원',()=>apply('')));
      if(u.unitId)head.append(button('미확인',()=>apply('?')));
      else if(!edit.value && u.items?.length && !u.later && Number.isInteger(u.entry)){
        const leave=button('미확인으로 남기기',()=>apply('?'));
        leave.title='이름을 추측하지 않고 검토를 마쳐요. 자동 복원하면 다시 확인할 수 있어요.';
        head.append(leave);
      }
      const search=element('input');
      search.type='search';
      search.placeholder='이름 · 초성 · 특성 · 스킬 검색';
      search.setAttribute('aria-label','복기 기물 검색');
      const options=element('div','','piece-options');
      const placed=new Set(teams[team].units.map(p=>p.unitId));
      const suggested=new Map();
      for(const hint of edit.suggestions)if(!placed.has(hint.id))suggested.set(hint.id,hint.basis);
      // A reserve rack may use its own validated hints. Do not suggest its
      // current label or promote a later sighting as an alternative wearer.
      if(u.row)for(const p of teams[team].unplaced)if(p.unitId && !placed.has(p.unitId) && !suggested.has(p.unitId))
        suggested.set(p.unitId,p.later?'추가 장면 · 위치 미확인':'위치 미확인');
      const related=new Map();
      for(const p of remaining){
        for(const hint of context.editor(team,p).suggestions) {
          if(suggested.has(hint.id))related.set(p,hint.id);
        }
      }
      const compare=element('div','','other-positions');
      if(related.size) {
        compare.append(element('small','같은 후보가 있는 칸'));
        for(const [p,id] of related){
          const jump=button('',()=>jumpTo(team,p),'position-link');
          const image=crop(p,team);
          if(image)jump.append(image);
          jump.append(element('span',p.row+'열 '+p.column+'칸'));
          jump.title=context.units.get(id)?.label+' 후보 · 이 칸 확인';
          compare.append(jump);
        }
      }
      const all=[...context.units.values()].sort((a,b)=>a.cost-b.cost||a.label.localeCompare(b.label,'ko'));
      const traits=c=>(c.traits||[]).map(id=>typeof Set19==='undefined'?id:Set19.traitName(id));
      const hints=[...suggested.keys()].map(id=>context.units.get(id)).filter(Boolean);
      const filter=element('div','','piece-costs cost-filter');
      const controls=element('div','','piece-pages');
      const label=element('small');
      label.setAttribute('role','status');
      let mode=hints.length?'hints':'',page=0;
      function category(key,title,description) {
        const b=button(title,()=>{
          mode=key;
          if(key==='hints')search.value='';
          list();
        },'piece-filter');
        b.dataset.cost=key;
        b.setAttribute('aria-label',description);
        filter.append(b);
      }
      if(hints.length)category('hints','후보','인식 후보 보기');
      category('','전체','전체 기물 보기');
      for(const n of new Set(all.map(c=>c.cost)))category(String(n),String(n),n+'코스트 기물 보기');
      const prev=button('‹',()=>list(page-1)),next=button('›',()=>list(page+1));
      prev.setAttribute('aria-label','이전 기물 목록');
      next.setAttribute('aria-label','다음 기물 목록');
      controls.append(label,prev,next);
      function list(requested=0) {
        const q=search.value.trim();
        const active=q && mode==='hints'?'':mode;
        const matchesTerm=GearAdvice.searchFilter(q);
        const matches=active==='hints'?hints:all.filter(c=>(!active||String(c.cost)===active) &&
          matchesTerm(c.label,c.name,c.id,c.ability?.name,...traits(c),...(c.traits||[])));
        const size=8;
        const pages=Math.max(1,Math.ceil(matches.length/size));
        page=Math.max(0,Math.min(pages-1,requested));
        prev.disabled=page===0;
        next.disabled=page===pages-1;
        prev.hidden=next.hidden=pages===1;
        label.textContent=matches.length ? (active==='hints'?'후보 ':'기물 ')+matches.length+'명'+
          (pages>1?' · '+(page+1)+' / '+pages:'') : '검색 결과가 없습니다';
        for(const b of filter.children)b.setAttribute('aria-pressed',String(active===b.dataset.cost));
        compare.hidden=active!=='hints';
        options.replaceChildren();
        options.scrollTop=0;
        for(const c of matches.slice(page*size,(page+1)*size)) {
          const choice=button('',()=>apply(c.id),'piece-choice');
          const art=face(c);
          if(art)choice.append(art);
          choice.dataset.cost=c.cost;
          choice.dataset.unit=c.id;
          choice.title=c.label+' · '+c.cost+'코스트 · '+traits(c).join(' · ');
          choice.append(element('span',c.label),element('small',suggested.get(c.id)||c.cost+'코스트'));
          options.append(choice);
        }
      }
      search.oninput=()=>list();
      search.onkeydown=e=>{
        if(e.key==='Enter' && !e.isComposing && search.value.trim() && prev.disabled && next.disabled && options.childElementCount===1)options.firstChild.click();
      };
      list();
      panel.append(head,search,filter,controls,options,compare);
      return panel;
    }
    function inspect(u,team,tile) {
      endDrag();
      if (selected) selected.setAttribute('aria-pressed','false');
      selected=tile;
      tile.setAttribute('aria-pressed','true');
      const unit=context?.units.get(u.unitId);
      const head=element('div','','inspect-head');
      const portrait=face(unit)||crop(u,team);
      if(portrait)head.append(portrait);
      const holder=inferred && u.entry!=null ? context.holders[u.entry] : null;
      const comparison=holder && GearAdvice.boardComparison(holder,context.observed,source);
      const evidence=!comparison && unit && crop(u,team);
      if(evidence)head.append(evidence);
      const identity=element('div');
      const label=!u.unitId && u.estimate && u.items?.length?
        rackLabel(u)+' · 착용자 미확인'+(u.manualName?' · 검토함':''):u.name;
      identity.append(element('strong',label),element('small',[titles[team],u.row?u.row+'열 '+u.column+'칸':'위치 미확인',
        unit?unit.cost+'코스트':'',rankLabel(u,context,review)].filter(Boolean).join(' · ')));
      head.append(identity);
      detail.replaceChildren(head);
      if(u.overlappingBars)detail.append(element('small',
        '서로 다른 체력 막대가 한 칸에 겹쳐 보여요. 이름이나 장비를 고쳐도 보드에 자동으로 놓지 않아요.','overlap-note'));
      if(team===1 && inferred && source?.archived && !u.unitId && !u.manualName && u.items?.length &&
          !u.later && u.opening!==false && u.entry!=null &&
          !head.querySelector('.saved-portrait')){
        const caution=source.portraitGuard?.(context.observed.capture);
        if(caution || (check && wearerAt(check.target,context,teams[team])===u))
          detail.append(element('small',caution ||
            '이 위치는 보관한 사진이 없어요. 장비만으로 이름을 알기 어렵다면 미확인으로 남겨 두세요.','wearer-no-photo'));
      }
      const glove=u.items?.findIndex(core.isGlove)??-1;
      const names=u.itemNames?.length && u.items?.length!==u.itemNames.length ? u.itemNames :
        (u.items||[]).map((id,i)=>(u.itemNames?.[i]||context?.items.get(id)?.name||id)+
          (i===u.resultItemIndex?' (최종 결과만)':u.recoveredItemIndices?.includes(i)?' (아이콘 추정 · 실험 제외)':
            glove>=0 && i!==glove ? (u.recoveredItemIndices?.includes(glove)?' (임시 가능성)':' (임시 장비)'):''));
      const origin=u.gearConfirmed?'장비 직접 수정 · ':u.estimate?'장비 추정 · ':'';
      const equipment=element('p',names.length?origin+names.join(' · '):u.gearConfirmed?'장비 없음 · 직접 확인':'장비 미확인');
      detail.append(equipment);
      const proof=evidenceFor(u);
      if(proof){
        const panel=element('div','','unit-proof');
        const tags=element('div');
        tags.append(element('b',u.gearConfirmed?'착용자 추정':'추정 근거'));
        for(const clue of proof.clues)tags.append(element('span',clue));
        panel.append(tags,element('small',proof.source),element('small',proof.caution));
        detail.append(panel);
      }else if(u.detail)detail.append(element('small',selectedName(u) && u.unitId?'이름 '+u.detail:u.detail));
      const clue=holder && GearAdvice.rearNote(holder);
      if(clue)detail.append(element('small',clue));
      if(comparison)detail.append(comparison);
      const hints=!u.row && !unit && holder && context.rackHints?.(team,u) || [];
      if(hints.length){
        const clues=element('div','','unit-proof rack-hints');
        clues.append(element('b','착용자 후보 · 위치 미확인'));
        for(const hint of hints.slice(0,3)){
          const candidate=context.units.get(hint.id);
          const line=element('div');
          const art=face(candidate);
          if(art)line.append(art);
          line.append(element('strong',candidate.label),element('small',hint.basis));
          clues.append(line);
        }
        detail.append(clues);
      }
      const shared=!comparison && !unit && !u.unitId && holder && (context.archiveEvidence?.(holder) ||
        hints.filter(h=>h.peer!=null).map(h=>context.archiveEvidence?.(holder,h)).find(Boolean));
      if(shared){
        const names=Array.from(new Set(shared),id=>{
          const count=shared.filter(item=>item===id).length;
          return context.items.get(id).name+(count>1?' ×'+count:'');
        });
        detail.append(element('small',holder.comparison.stage+' 상대와 장비 '+shared.length+'개 일치 · '+
          names.join(' · ')+'. 같은 상대나 기물인지는 알 수 없어요.','archived-equipment'));
      }
      const tools=element('div','','arena-buttons');
      if(unit)tools.append(button('능력치 보기',()=>Lab.openUnit(unit.name,unit.id)));
      if(u.entry!=null && gearEnabled)tools.append(button('착용자 확인',()=>{
        activate(gearPanel);
        const rack=gearPanel.querySelectorAll('.advice-entry')[u.entry];
        if(rack){rack.open=true;rack.scrollIntoView({block:'nearest'});}
      }));
      const edit=inferred && teams[team].units!==original[team].units && context.editor?.(team,u);
      const views=evidenceViews(u,holder);
      if(views.length){
        const originalButton=button(views.length>1?'확대 비교':'원본 확대',()=>inspectOriginal(views,u,team,edit),'inspect-original');
        originalButton.setAttribute('aria-haspopup','dialog');
        head.append(originalButton);
      }
      if(edit) {
        // Explicit confirmation is separate from changing a name or rank.
        // Only the fixed glove can be confirmed, never its temporary rolls.
        if(u.row && holder?.opening && !u.gearConfirmed &&
            (u.recoveredItemIndices?.length || Number.isInteger(u.resultItemIndex))){
          const glove=u.items.findIndex(id=>Gear19.isGlove(id));
          const fixed=glove<0 ? u.items.slice() : [u.items[glove]];
          if((glove<0 || u.recoveredItemIndices?.includes(glove)) && fixed.length &&
              GearAdvice.validEquipment(fixed,context.items)){
            const verify=button(glove<0?'장비 그대로 확인':'장갑만 확인',()=>{
              if(selected!==tile || !verify.isConnected || !detail.contains(verify))return;
              applyLoad(team,u,edit,{ids:fixed,stars:edit.load?.stars??null,unit:edit.load?.unit??null});
            },'verify-gear');
            verify.title=glove<0?'이 교전에 표시된 장비를 코칭과 실험에 반영해요.':
              '도적의 장갑만 반영해요. 임시 장비는 제외해요.';
            equipment.append(verify);
          }
        }
        const open=button('장비·성급 수정',()=>loadDialog(u,team,edit),'open-rack');
        if(edit.load)open.dataset.edited='true';
        tools.prepend(open);
        const targets=destinations(team,u);
        if(targets.length) {
          let choices;
          const move=button('이름 이동',()=>{
            if(choices){
              choices.remove();
              choices=null;
              move.setAttribute('aria-expanded','false');
              move.textContent='이름 이동';
              detail.querySelector('.piece-editor').hidden=false;
              return;
            }
            choices=linkChoices(team,u,targets,true);
            tools.after(choices);
            move.setAttribute('aria-expanded','true');
            move.textContent='이동 취소';
            detail.querySelector('.piece-editor').hidden=true;
            choices.onkeydown=e=>{
              if(e.key==='Escape'){e.preventDefault();move.click();move.focus();}
            };
            choices.querySelector('button')?.focus();
          },'move-name');
          move.setAttribute('aria-expanded','false');
          move.title='같은 편의 다른 기물에 드래그해도 됩니다. 장비는 기존 칸에 남습니다.';
          tools.append(move);
        }
      }
      detail.append(tools);
      if(edit)detail.append(editPanel(u,team,edit));
      if(links[team].sources.includes(u) && links[team].targets.length)detail.append(linkChoices(team,u));
      if (detail.getBoundingClientRect().top>window.innerHeight-90) detail.scrollIntoView({block:'nearest'});
    }
    function draw() {
      endDrag();
      if(!review.viewBlocked) Lessons.review(coaching,copy(),source,context,lessonBrief);
      selected=null;
      grid.replaceChildren();
      tray.replaceChildren();
      reserveButtons.clear();
      if(source?.unitNotice)source.unitNotice.boardCounts=waiting || review.viewBlocked || !teams.some(t=>t.units.length) ? null : BetaCheck.coverage(teams);
      const showDrill=compact || fullOpening(teams,review.perspectives);
      const ready=showDrill && !review.viewBlocked && !waiting;
      const todo=ready ? nextWearer(teams) : null;
      const note=ready ? practice(teams,review.perspectives,todo) : '';
      drill.hidden=!note;
      drill.replaceChildren();
      if(note){
        if(todo && inferred){
          const {team,piece}=todo;
          const check=button('',()=>inspectTarget(team,piece),'coach-check');
          check.append(element('span',titles[team]+' '+piece.row+'열 '+piece.column+'칸 · '+rackLabel(piece)),
            element('strong','착용자 확인 ›'));
          check.title=note;
          drill.append(check);
        }else drill.append(element('h3','이번 교전에서 확인할 것'),element('p',note));
      }
      const counts=teams.map(t=>t.units.filter(u=>u.unitId).length);
      const total=teams.reduce((n,t)=>n+t.units.length,0);
      const pending=teams.reduce((n,t)=>n+t.unplaced.length,0);
      const named=counts[0]+counts[1];
      const sparse=inferred && !waiting && total>0 && named*2<total;
      state.textContent=waiting?'인식 결과 대조 중…':!total?'배치 근거 부족':inferred?'교전 중 위치 추정 · 이동 가능':'양쪽 모두 1열이 최전열';
      if(sparse)state.textContent='이름 표시 '+named+'/'+total+'칸 · 교전 중 이동 가능';
      state.classList.toggle('arena-sparse',sparse);
      compare.hidden=!sparse;
      legend.textContent=total ? '기물을 눌러 장비 확인'+(inferred?'　·　? 이름 확인　·　≈ 추정':'') : '';
      legend.title='테두리 색은 코스트, 별은 성급입니다.';
      toLab.disabled=!total;
      experiment.disabled=Boolean(review.viewBlocked);
      detail.replaceChildren();
      if(!total)detail.append(element('strong','배치 확인 대기'),element('p','양쪽 위치를 확인할 수 있는 교전 화면이 필요합니다.'));
      for (const team of [1,0]) {
        const side=teams[team];
        const editable=inferred && side.units!==original[team].units;
        const link=editable ? linksFor(side,context.editor,team) : {sources:[],targets:[]};
        link.movable=[];
        links[team]=link;
        const half=element('div','','arena-side '+(team?'enemy':'ally'));
        const tag=element('header','','arena-team');
        tag.append(element('strong',titles[team]),element('span',counts[team]+'/'+side.units.length+'명 식별'));
        function cycle(pieces,label,title,cls){
          if(!pieces.length)return;
          const next=button(label+' '+pieces.length+' ›',()=>{
            const index=pieces.findIndex(p=>tileAt(team,p)===selected);
            jumpTo(team,pieces[(index+1)%pieces.length]);
          },cls);
          next.title=titles[team]+'에서 '+title+' 차례로 보기';
          next.setAttribute('aria-label',next.title+' · '+pieces.length+'개');
          tag.append(next);
        }
        if(editable){
          const unknown=[], edited=[];
          for(const p of side.units){
            const edit=context.editor(team,p);
            if(!edit)continue;
            if(context.exchange)link.movable.push(p);
            if(edit.value || edit.load)edited.push(p);
            if(!p.unitId && p.items.length && !edit.value)unknown.push(p);
          }
          cycle(unknown.sort((a,b)=>fixedCount(b)-fixedCount(a)),'착용자 ?','고정 장비가 많은 미확인 기물부터','wearer-next');
          cycle(edited,'수정','직접 고친 기물','edited-next');
        }
        const sourceText=element('small',side.coverage);
        sourceText.title=side.source||'';
        if(side.coverage==='일부 확인' && counts[team]<side.units.length) {
          sourceText.hidden=true;
          tag.title=[side.coverage,side.source].filter(Boolean).join(' · ');
        }
        tag.append(sourceText);
        if(team)half.append(tag);
        const cells=new Map(side.units.map(u=>[u.row*10+u.column,u]));
        for(const row of team?[4,3,2,1]:[1,2,3,4]) {
          const strip=element('div','','hex-row');
          strip.append(element('small',String(row)));
          for(let column=1;column<=7;column++){
            const u=cells.get(row*10+column);
            const tile=u?button('',()=>inspect(u,team,tile),'hex-cell lab-cell occupied'):
              element('span','','hex-cell'+(side.coverage==='확인 가능'?'':' unknown'));
            tile.dataset.row=row;
            tile.dataset.column=column;
            if(u){
              if(link.movable.includes(u) || link.targets.includes(u)){
                const targets=destinations(team,u);
                if(targets.length){
                  tile.draggable=true;
                  tile.ondragstart=e=>{
                    endDrag();
                    dragging={team,piece:u,targets,move:true};
                    e.dataTransfer.effectAllowed='move';
                    e.dataTransfer.setData('application/x-hexnote-identity','1');
                    for(const p of targets)tileAt(team,p).classList.add('can-link');
                  };
                  tile.ondragend=endDrag;
                }
                tile.ondragover=e=>{
                  if(dragging?.team!==team || !dragging.targets.includes(u))return;
                  e.preventDefault();
                  e.dataTransfer.dropEffect='move';
                  tile.classList.add('link-focus');
                };
                tile.ondragleave=()=>tile.classList.remove('link-focus');
                tile.ondrop=e=>{
                  if(dragging?.team!==team || !dragging.targets.includes(u))return;
                  e.preventDefault();
                  if(dragging.move)exchange(team,dragging.piece,u);
                  else connect(team,dragging.piece,u);
                };
              }
              const unit=context?.units.get(u.unitId);
              tile.title=titles[team]+' '+row+'열 '+column+'칸 · '+describe(u)+(tile.draggable?' · 드래그로 이름만 이동·교환':'');
              if(!u.unitId && u.estimate){
                tile.dataset.unidentified='true';
                if(u.items?.length){
                  tile.dataset.wearer='true';
                  tile.title+=' · 착용자 미확인';
                }
              }
              if(evidenceFor(u)){
                tile.title+=' · 추정 근거 보기';
                const badge=element('span','≈','unit-estimate');
                badge.setAttribute('aria-hidden','true');
                tile.append(badge);
              }
              tile.setAttribute('aria-label',tile.title);
              tile.setAttribute('aria-pressed','false');
              tile.dataset.cost=unit?.cost||'';
              tile.dataset.rank=u.stars||0;
              let portrait=face(unit)||crop(u,team);
              if(!portrait && u.portrait && !inferred) {
                portrait=element('img','','board-portrait');
                portrait.alt='';
                portrait.onerror=()=>portrait.remove();
                portrait.src=u.portrait;
              }
              if(portrait)tile.append(portrait);
              const name=unit?.name||u.name;
              tile.append(element('span',name==='미확인 기물'?'?':name,'cell-label'));
              if(unit)tile.append(element('small',String(unit.cost),'board-cost'));
              if([1,2,3,4].includes(u.stars)) tile.append(element('span','★'.repeat(u.stars),'board-rank'));
              rackIcons(tile,u,'board-gear');
            }
            strip.append(tile);
          }
          half.append(strip);
        }
        if(!team)half.append(tag);
        grid.append(half);
        if(side.unplaced.length){
          const band=element('div','','reserve-row');
          band.append(element('small',titles[team]+(link.targets.length?' · ? 칸에 끌어 놓기':'')));
          for(const u of side.unplaced){
            const b=button('',event=>{
              inspect(u,team,b);
              if(event.detail===0)detail.querySelector('.link-choice')?.focus();
            },'reserve-unit');
            const unit=context?.units.get(u.unitId);
            const art=face(unit)||crop(u,team);
            if(art)b.append(art);
            const label=element('span','','reserve-identity');
            label.append(element('span',unit?.name||u.name));
            rackIcons(label,u,'link-gear');
            b.append(label);
            b.title=describe(u);
            b.setAttribute('aria-label',titles[team]+' · 위치 미확인 · '+b.title);
            if(u.later){
              b.classList.add('later-sighting');
              b.prepend(element('small','후속'));
            }
            if(link.targets.length && link.sources.includes(u)){
              b.draggable=true;
              b.dataset.cost=unit.cost;
              b.prepend(element('small',String(unit.cost),'reserve-cost'));
              b.title+=' · 같은 편 ? 칸에 연결';
              b.ondragstart=e=>{
                endDrag();
                dragging={team,piece:u,targets:link.targets};
                e.dataTransfer.effectAllowed='move';
                e.dataTransfer.setData('application/x-hexnote-reserve','1');
                for(const p of link.targets)tileAt(team,p).classList.add('can-link');
              };
              b.ondragend=endDrag;
            }
            reserveButtons.set(u,b);
            band.append(b);
          }
          tray.append(band);
        }
      }
      if(grid.querySelector('[draggable=true]'))legend.textContent+='　·　드래그로 이름만 이동';
      for(const [team,side] of teams.entries()){
        const photo=unplacedPhoto(side,team);
        if(photo)tray.append(photo);
      }
      tray.hidden=!tray.childElementCount;
      if(pending)tray.prepend(element('strong','위치 미확인 · '+pending));
      if(source?.evidence&&!total&&!waiting){
        const capture=source.evidence.querySelector('.capture-viewer img');
        const open=button('원본 캡처 보기',()=>activate(source.evidence),'secondary arena-original');
        const url=capture?.dataset.preview || capture?.src;
        if(url) {
          const preview=element('img');
          preview.alt='';
          preview.src=url;
          open.prepend(preview);
        }
        detail.append(open);
      }
      if(context)grid.dataset.ready='1';
      if(check && inferred && !shell.hidden && !check.opened){
        check.opened=true;
        const piece=wearerAt(check.target,context,teams[1]);
        const target=piece && (piece.row ? tileAt(1,piece) : reserveButtons.get(piece));
        if(target){
          inspect(piece,1,target);
          target.focus({preventScroll:true});
        }else{
          detail.append(element('small','이 장비의 현재 위치를 확인할 수 없어요. 다른 기물에 연결하지 않았어요.'));
        }
      }
    }
    aside.append(tray);
    waiting=gearEnabled;
    draw();
    GearAdvice.data().then(ctx=>{
      if(!root.contains(shell)||inferred)return;
      if(!review.catalogRevision || review.catalogRevision===ctx.roster.dataRevision) context=ctx;
      draw();
    }).catch(()=>{});
    if(gearEnabled) {
      const onFormation=packet=>{
        if(!root.contains(shell)||original.every(b=>b.coverage!=='미확인' && b.units.length))return;
        if(source?.patch && ![packet.roster.patchAtSync,packet.roster.dataVersion].includes(source.patch))return;
        if(review.catalogRevision && review.catalogRevision!==packet.roster.dataRevision)return;
        context=packet;
        source?.onCapture?.(packet.observed.capture);
        inferred=true;
        waiting=false;
        teams=infer(packet).map((candidate,i)=>original[i].coverage!=='미확인' && original[i].units.length ? teams[i] : candidate);
        const plan=GearAdvice.roundPlan(packet,review);
        if(plan) {
          let box=info.querySelector('[data-round-advice]');
          if(!box){
            box=element('div','','analysis-notice');
            box.dataset.roundAdvice='true';
            info.append(box);
          }
          const page=root.querySelector('[data-round-actions]');
          const render=target=>{
            const expanded=target.querySelector('.coach-more')?.open;
            target.replaceChildren(element('strong',plan.title));
            let body=target;
            if(target===box){
              const links=coachTargets(plan);
              if(links.childElementCount)target.append(links);
              body=element('details','','coach-more');
              body.open=!!expanded;
              body.append(element('summary',plan.augments.length?'분석 근거와 증강 효과':'분석 근거 보기'));
            }
            if(plan.test)target.append(element('p',plan.test,'coach-test'));
            (plan.test?body:target).append(element('p',plan.proof));
            if(plan.augments.length)body.append(element('small','내 증강 추정　'+plan.augments.join(' · '),'round-augments'));
            for(const line of plan.economics)body.append(element('p',line,'round-economy'));
            if(target===box)laterGear(body,packet);
            for(const extra of Array.isArray(packet.row.followup)?packet.row.followup:[]){
              if(!extra?.frame || !Array.isArray(extra.items))continue;
              const unit=packet.units.get(extra.id);
              if(!unit)continue;
              if(source?.archived===true){
                // A later rack has no opening hex. Keep it outside the board,
                // edits, and simulation even when a saved report supports it.
                const ids=extra.items;
                if(ids.length<2 || ids.length>3 || !ids.every(id=>packet.items.get(id)?.name) ||
                    !source.archivedFollowup?.(packet.row,extra.frame))continue;
                const gear=ids.map(id=>packet.items.get(id).name).join(' · ');
                body.append(element('small','배너 이후 · 상대 '+unit.label+' 착용 추정 · '+gear+' · 시작 위치 미확인','round-later'));
                continue;
              }
              const url=source?.image?.(packet.observed.capture,null,extra.frame);
              if(!url)continue;
              const a=element('a','배너 이후 · '+unit.label+' 추정　'+extra.items.map(id=>packet.items.get(id)?.name||id).join(' · ')+' ↗','round-later');
              a.href=url;a.target='_blank';a.rel='noopener';
              target.append(a);
            }
            body.append(element('small','교전·장비 추정과 패치 규칙으로 보완한 연습안 · 이동 전 위치와 승패 원인은 미확정','fine'));
            if(target!==body)target.append(body);
          };
          render(box);
          if(page){
            let extra=page.querySelector('.round-synthesis');
            if(!extra){extra=element('article','','tile round-synthesis');page.querySelector('h2,h3')?.after(extra);}
            render(extra);
          }
        }else{
          info.querySelector('[data-round-advice]')?.remove();
          root.querySelector('[data-round-actions] .round-synthesis')?.remove();
        }
        draw();
      };
      GearAdvice.review(gearPanel,review,{...source,onFormation}).finally(()=>{
        if(waiting && root.contains(shell)){waiting=false;draw();}
      });
    }
  }
  return {project,infer,linksFor,mount,region,practice,evidenceFor,pendingChecks,savedPortrait,wearerAt,rankLabel};
})();
if(typeof module!=='undefined') module.exports=ReviewBoard;
