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
        assert not errors, errors
        print('PASS deck storage, history, sharing and comparisons')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as driver:
        folder = Path(temp)
        with patch.multiple(app.catalog, DATA_DIR=folder, LOCAL=folder/'local', LEGACY=folder/'legacy'), \
                driver.chromium.launch(channel='msedge') as browser:
            check(browser,folder)
