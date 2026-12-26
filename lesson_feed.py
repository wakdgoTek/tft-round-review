"""Build a small public, data-only lesson index. Runs in CI, never on a player's PC."""
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import catalog

CHANNELS = ('UCPJq3QSikS-N6ksj5aLWpUg', 'UCgeazIBHz3JS7ft7_nyj-0A',
            'UCpdmH0EPVKzkJjGIKnuzrxA', 'UCcstDLbuhxEbFKkPZ6wST2A')
OP = 'https://op.gg/ko/tft/meta-trends/comps'
DESK = 'https://tftdesk.com/'
PATCH = r'(?<![\d.])(\d{1,2}\.\d{1,2}[a-z]?)(?![\d.a-z])'
VIDEO = re.compile(r'[\w-]{11}', re.ASCII)
UNIT = re.compile(r'[\w-]{2,65}', re.ASCII)
KST = timezone(timedelta(hours=9))


def fetch(url, key=None):
    headers = {'User-Agent': 'HexNote/1 (public TFT lesson index)'}
    if key:
        headers['X-Goog-Api-Key'] = key
    with urlopen(Request(url, headers=headers), timeout=16) as resp:
        data = resp.read(6_000_001)
        if len(data) > 6_000_000:
            raise ValueError('source too large')
        return data


def plain(raw):
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', raw)).split())


def desk_cards(page):
    patch = re.search(r'<title>[^<]*?' + PATCH, page, re.I)[1].lower()
    rows = []
    for row in re.findall(r'<tr\b.*?</tr>', page, re.S):
        cells = [plain(s) for s in re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.S)]
        name = re.search(r'<th\b[^>]*>(.*?)</th>',row,re.S)
        if name and '(' not in plain(name[1]) and len(cells) == 4 and cells[0] in ('S','A'):
            rows.append((cells[0], plain(name[1]), [name.strip() for name in cells[-1].split(',')]))
    if not rows:
        raise ValueError('tier table missing')
    return patch, rows


def tiers(page, desk):
    patch, ratings = desk_cards(desk)
    title = re.search(r'패치\s+' + PATCH, page, re.I)
    if not title or title[1].lower() != patch:
        raise ValueError('tier patches disagree')
    decks = []
    for row in re.findall(r'<article\b.*?</article>', page, re.S):
        title = re.search(r'aria-label="조합 펼치기: ([^"]{1,55})"', row)
        text = plain(row)
        style = re.search(r'(리롤|빠른 레벨업)\s*([5-9])', text)
        stats = re.search(r'평균 순위 ([\d.]+).*?순방률 ([\d.]+)% 게임 수 ([\d,]+)', text)
        grade = re.search(r'role="img" aria-label="(OP|S|A)"', row)
        if not (title and grade and style and stats):
            continue
        avg, top, games = float(stats[1]), float(stats[2]), int(stats[3].replace(',', ''))
        if not (1 <= avg <= 4.5 and 50 <= top <= 100 and games >= 1000):
            continue
        pieces = re.split(r'/champion/([\w-]+)\?', row)[1:]
        units = []
        for uid, part in zip(pieces[::2], pieces[1::2]):
            if not UNIT.fullmatch(uid) or any(u['id']==uid for u in units):
                continue
            name = re.search(r'^\s*(?:\d+(?:st|nd|rd|th)\s*)?([가-힣A-Za-z·]+(?: [가-힣]+)?)', plain(part))
            label = re.search(r'aria-label="([^"]{1,45})"', part.split('<img',1)[0])
            if not (label or name):
                continue
            items = list(dict.fromkeys(re.findall(r'/item/([\w-]+)\?', part)))[:3]
            units.append(dict(id=uid, name=html.unescape((label or name)[1]), items=items))
        if len(units)<3:
            continue
        core = [u['name'] for u in units[:3]]
        # Match the actual carry and at least one partner, never just the trait name.
        hits = [(len(set(core) & set(names[:4])), tier) for tier,variant,names in ratings
                if core[0] in names[:3] and (variant.split()[0]==title[1].split()[0]
                    or set(core).issubset(names[:3]))]
        if not hits or max(hits)[0]<2:
            continue
        decks.append(dict(title=html.unescape(title[1]), strategy=style[1], level=int(style[2]),
                          avg=avg, top=top, games=games, tier=max(hits)[1], op=grade[1], units=units[:11]))
    if not decks:
        raise ValueError('no corroborated decks')
    return patch, decks[:30]


