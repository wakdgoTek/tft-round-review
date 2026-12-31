"""Google-scoped server archive. No photo cache, offline DB or retry files."""
import base64
import contextlib
from dataclasses import dataclass
import hashlib
from http.client import HTTPSConnection, HTTPException
import io
import json
import math
import re
import secrets
import threading
import time
import zlib
from collections import Counter

from PIL import Image

import google_login
import beta_stats
from review_archive import clean, fields, record_for_storage, dictionary

HOST = 'hexnote-vault.hexnote.workers.dev'
TERMS = 'vault-v1'
STUDY = 'pose-v1'
BETA = 'beta-1'
NOTICE = 'review-options-v1'
ACCOUNT = 'account-v1'
NOTICE2 = 'review-options-v2'


def account_code(value):
    return value if isinstance(value,str) and re.fullmatch('[A-F0-9]{12}',value) else ''


LIMIT = 512 * 1024
DECODE_LIMIT = 8 * 1024 * 1024
STUDY_LIMIT = 24 * 1024
RETRY_DELAYS = (5, 15, 60, 180, 300)
CHECK_INTERVAL = 60
CHECK_RECOVERY_DELAY = 5
NETWORK = (OSError, HTTPException, ValueError, KeyError, TypeError, zlib.error)
OFFLINE = '서버에 연결할 수 없어요. PC에 저장하지 않습니다.'
FULL = '무료 보관 한도에 도달해 새 기록을 중지했어요.'
NO_AUTH = '로그인이 만료됐어요. Google로 다시 연결하세요.'
HOLD = '복기 한 판을 메모리에 보관 중이에요. 저장될 때까지 앱을 열어 주세요. 새 기록은 잠시 멈춥니다.'
TOO_LARGE = '한 경기의 보관 용량을 초과했어요.'
PACK_FAILED = '복기 데이터를 저장 가능한 형식으로 변환하지 못했어요.'
EXPIRED = '기존 경기의 서버 보관 기간이 끝나 추가로 저장할 수 없어요.'
PARTIAL = '부분 기록 · 분석된 라운드 없음'
BOARD_FIELDS = 'groups final patch version catalogRevision evidenceKey revision lineupRevision'
KEPT_BOARDS = '새 배치를 저장하지 못해 이전 복기와 배치를 유지했어요.'
BOARD_CONFLICT = '서버 기록과 새 복기 내용이 달라 덮어쓰지 않았어요. 새 복기는 메모리에만 남아 있어요.'


def board_slots(units):
    """Round indices, not OCR stage labels. Two different captures may share a label."""
    rows=(units or {}).get('groups')
    if not isinstance(rows,dict):
        return frozenset()
    return frozenset(k for k,v in rows.items() if isinstance(k,str) and k.isdecimal()
                     and isinstance(v,dict) and v)


def _direct_icons(h,gear):
    from gear_evidence import permanent
    if (not beta_stats.opening_point(h,gear) or type(h.get('team')) is not int or h['team']!=1
            or h.get('bannerOverlap') or h.get('manualGear') or h.get('gearConfirmed')
            or not isinstance(h.get('items'),list)):
        return 0
    matches=[m for m in h['items'] if isinstance(m,dict) and isinstance(m.get('id'),str) and m['id']]
    return sum(1 for m in permanent(matches) if beta_stats.opening_point(m,gear)
               and not (m.get('fromResult') or m.get('recovered'))
               and type(m.get('similarity')) in (int,float) and .76<=m['similarity']<=1)


def _rack_counts(row):
    """Only direct opposing opening observations. Never count rolled or inferred gear."""
    gear=row.get('gear') or {}
    racks=named=icons=0
    for h in gear.get('holders') or []:
        count=_direct_icons(h,gear)
        if count:
            racks+=1
            named+=bool(h.get('unitId') and not h.get('manualName'))
            icons+=count
    return racks,named,icons


def _opening_racks(match,units):
    """Protect direct gear from verified primary and retry frames without retaining a board."""
    from recordings import combat_slot,unique_rounds,valid_opening_link,view_breaks
    if not units or not isinstance(units.get('groups'),dict) or match.get('recoveredEnd'):
        return ()
    protected=[]
    for index,group in unique_rounds(match['groups']).items():
        key=str(index)
        row=units['groups'].get(key)
        if not isinstance(row,dict):
            continue
        with contextlib.suppress(TypeError,KeyError,ValueError,AttributeError):
            if (type(row.get('index')) is not int or row['index']!=index or row.get('stage')!=group.get('stage')
                    or group.get('error') or group.get('reviewFailed')
                    or group.get('compactShopFrames') or view_breaks(group) or not valid_opening_link(group,row)):
                continue
            # valid_opening_link permits legacy primary rows without proof
            # of a viewpoint. These must not prevent a corrected upload.
            if 'recoveredFrom' not in row:
                capture=row['gear']['capture']
                if (type(capture) is not int or not combat_slot(group)
                        or capture!=group['review']['factors'][0]['captureNumber']):
                    continue
            counts=_rack_counts(row)
            if counts[0]:
                protected.append((key,counts))
    return tuple(protected)


def _loses_racks(protected,openings):
    current=dict(openings)
    for key,old in protected:
        if key not in current or any(a<b for a,b in zip(current[key],old)):
            return True
    return False


def _gear_size(units):
    """Cheap rejection only. Equal-slot additions must increase this raw total."""
    try:
        return sum(1+len(h.get('items',()))+bool(h.get('unitId'))
                   for row in units['groups'].values()
                   for h in row.get('gear',{}).get('holders',()) if h.get('team')==1)
    except (KeyError,TypeError,AttributeError):
        return -1


def _repair_proof(match,units,openings):
    """Only allow additive repairs at equal round count. Keep digests, not the previous board."""
    if not units:
        return frozenset()
    def digest(value):
        return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),
                                         allow_nan=False).encode()).digest()
    try:
        # Keep the report, allied board, corrections, uncertain strips and all
        # other observations fixed. A new icon must not replace a duplicate.
        boards=fields(units,BOARD_FIELDS)
        groups=boards['groups'].copy()
        boards['groups']=groups
        claims=set()
        for key,_ in openings:
            row=groups[key]
            gear=row['gear']
            fixed=[]
            positions=set()
            for h in gear['holders']:
                if h.get('team')!=1 or not beta_stats.opening_point(h,gear):
                    fixed.append(h)
                    continue
                x,y=h.get('x'),h.get('y')
                if (not all(type(v) in (int,float) and 0<=v<=1 for v in (x,y))
                        or (x,y) in positions):
                    return frozenset()
                positions.add((x,y))
                items=h.get('items',[])
                if (not 1<=len(items)<=3 or h.get('manualName') or h.get('manualStars')
                        or _direct_icons(h,gear)!=len(items)):
                    fixed.append(h)
                    continue
                anchor=(key,x,y)
                base={k:v for k,v in h.items() if k not in ('unitId','unitSource','items')}
                claims.add(digest((anchor,'holder',base)))
                if h.get('unitId') or h.get('unitSource'):
                    claims.add(digest((anchor,'owner',h.get('unitId'),h.get('unitSource'))))
                for icon,n in Counter(digest(m).hex() for m in items).items():
                    for copy in range(n):
                        claims.add(digest((anchor,'item',icon,copy)))
            groups[key]=dict(row,gear=dict(gear,holders=fixed))
        claims.add(digest(('fixed',record_for_storage(match),boards)))
        return frozenset(claims)
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError):
        return frozenset()


