"""Offline check for the lesson dialog, including the practice board transfer."""
from tests.check_experiment_ui import Path, tempfile, sync_playwright, patch, app, session, expect


def check(browser, folder):
    errors = []
    with session(browser, folder, errors) as page:
        page.clock.set_fixed_time("2026-12-27T06:00:00Z")
        page.route('**/api/lessons', lambda route: route.fulfill(json={}))
        loc = page.locator
        page.set_viewport_size({'width': 1280, 'height': 720})
        loc('#check-version').click()
        loc('#lesson-open').click()
        expect(loc('.principles article')).to_have_count(12)
        loc('.lesson-library summary').click()
        assert loc('.lesson-library a').evaluate_all(
            'links=>new Set(links.map(a=>new URL(a.href).searchParams.get("v"))).size') == 16
        for width in (1280, 390):
            page.set_viewport_size({'width': width, 'height': 720})
            assert loc('.lesson-content').evaluate('(node) => node.scrollWidth <= node.clientWidth+1')
        page.set_viewport_size({'width': 1280, 'height': 720})
        page.keyboard.press('Escape')
        page.evaluate("""()=>{
          const target=document.createElement('div');
          target.id='coaching-sample';
          document.body.append(target);
          Lessons.review(target,{state:{stage:'3-1',gold:41,level:5},streak:'2연승',
            boards:{own:{units:[]}}});
        }""")
        tip=loc('#coaching-sample .lesson-choice')
        expect(tip).to_contain_text('37G')
        expect(tip.locator('a').first).not_to_be_visible()
        tip.locator('summary').click()
        expect(tip.locator('a').first).to_have_attribute(
            'href','https://www.youtube.com/watch?v=yujOV68xs3I&t=92s')
        loc('#coaching-sample').evaluate('(node)=>node.remove()')
        expect(loc('#app-update')).not_to_be_visible()
        loc('#check-version').click()
        loc('#demo').click()
        loc('.review-more > summary').click()
        loc('.review-options').get_by_role('button', name='골드 운용', exact=True).click()
        loc('.lesson-review').first.click()
        expect(loc('.lesson-fields input').first).to_have_value('36')
        loc('.lesson-fields input').nth(2).fill('12')
        expect(loc('#lesson-guide .lesson-focus')).to_contain_text('2번')
        page.keyboard.press('Escape')
        loc('#hub-tab').click()
        loc('#lesson-decks').click()
        expect(loc('.lesson-cards article')).to_have_count(6)
        expect(loc('.lesson-cards .lineup-token')).to_have_count(18)
        expect(loc('.lesson-cards .local-face')).to_have_count(18)
        loc('.lesson-filters').get_by_text('구인수').click()
        expect(loc('.lesson-cards article:visible')).to_have_count(3)
        loc('.lesson-filters input').fill('그브')
        expect(loc('.lesson-cards article:visible')).to_have_count(1)
        expect(loc('.lesson-cards article:visible')).to_contain_text('베인')
        loc('.lesson-filters').get_by_text('전체').click()
        loc('.lesson-cards summary').first.click()
        for width in (1280, 900, 390):
            page.set_viewport_size({'width': width, 'height': 720})
            assert loc('.lesson-content').evaluate('(node) => node.scrollWidth <= node.clientWidth+1')
        page.set_viewport_size({'width': 1280, 'height': 720})
        loc('.lesson-cards footer button').first.click()
        expect(loc('#lab-import')).to_contain_text('키아나')
        expect(loc('#lab-boards .occupied')).to_have_count(3)
        loc('#lab-undo').click()
        expect(loc('#lab-boards .occupied')).to_have_count(0)
        assert not errors, errors
        print('PASS lesson dialog, round calculator and deck import with undo')


