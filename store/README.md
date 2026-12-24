# 헥스노트 Microsoft Store 배포

## 패키지 만들기

Windows x64의 Python 3.12.10, PowerShell 7, Windows SDK를 사용합니다. requirements-build.txt에 고정한 의존성을 설치한 뒤 저장소 루트에서 실행합니다.

```powershell
./Build.ps1
./store/Build-Msix.ps1 -Preview
```

검증용 파일은 `dist/HexNote-PREVIEW-x64.msix`입니다. 테스트 전용 식별자를 사용하므로 스토어에 제출하거나 고객에게 배포하지 않습니다. MakeAppx가 매니페스트를 검사한 뒤 패키지를 다시 풀어 원본 파일 해시와 패키지 ID를 비교합니다. 패키지 설치와 실제 실행은 스토어 테스트 배포에서 추가로 확인합니다.

## 버전별 업데이트

네 가지 STORE 변수를 등록한 저장소에서는 정식 버전 태그를 올릴 때 EXE와 함께 심사용 MSIX를 만듭니다. 앱 버전의 주 버전에 1을 더하고 마지막 자리를 0으로 유지합니다. 예를 들어 v0.39.0은 1.39.0.0입니다. 첫 제출본 1.0.0.0 이후에는 이 규칙으로 버전을 올립니다. 수동 빌드에는 기존의 패키지 버전 입력란을 사용합니다.

GitHub Actions에서 성공한 태그의 HexNote-Unsigned-MSIX 아티팩트를 받아 Partner Center에서 업데이트를 제출합니다. 진행 중인 심사가 있으면 완료된 뒤 제출합니다. 웹사이트는 최신 정식 릴리스의 설치 파일과 화면 예시를 사용합니다. 서명 전 MSIX는 일반 다운로드에 포함하지 않습니다.

## 심사 제출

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
