# 베타 집계 운영

기본 설치본에서는 참여하지 않는다. 동의를 켠 뒤 시작한 경기만 대상이며 전송은 최대 한 번 시도한다. 네트워크 실패나 앱 종료 시 재시도 큐를 만들지 않는다. 기물 수정 이벤트는 최초 한 번만 시도한다. 식별률은 감지한 기물 위치에 이름을 붙인 비율이다. 실제 정답을 대조한 정확도, 이용자 수, 유료 지표로 쓰지 않는다.

서버는 HTTPS 요청당 최대 512바이트의 정수 배열과 버전만 받는다. IP별 요청 한도 외에 UTC 하루 500건으로 전체 베타 합계를 제한한다. 14일 뒤 일별 통계를 삭제한다. 공개 제출 API의 동의 헤더는 정상 앱의 참여 표시이며 앱 자체의 진위를 보증하지 않는다. 요청이 거절되어도 Cloudflare의 요청 쿼터는 소비된다. 무료 플랜을 유지하고 계정 전체의 사용량을 확인한다.

## 관리자 설정

Windows 관리자 PC에서 Python 3.12와 인증된 Wrangler를 이용한다. 새 환경에서만 아래 명령을 사용한다. Worker 비밀 값을 교체하면 이전 PC의 조회 권한이 사라진다. 서버 주소는 dashboard.py의 HOST를 확인한다.

```powershell
python insights_service/dashboard.py --init | wrangler secret put BETA_ADMIN --config insights_service/wrangler.jsonc
wrangler deploy --config insights_service/wrangler.jsonc
python insights_service/dashboard.py --check
pythonw insights_service/dashboard.py
```

생성 명령은 Wrangler로 직접 연결한다. 중간에 출력, 복사, 파일 저장을 하지 않는다. Windows 현재 계정으로 보호한 키는 %LOCALAPPDATA%\HexNoteAdmin\access.dpapi에 있다. 이 폴더를 공유하거나 앱에 포함하지 않는다. dashboard.py와 dashboard.html만 함께 별도 복사해 바로 가기로 실행할 수 있다. 관리자 페이지는 매번 임의 주소의 로컬 서버에서 열립니다. 진단 화면을 파일로 내보내지 않고, 페이지를 닫거나 비활성 상태로 두면 마지막 조회로부터 20분 후 서버가 종료됩니다. 같은 Windows 계정을 사용하는 사람은 조회 권한을 공유하므로 다른 사람과 Windows 계정을 공유하지 마세요.

## 계정별 진단 · 0.74

계정별 진단은 별도 동의이며 익명 통계와 합치지 않습니다. 관리자 PC 초기 설정 시 계정 보관함 Worker에 읽기 검증값을 등록합니다. 기존 계정의 DPAPI 파일을 새로 만들 필요가 없습니다.

```powershell
python insights_service/dashboard.py --accounts-verifier | wrangler secret put ACCOUNTS_SHA256 --config vault_service/wrangler.jsonc
python insights_service/dashboard.py --check
```

계정별 진단 탭은 화면을 보는 동안 1분마다 새로 읽습니다. 익명 통계 탭은 페이지를 연 시점의 합계입니다. 계정별 게임의 분모가 다르므로 구간별 감지 수 합계에 대한 식별 수 합계의 비율을 사용합니다. IP, Google 이메일, 사진, 원문 로그는 조회하지 않습니다.



키 유실 또는 노출 시 기존 비밀 값을 서버에서 폐기하고 관리 PC의 기존 키 파일을 분리한 다음 처음부터 다시 연결한다. 관리자 키가 없으면 조회와 제출이 모두 중지된다. 정책 변경으로 수집 항목을 늘릴 때는 새 버전으로 다시 동의를 받는다.