def rss(raw):
    if b'<!DOCTYPE' in raw.upper():
        raise ValueError('invalid feed')
    for entry in ET.fromstring(raw).findall('{*}entry'):
        media = entry.find('{*}group')
        stats = entry.find('.//{*}statistics')
        if media is None or stats is None:
            continue
        yield (entry.findtext('{*}videoId',''),entry.findtext('{*}title',''),
               entry.findtext('{*}published',''),int(stats.get('views','0')),
               media.findtext('{*}description',''),entry.findtext('{*}author/{*}name',''))


MIN_VIEWS = 50_000


def search(key, patch, start, durations=None):
    def api(route, **params):
        return json.loads(fetch('https://www.googleapis.com/youtube/v3/'+route+'?'+urlencode(params), key))
    # No channelId or region filter. Bound calls even for a common search.
    ids = {}
    for term in ('롤토체스 강의 '+patch, '롤체 공략 '+patch, 'TFT guide '+patch,
                 'TFT best comps '+patch, '롤토체스 운영 강의', 'TFT economy fundamentals'):
        params = dict(part='snippet', type='video', q=term, maxResults=50, order='viewCount',
                      publishedAfter=start, fields='items(id/videoId),nextPageToken')
        if patch not in term:
            del params['publishedAfter']
        for _ in range(2):
            page = api('search', **params)
            for result in page['items']:
                ids[result['id']['videoId']] = True
            if not page.get('nextPageToken'):
                break
            params['pageToken'] = page['nextPageToken']
    ids = list(ids)
    for i in range(0,len(ids),50):
        for info in api('videos',part='snippet,statistics,contentDetails,status',id=','.join(ids[i:i+50]))['items']:
            if info.get('status',{}).get('privacyStatus')!='public':
                continue
            if durations is not None:
                from lesson_video import duration
                durations[info['id']] = duration(info['contentDetails']['duration'])
            s = info['snippet']
            yield (info['id'],s['title'],s['publishedAt'],int(info['statistics'].get('viewCount',0)),
                   s['description'],s['channelTitle'])


def videos(rows, patch, now):
    accepted = {}
    for uid,title,stamp,views,desc,channel in rows:
        try:
            published = datetime.fromisoformat(stamp.replace('Z','+00:00'))
        except ValueError:
            continue
        if not VIDEO.fullmatch(uid) or views < MIN_VIEWS or not published.tzinfo:
            continue
        if not timedelta(0) <= now-published <= timedelta(days=21):
            continue
        if set(re.findall(PATCH,title.lower())) != {patch}:
            continue
        if not re.search(r'롤체|롤토체스|전략적 팀 전투|\bTFT\b|Teamfight Tactics',title,re.I) or not re.search(
                r'강의|공략|가이드|운영|티어|빌드업|추천덱|guide|tier list|how to|best comps',title,re.I):
            continue
        if re.search(r'패치 전|패치 예상|미리보기|pbe|preview|#shorts',title,re.I):
            continue
        marks = []
        for m in re.finditer(r'(?m)^\s*(\d{1,2}):([0-5]\d)\s*[-–: ]*\s*([^\r\n]{1,80})',desc):
            marks.append((int(m[1])*60+int(m[2]),m[3]))
        accepted[uid] = dict(id=uid, title=title[:100], channel=channel[:45], date=published.astimezone(KST).date().isoformat(),
                             views=views, marks=marks[:80])
    return sorted(accepted.values(),key=lambda x:(x['date'],x['views']),reverse=True)[:20]


