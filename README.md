# 헥스노트 · HexNote

완료한 TFT 경기의 스크린샷을 라운드별로 분석하고, 기물과 배치를 바꿔 모의전투를 비교하는 윈도우용 로컬 앱입니다.

[헥스노트 웹사이트에서 앱 화면과 다운로드 보기](https://app.hexnote.workers.dev/)

## 실행

1. Windows x64에서는 설치 EXE를 한 번 실행합니다. 설치가 끝나면 바탕화면이나 시작 메뉴에서 **헥스노트**를 엽니다. [최신 Windows 설치 파일 다운로드](https://github.com/wakdgoTek/tft-round-review/releases/latest/download/TFT-Round-Review-Setup.exe)
2. 앱 창에서 **예시 분석 보기**를 눌러 두 진영의 배치와 결과 화면을 확인할 수 있습니다.
3. 실제 캡처를 분석하려면 **OpenAI API 설정**에서 API 키를 입력합니다. `OPENAI_API_KEY` 환경 변수를 사용할 수도 있습니다. API 호출에는 별도 API 사용 요금이 적용됩니다.
4. 같은 라운드의 PNG, JPG, WebP 캡처를 최대 세 장 추가하고 각 캡처 시점을 선택한 뒤 **라운드 분석**을 누릅니다. 가능한 경우 양쪽 기물이 보이는 전투 시작 화면과 결과 화면을 함께 올리세요.
5. 다른 라운드도 같은 방식으로 추가한 뒤 **저장된 라운드**에서 이전 배치와 분석을 다시 엽니다. 경기 이름, 패치, 덱 후보는 다음 라운드 입력에도 유지됩니다.

앱 창을 닫으면 서버와 미니 오버레이도 종료됩니다. 앱 창은 Windows의 WebView2를 사용합니다. WebView2를 초기화하지 못하면 기본 브라우저로 열립니다. 예전에 브라우저에 저장한 수동 복기는 앱 메뉴의 **브라우저에서 열기**에서 같은 브라우저를 사용해 확인할 수 있습니다. 자동 경기 기록과 기물 데이터 파일은 기존 위치에 둡니다.

설치 없이 실행하려면 [최신 휴대용 EXE](https://github.com/wakdgoTek/tft-round-review/releases/latest/download/TFT-Round-Review.exe)를 사용하세요. 소스에서 Windows용 로컬 서버를 실행할 때는 Python 3.10 이상과 `Start.cmd`를 사용할 수 있습니다. 기본 주소는 `http://127.0.0.1:8746/`입니다. 현재 EXE는 별도 코드 서명 없이 배포합니다.

### 앱 자동 업데이트

설치한 앱은 열 때 [GitHub의 최신 정식 릴리스](https://github.com/wakdgoTek/tft-round-review/releases/latest)를 확인합니다. 새 버전이 있으면 진행률을 보여주고, 크기와 SHA-256 및 새 EXE의 실행 여부를 확인한 뒤 설치 폴더의 실행 파일을 교체하고 앱을 다시 엽니다. 바탕화면 아이콘과 저장 데이터는 계속 사용할 수 있습니다. 실행 중 발견한 업데이트는 앱에서 버튼을 눌러 적용하거나 다음 실행 때 자동으로 적용할 수 있습니다.

앱 화면 상단에서 설치된 버전, 시작 시 자동 설치 여부와 최근 확인 시간을 볼 수 있습니다. 실행 중에는 30분 간격으로 새 버전을 확인합니다. 휴대용 EXE는 앱의 업데이트 버튼으로 교체할 수 있으며, EXE가 들어 있는 폴더에 쓰기 권한이 필요합니다.

## 덱 연구실과 패치 갱신

- **덱 연구실 → 예시 배치 → 모의전투 20회**로 시작할 수 있습니다. 기물 검색에서 실제 이름을 고르면 저장된 1성 기본 능력치와 별 등급별 스킬 수치가 표시됩니다. 캡처 복기에서 **이 배치를 연구실에서 열기**로 이동할 수도 있습니다. 불확실한 기물과 별 등급은 해당 칸에서 확정한 뒤 실행하세요.
- **현재 결과를 기준으로 저장**하고 배치나 별 등급을 바꿔 다시 실행하면 같은 난수 시드를 사용한 결과를 비교할 수 있습니다. 표본이 적으며 출력은 선택한 모델의 비교 결과입니다. 기본 공격, 단순한 이동·타깃, 방어력·마법 저항력, 마나와 스킬의 첫 단일 피해·보호막만 모델링합니다. 연사, 범위, 패시브, 회복, 변신, 아이템, 증강, 특성은 별도로 구현되어 있지 않습니다. 정상적인 기본 공격이 없는 기물이나 특수한 마나 규칙이 있는 기물의 결과는 특히 제한적입니다.
- 세트 19의 기물 94개를 Data Dragon 한국어 이름 및 ID와 수치 제공처의 레코드로 대조했습니다. 일부 스킬 값은 원본의 한국어가 준비되지 않아 이름이 영어로 표시되거나, 게임 고유 효과가 수치 목록에 나타나지 않을 수 있습니다. 캡처 복기와 도감 조회는 별개입니다. 모델이 화면에서 이름·별을 확신할 수 없으면 연구실에서 직접 고를 수 있습니다.
- 앱을 사용하는 동안 최대 6시간 간격으로 Riot의 패치 노트와 데이터 제공처를 확인합니다. **패치 확인 및 갱신**으로 즉시 확인할 수 있습니다. 같은 패치 문서의 중간 패치 개정도 감지합니다. 패치 노트에 먼저 발표된 수치는 제공처의 갱신을 기다리며, 그동안 마지막 유효 데이터로 실행됩니다. 데이터가 바뀌면 이전 조회본과의 차이를 보여줍니다. 패치 노트의 원문은 화면의 링크에서 열 수 있습니다.
- 기물 데이터 확인과 모의전투에는 OpenAI API 키가 필요하지 않습니다. 패치 확인과 초상화 표시에는 인터넷 연결을 사용합니다.
- 보드의 초상화를 끌어 기물을 옮기거나 두 기물의 자리를 바꿀 수 있습니다. 기물 검색 결과의 초상화를 보드로 끌어 새 기물을 놓으세요. 키보드와 터치에서는 보드 칸을 선택한 뒤 초상화를 누를 수 있습니다.
- 현재 아이템 도감에는 183개 항목이 있습니다. 기물마다 장착형 아이템을 최대 3개 장착할 수 있습니다. 모의전투는 아이템의 체력, 공격력, 공격 속도, 방어력, 마법 저항력, 마나 재생 같은 고정 수치를 반영합니다. 초상화와 아이템 아이콘은 Riot CDN에서 표시합니다.

## 데이터와 분석 범위

- 등록한 캡처에서 확인되는 기물의 위치를 4×7 보드로 재구성합니다. 양쪽 모두 1열이 최전열이고 열 안의 칸은 첨부 화면의 왼쪽부터 셉니다. 확인하기 어려운 위치는 빗금으로 표시합니다.
- 승패 요인, 덱 전환, 골드 선택지와 다음 라운드에 적용할 조언은 당시 입력과 캡처에 근거합니다. 같은 패치의 티어덱 표본을 캐시에 저장한 경우 자동 복기의 비교 후보에도 사용합니다. 수동 복기에서는 비교할 덱을 후보란에 직접 적을 수 있습니다.
- 직접 첨부한 캡처와 API 키는 디스크에 저장하지 않습니다. 분석 시 첨부 이미지와 복기 내용이 OpenAI API로 전송되며 앱은 Responses API에 `store: false`를 지정합니다. 수동 분석 결과는 브라우저의 로컬 저장소에 남습니다.

## 자동 경기 기록

- Windows EXE에서 **TFT 게임 창 자동 기록**을 켜고 앱을 열어 두면 TFT 독립 클라이언트의 경기 캡처가 목록에 나타납니다. 게임 창이 닫힌 뒤 재연결이 없으면 **완료**로 표시합니다. 같은 게임 창이 유지된 상태에서 앱을 다시 실행하면 기존 기록에 이어 저장합니다.
- 화면 상단의 라운드와 카운트다운을 Windows OCR로 읽어 전투 전, 전환 전후, 구간 후반의 캡처를 남깁니다. 번호를 읽지 못한 화면은 시간 구간에 저장합니다. 복기에서 원본 캡처를 확인할 수 있으며, AI가 확인한 각 진영의 시작 배치는 4×7 보드에 표시합니다.
- **경기 종료 후 라운드 자동 분석**을 켜고 OpenAI API 키를 입력하면, 인식한 모든 라운드를 차례대로 분석합니다. 라운드에 따라 OpenAI API 요금이 발생합니다. **이 PC에 키 저장**을 선택하면 앱을 다시 실행할 때 Windows 자격 증명 관리자에서 키를 불러옵니다. `OPENAI_API_KEY` 환경 변수도 지원합니다.
- 이전 기록이나 중단된 기록도 **남은 라운드 AI 분석** 또는 **이 라운드 AI 분석**으로 복기할 수 있습니다. 시간 구간은 하나씩 분석할 수 있습니다. 분석에 실패한 경우 오류를 보여 주고 같은 위치에서 재시도할 수 있습니다.
- 자동 캡처와 분석 결과는 `%LOCALAPPDATA%\TftRoundReview\recordings`에 저장됩니다. 경기 중 앱이 먼저 종료되거나 캡처가 끊긴 경우에도 **중단됨** 기록에서 저장된 구간을 다시 열 수 있습니다.

## 전적, 티어덱과 미니 오버레이

- **전적·메타**에서 Riot ID와 서버를 입력하면 완료된 최근 20경기를 조회합니다. 선택한 패치의 평균 순위, 상위 4위 비율, 1위 비율과 순위 분포를 볼 수 있습니다. API 키는 입력창이나 `RIOT_API_KEY` 환경 변수를 사용합니다. 개발용 키에는 유효 기간과 호출 한도가 있습니다.
- 경기를 선택하면 최종 조합과 경기 수치가 즉시 표시됩니다. OpenAI API 키가 있으면 경기 복기 요청도 함께 시작하며, 생성된 복기는 로컬에 저장해 다음 조회 때 다시 사용합니다. **내 계정으로 검색하고 로컬 경기 기록 연결**을 선택한 경우에만 패치와 시간이 유일하게 맞는 앱 기록을 연결합니다. 공식 전적의 최종 조합에는 실제 라운드 배치가 들어 있지 않습니다.
- **랭크 표본 갱신**은 선택한 서버 챌린저의 최근 랭크 경기를 최대 28판 가져와 패치별로 묶습니다. 티어와 지표는 그 표본의 종료 보드로 계산하며, 표본이 적은 덱에는 그 상태를 표시합니다. **연구실로 불러오기**를 누르면 연구용 위치에 기물과 확인된 아이템이 채워집니다. 표본을 불러오기 전에도 연구 예시 덱을 사용할 수 있습니다.
- 실행 창의 **미니 덱 오버레이**를 켜면 앱을 최소화하거나 TFT를 플레이할 때 작은 왕관이 뜹니다. 끌어서 옮기거나 클릭해 덱 가이드를 열 수 있습니다. 화살표로 덱을 넘기고 육각 보드의 기물을 누르면 이름·코스트·장비가 표시됩니다. 설치 파일에 포함된 세트의 초상화는 오프라인에서도 표시됩니다. 덱 카드의 **오버레이에 고정**은 다음 경기용 가이드를 저장합니다. 게임 위에 표시할 때는 창 모드나 테두리 없는 창 모드를 사용하세요.

## 수정할 때

- `app.py` — 로컬 API, 입력 검증, 모델 요청과 분석 결과 스키마. 모델의 기본값은 `gpt-5.4-mini`이며 `TFT_REVIEW_MODEL`로 바꿀 수 있습니다.
- `catalog.py`와 `catalog.json` — 원본 기물 카탈로그 수집, 정규화, 스냅샷과 패치 확인. Windows에서 갱신한 기물 데이터는 `%LOCALAPPDATA%\TftRoundReview\catalog.local.json`에 저장됩니다.
- `battle.js`와 `lab.js` — 모의전투 계산과 덱 연구실 화면. 새로운 능력 효과를 모델링할 때 데이터의 숫자와 게임 규칙 근사는 분리해서 변경할 수 있습니다.
- `index.html`과 `style.css` — 입력 화면과 반응형 레이아웃, 배치 보드 스타일.
- `ui.js` — 캡처 및 라운드 기록 관리, 결과 표시. 보드 데이터는 줄 1–4, 칸 1–7을 사용합니다.
- `demo.json` — 호출 없이 렌더링을 확인할 수 있는 가상 예시.

## Windows 빌드 및 배포

Windows x64에서 Python 3.12.10으로 다음 명령을 실행합니다.

```powershell
python -m pip install -r requirements-build.txt
.\Build.ps1
# Inno Setup 6이 설치된 경우
.\Build.ps1 -Installer
```

`dist/`에 EXE, `SHA256SUMS.txt`, 런타임 라이선스가 생성됩니다. `Build.ps1`은 EXE를 실행해 임베드된 화면 파일, 로컬 서버, 예시 데이터와 기물 도감을 확인한 뒤 체크섬을 기록합니다.

GitHub의 **Actions → Windows build and release → Run workflow**에서 Windows 빌드를 실행할 수 있습니다. 정식 배포는 `VERSION`을 올린 커밋과 같은 버전의 태그를 푸시하면 시작됩니다. 테스트, 설치와 바로가기 확인, EXE 실행 확인, 체크섬 검증이 끝나면 설치 EXE와 휴대용 EXE를 GitHub Releases에 공개합니다. 예를 들어 `VERSION`이 `0.6.2`이면 다음 명령을 사용합니다.

```powershell
git tag v0.6.2
git push --atomic origin main v0.6.2
```

GitHub 토큰과 OpenAI API 키는 소스나 빌드에 포함되지 않습니다.

## 공용 전적과 자동 티어덱 서버

[제품 웹사이트](https://app.hexnote.workers.dev/)에서 Windows 설치 파일과 예시 실행 방법을 확인할 수 있습니다. 기존 신청서에 제출한 [심사용 주소](https://wakdgotek.github.io/tft-round-review/)도 접근할 수 있습니다. Riot 운영 신청의 심사 상태는 [Riot 개발자 포털](https://developer.riotgames.com/app/928224/info)에서 확인할 수 있습니다.

Cloudflare Workers에 웹사이트를 업데이트하려면 `npx wrangler@4 deploy --config website/wrangler.jsonc`를 실행합니다.

Cloudflare Workers Free에서 Riot ID와 서버를 받아 최근 10경기 중 완료된 일반·랭크 전적을 조회합니다. GitHub Actions는 공개 저장소의 표준 Linux 실행기에서 매시간 17분에 랭크 데이터를 수집하고, Cloudflare KV에 게시합니다. 이 구성은 운영자의 PC가 꺼져 있어도 동작합니다. 조회와 저장은 무료 한도를 따르며, 공개 저장소가 60일간 비활성 상태면 GitHub가 예약 실행을 중지할 수 있습니다. [Cloudflare 무료 한도](https://developers.cloudflare.com/workers/platform/pricing/) · [GitHub Actions 요금](https://docs.github.com/en/actions/concepts/billing-and-usage) · [GitHub 예약 실행](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

수집기는 기본적으로 한국·북미·서유럽의 챌린저·그랜드마스터·마스터 래더를 출발점으로 삼습니다. 경기 중복을 제거하고 서버와 패치별로 최대 1,200경기의 최종 보드로 덱별 평균 등수와 순방률을 계산합니다. 집계용 보드 자료는 최대 21일 보관하고 최근 여섯 패치의 집계표를 저장합니다. 다음 실행에는 직전 실행의 데이터베이스를 이어서 사용합니다.

### 무료 구성 배포

1. Cloudflare 계정의 Workers Free에서 KV 네임스페이스와 `workers.dev` 주소를 준비합니다. `free_service/wrangler.jsonc`의 `TFT_META`에 네임스페이스 ID를 설정합니다.
2. Riot에서 승인한 범위에 맞게 Worker 설정의 `TFT_PUBLIC_HISTORY_APPROVED`, `TFT_SHARED_TIERS_APPROVED`를 켭니다. 공개 전적에 Riot 로그인이 필요하다는 조건이 있으면 해당 흐름을 연결한 뒤 검색을 켭니다. `npx wrangler@4 deploy --config free_service/wrangler.jsonc`로 배포하고 Riot 운영 키는 `npx wrangler@4 secret put TFT_RIOT_PRODUCTION_KEY --config free_service/wrangler.jsonc`로 저장합니다.
3. GitHub Actions 변수에 `CLOUDFLARE_ACCOUNT_ID`, `TFT_META_NAMESPACE_ID`를 설정합니다. 운영 키 `TFT_RIOT_PRODUCTION_KEY`와 해당 Cloudflare 계정의 KV 편집용 `CLOUDFLARE_KV_TOKEN`은 Actions 비밀로 저장합니다. 수집 승인 후 변수 `TFT_SHARED_TIERS_APPROVED=1`을 설정하고 **Actions → Refresh shared TFT tiers → Run workflow**에서 첫 집계를 실행합니다. 서버를 변경하려면 Worker와 Actions에서 `TFT_TIER_PLATFORMS`를 같은 값으로 설정합니다.
4. 첫 집계를 실행하고 예약 실행으로 같은 서버의 집계 시각이 갱신되는지 확인합니다. 승인된 서버를 앱의 기본 주소로 지정하기 전에 `python -m free_service.check_live --url https://공용서버주소`로 키 없는 전적 검색과 최신 티어덱을 검사합니다. 검사용 Riot ID는 `TFT_RELEASE_TEST_RIOT_ID` 환경 변수로 전달합니다. 공용 주소를 기본값으로 설정한 Windows 릴리스는 같은 이름의 GitHub Actions 비밀을 사용해 이 검사를 통과한 뒤 게시됩니다.

`public_service.py`, `Dockerfile`, `render.yaml`은 Docker 배포에도 사용할 수 있습니다. Render에서 해당 서비스를 만들면 요금이 발생합니다. 다른 호스트에서 사이트 소유권을 확인할 때는 필요에 따라 `RIOT_SITE_VERIFICATION`을 그 서버에 설정합니다.

Riot 자격 증명 없이 로컬에서 서버 테스트를 실행할 수 있습니다.

```powershell
python -m pip install -r requirements-service.txt
python -m unittest discover -s tests_service
node --test free_service/worker.test.mjs
```
