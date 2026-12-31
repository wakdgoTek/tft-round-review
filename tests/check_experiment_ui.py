"""Offline Edge integration test for the local server and experiment worker."""
from contextlib import contextmanager
from pathlib import Path
import re
import tempfile
import threading
from time import perf_counter
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

import app
from tft_stats import TftStats


@contextmanager
def session(browser, folder, errors, recorder=None, startup=None, actions=None):
    with app.ThreadingHTTPServer(('127.0.0.1', 0), app.ReviewHandler) as server:
        server.tft_stats = TftStats(folder)
        server.recorder = recorder
        server.startup = startup
        if actions:
            from unittest.mock import Mock
            server.window_actions = actions
            server.app_updater = Mock()
            server.app_updater.snapshot.return_value = dict(phase='current',version='0.73.2',message='최신')
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        page = browser.new_page(viewport={'width': 1370, 'height': 980}, locale='ko-KR')
        page.set_default_timeout(6000)
        page.on('pageerror', lambda error: (errors.append(str(error)), print('Page error', error)))
        base = f'http://127.0.0.1:{server.server_port}'
        page.route('**/*', lambda r: r.continue_() if r.request.url.startswith(base + '/') else r.abort())
        page.route('**/api/catalog/refresh', lambda r: r.fulfill(json=app.catalog.load()))
        try:
            page.goto(base + '/')
            yield page
        finally:
            page.close()
            server.shutdown()
            thread.join()


def button(page, name):
    return page.get_by_role('button', name=name, exact=True)


def check_gear_confirmation(browser,folder):
    errors=[]
    with session(browser,folder,errors) as p:
        p.set_viewport_size({'width':1366,'height':768})
        p.evaluate("""async()=>{
          const sample=await (await fetch('/demo.json')).json();
          const {roster,gear}=await GearAdvice.data();
          delete sample.catalogRevision;
          sample.analysisProvider='local';
          sample.boards={own:{coverage:'미확인',units:[]},opponent:{coverage:'미확인',units:[]}};
          const session=new Map();
          const editStore={getItem:k=>session.get(k)??null,setItem:(k,v)=>session.set(k,v)};
          window.rackEdits=()=>Array.from(session.values(),v=>JSON.parse(v).records).flat();
          window.openRecovered=(kind='pair',frame='opening.3')=>{
            const p={team:1,x:.5,y:.239},id='DA_Draven19';
            const ids=['glove','rolled'].includes(kind)?['DA_ThiefsGloves','DA_Bloodthirster','DA_Deathblade']:
              kind==='result'?['DA_Deathblade','DA_InfinityEdge','DA_Bloodthirster']:
              ['DA_Deathblade','DA_Deathblade'];
            const icons=ids.map((id,i)=>({id,similarity:.92}));
            if(kind==='result')Object.assign(icons[2],{fromResult:true,similarity:0});
            else if(!['clear','rolled'].includes(kind))Object.assign(icons[kind==='glove'?0:1],{recovered:true,similarity:.68});
            const row={bars:[0,1],confirmed:[1],teams:[[],[{id,source:'교전 스킬 추정'}]],
              gear:{version:gear.version,patch:roster.patchAtSync,aspect:2,capture:1,
                points:[p],holders:[{...p,unitId:id,unitSource:'교전 장비·결과 대조',items:icons}]}};
            renderReport(sample,null,false,{key:'proof.'+kind,status:'complete',patch:roster.patchAtSync,
              editStore,frameKey:()=>frame,frames:[],image:()=>null,recognize:async()=>({row})});
          };
          window.openRecovered();
        }""")
        tile=p.locator('.enemy .occupied').first
        detail=p.locator('#report .arena-detail:visible')
        confirm=button(p,'장비 그대로 확인')
        tile.click()
        expect(detail).to_contain_text('아이콘 추정')
        button(p,'장비·성급 수정').click()
        p.keyboard.press('Escape')
        assert not p.evaluate('rackEdits().length')
        button(p,'장비·성급 수정').click()
        button(p,'2성').click()
        button(p,'이 라운드에 적용').click()
        expect(detail).to_contain_text('아이콘 추정')
        assert p.evaluate('rackEdits()[0].load.ids') is None
        expect(confirm).to_be_visible()
        confirm.press('Enter')
        expect(detail).to_contain_text('장비 직접')
        expect(detail).not_to_contain_text('아이콘 추정')
        expect(confirm).to_have_count(0)
        assert p.evaluate('rackEdits()[0].load') == dict(
            ids=['DA_Deathblade','DA_Deathblade'],stars=2,unit='DA_Draven19')
        detail.locator('.edit-feedback button').click()
        expect(confirm).to_be_visible()
        expect(tile.locator('.board-rank')).to_have_text('★★')
        confirm.click()
        p.evaluate('openRecovered()')
        tile.click()
        expect(detail).to_contain_text('장비 직접')
        expect(tile.locator('.gear-icon')).to_have_count(2)
        p.evaluate("openRecovered('pair','opening.4')")
        tile.click()
        expect(confirm).to_be_visible()
        p.evaluate("openRecovered('clear')")
        tile.click()
        expect(confirm).to_have_count(0)
        p.evaluate("openRecovered('result')")
        tile.click()
        expect(detail).to_contain_text('최종 결과만')
        confirm.click()
        expect(detail).not_to_contain_text('최종 결과만')
        expect(tile.locator('.gear-icon')).to_have_count(3)
        p.evaluate("openRecovered('glove')")
        tile.click()
        button(p,'장갑만 확인').click()
        expect(tile.locator('.gear-icon')).to_have_count(1)
        assert p.evaluate('rackEdits().at(-1).load.ids')==['DA_ThiefsGloves']
        p.evaluate("openRecovered('rolled')")
        expect(tile.locator('.gear-icon')).to_have_count(3)
        tile.click()
        expect(detail).to_contain_text('임시 장비')
        assert detail.inner_text().count('(임시 장비)')==2
        button(p,'이 교전 실험하기').click()
        partial=button(p,'원래 배치로 부분 모의전 열기')
        expect(partial).to_be_visible()
        expect(p.locator('.xp-items button')).to_have_count(1)
        expect(p.locator('.xp-items button')).to_contain_text('도적의 장갑')
        expect(p.locator('.xp-items select')).to_have_count(0)
        p.locator('.xp-items button').click()
        expect(partial).to_have_count(0)
        button(p,'복기로 돌아가기').click()
        expect(tile.locator('.gear-icon')).to_have_count(3)
        button(p,'이 교전 실험하기').click()
        partial.click()
        expect(p.locator('#lab-import')).to_contain_text('임시 장비 2개')
        expect(p.locator('#lab-boards .occupied')).to_have_count(1)
        assert not errors,errors


def check_wearer_progress(browser,folder):
    errors,unit_requests,photos=[],[],[]
    with session(browser,folder,errors) as p:
        sample=p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        sample.update(analysisProvider='local',factors=[dict(sample['factors'][0],captureNumber=1)],
                      perspectives=[dict(number=1,view='내 실제 교전')],
                      boards={k:dict(coverage='미확인',units=[]) for k in ('own','opponent')})
        sample.pop('catalogRevision',None)
        sample.pop('gear',None)
        unit,item=p.evaluate("""async()=>{
          const {roster,gear}=await GearAdvice.data();
          return [roster.units[0],gear.items.find(i=>i.kind==='normal')];
        }""")
        # This unit no longer exists in the current catalog. The queue must
        # validate manual edits with the dictionary used by the archived board.
        unit=dict(unit,id='ArchivedUnit')
        version,patch='archived-version','18.1'
        dictionary=dict(roster=dict(units=[unit],patchAtSync=patch,dataRevision='old'),
                        gear=dict(items=[item],version=version,portraits={}))
        meta=dict(id='queue',started='2026-01-02T00:00:00Z',status='complete',archived=True,
                  rounds=4,evidenceKey='first',patch=patch,hasBoards=True,expires=2100000000)
        groups,rows=[],{}
        for index,stage in enumerate(['3-1','3-2'],1):
            point=dict(team=1,x=.5,y=.239)
            groups.append(dict(index=index,stage=stage,frames=['opening'],reviewFrames=['opening'],
                frameTimes={'opening':10},review=dict(sample,state=dict(sample['state'],stage=stage))))
            rows[str(index)]=dict(index=index,stage=stage,teams=[[],[]],bars=[1,1],bodyMatches=[],
                gear=dict(version=version,patch=patch,aspect=2,capture=1,
                    holders=[dict(point,items=[dict(id=item['id'],similarity=.91)])],
                    points=[point,dict(team=0,x=.47175,y=.32)]))
        # Two independent bars project to one hex. The rack may be reviewed,
        # but must not enter the simulator as a located unit after a correction.
        second=dict(team=1,x=.51,y=.239)
        rows['2']['bars'][1]=2
        rows['2']['gear']['points'].append(second)
        rows['2']['bodyMatches'].append(dict(second,id=unit['id']))
        groups.append(dict(index=3,stage='3-3',frames=['opening'],reviewFrames=['opening'],
                           review=dict(sample,state=dict(sample['state'],stage='3-3'))))
        groups.append(dict(index=4,stage='3-4',frames=[]))
        state=dict(available=True,matches=[meta],active=False,enabled=True,autoAnalyze=True,provider='local',
                   vault=dict(connected=True,available=True,viewSession='queue-test'))
        p.route('**/api/recordings',lambda r:r.fulfill(json=state))
        p.route('**/api/recordings/queue',lambda r:r.fulfill(json=dict(meta,groups=groups)))
        def boards(route):
            unit_requests.append(route.request.url)
            route.fulfill(json=dict(groups=rows,evidenceKey='first',dictionary=dictionary))
        p.route('**/api/recordings/queue/units',boards)
        p.on('request',lambda r:photos.append(r.url) if '.jpg' in r.url else None)
        p.reload()
        p.evaluate("()=>RecordingView.open('queue')")
        card=p.locator('.mid-opponent')
        def start(title,pending=False):
            if pending:
                p.locator('.pending-overview > summary').click()
            else:
                button(p,'경기 요약').click()
            expect(card).to_have_count(1,timeout=1200)
            if not card.evaluate('s=>s.open'):
                card.locator('summary').click()
            expect(card.locator('button')).to_have_text(title,timeout=1200)
            expect(card).to_contain_text('착용자 연결 0/2')
            card.locator('button').click()
        start('착용자 확인 2곳 ›')
        expect(p.locator('.round-navigation')).to_contain_text('1 / 4')
        expect(p.locator('.coach-check')).to_be_visible()
        button(p,'미확인으로 남기기').click()
        expect(p.locator('.coach-check')).to_have_count(0)
        expect(p.locator('.wearer-no-photo')).to_have_count(0)
        expect(p.locator('.inspect-head')).to_contain_text('검토함')
        button(p,'자동 복원').click()
        expect(p.locator('.coach-check')).to_be_visible()
        p.locator('.piece-choice[data-unit="'+unit['id']+'"]').click()
        expect(p.locator('.edit-feedback')).to_be_visible()
        p.locator('#recording-rounds [data-index="3"]').click()
        start('남은 착용자 1곳 ›')
        expect(p.locator('.round-navigation')).to_contain_text('2 / 4')
        expect(p.locator('.wearer-nav')).to_contain_text('1 / 2')
        expect(p.locator('.overlap-note')).to_be_visible()
        selected=p.locator('.arena-reserve .reserve-unit[aria-pressed=true]')
        p.locator('.piece-choice[data-unit="'+unit['id']+'"]').click()
        expect(selected).to_be_focused()
        expect(p.locator('.inspect-head')).to_contain_text('위치 미확인')
        button(p,'자동 복원').click()
        expect(selected).to_be_focused()
        button(p,'미확인으로 남기기').click(timeout=1400)
        expect(p.locator('.edit-feedback')).to_contain_text('미확인')
        expect(selected).to_be_focused()
        p.locator('#recording-rounds [data-index="4"]').click()
        start('검토한 착용자 2곳 ›',pending=True)
        expect(p.locator('.round-navigation')).to_contain_text('1 / 4')
        button(p,'자동 복원').click()
        start('남은 착용자 1곳 ›')
        expect(p.locator('.round-navigation')).to_contain_text('1 / 4')
        button(p,'다음 착용자').click()
        expect(p.locator('.round-navigation')).to_contain_text('2 / 4')
        expect(p.locator('.overlap-note')).to_be_visible()
        expect(p.locator('.piece-tools')).to_contain_text('자동 복원')
        assert len(unit_requests)==1 and not photos and not errors, (len(unit_requests),photos,errors)
        assert not p.evaluate("Object.keys(localStorage).some(k=>k.startsWith('hexnote.gear.queue.'))")
        # Account changes reload the page. Identical match and evidence IDs
        # must not bring another session's manual confirmations along.
        state['vault']['viewSession']='other-session'
        p.reload()
        p.evaluate("()=>RecordingView.open('queue')")
        start('착용자 확인 2곳 ›')
        expect(p.locator('.round-navigation')).to_contain_text('1 / 4')
        assert len(unit_requests)==2 and not photos and not errors


def check_capture_signal(browser, folder):
    errors = []
    with session(browser, folder, errors) as p:
        p.set_viewport_size({'width':1024, 'height':640})
        meta = dict(id='record', status='recording', started='2026-01-02T00:00:00Z',
                    rounds=2, captures=12, patch='19.2')
        state = dict(available=True, enabled=True, active=True, autoAnalyze=True, provider='builtin', matches=[])
        p.route('**/api/recordings', lambda r:r.fulfill(json=state))
        p.route('**/api/recordings/record',lambda r:r.fulfill(json=dict(meta, groups=[])))
        badge = p.locator('#capture-state')
        state.update(active=False, lowSpace=True)
        p.evaluate("()=>RecordingView.open('refresh-only')")
        expect(badge).to_have_text('저장 공간 부족')
        expect(p.locator('#recorder-status')).to_contain_text('512MB')
        state.update(captureError='기록 파일에 접근하지 못했습니다.')
        p.evaluate("()=>RecordingView.open('refresh-only')")
        expect(badge).to_have_text('기록 오류')
        expect(p.locator('#recorder-status')).to_contain_text('기록 파일에 접근')
        state.update(active=True, lowSpace=False, captureError='')
        for signal, age, received, label in [
            ('waiting', 1, False, 'TFT 감지'),
            ('stalled', 10, False, '화면 수신 지연'),
            ('receiving', 1, True, '화면 수신 중'),
            ('stalled', 13, True, '화면 수신 지연'),
            ('reconnecting', 21, True, '캡처 재연결 중'),
            ('receiving', 1, True, '기록 중 · 12장')
        ]:
            if received and age > 8:
                state['matches'] = [meta]
            state['captureSignal'] = dict(state=signal, seconds=age, received=received)
            p.evaluate("()=>RecordingView.open('refresh-only')")
            expect(badge).to_have_text(label)
            assert badge.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            if age > 8:
                expect(badge).to_have_attribute('data-mode','warning')
                expect(p.locator('#recorder-status')).to_contain_text(str(age)+'초 경과')
                if received:
                    expect(p.locator('#recorder-status')).to_contain_text('12장 저장')
            else:
                expect(p.locator('#recorder-status')).not_to_contain_text('초 경과')
        assert not errors, errors