def check_patch(browser, folder):
    errors = []
    with session(browser, folder, errors) as page:
        catalog = app.catalog.load()
        names = ('애쉬', '룰루', '애니')
        units = [dict(id=next(u['id'] for u in catalog['units'] if u['name'] == n), name=n, items=[])
                 for n in names]
        feed = dict(schema=1, checked='2026-12-27', patch='19.2b', revision=catalog['notes']['revision'],
                    videos=[], decks=[dict(title='애쉬 예시', strategy='리롤',level=6, op='A', tier='A',
                                          avg=4.2, top=55, games=2000, units=units)])
        page.clock.set_fixed_time("2026-12-27T06:00:00Z")
        page.route('**/api/lessons', lambda r: r.fulfill(json=feed))
        page.evaluate("""units=>{
          const node=document.createElement('section');
          node.id='patch-sample';
          document.body.append(node);
          const own={units:units.map(u=>({unitId:u.id,stars:1,items:[]}))};
          Lessons.review(node,{state:{stage:'3-2',level:6,gold:56,health:'75 · 전투 전'},
            boards:{own}},{patch:'19.2'});
        }""", units)
        case = page.locator('#patch-sample')
        expect(case).to_contain_text('세부 패치별 덱 추천은 보류')
        expect(case).not_to_contain_text('애쉬 예시')
        case.get_by_role('button',name='19.2B 기준으로 비교').click()
        expect(case).to_contain_text('가정 비교 중')
        expect(case.locator('.lesson-choice')).to_contain_text('최대 2회')
        case.get_by_role('button',name='원래 기록으로 보기').click()
        expect(case).not_to_contain_text('애쉬 예시')
        for carry,reason in [({'stars':3},'주력 기물 완성'),({'stars':0},'성급 미확인'),
                             ({'estimate':True},'착용자 미확인')]:
            case.evaluate("""(node,[units,carry])=>{
              const own={units:units.map(u=>({unitId:u.id,stars:1,items:[]}))};
              Object.assign(own.units[0],carry);
              Lessons.review(node,{state:{stage:'3-2',level:6,gold:56,health:'75 · 전투 전'},
                boards:{own}},{patch:'19.2b'});
            }""",[units,carry])
            expect(case).to_contain_text(reason)
            expect(case).not_to_contain_text('유료 리롤 최대')
            expect(case).not_to_contain_text('이자 1G를 포기')
            case.get_by_role('button',name='내 수치로 다시 계산').click()
            expect(page.locator('#lesson-guide').get_by_label('보유 골드')).to_have_value('56')
            page.keyboard.press('Escape')
        assert not errors, errors
        print('PASS patch scope and reversible scenario')


def check_flow(browser, folder):
    errors, reads = [], []
    with session(browser, folder, errors) as page:
        sample = page.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='flow1', started='2026-12-23T00:00:00Z', status='complete',
                    rounds=2, archived=True, patch='19.2')
        groups = []
        for i in (2, 3):
            stage = '3-' + str(i)
            state = dict(stage=stage, gold=50, health=94, healthSource='combat', level=3+i)
            view = dict(number=1, view='내 실제 교전', visibleStage=stage, basis='교전 화면')
            review = dict(sample, state=state, verdict='승리', perspectives=[view],
                          streak=str(i)+'연승', endStreak=str(i+1)+'연승',
                          factors=[dict(sample['factors'][0], captureNumber=1)])
            groups.append(dict(stage=stage,index=i,review=review,frames=['opening'],reviewFrames=['opening']))
        page.route('**/api/lessons',lambda r:r.fulfill(json={}))
        page.route('**/api/recordings',lambda r:r.fulfill(json=dict(
            available=True, matches=[meta], enabled=True, autoAnalyze=True, provider='local')))
        page.route('**/api/recordings/flow1',lambda r:r.fulfill(json=dict(meta,groups=groups)))
        def unexpected(route):
            reads.append(route.request.url)
            route.abort()
        page.route('**/api/recordings/flow1/**',unexpected)
        page.evaluate("()=>RecordingView.open('flow1')")
        page.locator('#recording-rounds [data-index="2"]').click()
        page.get_by_role('button',name='경기 요약',exact=True).click()
        card = page.locator('.flow-highlight')
        expect(card).to_contain_text('이자를 지키며 레벨 상승')
        expect(card).to_contain_text('추정 체력')
        for width in (1370,900,390):
            page.set_viewport_size(dict(width=width,height=800))
            assert card.evaluate('node=>node.scrollWidth<=node.clientWidth+1')
        page.set_viewport_size(dict(width=1370,height=800))
        card.get_by_role('button').click()
        expect(page.locator('#recording-rounds [aria-pressed=true]')).to_have_attribute('data-index','3')
        tip=page.locator('.lesson-coaching .lesson-choice')
        expect(tip).to_be_visible()
        expect(tip).to_contain_text('50G → 50G')
        expect(tip).to_contain_text('5 → 6')
        expect(tip).not_to_contain_text('피해량')
        page.get_by_role('button',name='배치',exact=True).click()
        expect(tip).not_to_be_visible()
        assert not errors and not reads,(errors,reads)
        print('PASS archived flow card to direct round coaching without new captures')


