"""Offline private dashboard tests. Use synthetic numbers and a disposable browser."""
import sys
import threading
import time
import urllib.request
from unittest.mock import patch
from playwright.sync_api import sync_playwright, expect
from insights_service import dashboard


def check():
    codes=['00AA0033BB11','8012FDE41277','B553FDE41277']
    now=int(time.time()*1000)
    def row(code,delay,samples,units):
        phases=[[1,5,3,3,2,4,2,2,1],[3,20,units,6,5,18,8,9,7],[1,8,7,4,4,9,6,6,4]]
        return {'code':code,'created':now-delay,'samples':samples,'tested':0,'agree':0,
                'metrics':['19.2',True,'0.74.0',[5,5,0,0,0,0,0,0,0],phases]}
    fixture=dict(accounts=codes,games=[row(codes[0],1000,10,15),row(codes[1],300000,6,8),
                 row(codes[0],3600000,9,9)],events=[dict(code=codes[1],kind=0,n=2,last=now-400000)])
    anon=dict(days=[],today=1,limit=500)
    errors=[]
    server,url=dashboard.local_server()
    with server,patch.object(dashboard,'summary',return_value=anon),patch.object(dashboard,'account_data',return_value=fixture) as report:
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            for req in [urllib.request.Request(url+'reports',data=b''),urllib.request.Request(url,headers={'Host':'external.example'})]:
                try:
                    urllib.request.urlopen(req,timeout=3)
                    raise AssertionError('unexpected access')
                except urllib.error.HTTPError as exc:
                    assert exc.code in (403,404)
            report.assert_not_called()
            with sync_playwright() as pw, pw.chromium.launch(channel='msedge') as browser:
                page=browser.new_page(viewport=dict(width=1360,height=880))
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_default_timeout(5000)
                loc=page.locator
                page.goto(url)
                expect(loc('button.account')).to_have_count(3)
                loc('button.account').first.click()
                expect(loc('tr.each')).to_have_count(2)
                expect(loc('tr.active')).to_contain_text('19개')
                expect(loc('tr.active')).to_contain_text('66.7%')
                if '--preview' in sys.argv:
                    page.screenshot(path='../qa70/dashboard74.png')
                loc('#scopeOps').select_option('1')
                expect(loc('tr.active')).to_contain_text('60.0%')
                loc('#searchOps').fill('8012fd')
                expect(loc('button.account')).to_have_count(1)
                loc('button.account').first.click()
                expect(loc('#accountsRows')).to_contain_text('캡처 실패 2건')
                loc('#searchOps').fill('')
                loc('#issuesOnly').click()
                expect(loc('button.account')).to_have_count(1)
                loc('#anonTab').click()
                expect(loc('#anonymous')).to_be_visible()
                report.return_value=dict(accounts=[],games=[],events=[])
                loc('#issuesOnly').evaluate('b=>b.click()')
                loc('#accountsTab').click()
                expect(loc('#opsEmpty')).to_contain_text('아직 참여한 계정')
                report.return_value={'error':403}
                loc('#refreshOps').click()
                expect(loc('#stampOps')).to_contain_text('연결 확인')
                assert not errors,errors
        finally:
            server.shutdown()
            thread.join(2)
    print('Dashboard checks passed')


if __name__=='__main__':
    check()