def check_vault_crops(browser, folder):
    import base64
    from io import BytesIO
    from PIL import Image
    stream = BytesIO()
    Image.new('RGB',(48,48),'orange').save(stream,'JPEG')
    jpeg = base64.b64encode(stream.getvalue()).decode('ascii')
    errors, requests = [], []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        sample.update(analysisProvider='local', factors=[dict(sample['factors'][0],captureNumber=1)],
                      boards={k:dict(coverage='미확인',units=[]) for k in ('own','opponent')})
        sample.pop('catalogRevision', None)
        sample.pop('gear', None)
        sample['state']['stage']='3-2'
        version,patch,unit,gear,extra = p.evaluate("""async()=>{
            const {roster,gear}=await GearAdvice.data();
            return [gear.version,roster.patchAtSync,roster.units[0],
                    gear.items.filter(i=>i.kind==='normal').slice(0,2),
                    gear.items.filter(i=>['DA_InfinityEdge','DA_Deathblade'].includes(i.id))];
        }""")
        meta = dict(id='saved',started='2026-01-02T00:00:00Z',status='complete',archived=True,
                    rounds=1,evidenceKey='first',patch=patch,hasBoards=True)
        sample['perspectives']=[dict(number=1,view='내 실제 교전'),dict(number=2,view='정찰')]
        groups = [dict(index=1,stage='3-2',frames=['opening','opening-alt','opening-late'],
                       reviewFrames=['opening','opening-late'],review=sample,
                       frameTimes={'opening':10,'opening-alt':12,'opening-late':14})]
        status = dict(available=True,matches=[meta],active=False,enabled=True,autoAnalyze=True,provider='local',
                      vault=dict(connected=True,available=True))
        row = dict(index=1,stage='3-2',gear=dict(version=version,patch=patch,aspect=2,capture=1,holders=[],
                             points=[dict(x=.5,y=.239,team=1),dict(x=.607,y=.239,team=1),
                                     dict(x=.33,y=.29,team=0)]),
                   teams=[[],[]],bars=[0,2],bodyMatches=[])
        later=dict(id=unit['id'],items=[i['id'] for i in gear],frame='opening-alt')
        row['followup']=[later,dict(later,frame='opening-late'),dict(later,frame='both-bars'),
                         dict(later,items=['unknown',gear[0]['id']]),dict(later,items=[]),None]
        ids=[i['id'] for i in extra]
        assert len(ids)==2
        loose=dict(frame='opening-alt',items=ids)
        row['followupGear']=[dict(loose,frame='opening-late',items=[ids[0],gear[0]['id']]),
                             dict(loose,frame='both-bars',items=[ids[1],gear[0]['id']]),
                             dict(loose,items=[*ids,'DA_ThiefsGloves']),dict(loose,items=['unknown',ids[0]]),
                             dict(loose,items=ids[:1]),dict(loose,id=unit['id']),None,
                             loose,dict(loose,items=ids[::-1]),dict(loose,items=later['items'])]
        p.route('**/api/recordings',lambda r:r.fulfill(json=status))
        photos=[[1,1,jpeg,1],[2,1,jpeg,0],[1,0,jpeg]]
        photo_key='a'*64
        p.route('**/api/recordings/saved',lambda r:r.fulfill(json=dict(
            meta,groups=groups,samples=photos,portraitKey=photo_key)))
        unit_requests = []
        def unit_response(route):
            unit_requests.append(route.request.url)
            route.fulfill(json=dict(groups={'1':row},evidenceKey='first',portraitKey='a'*64))
        p.route('**/api/recordings/saved/units',unit_response)
        p.on('request',lambda r:requests.append(r.url) if '.jpg' in r.url else None)
        p.reload()
        p.evaluate("()=>RecordingView.open('saved')")
        cells=p.locator('.arena-grid .enemy .occupied')
        expect(cells).to_have_count(2)
        later_note=p.locator('[data-round-advice] .round-later:not(.later-gear)')
        expect(later_note).to_have_count(1)
        expect(later_note).to_have_text('배너 이후 · 상대 '+unit['label']+' 착용 추정 · '+
                                         ' · '.join(i['name'] for i in gear)+' · 시작 위치 미확인')
        expect(p.locator('a.round-later')).to_have_count(0)
        caption='배너 이후 · 상대 장비 추정 · '+' · '.join(i['name'] for i in extra)+' · 착용자 미확인'
        expect(p.locator('.later-gear')).to_have_count(1)
        expect(p.locator('[data-round-advice] .coach-more .later-gear')).to_have_text(caption)
        expect(p.locator('.later-gear')).to_be_hidden()
        expect(p.locator('.arena-grid .gear-icon,.advice-entry')).to_have_count(0)
        expect(p.locator('.arena-grid .enemy [data-unidentified]')).to_have_count(2)
        expect(p.locator('.arena-grid')).not_to_contain_text(unit['label'])
        expect(cells.first.locator('.saved-portrait')).to_have_count(0)
        expect(cells.last.locator('.saved-portrait')).to_be_visible()
        expect(p.locator('.crop-only .saved-portrait')).to_have_count(1)
        expect(p.locator('.crop-only')).to_contain_text('내 덱')
        cells.last.click()
        preview=p.locator('.inspect-head .saved-portrait')
        expect(preview).to_be_visible()
        assert preview.evaluate('async img=>{await img.decode();return img.naturalWidth}')==48
        cells.first.click()
        expect(preview).to_have_count(0)
        button(p,'경기 요약').click()
        card = p.locator('.mid-opponent')
        expect(card).to_be_visible()
        expect(card).to_have_js_property('open',False)
        card.locator('summary').click()
        expect(card).to_contain_text('이름 연결 0/2')
        expect(card).to_contain_text('착용 장비 미확인')
        card.locator('button').click()
        expect(cells.last.locator('.saved-portrait')).to_be_visible()
        assert len(unit_requests)==1
        assert not requests and not errors, (requests, errors)

        # A new board pass can use a different capture even though the
        # review inputs are unchanged. Keep the grid, hide outdated photos.
        photos.append([1,1,jpeg,0])
        for photo_key,expected in [('b'*64,0),('a'*64,2)]:
            p.reload()
            p.evaluate("()=>RecordingView.open('saved')")
            expect(cells).to_have_count(2)
            expect(cells.locator('.saved-portrait')).to_have_count(expected)
            cells.first.click()
            expect(preview).to_have_count(int(expected>0))
        photos.pop()
        assert len(unit_requests)==3

        # Gear and a recovered health bar differ by one normalized pixel.
        # The navigator, tile and inspector must use the same indexed photo.
        row['gear']['holders']=[dict(row['gear']['points'][1],x=.6075,
                                  items=[dict(id=i['id'],similarity=.94) for i in gear])]
        p.reload()
        p.evaluate("()=>RecordingView.open('saved')")
        expect(cells.last.locator('.saved-portrait')).to_be_visible()
        expect(p.locator('.crop-only .saved-portrait')).to_have_count(1)
        cells.last.click()
        expect(preview).to_be_visible()
        expect(p.locator('.wearer-no-photo')).to_have_count(0)

        # The board is visible, but an immediately preceding camera warning
        # excludes portraits. No lookup or assumption about a scout.
        held_photo=photos.pop(0)
        groups[0]['frames'].append('before-bars')
        groups[0]['frameTimes']['before-bars']=8.5
        groups[0]['compactShopFrames']=['before-bars']
        p.reload()
        p.evaluate("()=>RecordingView.open('saved')")
        cells.last.click()
        expect(preview).to_have_count(0)
        expect(p.locator('.wearer-no-photo')).to_contain_text('상점이 접혀')
        expect(p.locator('.wearer-no-photo')).not_to_contain_text('정찰')
        assert not errors and not requests
        groups[0]['frames'].pop()
        del groups[0]['frameTimes']['before-bars'],groups[0]['compactShopFrames']
        photos.insert(0,held_photo)
        row['gear']['holders']=[]

        # A local link is proof only for this match, round and later frame.
        # The caption must not fetch that image or create a wearer.
        url='/api/recordings/saved/1/opening-alt.jpg'
        for path in [url,url.replace('/1/','/2/'),url.replace('/saved/','/other/'),None]:
            p.evaluate("""([review,row,url])=>renderReport(review,null,false,{
                key:'saved.1',status:'complete',frames:[],recognize:async()=>({row}),
                image:(n,index,slot)=>slot==='opening-alt'?url:null
            })""",[sample,dict(row,followup=[],followupGear=[loose]),path])
            expect(cells).to_have_count(2)
            expect(p.locator('.later-gear')).to_have_count(1 if path==url else 0)
            if path==url:
                p.locator('[data-round-advice] .coach-more summary').click()
                expect(p.locator('.later-gear')).to_be_visible()
                expect(p.locator('.later-gear')).to_have_text(caption)
                expect(p.locator('.arena-grid .gear-icon,.advice-entry')).to_have_count(0)
        assert not requests and not errors, (requests, errors)

        # Two archived, separately reviewed openings share a caster and an
        # item. This permits a manual suggestion, never a wearer assignment.
        from copy import deepcopy
        groups.append(deepcopy(groups[0]))
        groups[1].update(index=2,stage='4-2')
        groups[1]['review']['state']['stage']='4-2'
        meta['rounds']=2
        row.pop('followup')
        row.pop('followupGear')
        row['teams'][1]=[dict(id=unit['id'],source='교전 스킬 추정')]
        point=row['gear']['points'][0]
        point['bannerOverlap']=True
        rack=dict(point,items=[dict(id=gear[0]['id'],similarity=.94)])
        row['gear']['holders']=[rack]
        peer=dict(deepcopy(row),index=2,stage='4-2')
        point['suggestions']=[dict(id=unit['id'],basis='공통 스킬·장비',peer=2)]
        for here,there in ((row,peer),(peer,row)):
            here['gear']['holders'][0]['comparison']=dict(
                index=there['index'],stage=there['stage'],x=.5,y=.239,capture=1,
                aspect=2,sharedItems=1,currentMana=0,openingMana=0)
        def compare_response(route):
            unit_requests.append(route.request.url)
            route.fulfill(json=dict(groups={'1':row,'2':peer},evidenceKey='first',portraitKey='a'*64))
        p.route('**/api/recordings/saved/units',compare_response)
        choice=p.locator('.piece-choice[data-unit="'+unit['id']+'"] small')
        def check_choice(basis):
            before=len(unit_requests)
            p.reload()
            p.evaluate("()=>RecordingView.open('saved')")
            cells.first.click()
            expect(choice).to_be_visible()
            expect(choice).to_have_text(basis)
            expect(p.locator('.inspect-head')).to_contain_text('착용자 미확인')
            expect(cells.first).to_have_attribute('data-unidentified', 'true')
            assert len(unit_requests)==before+1
        check_choice('공통 스킬·장비')
        expect(p.get_by_text('전투 시작 배너와 겹친 위치예요.',exact=False)).to_be_visible()
        # Follow the archived photo to the exact rack, including an item bar
        # between hexes. Navigation never edits a piece or requests a JPEG.
        point['y']=rack['y']=peer['gear']['holders'][0]['comparison']['y']=.29
        point.pop('bannerOverlap')
        rack.pop('bannerOverlap')
        point['badge']=2
        rack['openingMana']=0
        before=len(unit_requests)
        p.reload()
        p.evaluate("()=>RecordingView.open('saved')")
        button(p,'경기 요약').click()
        card.locator('summary').click()
        expect(card.locator('button')).to_have_text('착용자 확인 2곳 ›')
        card.locator('button').click()
        expect(p.locator('.wearer-nav')).to_contain_text('1 / 2')
        expect(p.locator('.inspect-head .saved-portrait')).to_be_visible()
        expect(p.locator('.inspect-head')).to_contain_text('착용자 미확인')
        expect(p.locator('.wearer-no-photo')).to_have_count(0)
        p.get_by_role('button',name='다음 착용자',exact=True).click()
        expect(p.locator('.wearer-nav')).to_contain_text('2 / 2')
        expect(p.locator('.arena-reserve .reserve-unit[aria-pressed=true]')).to_have_count(1)
        expect(p.locator('.inspect-head')).to_contain_text('표식 2성 추정 · 시작 마나 바가 비어 보여요')
        expect(p.locator('.arena-reserve .reserve-unit[aria-pressed=true]')).to_have_accessible_name(
            re.compile('표식 2성 추정'))
        expect(p.locator('.arena-reserve .board-rank')).to_have_count(0)
        expect(p.locator('.rack-hints')).to_contain_text(unit['label'])
        expect(p.locator('.wearer-no-photo')).to_contain_text('사진이 없어요')
        expect(p.locator('.rack-hints')).to_contain_text('공통 스킬·장비')
        expect(p.locator('.archived-equipment')).to_contain_text('장비 1개 일치')
        # The original rack is uniquely anchored even though it cannot be
        # projected onto a hex. Changing it must not select the nearby cell.
        selected=p.locator('.arena-reserve .reserve-unit[aria-pressed=true]')
        def same_unplaced():
            expect(selected).to_be_focused()
            expect(p.locator('.inspect-head')).to_contain_text('위치 미확인')
            expect(p.locator('.arena-grid .enemy .gear-icon,.move-name')).to_have_count(0)
        same_unplaced()
        p.locator('.open-rack').click()
        expect(p.locator('.rack-dialog[open] header')).to_contain_text('상대 덱 · 위치 미확인')
        button(p,'장비 없음').click()
        button(p,'이 라운드에 적용').click()
        same_unplaced()
        expect(p.locator('.arena-detail')).to_contain_text('장비 없음 · 직접 확인')
        p.locator('.edit-feedback button').click()
        same_unplaced()
        expect(selected.locator('.gear-icon')).to_have_count(1)
        expect(p.locator('.wearer-no-photo')).to_contain_text('사진이 없어요')
        choice.click()
        same_unplaced()
        expect(p.locator('.inspect-head')).to_contain_text(unit['label'])
        expect(p.locator('.piece-pages')).not_to_contain_text('후보 1명')
        p.locator('.edit-feedback button').click()
        same_unplaced()
        expect(p.locator('.inspect-head')).to_contain_text('착용자 미확인')
        choice.click()
        p.locator('.open-rack').click()
        button(p,'3성').click()
        button(p,'이 라운드에 적용').click()
        same_unplaced()
        expect(p.locator('.inspect-head')).to_contain_text('3성')
        p.locator('.edit-feedback button').click()
        p.locator('.piece-tools').get_by_role('button',name='미확인',exact=True).click()
        p.locator('.open-rack').click()
        button(p,'장비 없음').click()
        button(p,'이 라운드에 적용').click()
        same_unplaced()
        p.locator('.open-rack').click()
        button(p,'장비·성급 복원').click()
        same_unplaced()
        expect(selected.locator('.gear-icon')).to_have_count(1)
        button(p,'자동 복원').click()
        same_unplaced()
        expect(p.locator('.inspect-head')).to_contain_text('착용자 미확인')
        # The same read-only candidate survives the handoff to the gear tab
        # without a photo, a projected hex, or an automatic selection.
        wearer = p.locator('.gear-review .advice-edit select').first
        expect(wearer).to_have_value('')
        expect(wearer.locator('option').nth(2)).to_have_text(unit['label']+' · 추정 후보 · 공통 스킬·장비')
        expect(wearer.locator('option[value="'+unit['id']+'"]')).to_have_count(1)
        p.get_by_role('button',name='이전 착용자',exact=True).click()
        expect(p.locator('.inspect-head .saved-portrait')).to_be_visible()
        assert len(unit_requests)==before+1
        point['y']=rack['y']=peer['gear']['holders'][0]['comparison']['y']=.239
        point['bannerOverlap']=rack['bannerOverlap']=True
        point.pop('badge')
        rack.pop('openingMana')
        check_choice('공통 스킬·장비')
        p.locator('#recording-rounds [data-index="2"]').click()
        cells.first.click()
        choice.click()
        expect(p.locator('.edit-feedback')).to_contain_text('이 창에서만 이름 수정됨')
        expect(p.locator('.gear-edits')).to_contain_text('새로고침하면 수정이 초기화')
        assert not p.evaluate("Object.keys(localStorage).some(k=>k.startsWith('hexnote.gear.saved.'))")
        p.locator('#recording-rounds [data-index="1"]').click()
        cells.first.click()
        expect(choice).to_have_text('위치 미확인')
        groups[1]['review']['perspectives'][0]['view']='정찰'
        check_choice('위치 미확인')
        expect(wearer.locator('option[data-wearer-hint]')).to_have_count(0)
        groups[1]['review']['perspectives'][0]['view']='내 실제 교전'
        peer['gear']['holders'][0]['comparison']['capture']=2
        check_choice('위치 미확인')
        peer['gear']['holders'][0]['comparison']['capture']=1
        peer['gear']['points'][0]['badge']=2
        point['badge']=3
        check_choice('위치 미확인')
        point['badge']=2
        peer['gear']['holders'][0]['items'][0]['id']=gear[1]['id']
        check_choice('위치 미확인')
        peer['gear']['holders'][0]['items'][0]['id']=gear[0]['id']
        check_choice('공통 스킬·장비')
        # A one-way comparison cannot identify a wearer. A repeated
        # loadout can be described, provided both items really appeared.
        other=peer['gear']['holders'][0]
        other.pop('comparison')
        other['unitId']=unit['id']
        rack['comparison']['sharedItems']=2
        rack['items']*=2
        note=p.locator('.archived-equipment')
        check_choice('위치 미확인')
        expect(note).to_have_count(0)
        other['items']*=2
        check_choice('위치 미확인')
        expect(note).to_contain_text('4-2 상대')
        expect(note).to_contain_text(gear[0]['name']+' ×2')
        expect(note).not_to_contain_text(unit['label'])
        other['items'][0]['fromResult']=True
        check_choice('위치 미확인')
        expect(note).to_have_count(0)
        other['items'][0].pop('fromResult')
        other['comparison']=dict(index=1,stage='3-2',capture=1,aspect=2,x=.5,y=.239,
                                 currentMana=0,openingMana=0,sharedItems=2)
        other.pop('unitId')
        rack['comparison']['openingMana']=25
        check_choice('위치 미확인')
        expect(note).to_have_count(0)
        rack['comparison']['openingMana']=0
        check_choice('공통 스킬·장비')
        expect(note).to_be_visible()
        groups[1]['review']['perspectives'][0]['view']='정찰'
        check_choice('위치 미확인')
        expect(note).to_have_count(0)
        assert not requests and not errors, (requests, errors)