@dataclass(frozen=True,repr=False)
class BoardReceipt:
    """Only the last acknowledged in-memory match. Never retain the packet itself."""
    row: dict
    slots: frozenset
    digest: bytes
    opening_racks: tuple = ()
    visible_slots: frozenset = frozenset()
    repair_proof: frozenset = frozenset()
    gear_size: int = -1


@dataclass(repr=False)
class PendingUpload:
    """One replaceable server packet, never full frames, credentials or a disk spool."""
    ident: str
    key: str
    boards: bool
    binding: str
    analyzed: int
    raw: bytes = b''
    metadata: str = ''
    diagnostic: str = ''
    study: bytes = b''
    failures: int = 0
    retry_at: float = 0
    retrying: bool = False
    blocked: bool = False
    partial: bool = False
    quota_wait: bool = False
    omitted_digest: bytes = b''
    slots: frozenset = frozenset()
    base_digest: bytes = b''
    previous_digest: bytes = b''
    opening_racks: tuple = ()
    visible_slots: frozenset = frozenset()
    repair_proof: frozenset = frozenset()
    gear_size: int = -1


def valid_choices(choices):
    return (isinstance(choices,list) and len(choices)<=3 and all(t in (STUDY,BETA,ACCOUNT) for t in choices)
            and len(set(choices))==len(choices))


class StorageError(ValueError):
    def __init__(self,message,*,retryable=False):
        super().__init__(message)
        self.retryable=retryable


class DetailUnavailable(Exception):
    """Request-scoped signal for a temporarily unreadable, still authorized review."""
    def __init__(self,view_session,archive_entry=None):
        super().__init__('복기를 일시적으로 불러올 수 없습니다.')
        self.view_session=view_session
        self.archive_entry=archive_entry


def exchange(path, token='', payload=None, headers=None):
    conn=HTTPSConnection(HOST,timeout=9)
    try:
        binary=isinstance(payload,bytes)
        body=payload if binary else json.dumps(payload or {},separators=(',',':')).encode()
        h={'X-HexNote-Terms':TERMS,'Content-Type':'application/octet-stream' if binary else 'application/json'}
        if token:
            h['Authorization']='Bearer '+token
        conn.request('POST',path,body,dict(h,**(headers or {})))
        r=conn.getresponse()
        if r.status!=200:
            raise StorageError({401:NO_AUTH,403:'약관을 다시 확인하세요.',410:EXPIRED,413:TOO_LARGE,
                429:'요청이 많아요. 잠시 후 다시 확인하세요.',507:FULL,
                503:'Google 로그인 서비스가 아직 준비되지 않았어요.'}.get(r.status,OFFLINE),
                retryable=r.status in (408,429,500,502,503,504,520,521,522,523,524))
        raw=r.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:
            raise StorageError(OFFLINE)
        return raw if path=='/load' else json.loads(raw)
    finally:
        conn.close()


def _crop_targets(gear, row, team):
    """Rank original points, never delayed or reconstructed positions."""
    from gear_evidence import permanent
    points = gear.get('points', ())
    aspect = gear.get('aspect', 1.78)
    if type(aspect) not in (int,float) or not 1.25 <= aspect <= 3.75:
        return []
    choices = []
    for index, point in enumerate(points):
        if (not beta_stats.opening_point(point,gear) or type(point.get('team')) is not int
                or point['team'] != team):
            continue
        x, y = point['x'], point['y']
        if not (.30 < x < .70 and (.07 < y < .29 if team else .28 < y < .57)):
            continue
        def same(p):
            return (beta_stats.opening_point(p,gear) and p.get('team') == team
                    and abs(p['x'] - x)*aspect < .006 and abs(p['y'] - y) < .006)
        if sum(same(p) for p in points) != 1:
            continue
        racks = [h for h in gear.get('holders', ()) if same(h)]
        if len(racks) > 1:
            continue
        h = racks[0] if racks else {}
        named = h.get('unitId') or any(same(v) and v.get('id')
                  for key in ('bodyMatches','positionMatches') for v in row.get(key, ()))
        # Match the review navigator. A glove with two temporary rolls
        # contributes one fixed slot. Actual repeated items still count.
        icons = [item for item in h.get('items', ()) if isinstance(item,dict) and item.get('id')]
        items = min(3, sum(not (item.get('recovered') or item.get('fromResult'))
                           for item in permanent(icons)))
        # Preserve a useful image where a correction would otherwise be blind.
        priority = (4 if not named else 0) + (items or (.5 if icons else 0))
        # The opening reader already detected the combat banner. Prefer a
        # visible unknown over obscured sprites, without decoding or sending
        # another image. A covered unknown still outranks a named unit.
        if team == 1 and point.get('bannerOverlap') is True:
            priority = (3.5 if not named else 0) + items / 10
        choices.append((priority, index, point))
    return sorted(choices,key=lambda c:-c[0])


def _crop_target(gear, row, team):
    return next(iter(_crop_targets(gear,row,team)),None)


def _frame_targets(gear, row):
    # Keep the first view per side unless a second unidentified wearer can
    # use a slot that would show a known champion or an empty item bar.
    sides = {t:_crop_targets(gear,row,t) for t in (1,0)}
    picks = [(t,*v[0]) for t,v in sides.items() if v]
    for t, values in sides.items():
        if len(values)<2 or values[1][0]<5:
            continue
        if any(side!=t and (score>=5 or
               (point.get('bannerOverlap') and score>3.5)) for side,score,_,point in picks):
            continue
        return [(t,*v) for v in values[:2]]
    return picks


def _portrait_indices(match, units):
    # A portrait must not outlive the link to an alternate item frame.
    from recordings import unique_rounds,valid_opening_link
    if not isinstance(units,dict) or not isinstance(units.get('groups'),dict):
        return set()
    rows=units['groups']
    return {i for i,g in unique_rounds(match['groups']).items() if valid_opening_link(g,rows.get(str(i)))}


def crop_plan(match, units, paused):
    """Rank metadata only. Never decode more than six two-sided game frames."""
    from recordings import combat_slot
    from unit_evidence import verified_opening
    ranked = []
    if match.get('recoveredEnd'):
        return []
    eligible = _portrait_indices(match,units)
    for pos, g in enumerate(match['groups']):
        if paused():
            return []
        if type(g.get('index')) is not int or g['index'] not in eligible:
            continue
        if not re.fullmatch('[34]-[12356]', str(g.get('stage',''))):
            continue
        row=units.get('groups',{}).get(str(g['index'])) or {}
        if (g.get('error') or g.get('reviewFailed') or (g.get('review') or {}).get('viewBlocked')
                or ('index' in row and (type(row['index']) is not int or row['index'] != g['index']))
                or row.get('stage', g['stage']) != g['stage']):
            continue
        gear=row.get('gear') or {}
        slot=combat_slot(g,gear.get('capture'))
        if not slot or not verified_opening(g,slot) or slot in g.get('compactShopFrames',[]):
            continue
        try:
            choices = _frame_targets(gear,row)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if choices:
            # Keep an unidentified opponent ahead of a fully named rack
            # when selecting the six frames, even if the banner overlaps it.
            priority = sum(score + 1 + (int(score > 3) + int(score > 4) if team else 0)
                           for team, score, _, _ in choices)
            # Visible unknown wearers need a portrait more than a fully
            # identified opponent paired with an equipped ally. Keep the
            # same six decodes. Among otherwise similar rounds, keep a
            # missing allied wearer ahead of a pair of empty bars.
            if any(team == 1 and score >= 5 for team, score, _, _ in choices):
                priority += 20
            if any(team == 0 and score >= 5 for team, score, _, _ in choices):
                priority += 6
            ranked.append((-priority, pos, g['index'], slot, choices))
    selected = sorted(sorted(ranked)[:6], key=lambda choice:choice[1])
    # Exchange an already named portrait for a third visible enemy wearer
    # in another selected frame. Never sacrifice an unknown, open another
    # frame, or increase the number of photos for the selected rounds.
    for _, _, index, _, picks in selected:
        if len(picks)!=2 or not all(t==1 and score>=5 for t,score,_,_ in picks):
            continue
        row=units['groups'][str(index)]
        choices=_crop_targets(row['gear'],row,1)
        if len(choices)<3 or choices[2][0]<5:
            continue
        donors=[(score,pos,j,other) for _,pos,_,_,other in selected if len(other)==2
                for j,(_,score,_,_) in enumerate(other) if score<=3]
        if donors:
            _,_,j,other=min(donors,key=lambda d:d[:3])
            other.pop(j)
            picks.append((1,*choices[2]))
    return selected


