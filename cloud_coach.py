"""Batch post-game coaching. Only bounded numeric board summaries go on the wire."""
import json
import re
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
                raise RuntimeError('공용 AI 무료 한도에 도달했습니다. 다음 날 오전 9시(한국 시간) 이후 다시 시도하세요.') from None
            raise RuntimeError('공용 AI 요청이 많습니다. 잠시 후 다시 시도하세요.') from None
        raise RuntimeError('공용 AI 서버가 응답하지 않습니다. 잠시 후 다시 시도하세요.') from None
    except (OSError, URLError, ValueError) as error:
        raise RuntimeError('공용 AI 응답을 확인하지 못했습니다. 연결을 확인한 뒤 다시 시도하세요.') from error


def prepare(stage, start, outcome, front, back, rivals, options, risks, number):
    def center(xs):
        return round(sum(xs)/len(xs)) if xs else -1
    mask = int('후열 분산' in options) + 2 * int('측면 보호' in options)
    row = [int(stage.replace('-', '')) if re.fullmatch('[1-9]-[1-9]', stage) else 0,
           start or 0, {'승리': 1, '패배': -1}.get(outcome, 0), center(front), center(back),
           center(rivals), max(back)-min(back) if back else -1, min(len(back), 15), mask]
    return row, options, risks, number


def complete(reports):
    pending = [(r, r.pop('_coach')) for r in reports if '_coach' in r]
    if not pending:
        return
    picks, focus = predict([info[0] for _, info in pending])
    for i, ((report, (_, options, risks, number)), pick) in enumerate(zip(pending, picks)):
        name = DRILLS[pick[0]]
        if len(pick) == 2:
            report['gear']['priority'] = pick[1]
        action, check = options[name]
        report['factors'] = [dict(captureNumber=number, title=name, explanation=check, confidence='낮음')]
        report['adjustments'] = [dict(action=action, reason='확인할 위험 · ' + risks[name], condition=check)]
        report['coachFocus'] = len(pending) > 1 and i == focus
