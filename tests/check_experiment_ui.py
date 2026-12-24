"""Offline Edge integration test for the local server and experiment worker."""
from contextlib import contextmanager
from pathlib import Path
import tempfile
import threading
from time import perf_counter
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

import app
from tft_stats import TftStats


@contextmanager
def session(browser, folder, errors):
    with app.ThreadingHTTPServer(('127.0.0.1', 0), app.ReviewHandler) as server:
        server.tft_stats = TftStats(folder)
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


def check(browser, folder):
    errors = []
    with session(browser, folder, errors) as p:
        loc = p.locator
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
        loc('#demo').click()
        expect(loc('#report .hex-cell')).to_have_count(56)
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


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        folder = Path(temp)
        with patch.multiple(app.catalog, DATA_DIR=folder, LOCAL=folder/'local', LEGACY=folder/'legacy'), \
                driver.chromium.launch(channel='msedge') as browser:
            check(browser, folder)
            print('Offline browser checks passed')
