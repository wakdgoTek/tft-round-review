# 헥스노트 스토어 자동 제출

기본 브랜치 main의 Microsoft Store sync 워크플로가 정식 Windows 배포 성공 시와 3시간 간격으로 실행됩니다. Microsoft 측 로그인과 연결이 끝나기 전에는 실제 제출을 차단합니다. GitHub에서 테스트할 때 Actions → Microsoft Store sync → Run workflow의 verify는 실제 최신판 파일을 대조합니다. check는 Microsoft API를 읽기 전용으로 호출합니다. 수동 실행은 심사에 제출하지 않습니다.

## 연결 순서

1. Partner Center에서 첫 제출을 완료하고 Microsoft Entra ID Free 테넌트를 연결합니다. 배포용 앱 등록을 별도로 만들고 파트너 센터에서 필요한 제출 권한을 설정합니다. Microsoft의 권한 범위를 확인하고 소유자 동의 후에만 위임합니다.
2. Entra 앱 등록의 페더레이션 자격 증명에서 GitHub Actions 발급자 https://token.actions.githubusercontent.com 과 대상 api://AzureADTokenExchange 를 지정합니다. 주체는 이 저장소의 main 브랜치만 허용합니다. 저장소의 실제 불변 주체 형식을 확인합니다. 개인 비밀번호·인증 코드·장기 클라이언트 비밀은 저장소에 넣지 않습니다.
3. GitHub Actions 변수 STORE_TENANT_ID와 STORE_CLIENT_ID에 디렉터리 ID와 앱의 클라이언트 ID를 지정합니다. 정식 빌드에 사용하는 STORE_IDENTITY, STORE_PUBLISHER, STORE_PUBLISHER_NAME, STORE_APP_NAME을 유지합니다. verify와 check를 차례로 실행하고 접근과 제품 일치를 확인합니다.
4. 연결 확인 후 관리 PC의 중복 제출을 끄고 STORE_AUTO_SUBMIT을 1로 지정합니다. 긴급 중단하려면 이 변수를 제거하고 진행 중인 워크플로 상태도 확인합니다. 이 변경으로 이미 심사 중인 버전이 취소되지는 않습니다.

## 동작 및 복구

- 자동 실행은 Windows build and release의 push 성공 이벤트와 3시간 간격의 예약으로 시작합니다. 배포용 브랜치에서 VERSION을 변경하거나 정식 버전 태그를 푸시하면 됩니다. 임의로 올린 EXE만으로는 제출할 수 없습니다.
- 첫 심사 중 check를 실행하면 현재 심사 패키지 정보와 최신 공식 빌드를 읽고 새 버전이 있을 때 임시 폴더에서 패키지 교체와 ZIP 검증을 수행합니다. 이 과정에서 Microsoft에 초안을 만들거나 업로드하지 않습니다. 예약 실행은 심사 중에 상태만 확인합니다.
- 기본 가격 Free를 확인하고 지역별 기본값, 무료, 미판매만 허용합니다. 유료 가격이나 알 수 없는 설정은 제출 전에 중단합니다. 지원되는 현재 가격 정책과 대상 지역을 유지합니다.
- Microsoft가 패키지 정보를 저장한 뒤 초안을 다시 읽어 검증합니다. 계정에서 사용할 수 있는 유료 가격 등급 범위를 나타내는 `isAdvancedPricingModel`만 불리언 값 변화가 허용됩니다. 실제 가격, 시장별 설정, 평가판, 할인 및 알 수 없는 가격 필드는 그대로여야 합니다.
- 업로드 전과 심사 요청 직전에 제품, 게시본, 초안, 공개 릴리스와 파일의 일치 여부를 확인합니다. 파일 다운로드 횟수는 비교에서 제외합니다. 기존 패키지 1건을 교체하고 검증한 새 x64 MSIX 1건만 추가할 수 있습니다.
- 자동 제출이 중단되면 main에서 `check`를 실행합니다. `PendingCommit`에서는 초안과 게시본을 비교하고 배포 파일을 오프라인에서 검증합니다. 이 결과가 성공해도 심사 제출을 뜻하지 않습니다. 액세스 토큰과 업로드 주소는 기록하지 않습니다.

- 처음 등록한 제품 9NLNQMSBPKJ3의 게시가 완료돼야 합니다. 기존 무료 가격과 즉시 게시 정책을 유지하며 단일 x64 MSIX만 교체합니다. 계정 정보, 가격, 등급 및 소개 내용은 자동으로 바꾸지 않습니다.
- 승인 대기 중에는 다음 주기에 다시 확인합니다. 대기하던 릴리스가 여러 개면 가장 최신 정식판만 처리합니다. GitHub의 최신 공개 EXE와 MSIX 내 EXE 해시가 다르거나 ID가 다르면 제출하지 않습니다.
- 반려, 처리 오류, 기존 초안, 업로드 실패가 발생하면 해당 제출을 덮어쓰지 않습니다. API로 만든 초안은 제출 ID를 먼저 대조하고 같은 API로 복구합니다. 다른 사람의 초안을 취소하지 않습니다.
- 신뢰할 수 있는 관리자만 main 및 배포 브랜치, 태그, GitHub Actions를 수정할 수 있게 유지합니다. Microsoft 토큰을 받는 작업에서는 빌드 산출물을 실행하지 않습니다.
- 공개 저장소의 예약 실행은 장기 비활성 시 중지될 수 있습니다. 다음 정식 배포 성공 이벤트도 동기화를 시작합니다. 자동 제출에는 스토어 자체 인증 시간이 추가됩니다.

[Microsoft Store 제출 API](https://learn.microsoft.com/windows/uwp/monetize/manage-app-submissions) · [GitHub OIDC](https://docs.github.com/actions/reference/security/oidc)