def samples(match,units,folder,paused):
    """Only small central board regions below bars in verified combat views."""
    out=[]
    for _, _, index, slot, choices in crop_plan(match, units, paused):
        if paused():
            break
        with contextlib.suppress(OSError,ValueError,TypeError,KeyError):
            raw=(folder/f"{index}-{slot}.jpg").read_bytes()
            with Image.open(io.BytesIO(raw)) as im:
                w,h=im.size
                for team, _, ordinal, point in choices:
                    if paused():
                        break
                    x,y=w*point['x'],h*point['y']
                    # Exclude the top, sidebar, player list, chat, HUD and the source nameplate.
                    box=tuple(round(t) for t in (x-.028*h,y+.034*h,x+.028*h,y+.090*h))
                    crop=im.crop(box).resize((48,48)).convert('RGB')
                    stream=io.BytesIO()
                    crop.save(stream,'JPEG',quality=75)
                    # Append only the existing point's ordinal. Older clients read the first three fields.
                    out.append([index,team,base64.b64encode(stream.getvalue()).decode('ascii'),ordinal])
    return out


def _omitted_digest(match,units):
    # Only used after an oversized packet. A new pass on the same frames
    # can yield a smaller board, so the evidence key alone is insufficient.
    try:
        source = (record_for_storage(match),fields(units,BOARD_FIELDS))
        return hashlib.sha256(json.dumps(source,ensure_ascii=False,separators=(',',':')).encode()).digest()
    except (ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError):
        return b''


def _split_previews(crops):
    """Older clients reject a whole side with more than two previews."""
    primary,thirds=[],[]
    counts={}
    for sample in crops[:12]:
        side=tuple(sample[:2])
        counts[side]=counts.get(side,0)+1
        if counts[side]<=2:
            primary.append(sample)
        elif counts[side]==3 and side[1]==1:
            thirds.append(sample)
    return primary,thirds


def encode(match,units,catalog,crops):
    record=record_for_storage(match)
    if match.get('partialReview'):
        record.update(partialReview=True,analysisError=PARTIAL)
        for dest,source in zip(record['groups'],match['groups']):
            if 'elapsedSeconds' in source:
                dest['elapsedSeconds']=source['elapsedSeconds']
    boards=fields(units or {},BOARD_FIELDS)
    if boards and catalog:
        boards['dictionary']=dictionary(catalog)
    # Clean structured reports before attaching the strictly bounded JPEG samples.
    packet=clean({'record':record,'boards':boards})
    packet['samples'],thirds=_split_previews(crops)
    if thirds:
        packet['thirdWearers']=thirds
    payload=json.dumps(packet,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
    if len(payload)>DECODE_LIMIT:
        raise StorageError(TOO_LARGE)
    raw=zlib.compress(payload,3)
    # Only the final board-only variant needs a second compression pass.
    # Keep every holder and its proof together, with both byte caps unchanged.
    if len(raw)>LIMIT and units and not catalog and not crops:
        return zlib.compress(payload,6)
    return raw


def server_packet(match,units,catalog,crops):
    """Protect reports and boards from optional previews or unusable patch references."""
    # Prefer the patch dictionary over previews. If the dictionary alone is
    # unusable, the same verified crops may still fit alongside the boards.
    references = (catalog, None) if units and catalog else (None,)
    if crops and len(crops)>12:
        crops=crops[:12]
    previews = (crops, []) if crops else ([],)
    variants = [(reference, images) for reference in references for images in previews]
    while variants:
        reference,images=variants.pop(0)
        try:
            raw=encode(match,units,reference,images)
        except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError) as exc:
            if not reference and not images:
                if isinstance(exc,StorageError):
                    raise
                raise StorageError(PACK_FAILED) from exc
            if not isinstance(exc,StorageError) or str(exc)!=TOO_LARGE:
                continue
        else:
            if len(raw)<=LIMIT:
                return raw,len(images)
        # Only after hitting a byte cap, try omitting third portraits before
        # dropping every photo. Reuse the JPEGs and their original ordinals.
        if len(images)>=3:
            primary,thirds=_split_previews(images)
            if thirds:
                variants.insert(0,(reference,primary))
    raise StorageError(TOO_LARGE)


def decode(raw,ident):
    if len(raw)>LIMIT:
        raise StorageError('보관된 경기 크기를 확인하세요.')
    z=zlib.decompressobj()
    value=z.decompress(raw,DECODE_LIMIT)
    if not z.eof or z.unused_data:
        raise StorageError('보관된 경기를 읽을 수 없어요.')
    result=json.loads(value)
    if result['record']['id']!=ident or not result['record'].get('archived'):
        raise StorageError('경기 정보가 일치하지 않아요.')
    extras=result.pop('thirdWearers',None)
    previews=result.get('samples')
    if isinstance(extras,list) and isinstance(previews,list):
        for extra in extras[:6]:
            if len(previews)>=12:
                break
            if (isinstance(extra,list) and len(extra)==4 and extra[1]==1
                    and sum(isinstance(p,list) and p[:2]==extra[:2] for p in previews)==2):
                previews.append(extra)
    return result


