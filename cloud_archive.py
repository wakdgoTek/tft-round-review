"""Google-scoped server archive. No photo cache, offline DB or retry files."""
import base64
import contextlib
from http.client import HTTPSConnection, HTTPException
import io
import json
import re
import secrets
import threading
import time
import zlib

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
NETWORK = (OSError, HTTPException, ValueError, KeyError, TypeError, zlib.error)
OFFLINE = '서버에 연결할 수 없어요. PC에 저장하지 않습니다.'
FULL = '무료 보관 한도에 도달해 새 기록을 중지했어요.'
NO_AUTH = '로그인이 만료됐어요. Google로 다시 연결하세요.'


def valid_choices(choices):
    return (isinstance(choices,list) and len(choices)<=3 and all(t in (STUDY,BETA,ACCOUNT) for t in choices)
            and len(set(choices))==len(choices))


class StorageError(ValueError):
    pass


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
            raise StorageError({401:NO_AUTH,403:'약관을 다시 확인하세요.',413:'한 경기의 보관 용량을 초과했어요.',
                429:'요청이 많아요. 잠시 후 다시 확인하세요.',507:FULL,
                503:'Google 로그인 서비스가 아직 준비되지 않았어요.'}.get(r.status,OFFLINE))
        raw=r.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:
            raise StorageError(OFFLINE)
        return raw if path=='/load' else json.loads(raw)
    finally:
        conn.close()


def _crop_target(gear, row, team):
    """Choose one original point, never a delayed or reconstructed position."""
    points = gear.get('points', ())
    aspect = gear.get('aspect', 1.78)
    choices = []
    for index, point in enumerate(points):
        if point.get('team') != team:
            continue
        x, y = point['x'], point['y']
        if not (.30 < x < .70 and (.07 < y < .29 if team else .28 < y < .57)):
            continue
        def same(p):
            return (p.get('team') == team and not p.get('frame')
                    and abs(p['x'] - x)*aspect < .006 and abs(p['y'] - y) < .006)
        if point.get('frame') or sum(same(p) for p in points) != 1:
            continue
        racks = [h for h in gear.get('holders', ()) if same(h)]
        if len(racks) > 1:
            continue
        h = racks[0] if racks else {}
        named = h.get('unitId') or any(same(v) and v.get('id')
                  for key in ('bodyMatches','positionMatches') for v in row.get(key, ()))
        items = min(3, len(h.get('items', ())))
        # Preserve a useful image where a correction would otherwise be blind.
        priority = (4 if not named else 0) + items
        choices.append((priority, -index, point))
    if choices:
        priority, negative, point = max(choices)
        return priority, -negative, point


def crop_plan(match, units, paused):
    """Rank metadata only. Never decode more than six two-sided game frames."""
    from recordings import combat_slot
    from unit_evidence import verified_opening
    ranked = []
    if match.get('recoveredEnd'):
        return []
    for pos, g in enumerate(match['groups']):
        if paused():
            return []
        if not re.fullmatch('[34]-[12356]', str(g.get('stage',''))):
            continue
        row=units.get('groups',{}).get(str(g['index'])) or {}
        if (g.get('error') or (g.get('review') or {}).get('viewBlocked')
                or row.get('stage', g['stage']) != g['stage']):
            continue
        gear=row.get('gear') or {}
        slot=combat_slot(g,gear.get('capture'))
        if not slot or not verified_opening(g,slot) or slot in g.get('compactShopFrames',[]):
            continue
        try:
            choices = [(team, *pick) for team in (1, 0) if (pick := _crop_target(gear, row, team))]
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if choices:
            priority = sum(score + 1 + (2 if team and score > 4 else 0)
                           for team, score, _, _ in choices)
            ranked.append((-priority, pos, g['index'], slot, choices))
    return sorted(sorted(ranked)[:6], key=lambda choice:choice[1])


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


