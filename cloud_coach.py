"""Batch post-game coaching. Only bounded numeric board summaries go on the wire."""
import json
import re
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

URL = 'https://hexnote-coach.hexnote.workers.dev/v1/review'
DRILLS = {'A': '전열 조정', 'B': '첫 타깃 확인', 'C': '후열 분산', 'D': '측면 보호'}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError('복기 서버 주소가 변경되었습니다. 앱을 업데이트해 주세요.')


def predict(rows):
    if not rows or len(rows) > 48 or any(len(row) not in (9, 15) or any(
            type(n) is not int or not -9 <= n <= 100 for n in row) for row in rows):
        raise ValueError('복기용 숫자 정보를 확인할 수 없습니다.')
    url = URL.replace('/v1/', '/v2/') if any(len(r) == 15 for r in rows) else URL
    request = Request(url, data=json.dumps(rows, separators=(',', ':')).encode(),
                      headers={'Content-Type': 'application/json', 'User-Agent': 'HexNote/0.10 (+https://app.hexnote.workers.dev/)'})
    try:
        with build_opener(NoRedirect()).open(request, timeout=45) as response:
            data = json.loads(response.read(4096))
        if (not isinstance(data, dict) or not isinstance(data.get('picks'), list)
                or len(data['picks']) != len(rows) or type(data.get('focus')) is not int
                or not 0 <= data['focus'] < len(rows)):
            raise ValueError()
        for pick, row in zip(data['picks'], rows):
            if not isinstance(pick, str) or not pick or pick[0] not in ('AB', 'ABC', 'ABD', 'ABCD')[row[8]]:
                raise ValueError()
            if len(row) == 9 and len(pick) != 1:
                raise ValueError()
            if len(row) == 15 and (len(pick) != 2 or pick[1] not in 'FBCMR'):
                raise ValueError()
        return data['picks'], data['focus']
    except HTTPError as error:
        if error.code == 429:
            if b'capacity' in error.read(512):
                raise RuntimeError('오늘의 온라인 복기 무료 한도에 도달했어요. 내일 오전 9시(한국 시간) 이후 다시 시도하세요.') from None
            raise RuntimeError('복기 요청이 많아요. 잠시 후 다시 시도하세요.') from None
        raise RuntimeError('복기 서버가 응답하지 않아요. 잠시 후 다시 시도하세요.') from None
    except (OSError, URLError, ValueError) as error:
        raise RuntimeError('복기 결과를 받지 못했어요. 연결을 확인한 뒤 다시 시도하세요.') from error


def prepare(stage, start, outcome, front, back, rivals, options, risks, number):
    def center(xs):
        return round(sum(xs)/len(xs)) if xs else -1
    mask = int('후열 분산' in options) + 2 * int('측면 보호' in options)
    row = [int(stage.replace('-', '')) if re.fullmatch('[1-9]-[1-9]', stage) else 0,
           start or 0, {'승리': 1, '패배': -1}.get(outcome, 0), center(front), center(back),
           center(rivals), max(back)-min(back) if back else -1, min(len(back), 15), mask]
    return row, options, risks, number


def contextualize(row, pick, base):
    """Turn an AI drill into a measurable test without assuming a damage log."""
    _, streak, outcome, front, rear, rival, spread, n, _ = row[:9]
    action, check = base
    if pick == 'A' and min(front, rival) >= 0 and abs(front-rival) >= 10:
        direction = '오른쪽' if rival > front else '왼쪽'
        action = f'주 탱커만 {direction}으로 한 칸 옮겨 보세요.'
        check = '상대 중심 쪽으로 이동한 뒤 첫 피격 대상과 후열 첫 시전까지 버티는 시간을 비교하세요.'
    elif pick == 'B' and len(row)==15 and row[10] >= 2 and not row[9]:
        action = '후열 장비를 유지하고 전열 한 명만 먼저 맞게 배치해 보세요.'
        check = '전열 완성템은 화면에서 확인되지 않았습니다. 첫 탱커가 쓰러지기 전 주 딜러의 시전 횟수를 비교하세요.'
    elif pick == 'B' and len(row)==15 and row[9]>=row[10]+3:
        action = '전열의 장비를 유지하고 후열 딜러의 첫 공격 대상을 확인하세요.'
        check = '상대 주 탱커에 오래 묶인다면 딜러를 반대편으로 옮겨 첫 처치 시간을 비교하세요.'
    elif pick == 'C' and n>=2:
        check = f'후열 막대 {n}개가 모였습니다. 간격을 한 칸 늘린 뒤 한 번의 광역기에 맞는 아군 수를 비교하세요.'
    elif pick == 'D' and rear >= 0:
        check = ('왼쪽' if rear<50 else '오른쪽')+' 후열이 먼저 공격받는다면 보호 기물을 한 칸 붙이고 첫 시전까지 생존하는지 확인하세요.'
    if streak>=2 and outcome==-1:
        check += f' {streak}연승이 끊긴 교전이므로 같은 장비에서 배치만 먼저 비교하세요.'
    elif streak<=-2 and outcome==-1:
        check += ' 연패가 이어졌다면 리롤 전후에 실제로 줄일 수 있는 잔존 적 수와 이자 손실을 비교하세요.'
    return action, check


def complete(reports):
    pending = [(r, r.pop('_coach')) for r in reports if '_coach' in r]
    if not pending:
        return
    picks, focus = predict([info[0] for _, info in pending])
    for i, ((report, (signals, options, risks, number)), pick) in enumerate(zip(pending, picks)):
        name = DRILLS[pick[0]]
        if len(pick) == 2:
            report['gear']['priority'] = pick[1]
        action, check = contextualize(signals, pick[0], options[name])
        report['factors'] = [dict(captureNumber=number, title=name, explanation=check, confidence='낮음')]
        fact = ''
        if len(signals) == 15:
            fact = f'확인된 완성템 전열 {signals[9]}개 · 후열 {signals[10]}개 / '
        report['adjustments'] = [dict(action=action, reason=fact+'확인할 위험 · ' + risks[name], condition=check)]
        report['coachFocus'] = len(pending) > 1 and i == focus


def finish_recording(reports, *, volatile_auto):
    """Keep the already measured fight if the optional online drill is unavailable."""
    if not volatile_auto:
        complete(reports)
        return reports
    # complete consumes _coach and assigns gear priorities. Keep both
    # untouched on the source until the whole response has been applied.
    online = [dict(report) for report in reports]
    for report in online:
        if isinstance(report.get('gear'), dict):
            report['gear'] = dict(report['gear'])
    try:
        complete(online)
        return online
    except (RuntimeError, ValueError, OSError, HTTPException):
        # The next recording replaces these frames. No second request,
        # model invocation, or additional image pass is needed.
        pass
    for report in reports:
        pending = report.pop('_coach', None)
        if not pending:
            continue
        _, options, risks, number = pending
        name = next(reversed(options))  # Same deterministic choice as board_review(builtin=True).
        action, check = options[name]
        report.update(
            analysisProvider='local', builtin=True, analysisModel='배치 규칙 · 온라인 코칭 이용 불가',
            coachFocus=False,
            factors=[dict(captureNumber=number, title=name, explanation=check, confidence='낮음')],
            adjustments=[dict(action=action, reason='확인할 위험 · ' + risks[name], condition=check)])
    return reports