class CloudArchive:
    def __init__(self,rec,credentials,transport=exchange):
        self.rec=rec
        self.credentials=credentials
        self.transport=transport
        self.mutex=threading.RLock()
        self.setup_notice=''
        self.notice_id=''
        self.notice_seen=False
        self.account_code=''
        self.account_match=None
        self.account_message=''
        self.only_account=False
        self.incidents={}
        self.study=False
        self._study_excluded=None
        self.study_message=''
        self.token=''
        self._view_session=''
        self._list_revision=0
        self.problem=''
        self.busy=False
        self.available=False
        self.last_check=0
        self._probe_at=None
        self.rows={}
        self.saved=self.units_saved=self.cached=None
        self._receipt=None
        self.omitted_digest=b''
        self.binding=''
        self.pending=None
        self.cancel=threading.Event()
        self.restore_stop=threading.Event()
        self.restoring=False

    def quick_start_available(self):
        return (not self.token and self.rec.enabled and self.rec.auto_analyze and self.rec.provider=='builtin'
                and not self.rec.settings.exists())

    def snapshot(self):
        item=self.pending
        view=self._view_session if self.token else ''
        restoring=self.restoring and not self._restore_stopped()
        blocked=bool(item and (item.blocked or not self.token))
        after=None if not item or blocked or item.retrying else max(0,math.ceil(item.retry_at-time.monotonic()))
        return dict(connected=bool(self.token),busy=self.busy,restoring=restoring,available=self.available,terms=TERMS,
                    checkPending=bool(view and not item and not self.available and self._probe_at is not None),
                    pendingUploads=int(item is not None),pendingBoards=bool(item and item.boards),
                    retrying=bool(item and item.retrying),retryAfter=after,uploadBlocked=blocked,
                    accountCode=self.account_code,accountMessage=self.account_message,onlyAccount=self.only_account,
                    study=self.study,studyMessage=self.study_message,quickStart=not restoring and self.quick_start_available(),
                    setupNotice=self.setup_notice,optionNotice='' if self.notice_seen else self.notice_id,
                    **({'viewSession':view,'listRevision':self._list_revision} if view else {}))

    def reset(self, *, keep_pending=False):
        self.rec.beta.reset(0)
        self.rows.clear()
        self.saved=self.units_saved=self.cached=None
        self._receipt=None
        self.omitted_digest=b''
        self.setup_notice=''
        self.notice_id=''
        self.notice_seen=False
        self.account_code=''
        self.account_match=None
        self.account_message=''
        self.only_account=False
        self.incidents={}
        self.study=False
        self.study_message=''
        self.token=''
        self._view_session=''
        self.binding=''
        if not keep_pending:
            self.pending=None
        elif self.pending:
            # Optional uploads never survive sign-out or a revoked grant.
            self.pending.diagnostic=''
            self.pending.study=b''
        self.available=False
        self.last_check=0
        self._probe_at=None
        self.rec.root.clear()
        self.rec._preview.cache_clear()
        self.rec._listed.cache_clear()
        self.rec._summaries.clear()

    def fail(self,exc):
        self._probe_at=None
        self.problem=str(exc) if isinstance(exc,StorageError) else OFFLINE
        self.available=False
        if self.problem==NO_AUTH:
            # Drop all frames and cached account data. The compact upload
            # remains sealed off until the server confirms the same owner.
            self.reset(keep_pending=True)
            with contextlib.suppress(OSError):
                self.credentials.remove()
        if self.pending:
            self.problem+=(' 복기를 메모리에만 보관하고 새 기록을 잠시 멈췄어요.' if self.pending.blocked else ' '+HOLD)

    def beta_consent(self, enabled):
        with self.mutex:
            if not self.token or self.busy or type(enabled) is not bool:
                raise StorageError('로그인 후 통계 설정을 변경해 주세요.')
            if not enabled:
                self.rec.beta.reset(0)
            try:
                reply=self.transport('/participation',self.token,dict(terms=BETA,enable=enabled))
                if not isinstance(reply,dict) or reply.get('beta') is not enabled:
                    raise StorageError(OFFLINE)
            except NETWORK as exc:
                raise StorageError('서버에서 통계 설정을 확인하지 못했어요. 다시 연결 후 확인하세요.') from exc
            self.rec.beta.reset((self.rec.beta.since or time.time()) if enabled else 0)
            return {'betaConsent':enabled}

    def connect(self,token,opt_ins=(),*,interactive=False):
        if not re.fullmatch('[a-f0-9]{64}',token):
            raise StorageError(NO_AUTH)
        data=self.transport('/list',token)
        self._apply_listing(token,data,opt_ins,interactive=interactive)

    def _set_study(self, enabled):
        # The last match remains in RAM after capture stops. A new grant is
        # for future games, including when the old one is analyzed again.
        if enabled and not self.study:
            self._study_excluded=self.rec.root.active
        if not enabled and self.pending:
            self.pending.study=b''
        self.study=enabled

    def study_allowed(self, identifier):
        return self.study and identifier!=self._study_excluded

    def _apply_listing(self,token,data,opt_ins=(),*,interactive=False):
        if not isinstance(data,dict) or type(data.get('available')) is not bool or not isinstance(data.get('rows'),list):
            raise StorageError(OFFLINE)
        binding=data.get('vaultBinding')
        if not isinstance(binding,str) or not re.fullmatch('[a-f0-9]{64}',binding):
            binding=''
        if self.pending:
            if ((self.token!=token and not (binding and binding==self.pending.binding))
                    or (binding and self.pending.binding and binding!=self.pending.binding)):
                raise StorageError('저장 대기 중인 경기를 기록한 Google 계정으로 다시 연결해 주세요.')
        rows={}
        for r in data['rows']:
            info=json.loads(base64.b64decode(r['info'],validate=True))
            if re.fullmatch('[a-f0-9]{32}',info['id']):
                rows[info['id']]=dict(info,expires=r['created']/1000+7*86400)
        if opt_ins and (self.cancel.is_set() or self.rec.shutdown.is_set()):
            raise StorageError('로그인이 취소됐어요.')
        if self.token!=token or (self.binding and binding and self.binding!=binding):
            self.reset(keep_pending=True)
        self.binding=binding
        self.rows=rows
        self._set_study(data.get('study') is True and data.get('studyTerms')==STUDY)
        beta=data.get('beta') is True and data.get('betaTerms')==BETA
        self.account_code=account_code(data.get('accountCode')) if data.get('accountTerms')==ACCOUNT else ''
        # Apply only explicit, new choices after Google authentication and account validation.
        grants=[t for t in opt_ins if (t==STUDY and not self.study) or (t==BETA and not beta) or (t==ACCOUNT and not self.account_code)]
        if grants:
            try:
                ack=self.transport('/participation',token,dict(accept=grants))
                if not isinstance(ack,dict) or ack.get('accepted')!=grants:
                    raise StorageError(OFFLINE)
                self._set_study(self.study or STUDY in grants)
                beta=beta or BETA in grants
                if ACCOUNT in grants:
                    self.account_code=account_code(ack.get('accountCode'))
                    if not self.account_code:
                        raise StorageError(OFFLINE)
            except NETWORK:
                self.setup_notice='선택 동의 저장을 확인하지 못했어요. 계정 관리에서 다시 연결해 확인하세요.'
        self.rec.beta.reset((self.rec.beta.since or time.time()) if beta else 0)
        self.study_message=''
        old_pending=data.get('pendingNotice')==NOTICE and not (self.study and beta)
        new_pending=data.get('accountPrompt') is True and not self.account_code
        self.only_account=new_pending and not old_pending
        self.notice_version=NOTICE2 if data.get('accountTerms')==ACCOUNT else NOTICE
        if not interactive and (old_pending or new_pending) and not self.notice_seen:
            self.notice_id=self.notice_id or secrets.token_hex(16)
        else:
            self.notice_id=''
        # Local display scope only. Never derive it from the session token,
        # vault binding or diagnostics consent, and never send it upstream.
        if not self._view_session:
            self._view_session=secrets.token_hex(16)
        # A different client can add boards without changing the list row,
        # its expiry or the evidence key. Reload just once on the next read.
        # Failed listings never invalidate a previously authorized packet.
        self.cached=None
        self._list_revision+=1
        self.token=token
        self.available=bool(data['available'])
        self.problem='' if self.available else FULL
        self.last_check=time.monotonic()
        self._probe_at=None
        if self.pending:
            if self.binding and not self.pending.binding:
                self.pending.binding=self.binding
            if not self.study:
                self.pending.study=b''
            if not self.account_code or self.account_match!=(self.pending.ident,self.account_code):
                self.pending.diagnostic=''
            self.available=False
            self.problem=HOLD
            self.pending.retry_at=0
            self.retry_if_due()
        self.rec.wake.set()

    def _restore_stopped(self):
        return (self.restore_stop.is_set() or self.rec.shutdown.is_set() or self.cancel.is_set()
                or self.busy or self.token or self.pending or self.rec.active)

    def _restore_once(self):
        # Never hold the account mutex over network I/O. A late response
        # must not sign an old user back in after a manual account change.
        requesting=False
        try:
            token=self.credentials.load()
            if self._restore_stopped():
                return False
            if not token:
                with self.mutex:
                    if not self._restore_stopped():
                        self.problem=''
                return False
            if not isinstance(token,str) or not re.fullmatch('[a-f0-9]{64}',token):
                raise StorageError(NO_AUTH)
            requesting=True
            data=self.transport('/list',token)
            requesting=False
            with self.mutex:
                if not self._restore_stopped():
                    self._apply_listing(token,data)
        except NETWORK as exc:
            with self.mutex:
                if self._restore_stopped():
                    return False
                self.fail(exc)
                return requesting and (isinstance(exc,(OSError,HTTPException))
                                       or isinstance(exc,StorageError) and exc.retryable)
        return False

    def restore(self):
        # Existing startup daemon only. Re-read the saved session on each
        # attempt so no credential or response is retained during backoff.
        with self.mutex:
            if self.restoring or self._restore_stopped():
                return
            self.restoring=True
        try:
            attempt=0
            while not self._restore_stopped() and self._restore_once():
                delay=RETRY_DELAYS[min(attempt,len(RETRY_DELAYS)-1)]
                attempt+=1
                with self.mutex:
                    if self._restore_stopped():
                        return
                    self.problem=f'보관함에 연결하지 못했어요. {delay}초 후 자동으로 다시 시도합니다.'
                if self.restore_stop.wait(delay):
                    return
        finally:
            self.restoring=False

    def login(self,remember,launch=None,opt_ins=()):
        try:
            challenge=self.transport('/challenge')
            def complete(data):
                with self.mutex:
                    if self.cancel.is_set() or self.rec.shutdown.is_set():
                        raise StorageError('로그인이 취소됐어요.')
                    token=self.transport('/login',payload=dict(data,notice=NOTICE2))['token']
                    if self.cancel.is_set() or self.rec.shutdown.is_set():
                        raise StorageError('로그인이 취소됐어요.')
                    try:
                        self.connect(token,opt_ins,interactive=True)
                    except StorageError as exc:
                        self.fail(exc)
                        raise
                    try:
                        self.credentials.remove()
                        if remember:
                            self.credentials.save(token)
                    except OSError:
                        self.setup_notice+=' 로그인 유지에 실패했어요. 이번 실행 동안만 연결됩니다.'
                        return
                    if launch and remember and not self.cancel.is_set() and not self.rec.shutdown.is_set():
                        try:
                            if not launch.status():
                                launch.configure(True)
                        except (OSError, ValueError):
                            self.setup_notice+=' 자동 실행을 켜지 못했어요. 게임 전에 헥스노트를 직접 열어 주세요.'
            google_login.authenticate(challenge,complete,self.cancel)
            if not self.token and not self.problem:
                self.problem='로그인이 취소되었거나 시간이 지났어요. 다시 시도하세요.'
        except NETWORK as exc:
            self.fail(exc)
        finally:
            self.busy=False
            # connect() cannot send inside the interactive login callback.
            # Finish authentication before retrying the recovered packet.
            if self.token and self.pending and not self.cancel.is_set():
                self.retry_if_due()
                self.rec.wake.set()

    def _notice(self, payload):
        # The UI handle is random, local and invalidated on account changes.
        if not self.token or not self.notice_id or payload.get('id')!=self.notice_id:
            raise StorageError('계정 상태가 바뀌었어요. 보관함에서 설정을 확인하세요.')
        if payload['action']=='notice-seen':
            if self.notice_seen or set(payload)!={'action','id'}:
                raise StorageError('안내 상태를 확인하세요.')
            ack=self.transport('/participation',self.token,dict(seen=self.notice_version))
            if not isinstance(ack,dict) or ack.get('seen')!=self.notice_version:
                raise StorageError(OFFLINE)
            self.notice_seen=True
            return
        choices=payload.get('optIns')
        if not self.notice_seen or not choices or not valid_choices(choices):
            raise StorageError('참여할 항목을 선택하세요.')
        if self.only_account and choices!=[ACCOUNT]:
            raise StorageError('계정별 진단 선택을 확인하세요.')
        granted={STUDY:self.study,BETA:self.rec.beta.since,ACCOUNT:self.account_code}
        grants=[t for t in choices if not granted[t]]
        if grants:
            ack=self.transport('/participation',self.token,dict(accept=grants))
            if not isinstance(ack,dict) or ack.get('accepted')!=grants:
                raise StorageError(OFFLINE)
            if ACCOUNT in grants:
                self.account_code=account_code(ack.get('accountCode'))
                if not self.account_code:
                    raise StorageError(OFFLINE)
            if STUDY in grants:
                self._set_study(True)
                self.study_message='다음 경기부터 참여합니다.'
            if BETA in grants:
                self.rec.beta.reset(time.time())
        self.notice_id=''

    def action(self,payload,*,startup=None):
        op=payload.get('action')
        if op=='cancel':
            self.restore_stop.set()
            self.cancel.set()
            if self.restoring and not self.busy and not self.token:
                self.problem=''
            return
        with self.mutex:
            if self.busy or self.rec.active or self.rec.pending or self.rec.processing or self.rec._unit_resume or self.rec._snapshots:
                raise ValueError('기록과 복기가 끝나면 다시 시도하세요.')
            if op in ('logout','delete','refresh') and self._review_in_progress():
                raise ValueError('기록과 복기가 끝나면 다시 시도하세요.')
            if op in ('notice-seen','notice-accept'):
                try:
                    return self._notice(payload)
                except NETWORK as exc:
                    if isinstance(exc,StorageError):
                        raise
                    raise StorageError(OFFLINE) from exc
            if op=='login' and not self.token and payload.get('terms')==TERMS and payload.get('agree') is True:
                opt_ins=payload.get('optIns',[])
                if not valid_choices(opt_ins):
                    raise ValueError('선택 동의 항목을 확인하세요.')
                remember=payload.get('remember') is True
                launch=None
                if 'quickStart' in payload or 'autoLaunch' in payload:
                    if (payload.get('quickStart')!='personal-v1' or not remember or not self.quick_start_available()
                            or type(payload.get('autoLaunch')) is not bool):
                        raise ValueError('시작 설정이 변경됐어요. 다시 확인해 주세요.')
                    if payload['autoLaunch']:
                        if startup is None:
                            raise ValueError('TFT 자동 실행은 Windows 설치판에서만 지원합니다.')
                        launch=startup
                self.problem=self.setup_notice=''
                self.restore_stop.set()
                self.cancel.clear()
                self.busy=True
                threading.Thread(target=self.login,args=(remember,launch,tuple(opt_ins)),daemon=True).start()
            elif op=='discard' and self.pending and payload.get('confirm')=='DISCARD':
                self.pending=None
                self.account_match=None
                self.rec.root.clear()
                self.rec._preview.cache_clear()
                self.rec._listed.cache_clear()
                self.rec._summaries.clear()
                self.problem=''
                self.last_check=-CHECK_INTERVAL
                self._probe_at=None
                if self.token:
                    self.permitted()
                self.rec.wake.set()
            elif op=='logout' and self.restoring and not self.token:
                self.restore_stop.set()
                self.credentials.remove()
                self.problem=''
            elif op in ('logout','delete') and self.token:
                if op=='logout' and self.pending and payload.get('discardPending') is not True:
                    raise StorageError('저장 전 로그아웃하면 대기 중인 복기가 사라집니다. 먼저 저장을 다시 시도하세요.')
                if op=='delete' and payload.get('confirm')!='DELETE':
                    raise ValueError('삭제 확인이 필요합니다.')
                self.restore_stop.set()
                try:
                    self.transport('/'+op,self.token)
                except NETWORK as exc:
                    if op=='delete':
                        raise ValueError('서버에서 삭제를 확인하지 못했어요.') from exc
                self.reset()
                self.credentials.remove()
                self.problem=''
            elif op=='participation' and self.token and payload.get('terms')==ACCOUNT and type(payload.get('enable')) is bool:
                enabled=payload['enable']
                if not enabled and self.pending:
                    self.pending.diagnostic=''
                try:
                    res=self.transport('/participation',self.token,{'terms':ACCOUNT,'enable':enabled})
                    if 'accountCode' not in res or bool(account_code(res['accountCode']))!=enabled:
                        raise StorageError(OFFLINE)
                    self.account_code=account_code(res['accountCode'])
                    self.account_message='다음 경기부터 공유합니다.' if enabled else '계정별 진단 기록을 삭제했어요.'
                    self.account_match=None
                    self.notice_id=''
                except NETWORK as exc:
                    if not enabled:
                        self.account_code=''
                        self.account_match=None
                    raise StorageError('진단 변경을 확인하지 못했어요. 다시 연결한 뒤 확인해 주세요.') from exc
            elif op=='participation' and self.token and payload.get('terms')==STUDY and type(payload.get('enable')) is bool:
                enabled=payload['enable']
                if not enabled and self.pending:
                    self.pending.study=b''
                try:
                    res=self.transport('/participation',self.token,{'terms':STUDY,'enable':enabled})
                    if res.get('study') is not enabled:
                        raise StorageError(OFFLINE)
                    self._set_study(enabled)
                    self.study_message='다음 경기부터 참여합니다.' if enabled else '참여를 해제하고 연구 표본을 삭제했어요.'
                except NETWORK as exc:
                    if not enabled:
                        self.study=False
                    raise StorageError('서버에서 변경을 확인하지 못했어요. 다시 연결하고 확인하세요.') from exc
            elif op=='refresh' and self.token:
                try:
                    self.connect(self.token)
                    self.setup_notice=''
                except NETWORK as exc:
                    self.fail(exc)
            elif op=='retry' and self.token:
                self.retry_if_due(force=True)
            else:
                raise ValueError('로그인 정보와 동의를 확인하세요.')

    def _review_in_progress(self):
        # Take the recorder lock only for this decision, never over a request.
        # A 401 from /check or /load would invalidate the current frame store.
        with self.rec.lock:
            return self.rec.active or self.rec.review_busy(include_upload=False)

    def _read_failed(self,exc,*,check=False):
        # A previously healthy session gets one early check on the existing
        # TFT watcher. Never start capturing on the strength of a cached OK.
        ready,scheduled=self.available,self._probe_at
        self.fail(exc)
        if not self.token or self.pending:
            return
        now=time.monotonic()
        if check:
            self.last_check=now
        if isinstance(exc,(TimeoutError,ConnectionError)):
            if ready:
                self._probe_at=min(now+CHECK_RECOVERY_DELAY,self.last_check+CHECK_INTERVAL)
            elif scheduled is not None:
                # Further detail reads cannot reset the budget in either direction.
                self._probe_at=now+CHECK_INTERVAL if check else scheduled
        elif not check and (ready or scheduled is not None):
            # An HTTP refusal (including 429), invalid body or expired record
            # cannot inherit an earlier fast retry.
            self.last_check=now

    def permitted(self):
        if not self.token or self.busy:
            return False
        with self.mutex:
            if self.pending or not self.token or self.busy or self.rec.shutdown.is_set() or self._review_in_progress():
                return False
            now=time.monotonic()
            due=self._probe_at if self._probe_at is not None else self.last_check+CHECK_INTERVAL
            if now>=due:
                try:
                    result=self.transport('/check',self.token)
                    if not isinstance(result,dict) or type(result.get('available')) is not bool:
                        raise StorageError(OFFLINE)
                    self.last_check=time.monotonic()
                    self._probe_at=None
                    self.available=result['available']
                    self.problem='' if self.available else FULL
                except NETWORK as exc:
                    self._read_failed(exc,check=True)
            return self.available and bool(self.token) and not self.rec.shutdown.is_set()

    def history(self,limit,exclude):
        pending=self.pending
        rows=[s for i,s in self.rows.copy().items() if i!=exclude and s['expires']>time.time()]
        rows.sort(key=lambda r:r['started'],reverse=True)
        return [dict(s,uploadPending=True) if pending and s['id']==pending.ident else s for s in rows[:limit]],len(rows)

    def start_diagnostics(self, identifier):
        # Bind only at capture start, never when an older game is opened or edited.
        self.account_match=(identifier,self.account_code) if self.account_code else None

    def incident(self,kind,identifier=None):
        code,token=self.account_code,self.token
        if not code or not token or (identifier and self.account_match!=(identifier,code)):
            return
        now=time.monotonic()
        if now-self.incidents.get(kind,-1e9)<300:
            return
        self.incidents[kind]=now
        def deliver():
            if self.token==token and self.account_code==code and not self.rec.shutdown.is_set():
                with contextlib.suppress(*NETWORK):
                    self.transport('/incident',token,[code,kind])
        threading.Thread(target=deliver,daemon=True).start()

    def account_header(self,match,units):
        if not self.account_code or self.account_match!=(match['id'],self.account_code):
            return ''
        try:
            patch=str(match.get('patch',''))
            if not re.fullmatch(r'[0-9]{1,3}\.[0-9]{1,3}[a-z]?',patch):
                patch='na'
            rows=(units or {}).get('groups') or {}
            version=beta_stats.VERSION.read_text(encoding='ascii').strip()
            counters=[version,*beta_stats.metrics(match,rows)]
            return base64.b64encode(json.dumps([self.account_code,patch,bool(rows),counters],
                                    separators=(',',':')).encode()).decode()
        except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError,OverflowError):
            self.account_message='진단 수치를 계산하지 못했어요.'
            return ''

    def save(self,match,summary,key,units=None,catalog=None):
        ident=match['id']
        partial=match.get('partialReview') is True and not summary['analyzed']
        if not self.token or not match.get('inMemory') or not match.get('ended') or not (summary['analyzed'] or partial):
            return
        if units is not None and units.get('evidenceKey')!=key:
            return
        with self.mutex:
            if not self.token or self.rec.root.active!=ident or self.rec.active:
                return
            stored=self.rows.get(ident,{})
            slots=board_slots(units)
            receipt=self._receipt if self.saved==ident else None
            known=receipt.slots if receipt else frozenset()
            visible=None
            openings=proof=None
            repairing=False
            def reopenable():
                nonlocal visible
                if visible is None:
                    from recordings import _restored_boards
                    visible=board_slots(_restored_boards(match,units)) if slots else frozenset()
                return visible
            def improves(previous):
                nonlocal openings,proof,repairing
                if slots!=previous.slots:
                    return slots > previous.slots
                if previous.visible_slots!=slots and reopenable() > previous.visible_slots:
                    return True
                if (not slots or not previous.repair_proof or previous.gear_size<0
                        or _gear_size(units)<=previous.gear_size):
                    return False
                # Check inexpensive counts before hashing. Never re-pack or
                # re-upload on ordinary repeat reads of a completed match.
                if openings is None:
                    openings=_opening_racks(match,units)
                if openings==previous.opening_racks or _loses_racks(previous.opening_racks,openings):
                    return False
                if proof is None:
                    proof=_repair_proof(match,units,openings)
                if previous.repair_proof < proof:
                    repairing=True
                    return True
                return False
            if self.units_saved==(ident,key) and not (receipt and improves(receipt)):
                return
            if stored and type(stored.get('analyzed')) is int and stored['analyzed']>summary['analyzed']:
                return
            if partial and (not self.rec.auto_analyze or (stored and not stored.get('partialReview'))):
                return
            same_report=(self.saved==ident and stored.get('evidenceKey')==key
                         and stored.get('analyzed')==summary['analyzed']
                         and (partial or not stored.get('partialReview')))
            if units is None and same_report:
                return
            prior=self.pending
            if prior and (prior.ident!=ident or partial or prior.analyzed>summary['analyzed']
                          or (prior.raw and prior.key==key and prior.analyzed==summary['analyzed']
                              and not prior.partial and (prior.boards or not units) and not improves(prior))):
                return
            if repairing and ((prior and (prior.key!=key or prior.blocked)) or (not prior and not self.available)):
                return
            # /save replaces a whole match. A pass may skip a failed round
            # and add a different one even when the report count increased.
            # Keep the intact packet instead of mixing two evidence versions.
            saved_boards=stored.get('hasBoards') is True
            pending_boards=bool(prior and prior.raw and prior.boards)
            # An unchanged round number can conceal an invalid capture link.
            # Check what a fresh client could actually reopen, without keeping
            # another copy of the boards or reviving a corrected scout view.
            visible=reopenable()
            if openings is None:
                openings=_opening_racks(match,units)
            same_saved=receipt and receipt.row.get('evidenceKey')==key
            same_pending=pending_boards and prior.key==key
            if (((saved_boards or pending_boards) and not slots) or not known.issubset(slots)
                    or (pending_boards and not prior.slots.issubset(slots))
                    or (same_saved and (not receipt.visible_slots.issubset(visible)
                                        or _loses_racks(receipt.opening_racks,openings)))
                    or (same_pending and (not prior.visible_slots.issubset(visible)
                                          or _loses_racks(prior.opening_racks,openings)))):
                if saved_boards and not prior and self.available:
                    self.problem=KEPT_BOARDS
                return
            if (units and prior and prior.omitted_digest and prior.key==key and prior.analyzed==summary['analyzed']
                    and prior.omitted_digest==_omitted_digest(match,units)):
                return
            if (units and same_report and self.omitted_digest
                    and self.omitted_digest==_omitted_digest(match,units)):
                return
            # Replace a first, report-only version with the finished board packet.
            # Repeated UI reads must not bypass server backoff or resend a study.
            item=PendingUpload(ident,key,bool(units),self.binding,summary['analyzed'],partial=partial,slots=slots,
                               opening_racks=openings,visible_slots=visible,gear_size=_gear_size(units) if slots else -1,
                               repair_proof=proof if proof is not None else _repair_proof(match,units,openings))
            if receipt:
                item.base_digest=receipt.digest
            if prior:
                item.failures,item.retry_at=prior.failures,prior.retry_at
                item.quota_wait=prior.quota_wait
                item.base_digest=prior.base_digest
                item.previous_digest=prior.previous_digest
            # A failed promotion must never replace a sendable packet.
            if not prior:
                self.pending=item
            available=self.available
            self.available=False
            self.problem='서버에 복기를 저장하는 중이에요. 저장이 끝날 때까지 앱을 열어 주세요.'
            try:
                crops=[]
                if units:
                    with contextlib.suppress(OSError,TypeError,KeyError,ValueError,IndexError,AttributeError):
                        crops=samples(match,units,self.rec.root/ident,lambda:self.rec.active)
                omitted=False
                try:
                    raw,sample_count=server_packet(match,units,catalog,crops)
                except NETWORK as exc:
                    if not units or (prior and prior.raw):
                        raise
                    if saved_boards or same_report:
                        self.pending=prior
                        self.available=available
                        self.problem=KEPT_BOARDS if saved_boards else '복기는 저장했어요. 배치와 장비는 저장하지 못했어요.'
                        if same_report and isinstance(exc,StorageError) and str(exc)==TOO_LARGE:
                            self.omitted_digest=_omitted_digest(match,units)
                        return
                    # No prior report was sent while the game was still
                    # being analyzed. If the full packet is too large, the
                    # finished report alone can still be recovered.
                    raw,sample_count=server_packet(match,None,None,[])
                    if isinstance(exc,StorageError) and str(exc)==TOO_LARGE:
                        item.omitted_digest=_omitted_digest(match,units)
                    units=None
                    item.boards=False
                    item.slots=frozenset()
                    item.opening_racks=()
                    item.visible_slots=frozenset()
                    item.repair_proof=frozenset()
                    item.gear_size=-1
                    omitted=True
                info=dict(summary,archived=True,autoPending=False,status='complete',captures=0,
                          analysisError='',evidenceKey=key,hasBoards=bool(units),sampleCount=sample_count)
                if partial:
                    info.update(partialReview=True,analysisError=PARTIAL)
                if omitted:
                    info.update(boardUnavailable=True)
                metadata=base64.b64encode(json.dumps(info,separators=(',',':')).encode()).decode()
                if len(metadata)>4096:
                    raise StorageError(TOO_LARGE)
                item.raw,item.metadata=raw,metadata
                item.diagnostic=self.account_header(match,units)
            except NETWORK as exc:
                if not prior or not prior.raw:
                    item.blocked=True
                    self.pending=item
                self.incident(1,ident)
                self.fail(exc)
                return
            self.pending=item
            if repairing and prior and prior.study and self.study_allowed(ident):
                item.study=prior.study
            elif not (repairing and receipt) and self.study_allowed(ident) and units and catalog:
                self.study_message='이번 경기에서 기준에 맞는 표본이 없어요.'
                if units.get('_study'):
                    with contextlib.suppress(*NETWORK):
                        packet=dict(terms=STUDY,season=catalog['set'],version=catalog['dataVersion'],rows=units['_study'])
                        data=json.dumps(packet,separators=(',',':'),allow_nan=False).encode()
                        if len(data)<=STUDY_LIMIT:
                            item.study=data
                            self.study_message='복기 저장 후 연구 표본을 전송합니다.'
            if prior:
                self.problem=(FULL+' ' if item.quota_wait else '')+HOLD
            self.retry_if_due(prepared=True)

    def retry_if_due(self,*,force=False,prepared=False):
        """Upload the same bytes and match ID so an ambiguous ACK cannot duplicate a game."""
        with self.mutex:
            item=self.pending
            if (not item or item.blocked or not self.token or self.busy or self.rec.active
                    or self.rec.shutdown.is_set() or (not force and item.retry_at>time.monotonic())):
                return
            if not prepared and self._review_in_progress():
                return
            # A fresh /list on reconnect can reveal a complete server copy
            # that was unknown when this report was queued.
            existing=self.rows.get(item.ident,{})
            count=existing.get('analyzed')
            if ((type(count) is int and count>item.analyzed)
                    or (not item.boards and existing.get('hasBoards') is True)):
                if (item.boards or existing.get('evidenceKey')!=item.key or type(count) is not int
                        or count!=item.analyzed or existing.get('expires',0)<=time.time()):
                    item.blocked=True
                    self.problem=BOARD_CONFLICT
                    return
                self.saved=item.ident
                self.units_saved=(item.ident,existing.get('evidenceKey'))
                self._receipt=None
                self.pending=None
                self.omitted_digest=b''
                self.cached=None
                self.last_check=-CHECK_INTERVAL
                self._probe_at=None
                self.problem='서버에서 같은 경기의 복기와 배치를 확인했어요.'
                self.rec.wake.set()
                return
            item.retrying=True
            headers={'X-Match':item.ident,'X-Info':item.metadata}
            if item.diagnostic and self.account_code and self.account_match==(item.ident,self.account_code):
                headers['X-Account-Stats']=item.diagnostic
            try:
                if item.quota_wait:
                    if self.transport('/check',self.token)['available'] is not True:
                        raise StorageError(FULL)
                    item.quota_wait=False
                # /list replaces row objects. Only a re-listed board can
                # require this read. Neither analyzed nor evidenceKey tells
                # us which round boards made it into a different packet.
                if (item.boards and existing.get('hasBoards') is True
                        and (not self._receipt or existing is not self._receipt.row)):
                    remote=self.transport('/load',self.token,headers={'X-Match':item.ident})
                    if not isinstance(remote,bytes) or not remote or len(remote)>LIMIT:
                        raise StorageError(OFFLINE)
                    if remote!=item.raw and hashlib.sha256(remote).digest() not in (item.base_digest,item.previous_digest):
                        item.blocked=True
                        self.problem=BOARD_CONFLICT
                        return
                # A timeout can follow a successful write. Only a packet
                # actually sent can explain the server copy seen on refresh.
                item.previous_digest=hashlib.sha256(item.raw).digest()
                res=self.transport('/save',self.token,item.raw,headers)
                if (not isinstance(res,dict) or type(res.get('created')) is not int or res['created']<=0
                        or res['created']>253402300799999 or type(res.get('available')) is not bool):
                    raise StorageError(OFFLINE)
                if res['created']/1000+7*86400<=time.time():
                    raise StorageError(EXPIRED)
                info=json.loads(base64.b64decode(item.metadata))
                if 'X-Account-Stats' in headers:
                    self.account_message='계정별 진단 공유 완료' if res.get('shared') else '진단 공유를 확인하지 못했어요.'
                self.rows[item.ident]=dict(info,expires=res['created']/1000+7*86400)
                self._receipt=(BoardReceipt(self.rows[item.ident],item.slots,item.previous_digest,
                                            item.opening_racks,item.visible_slots,item.repair_proof,item.gear_size)
                               if item.boards else None)
                self.available=res['available']
                self.saved=item.ident
                self.units_saved=(item.ident,item.key) if item.boards else None
                self.omitted_digest=item.omitted_digest
                self.cached=None
                self.last_check=time.monotonic()
                self._probe_at=None
                self.problem='' if self.available else FULL
                if info.get('boardUnavailable') and self.available:
                    self.problem='복기는 저장했어요. 기물 배치는 저장할 수 없어 이번 기록에서 제외했어요.'
                self.pending=None
                self.rec.wake.set()
            except NETWORK as exc:
                delay=RETRY_DELAYS[min(item.failures,len(RETRY_DELAYS)-1)]
                item.failures+=1
                if isinstance(exc,StorageError) and str(exc)==FULL:
                    item.quota_wait=True
                if item.quota_wait:
                    delay=RETRY_DELAYS[-1]
                item.blocked=isinstance(exc,StorageError) and str(exc) in (TOO_LARGE,EXPIRED)
                item.retry_at=time.monotonic()+delay
                self.incident(1,item.ident)
                self.fail(exc)
                return
            finally:
                item.retrying=False
            # Ancillary research is opt-in, bounded, and never a reason to retry a saved match.
            if item.study and self.study_allowed(item.ident) and not self.rec.active and not self.rec.shutdown.is_set():
                try:
                    ack=self.transport('/study',self.token,json.loads(item.study),{'X-Match':item.ident})
                    self.study_message=f"이번 경기 연구 표본 {int(ack['accepted'])}개 전송 완료"
                except NETWORK:
                    self.study_message='복기는 저장했어요. 연구 표본은 전송을 확인하지 못했어요.'

    def load(self,identifier,*,boards=False,detail=False):
        with self.mutex:
            view=self._view_session
            def archive_entry(record=None):
                row=self.rows.get(identifier,{})
                if record is not None and (row.get('started')!=record.get('started')
                        or row.get('patch')!=record.get('patch')
                        or row.get('rounds')!=len(record['groups'])):
                    return None
                if (row.get('archived') is True and row.get('status')=='complete'
                        and row.get('hasBoards') is True and not row.get('boardUnavailable')
                        and not row.get('partialReview') and not row.get('previousReview')
                        and not row.get('uploadPending') and not row.get('recoveredEnd')
                        and not (self.pending and self.pending.ident==identifier)
                        and isinstance(row.get('started'),str) and row['started']
                        and isinstance(row.get('evidenceKey'),str)
                        and re.fullmatch('[0-9a-f]{64}',row['evidenceKey'])):
                    return fields(row,'id started evidenceKey expires')
            def authorized():
                row=self.rows.get(identifier,{})
                expires=row.get('expires')
                return (self.token and view and self._view_session==view and row.get('id')==identifier
                        and type(expires) in (float,int) and math.isfinite(expires) and expires>time.time())
            if not authorized():
                return None
            if not self.cached or self.cached['record']['id']!=identifier:
                if self._review_in_progress():
                    if detail and authorized():
                        raise DetailUnavailable(view,archive_entry())
                    return None
                try:
                    payload=self.transport('/load',self.token,headers={'X-Match':identifier})
                except NETWORK as exc:
                    self._read_failed(exc)
                    temporary=(isinstance(exc,(OSError,HTTPException))
                               or isinstance(exc,StorageError) and exc.retryable)
                    if detail and temporary and authorized():
                        raise DetailUnavailable(view,archive_entry()) from None
                    return None
                try:
                    loaded=decode(payload,identifier)
                except NETWORK as exc:
                    self._read_failed(exc)
                    return None
                if not authorized():
                    return None
                # Recognition inputs can stay identical when a later board
                # pass picks a different opening. Bind both HTTP responses to
                # the exact packet, never to a value supplied by the archive.
                loaded.pop('portraitKey',None)
                if loaded.get('samples'):
                    loaded['portraitKey']=hashlib.sha256(payload).hexdigest()
                self.cached=loaded
            record=self.cached['record']
            eligible=_portrait_indices(record,self.cached.get('boards'))
            samples=[s for s in self.cached.get('samples',[])[:12]
                     if isinstance(s,list) and s and type(s[0]) is int and s[0] in eligible]
            result=dict(self.cached['boards'] or {'groups':{}}) if boards else dict(record,samples=samples)
            result.pop('portraitKey',None)
            if samples and (key:=self.cached.get('portraitKey')):
                result['portraitKey']=key
            if boards:
                return result if authorized() else None
            # Never trust a compatibility signal from storage. The display
            # scope belongs only to this one local, authorized HTTP response.
            result.pop('legacyEvidence',None)
            if detail and (entry:=archive_entry(record)):
                from recordings import verified_jump_detail
                with contextlib.suppress(KeyError,TypeError,ValueError,IndexError,AttributeError):
                    if verified_jump_detail(record,self.cached.get('boards'),entry['evidenceKey'],samples):
                        result['legacyEvidence']=dict(evidenceKey=entry['evidenceKey'],viewSession=view,
                                                      expires=entry['expires'])
            return result if authorized() else None
