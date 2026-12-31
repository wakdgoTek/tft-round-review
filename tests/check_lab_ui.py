"""Offline smoke test with a new server port and browser profile per launch."""
from tests.check_experiment_ui import (Path, tempfile, sync_playwright, patch, app, session, expect, button)


def check_opening_import(p):
    p.evaluate("""async () => {
      const roster=await (await fetch('/api/catalog')).json();
      const opening={row:1,column:4,unitId:'DA_Sett19',stars:2,items:['DA_BlueBuff']};
      const later={...opening,stars:3,items:['DA_EdgeOfNight','DA_BlueBuff'],later:'opening-late'};
      const legacy={...opening,column:5,frame:'opening-alt'};
      const own={coverage:'확인 가능',units:[opening,later]};
      const opponent={coverage:'확인 가능',units:[legacy]};
      await Lab.importReview({boards:{own,opponent},catalogRevision:roster.dataRevision});
    }""")
    expect(p.locator('#lab-boards .occupied')).to_have_attribute('data-rank','2')
    expect(p.locator('#lab-boards .gear-icon')).to_have_count(1)
    expect(p.locator('#lab-boards .opponent .occupied')).to_have_count(0)
    expect(p.locator('#lab-import')).to_contain_text('부분 모의전')
    expect(p.locator('#lab-import')).to_contain_text('시작 배치에서 제외')


def check_equipment_confirmation(p):
    season = p.evaluate("""async () => {
      const roster=await (await fetch('/api/catalog')).json();
      const team={coverage:'확인 가능',units:[{row:1,column:1,unitId:'DA_Sett19',stars:2,
        items:['DA_BlueBuff','DA_EdgeOfNight','DA_Bloodthirster'],resultItemIndex:2}]};
      await Lab.importReview({boards:{own:team,opponent:{coverage:'확인 가능',units:[]}},
        catalogRevision:roster.dataRevision});
      return roster.set;
    }""")
    def saved():
        expect(p.locator('#deck-status')).to_contain_text('저장됨')
        return p.evaluate("""async season => (await (await fetch('/api/decks',{
            method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({season,action:'resume'})
        })).json()).data.current.boards[0][0]""", season)

    expect(p.locator('#lab-import')).to_contain_text('최종 결과')
    expect(p.locator('#lab-boards .gear-icon')).to_have_count(2)
    confirm = p.get_by_role('button', name='남은 칸 비어 있음', exact=True)
    expect(confirm).to_be_visible()
    unit = saved()
    assert unit.get('slotUnverified') and unit['items'] == ['DA_BlueBuff','DA_EdgeOfNight']
    confirm.click()
    expect(confirm).to_have_count(0)
    assert 'slotUnverified' not in saved()
    p.locator('#lab-undo').click()
    expect(confirm).to_be_visible()
    assert saved() == unit
    print('PASS imported result slot remains uncertain across autosave, confirmation and undo')
    p.evaluate("""async()=>{
      const roster=await (await fetch('/api/catalog')).json();
      const team={coverage:'확인 가능',units:[{row:1,column:1,unitId:'DA_Sett19',stars:2,
        items:['DA_BlueBuff','DA_Bloodthirster','DA_EdgeOfNight'],recoveredItemIndices:[1]}]};
      await Lab.importReview({boards:{own:team,opponent:{coverage:'확인 가능',units:[]}},
        catalogRevision:roster.dataRevision});
    }""")
    expect(p.locator('#lab-import')).to_contain_text('교전 중 확인하지 못한 장비')
    expect(p.locator('#lab-import')).not_to_contain_text('최종 결과')
    expect(confirm).to_be_visible()
    assert saved() == unit
    print('PASS reconstructed icon remains unconfirmed without a final-result label')
    p.evaluate("""async()=>{
      const sample=await (await fetch('/demo.json')).json();
      const roster=await (await fetch('/api/catalog')).json();
      const own={coverage:'확인 가능',units:[{row:1,column:1,unitId:'DA_Sett19',stars:2,
        items:['DA_Bloodthirster'],recoveredItemIndices:[0]}]};
      const opponent={coverage:'확인 가능',units:[{row:1,column:2,unitId:'DA_Sett19',stars:2,
        items:['DA_BlueBuff']}]};
      await ExperimentView.review({boards:{own,opponent},state:sample.state,
        verdict:'패배',catalogRevision:roster.dataRevision});
    }""")
    equipment=p.locator('.xp-edit .xp-piece').first.locator('.xp-items')
    expect(equipment).to_contain_text('교전 중 확인하지 못한 장비')
    expect(equipment.get_by_role('button',name='피바라기 ×',exact=True)).to_have_count(0)
    equipment.get_by_role('button',name='장비 없음',exact=True).click()
    expect(equipment).to_contain_text('장비 없음')
    expect(equipment.locator('.xp-warning')).to_have_count(0)
    print('PASS cropped-only item stays unknown until the wearer is confirmed empty')


