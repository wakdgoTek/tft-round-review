"""Offline recovery controls in the real WebView page with a mock vault."""
from tests.check_experiment_ui import Path, tempfile, sync_playwright, patch, app, session, expect


def check(browser, folder):
    errors, actions = [], []
    with session(browser, folder, errors) as page:
        vault = dict(connected=True, available=False, pendingUploads=1, pendingBoards=True, retryAfter=15)
        state = dict(available=True, matches=[], active=False, enabled=True, autoAnalyze=True,
                     provider='builtin', volatile=True, archiveNotice='저장할 때까지 앱을 열어 주세요.', vault=vault)

        def submit(route):
            op = route.request.post_data_json
            actions.append(op)
            if op['action'] in ('retry', 'discard'):
                vault.update(pendingUploads=0, available=True)
                state['archiveNotice'] = ''
            route.fulfill(json={})

        page.route('**/api/recordings', lambda r: r.fulfill(json=state))
        page.route('**/api/account', submit)
        page.reload()
        loc = page.locator
        expect(loc('#pending-upload')).to_be_visible()
        expect(loc('#pending-upload')).to_contain_text('배치와 복기')
        expect(loc('#pending-retry')).to_contain_text('15초')
        expect(loc('#archive-alert')).to_be_hidden()
        expect(loc('#upload-discard')).to_be_hidden()
        for width in (1280, 390):
            page.set_viewport_size({'width': width, 'height': 720})
            assert loc('#pending-upload').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
        page.set_viewport_size({'width': 1280, 'height': 720})
        page.once('dialog', lambda dialog: dialog.dismiss())
        loc('#vault-out').evaluate('(e)=>e.click()')
        assert not actions
        loc('#upload-retry').click()
        expect(loc('#pending-upload')).to_be_hidden()
        assert actions == [dict(action='retry')]
        vault.update(pendingUploads=1, retrying=True, available=False)
        page.reload()
        expect(loc('#upload-retry')).to_be_disabled()
        vault.update(connected=False, retrying=False, uploadBlocked=True)
        page.reload()
        expect(loc('#upload-retry')).to_be_hidden()
        expect(loc('#pending-retry')).to_contain_text('Google')
        expect(loc('#vault-open')).to_be_visible()
        page.once('dialog', lambda dialog: dialog.dismiss())
        loc('#upload-discard').click()
        expect(loc('#pending-upload')).to_be_visible()
        assert len(actions) == 1
        page.once('dialog', lambda dialog: dialog.accept())
        loc('#upload-discard').click()
        expect(loc('#pending-upload')).to_be_hidden()
        assert actions[-1] == dict(action='discard', confirm='DISCARD')
        vault.update(connected=True, uploadBlocked=False)
        meta = dict(id='partial', started='2026-01-02T00:00:00Z', status='complete', archived=True,
                    rounds=2, analyzed=0, partialReview=True, analysisError='부분 기록 · 분석된 라운드 없음')
        state['matches'] = [meta]
        groups = [dict(index=i, stage=None, frames=[], elapsedSeconds=(i-1)*80) for i in (1,2)]
        page.route('**/api/recordings/partial', lambda r: r.fulfill(json=dict(meta, groups=groups)))
        page.reload()
        page.evaluate("()=>RecordingView.open('partial')")
        expect(loc('#recording-match option:checked')).to_contain_text('부분 기록')
        expect(loc('.analysis-notice').first).to_contain_text('확인 가능한 구간')
        loc('#recording-rounds button').last.click()
        expect(loc('.analysis-notice').first).to_contain_text('1분 20초')
        expect(loc('#recorder-analyze-match')).to_be_hidden()
        meta.update(archived=False, previousReview=True, partialReview=False, analysisError='', analyzed=1)
        groups[0].update(stage='3-1',review=dict(verdict='승리',summary='테스트'))
        page.reload()
        page.evaluate("()=>RecordingView.open('partial')")
        expect(loc('#recording-match option:checked')).to_contain_text('이전 배치 보관')
        expect(loc('#match-storage p')).to_contain_text('재분석 전 복기와 배치')
        expect(loc('#match-storage p')).not_to_contain_text('서버 저장 완료')
        meta.update(previousReview=False, savedReview=True, hasBoards=True)
        page.reload()
        page.evaluate("()=>RecordingView.open('partial')")
        expect(loc('#match-storage p')).to_contain_text('서버 저장 완료')
        expect(loc('#match-storage p')).not_to_contain_text('재분석 전')
        vault.update(available=False,checkPending=True)
        state['archiveNotice']='일시적인 연결 끊김'
        page.evaluate("()=>RecordingView.open('partial')")
        expect(loc('#capture-state')).to_have_text('기록 연결 대기')
        expect(loc('#vault-state')).to_have_text('연결 재확인 대기')
        expect(loc('#archive-alert')).to_contain_text('자동으로 다시')
        vault.update(available=True,checkPending=False)
        state['archiveNotice']=''
        page.evaluate("()=>RecordingView.open('partial')")
        expect(loc('#capture-state')).to_have_text('자동 기록 켜짐')
        expect(loc('#vault-state')).to_contain_text('연결됨')
        assert not errors, errors
    print('PASS pending review, safe logout, retry, auth expiry, explicit discard and preserved boards')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        folder = Path(temp)
        with patch.multiple(app.catalog, DATA_DIR=folder, LOCAL=folder/'local', LEGACY=folder/'legacy'), \
                driver.chromium.launch(channel='msedge') as browser:
            check(browser, folder)