def encode(match,units,catalog,crops):
    record=record_for_storage(match)
    boards=fields(units or {},'groups final patch version catalogRevision evidenceKey revision lineupRevision')
    if boards and catalog:
        boards['dictionary']=dictionary(catalog)
    # Clean structured reports before attaching the strictly bounded JPEG samples.
    packet=clean({'record':record,'boards':boards})
    packet['samples']=crops
    return zlib.compress(json.dumps(packet,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode(),3)


def decode(raw,ident):
    if len(raw)>LIMIT:
        raise StorageError('보관된 경기 크기를 확인하세요.')
    z=zlib.decompressobj()
    value=z.decompress(raw,8*1024*1024)
    if not z.eof or z.unused_data:
        raise StorageError('보관된 경기를 읽을 수 없어요.')
    result=json.loads(value)
    if result['record']['id']!=ident or not result['record'].get('archived'):
        raise StorageError('경기 정보가 일치하지 않아요.')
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
        self.study_message=''
        self.token=''
        self.problem=''
        self.busy=False
        self.available=False
        self.last_check=0
        self.rows={}
        self.saved=self.units_saved=self.cached=None
        self.cancel=threading.Event()

    def quick_start_available(self):
        return (not self.token and self.rec.enabled and self.rec.auto_analyze and self.rec.provider=='builtin'
                and not self.rec.settings.exists())

    def snapshot(self):
        return dict(connected=bool(self.token),busy=self.busy,available=self.available,terms=TERMS,
                    accountCode=self.account_code,accountMessage=self.account_message,onlyAccount=self.only_account,
                    study=self.study,studyMessage=self.study_message,quickStart=self.quick_start_available(),
                    setupNotice=self.setup_notice,optionNotice='' if self.notice_seen else self.notice_id)

    def reset(self):
        self.rec.beta.reset(0)
        self.rows.clear()
        self.saved=self.units_saved=self.cached=None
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
        self.available=False
        self.last_check=0
        self.rec.root.clear()
        self.rec._preview.cache_clear()
        self.rec._listed.cache_clear()
        self.rec._summaries.clear()

    def fail(self,exc):
        self.problem=str(exc) if isinstance(exc,StorageError) else OFFLINE
        self.available=False
        if self.problem==NO_AUTH:
            self.reset()
            with contextlib.suppress(OSError):
                self.credentials.remove()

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
        rows={}
        for r in data['rows']:
            info=json.loads(base64.b64decode(r['info'],validate=True))
            if re.fullmatch('[a-f0-9]{32}',info['id']):
                rows[info['id']]=dict(info,expires=r['created']/1000+7*86400)
        if opt_ins and (self.cancel.is_set() or self.rec.shutdown.is_set()):
            raise StorageError('로그인이 취소됐어요.')
        if self.token!=token:
            self.reset()
        self.rows=rows
        self.study=data.get('study') is True and data.get('studyTerms')==STUDY
        beta=data.get('beta') is True and data.get('betaTerms')==BETA
        self.account_code=account_code(data.get('accountCode')) if data.get('accountTerms')==ACCOUNT else ''
        # Apply only explicit, new choices after Google authentication and account validation.
        grants=[t for t in opt_ins if (t==STUDY and not self.study) or (t==BETA and not beta) or (t==ACCOUNT and not self.account_code)]
        if grants:
            try:
                ack=self.transport('/participation',token,dict(accept=grants))
                if not isinstance(ack,dict) or ack.get('accepted')!=grants:
                    raise StorageError(OFFLINE)
                self.study=self.study or STUDY in grants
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
        self.token=token
        self.available=bool(data['available'])
        self.problem='' if self.available else FULL
        self.last_check=time.monotonic()
        self.rec.wake.set()

    def restore(self):
        try:
            with self.mutex:
                token=self.credentials.load()
                if token:
                    self.connect(token)
        except NETWORK as exc:
            self.fail(exc)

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
                    self.connect(token,opt_ins,interactive=True)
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
            if not self.token:
                self.problem='로그인이 취소되었거나 시간이 지났어요. 다시 시도하세요.'
        except NETWORK as exc:
            self.fail(exc)
        finally:
            self.busy=False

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
                self.study=True
                self.study_message='다음 경기부터 참여합니다.'
            if BETA in grants:
                self.rec.beta.reset(time.time())
        self.notice_id=''

    def action(self,payload,*,startup=None):
        op=payload.get('action')
        if op=='cancel':
            self.cancel.set()
            return
        with self.mutex:
            if self.busy or self.rec.active or self.rec.pending or self.rec.processing or self.rec._unit_resume or self.rec._snapshots:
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
                self.cancel.clear()
                self.busy=True
                threading.Thread(target=self.login,args=(remember,launch,tuple(opt_ins)),daemon=True).start()
            elif op in ('logout','delete') and self.token:
                if op=='delete' and payload.get('confirm')!='DELETE':
                    raise ValueError('삭제 확인이 필요합니다.')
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
                try:
                    res=self.transport('/participation',self.token,{'terms':STUDY,'enable':enabled})
                    if res.get('study') is not enabled:
                        raise StorageError(OFFLINE)
                    self.study=enabled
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
            else:
                raise ValueError('로그인 정보와 동의를 확인하세요.')

    def permitted(self):
        if not self.token or self.busy:
            return False
        with self.mutex:
            now=time.monotonic()
            if now-self.last_check>=60:
                self.last_check=now
                try:
                    self.available=self.transport('/check',self.token)['available'] is True
                    self.problem='' if self.available else FULL
                except NETWORK as exc:
                    self.fail(exc)
            return self.available and bool(self.token)

    def history(self,limit,exclude):
        rows=[s for i,s in self.rows.copy().items() if i!=exclude and s['expires']>time.time()]
        rows.sort(key=lambda r:r['started'],reverse=True)
        return rows[:limit],len(rows)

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
        if not self.token or not match.get('inMemory') or not match.get('ended') or not summary['analyzed']:
            return
        if units is not None and units.get('evidenceKey')!=key:
            return
        with self.mutex:
            if not self.token or self.rec.root.active!=ident or self.rec.active or self.units_saved==(ident,key):
                return
            if units is None and self.saved==ident and self.rows[ident].get('evidenceKey')==key:
                return
            try:
                crops=samples(match,units,self.rec.root/ident,lambda:self.rec.active) if units else []
                raw=encode(match,units,catalog,crops)
                # An optional preview must never crowd out the board and review.
                if crops and len(raw)>LIMIT:
                    crops=[]
                    raw=encode(match,units,catalog,crops)
                if len(raw)>LIMIT:
                    raise StorageError('경기 보관 용량 512 KiB를 초과했어요. PC에는 저장하지 않았어요.')
                info=dict(summary,archived=True,autoPending=False,status='complete',captures=0,
                          analysisError='',evidenceKey=key,hasBoards=bool(units),sampleCount=len(crops))
                metadata=base64.b64encode(json.dumps(info,separators=(',',':')).encode()).decode()
                headers={'X-Match':ident,'X-Info':metadata}
                packet=self.account_header(match,units)
                if packet:
                    headers['X-Account-Stats']=packet
                res=self.transport('/save',self.token,raw,headers)
                if packet:
                    self.account_message='계정별 진단 공유 완료' if res.get('shared') else '진단 공유를 확인하지 못했어요.'
                self.rows[ident]=dict(info,expires=res['created']/1000+7*86400)
                self.available=bool(res['available'])
                self.saved=ident
                self.units_saved=(ident,key) if units else None
                self.cached=None
                self.problem='' if self.available else FULL
                if self.study and units and catalog and not self.rec.active:
                    rows=units.get('_study')
                    self.study_message='이번 경기에서 기준에 맞는 표본이 없어요.'
                    if rows:
                        try:
                            packet=dict(terms=STUDY,season=catalog['set'],version=catalog['dataVersion'],rows=rows)
                            ack=self.transport('/study',self.token,packet,{'X-Match':ident})
                            self.study_message=f"이번 경기 연구 표본 {int(ack['accepted'])}개 전송 완료"
                        except NETWORK:
                            self.study_message='복기는 저장했어요. 연구 표본은 전송을 확인하지 못했어요.'
            except NETWORK as exc:
                self.incident(1,ident)
                self.fail(exc)

    def load(self,identifier,*,boards=False):
        with self.mutex:
            if not self.token or self.rows.get(identifier,{}).get('expires',0)<=time.time():
                return None
            if not self.cached or self.cached['record']['id']!=identifier:
                try:
                    payload=self.transport('/load',self.token,headers={'X-Match':identifier})
                    self.cached=decode(payload,identifier)
                except NETWORK as exc:
                    self.fail(exc)
                    return None
            if boards:
                return self.cached['boards'] or {'groups':{}}
            return dict(self.cached['record'],samples=self.cached.get('samples',[])[:12])
