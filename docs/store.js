'use strict';

// The public product ID and the MSIX package identity are different values.
// Preserve the classic downloads while approval is pending or if the badge fails.
(() => {
  const id = document.querySelector('meta[name="hexnote-store-id"]')?.content.trim();
  if (!/^[A-Z0-9]{12}$/.test(id || '') || id === '000000000000') return;
  const primary = document.querySelector('.actions .primary');
  const setup = document.querySelector('.download-options .primary');
  if (!primary || !setup) return;
  const image = new Image();
  image.alt = 'Microsoft Store에서 헥스노트 설치';
  image.width = 200;
  image.onload = () => {
    const link = document.createElement('a');
    link.href = 'https://get.microsoft.com/installer/download/' + id + '?referrer=appbadge';
    link.className = 'store-direct';
    link.target = '_self';
    link.append(image);
    primary.replaceWith(link);
    setup.before(link.cloneNode(true));
    setup.className = 'classic-setup';
    setup.textContent = '기존 Windows 설치 파일 받기 (EXE)';
    // Keep the beta and security links. The unsigned warning only applies to GitHub.
    const warning = document.querySelector('.download-options small');
    if (warning) warning.textContent = 'GitHub 배포 EXE는 공인 서명이 없습니다. 차단 시 실행을 중단하세요.';
    document.querySelector('#install-guide').textContent =
      'Microsoft 설치 파일을 실행하면 헥스노트 설치가 시작됩니다. 설치 후 시작 메뉴에서 헥스노트를 찾으세요. 기존 EXE 사용자는 같은 설치 방식을 유지하면 중복 설치를 피할 수 있어요.';
    document.querySelector('#update-guide').textContent =
      '스토어판은 Microsoft Store에서 업데이트를 관리합니다. 기존 EXE 버전은 앱을 열 때 GitHub에서 새 버전을 확인합니다.';
  };
  image.src = 'https://get.microsoft.com/images/ko%20dark.svg';
})();