def check_detail_retry(browser, folder):
    """A failed refresh must not bounce a player from a later fight to the first one."""
    errors, calls = [], []
    with session(browser, folder, errors) as p:
        sample, version, patch_id = p.evaluate("""async()=>{
            const {roster,gear}=await GearAdvice.data();
            return [await (await fetch('/demo.json')).json(),gear.version,roster.patchAtSync];
        }""")
        for key in ('catalogRevision','gear','coachFocus'):
            sample.pop(key,None)
        groups,rows=[],{}
        for i,stage in enumerate(('3-1','3-2'),1):
            review=dict(sample,analysisProvider='local',state=dict(sample['state'],stage=stage),
                        factors=[dict(sample['factors'][0],captureNumber=1)],
                        perspectives=[dict(number=1,view='내 실제 교전')],
                        boards={k:dict(coverage='미확인',units=[]) for k in ('own','opponent')})
            groups.append(dict(index=i,stage=stage,frames=['opening'],reviewFrames=['opening'],review=review))
            points=[dict(x=.5+j*.107,y=.239,team=1) for j in range(i)]
            rows[str(i)]=dict(index=i,stage=stage,teams=[[],[]],bars=[0,i],bodyMatches=[],
                              gear=dict(version=version,patch=patch_id,aspect=2,capture=1,holders=[],points=points))
        session_id='a'*32
        meta=dict(id='saved',started='2026-01-02T00:00:00Z',status='complete',rounds=2,analyzed=2,
                  archived=True,hasBoards=True,expires=2100000000,evidenceKey='first',patch=patch_id,revision=1)
        status=dict(available=True,matches=[meta],active=False,enabled=True,autoAnalyze=True,provider='local',
                    vault=dict(connected=True,available=True,viewSession=session_id,listRevision=1))
        fault=None
        old_key,new_key='3'*64,'4'*64
        legacy=None
        archive_entry=None
        def detail(route):
            calls.append(fault)
            if fault=='abort':
                return route.abort('connectionreset')
            if fault=='wrong-id':
                return route.fulfill(json=dict(meta,id='other',groups=groups))
            if fault:
                code=503 if fault=='different-session' else fault
                error=dict(viewSession='b'*32 if fault=='different-session' else session_id)
                if archive_entry is not None:
                    error['archiveEntry']=archive_entry
                return route.fulfill(status=code,json=error)
            # The vault stores board availability on the list, not in the report.
            record=dict(meta,groups=groups)
            record.pop('boardUnavailable',None)
            record.pop('hasBoards',None)
            if record['evidenceKey']=='older-list':
                record['evidenceKey']='newer-detail'
            if record['evidenceKey']==old_key:
                record['evidenceKey']=new_key
                if legacy is not None:
                    record['legacyEvidence']=legacy
            route.fulfill(json=record)
        p.route('**/api/recordings',lambda r:r.fulfill(json=status))
        p.route('**/api/recordings/saved',detail)
        unit_fault=False
        unit_reads=[]
        def units(route):
            unit_reads.append(meta['evidenceKey'])
            if unit_fault:
                return route.abort('connectionreset')
            if meta.get('boardUnavailable'):
                return route.fulfill(json=dict(groups={}))
            key=meta['evidenceKey']
            route.fulfill(json=dict(groups=rows,evidenceKey=new_key if key==old_key else key))
        p.route('**/api/recordings/saved/units',units)
        p.add_init_script("""const set=window.setInterval;
          window.setInterval=(fn,ms,...args)=>{if(ms===7000&&fn.name==='refresh'){window.pollDetail=fn;return 0;}
          return set(fn,ms,...args)}""")
        p.reload()
        p.evaluate("()=>RecordingView.open('saved')")
        loc=p.locator
        selected=loc('#recording-rounds [aria-pressed=true]')
        cells=loc('.arena-grid .enemy .occupied')
        notice=loc('#recording-analysis-status')
        def poll():
            p.evaluate('()=>window.pollDetail()')
        def second():
            expect(selected).to_have_attribute('data-index','2')
            expect(cells).to_have_count(2)
        loc('#recording-rounds [data-index="2"]').click()
        second()
        # A second device can finish the board pass without changing any list
        # fields or the underlying frame key. A verified refresh must expose it.
        before=(len(calls),len(unit_reads))
        rows['2']['bars'][1]=3
        rows['2']['gear']['points'].append(dict(x=.39,y=.239,team=1))
        syncs=[]
        def refresh_vault(route):
            syncs.append(route.request.post_data_json)
            status['vault']['listRevision']+=1
            route.fulfill(json={})
        p.route('**/api/account',refresh_vault)
        sync=loc('#vault-sync')
        expect(sync).to_have_text('보관함 새로고침')
        sync.evaluate('button=>Promise.all([button.onclick(),button.onclick()])')
        assert syncs==[{'action':'refresh'}]
        expect(sync).to_be_enabled()
        expect(loc('#vault-message')).to_contain_text('목록을 새로')
        expect(selected).to_have_attribute('data-index','2')
        expect(cells).to_have_count(3,timeout=1500)
        poll()
        assert (len(calls),len(unit_reads))==(before[0]+1,before[1]+1)
        # If a re-read fails, the user keeps the verified view and the correct
        # selection. The next successful response must replace both caches.
        fault=503
        rows['2']['bars'][1]=2
        rows['2']['gear']['points'].pop()
        status['vault']['listRevision']+=1
        poll()
        expect(notice).to_contain_text('마지막으로 불러온 복기')
        expect(cells).to_have_count(3)
        fault=None
        poll()
        second()
        poll()
        assert (len(calls),len(unit_reads))==(before[0]+3,before[1]+2)
        # A click during a slow unit read reuses the promise. Its old round
        # must not consume the only retry action when the lookup fails.
        p.evaluate("""()=>{
            const original=window.fetch;
            const gate=new Promise(resolve=>window.releaseUnits=resolve);
            window.waitingUnits=0;
            window.fetch=async(url,opts)=>{
                if(url==='/api/recordings/saved/units'){
                    window.waitingUnits++;
                    await gate;
                    window.fetch=original;
                    return new Response('',{status:503});
                }
                return original(url,opts);
            };
        }""")
        status['vault']['listRevision']+=1
        poll()
        p.wait_for_function('()=>window.waitingUnits===1',timeout=2500)
        loc('#recording-rounds [data-index="1"]').click()
        p.evaluate('()=>releaseUnits()')
        retry=button(p,'기물 다시 확인')
        expect(retry).to_be_enabled(timeout=1800)
        assert p.evaluate('()=>window.waitingUnits')==1
        retry.click()
        expect(cells).to_have_count(1)
        loc('#recording-rounds [data-index="2"]').click()
        second()
        for problem in (503,'abort'):
            fault=problem
            meta['revision']+=1
            before=len(calls)
            poll()
            second()
            expect(notice).to_contain_text('마지막으로 불러온 복기')
            fault=None
            poll()
            second()
            expect(notice).not_to_contain_text('마지막으로 불러온 복기')
            poll()
            assert len(calls)==before+2, calls
        # A migrated archive keeps the original key on the list. The
        # independently verified detail and board use the current key.
        meta['evidenceKey']=old_key
        legacy=dict(evidenceKey=old_key,viewSession=session_id,expires=meta['expires'])
        archive_entry={k:meta[k] for k in ('id','started','evidenceKey','expires')}
        poll()
        second()
        before=len(unit_reads)
        fault=503
        meta['revision']+=1
        poll()
        expect(notice).to_contain_text('마지막으로 불러온 복기',timeout=1200)
        second()
        fault=None
        poll()
        second()
        assert len(unit_reads)==before
        # A network error alone, changed server row or stale detail cannot
        # authorize displaying a board with a different evidence key.
        marker,entry=legacy,archive_entry
        for legacy,archive_entry,problem in (
            (marker,entry,'abort'), (marker,entry,'different-session'),
            (marker,None,503), (marker,dict(entry,evidenceKey='5'*64),503),
            (marker,dict(entry,id='other'),503), (marker,dict(entry,started='other'),503),
            (marker,dict(entry,expires=entry['expires']+1),503), (None,entry,503),
            (dict(marker,viewSession='b'*32),entry,503),
            (dict(marker,evidenceKey='5'*64),entry,503),
            (dict(marker,expires=entry['expires']+1),entry,503),
        ):
            fault=None
            meta['revision']+=1
            poll()
            loc('#recording-rounds [data-index="2"]').click()
            second()
            fault=problem
            meta['revision']+=1
            poll()
            expect(cells).to_have_count(0)
            expect(selected).to_have_count(0)
        # A confirmed replacement in the vault also invalidates the usual
        # same-key fallback if the local listing has not caught up yet.
        fault=legacy=None
        meta['evidenceKey']='first'
        poll()
        loc('#recording-rounds [data-index="2"]').click()
        second()
        fault=503
        archive_entry=entry
        meta['revision']+=1
        poll()
        expect(cells).to_have_count(0)
        expect(selected).to_have_count(0)
        fault=archive_entry=None
        poll()
        loc('#recording-rounds [data-index="2"]').click()
        second()
        # Two overlapping poll callbacks share just one slow read.
        meta['revision']+=1
        before=len(calls)
        p.evaluate("""()=>{
            const fetch=window.fetch.bind(window);
            window.detailReads=0;
            const gate=new Promise(resolve=>window.finishDetail=resolve);
            window.fetch=async(url,opts)=>{
                if(url==='/api/recordings/saved'){window.detailReads++;await gate;}
                return fetch(url,opts);
            };
            window.firstPoll=window.pollDetail();
        }""")
        p.wait_for_function('()=>window.detailReads===1')
        with p.expect_response(lambda r:r.url.endswith('/api/recordings')):
            p.evaluate('()=>{window.nextPoll=window.pollDetail()}')
        p.evaluate('()=>{finishDetail();return Promise.all([firstPoll,nextPoll])}')
        assert len(calls)==before+1, calls
        second()
        # Repeated failures back off. A new evidence revision invalidates
        # that hold immediately, even if the same match ID remains selected.
        meta['revision']+=1
        fault=503
        before=len(calls)
        poll()
        poll()
        poll()
        assert len(calls)==before+2, calls
        second()
        meta['evidenceKey']='second'
        poll()
        expect(cells).to_have_count(0)
        expect(selected).to_have_count(0)
        for problem in (401,403,404,410,'different-session','wrong-id'):
            fault=None
            poll()
            loc('#recording-rounds [data-index="2"]').click()
            second()
            fault=problem
            meta['revision']+=1
            poll()
            expect(cells).to_have_count(0)
            expect(selected).to_have_count(0)
        # No extra archive reads during another game, then one retry. An
        # expired record may never be retained on a transport failure.
        fault=None
        poll()
        loc('#recording-rounds [data-index="2"]').click()
        second()
        fault=503
        meta['revision']+=1
        status['active']=True
        before=len(calls)
        poll()
        poll()
        assert len(calls)==before+1
        second()
        status['active']=False
        fault=None
        poll()
        assert len(calls)==before+2
        second()
        # A unit retry refreshes the match first. Keep the button usable if
        # this refresh fails and consume the user's intent at most once.
        retry=button(p,'기물 다시 확인')
        for mode in ('recover','still-offline','navigate','different-session'):
            meta['evidenceKey']='retry-'+mode
            unit_fault=True
            poll()
            expect(retry).to_be_enabled()
            before=len(unit_reads)
            fault=503
            retry.click()
            expect(notice).to_contain_text('마지막으로 불러온 복기')
            expect(retry).to_be_enabled()
            fault=None
            unit_fault=mode=='still-offline'
            if mode=='navigate':
                loc('#recording-rounds [data-index="1"]').click()
                expect(cells).to_have_count(1)
            if mode=='different-session':
                fault='different-session'
                poll()
                expect(selected).to_have_count(0)
                expect(retry).to_have_count(0)
                assert len(unit_reads)==before
                fault=None
                poll()
            else:
                poll()
                if mode=='still-offline':
                    expect(retry).to_be_enabled()
                    poll()
                    poll()
                    assert len(unit_reads)==before+1
                    unit_fault=False
                    retry.click()
                    second()
                elif mode=='navigate':
                    expect(selected).to_have_attribute('data-index','1')
                    expect(cells).to_have_count(1)
                else:
                    second()
                assert len(unit_reads)==before+(2 if mode=='still-offline' else 1)
            loc('#recording-rounds [data-index="2"]').click()
            second()
        # Report-only archives cannot re-run recognition. The embedded
        # first-hand gear can still be viewed, distinct from the full board.
        before=len(unit_reads)
        groups[1]['review']['gear']=rows['1']['gear']
        meta.update(boardUnavailable=True,hasBoards=False,evidenceKey='report-only')
        poll()
        expect(loc('.unit-notice')).to_contain_text('복기만 저장')
        expect(retry).to_have_count(0)
        expect(cells).to_have_count(1)
        loc('#recording-rounds [data-index="1"]').click()
        expect(loc('.unit-notice')).to_contain_text('복기만 저장')
        expect(retry).to_have_count(0)
        loc('#recording-rounds [data-index="2"]').click()
        expect(cells).to_have_count(1)
        assert len(unit_reads)==before
        # The same evidence key can later acquire its complete board.
        meta.update(boardUnavailable=False,hasBoards=True)
        poll()
        second()
        expect(loc('.unit-notice')).not_to_contain_text('복기만 저장')
        assert len(unit_reads)==before+1
        # An older availability flag cannot disable retries on newer evidence.
        meta.update(boardUnavailable=True,hasBoards=False,evidenceKey='older-list')
        poll()
        expect(retry).to_be_enabled()
        expect(loc('.unit-notice')).not_to_contain_text('복기만 저장')
        assert len(unit_reads)==before+2
        meta['expires']=1000
        fault='abort'
        poll()
        expect(cells).to_have_count(0)
        expect(selected).to_have_count(0)
        assert not errors,errors


def check_recognition_refresh(browser, folder):
    errors, calls = [], []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        sample.update(analysisProvider='local', factors=[dict(sample['factors'][0],captureNumber=1)],
                      boards={k:dict(coverage='미확인',units=[]) for k in ('own','opponent')})
        sample.pop('catalogRevision', None)
        sample.pop('gear', None)
        info = p.evaluate("""async()=>{
          const {roster,gear}=await GearAdvice.data();
          return {version:gear.version,patch:roster.patchAtSync,
                  ids:roster.units.filter(u=>gear.portraits[u.id]).slice(0,2).map(u=>u.id)};
        }""")
        meta = dict(id='saved',started='2026-01-02T00:00:00Z',status='complete',rounds=1,
                    evidenceKey='first',patch=info['patch'])
        sample['state']['stage']='3-2'
        groups = [dict(index=1,stage='3-2',frames=['opening'],reviewFrames=['opening'],review=sample)]
        status = dict(available=True,matches=[meta],active=True,enabled=True,autoAnalyze=True,provider='local')
        def units(route):
            calls.append(route.request.method)
            if len(calls)==1:
                route.fulfill(status=503,json={})
                return
            idx = 0 if len(calls)<4 else 1
            uid = info['ids'][idx]
            row = dict(augments=[dict(id='DA_CalculatedLoss',name='계산된 패배')],gear=dict(version=info['version'],patch=info['patch'],aspect=2,capture=1,
                                 holders=[],points=[dict(x=.5,y=.239,team=1)]),
                       teams=[[],[dict(id=uid,source='교전 스킬 추정')]],bars=[2,2],
                       bodyMatches=[dict(id=uid,team=1,x=.5,y=.239,equipped=False)])
            route.fulfill(json=dict(groups={'1':row},evidenceKey=['first','first','second'][len(calls)-2]))
        p.route('**/api/recordings',lambda r:r.fulfill(json=status))
        p.route('**/api/recordings/saved',lambda r:r.fulfill(json=dict(meta,groups=groups)))
        p.route('**/api/recordings/saved/units',units)
        p.route('**/api/recordings/saved/1/gear',lambda r:r.fulfill(json={}))
        p.route('**/api/recordings/saved/1/*.jpg*',lambda r:r.fulfill(
            path=app.ROOT/'review-mascot.webp',content_type='image/webp'))
        # Trigger exactly the polling callback used when a different game ends.
        p.add_init_script("""const set=window.setInterval;
          window.setInterval=(fn,ms,...args)=>{if(ms===7000&&fn.name==='refresh'){window.testRefresh=fn;return 0;}
          return set(fn,ms,...args)}""")
        p.reload()
        p.evaluate("()=>RecordingView.open('saved')")
        expect(p.locator('.unit-notice')).to_contain_text('종료 후 기물 자동 대조')
        assert not calls
        status['unitPending']='saved'
        p.evaluate('()=>window.testRefresh()')
        expect(p.locator('#recording-analysis-status')).to_contain_text('현재 경기 종료 후 기물·장비 대조 재개')
        expect(p.locator('.unit-notice')).to_contain_text('기물·장비 대조 재개')
        status['active']=False
        status['analysis']={'match':'saved','phase':'units','round':None,'builtin':True}
        p.evaluate('()=>window.testRefresh()')
        expect(p.locator('#recording-analysis-status')).to_contain_text('기물·장비 대조 중')
        assert not calls
        status.update(analysis=None,unitPending=None)
        p.evaluate('()=>window.testRefresh()')
        button(p,'기물 다시 확인').click()
        tile=p.locator('.arena-grid .enemy .occupied')
        expect(tile.locator('.local-face')).to_have_count(1)
        expect(p.locator('.round-brief [data-round-advice]')).to_contain_text('계산된 패배')
        expect(p.locator('.round-brief [data-round-advice]')).to_contain_text('전열 이동 방향 판단 보류')
        expect(p.locator('.round-brief [data-round-advice] .coach-test')).to_contain_text('첫 공격')
        p.locator('#check-version').click()
        button(p,'기록 점검').click()
        expect(p.locator('#beta-preview')).to_have_value(re.compile('상대 기물 1/1'))
        assert 'saved' not in p.locator('#beta-preview').input_value()
        button(p,'닫기').click()
        previous=tile.get_attribute('title')
        p.locator('#recording-rounds [data-index="1"]').click()
        expect(tile.locator('.local-face')).to_have_count(1)
        assert len(calls)==2
        tile.click()
        p.locator('.piece-tools').get_by_role('button',name='미확인',exact=True).click()
        expect(tile.locator('.local-face')).to_have_count(0)
        # Reusing capture number 1 at another slot must not reuse this edit.
        groups[0].update(frames=['opening-alt'],reviewFrames=['opening-alt'])
        # A stale response must not fill an updated round. A local retry
        # refreshes the metadata and displays only a matching result.
        meta['evidenceKey']='second'
        p.evaluate('()=>window.testRefresh()')
        expect(button(p,'기물 다시 확인')).to_be_visible()
        expect(tile.locator('.local-face')).to_have_count(0)
        button(p,'기물 다시 확인').click()
        expect(tile.locator('.local-face')).to_have_count(1)
        assert tile.get_attribute('title')!=previous
        assert calls==['GET']*4 and not errors, errors
        # A cached row cannot revive an image sharing a timestamp with a scout.
        groups[0].update(frames=['opening-alt','both-bars'],reviewFrames=['opening-alt','both-bars'],
                         frameTimes={'opening-alt':15,'both-bars':15})
        sample['perspectives']=[dict(number=1,view='내 실제 교전'),dict(number=2,view='정찰')]
        p.evaluate("()=>RecordingView.open('saved')")
        button(p,'기물·장비').click()
        expect(p.locator('#report')).to_contain_text('기물과 장비 표시를 보류')
        expect(tile).to_have_count(0)
        p.locator('.review-more > summary').click()
        button(p,'원본 캡처').click()
        expect(p.locator('.capture-strip [data-frame="both-bars"]')).to_have_count(1)
        expect(p.locator('.capture-strip .frame-caution')).to_have_count(2)
        expect(p.locator('.capture-strip .frame-basis')).to_have_count(0)
        expect(p.locator('.capture-viewer strong')).to_contain_text('판정 보류')
        p.locator('.capture-strip [data-frame="both-bars"]').click()
        expect(p.locator('.capture-viewer strong')).to_contain_text('교전 근거에서 제외')
        expect(p.locator('.capture-strip [data-frame="opening-alt"]')).to_contain_text('판정 보류')
        assert not errors, errors


