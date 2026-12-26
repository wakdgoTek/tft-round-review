"""Short-lived, isolated Google Identity Services window in the system browser."""
import json
import re
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 8747
ORIGIN = f'http://localhost:{PORT}'
PAGE = """<!doctype html><html lang="ko"><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>헥스노트 · Google 로그인</title>
<style>body{margin:0;background:#10121d;color:#f5f4ff;display:grid;place-items:center;min-height:100vh;font:15px/1.7 'Malgun Gothic',sans-serif}
main{text-align:center;background:#1c2031;padding:36px;border:1px solid #383952;border-radius:20px}
b{color:#b9a5ff;letter-spacing:2px}h1{font-size:23px}p{color:#c3ccde}#signin{display:flex;justify-content:center}</style>
<main><b>HEXNOTE</b><h1>내 복기 보관함 연결</h1>
<p id="msg">로그인할 Google 계정을 선택하세요.</p><div id="signin"></div>
<p>직접 앱에서 요청한 경우에만 진행하세요.<br>3분 안에 로그인 후 헥스노트로 돌아가세요.</p></main>
<script src="https://accounts.google.com/gsi/client"></script>
<script nonce="__SCRIPT__">
const el=document.getElementById('signin'),msg=document.getElementById('msg');
if(window.google){
google.accounts.id.initialize({client_id:"__CLIENT__",nonce:"__NONCE__",auto_select:false,
callback:async({credential})=>{
  el.replaceChildren();msg.textContent='계정을 확인하고 있어요…';
  try{
    const res=await fetch('/__STATE__',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({credential})});
    if(!res.ok)throw Error();
    msg.textContent='로그인 완료 · 이 창을 닫아도 됩니다.';
  }catch{msg.textContent='로그인이 완료되지 않았어요. 앱에서 다시 시도하세요.'}
}});
google.accounts.id.renderButton(el,{theme:'filled_black',size:'large',shape:'pill',locale:'ko',text:'continue_with'});
}else{msg.textContent='Google에 연결하지 못했어요. 네트워크를 확인하세요.'}
</script></html>"""


def authenticate(challenge, complete, stop):
    client, nonce = challenge['client'], challenge['nonce']
    if not re.fullmatch(r'\d+-[a-z0-9]+\.apps\.googleusercontent\.com', client) or not re.fullmatch('[a-f0-9]{64}',nonce):
        raise ValueError('로그인 설정을 확인할 수 없어요.')
    state = secrets.token_hex(24)
    script = secrets.token_hex(16)
    route = '/' + state
    html = PAGE.replace('__SCRIPT__',script).replace('__CLIENT__',client).replace('__NONCE__',nonce).replace('__STATE__',state).encode()

    class Callback(BaseHTTPRequestHandler):
        done = False

        def log_message(self, *args):
            pass

        def setup(self):
            self.request.settimeout(3)
            super().setup()

        def reply(self, status, payload=b''):
            self.send_response(status)
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Referrer-Policy','strict-origin-when-cross-origin')
            self.send_header('Cross-Origin-Opener-Policy','same-origin-allow-popups')
            self.send_header('Content-Security-Policy',"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
                f"script-src 'nonce-{script}' https://accounts.google.com/gsi/client; "
                "style-src 'unsafe-inline' https://accounts.google.com; connect-src 'self' https://accounts.google.com; "
                "frame-src https://accounts.google.com; img-src https://*.googleusercontent.com data:")
            self.send_header('Content-Length',str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def correct(self):
            return self.path==route and self.headers.get_all('Host')==[f'localhost:{PORT}']

        def do_GET(self):
            if not self.correct():
                return self.reply(404)
            self.reply(200,html)

        def do_POST(self):
            if (not self.correct() or self.headers.get_all('Origin')!=[ORIGIN]
                    or self.headers.get_content_type()!='application/json' or self.headers.get('Transfer-Encoding')):
                return self.reply(403)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=7800:
                    return self.reply(413)
                token=json.loads(self.rfile.read(length))['credential']
                if not isinstance(token,str) or not re.fullmatch(r'[\w.-]{50,7500}',token):
                    return self.reply(400)
                complete({'credential':token,'nonce':nonce})
            except (ValueError,KeyError,OSError,TypeError):
                Callback.done=True
                return self.reply(401)
            Callback.done=True
            self.reply(200)

    with HTTPServer(('127.0.0.1',PORT),Callback) as server:
        server.timeout=.5
        if not webbrowser.open(ORIGIN+route):
            raise OSError('browser')
        deadline=time.monotonic()+175
        while not Callback.done and not stop.is_set() and time.monotonic()<deadline:
            server.handle_request()