def check_disputed_streak(browser, folder):
    errors, reads = [], []
    with session(browser, folder, errors) as page:
        sample = page.evaluate("async()=>await (await fetch('/demo.json')).json()")
        meta = dict(id='streak2', started='2026-12-23T00:00:00Z', status='complete',
                    rounds=2, archived=True, patch='19.2')
        groups = []
        for i in (1, 2):
            stage = '3-' + str(i)
            slots = ['first', 'opening', 'last']
            views = [dict(number=n, view='내 실제 교전', visibleStage=stage, basis='교전') for n in (1, 2)]
            report = dict(sample, state=dict(stage=stage, gold=42, level=5, health='62 · 전투 전'),
                          perspectives=views, analysisProvider='local', verdict='승리',
                          factors=[dict(sample['factors'][0], captureNumber=2 if i == 1 else 1)],
                          streak='4연패' if i == 2 else '', endStreak='1연승')
            if i == 2:
                report.update(streakReadings=dict(first=-4, opening=-4, last=1),
                              economy=dict(sample['economy'], best='판단 보류',
                                           reason='이번 승리로 4연패가 끊겼을 가능성이 있어요.'))
            groups.append(dict(stage=stage, index=i, review=report, frames=slots, reviewFrames=slots[1:]))
        page.route('**/api/lessons', lambda r: r.fulfill(json={}))
        page.route('**/api/recordings', lambda r: r.fulfill(json=dict(
            available=True, matches=[meta], enabled=True, autoAnalyze=True, provider='local')))
        page.route('**/api/recordings/streak2', lambda r: r.fulfill(json=dict(meta, groups=groups)))
        page.route('**/api/recordings/streak2/*/*.jpg*', lambda r: (reads.append(1), r.abort()))
        page.evaluate("()=>RecordingView.open('streak2')")
        page.locator('#recording-rounds [data-index="2"]').click()
        expect(page.locator('.review-top .badge')).to_contain_text('승리')
        expect(page.locator('.review-top .metrics')).to_contain_text('판정 보류')
        expect(page.locator('.review-top .metrics')).to_contain_text('42')
        expect(page.locator('.economy-grid').locator('..')).not_to_contain_text('4연패')
        page.get_by_role('button', name='덱·운영 코칭', exact=True).click()
        expect(page.locator('.lesson-coaching .streak-hold')).to_be_visible()
        expect(page.locator('.lesson-coaching')).not_to_contain_text('4연패')
        page.get_by_role('button', name='경기 요약', exact=True).click()
        expect(page.locator('.map-jump[data-index="2"]')).to_contain_text('승리')
        expect(page.locator('body')).not_to_contain_text('4연패 후 승리')
        assert not errors and not reads, (errors, reads)
        print('PASS archived disputed streak omitted from coaching and summary without losing results')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        folder = Path(temp)
        with patch.multiple(app.catalog, DATA_DIR=folder, LOCAL=folder/'local', LEGACY=folder/'legacy'), \
                driver.chromium.launch(channel='msedge') as browser:
            check(browser, folder)
            check_patch(browser, folder)
            check_flow(browser, folder)
            check_disputed_streak(browser, folder)