def check_archived_coaching_origin(browser, folder):
    """Saved rounds keep their own coaching source independent of today's provider."""
    errors = []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='origin', started='2026-01-02T00:00:00Z', status='complete',
                    archived=True, rounds=4, evidenceKey='origin')
        groups = []
        for index, (provider, model, builtin) in enumerate([
            ('local','배치 규칙 · 온라인 코칭 이용 불가',True),
            ('local','배치 규칙',True),
            ('cloud','Llama 3.1 8B',False),
            ('cloud','화면 확인만 수행',False),
        ],1):
            stage = f'3-{index}'
            review = dict(sample, state=dict(sample['state'],stage=stage), analysisProvider=provider,
                          analysisModel=model, builtin=builtin, coachFocus=False,
                          perspectives=[dict(number=1,view='내 실제 교전' if index!=4 else '내 준비 화면')],
                          factors=[dict(sample['factors'][0],captureNumber=1)] if index!=4 else [])
            groups.append(dict(index=index,stage=stage,frames=['opening'],reviewFrames=['opening'],review=review))
        p.route('**/api/recordings', lambda r:r.fulfill(json=dict(
            available=True,matches=[meta],enabled=True,autoAnalyze=True,provider='cloud')))
        p.route('**/api/recordings/origin',lambda r:r.fulfill(json=dict(meta,groups=groups)))
        p.route('**/api/recordings/origin/units',lambda r:r.fulfill(json=dict(groups={},evidenceKey='origin')))
        p.evaluate("()=>RecordingView.open('origin')")
        report=p.locator('#report')
        method=report.locator('.analysis-method')
        for index in (1,2,3,4,1):
            p.locator(f'#recording-rounds [data-index="{index}"]').click()
            assert '온라인 코칭' not in report.inner_text()
            report.locator('.review-more > summary').click()
            button(p,'분석 근거').click()
            expect(method).to_be_visible()
            assert not method.evaluate('el=>el.open')
            if index==1:
                assert '기본 복기' in report.inner_text() and '온라인 코칭' in report.inner_text()
            else:
                assert '온라인 코칭' not in report.inner_text()
            method.locator('summary').click()
            if index in (1,2):
                expect(method).to_contain_text('기본 복기')
                expect(method).not_to_contain_text('온라인 복기')
            elif index==3:
                expect(method).to_contain_text('온라인 복기')
            else:
                expect(method).to_contain_text('화면 확인만 수행')
                expect(method).not_to_contain_text('온라인 복기')
        assert not errors,errors


def check_first_fight(browser, folder):
    """An old coach flag must not re-promote a scout when opening a saved match."""
    errors = []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='focus', started='2026-01-02T00:00:00Z', status='complete', rounds=2)
        groups = []
        for i, view in enumerate(['정찰', '내 실제 교전'], 1):
            stage = f'3-{i}'
            review = dict(sample, state=dict(sample['state'], stage=stage), verdict='패배',
                          analysisProvider='cloud', coachFocus=i == 1,
                          perspectives=[dict(number=1, view=view, visibleStage=stage)],
                          factors=[dict(sample['factors'][0], captureNumber=1)])
            groups.append(dict(index=i, stage=stage, frames=['opening'], reviewFrames=['opening'], review=review))
        p.route('**/api/recordings', lambda route: route.fulfill(json=dict(
            available=True, matches=[meta], enabled=True, autoAnalyze=True, provider='cloud')))
        p.route('**/api/recordings/focus', lambda route: route.fulfill(json=dict(meta, groups=groups, archived=True)))
        p.evaluate("()=>RecordingView.open('focus')")
        selected = p.locator('#recording-rounds [aria-pressed="true"]')
        focus = p.locator('#coach-focus')
        expect(selected).to_have_attribute('data-index','2')
        expect(focus).to_be_visible()
        expect(focus).to_contain_text('3-2')
        expect(focus).to_contain_text('패배')
        button(p,'경기 요약').click()
        expect(p.locator('.key-rounds [data-index="2"]')).to_contain_text('패배')
        expect(p.locator('.key-rounds [data-index="1"]')).to_have_count(0)
        # Retain the original view in the timeline, with a working route back.
        p.locator('#recording-rounds [data-index="1"]').click()
        expect(selected).to_have_attribute('data-index','1')
        expect(p.locator('#report .report-head')).to_contain_text('3-1 라운드')
        focus.click()
        expect(p.locator('#report .report-head')).to_contain_text('3-2 라운드')
        assert not errors, errors


def check_duplicate_rounds(browser, folder):
    """An early wrong stage must not conceal a later fight or inflate the score."""
    errors = []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='repeats',started='2026-01-02T00:00:00Z',status='complete',rounds=3,archived=True)
        groups = []
        for i, stage in enumerate(['3-3','2-1','3-3'],1):
            review = dict(sample, state=dict(sample['state'],stage=stage),analysisProvider='local',
                          verdict='승리' if i==2 else '패배',coachFocus=i==1,
                          perspectives=[dict(number=1,view='정찰' if i==1 else '내 실제 교전',visibleStage=stage)],
                          factors=[dict(sample['factors'][0],captureNumber=1)])
            groups.append(dict(index=i,stage=stage,frames=['opening'],reviewFrames=['opening'],review=review))
        p.route('**/api/recordings', lambda route: route.fulfill(json=dict(
            available=True,matches=[meta],enabled=True,autoAnalyze=True,provider='local')))
        p.route('**/api/recordings/repeats', lambda route: route.fulfill(json=dict(meta,groups=groups)))
        p.evaluate("()=>RecordingView.open('repeats')")
        sidebar = p.locator('#recording-rounds')
        active = sidebar.locator('[aria-pressed=true]')
        expect(active).to_have_attribute('data-index','2')
        expect(sidebar.locator('[data-index="1"]')).to_contain_text('3-3 (1/2)')
        expect(sidebar.locator('[data-index="3"]')).to_contain_text('3-3 (2/2)')
        button(p,'경기 요약').click()
        expect(p.locator('.match-heading')).to_contain_text('1승 1패')
        expect(p.locator('.map-row > strong')).to_have_text(['2단계','3단계'])
        early = p.locator('.map-jump[data-index="1"]')
        late = p.locator('.map-jump[data-index="3"]')
        expect(early).to_contain_text('집계 제외')
        expect(late).to_contain_text('패배')
        assert early.bounding_box()['y'] < late.bounding_box()['y']
        early.click()
        expect(active).to_have_attribute('data-index','1')
        p.locator('#round-filter [data-filter="패배"]').click()
        expect(sidebar.locator('button:visible')).to_have_count(1)
        expect(active).to_have_attribute('data-index','3')
        expect(p.get_by_role('button',name='이전 라운드',exact=True)).to_be_disabled()
        assert not errors, errors


def check_ready_fight(browser, folder):
    """An untouched placeholder can follow completion. A user's pick stays put."""
    errors = []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='finishing', started='2026-01-02T00:00:00Z', status='complete',
                    rounds=3, autoPending=True, analyzed=0)
        groups = [dict(index=i, stage=stage, frames=[], review=None)
                  for i,stage in enumerate(('1-1','2-1','2-2'),1)]
        p.route('**/api/recordings', lambda route: route.fulfill(json=dict(
            available=True, matches=[meta], enabled=True, autoAnalyze=True, provider='cloud')))
        p.route('**/api/recordings/*', lambda route: route.fulfill(json=dict(meta,groups=groups)))
        selected = p.locator('#recording-rounds [aria-pressed="true"]')
        for manual in (True,False):
            meta.update(id='picked' if manual else 'untouched', autoPending=True, analyzed=0)
            for g in groups:
                g.update(review=None,frames=[],reviewFrames=[])
            p.evaluate("id=>RecordingView.open(id)",meta['id'])
            expect(selected).to_have_attribute('data-index','1')
            if manual:
                p.locator('#recording-rounds [data-index="2"]').click()
            meta.update(autoPending=False,analyzed=3)
            for g in groups:
                stage=g['stage']
                review=dict(sample, state=dict(sample['state'],stage=stage), verdict='패배',
                            analysisProvider='cloud',coachFocus=g['index']==3,
                            perspectives=[dict(number=1,view='내 실제 교전',visibleStage=stage)],
                            factors=[dict(sample['factors'][0],captureNumber=1)])
                g.update(review=review, frames=['opening'],reviewFrames=['opening'])
            p.evaluate("id=>RecordingView.open(id)",meta['id'])
            expect(p.locator('#coach-focus')).to_contain_text('2-2')
            expect(selected).to_have_attribute('data-index','2' if manual else '3',timeout=1200)
        assert not errors, errors


def check_growth_comparison(browser, folder):
    errors = []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        def summary(day, result):
            return dict(id='saved'+str(day), started=f'2026-01-0{day}T00:00:00Z', patch='19.2',
                        status='complete', rounds=4, midgame=result)
        meta = summary(4,'WLL-------')
        matches = [summary(5,'WWWWWWWWWW'), meta, summary(3,'LL--------'),
                   summary(2,'LLW-L-----'), summary(1,'LLW-L-----')]
        groups = [dict(index=10+i, stage=f'3-{i}', frames=[], review=dict(sample,
                       state=dict(sample['state'], stage=f'3-{i}'), verdict=v, factors=[]))
                  for i, v in enumerate(['승리','패배','패배'],1)]
        p.route('**/api/recordings', lambda route: route.fulfill(json=dict(
            available=True, matches=matches, enabled=True, autoAnalyze=True, provider='local')))
        p.route('**/api/recordings/saved4', lambda route: route.fulfill(json=dict(meta,groups=groups)))
        p.evaluate("()=>RecordingView.open('saved4')")
        p.locator('#recording-rounds [data-index="11"]').click()
        button(p,'경기 요약').click()
        card=p.locator('.growth-card')
        expect(card).to_contain_text('이전 기록 2판과 비교')
        expect(card.locator('p')).to_contain_text('3-2 반복 패배')
        expect(card.locator('button.growth-cell')).to_have_count(3)
        expect(card.locator('.growth-cell').first).to_contain_text('이번엔 승리')
        expect(card.locator('.growth-cell').nth(2)).to_contain_text('이번엔 패배')
        expect(card.locator('.growth-cell').nth(4)).to_contain_text('이번 미확인')
        expect(card.locator('.growth-cell').nth(3)).to_contain_text('비교 기록 부족')
        expect(card.locator('.growth-empty')).to_contain_text('4단계 미확인')
        card.locator('summary').click()
        expect(card.locator('meter')).to_have_count(3)
        expect(card.locator('.growth-bars')).not_to_contain_text('판 전')
        for width in (375, 320, 720):
            card.evaluate('(el,w)=>{el.style.width=w+"px"}',width)
            assert card.evaluate('el=>el.scrollWidth<=el.clientWidth')
            assert card.locator('button.growth-cell').evaluate_all(
                'cells=>cells.every(c=>c.offsetWidth>=44 && c.offsetHeight>=44 && c.scrollWidth<=c.clientWidth)')
            columns=card.locator('.growth-rounds').evaluate('el=>getComputedStyle(el).gridTemplateColumns.split(" ").length')
            assert columns==(1 if width<=375 else 5), columns
        card.get_by_role('button',name=re.compile('3-2 복기 열기')).click()
        expect(p.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index','12')
        expect(p.locator('.review-top .badge')).to_contain_text('패배')
        assert not errors, errors


def check_turn_comparison(browser, folder):
    errors, previews = [], []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='turn1', started='2026-01-02T00:00:00Z', status='complete', rounds=3)
        groups = []
        for i, result in enumerate(['승리', '패배', '승리'], 1):
            stage = f'3-{i}'
            view = dict(number=1, view='내 실제 교전', visibleStage=stage, basis='교전 화면')
            state = dict(stage=stage, gold=['확인 필요', '0', 17][i-1], level=5+i)
            review = dict(sample, state=state, verdict=result, perspectives=[view],
                          factors=[dict(sample['factors'][0], captureNumber=1)])
            groups.append(dict(index=10+i, stage=stage, frames=['opening'], reviewFrames=['opening'], review=review))
        def frame(route):
            previews.append(route.request.url.split('/turn1/')[1])
            if '/13/' in route.request.url:
                return route.fulfill(status=404, body='')
            route.fulfill(path=app.ROOT/'review-mascot.webp', content_type='image/webp')
        p.route('**/api/recordings', lambda route: route.fulfill(json=dict(
            available=True, matches=[meta], enabled=True, autoAnalyze=True, provider='local')))
        p.route('**/api/recordings/turn1', lambda route: route.fulfill(json=dict(meta, groups=groups)))
        p.route('**/api/recordings/turn1/*/*.jpg*', frame)
        reads=[]
        def hud(route):
            reads.append(route.request.url.split('/turn1/')[1])
            if reads[-1]!='11/turn':
                return route.fulfill(status=409,json={'rounds':[]})
            route.fulfill(json=dict(rounds=[
                dict(index=11,stage='3-1',verdict='승리',values=dict(health=74)),
                dict(index=12,stage='3-2',verdict='패배',values=dict(health=67))]))
        p.route('**/api/recordings/turn1/*/turn',hud)
        p.evaluate("()=>RecordingView.open('turn1')")
        p.locator('#recording-rounds [data-index="11"]').click()
        button(p,'덱·운영 코칭').click()
        coach=p.locator('.lesson-coaching')
        expect(coach).to_contain_text('교전 중 골드 수치가 서로 달라요')
        expect(coach).to_contain_text('이자와 리롤 예산 계산을 보류')
        expect(coach).not_to_contain_text('유료 리롤 최대')
        button(p,'내 수치로 다시 계산').click()
        guide=p.locator('#lesson-guide')
        expect(guide.get_by_label('보유 골드')).to_have_value('')
        guide.get_by_label('보유 골드').fill('60')
        expect(guide.locator('[data-roll-budget] p')).to_contain_text('유료 리롤 최대')
        guide.get_by_role('button',name='닫기',exact=True).click()
        button(p, '경기 요약').click()
        expect(p.locator('.growth-card')).to_have_count(0)
        card = p.locator('.turn-card')
        expect(card.locator('summary')).to_contain_text('승패 전환 비교 · 2쌍')
        assert not previews and not reads, (previews,reads)
        card.locator('summary').click()
        expect(card.locator('.turn-open')).to_have_count(2)
        expect(card.locator('.turn-reading').first).to_contain_text('확인 필요')
        expect(card.locator('.turn-reading').first).to_contain_text('비교 불가')
        expect(card.locator('.turn-reading').nth(1)).to_contain_text('+1')
        expect(card.locator('.turn-estimate')).to_have_count(3)
        expect(card.locator('.turn-estimate').last).to_contain_text('-7 (추정)')
        expect(card.locator('.turn-estimate').first).to_have_css('border-top-style','dashed')
        expect(card.locator('.turn-status')).to_contain_text('이 비교에만 표시')
        assert reads==['11/turn'],reads
        p.wait_for_function("()=>[...document.querySelectorAll('.turn-open img')].every(i=>i.naturalWidth)")
        assert sorted(previews) == ['11/opening.jpg?preview=1', '12/opening.jpg?preview=1'], previews
        for width in (320, 375, 720):
            card.evaluate('(el,w)=>{el.style.width=w+"px"}', width)
            assert card.evaluate('el=>el.scrollWidth<=el.clientWidth')
            assert card.locator('button').evaluate_all(
                'buttons=>buttons.every(b=>b.offsetHeight>=44 && b.scrollWidth<=b.clientWidth)')
        card.get_by_label('비교할 두 교전 선택').select_option(index=1)
        expect(card.locator('.turn-status')).to_contain_text('재판독 불가')
        expect(card.locator('.turn-estimate')).to_have_count(0)
        expect(card.locator('.turn-reading').first).to_contain_text('+17')
        expect(card.locator('.turn-open').last).to_contain_text('미리보기 없음')
        button(p, '3-3 승리 복기 열기').click()
        expect(p.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index', '13')
        button(p, '경기 요약').click()
        card.locator('summary').click()
        expect(card.locator('.turn-open').last).to_have_attribute('aria-current', 'true')
        button(p, '3-2 패배 복기 열기').click()
        expect(p.locator('.review-top .badge')).to_contain_text('패배')
        button(p, '덱·운영 코칭').click()
        expect(coach).to_contain_text('골드와 체력 · 0G')
        # A low-contrast balance is unknown, not 0G or a conflict between frames.
        p.evaluate("""sample=>{
            const target=document.createElement('div');
            target.id='held-gold';
            document.body.append(target);
            Lessons.review(target,{...sample,state:{stage:'3-2',gold:'미확인',level:6,health:67}});
        }""", sample)
        held = p.locator('#held-gold')
        expect(held).to_contain_text('골드 — / 체력 67')
        expect(held).to_contain_text('수동 확인이 필요해요')
        expect(held).not_to_contain_text('유료 리롤 최대')
        expect(held).not_to_contain_text('기본 이자 +')
        held.evaluate("""(target,sample)=>{
            target.className='lesson-coaching';
            const before={verdict:'패배',state:{stage:'3-1',health:'55 · 전투 전'}};
            Lessons.review(target,{...sample,state:{stage:'3-2',gold:'52',level:6,
                health:40,healthSource:'partial'}},{previousReview:before});
        }""", sample)
        expect(held.locator('.hp-estimate')).to_contain_text('체력 40 · 일부 판독 · 추정')
        expect(held.locator('.hp-estimate')).to_have_css('border-bottom-style','dashed')
        expect(held).not_to_contain_text('번 뒤 탈락')
        expect(held).to_contain_text('기본 이자 +5G')
        held.get_by_role('button', name='내 수치로 다시 계산').click()
        expect(guide.get_by_label('체력',exact=True)).to_have_value('')
        expect(guide.get_by_label('패배당 피해')).to_have_value('')
        expect(guide.get_by_label('보유 골드')).to_have_value('52')
        guide.get_by_role('button',name='닫기',exact=True).click()
        brief=held.evaluate("""(target,sample)=>{
            const badge=document.createElement('span');
            const before={verdict:'패배',state:{stage:'3-1',health:'55 · 전투 전'}};
            Lessons.review(target,{...sample,state:{stage:'3-2',gold:'52',level:6,
                health:40,healthSource:'combat'}},{previousReview:before},null,badge);
            return badge.textContent;
        }""", sample)
        assert '체력 점검' in brief and '맞다면' not in brief
        expect(held).not_to_contain_text('번 뒤 탈락')
        held.evaluate("""(target,sample)=>{
            const before={verdict:'패배',state:{stage:'3-1',health:'55 · 전투 전'}};
            Lessons.review(target,{...sample,state:{stage:'3-2',gold:'52',level:6,
                health:'40 · 전투 전'}},{previousReview:before});
        }""", sample)
        expect(held).to_contain_text('같은 감소폭이 반복되면 3번 뒤 탈락해요')
        # A single pair needs neither a picker nor access to the local gallery.
        p.evaluate("""groups=>{
            for(const g of groups)delete g.review.state;
            const card=MatchSummary.make(groups,11,()=>{}).querySelector('.turn-card');
            card.id='standalone-pair';
            document.body.append(card);
            card.open=true;
        }""", groups[:2])
        standalone = p.locator('#standalone-pair')
        expect(standalone.locator('.turn-open')).to_have_count(2)
        expect(standalone.locator('select, img, .turn-reading')).to_have_count(0)
        expect(standalone).to_contain_text('골드·레벨·체력 기록 없음')
        p.evaluate("""groups=>{
            window.probes=[];
            const card=MatchSummary.make(groups,11,()=>{},null,null,null,(g,signal)=>new Promise(resolve=>{
                probes.push({signal,resolve});
            })).querySelector('.turn-card');
            card.id='pending-pair';
            document.body.append(card);
            card.open=true;
        }""", groups)
        pending=p.locator('#pending-pair')
        expect(pending.locator('progress')).to_be_visible()
        pending.locator('select').select_option(index=1)
        assert p.evaluate('()=>probes.length===2 && probes[0].signal.aborted')
        pending.locator('summary').click()
        p.wait_for_function('()=>probes[1].signal.aborted')
        expect(pending.locator('.turn-body')).to_be_empty()
        assert not errors, errors


def check_streak_comparison(browser, folder):
    errors = []
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='saved', started='2026-01-02T00:00:00Z', status='complete', rounds=2)
        groups = []
        for i, value in enumerate([2, 3], 1):
            slots = ['first', 'planning', 'last']
            review = dict(sample, state=dict(sample['state'], stage=f'3-{i}'), analysisProvider='local',
                          verdict='판단 보류' if i == 1 else '패배', streak=str(value)+'연승',
                          endStreak='' if i == 1 else '1연패',
                          streakReadings={'first':value, 'planning':value, **({'last':-1} if i == 2 else {})})
            groups.append(dict(index=i, stage=f'3-{i}', frames=slots, reviewFrames=slots, review=review))
        groups[0]['streakEstimate'] = dict(index=2, stage='3-2', verdict='승리', streak='3연승')
        p.route('**/api/recordings', lambda route: route.fulfill(json=dict(
            available=True, matches=[meta], enabled=True, autoAnalyze=True, provider='local')))
        p.route('**/api/recordings/saved', lambda route: route.fulfill(json=dict(meta, groups=groups)))
        p.route('**/api/recordings/saved/*/*.jpg*', lambda route: route.fulfill(
            path=app.ROOT/'review-mascot.webp', content_type='image/webp'))
        p.evaluate("()=>RecordingView.open('saved')")
        p.locator('#recording-rounds [data-index="1"]').click()
        expect(p.locator('.review-top .badge')).to_contain_text('승리 추정')
        button(p, '경기 요약').click()
        expect(p.locator('.map-jump[data-index="1"]')).to_contain_text('승리 추정')
        expect(p.locator('.turn-empty')).to_contain_text('비교할 수 있는 연속 교전이 없어요')
        expect(p.locator('.streak-note')).to_contain_text('1건')
        p.locator('.compare-streak').click()
        expect(p.locator('.streak-dialog canvas:visible')).to_have_count(2)
        p.locator('.streak-cards button').first.click()
        expect(p.locator('.streak-cards section').first).to_contain_text('전투 직전 후보')
        button(p, '3-2 라운드 열기').click()
        expect(p.locator('.streak-dialog')).to_have_count(0)
        expect(p.locator('.review-top .badge')).to_contain_text('패배')
        p.locator('.compare-streak').click()
        expect(p.locator('.streak-cards section').last).to_contain_text('종료 무렵')
        p.keyboard.press('Escape')
        expect(p.locator('.streak-dialog')).to_have_count(0)
        assert not errors, errors


