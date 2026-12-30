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
        assert not errors, errors
        print('PASS patch scope and reversible scenario')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        folder = Path(temp)
        with patch.multiple(app.catalog, DATA_DIR=folder, LOCAL=folder/'local', LEGACY=folder/'legacy'), \
                driver.chromium.launch(channel='msedge') as browser:
            check(browser, folder)
            check_patch(browser, folder)
