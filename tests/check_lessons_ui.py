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
        page.keyboard.press('Escape')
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


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        folder = Path(temp)
        with patch.multiple(app.catalog, DATA_DIR=folder, LOCAL=folder/'local', LEGACY=folder/'legacy'), \
                driver.chromium.launch(channel='msedge') as browser:
            check(browser, folder)