def check_account(browser,folder):
    from recordings import Recorder
    from unittest.mock import Mock
    import cloud_archive
    errors=[]
    credentials=Mock()
    rec=Recorder(folder,lambda:'19.2',None,vault_credentials=credentials)
    def fake(path,*args,**kwargs):
        return {'/challenge':{},'/login':{'token':'a'*64},'/list':{'rows':[],'available':True},'/logout':{}}[path]
    rec.vault.transport=fake
    def authenticate(challenge,done,cancel):
        done({'credential':'offline-test'})
    with session(browser,folder,errors,rec) as page,patch.object(cloud_archive.google_login,'authenticate',authenticate):
        loc=page.locator
        expect(loc('#vault-state')).to_have_text('로그인 후 자동 기록')
        loc('#vault-open').click()
        expect(loc('#vault-dialog > img')).to_have_js_property('complete',True)
        assert loc('#vault-dialog > img').evaluate('(img)=>img.naturalWidth>0')
        expect(loc('#vault-google')).to_be_disabled()
        expect(loc('#vault-remember')).not_to_be_checked()
        expect(loc('#vault-all')).to_be_disabled()
        loc('#custom-consents .choose-options summary').click()
        expect(loc('#custom-consents .accept-all')).not_to_be_checked()
        loc('#custom-consents .accept-all').check()
        loc('#custom-consents [value="pose-v1"]').uncheck()
        assert loc('#custom-consents .accept-all').evaluate("el=>el.indeterminate")
        loc('#custom-consents [value="beta-1"]').uncheck()
        loc('#custom-consents [value="account-v1"]').uncheck()
        expect(loc('#vault-all')).to_be_disabled()
        loc('#custom-consents .choose-options summary').click()
        expect(loc('#custom-consents .accept-all')).not_to_be_checked()
        loc('#vault-agree').check()
        expect(loc('#vault-google')).to_be_enabled()
        loc('#vault-google').click()
        expect(loc('#vault-dialog')).not_to_be_visible(timeout=12000)
        expect(loc('#vault-state')).to_have_text('연결됨 · 7일 보관')
        credentials.save.assert_not_called()
        expect(loc('#vault-account')).not_to_be_visible()
        loc('#capture-state').click()
        expect(loc('#recording-preferences')).to_be_visible()
        expect(loc('#recorder-enabled')).to_be_visible()
        loc('#preferences-close').click()
        expect(loc('#recording-preferences')).not_to_be_visible()
        loc('#capture-state').click()
        loc('#vault-account > summary').click()
        loc('#vault-out').click()
        expect(loc('#vault-state')).to_have_text('로그인 후 자동 기록',timeout=12000)
        assert not errors,errors


def check_window_menu(browser, folder):
    calls, errors = [], []
    actions = {a: (lambda key=a: calls.append(key)) for a in ('browser','overlay')}
    with session(browser,folder,errors,actions=actions) as page:
        for name in actions:
            page.locator('#check-version').click()
            page.locator(f'[data-window-action="{name}"]').click()
            expect(page.locator('#app-update')).not_to_be_visible()
        assert calls==['browser','overlay']
        assert page.evaluate('''async()=> (await fetch('/api/window',{method:'POST',
            headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'browser',url:'https://example.org'})})).status''')==400
        assert len(calls)==2 and not errors


def check_upgrade_options(browser, folder):
    from recordings import Recorder
    from unittest.mock import Mock
    import cloud_archive as ca
    for mode in ('skip','escape','both','remaining','account'):
        errors=[]
        sent=[]
        creds=Mock()
        creds.load.return_value='a'*64
        def transport(path,token,payload=None):
            assert token=='a'*64
            if path=='/list':
                if mode=='account':
                    return dict(rows=[],available=True,accountTerms=ca.ACCOUNT,accountPrompt=not sent,
                                study=True,studyTerms=ca.STUDY,beta=True,betaTerms=ca.BETA)
                return dict(rows=[],available=True,pendingNotice=None if sent else ca.NOTICE,
                            study=mode=='remaining',studyTerms=ca.STUDY)
            assert path=='/participation'
            sent.append(payload)
            if 'seen' in payload:
                return {'seen':ca.NOTICE2 if mode=='account' else ca.NOTICE}
            if 'enable' in payload:
                assert payload==dict(terms=ca.ACCOUNT,enable=False)
                return {'accountCode':''}
            return {'accepted':payload['accept'],'accountCode':'AB0123456789'}
        rec=Recorder(folder,lambda:'19.2',None,vault_credentials=creds)
        rec.vault.transport=transport
        rec.vault.restore()
        with session(browser,folder,errors,rec) as page:
            loc=page.locator
            box=loc('#upgrade-options')
            expect(box).to_be_visible()
            expect(loc('#upgrade-save')).to_be_disabled()
            expect(loc('#vault-dialog')).not_to_be_visible()
            if mode=='skip':
                loc('#upgrade-skip').click()
            elif mode=='escape':
                page.keyboard.press('Escape')
            elif mode=='account':
                expect(box.locator('[value="pose-v1"]')).to_have_count(0)
                expect(box.locator('[value="beta-1"]')).to_have_count(0)
                expect(box.locator('.consent-summary')).to_contain_text('관리자')
                loc('#upgrade-all').click()
            elif mode=='both':
                box.locator('.choose-options summary').click()
                box.locator('[value="beta-1"]').check()
                box.locator('[value="pose-v1"]').check()
                loc('#upgrade-save').click()
            else:
                expect(box.locator('[value="pose-v1"]')).to_have_count(0)
                box.locator('.choose-options summary').click()
                box.locator('[value="beta-1"]').check()
                loc('#upgrade-save').click()
            expect(box).not_to_be_visible()
            page.wait_for_function("()=>document.querySelector('#vault-state').textContent.includes('연결됨')")
            page.reload()
            expect(loc('#vault-state')).to_have_text('연결됨 · 7일 보관')
            expect(box).not_to_be_visible()
            if mode=='account':
                assert sent==[dict(seen=ca.NOTICE2),dict(accept=[ca.ACCOUNT])]
                loc('#capture-state').click()
                loc('#study-panel > summary').click()
                expect(loc('#account-code')).to_have_text('AB0123456789')
                loc('#account-toggle').click()
                expect(loc('#account-label')).not_to_be_visible()
                assert rec.vault.study and rec.beta.since and not rec.vault.account_code
                assert not errors,errors
                continue
            assert sent[0]==dict(seen=ca.NOTICE)
            if mode in ('skip','escape'):
                assert len(sent)==1 and not rec.vault.study and not rec.beta.since
            else:
                assert sent[1:]==[dict(accept=[ca.STUDY,ca.BETA] if mode=='both' else [ca.BETA])]
                assert rec.vault.study and rec.beta.since
            assert not errors,errors


def check_login_choices(browser, folder):
    from recordings import Recorder
    from unittest.mock import Mock
    import cloud_archive
    for mode,choices in [('quick',['pose-v1','beta-1','account-v1']),('custom',['beta-1']),('quick',['pose-v1']),('custom',['pose-v1','beta-1','account-v1'])]:
        rec=Recorder(folder,lambda:'19.2',None,vault_credentials=Mock())
        granted=[]
        def transport(path,token='',payload=None,headers=None):
            if path=='/participation':
                assert token=='a'*64
                if 'accept' in payload:
                    granted.extend(payload['accept'])
                    return {'accepted':list(granted),'accountCode':'012345ABCDEF'}
                assert payload=={'terms':'beta-1','enable':False}
                return {'beta':False}
            return {'/challenge':{},'/login':{'token':'a'*64},'/list':{'rows':[],'available':True}}[path]
        rec.vault.transport=transport
        def authenticate(challenge,done,cancel):
            assert not granted
            done({'credential':'offline-test'})
        errors=[]
        with session(browser,folder,errors,rec) as page,patch.object(cloud_archive.google_login,'authenticate',authenticate):
            loc=page.locator
            if mode=='custom':
                loc('#quick-consents .choose-options summary').click()
                loc('#quick-consents .accept-all').check()
                loc('#vault-open').click()
                loc('#vault-agree').check()
            root=loc('#'+mode+'-consents')
            expect(root.locator('.accept-all')).not_to_be_checked()
            prefix='#quick' if mode=='quick' else '#vault'
            if len(choices)==3:
                expect(loc(prefix+'-all')).to_be_visible()
                expect(root.locator('.consent-summary')).to_contain_text('익명')
            else:
                root.locator('.choose-options summary').click()
                root.locator(f'[value="{choices[0]}"]').check()
                expect(loc(prefix+'-all')).not_to_be_visible()
            assert not rec.beta.since and not rec.vault.study
            loc(prefix+('-all' if len(choices)==3 else '-google')).click()
            expect(loc('#vault-state')).to_have_text('연결됨 · 7일 보관')
            assert granted==choices
            assert bool(rec.beta.since)==('beta-1' in choices)
            assert rec.vault.study==('pose-v1' in choices)
            expect(loc('#study-state')).to_have_text('참여 중' if rec.vault.study else '꺼짐')
            expect(loc('#participation-state')).to_have_text('모두 켜짐' if len(choices)==3 else '1개 켜짐')
            expect(loc('#beta-open')).not_to_be_visible()
            loc('#capture-state').click()
            loc('#recorder-settings > summary').click()
            expect(loc('#share-stats')).not_to_be_visible()
            expect(loc('#study-consent')).not_to_be_visible()
            loc('#study-panel > summary').click()
            expect(loc('#beta-auto')).to_have_count(1)
            if rec.beta.since:
                expect(loc('#beta-auto')).to_be_checked()
                loc('#beta-auto').uncheck()
                expect(loc('#beta-send-state')).to_have_text('자동 전송 꺼짐')
                assert not rec.beta.since
                expect(loc('#participation-state')).to_have_text('2개 켜짐' if rec.vault.study else '꺼짐')
                if rec.vault.study:
                    expect(loc('#account-code')).to_have_text('012345ABCDEF')
            assert not errors,errors


def check_quick_start(browser, folder):
    from recordings import Recorder
    from unittest.mock import Mock
    import cloud_archive
    errors=[]
    credentials=Mock()
    rec=Recorder(folder,lambda:'19.2',None,vault_credentials=credentials)
    seen=[]
    def transport(path,*args,**kwargs):
        seen.append(path)
        return {'/challenge':{},'/login':{'token':'a'*64},'/list':{'rows':[],'available':True}}[path]
    rec.vault.transport=transport
    def authenticate(challenge,done,cancel):
        done({'credential':'offline-test'})
    startup=Mock()
    startup.status.side_effect=lambda: startup.configure.called
    rec.vault.restoring=True
    with session(browser,folder,errors,rec,startup) as page,patch.object(cloud_archive.google_login,'authenticate',authenticate):
        loc=page.locator
        page.set_viewport_size({'width':1280,'height':720})
        expect(loc('#vault-state')).to_have_text('보관함 다시 연결 중')
        expect(loc('#quick-google')).not_to_be_visible()
        expect(loc('#vault-open')).to_have_text('직접 로그인')
        assert not seen
        rec.vault.restoring=False
        page.reload()
        expect(loc('#quick-all')).to_be_in_viewport()
        expect(loc('#quick-google')).to_be_in_viewport(ratio=1)
        expect(loc('#recording-match')).not_to_be_visible()
        expect(loc('#quick-launch')).to_be_visible()
        expect(loc('#quick-policy')).to_contain_text('Cloudflare')
        startup.configure.assert_not_called()
        credentials.save.assert_not_called()
        loc('#quick-google').click()
        expect(loc('#vault-state')).to_have_text('연결됨 · 7일 보관')
        expect(loc('#first-match-label')).to_contain_text('준비 완료')
        loc('#lab-tab').click()
        loc('#capture-state').click()
        expect(loc('#recording-preferences')).to_be_visible()
        page.keyboard.press('Escape')
        expect(loc('#lab-view')).to_be_visible()
        loc('#review-tab').click()
        expect(loc('#tft-startup')).to_be_checked()
        expect(loc('#recorder-enabled')).to_be_checked()
        expect(loc('#recorder-auto')).to_be_checked()
        expect(loc('#ai-provider')).to_have_value('builtin')
        expect(loc('#study-state')).to_have_text('꺼짐')
        assert not rec.share_since and not rec.study_since and not rec.beta.since
        assert seen==['/challenge','/login','/list'], seen
        startup.configure.assert_called_once_with(True)
        credentials.save.assert_called_once_with('a'*64)
        assert not errors,errors


def check_first_run(browser, folder):
    from recordings import Recorder
    recorder = Recorder(folder, lambda: '19.2', None)
    errors = []
    with session(browser, folder, errors, recorder) as page:
        page.set_viewport_size({'width':1366,'height':768})
        loc = page.locator
        expect(loc('#capture-state')).to_have_text('자동 기록 켜짐')
        loc('#check-version').click()
        button(page,'기록 점검').click()
        expect(loc('#beta-health')).to_contain_text('자동 기록 켜짐')
        expect(loc('#beta-auto')).not_to_be_checked()
        for wanted in [True,False]:
            with page.expect_response(lambda r:r.url.endswith('/api/beta-consent')) as saved:
                loc('#beta-auto').set_checked(wanted)
            assert saved.value.ok and bool(recorder.beta.since)==wanted
            assert not recorder.share_since and not recorder.study_since
            expect(loc('#beta-auto')).to_be_enabled()
            expect(loc('#beta-send-state')).to_contain_text('동의 후' if wanted else '자동 전송 꺼짐')
        loc('#beta-topic').select_option(label='아이템 착용자')
        expect(loc('#beta-preview')).to_have_value(re.compile('아이템 착용자'))
        page.evaluate('''()=>Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>{window.previewCopy=text}}})''')
        button(page,'점검 내용 복사').click()
        expect(loc('#beta-result')).to_have_text('복사했어요')
        assert page.evaluate('window.previewCopy')==loc('#beta-preview').input_value()
        page.evaluate('''()=>{navigator.clipboard.writeText=async()=>{throw Error()}}''')
        button(page,'점검 내용 복사').click()
        expect(loc('#beta-result')).to_contain_text('Ctrl+C')
        page.evaluate('()=>delete navigator.clipboard')
        page.keyboard.press('Escape')
        expect(loc('#beta-check')).not_to_be_visible()
        check_rematch_evidence(page)
        expect(loc('#share-stats')).not_to_be_checked()
        expect(loc('#ai-provider')).to_have_value('builtin')
        loc('#capture-state').click()
        loc('#recorder-settings > summary').click()
        for checked in (True, False):
            loc('#share-stats').set_checked(checked)
            with page.expect_response(lambda r: r.url.endswith('/api/recordings') and r.request.method=='POST') as saved:
                loc('#recorder-save').click()
            assert saved.value.ok and bool(recorder.share_since) == checked
            expect(loc('#recorder-save')).to_be_enabled()
        loc('#recorder-enabled').uncheck()
        expect(loc('#capture-state')).to_have_text('자동 기록 꺼짐')
        page.reload()
        expect(loc('#capture-state')).to_have_text('자동 기록 꺼짐')
        loc('.launch .primary').click()
        expect(loc('.arena-grid')).to_be_visible()
        loc('#lab-tab').click()
        # An initial catalog refresh can replace the picker while the tab opens.
        page.wait_for_function("""() => {
            const image = document.querySelector('#item-picker .item-art');
            if (!image) return false;
            image.scrollIntoView({block:'nearest'});
            return image.complete && image.naturalWidth > 0;
        }""")
        expect(loc('#item-picker .item-art').first).to_be_visible()
        assert page.evaluate('document.body.scrollWidth <= innerWidth')
        assert not errors, errors


