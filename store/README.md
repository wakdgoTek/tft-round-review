# 헥스노트 Microsoft Store 배포

## 패키지 만들기

Windows x64의 Python 3.12.10, PowerShell 7, Windows SDK를 사용합니다. requirements-build.txt에 고정한 의존성을 설치한 뒤 저장소 루트에서 실행합니다.

```powershell
./Build.ps1
./store/Build-Msix.ps1 -Preview
```

검증용 파일은 `dist/HexNote-PREVIEW-x64.msix`입니다. 테스트 전용 식별자를 사용하므로 스토어에 제출하거나 고객에게 배포하지 않습니다. MakeAppx가 매니페스트를 검사한 뒤 패키지를 다시 풀어 원본 파일 해시와 패키지 ID를 비교합니다. 패키지 설치와 실제 실행은 스토어 테스트 배포에서 추가로 확인합니다.

## 버전별 업데이트

현재 배포 브랜치는 `feature/round-experiment-p0`입니다. 이 워크플로를 포함한 `main`도 같은 규칙을 사용합니다. 정식 배포 시 이전보다 높은 세 자리 버전으로 `VERSION`을 변경해 푸시합니다. 기존의 `vX.Y.Z` 태그 푸시도 인식합니다. 버전 변경과 별도 태그 푸시를 동시에 할 필요는 없습니다. 수동 workflow_dispatch는 공개하지 않습니다.

1. Windows 빌드에서 설치판과 포터블, MSIX를 함께 만듭니다. 앱 주 버전에 1을 더하고 마지막 자리는 0으로 둡니다. 예를 들어 v0.66.0은 1.66.0.0입니다. 네 가지 STORE 변수가 없거나 패키지 검증에 실패하면 정식 릴리스를 만들지 않습니다.
2. 테스트 통과 시 빌드한 커밋에 태그를 붙이고 EXE와 체크섬 등을 GitHub Releases에 게시합니다. 기존 태그를 옮기거나 이미 게시된 같은 버전의 파일을 덮어쓰지 않습니다. MSIX는 Actions의 HexNote-Unsigned-MSIX 아티팩트에만 둡니다.
3. 관리 PC의 Codex 예약 작업이 3시간마다 최신 정식 릴리스와 파트너 센터의 실제 게시 버전을 비교합니다. 진행 중인 제출이나 초안은 보호합니다. 심사 중 릴리스가 여러 개 쌓이면 가장 최신 버전만 준비합니다. 관리 PC와 Codex가 실행 중이고 GitHub CLI와 파트너 센터에 로그인되어 있어야 합니다. 다른 개발 환경에 저장소를 복제해도 이 개인 예약 작업은 복제되지 않습니다.
4. `python -m store.prepare --published 1.65.0.0`의 버전 자리에 실제 게시된 MSIX 버전을 넣습니다. 제출 진행 중이면 `--pending`을 추가합니다. hold와 current는 제출하지 않습니다. ready는 성공한 동일 커밋의 빌드에서 아티팩트 해시, 정식 패키지 ID와 게시자, 버전과 x64, 내장 EXE의 공개 릴리스 해시까지 검증한 상태입니다. 준비 명령 자체는 스토어에 업로드하지 않습니다.
5. 예약 작업은 ready일 때만 Partner Center 제품 9NLNQMSBPKJ3에 해당 패키지와 변경 설명을 제출하고 인증 결과를 확인합니다. 새로운 약관, 본인인증, 반려 등은 사용자 확인을 요청합니다. 관리자 권한을 가진 Microsoft API 키는 GitHub에 저장하지 않습니다. 스토어 사용자에게 적용되는 시점은 Microsoft 심사와 게시 이후입니다.

## 최초 등록 및 수동 복구

1. [Microsoft 개발자 등록](https://storedeveloper.microsoft.com/)을 완료하고 Partner Center에서 무료 Windows 앱 이름을 예약합니다. MSIX 형식을 선택합니다.
2. 제품 ID 화면에서 다음 값을 복사합니다. 공개 워크플로로 빌드하면 패키지의 게시자와 표시 이름이 공개될 수 있습니다. 공개할 준비가 되기 전에는 로컬에서 빌드합니다.

| 로컬 인수 | Actions 변수 | 파트너 센터 값 |
| --- | --- | --- |
| `-Name` | `STORE_IDENTITY` | Package/Identity/Name |
| `-Publisher` | `STORE_PUBLISHER` | Package/Identity/Publisher |
| `-PublisherDisplayName` | `STORE_PUBLISHER_NAME` | Package/Properties/PublisherDisplayName |
| `-DisplayName` | `STORE_APP_NAME` | 예약한 앱 이름 |

3. Windows build and release 워크플로를 수동으로 실행할 때 `store_version`에 이전보다 높은 버전(첫 제출 예시 `1.0.0.0`)을 설정합니다. 앱 내부 VERSION과 독립적으로 관리하며 마지막 숫자는 0으로 둡니다. 비우면 검증용 패키지만 만듭니다.
4. `HexNote-Unsigned-MSIX`에서 정식 ID의 MSIX를 꺼내 Partner Center에 올립니다. 제출 전에 클린 설치, 실행, 이전 EXE 버전과의 중복 실행 방지, 기록 저장 및 다시 열기, WebView2, 오버레이, 앱 제거와 스토어 업데이트 경로를 테스트합니다. 실제 개인정보와 라이선스 고지, 배포 지역, 연령 등급, 콘텐츠 권리를 확인합니다.
5. 스토어판은 Windows 패키지 ID를 감지해 GitHub 업데이트 검사와 파일 교체를 중단합니다. 기존 EXE판 업데이트와 GitHub 릴리스 작업은 별도로 유지합니다.

## 홈페이지 연결

무료 MSIX가 게시되고 한국에서 설치 가능해지면 `docs/index.html`의 `hexnote-store-id`에 실제 12자리 Store ID를 입력합니다. [Microsoft 배지 생성기](https://apps.microsoft.com/badge)에서 한국어, 직접 모드로 만든 URL과 대조한 뒤 사이트를 배포합니다. 배지가 정상 로드되면 상단과 다운로드 섹션에 직접 설치 링크가 표시됩니다. ID를 비우면 기존 다운로드로 돌아갑니다. 웹 설치 파일은 Microsoft에서 제공하며 사용자 환경에 따라 스토어 앱이 열릴 수 있습니다.

[MSIX 수동 패키징](https://learn.microsoft.com/windows/msix/desktop/desktop-to-uwp-manual-conversion) · [웹 설치 안내](https://learn.microsoft.com/windows/apps/distribute-through-store/how-to-use-store-web-installer-for-distribution)