def check_delayed_open(p):
    # Keep the old shelf response pending until the newer import has rendered.
    # A previous study can already have eight pieces, so a count of eight
    # alone does not establish that a shelf restore has finished.
    L = p.locator
    L('#deck-shelf-open').click()
    button(p,'열기').evaluate("""button => {
      const fetchNow=window.fetch;
      const gate=new Promise(resolve=>{window.releaseDeckOpen=resolve;});
      window.fetch=async (url,options)=>{
        if(url!=='/api/decks'||JSON.parse(options.body).action!=='open')
          return fetchNow(url,options);
        window.fetch=fetchNow;
        const [response]=await Promise.all([fetchNow(url,options),gate]);
        return response;
      };
      window.deckOpenDone=button.onclick();
      if(window.fetch!==fetchNow)throw Error('Expected a shelf open request');
    }""")
    season = p.evaluate("""async () => {
      const roster=await (await fetch('/api/catalog')).json();
      const team={coverage:'일부 확인',units:[1,2].map(column=>({
        column,row:1,unitId:'DA_Sett19',stars:0,items:column===1?['DA_EdgeOfNight','DA_BlueBuff','DA_ThiefsGloves']:[],badgeStars:column===1?2:undefined
      }))};
      await Lab.importReview({boards:{own:team,opponent:team},catalogRevision:roster.dataRevision});
      return roster.set;
    }""")
    expect(L('#lab-boards .occupied')).to_have_count(4)
    expect(L('#lab-import')).to_contain_text('부분 모의전')
    p.evaluate('()=>{window.releaseDeckOpen();return window.deckOpenDone;}')
    expect(L('#deck-dialog')).to_be_hidden()
    expect(L('#lab-boards .occupied')).to_have_count(4,timeout=1500)
    expect(L('#deck-status')).to_contain_text('저장됨')
    current = p.evaluate("""async season => (await (await fetch('/api/decks',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({season,action:'resume'})
    })).json()).data.current""",season)
    assert current['partial'] and list(map(len,current['boards'])) == [2,2]


