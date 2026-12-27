import argparse
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

import app
from tft_stats import TftStats


VIEWPORT = {'width': 1370, 'height': 980}


def save_preview(page, path):
    page.evaluate("""async () => {
        window.scrollTo(0, 0);
        await document.fonts.ready;
        const visible = [...document.images].filter(image => image.getClientRects().length);
        await Promise.race([
            Promise.allSettled(visible.map(image => image.decode())),
            new Promise(resolve => setTimeout(resolve, 2500)),
        ]);
    }""")
    page.screenshot(path=path, animations='disabled', timeout=15_000)


def check_lab_comparison(page):
    # Run against the public example only, after its unmodified preview has been saved.
    loc = page.locator
    loc('#battle-run').click()
    viewer = loc('.cast-view')
    viewer.locator('summary').click()
    viewer.locator('.cast-hex.casting').wait_for()
    if viewer.locator('.cast-hex').count() != 56:
        raise RuntimeError('The first trial must show a complete 8 by 7 board')
    seek = viewer.locator('input[type="range"]')
    if seek.is_enabled():
        viewer.locator('button').last.click()
        if seek.input_value() != '1':
            raise RuntimeError('Failed to navigate to the next cast')
    viewer.locator('select').select_option(index=1)
    if seek.input_value() != '0' or viewer.locator('.cast-hex.casting').count() != 1:
        raise RuntimeError('Filtering should focus the first cast of the selected actor')
    viewer.locator('summary').click()
    loc('#reference-save').click()
    # Keep the test useful when the demo roster changes between sets.
    hype = loc('#lab-boards .board').first.locator('input[data-choice="hype"]')
    has_hype = hype.count() > 0
    if has_hype:
        loc('.sim-card').first.locator('.sim-progress.hype summary').wait_for()
        loc('#lab-boards .board').first.locator('.lab-settings summary').click()
        hype.fill('150')
        hype.press('Tab')
    loc('#rank-picker button').first.click()
    loc('#battle-run').click()
    loc('.sim-changes .sim-change').first.wait_for()
    if has_hype:
        loc('.sim-metrics').get_by_text('획득 열광', exact=True).wait_for()
    loc('#battle-traits').uncheck()
    loc('#battle-run').click()
    loc('.sim-warning').wait_for()
    if loc('.sim-progress').count():
        raise RuntimeError('Disabling traits did not clear simulated progress')
    loc('#reference-restore').click()
    if has_hype and hype.input_value() != '0':
        raise RuntimeError('Comparison did not restore pre-combat hype')
    if not loc('#battle-traits').is_checked():
        raise RuntimeError('Comparison did not restore the trait setting')
    loc('#battle-run').click()
    loc('.sim-compare').get_by_text('기준과 같은 배치', exact=False).wait_for()
    loc('#reference-clear').click()


def capture(output):
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as directory, app.ThreadingHTTPServer(('127.0.0.1', 0), app.ReviewHandler) as server:
        data_dir = Path(directory)
        app.catalog.DATA_DIR = data_dir
        app.catalog.LOCAL = app.catalog.LEGACY = data_dir / 'catalog.local.json'
        catalog = app.catalog.load()
        server.tft_stats = TftStats(data_dir)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright, playwright.chromium.launch(channel='msedge') as browser:
                page = browser.new_page(viewport=VIEWPORT, locale='ko-KR', reduced_motion='reduce')
                page.set_default_timeout(12_000)
                page.route('**/api/catalog/refresh', lambda route: route.fulfill(json=catalog))
                page.goto(f'http://127.0.0.1:{server.server_port}/', wait_until='domcontentloaded')
                page.locator('#check-version').click()
                page.locator('#demo').click()
                page.locator('#report .arena-grid[data-ready] .local-face').first.wait_for()
                save_preview(page, output / 'hexnote-review.png')

                page.locator('#check-version').click()
                page.locator('#experiment-example').click()
                page.get_by_role('button', name='대안 3개 비교').click()
                page.locator('.xp-result').wait_for()
                save_preview(page, output / 'hexnote-experiment.png')
                page.locator('#lab-tab').click()
                page.locator('#battle-example').click()
                page.locator('#lab-boards .occupied').first.click()
                gear = page.locator('#item-picker .item-tile[draggable="true"]')
                if gear.count() >= 3:
                    for index in range(3):
                        gear.nth(index).drag_to(page.locator('#lab-boards .occupied').first)
                    page.locator('#rank-picker button').nth(2).click()
                    page.mouse.move(0, 0)
                save_preview(page, output / 'hexnote-lab.png')

                check_lab_comparison(page)
                page.locator('#hub-tab').click()
                page.locator('#hub-decks .tier-title').first.wait_for()
                save_preview(page, output / 'hexnote-stats.png')
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Capture the public examples for the current HexNote build.')
    parser.add_argument('output', type=Path)
    capture(parser.parse_args().output)