def check_builtin_recovery(browser, folder):
    from recordings import MatchCapture, Recorder
    from PIL import Image

    def review(payload, key):
        assert payload['local'] and payload['builtin'] and not key and not payload['cloud']
        return app.analyze_review(payload, '', recorded=True, local=True, builtin=True)

    errors = []
    recorder = Recorder(folder, lambda: '19.2', review)
    recorder.configure(True, True, '', provider='cloud')
    game = MatchCapture(recorder.root, '19.2')
    for n in range(2):
        for t in (0,3):
            game.frame(f'3-{n+1}', 100 + n*40 + t, Image.new('RGB',(640,360)))
    game.manifest['analysisError'] = '공용 AI 무료 한도에 도달했습니다.'
    game.finish(True)
    recorder.analysis_worker.start()
    try:
        with session(browser, folder, errors, recorder) as page, patch('cloud_coach.complete') as cloud:
            page.locator('#review-tab').click()
            action=page.locator('#recover-builtin')
            expect(action).to_be_visible()
            expect(action).to_contain_text('2개 구간')
            path='/api/recordings/'+game.id+'/review'
            for request in [{'builtin':1},{'builtin':True,'round':1},{'builtin':True,'apiKey':'unused'}]:
                code=page.evaluate('''async ([path,body]) => (await fetch(path, {
                  method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
                })).status''',[path,request])
                assert code==400
            with page.expect_response(lambda r:r.url.endswith(path)) as response:
                action.click()
            assert response.value.status==202 and response.value.request.post_data_json=={'builtin':True}
            expect(page.locator('#match-storage')).to_contain_text('복기 생성 2/2',timeout=12000)
            expect(action).to_be_hidden()
            expect(page.locator('#ai-provider')).to_have_value('cloud')
            assert all(g['review']['builtin'] for g in recorder.match(game.id)['groups'])
            cloud.assert_not_called()
            assert not errors, errors
    finally:
        recorder.stop()
        recorder.analysis_worker.join(3)


def check_history(browser, folder):
    from recordings import MatchCapture, Recorder, write_json
    from PIL import Image
    recorder = Recorder(folder, lambda: '19.2', None)
    errors = []
    for day in range(1, 23):
        game = MatchCapture(recorder.root, '19.2')
        game.manifest['started'] = f'2026-10-{day:02d}T12:00:00'
        stage = '3-1' if day == 1 else '4-2'
        for t in (100, 103):
            game.frame(stage, t, Image.new('RGB', (640, 360)))
        game.finish(True)
        if day == 1:
            oldest = game.id
    broken = MatchCapture(recorder.root, '19.2')
    write_json(broken.directory / 'match.json', [])
    with session(browser, folder, errors, recorder) as page:
        page.set_viewport_size({'width':1366, 'height':768})
        loc = page.locator
        loc('#review-tab').click()
        expect(loc('#history-count')).to_have_text('20/22판')
        expect(loc('#history-warning')).to_contain_text('읽지 못한 경기 1개')
        expect(loc('#latest-match')).to_be_hidden()
        loc('#history-more').click()
        expect(loc('#history-count')).to_have_text('22판')
        expect(loc('#recording-match option')).to_have_count(23)
        expect(loc('#history-more')).to_be_hidden()
        loc('#recording-match').select_option(oldest)
        expect(loc('#recording-rounds')).to_contain_text('3-1')
        expect(loc('.capture-viewer')).to_have_attribute('data-round', oldest + '/1')
        page.wait_for_function('''() => {
            const hero=document.querySelector('.capture-viewer a img');
            const previews=[...document.querySelectorAll('.capture-strip img')];
            return hero?.naturalWidth===640 && previews.length===2 &&
              previews.every(img=>img.naturalWidth===320 && img.src.endsWith('?preview=1'));
        }''')
        loc('.capture-strip button').last.click()
        hero=loc('.capture-viewer a img')
        expect(hero).to_have_attribute('src',re.compile(r'/last\.jpg$'))
        hero.click()
        expect(loc('#zoom-image')).to_have_attribute('src',re.compile(r'/last\.jpg$'))
        page.keyboard.press('Escape')
        expect(loc('#zoom-image')).not_to_have_attribute('src',re.compile('.+'))
        loc('#latest-match').click()
        expect(loc('#recording-match')).to_have_value(game.id)
        expect(loc('.capture-viewer')).to_have_attribute('data-round', game.id + '/1')
        expect(loc('#latest-match')).to_be_hidden()
        # A background refresh should surface a new game without taking over the board.
        newest = MatchCapture(recorder.root, '19.2')
        newest.manifest['started'] = '2026-10-23T12:00:00'
        for t in (100, 103):
            newest.frame('5-1', t, Image.new('RGB', (320, 180)))
        newest.finish(True)
        expect(loc('#history-count')).to_have_text('23판', timeout=10000)
        expect(loc('.capture-viewer')).to_have_attribute('data-round', game.id + '/1')
        loc('#latest-match').click()
        expect(loc('#recording-rounds')).to_contain_text('5-1')
        expect(loc('.capture-viewer')).to_have_attribute('data-round', newest.id + '/1')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not errors, errors


def check_rematch_evidence(page):
    # Simulate three distinct saved captures without private game data.
    pattern = '**/api/recordings/synthetic/*/*.jpg'
    page.route(pattern,lambda r:r.fulfill(path=app.ROOT/'review-mascot.webp',content_type='image/webp'))
    page.evaluate("""async () => {
        const {units,items,gear,roster}=await GearAdvice.data();
        const id=units.keys().next().value;
        const point={team:1,x:.5,y:.22,aspect:1.8,capture:1};
        const holder={...point,unitId:id,unitSource:'재대결 기물 추적',openingMana:40,
          items:[{id:items.keys().next().value,similarity:.9}],
          witness:{...point,index:6,stage:'4-2',sharedItems:1},
          secondWitness:{...point,index:9,stage:'5-1',sharedItems:1}};
        const row={teams:[[],[{id,source:holder.unitSource}]],bars:[4,4],
          gear:{...point,version:gear.version,patch:roster.patchAtSync,holders:[holder],points:[point]}};
        const root=document.createElement('div');
        root.id='check-rematch';
        document.body.append(root);
        const source={image:(capture,index,slot)=>'/api/recordings/synthetic/'+(index||1)+'/'+(slot||'opening')+'.jpg',
          patch:roster.patchAtSync, status:'complete', frames:[], recognize:async()=>({row})};
        await GearAdvice.review(root,{},source);
        const session=new Map();
        const editStore={getItem:k=>session.get(k)??null,setItem:(k,v)=>session.set(k,v)};
        window.showResultItem=async(withResult=true,frame='opening.7')=>{
          const ids=gear.items.filter(i=>i.kind==='normal').slice(0,3).map(i=>i.id);
          const strip=ids.slice(0,withResult?3:2).map((id,i)=>({id,similarity:i===2?0:.92,fromResult:i===2}));
          const final={...row,confirmed:[0,1],bars:[0,1],teams:[[],[{id,source:'최종 결과 대조'}]],
            gear:{...row.gear,holders:[{...point,unitId:id,unitSource:'교전 장비·결과 대조',items:strip}]}};
          await GearAdvice.review(root,{}, {...source,key:'mock.7',frameKey:()=>frame,editStore,
            recognize:async()=>({row:final})});
        };
        const sample=await (await fetch('/demo.json')).json();
        sample.analysisProvider='local';
        delete sample.catalogRevision;
        sample.boards={own:{coverage:'미확인',units:[]},opponent:{coverage:'미확인',units:[]}};
        window.showThree=()=>renderReport(sample,null,false,source);
        window.showBroken=()=>renderReport(sample,null,false,{...source,image:()=>'/api/recordings/synthetic/1/middle.jpg'});
        window.showHint=(mode)=>{
          const shot=structuredClone(row);
          const rack=shot.gear.holders[0];
          delete rack.unitId;
          delete rack.unitSource;
          delete rack.rearCheck;
          rack.comparison={...point,index:6,stage:'4-2',sharedItems:1,currentMana:0,openingMana:0};
          shot.gear.points[0].suggestions=mode==='three'
            ? [id,...Array.from(units.keys()).slice(0,4)].map(id=>({id,basis:'명단·마나'}))
            : [{id,basis:'공통 스킬·장비',peer:6}];
          const image=(n,index)=>['blocked','three'].includes(mode) && index ? null :
            mode==='broken' && index ? '/api/recordings/synthetic/6/last.jpg' : source.image(n,index);
          renderReport(sample,null,false,{...source,image,recognize:async()=>({row:shot})});
        };
        window.showRear=()=>{
          holder.unitSource='후열 스킬·장비·마나 추정';
          holder.openingMana=0;
          holder.rearCheck={bars:1,followup:{x:.5,y:.11,aspect:1.8,frame:'opening-alt'}};
          delete holder.witness;
          renderReport(sample,null,false,source);
        };
        window.showComparison=()=>{
          holder.unitSource=row.teams[1][0].source='교전 간 외형·장비 대조';
          holder.witness.openingMana=42;
          delete holder.secondWitness;
          renderReport(sample,null,false,source);
        };
    }""")
    entry = page.locator('#check-rematch .advice-entry')
    entry.locator('summary').click()
    crops = entry.locator('.gear-zoom')
    expect(crops).to_have_count(3)
    expect(crops.nth(1)).to_contain_text('4-2 · 장비 1개 일치')
    expect(crops.nth(2)).to_contain_text('5-1 · 장비 1개 일치')
    assert '/9/opening.jpg' in crops.nth(2).locator('div').get_attribute('style')
    entry.locator('.advice-edit select').select_option('?')
    expect(crops).to_have_count(1)
    entry.locator('.gear-reset').click()
    expect(crops).to_have_count(3)
    page.evaluate('window.showResultItem()')
    entry.locator('summary').click()
    extra=entry.locator('.advice-edit label').last
    expect(extra).to_contain_text('최종 결과로 보완')
    expect(extra.locator('input')).to_be_checked()
    expect(entry.locator('.advice-icons .advice-chip')).to_have_count(3)
    entry.locator('.advice-edit select').select_option('?')
    expect(extra).to_contain_text('최종 결과 · 연결 보류')
    expect(extra.locator('input')).to_be_disabled()
    expect(extra.locator('input')).not_to_be_checked()
    expect(entry.locator('.advice-icons .advice-chip')).to_have_count(2)
    # Only the final result has changed. The user's correction belongs to
    # the same captured pair and never follows an unrelated opening.
    for js,expected in [('false','?'), ("true,'opening.8'",''), ('true','?')]:
        page.evaluate('window.showResultItem('+js+')')
        entry.locator('summary').click()
        expect(entry.locator('.advice-edit select')).to_have_value(expected)
    expect(extra.locator('input')).to_be_disabled()
    entry.locator('.gear-reset').click()
    expect(extra.locator('input')).to_be_checked()
    extra.locator('input').uncheck()
    expect(entry.locator('.advice-icons .advice-chip')).to_have_count(2)
    expect(entry.locator('.recognized-basis')).to_contain_text('교전 장비·결과 대조')
    page.evaluate('window.showResultItem(false)')
    expect(entry.locator('.advice-icons .advice-chip')).to_have_count(2)
    page.evaluate('window.showResultItem()')
    expect(extra.locator('input')).not_to_be_checked()
    expect(entry.locator('.advice-icons .advice-chip')).to_have_count(2)
    page.locator('#check-rematch').evaluate('root=>root.remove()')
    page.evaluate('window.showThree()')
    page.locator('.arena-grid .enemy .occupied').first.click()
    expect(page.locator('.arena-grid .enemy .unit-estimate').first).to_be_visible()
    expect(page.locator('.unit-proof')).to_contain_text('다른 교전')
    expect(page.locator('.unit-proof')).to_contain_text('재대결 기물 추적')
    expand = page.locator('.inspect-original')
    modal = page.get_by_role('dialog', name='기물 원본 확대')
    loaded = modal.locator('canvas[data-ready=true]')
    expect(expand).to_have_text('확대 비교')
    expect(modal).to_have_count(0)
    original_size = page.viewport_size
    page.set_viewport_size({'width':1024, 'height':640})
    expand.click()
    expect(loaded).to_have_count(3)
    expect(modal.locator('figcaption')).to_have_count(3)
    expect(modal.locator('.original-frame i:visible')).to_have_count(3)
    expect(modal).to_contain_text('5-1')
    expect(modal).to_contain_text('다른 상대일 수 있어요')
    assert modal.evaluate('el=>el.scrollWidth<=el.clientWidth && el.scrollHeight<=el.clientHeight')
    expect(modal.get_by_role('button', name='기물', exact=True)).to_have_attribute('aria-pressed','true')
    for label in ['주변','장비']:
        toggle = modal.get_by_role('button', name=label, exact=True)
        toggle.click()
        expect(toggle).to_have_attribute('aria-pressed','true')
        expect(loaded).to_have_count(3)
    page.keyboard.press('Escape')
    expect(page.locator('.original-dialog')).to_have_count(0)
    expect(expand).to_be_focused()
    page.set_viewport_size(original_size)
    page.evaluate('window.showComparison()')
    page.locator('.arena-grid .enemy .occupied').first.click()
    comparison = page.locator('.board-comparison')
    expect(comparison.locator('.gear-zoom')).to_have_count(2)
    expect(comparison).to_contain_text('현재 · 40%')
    expect(comparison).to_contain_text('4-2 · 42%')
    expect(comparison).to_contain_text('상대 플레이어는 다를 수 있어요')
    assert '/6/opening.jpg' in comparison.locator('.gear-zoom').last.locator('div').get_attribute('style')
    expand.click()
    expect(loaded).to_have_count(2)
    expect(modal).to_contain_text('마나 42%')
    modal.get_by_role('button', name='이름 수정').click()
    expect(page.locator('.piece-editor input')).to_be_focused()
    button(page, '미확인').click()
    expect(comparison).to_have_count(0)
    expect(page.locator('.reserve-unit')).to_have_count(0)
    expect(expand).to_have_text('원본 확대')
    expand.click()
    expect(loaded).to_have_count(1)
    expect(modal).not_to_contain_text('4-2')
    modal.get_by_role('button', name='장비·성급 수정').click()
    expect(page.get_by_role('dialog', name='장비·성급 수정')).to_be_visible()
    page.keyboard.press('Escape')
    button(page, '자동 복원').click()
    expect(comparison.locator('.gear-zoom')).to_have_count(2)
    page.evaluate('window.showRear()')
    page.locator('.arena-grid .enemy .occupied').first.click()
    expect(comparison).to_contain_text('배너 후')
    expand.click()
    expect(loaded).to_have_count(2)
    expect(modal).to_contain_text('배너 후')
    modal.get_by_role('button', name='닫기').click()
    expect(page.locator('#report .arena-detail:visible')).to_contain_text('원거리 후보')
    assert '/1/opening-alt.jpg' in comparison.locator('.gear-zoom').last.locator('div').get_attribute('style')
    button(page,'기물·장비').click()
    page.locator('#report .advice-entry summary').first.click()
    expect(page.locator('#report .gear-compare').first).to_contain_text('같은 교전 · 배너 후')
    button(page,'배치').click()
    button(page,'미확인').click()
    expect(page.locator('#report .arena-detail:visible')).not_to_contain_text('원거리 후보')
    expect(comparison).to_have_count(0)
    page.set_viewport_size({'width':1024, 'height':640})
    tile = page.locator('.arena-grid .enemy .occupied').first
    page.evaluate('window.showHint("linked")')
    tile.click()
    wearer = page.locator('#report .gear-review .advice-edit select').first
    suggested = wearer.locator('option[data-wearer-hint]')
    expect(suggested).to_have_count(1)
    proposed_id = suggested.first.get_attribute('value')
    expect(wearer).to_have_value('')
    expect(tile.locator('.local-face')).to_have_count(0)
    expand.click()
    pick = modal.locator('.original-pick')
    expect(pick).to_have_count(1)
    expect(pick).to_be_enabled()
    expect(pick).to_contain_text('공통 스킬·장비')
    expect(modal).to_contain_text('현재 칸에만')
    assert modal.evaluate('el=>el.scrollWidth<=el.clientWidth && el.scrollHeight<=el.clientHeight')
    pick.click()
    expect(tile).to_have_attribute('title',re.compile('직접 선택'))
    expect(wearer).to_have_value(proposed_id)
    expect(suggested).to_have_count(0)
    expect(tile.locator('.gear-icon')).to_have_count(1)
    expect(comparison).to_have_count(0)
    page.locator('.edit-feedback button').click()
    expect(tile.locator('.local-face')).to_have_count(0)
    expect(comparison).to_have_count(1)
    page.evaluate('window.showHint("blocked")')
    tile.click()
    expect(suggested).to_have_count(0)
    expand.click()
    expect(loaded).to_have_count(1)
    expect(pick).to_have_count(0)
    page.keyboard.press('Escape')
    page.evaluate('window.showHint("three")')
    tile.click()
    expect(suggested).to_have_count(3)
    expect(suggested.first).to_contain_text('추정 후보 · 명단·마나')
    assert wearer.evaluate('s=>new Set(Array.from(s.options,o=>o.value)).size===s.options.length')
    expand.click()
    expect(pick).to_have_count(3)
    expect(loaded).to_have_count(1)
    expect(pick.first).to_be_enabled()
    assert modal.evaluate('el=>el.scrollWidth<=el.clientWidth && el.scrollHeight<=el.clientHeight')
    page.keyboard.press('Escape')
    page.set_viewport_size(original_size)
    page.unroute(pattern)
    page.route(pattern,lambda r:r.fulfill(content_type='image/webp',body=b'damaged'))
    page.evaluate('window.showHint("broken")')
    tile.click()
    expand.click()
    expect(modal).to_contain_text('원본을 읽지 못했어요')
    expect(pick).to_be_disabled()
    page.keyboard.press('Escape')
    page.evaluate('window.showBroken()')
    page.locator('.arena-grid .enemy .occupied').first.click()
    expand.click()
    expect(modal).to_contain_text('원본을 읽지 못했어요')
    page.keyboard.press('Escape')
    page.unroute(pattern)


