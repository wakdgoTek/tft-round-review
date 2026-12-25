"""Opt-in completed-lobby counters. No screenshots, account fields or match IDs."""
from collections import Counter
from http.client import HTTPSConnection
import json
from pathlib import Path
import threading
import time


HOST = 'hexnote-insights.hexnote.workers.dev'
PATH = '/v1/study/19.2'
PATCH = '19.2'
ALIASES = {'DA_Ahri19': 'DA_19_Ahri', 'DA_SeraphineIndie19': 'DA_Seraphine19_Indie',
           'DA_SeraphineRisingStar19': 'DA_Seraphine19_Indie', 'DA_SeraphineSuperstar19': 'DA_Seraphine19_Indie'}


def summarize(result, catalog, items):
    # The versioned wire dictionary is frozen with the shipped catalog.
    stats = result['statsBlock']
    players = stats['players']
    queue = result['queueId']
    if (catalog['patchAtSync'] != PATCH or result['gameMode'] != 'TFT'
            or stats['setCoreName'] != 'TFTSet19'
            or (queue,result['queueType']) not in ((1090,'NORMAL_TFT'),(1100,'RANKED_TFT'))
            or len(players)!=8 or {p['ffaStanding'] for p in players} != set(range(1,9))):
        return None
    ids = sorted({u['id'] for u in catalog['units']})
    gear = sorted({i['id'] for i in items})
    if len(ids)!=94 or len(gear)!=183:
        return None
    counters = Counter()
    for p in players:
        rank = p['ffaStanding']
        if type(rank) is not int or not 3<=len(p['boardPieces'])<=16:
            return None
        roster = {}
        for piece in p['boardPieces']:
            names = [piece.get(k) for k in ('championName','endOfGameAlias')]
            uid = next((ALIASES.get(n,n) for n in names if ALIASES.get(n,n) in ids),None)
            stars = piece.get('starLevel')
            if uid is None or type(stars) is not int or not 1<=stars<=4:
                continue
            worn = tuple(sorted(gear.index(k) for k in piece.get('itemNames',[])[:3] if k in gear))
            index = ids.index(uid)
            roster[index] = max(roster.get(index,()),(len(worn),stars,worn))
        if len(roster)<3:
            return None
        # Deterministic core, independent of finishing order or player slots.
        core = sorted(roster,key=lambda k:(-roster[k][0],-roster[k][1],k))[:3]
        keys = [(0,*sorted(core))]
        for uid in core:
            keys.extend((1,uid,item,0) for item in set(roster[uid][2]))
        for key in keys:
            counters[key,0]+=1
            counters[key,1]+=int(rank<=4)
            counters[key,2]+=int(rank==1)
    return [queue,[[*key,*(counters[key,j] for j in range(3))]
                   for key in sorted({k for k,j in counters})]]


def send(payload):
    client = HTTPSConnection(HOST,timeout=5)
    try:
        client.request('POST',PATH,json.dumps(payload,separators=(',',':')),
                       {'Content-Type':'application/json','X-HexNote-Consent':'study-1'})
        return client.getresponse().status == 204
    finally:
        client.close()


class Study:
    def __init__(self, folder):
        self.file = folder/'TFTEoGStats.json'
        self.last = None
        self.started = time.time()
        self.busy = False
        self.notice = ''

    def check(self, recorder):
        # Skip all historical results, including a match completed before the app opened.
        since = recorder.study_since
        if not since or self.busy or recorder.active or recorder.shutdown.is_set():
            return
        try:
            stat = self.file.stat()
        except OSError:
            return
        if (stat.st_mtime_ns==self.last or stat.st_mtime<=max(self.started,since)
                or not 2<=time.time()-stat.st_mtime<=300 or not 0<stat.st_size<=512000):
            return
        self.last = stat.st_mtime_ns
        self.busy = True
        def process():
            try:
                import catalog
                result = json.loads(self.file.read_bytes())
                if self.file.stat().st_mtime_ns!=stat.st_mtime_ns:
                    return
                duration = result['statsBlock']['gameLengthSeconds']
                if type(duration) not in (int,float) or not 60<=duration<=7200 or stat.st_mtime-duration<=since:
                    return
                data = json.loads(Path(__file__).with_name('catalog.json').read_bytes())
                if recorder.get_patch()!=PATCH or catalog.load()['dataVersion']!=data['dataVersion']:
                    self.notice = '패치 확인이 필요해 연구 전송을 건너뛰었어요.'
                    return
                items = json.loads(Path(__file__).with_name('armory.json').read_bytes())['items']
                payload = summarize(result,data,items)
                if not payload:
                    self.notice = '일반·랭크 최종 결과를 확인하지 못해 건너뛰었어요.'
                    return
                if recorder.study_since==since and not recorder.active and not recorder.shutdown.is_set():
                    self.notice = '최근 경기 통계 전송 완료' if send(payload) else '연구 서버가 전송을 보류했어요.'
            except Exception:
                self.notice = '최근 경기 통계를 보내지 못했어요. 이 PC에는 대기 파일을 남기지 않아요.'
            finally:
                self.busy = False
        threading.Thread(target=process,daemon=True).start()
