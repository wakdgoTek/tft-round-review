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
3. [GitHub Actions의 Microsoft Store sync](CLOUD.md)가 정식 배포 성공 시와 3시간 간격으로 최신 릴리스와 실제 게시 버전을 비교합니다. 진행 중인 제출이나 초안은 보호합니다. 심사 중 릴리스가 여러 개 쌓이면 가장 최신 버전만 준비합니다. 스토어 제출과 홈페이지 버튼 전환 모두 관리 PC를 꺼도 동작합니다.
4. `python -m store.prepare --published 1.65.0.0`의 버전 자리에 실제 게시된 MSIX 버전을 넣습니다. 제출 진행 중이면 `--pending`을 추가합니다. hold와 current는 제출하지 않습니다. ready는 성공한 동일 커밋의 빌드에서 아티팩트 해시, 정식 패키지 ID와 게시자, 버전과 x64, 내장 EXE의 공개 릴리스 해시까지 검증한 상태입니다. 준비 명령 자체는 스토어에 업로드하지 않습니다.
5. GitHub의 자동 제출은 ready일 때만 제품 9NLNQMSBPKJ3의 패키지를 교체합니다. 설명과 무료 가격, 게시 설정은 유지합니다. Microsoft 인증에는 main 브랜치로 제한한 단기 토큰을 사용합니다. 스토어 사용자에게 적용되는 시점은 Microsoft 심사와 게시 이후입니다.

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

Cloudflare의 app Worker가 5분마다 한국 공개 카탈로그에서 제품 ID, 패키지 이름, 게시자, 제품명, 무료 정식판 여부를 확인합니다. Microsoft 웹 설치 주소가 실행 파일을 반환할 때만 `ready`가 됩니다. 설치 파일을 실행하지 않고 헤더와 첫 두 바이트를 확인합니다. 심사 승인과 실제 설치 가능 시점은 다를 수 있습니다.

[상태 확인](https://app.hexnote.workers.dev/api/store-status)에서 `checkedAt`은 마지막 검사 시각의 유닉스 밀리초입니다. Worker는 공개 상태 한 건만 KV에 덮어씁니다. 저장된 결과는 15분 후 만료되며 Microsoft 관리자 키는 사용하지 않습니다. 사이트는 페이지 로드와 탭 복귀 시, 열린 탭에서 5분마다 결과를 갱신합니다.

같은 예약 작업에서 한국 무료 정식판의 x64 패키지(`packageVersion`)와 GitHub의 최신 정식 릴리스 태그(`latestVersion`)를 비교합니다. 첫 수동 패키지 1.0.0.0은 실제 EXE v0.38.0이고 이후 버전은 `store.prepare.plan`의 규칙을 따릅니다. `storeVersion`은 앱 버전, `downloadBytes`는 카탈로그의 최대 다운로드 크기입니다. 실제 업데이트 크기는 기기마다 달라질 수 있습니다.

두 버전이 일치할 때만 `upToDate`가 true가 됩니다. 심사나 배포 중 버전이 다르면 현재 설치 가능한 버전을 표시합니다. GitHub 오류, 여러 버전의 동시 배포, 만료 등으로 대조할 수 없으면 null입니다. 설치 주소는 항상 같은 제품 ID를 사용합니다. GitHub의 응답은 버전 대조에만 쓰며 설치 경로에 사용하지 않습니다.

상단과 다운로드 영역의 기본 버튼은 [원클릭 설치](https://app.hexnote.workers.dev/download/classic)입니다. 공인 서명 안내를 버튼과 함께 표시하고 최신 정식 릴리스의 `HexNote-Setup.exe`로 연결합니다. 별도 [Microsoft 서명판](https://app.hexnote.workers.dev/download/windows) 버튼은 Worker가 직접 확인하며 `ready`일 때만 Microsoft가 제공하는 스토어판 웹 설치 EXE로 연결합니다. 확인 실패, 상태 만료 시에는 공식 스토어 제품 페이지로 연결합니다. JavaScript가 꺼져 있어도 동일하게 동작합니다. `docs/_redirects`에 서명판 주소를 추가하면 Worker 검사를 거치지 않을 수 있습니다.

독립 설치판은 `/download/classic`, 포터블은 `/download/portable`을 사용합니다. 이 두 파일에는 Microsoft Store 서명이 적용되지 않습니다. 독립 설치판은 v0.80.7부터 설치 진행 상황을 보여 주며 완료 시 앱을 자동으로 엽니다. 무인 설치는 자동 실행을 건너뜁니다. 서명판에서 다른 설치판으로 자동 전환하지 않습니다.

Windows 릴리스의 `verify-launch` 작업은 클린 환경에서 배포할 EXE를 인자 없이 실행해 첫 화면과 설치 파일의 SHA-256을 확인합니다. GitHub의 Windows 11 ARM과 Windows Server x64는 서로 다른 테스트 환경입니다. 이 빌드 검사는 실제 브라우저의 파일 평판 검사를 대신할 수 없습니다. 웹 설치판의 `tests/fresh-store/Check.ps1 -UseExplorer -DirectOnly` 검사는 스토어로의 전환, 수동 설치 또는 시작 메뉴 실행이 필요할 때 실패합니다.

웹사이트 변경 시 `node --test website/store-status.test.mjs tests/store.test.js`로 검사한 뒤 `npx wrangler@4 deploy --config website/wrangler.jsonc`로 정적 파일과 예약 작업을 함께 배포합니다. 정적 파일만 단독으로 다시 배포하면 자동 확인이 중지될 수 있습니다. `catalog-error`, `check-error`, `unverified`가 반복되면 Microsoft 공개 응답의 형식과 등록 정보를 대조합니다. `installer-unavailable`이면 공식 설치 주소가 실제 EXE를 반환하는지 확인합니다.

[MSIX 수동 패키징](https://learn.microsoft.com/windows/msix/desktop/desktop-to-uwp-manual-conversion) · [웹 설치 안내](https://learn.microsoft.com/windows/apps/distribute-through-store/how-to-use-store-web-installer-for-distribution)