def check(browser, folder):
    errors = []
    with session(browser, folder, errors) as p:
        loc = p.locator
        # Price scenarios are transient and independent of the XP input.
        p.evaluate("Lessons.open('economy', {gold:60, purchase:2})")
        guide=loc('#lesson-guide')
        cap=guide.locator('[data-roll-budget] p')
        expect(cap).to_contain_text('최대 4회')
        guide.get_by_role('button',name='5G',exact=True).press('Enter')
        expect(cap).to_contain_text('최대 2회')
        guide.get_by_label('레벨업 비용(G)').fill('20')
        expect(cap).to_contain_text('최대 2회')
        guide.get_by_label('보유 골드').fill('54')
        expect(cap).to_contain_text('구매비 1G 부족')
        guide.get_by_label('보유 골드').fill('55')
        expect(cap).to_contain_text('구매 가능 · 유료 리롤 최대 0회')
        guide.get_by_role('button',name='닫기',exact=True).click()
        p.evaluate("Lessons.open('economy', {gold:60})")
        expect(guide.locator('[data-price=""]')).to_have_attribute('aria-pressed','true')
        expect(cap).to_contain_text('2~4회')
        expect(guide.locator('[data-roll-budget] small')).to_contain_text('7~9회')
        # Deliver the previous close event after opening a different round.
        p.evaluate("""() => new Promise(resolve => {
            const dialog = document.getElementById('lesson-guide');
            dialog.addEventListener('close', () => resolve(true), {once:true});
            dialog.close();
            Lessons.open('economy', {gold:60, purchase:2});
        })""")
        expect(guide.locator('[data-price="2"]')).to_have_attribute('aria-pressed','true')
        expect(cap).to_contain_text('최대 4회')
        p.evaluate("Lessons.open('economy', {gold:60})")
        p.set_viewport_size({'width':1024,'height':640})
        assert guide.locator('.lesson-content').evaluate(
            '(e)=>e.scrollWidth<=e.clientWidth && e.scrollHeight<=e.clientHeight+1')
        p.keyboard.press('Escape')
        p.set_viewport_size({'width':1370,'height':980})
        # An unarmed body match should be inspectable without loading the
        # capture until the user expands the local evidence.
        p.evaluate('''async () => {
            const root = document.createElement('aside');
            root.id = 'pose-test';
            document.body.prepend(root);
            const data = await (await fetch('/api/catalog')).json();
            const row = {
                gear:{version:data.dataVersion,patch:data.patchAtSync,holders:[],capture:1,aspect:2},
                teams:[[], [{id:data.units[0].id,source:'기물 외형 추정'}]], bars:[3,3],
                bodyMatches:[{id:data.units[0].id,team:1,x:.45,y:.12,equipped:false,frame:'opening-late'}]
            };
            await GearAdvice.review(root, {}, {
                recognize: async () => ({row}), image: (_,__,slot) => slot==='opening-late' ? '/TFT-Round-Review.ico' : null
            });
        }''')
        expect(loc('#pose-test .gear-zoom')).to_have_count(0)
        loc('#pose-test .body-evidence summary').click()
        expect(loc('#pose-test .gear-zoom')).to_have_count(1)
        expect(loc('#pose-test .gear-zoom')).to_contain_text('상대')
        expect(loc('#pose-test .gear-zoom')).to_contain_text('배너 후')
        loc('#pose-test').evaluate('(el)=>el.remove()')
        # The compact cloud/local path has no guaranteed opening positions.
        p.evaluate('''async () => {
            const sample = await (await fetch('/demo.json')).json();
            sample.analysisProvider='local';
            sample.factors=[];
            sample.boards.opponent={coverage:'미확인',units:[]};
            renderReport(sample, null, false, {status:'complete',patch:'18.1',frames:[]});
        }''')
        button(p, '이 교전 실험하기').press('Enter')
        expect(loc('#xp-status')).to_contain_text('일치하지 않아')
        button(p, '복기로 돌아가기').click()
        # Estimated coordinates and unlocated skills must never be conflated.
        p.evaluate('''async () => {
            const sample=await (await fetch('/demo.json')).json();
            const {roster,gear}=await GearAdvice.data();
            const [a,b]=roster.units.filter(u=>gear.portraits[u.id]);
            sample.analysisProvider='cloud';
            sample.boards={own:{coverage:'미확인',units:[]},opponent:{coverage:'미확인',units:[]}};
            delete sample.catalogRevision;
            const row={
                gear:{version:gear.version,patch:roster.patchAtSync,aspect:2,capture:1,holders:[
                    {team:0,x:.22,y:.36,items:Array(2).fill({id:gear.items.find(i=>i.icon).id,similarity:.91})}
                ]},
                teams:[[{id:b.id,source:'교전 스킬 추정'}],[{id:a.id,source:'기물 외형 추정'}]],
                bars:[2,3],bodyMatches:[{id:a.id,team:1,x:.5,y:.239,equipped:false},
                    {id:b.id,team:1,x:.5,y:.239,equipped:false,frame:'opening-late'}]
            };
            renderReport(sample,null,false,{status:'complete',frames:[],patch:roster.patchAtSync,
                recognize:async()=>({row}),image:()=>null});
        }''')
        expect(loc('.enemy .occupied[data-row="1"][data-column="4"] .local-face')).to_have_count(1)
        expect(loc('.ally .occupied')).to_have_count(0)
        expect(loc('.arena-reserve .reserve-unit')).to_have_count(3)
        rack=loc('.arena-reserve .reserve-unit:has(.link-gear)')
        expect(rack.locator('.gear-icon')).to_have_count(2)
        assert rack.evaluate('(b)=>b.scrollWidth<=b.clientWidth+1')
        rack.click()
        expect(loc('#report .arena-detail:visible')).to_contain_text('장비 2개 · 착용자 미확인')
        late = loc('.arena-reserve .later-sighting')
        expect(late).to_have_count(1)
        assert not late.evaluate('(button)=>button.draggable')
        late.click()
        expect(loc('#report .arena-detail:visible')).to_contain_text('시작 배치와 모의전에서 제외')
        expect(loc('#report .arena-detail:visible .open-rack')).to_have_count(0)
        expect(loc('.arena-sparse')).to_have_count(0)
        loc('.enemy .occupied').click()
        expect(loc('#report .arena-detail:visible')).to_contain_text('1열 4칸')
        button(p, '기물·장비').click()
        expect(loc('#report .gear-review')).to_be_visible()
        button(p, '배치').click()
        p.route('**/api/recordings/check/1/both-bars.jpg', lambda r:r.fulfill(path=app.ROOT/'TFT-Round-Review.ico'))
        p.evaluate('''async () => {
            const sample=await (await fetch('/demo.json')).json();
            const {roster,gear}=await GearAdvice.data();
            const unit=roster.units.find(u=>gear.portraitRoster.includes(u.id));
            const p={x:.5,y:.239,team:1,suggestions:[{id:unit.id,basis:'명단·마나'}]};
            const q={...p,x:.5535};
            const item=gear.items.find(i=>i.icon);
            const row={gear:{version:gear.version,patch:roster.patchAtSync,aspect:2,capture:1,
                holders:[{...p,items:[{id:item.id,similarity:.91}],comparison:{...p,index:7,stage:'4-5',
                  aspect:2,capture:1,currentMana:0,openingMana:0,sharedItems:1}}],points:[p,q,{team:0,x:.5,y:.379}]},
                teams:[[],[{id:unit.id,source:'교전 스킬 추정'}]],bars:[2,2]};
            sample.analysisProvider='local';
            delete sample.catalogRevision;
            sample.boards={own:{coverage:'미확인',units:[]},opponent:{coverage:'미확인',units:[]}};
            row.augments=[{id:'DA_CalculatedLoss',name:'계산된 패배'}];
            window.renderEdits=()=>renderReport(sample,null,false,{key:'check.1',status:'complete',
                evidence:Object.assign(document.createElement('section'),{id:'compare-test'}),
                patch:roster.patchAtSync,frames:[],recognize:async()=>({row}),
                image:()=>'/api/recordings/check/1/both-bars.jpg'});
            window.renderEdits();
        }''')
        first=loc('.enemy button[data-column="4"]')
        second=loc('.enemy button[data-column="5"]')
        reserve=loc('.reserve-unit[draggable=true]')
        ally=loc('.ally .occupied')
        p.set_viewport_size({'width':1366,'height':768})
        shortcut=loc('.enemy .wearer-next')
        expect(loc('.coach-check')).to_contain_text('장비 1개')
        expect(loc('.arena-sparse')).to_contain_text('이름 표시 0/3칸')
        loc('.arena-compare').click()
        expect(loc('#compare-test')).not_to_have_attribute('hidden','')
        button(p, '배치').click()
        loc('.coach-check').click()
        expect(first).to_have_attribute('aria-pressed','true')
        expect(loc('.coach-more')).not_to_have_attribute('open','')
        loc('.coach-more summary').click()
        expect(loc('.coach-more .round-augments')).to_be_visible()
        loc('.coach-more summary').click()
        shortcut.press('Enter')
        expect(first).to_have_attribute('aria-pressed','true')
        expect(first).to_have_attribute('data-wearer','true')
        expect(loc('.inspect-head')).to_contain_text('착용자 미확인')
        expect(loc('.arena-grid [data-unidentified]')).to_have_count(3)
        skip=loc('.piece-tools .skip-unknown')
        for target in (second,ally,first):
            skip.press('Enter')
            expect(target).to_have_attribute('aria-pressed','true')
            expect(skip).to_be_focused()
        expect(loc('.edited-next')).to_have_count(0)
        expect(first.locator('.gear-icon')).to_have_count(1)
        expect(reserve).to_have_count(1)
        button(p,'전체 기물 보기').click()
        expect(loc('.piece-choice')).to_have_count(8)
        button(p,'다음 기물 목록').click()
        expect(loc('.piece-pages small')).to_contain_text('2 /')
        button(p,'5코스트 기물 보기').click()
        expect(loc('.piece-choice:not([data-cost="5"])')).to_have_count(0)
        search=loc('.piece-editor input')
        search.fill('ㅍㅇㅋ')
        expect(loc('.piece-choice[data-unit="DA_Pyke19"]')).to_be_visible()
        button(p,'전체 기물 보기').click()
        search.fill('ㅍㅌㅋ')
        expect(loc('.piece-choice').first).to_have_attribute('title',re.compile('펜타킬'))
        button(p,'인식 후보 보기').click()
        expect(search).to_have_value('')
        expect(loc('.piece-choice')).to_have_count(1)
        expect(loc('.board-comparison')).to_contain_text('4-5 · 0%')
        expect(loc('.board-comparison')).to_contain_text('확인이 필요해요')
        expect(loc('.board-comparison .gear-zoom')).to_have_count(2)
        button(p,'기물·장비').click()
        entry=loc('.advice-entry').first
        entry.locator('summary').click()
        expect(entry.locator('.gear-zoom')).to_have_count(2)
        expect(entry.locator('.gear-compare')).to_contain_text('확인이 필요해요')
        entry.locator('summary').click()
        button(p,'배치').click()
        reserve.drag_to(ally)
        expect(ally.locator('.local-face')).to_have_count(0)
        expect(loc('.can-link')).to_have_count(0)
        reserve.drag_to(first)
        expect(first.locator('.local-face')).to_have_count(1)
        expect(first.locator('.gear-icon')).to_have_count(1)
        expect(reserve).to_have_count(0)
        expect(loc('.recognized-team').last).to_contain_text('착용자 연결 1/1개')
        expect(shortcut).to_have_count(0)
        expect(loc('.board-comparison')).to_have_count(0)
        loc('.edit-feedback button').click()
        expect(first.locator('.local-face')).to_have_count(0)
        expect(shortcut).to_have_count(1)
        expect(loc('.board-comparison .gear-zoom')).to_have_count(2)
        reserve.press('Enter')
        expect(loc('.link-choice')).to_have_count(2)
        expect(loc('.link-choice .sprite-crop')).to_have_count(2)
        expect(loc('.link-choice .sprite-crop').first).to_have_css('position','static')
        expect(loc('.link-choice .gear-icon')).to_have_count(1)
        expect(loc('.link-choice').first).to_be_focused()
        expect(loc('.enemy .link-focus[data-column="4"]')).to_have_count(1)
        loc('.link-choice').first.press('Enter')
        expect(first.locator('.local-face')).to_have_count(1)
        button(p,'기물·장비').click()
        loc('.advice-entry summary').first.click()
        omit=loc('.advice-edit input[type=checkbox]').first
        omit.uncheck()
        button(p,'배치').click()
        expect(first.locator('.gear-icon')).to_have_count(0)
        expect(first.locator('.local-face')).to_have_count(1)
        p.evaluate('window.renderEdits()')
        expect(first.locator('.local-face')).to_have_count(1)
        loc('.enemy .edited-next').click()
        expect(first).to_have_attribute('aria-pressed','true')
        expect(first.locator('.gear-icon')).to_have_count(0)
        button(p,'기물·장비').click()
        loc('.advice-entry summary').first.click()
        button(p,'자동 인식으로 복원').click()
        button(p,'배치').click()
        expect(first.locator('.gear-icon')).to_have_count(1)
        expect(first.locator('.local-face')).to_have_count(0)
        expect(loc('.enemy .edited-next')).to_have_count(0)
        p.set_viewport_size({'width':1370,'height':980})
        first.click()
        loc('.other-positions .position-link').click()
        expect(second).to_have_attribute('aria-pressed','true')
        loc('.piece-choice').first.click()
        expect(second.locator('.local-face')).to_have_count(1)
        loc('.edit-feedback button').click()
        expect(second.locator('.local-face')).to_have_count(0)
        first.click()
        loc('.piece-choice').first.click()
        expect(first.locator('.gear-icon')).to_have_count(1)
        expect(first.locator('.local-face')).to_have_count(1)
        expect(loc('.recognized-team').last).to_contain_text('착용자 연결 1/1개')
        p.evaluate('window.renderEdits()')
        expect(first.locator('.local-face')).to_have_count(1)
        first.click()
        button(p,'자동 복원').click()
        expect(first.locator('.local-face')).to_have_count(0)
        expect(loc('.recognized-team').last).to_contain_text('착용자 연결 0/1개')
        p.set_viewport_size({'width':1366,'height':768})
        second.click()
        loc('.piece-choice').first.click()
        button(p,'장비·성급 수정').click()
        rack=loc('.rack-dialog[open]')
        expect(rack).to_be_visible()
        expect(rack.locator('.rack-item img').first).to_be_visible()
        assert rack.evaluate('e=>e.scrollWidth<=e.clientWidth && e.scrollHeight<=e.clientHeight')
        button(p,'다음 아이템 목록').click()
        expect(rack.locator('.rack-search small')).to_have_text(re.compile('^2 / [0-9]+$'))
        button(p,'이전 아이템 목록').click()
        button(p,'2성').click()
        blade=rack.locator('[data-item="DA_InfinityEdge"]')
        blade.click()
        blade.click()
        rack.locator('[data-item="DA_ThiefsGloves"]').click()
        expect(rack.locator('.rack-message')).to_contain_text('단독')
        expect(rack.locator('.rack-remove')).to_have_count(2)
        button(p,'이 라운드에 적용').click()
        expect(second.locator('.gear-icon')).to_have_count(2)
        expect(second.locator('.board-rank')).to_have_text('★★')
        expect(loc('.recognized-team').last).to_contain_text('착용자 연결 2/3개')
        expect(loc('.recognized-team').last.locator('.recognized-stars')).to_have_text('★★')
        # Names and their star corrections can move. Both sets of items stay
        # where they were observed. A cross-team drag must have no effect.
        expect(second).to_have_attribute('draggable','true')
        second.drag_to(ally)
        expect(ally.locator('.local-face')).to_have_count(0)
        expect(loc('.can-link')).to_have_count(0)
        second.drag_to(first)
        expect(first.locator('.board-rank')).to_have_text('★★')
        expect(first.locator('.gear-icon')).to_have_count(1)
        expect(second.locator('.gear-icon')).to_have_count(2)
        expect(second.locator('.local-face')).to_have_count(0)
        expect(loc('.edit-feedback')).to_contain_text('이름 이동')
        loc('.edit-feedback button').click()
        expect(second.locator('.board-rank')).to_have_text('★★')
        expect(first.locator('.local-face')).to_have_count(0)
        button(p,'이름 이동').press('Enter')
        expect(loc('.link-choice')).to_have_count(1)
        expect(loc('.link-choice')).to_be_focused()
        loc('.link-choice').press('Enter')
        p.evaluate('window.renderEdits()')
        expect(first.locator('.board-rank')).to_have_text('★★')
        expect(first.locator('.gear-icon')).to_have_count(1)
        expect(second.locator('.gear-icon')).to_have_count(2)
        first.drag_to(second)
        expect(second.locator('.board-rank')).to_have_text('★★')
        p.evaluate('window.renderEdits()')
        expect(second.locator('.gear-icon')).to_have_count(2)
        second.click()
        button(p,'장비·성급 수정').click()
        button(p,'장비 없음').click()
        p.keyboard.press('Escape')
        expect(second.locator('.gear-icon')).to_have_count(2)
        button(p,'장비·성급 수정').click()
        button(p,'장비 없음').click()
        button(p,'이 라운드에 적용').click()
        expect(second.locator('.gear-icon')).to_have_count(0)
        expect(loc('#report .arena-detail:visible')).to_contain_text('장비 없음 · 직접 확인')
        loc('.edit-feedback button').click()
        expect(second.locator('.gear-icon')).to_have_count(2)
        button(p,'장비·성급 수정').click()
        button(p,'장비·성급 복원').click()
        expect(second.locator('.board-rank')).to_have_count(0)
        expect(second.locator('.local-face')).to_have_count(1)
        expect(second.locator('.gear-icon')).to_have_count(0)
        first.click()
        button(p,'장비·성급 수정').click()
        rack.locator('.rack-slot').first.click()
        rack.locator('input').fill('ㅁㅎㅇㄷㄱ')
        blade.click()
        button(p,'이 라운드에 적용').click()
        expect(first).to_have_attribute('title', re.compile('무한의 대검'))
        loc('.edit-feedback button').click()
        expect(first.locator('.gear-icon')).to_have_count(1)
        p.set_viewport_size({'width':1370,'height':980})
        loc('#check-version').click()
        loc('#demo').click()
        expect(loc('.arena-grid .board-portrait')).to_have_count(13)
        expect(loc('#report .hex-cell')).to_have_count(56)
        expect(loc('#app-update')).not_to_be_visible()
        expect(loc('#demo')).not_to_be_visible()
        expect(loc('#experiment-example')).not_to_be_visible()
        assert loc('#report').evaluate('e=>!e.innerText.includes("공용 AI")')
        expect(loc('.review-tabs > button:visible')).to_have_count(2)
        expect(loc('.round-brief .analysis-method')).to_have_count(0)
        loc('.review-more > summary').click()
        expect(button(p, '분석 근거')).to_be_visible()
        p.keyboard.press('Escape')
        expect(button(p, '분석 근거')).not_to_be_visible()
        button(p, '이 교전 실험하기').press('Enter')
        expect(button(p, '확정하고 실험하기')).to_be_disabled()
        expect(loc('.xp-edit .xp-warning').first).to_contain_text('장비 미확인')
        for b in loc('.xp-edit input').all():
            b.check()
        expect(button(p, '확정하고 실험하기')).to_be_disabled()
        for b in reversed(button(p, '장비 없음').all()):
            b.click()
        for _ in range(2):
            loc('.xp-edit select[aria-label$="장비 추가"]').first.select_option('DA_InfinityEdge')
        expect(button(p, '무한의 대검 ×')).to_have_count(2)
        for b in loc('.xp-edit input').all():
            b.check()
        button(p, '확정하고 실험하기').click()
        expect(loc('.xp-board')).to_have_count(3)
        loc('#review-tab').click()
        expect(loc('#report .hex-cell')).to_have_count(56)
        start = perf_counter()
        loc('#check-version').click()
        loc('#experiment-example').click()
        compare = button(p, '대안 3개 비교 · 각 20회')
        compare.click()
        loc('.xp-result').wait_for()
        print('Offline example to comparison (s)', round(perf_counter() - start, 2))
        print('Worker comparison (ms)', loc('.xp-result details').first.text_content().split('계산 ')[-1].split('ms')[0])
        assert loc('.xp-cell').count() == 84
        result = loc('.xp-metrics').inner_text()
        loc('.trial-review summary').first.click()
        loc('.trial-grid').get_by_text('베인', exact=False).first.wait_for()
        loc('.trial-cell[aria-pressed=true]').press('ArrowRight')
        loc('.trial-review summary').first.click()
        loc('.xp-actions input').fill('후열 이동 비교')
        button(p, '실험 노트 저장').click()
        expect(button(p, '저장 완료')).to_be_visible()
        button(p, '연구실에 복사').click()
        expect(loc('#lab-boards .occupied')).to_have_count(10)
        loc('#lab-undo').click()
        expect(loc('#lab-boards .occupied')).to_have_count(0)
        loc('#experiment-tab').click()
        button(p, '원본으로 복구').click()
        expect(loc('.xp-changed')).to_have_count(0)
        tiles = loc('.xp-b2 .xp-cell')
        tiles.nth(22).drag_to(tiles.nth(21))
        button(p, '직접 변경 비교 · 20회').click()
        loc('.xp-result').wait_for()
        button(p, '원본으로 복구').click()
        tiles.nth(22).press('Enter')
        tiles.nth(21).press('Enter')
        expect(button(p, '직접 변경 비교 · 20회')).to_be_visible()
        button(p, '원본으로 복구').click()
        compare.click()
        button(p, '계산 취소').click()
        expect(loc('#xp-status')).to_contain_text('취소')
        p.route('**/api/experiment/status', lambda r: r.fulfill(json={'active': True}))
        compare.click()
        expect(loc('#xp-status')).to_contain_text('경기 종료')
        p.unroute('**/api/experiment/status')
        # Simulate a new recording while a worker is still starting up.
        p.route('**/experiment-worker.js', lambda r: r.fulfill(
            content_type='text/javascript', body='self.onmessage = () => {};'))
        checks = iter([False, True])
        p.route('**/api/experiment/status', lambda r: r.fulfill(json={'active': next(checks, True)}))
        compare.click()
        expect(loc('#xp-status')).to_contain_text('녹화가 시작')
        p.unroute('**/experiment-worker.js')
        p.unroute('**/api/experiment/status')
        p.set_viewport_size({'width': 680, 'height': 900})
        button(p, '상대').click()
        expect(loc('.xp-b1')).to_be_visible()
        expect(loc('.xp-b0')).not_to_be_visible()
        assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
    # New server, new port, fresh browser storage. Only the app data folder survives.
    with session(browser, folder, errors) as p:
        loc = p.locator
        loc('#experiment-tab').click()
        loc('#xp-content button').first.click()
        expect(loc('.xp-actions input')).to_have_value('후열 이동 비교')
        assert loc('.xp-metrics').inner_text() == result
        button(p, '같은 시드로 재생').click()
        loc('.trial-review').wait_for()
        with patch('experiments.rules_revision', return_value='different'):
            loc('#xp-notes').click()
            loc('#xp-content button').first.click()
            expect(loc('.xp-chip').last).to_contain_text('과거 결과')
            expect(button(p, '같은 시드로 재생')).to_have_count(0)
            assert loc('.xp-metrics').inner_text() == result
        p.once('dialog', lambda dialog: dialog.accept())
        button(p, '삭제').click()
        expect(loc('#xp-content h2')).to_contain_text('노트 · 0')
        assert not errors, errors

    # Match selection, keyboard steps and the native recording path use the
    # same report as an upload. Exercise them against a synthetic recording.
    with session(browser, folder, errors) as p:
        sample = p.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='saved', started='2026-01-02T00:00:00Z', status='complete', rounds=5,
                    recoveredEnd=True,captureDelaySeconds=234)
        groups = [dict(index=i, stage=f'4-{i}', frames=[], review=dict(sample, verdict=v))
                  for i, v in enumerate(['승리', '패배', '승리'], 1)]
        groups[0].update(frames=['opening','both-bars','middle','last'], reviewFrames=['both-bars','middle'],
                         unreadableFrames=['last'],
                         compactShopFrames=['opening'], frameTimes={'opening':20,'both-bars':22,'middle':35},
                         viewBreaks=[20], stageRechecked=True, captureGaps=[dict(after=23, seconds=10)])
        groups[0]['review']['factors'] = [dict(sample['factors'][0], captureNumber=1)]
        groups[0]['review']['perspectives'] = [
            dict(number=1,view='내 실제 교전',basis='양쪽 체력 막대'),
            dict(number=2,view='정찰',basis='다른 시점')]
        held = app.analyze_review(dict(captures=[], viewBlocked=True, details=dict(stage='4-5')),
                                  '', recorded=True, local=True, builtin=True)
        groups.append(dict(index=4, stage='4-5', frames=['opening'], review=held,
                           reviewFrames=[], compactShopFrames=['opening']))
        groups.append(dict(index=5, stage='4-6', frames=['first'], unreadableFrames=['first'],
                           error='저장된 캡처를 읽지 못했습니다.'))
        p.route('**/api/recordings', lambda route: route.fulfill(json=dict(
            available=True, matches=[meta], enabled=True, autoAnalyze=True, provider='local')))
        p.route('**/api/recordings/saved', lambda route: route.fulfill(json=dict(meta, groups=groups)))
        p.route('**/api/recordings/saved/*/*.jpg*', lambda route: route.fulfill(
            path=app.ROOT/'review-mascot.webp', content_type='image/webp'))
        p.evaluate("()=>RecordingView.open('saved')")
        viewer = p.locator('.capture-viewer')
        expect(viewer).to_have_count(1)
        expect(viewer.locator('img[src]')).to_have_count(0)
        p.locator('.review-more > summary').click()
        button(p, '원본 캡처').click()
        expect(viewer.locator('.capture-strip img[src$="?preview=1"]')).to_have_count(3)
        expect(viewer.locator('a img')).to_have_attribute('src',re.compile(r'/both-bars\.jpg$'))
        expect(p.locator('#recording-match option:checked')).to_contain_text('종료 복구')
        expect(p.locator('#recording-analysis-status')).to_contain_text('기록 중단 전')
        expect(p.locator('#recording-analysis-status')).to_contain_text('경기 진입 약 3분 54초 뒤부터 기록했어요.')
        expect(viewer.locator('.frame-shortcuts')).to_contain_text('라운드 번호 재확인')
        gap = button(p, '수신 공백 · 10초')
        gap.click()
        expect(viewer).to_have_attribute('data-current','middle')
        gap.click()
        expect(viewer).to_have_attribute('data-current','both-bars')
        expect(p.locator('.skipped-frames')).to_contain_text('캡처 1장')
        expect(viewer.locator('.capture-strip button')).to_have_count(3)
        expect(viewer.locator('[data-frame="last"]')).to_have_count(0)
        expect(viewer).to_have_attribute('data-current','both-bars')
        viewer.locator('a img').click()
        expect(p.locator('#zoom-caption')).to_contain_text('22초 · 교전 근거')
        expect(p.locator('#zoom-index')).to_have_text('2 / 3')
        p.keyboard.press('ArrowRight')
        expect(p.locator('#zoom-warning')).to_contain_text('정찰 추정')
        expect(button(p,'다음 장면')).to_be_disabled()
        button(p,'교전 근거로').click()
        expect(p.locator('#zoom-warning')).to_be_hidden()
        p.keyboard.press('Home')
        expect(p.locator('#zoom-warning')).to_contain_text('상점 접힘')
        expect(button(p,'이전 장면')).to_be_disabled()
        p.keyboard.press('End')
        expect(p.locator('#zoom-image')).to_be_visible()
        p.keyboard.press('Escape')
        expect(viewer).to_have_attribute('data-current','middle')
        expect(p.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index','1')
        button(p, '시점 확인 · 2장').click()
        expect(viewer).to_have_attribute('data-current','opening')
        expect(viewer.locator('strong')).to_contain_text('상점 접힘')
        button(p, '시점 확인 · 2장').click()
        expect(viewer).to_have_attribute('data-current','middle')
        expect(viewer.locator('strong')).to_contain_text('정찰 추정')
        button(p, '교전 근거 보기').click()
        expect(viewer).to_have_attribute('data-current','both-bars')
        button(p, '경기 요약').click()
        expect(p.locator('.map-jump[data-index="4"]')).to_contain_text('시점 보류')
        expect(p.locator('.match-heading')).to_contain_text('2승 1패')
        expect(p.locator('.match-heading')).to_contain_text('미확인 2개')
        expect(p.locator('.match-heading')).to_contain_text('기록된 구간만 집계')
        expect(p.locator('.map-jump.has-issue')).to_have_count(3)
        button(p,'기록 점검 3').click()
        expect(p.locator('#recording-rounds button:visible')).to_have_count(3)
        expect(p.locator('.recording-evidence')).to_be_visible()
        expect(p.locator('.check-reasons')).to_contain_text('수신 공백 10초')
        expect(p.locator('.check-reasons')).to_contain_text('읽기 실패 1장')
        expect(p.locator('.capture-viewer a img')).to_have_attribute('src',re.compile(r'/both-bars\.jpg$'))
        p.keyboard.press('ArrowRight')
        expect(p.locator('.check-reasons')).to_contain_text('시점 보류')
        expect(p.locator('.recording-evidence')).to_be_visible()
        p.keyboard.press('ArrowRight')
        expect(p.locator('.analysis-notice')).to_be_visible()
        expect(button(p,'다음 라운드')).to_be_disabled()
        p.keyboard.press('ArrowLeft')
        expect(p.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index','4')
        p.locator('#round-filter [data-filter=""]').click()
        expect(p.locator('#recording-rounds button:visible')).to_have_count(5)
        expect(p.locator('.check-reasons')).to_have_count(0)
        button(p, '경기 요약').click()
        p.locator('.map-jump[data-index="2"]').click()
        expect(p.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index','2')
        p.locator('#round-filter [data-filter="unknown"]').click()
        expect(p.locator('#recording-rounds button:visible')).to_have_count(1)
        expect(p.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index','4')
        expect(p.locator('.round-brief')).to_contain_text('상점이 접힌 장면')
        expect(button(p, '이 교전 실험하기')).to_be_disabled()
        expect(button(p, '기물·장비')).to_have_count(0)
        p.locator('#round-filter [data-filter="pending"]').click()
        expect(p.locator('.analysis-notice')).to_contain_text('저장된 캡처를 읽지 못했습니다.')
        expect(button(p, '분석 다시 시도')).to_be_enabled()
        expect(p.locator('.capture-viewer')).to_have_count(0)
        p.locator('.pending-overview summary').click()
        p.locator('.map-jump[data-index="2"]').click()
        expect(p.locator('#recording-rounds button:visible')).to_have_count(5)
        p.locator('#round-filter [data-filter="승리"]').click()
        expect(p.locator('#recording-rounds button:visible')).to_have_count(2)
        p.keyboard.press('ArrowRight')
        expect(p.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index','3')
        p.locator('.review-more > summary').click()
        button(p, '원본 캡처').click()
        expect(p.locator('.recording-evidence')).to_be_visible()
        p.keyboard.press('ArrowLeft')
        expect(p.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index','1')
        expect(p.locator('.arena-grid .board-portrait')).to_have_count(13)
        button(p, '덱 연구실로').click()
        expect(p.locator('#lab-boards .occupied')).to_have_count(13)
        picker = p.locator('#champion-picker .champion-tile').first
        p.locator('#unit-query').fill('ㅍㅌㅋ')
        expect(picker.locator('.picker-portrait.local-face')).to_be_visible()
        opponent = p.locator('#lab-boards .opponent .occupied')
        initial = opponent.count()
        for n in (1,2):
            picker.click(modifiers=['Shift'])
            expect(opponent).to_have_count(initial+n)
        p.locator('#unit-query').fill('단단한 바위')
        picker.click(modifiers=['Control'])
        expect(opponent).to_have_count(initial+2)
        expect(p.locator('#lab-boards .occupied')).to_have_count(16)
        p.locator('#lab-undo').click()
        expect(p.locator('#lab-boards .occupied')).to_have_count(15)
        controls = p.locator('#lab-boards .augment-controls')
        expect(controls).to_have_count(2)
        controls.first.locator('summary').click()
        expect(controls.first.locator('select').first.locator('option')).to_have_count(33)
        controls.first.locator('select').first.select_option('DA_GroupHugII')
        expect(controls.first).to_contain_text('단체 포옹 II')
        expect(controls.first).to_contain_text('인접한 다른 아군')
        p.locator('#lab-undo').click()
        if not controls.first.evaluate('el=>el.open'):
            controls.first.locator('summary').click()
        controls.first.locator('select').first.select_option('DA_BoxingLessons')
        expect(controls.first.locator('summary')).to_contain_text('권투 교습')
        expect(controls.last.locator('summary')).to_contain_text('0/3')
        expect(controls.first.locator('select').nth(1).locator('option[value="DA_BoxingLessons"]')).to_be_disabled()
        p.locator('#lab-undo').click()
        expect(controls.first.locator('summary')).to_contain_text('0/3')
        assert not errors, errors


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        folder = Path(temp)
        with patch.multiple(app.catalog, DATA_DIR=folder, LOCAL=folder/'local', LEGACY=folder/'legacy'), \
                driver.chromium.launch(channel='msedge') as browser:
            check_window_menu(browser, folder / 'menu')
            check_capture_signal(browser, folder / 'signal')
            check_detail_retry(browser,folder/'detail-retry')
            check_recognition_refresh(browser, folder / 'recognition')
            check_vault_crops(browser, folder / 'vault-crops')
            check_gear_confirmation(browser, folder / 'gear-confirmation')
            check_wearer_progress(browser, folder / 'wearer-progress')
            check_archived_coaching_origin(browser, folder / 'coaching-origin')
            check_first_fight(browser, folder / 'first-fight')
            check_duplicate_rounds(browser, folder / 'duplicates')
            check_ready_fight(browser, folder / 'ready-fight')
            check_growth_comparison(browser, folder / 'growth')
            check_turn_comparison(browser, folder / 'turn')
            check_streak_comparison(browser, folder / 'streak')
            check_first_run(browser, folder / 'first')
            check_account(browser, folder / 'account')
            check_quick_start(browser, folder / 'quick')
            check_login_choices(browser, folder / 'choices')
            check_upgrade_options(browser, folder / 'upgrade')
            check_history(browser, folder / 'archive')
            check_builtin_recovery(browser, folder / 'recovery')
            check(browser, folder)
            print('Offline browser checks passed')
