'use strict';

(() => {
  const panel = document.getElementById('app-update');
  const button = document.getElementById('app-update-action');
  const status = document.getElementById('app-update-status');
  const metadata = document.getElementById('app-update-meta');
  const startup = document.getElementById('startup-update');
  const startupStatus = document.getElementById('startup-update-status');
  const progress = document.getElementById('startup-update-progress');
  startup.addEventListener('cancel', (event) => event.preventDefault());
  const actions = document.getElementById('window-actions');
  const controls = [...actions.querySelectorAll('[data-window-action]')];
  for (const control of controls) control.onclick = async () => {
    control.disabled = true;
    try {
      const response = await fetch('/api/window', {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({action: control.dataset.windowAction}), signal: AbortSignal.timeout(4000),
      });
      if (!response.ok) throw Error();
      if (panel.classList.contains('expanded')) document.getElementById('check-version').click();
    } catch {
      status.textContent = '앱 창에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.';
    } finally { control.disabled = false; }
  };
  let state;
  let timer;
  let installFrom;

  function show(result) {
    if (installFrom && result.version && result.version !== installFrom) {
      location.reload();
      return;
    }
    state = result;
    if (result.phase === 'disabled') return;
    panel.hidden = false;
    if (result.windowActions) {
      for (const control of controls) control.hidden = !result.windowActions.includes(control.dataset.windowAction);
      actions.hidden = controls.every(control => control.hidden);
    }
    window.Studio?.update(result);
    const available = result.phase === 'available';
    const busy = ['checking', 'downloading', 'restarting'].includes(result.phase);
    if (result.phase !== 'downloading' && result.phase !== 'restarting') installFrom = null;
    document.getElementById('app-update-version').textContent = `앱 v${result.version}`;
    status.textContent = result.phase === 'downloading' ? `${result.message} ${result.progress}%` : result.message;
    if (result.phase === 'store') {
      metadata.textContent = 'Microsoft Store · 라이브러리에서 업데이트 확인';
      button.hidden = true;
      return;
    }
    const mode = result.autoInstallOnStart ? '시작 시 자동 설치' : '새 버전 직접 설치';
    const checked = result.lastChecked ? new Date(result.lastChecked * 1000).toLocaleString('ko-KR') : '확인 대기';
    metadata.textContent = `${mode} · 실행 중 30분마다 확인 · 최근 확인 ${checked}`;
    if (result.automatic && busy) {
      startupStatus.textContent = status.textContent;
      progress.hidden = result.phase !== 'downloading';
      progress.value = result.progress;
      if (!startup.open) startup.showModal();
    } else if (startup.open) {
      startup.close();
    }
    button.disabled = busy;
    button.className = available ? 'primary' : 'secondary';
    button.textContent = available ? `v${result.latest} 업데이트` : '업데이트 확인';
  }

  function schedule() {
    clearTimeout(timer);
    const busy = installFrom || state?.automatic || state?.phase === 'checking';
    if (!['store', 'disabled'].includes(state?.phase)) timer = setTimeout(poll, busy ? 800 : 15_000);
  }

  async function poll() {
    try {
      const response = await fetch('/api/app-update', {signal: AbortSignal.timeout(4000)});
      if (response.ok) show(await response.json());
    } catch {
      if (installFrom) status.textContent = '앱이 다시 시작되면 이 화면을 새로 고칩니다.';
    } finally {
      schedule();
    }
  }

  button.addEventListener('click', async () => {
    clearTimeout(timer);
    const action = state?.phase === 'available' ? 'install' : 'check';
    button.disabled = true;
    if (action === 'install') {
      installFrom = state.version;
      status.textContent = '업데이트를 시작하고 있습니다.';
    }
    try {
      const response = await fetch('/api/app-update', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({action}),
        signal: AbortSignal.timeout(4000),
      });
      if (response.ok) show(await response.json());
      else status.textContent = '업데이트 상태를 다시 확인하고 있습니다.';
    } catch {
      status.textContent = '앱 연결을 다시 확인하고 있습니다.';
    } finally {
      schedule();
    }
  });

  poll();
})();