def check_autosave_recovery(browser, folder):
    """Drop one request and one acknowledgement against the real temporary deck store."""
    errors, writes, committed = [], [], []
    with session(browser, folder, errors) as p:
        p.locator('#lab-tab').click()
        status = p.locator('#deck-status')
        expect(status).to_contain_text('켜짐')
        cells = p.locator('#lab-boards .occupied')
        endpoint = p.url + 'api/decks'
        fault = 'request'

        def intercept(route):
            nonlocal fault
            payload = route.request.post_data_json
            if payload['action'] != 'autosave':
                return route.continue_()
            writes.append(payload)
            if not fault:
                return route.continue_()
            if fault == 'response':
                # Commit to disk but never deliver the version to the client.
                response = route.fetch(max_redirects=0)
                committed.append(response.json())
            fault = None
            route.abort('connectionreset')

        def resume():
            return p.evaluate("""async season => (await (await fetch('/api/decks',{
                method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({season,action:'resume'})
            })).json())""", writes[0]['season'])

        p.route(endpoint, intercept)
        p.locator('#battle-example').click()
        # No further edit or close event may be needed to recover a lost request.
        expect(status).to_contain_text('저장됨',timeout=10000)
        first = resume()
        assert not fault and len(writes)>=2 and first['version']==1
        assert first['data']==writes[0]['data']

        cells.first.click()
        fault = 'response'
        with p.expect_event('requestfailed',predicate=lambda req:req.url==endpoint):
            p.keyboard.press('3')
        assert committed==[{'version':2}], committed
        assert resume()['version']==2
        p.keyboard.press('1')
        cells.nth(1).click()
        p.keyboard.press('3')
        expect(status).to_contain_text('저장됨',timeout=10000)
        last = resume()
        assert last['version']>2 and last['data']==writes[-1]['data']
        own = last['data']['current']['boards'][0]
        assert [u['stars'] for u in sorted(own,key=lambda u:(u['row'],u['column']))[:2]]==[1,3]

    # A new origin and browser profile cannot reuse unsaved in-memory edits.
    with session(browser, folder, errors) as p:
        p.locator('#lab-tab').click()
        expect(p.locator('#deck-status')).to_contain_text('복원')
        cells = p.locator('#lab-boards .occupied')
        expect(cells).to_have_count(8)
        expect(cells.first).to_have_attribute('data-rank','1')
        expect(cells.nth(1)).to_have_attribute('data-rank','3')
        # Another window changes the previously restored draft. The local
        # edit must be savable under a new name without overwriting it.
        other = p.evaluate("""async ({version,data})=>{
          data.current.traits=!data.current.traits;
          const result=await fetch('/api/decks',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({action:'autosave',season:data.season,version,data})});
          return {version:(await result.json()).version,data};
        }""",last)
        cells.first.click()
        p.keyboard.press('2')
        expect(p.locator('#deck-warning')).to_be_visible()
        p.locator('#deck-recover').click()
        expect(p.locator('#deck-name')).to_be_focused()
        p.locator('#deck-name').fill('새 배치')
        p.locator('#deck-save').click()
        expect(p.locator('#deck-message')).to_contain_text('v1')
        assert resume()['data']==other['data'] and resume()['version']==other['version']
        expect(p.locator('.deck-entry')).to_have_count(1)
        assert not errors, errors
    print('PASS autosave request loss, acknowledgement loss, fresh restore and conflict-safe copy')