def collect():
    now = datetime.now(timezone.utc)
    index = fetch(catalog.PATCH_INDEX)
    path = next(p for blade in catalog.parse_page(index)['blades'] for item in blade.get('items',[])
                if catalog.PATCH_PATH.fullmatch(p := item.get('action',{}).get('payload',{}).get('url','')))
    notes = catalog.notes_from(index,fetch(catalog.RIOT+path.replace('/ko-kr/', '/en-us/',1).rstrip('/')+'/'))
    patch, decks = tiers(fetch(OP).decode(),fetch(DESK).decode())
    if patch.rstrip('abcdefghijklmnopqrstuvwxyz')!=notes['patch']:
        raise ValueError('waiting for tier lists to catch up with Riot')
    rows = []
    count = 0
    for channel in CHANNELS:
        try:
            feed = list(rss(fetch('https://www.youtube.com/feeds/videos.xml?channel_id='+channel)))
            rows.extend(feed)
            count += bool(feed)
        except (OSError, ValueError, ET.ParseError):
            print('channel unavailable:',channel, file=sys.stderr)
    found = []
    durations = {}
    if os.getenv('YOUTUBE_DATA_API_KEY'):
        try:
            found = list(search(os.environ['YOUTUBE_DATA_API_KEY'], patch,
                            (now-timedelta(days=21)).strftime('%Y-%m-%dT%H:%M:%SZ'),durations))
            rows.extend(found)
        except (OSError, ValueError,KeyError) as error:
            print('public search unavailable',getattr(error,'code',type(error).__name__),file=sys.stderr)
    if not rows:
        raise ValueError('no video feeds')
    clips = videos(rows,patch,now)
    general = {}
    for uid,title,stamp,views,desc,channel in found:
        if not VIDEO.fullmatch(uid) or views < MIN_VIEWS or re.search(PATCH+'|시즌|#shorts|PBE|덱 공략|set '+r'\d', title,re.I):
            continue
        if (re.search(r'롤체|롤토체스|전략적 팀 전투|\bTFT\b|teamfight tactics',title,re.I)
                and re.search(r'골드|레벨업|이자|돈 관리|운영법|연패|연승|체력 관리|economy|fundamentals|econ guide|leveling',title,re.I)):
            general[uid] = dict(id=uid,title=title[:100],channel=channel[:45],views=views,date=stamp[:10])
    print('global candidates',len(found),'global channels',len(set(r[5]for r in found)),
          'general lessons',len(general),file=sys.stderr)
    for deck in decks:
        core = [unit['name'] for unit in deck['units'][:3]]
        matches = [(sum(name in caption for name in core)+(deck['title'].split()[0] in caption),clip['id'],seconds)
                   for clip in clips for seconds,caption in [(0,clip['title']),*clip['marks']]
                   if len(core[0])>=2 and core[0] in caption]
        if matches:
            _,uid,seconds=max(matches,key=lambda x:x[0])
            deck['clip']=[uid,seconds]
    for clip in clips:
        del clip['marks']
    print('channels',count,'eligible videos',len(clips),'decks',len(decks),'patch',patch,file=sys.stderr)
    feed = dict(schema=1, patch=patch, revision=notes['revision'], checked=now.astimezone(KST).date().isoformat(),
                decks=decks, videos=clips, general=sorted(general.values(),key=lambda v:v['views'],reverse=True)[:30],
                scope='global' if found else 'channels', channels=len(set(r[5]for r in found)) if found else count)
    if os.getenv('HEXNOTE_GEMINI_KEY') and durations:
        from lesson_video import enrich
        try:
            previous = json.loads(fetch('https://raw.githubusercontent.com/wakdgoTek/tft-round-review/lesson-data/lessons.json'))
        except (OSError, ValueError, RecursionError):
            previous = {}
        enrich(feed,previous,durations,os.getenv('HEXNOTE_GEMINI_KEY'))
    return feed


if __name__=='__main__':
    print(json.dumps(collect(),ensure_ascii=False,allow_nan=False,separators=(',',':')))
