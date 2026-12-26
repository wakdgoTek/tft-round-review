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

생성 명령은 Wrangler로 직접 연결한다. 중간에 출력, 복사, 파일 저장을 하지 않는다. Windows 현재 계정으로 보호한 키는 %LOCALAPPDATA%\HexNoteAdmin\access.dpapi에 있다. 이 폴더를 공유하거나 앱에 포함하지 않는다. dashboard.py와 dashboard.html만 함께 별도 복사해 바로 가기로 실행할 수 있다. 실행할 때마다 beta.html 한 개를 덮어쓴다. 브라우저 새로고침은 로컬 사본을 다시 읽는다. 같은 Windows 계정을 쓰는 사용자는 이 사본과 조회 권한에 접근할 수 있다.

키 유실 또는 노출 시 기존 비밀 값을 서버에서 폐기하고 관리 PC의 기존 키 파일을 분리한 다음 처음부터 다시 연결한다. 관리자 키가 없으면 조회와 제출이 모두 중지된다. 정책 변경으로 수집 항목을 늘릴 때는 새 버전으로 다시 동의를 받는다.
