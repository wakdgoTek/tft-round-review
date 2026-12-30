'use strict';

const BetaCheck = (() => {
  const topics=['첫 실행','기록 누락','내 기물','상대 기물','아이템 착용자','복기 결과','성능','문제 없음'];
  const count=n=>Number.isSafeInteger(n)&&n>=0&&n<100000?n:0;
  const stage=s=>typeof s==='string' && /^[1-9]\d?-[1-9]$/.test(s)?s:'번호 미확인';

  function coverage(teams){
    const placed=teams.map(t=>t.units);
    const ratio=pieces=>[pieces.filter(p=>p.unitId).length,pieces.length];
    return [...placed.map(ratio),ratio(placed.flat().filter(p=>p.items?.length))];
  }

  // Whitelist metrics. Never interpolate an exception, account, match ID, file name or key.
  function describe(state,record,index,board,version,topic){
    const d=state||{};
    const live=d.active;
    const checks=[];
    const add=(ok,label,tip)=>checks.push({ok,label,tip});
    const stalled=['stalled','reconnecting'].includes(d.captureSignal?.state);
    const running=d.analysis||d.unitPending||d.queued?.length;
    const pendingKey=d.provider==='openai'&&!d.keyReady;
    if(!state)add(false,'연결 확인 중','앱 연결이 돌아오면 다시 열어 주세요.');
    else {
      if(!d.enabled)add(false,'자동 기록 꺼짐','자동 경기 기록에서 TFT 게임 창 자동 기록을 켜세요.');
      else if(d.vault?.restoring)add(false,'보관함 다시 연결 중','자동 기록을 시작하려면 보관함 연결이 완료될 때까지 기다려 주세요.');
      else if(d.vault && !d.vault.connected)add(false,d.vault.busy?'로그인 진행 중':'Google 로그인 필요','내 복기 보관함에서 로그인과 자동 보관 동의를 완료하세요.');
      else if(d.vault?.checkPending && !live)add(false,'자동 기록 대기','TFT 창을 열어 두면 서버 연결을 자동으로 다시 확인해요.');
      else if(d.vault && !d.vault.available && !live)add(false,'자동 기록 대기','서버 연결과 무료 보관 한도를 확인하세요.');
      else if(d.captureError){
        const error=String(d.captureError);
        if(error.includes('임시 메모리'))add(false,'캡처 한도 도달','현재 경기의 추가 캡처가 멈췄어요. 경기 종료 후 복기 저장을 기다리세요.');
        else if(error.includes('저장 공간'))add(false,'저장 공간 부족','저장 공간을 확보한 뒤 기록 장수가 다시 늘어나는지 확인하세요.');
        else if(error.includes('기록 파일'))add(false,'저장 접근 오류','저장 폴더의 쓰기 권한과 파일 잠금을 확인하세요.');
        else add(false,'기록 오류','Windows 화면 캡처 권한과 TFT 창이 보이는지 확인하세요.');
      }
      else if(live && stalled)add(false,'화면 수신 지연','게임 창을 화면에 표시하고 기록 장수가 다시 늘어나는지 확인하세요.');
      else if(live){
        const shots=count(d.matches?.find(m=>m.status==='recording')?.captures);
        add(true,shots?'기록 중 · '+shots+'장':'TFT 감지','첫 캡처 이후 초록 점과 기록 장수를 확인하세요.');
      } else add(true,'자동 기록 켜짐','앱을 닫지 말고 최소화한 뒤 TFT 한 판을 플레이하세요.');
      if(d.vault){
        if(!d.vault.connected)add(false,'보관함 미연결','로그인 전에는 새 경기 화면을 수집하지 않아요.');
        else if(d.enabled && d.vault.checkPending)add(false,'연결 재확인 대기','보관함에 다시 연결되면 새 경기를 기록해요.');
        else if(!d.vault.available||d.historyUnavailable)add(false,'서버 보관 중지','내 복기 보관함의 안내를 확인한 후 계정 관리에서 다시 연결하세요.');
        else add(true,'서버 보관 가능','저장 완료까지 앱을 열어 두세요. 서버에 7일간 보관해요.');
      }
      else if(d.historyUnavailable||d.archiveNotice)add(false,'저장 오류','앱을 닫기 전에 저장 공간과 기록 폴더 접근 권한을 확인하세요.');
      else if(d.lowSpace && checks[0].label!=='저장 공간 부족')add(false,'저장 공간 부족','기록 드라이브의 여유 공간을 512MB 이상 확보하세요.');
      else add(true,d.volatile?'사진 임시 보관':'기록 폴더 사용','분석이 끝날 때까지 앱을 열어 두세요.');
      if(!d.autoAnalyze)add(false,'자동 복기 꺼짐','분석 설정에서 자동 복기를 켠 뒤 저장하세요.');
      else if(pendingKey)add(false,'분석 설정 확인','키 없이 사용하려면 기본 복기를 선택하고 설정을 저장하세요.');
      else add(true,running?'복기 처리 중':'자동 복기 켜짐','처리 중에는 앱을 종료하거나 다음 판을 시작하지 마세요.');
    }
    const groups=record?.groups||[];
    const round=groups.find(g=>g.index===index);
    const failed=groups.filter(g=>g.error&&!g.review);
    const gaps=groups.filter(g=>g.captureGaps?.length);
    const reviewCount=groups.filter(g=>g.review).length;
    const result=record?['선택 경기 · '+(record.archived?'보관됨':record.status==='recording'?'기록 중':record.status==='complete'?'종료':'중단'),
      '복기 '+reviewCount+'/'+groups.length+'구간 · 오류 '+failed.length+' · 수신 공백 '+gaps.length]:[];
    if(record && groups.length){
      const unlabeled=groups.filter(g=>!g.stage).length;
      const held=groups.filter(g=>g.review?.viewBlocked).length;
      if(unlabeled||held)result.push('번호 미확인 '+unlabeled+' · 시점 보류 '+held);
    }
    if(round)result.push('선택 구간 '+stage(round.stage)+(round.review?.viewBlocked?' · 시점 보류':''));
    if(round && board && !round.review?.viewBlocked){
      const ratios=['내 기물','상대 기물','착용자'].map((name,i)=>{
        const [identified,total]=board[i];
        return name+' '+(total?count(identified)+'/'+count(total):'자료 없음');
      });
      result.push('보드 이름 표시 · '+ratios.join(' · '));
    }
    const v=typeof version==='string'&&/^\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(version)?' v'+version:'';
    const text=['헥스노트'+v+' · '+(topics.includes(topic)?topic:topics[0]),
      checks.map(c=>c.label).join(' · '),...result].join('\n');
    return {checks,text,result,jump:failed[0]||gaps[0]};
  }
  return {topics,coverage,describe};
})();
if(typeof module!=='undefined')module.exports=BetaCheck;
