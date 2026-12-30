'use strict';

(() => {
  const id = '9NLNQMSBPKJ3';
  const links = document.querySelectorAll('[data-installer]');
  const status = document.querySelector('[data-install-status]');
  const version = document.querySelector('[data-store-version]');
  const directVersion = document.querySelector('[data-direct-version]');
  if (!links.length || !status) return;
  let checking = false;

  function showStore(result) {
    const ready = result?.id === id && result.ready === true && result.state === 'ready';
    // The Worker also checks the route on every click, including without JS.
    // Never accept a download URL from a status response.
    for (const link of links) {
      link.href = ready ? 'https://app.hexnote.workers.dev/download/windows'
        : 'https://apps.microsoft.com/detail/' + id + '?hl=ko-KR&gl=KR';
      link.querySelector('[data-label]').textContent = ready ? 'Microsoft 서명판' : 'Microsoft Store에서 보기';
      link.querySelector('.file-type').hidden = !ready;
    }
    const numeric = value => typeof value === 'string' && /^\d{1,5}(\.\d{1,5}){2}$/.test(value);
    if (directVersion) directVersion.textContent = result?.id === id && numeric(result.latestVersion)
      ? '독립판 v' + result.latestVersion : '최신 독립판';
    const known = ready && numeric(result.storeVersion);
    const latest = known && result.upToDate === true && result.latestVersion === result.storeVersion;
    const label = known ? (latest ? '최신' : '스토어') + ' v' + result.storeVersion : 'Microsoft Store 제공';
    if (version) version.textContent = label;
    if (!ready) {
      status.textContent = 'Microsoft 서명판은 현재 공식 스토어 페이지에서 받을 수 있어요.';
      return;
    }
    const info = ['Microsoft 서명 설치 파일'];
    if (known) info.push(label);
    if (known && Number.isSafeInteger(result.downloadBytes) && result.downloadBytes > 0) {
      info.push('앱 약 ' + (result.downloadBytes / 1048576).toFixed(1) + 'MB');
    }
    if (known && numeric(result.latestVersion) && result.latestVersion !== result.storeVersion) {
      info.push('GitHub 공개판 v' + result.latestVersion + '과 버전이 달라요');
    }
    status.textContent = info.join(' · ');
  }

  async function check() {
    if (checking || document.hidden) return;
    checking = true;
    try {
      const res = await fetch('/api/store-status', { cache: 'no-store', signal: AbortSignal.timeout(5000) });
      const result = res.ok ? await res.json() : null;
      showStore(result);
    } catch {
      showStore(null);
    } finally {
      checking = false;
    }
  }
  check();
  document.addEventListener('visibilitychange', check);
  setInterval(check, 5 * 60 * 1000);
})();
