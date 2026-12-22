'use strict';

(() => {
  const panel = document.getElementById('app-update');
  const button = document.getElementById('app-update-action');
  const status = document.getElementById('app-update-status');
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
    const available = result.phase === 'available';
    const busy = ['checking', 'downloading', 'restarting'].includes(result.phase);
    if (result.phase !== 'downloading' && result.phase !== 'restarting') installFrom = null;
    document.getElementById('app-update-version').textContent = `앱 v${result.version}`;
    status.textContent = result.phase === 'downloading' ? `${result.message} ${result.progress}%` : result.message;
    button.disabled = busy;
    button.className = available ? 'primary' : 'secondary';
    button.textContent = available ? `v${result.latest} 업데이트` : '업데이트 확인';
  }

  function schedule() {
    clearTimeout(timer);
    const busy = installFrom || state?.phase === 'checking';
    if (state?.phase !== 'disabled') timer = setTimeout(poll, busy ? 800 : 15_000);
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
