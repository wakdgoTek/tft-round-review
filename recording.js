'use strict';

const RecordingView = (() => {
  const panel = byId('recorder-panel');
  const matchSelect = byId('recording-match');
  const status = byId('recorder-status');
  const matchStates = {recording: '기록 중', interrupted: '중단됨', complete: '완료'};
  let selectedVersion;
  let saving = false;
  let settingsDirty = false;

  async function refresh() {
    if (saving) return;
    try {
      const response = await fetch('/api/recordings');
      if (!response.ok) return;
      const data = await response.json();
      if (!data.available) return;
      panel.hidden = false;
      byId('recorder-enabled').checked = data.enabled;
      if (!settingsDirty) byId('recorder-auto').checked = data.autoAnalyze;
      const streaming = data.matches.find(match => match.status === 'recording');
      const captureState = streaming ? `기록 중 · ${streaming.rounds}구간 · 캡처 ${streaming.captures}장 저장`
        : data.active ? 'TFT 창을 찾았습니다. 첫 캡처를 기다리는 중입니다.'
          : data.enabled ? '다음 TFT 경기를 기다리는 중입니다.' : '자동 기록이 꺼져 있습니다.';
      status.textContent = [captureState, data.message, data.autoAnalyze && !data.keyReady ? '자동 분석에는 API 키가 필요합니다.' : ''].filter(Boolean).join(' ');
      const current = matchSelect.value;
      const rows = JSON.stringify(data.matches);
      if (matchSelect.dataset.rows !== rows) {
        matchSelect.dataset.rows = rows;
        matchSelect.replaceChildren(new Option('저장된 경기 선택', ''));
        for (const match of data.matches) {
          const date = new Date(match.started).toLocaleString('ko-KR');
          const captureCount = Number.isInteger(match.captures) ? ` · 캡처 ${match.captures}장` : '';
          matchSelect.add(new Option(`${date} · ${matchStates[match.status]} · ${match.rounds}구간${captureCount}`, match.id));
        }
        matchSelect.value = current && data.matches.some((match) => match.id === current) ? current : data.matches[0]?.id || '';
        const currentMatch = data.matches.find((match) => match.id === matchSelect.value);
        if (currentMatch && (matchSelect.value !== current || selectedVersion !== JSON.stringify(currentMatch))) {
          showMatch(currentMatch);
        }
      }
    } catch {
      if (!panel.hidden) status.textContent = '로컬 자동 기록에 연결하지 못했습니다.';
    }
  }

  async function saveSettings() {
    saving = true;
    const button = byId('recorder-save');
    button.disabled = true;
    let failed;
    try {
      const response = await fetch('/api/recordings', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({
          enabled: byId('recorder-enabled').checked, autoAnalyze: byId('recorder-auto').checked,
          apiKey: byId('recorder-auto').checked ? byId('api-key').value.trim() : '',
        }),
      });
      if (!response.ok) throw new Error((await response.json()).error || '설정을 저장하지 못했습니다.');
      settingsDirty = false;
    } catch (error) {
      failed = error.message;
    } finally {
      saving = false;
      button.disabled = false;
      if (failed) status.textContent = failed;
      else await refresh();
    }
  }

  async function loadCaptures(match, round) {
    if (byId('submit').disabled) return;
    if (captures.length && !window.confirm('현재 선택한 캡처를 이 구간의 기록으로 바꿀까요?')) return;
    try {
      const files = await Promise.all(round.frames.map(async (frame) => {
        const response = await fetch(`/api/recordings/${match.id}/${round.index}/${frame}.jpg`);
        if (!response.ok) throw new Error('기록한 캡처를 읽지 못했습니다.');
        return new File([await response.blob()], `${round.stage || round.index}-${frame}.jpg`, {type: 'image/jpeg'});
      }));
      for (const capture of captures) URL.revokeObjectURL(capture.url);
      captures = [];
      addFiles(files);
      form.elements.namedItem('stage').value = round.stage || '';
      form.elements.namedItem('patch').value = match.patch || '';
      byId('match').value = new Date(match.started).toLocaleString('ko-KR');
      setStatus('자동 기록의 캡처를 불러왔습니다. 필요한 경우 시점을 지정하고 라운드 분석을 누르세요.');
    } catch (error) {
      setStatus(error.message, true);
    }
  }

  async function showMatch(summary) {
    const list = byId('recording-rounds');
    const matchId = matchSelect.value;
    if (!matchId) {
      list.replaceChildren();
      return;
    }
    try {
      const response = await fetch(`/api/recordings/${matchId}`);
      if (!response.ok) throw new Error();
      const match = await response.json();
      if (matchId !== matchSelect.value) return;
      selectedVersion = JSON.stringify(summary || null);
      list.replaceChildren();
      for (const round of match.groups) {
        const row = element('div', '', 'recording-round');
        row.append(element('span', round.stage ? `${round.stage} 라운드` : `시간 구간 ${round.index}`, 'fine'));
        const button = element('button', round.review ? '복기 열기' : '캡처 불러오기', 'secondary');
        button.type = 'button';
        if (round.error) button.title = round.error;
        if (round.review) {
          button.addEventListener('click', () => {
            renderReport(round.review, null, false);
            report.focus();
          });
        } else {
          button.addEventListener('click', () => loadCaptures(match, round));
        }
        row.append(button);
        list.append(row);
      }
    } catch {
      if (matchId === matchSelect.value) list.replaceChildren(element('p', '기록을 읽지 못했습니다.', 'fine'));
    }
  }

  byId('recorder-enabled').addEventListener('change', saveSettings);
  byId('recorder-auto').addEventListener('change', () => { settingsDirty = true; });
  byId('recorder-save').addEventListener('click', saveSettings);
  matchSelect.addEventListener('change', () => showMatch());
  refresh();
  setInterval(refresh, 7000);

  return {open: async (id) => {
    selectAppView('review');
    await refresh();
    if (![...matchSelect.options].some((option) => option.value === id)) return;
    matchSelect.value = id;
    await showMatch();
    panel.scrollIntoView({block: 'start'});
  }};
})();