def check(browser, folder):
    errors = []
    with session(browser, folder, errors) as p:
        p.evaluate("()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{}}})")
        L = p.locator
        p.set_viewport_size({'width': 1366, 'height': 768})
        L('#lab-tab').click()
        expect(L('#deck-status')).to_contain_text('켜짐')
        L('#battle-example').click()
        L('#battle-run').click()
        L('.trial-review summary').first.click()
        expect(L('.motion-unit:visible')).to_have_count(8)
        L('.motion-play').click()
        expect(L('.motion-bar span')).not_to_contain_text('0초 / ')
        L('.motion-play').click()
        L('.trial-review summary').first.click()
        L('#reference-save').click()
        L('#lab-boards .occupied').first.click()
        p.keyboard.press('3')
        L('#item-query').fill('무한의 대검')
        for _ in range(2):
            L('#item-picker .item-tile').first.drag_to(L('#lab-boards .occupied').first)
        expect(L('#lab-boards .gear-icon')).to_have_count(2)
        L('#deck-shelf-open').click()
        L('#deck-name').fill('세트 조합')
        L('#deck-save').click()
        expect(L('#deck-message')).to_contain_text('v1')
        L('#deck-version').click()
        expect(L('#deck-message')).to_contain_text('v2')
        button(p, '복제').click()
        expect(L('.deck-entry')).to_have_count(2)
        button(p, '이력').last.click()
        expect(L('.deck-versions button')).to_have_count(2)
        L('#deck-share-tab').click()
        L('#deck-copy').click()
        code = L('#deck-code').input_value()
        assert code.startswith('HN1.'), L('#deck-message').inner_text()
        L('#deck-planner').click()
        planner = L('#deck-code').input_value()
        assert planner.endswith('TFTSet19')
        L('#deck-read').click()
        expect(L('#deck-apply')).to_be_enabled()
        L('#deck-code').fill('HN1.invalid')
        L('#deck-read').click()
        expect(L('#deck-apply')).to_be_disabled()
        L('#deck-close').click()
        expect(L('#deck-status')).to_contain_text('저장됨')
    with session(browser, folder, errors) as p:
        L = p.locator
        L('#lab-tab').click()
        expect(L('#deck-status')).to_contain_text('복원')
        expect(L('#lab-boards .occupied')).to_have_count(8)
        expect(L('#lab-boards .gear-icon')).to_have_count(2)
        expect(L('#lab-boards .occupied').first).to_have_attribute('data-rank','3')
        expect(L('#battle-reference')).to_be_visible()
        L('#battle-run').click()
        expect(L('#reference-save')).to_be_visible()
        L('#deck-shelf-open').click()
        L('#deck-new').click()
        expect(L('#lab-boards .occupied')).to_have_count(0)
        L('#deck-share-open').click()
        L('#deck-code').fill(code)
        L('#deck-read').click()
        L('#deck-apply').click()
        expect(L('#lab-boards .occupied')).to_have_count(8)
        expect(L('#lab-boards .gear-icon')).to_have_count(2)
        L('#deck-study-open').click()
        L('#deck-study select').first.select_option('coach')
        button(p,'비교 시작').click()
        expect(L('.study-coach')).to_have_count(2,timeout=45000)
        expect(L('.coach-trust')).to_contain_text('코칭 신뢰도')
        expect(L('.study-coach').first).to_contain_text('재검증')
        expect(L('.study-coach:not(.recommended) button')).to_have_count(0)
        for mode in ('saved','meta','unit','item','combo','move','augment'):
            L('#deck-study select').first.select_option(mode)
            button(p,'비교 시작').click()
            expect(L('.study-result').first).to_be_visible(timeout=45000)
            if mode in ('saved','meta'):
                expect(L('.study-pair')).to_have_count(0)
            else:
                expect(L('.study-pair').first).to_contain_text('승리 전환')
            print(mode,L('.study-result').count(),flush=True)
        button(p,'적용').first.click()
        expect(L('#battle-reference')).to_be_visible()
        L('#deck-shelf-open').click()
        button(p,'삭제').first.click()
        button(p,'전체 이력 삭제').click()
        expect(L('.deck-entry')).to_have_count(1)
        button(p,'열기').click()
        expect(L('#deck-dialog')).to_be_hidden()
        expect(L('#lab-boards .occupied')).to_have_count(8)
        check_delayed_open(p)
        L('#deck-study-open').click()
        button(p,'비교 시작').click()
        expect(L('.coach-trust')).to_contain_text('추천 보류',timeout=20000)
        expect(L('#deck-study')).to_contain_text('성급 표식 추정 2개')
        expect(L('#deck-study')).to_contain_text('임시 장비')
        expect(L('#deck-study')).to_contain_text('2성 가정')
        expect(L('.study-coach button')).to_have_count(0)
        check_opening_import(p)
        check_equipment_confirmation(p)
        assert not errors, errors
        print('PASS deck storage, history, sharing and comparisons')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        folder = Path(temp)
        with patch.multiple(app.catalog, DATA_DIR=folder, LOCAL=folder/'local', LEGACY=folder/'legacy'), \
                driver.chromium.launch(channel='msedge') as browser:
            check(browser,folder)
            recovery = folder/'autosave-recovery'
            with patch.object(app.catalog,'DATA_DIR',recovery):
                check_autosave_recovery(browser,recovery)
