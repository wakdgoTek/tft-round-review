'use strict';

(() => {
  const id = '9NLNQMSBPKJ3';
  const top = document.querySelector('.actions .primary');
  const setup = document.querySelector('.download-options .primary');
  const warning = document.querySelector('.download-options small');
  const install = document.querySelector('#install-guide');
  const update = document.querySelector('#update-guide');
  if (!top || !setup || !warning || !install || !update) return;
  const original = [warning, install, update].map(el => el.textContent);
  const setupCopy = setup.cloneNode(true);
  let buttons = [];
  let checking = false;

  function storeButton() {
    const link = document.createElement('a');
    link.href = 'https://get.microsoft.com/installer/download/' + id + '?referrer=appbadge';
    link.className = 'button primary';
    link.textContent = 'Microsoft Store에서 설치';
    const badge = new Image();
    badge.alt = 'Microsoft Store에서 헥스노트 설치';
    badge.width = 180;
    badge.onload = () => {
      link.className = 'store-direct';
      link.replaceChildren(badge);
    };
    badge.src = 'https://get.microsoft.com/images/ko%20dark.svg';
    return link;
  }

  function showStore(ready) {
    if (ready === Boolean(buttons.length)) return;
    if (ready) {
      buttons = [storeButton(), storeButton()];
      top.replaceWith(buttons[0]);
      setup.before(buttons[1]);
      setup.className = 'classic-setup';
      setup.textContent = '기존 Windows 설치 파일 받기 (EXE)';
      warning.textContent = 'GitHub 배포 EXE는 공인 서명이 없습니다. 차단 시 실행을 중단하세요.';
      install.textContent = 'Microsoft 설치 파일을 실행한 뒤 시작 메뉴에서 헥스노트를 여세요. 기존 EXE 사용자는 같은 설치 방식을 유지하면 중복 설치를 피할 수 있어요.';
      update.textContent = '스토어판은 Microsoft Store에서 업데이트를 관리합니다. 기존 EXE 버전은 앱을 열 때 GitHub에서 새 버전을 확인합니다.';
    } else {
      buttons[0].replaceWith(top);
      buttons[1].remove();
      buttons = [];
      setup.className = setupCopy.className;
      setup.replaceChildren(...setupCopy.cloneNode(true).childNodes);
      [warning.textContent, install.textContent, update.textContent] = original;
    }
  }

  async function check() {
    if (checking || document.hidden) return;
    checking = true;
    try {
      const res = await fetch('/api/store-status', { cache: 'no-store', signal: AbortSignal.timeout(5000) });
      const result = res.ok ? await res.json() : null;
      showStore(result?.id === id && result.ready === true && result.state === 'ready');
    } catch {
      showStore(false);
    } finally {
      checking = false;
    }
  }
  check();
  document.addEventListener('visibilitychange', check);
  setInterval(check, 5 * 60 * 1000);
})();
