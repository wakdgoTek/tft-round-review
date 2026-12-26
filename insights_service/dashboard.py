"""Local dashboard launcher for a single Windows account. Never ship with the app."""
import base64
import hashlib
import hmac
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
import ctypes as c
from datetime import datetime
import http.client
import json
import os
from pathlib import Path
import secrets
import sys

ROOT = Path(os.environ['LOCALAPPDATA']) / 'HexNoteAdmin'
KEY = ROOT / 'access.dpapi'
HOST = 'hexnote-insights.hexnote.workers.dev'


class Blob(c.Structure):
    _fields_ = [('length', c.c_uint32), ('pointer', c.c_void_p)]


def dpapi(data, protect):
    raw = c.create_string_buffer(data)
    source = Blob(len(data), c.addressof(raw))
    result = Blob()
    fn = c.windll.crypt32.CryptProtectData if protect else c.windll.crypt32.CryptUnprotectData
    if not fn(c.byref(source), None, None, None, None, 1, c.byref(result)):
        raise OSError('Windows credential storage unavailable')
    try:
        return c.string_at(result.pointer, result.length)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(result.pointer))


def summary():
    token = dpapi(KEY.read_bytes(), False).decode('ascii')
    conn = http.client.HTTPSConnection(HOST, timeout=12)
    try:
        conn.request('GET', '/v1/beta/summary', headers={'Authorization': 'Bearer ' + token,
                                                        'User-Agent': 'HexNoteAdmin/1.0'})
        resp = conn.getresponse()
        if resp.status != 200:
            return {'error': resp.status}
        value = json.loads(resp.read(131072))
        assert isinstance(value['days'], list) and len(value['days']) <= 14
        return value
    finally:
        conn.close()


def render(data):
    template = Path(__file__).with_name('dashboard.html').read_text(encoding='utf-8-sig')
    payload = dict(data, checked=datetime.now().strftime('%Y.%m.%d %H:%M:%S'))
    return template.replace('REPLACE_DATA', base64.b64encode(json.dumps(payload).encode()).decode())


def accounts_token():
    secret=dpapi(KEY.read_bytes(),False)
    return hmac.new(secret,b'hexnote-account-dashboard-v1',hashlib.sha256).hexdigest()


def account_data():
    conn=http.client.HTTPSConnection('hexnote-vault.hexnote.workers.dev',timeout=12)
    try:
        conn.request('GET','/accounts',headers={'Authorization':'Bearer '+accounts_token(),
                                                 'User-Agent':'HexNoteAdmin/1.0'})
        resp=conn.getresponse()
        if resp.status!=200:
            return {'error':resp.status}
        value=json.loads(resp.read(1024*1024))
        if not all(isinstance(value[k],list) for k in ('accounts','games','events')):
            raise ValueError('Bad dashboard response')
        return value
    finally:
        conn.close()


def read(fetch):
    try:
        return fetch()
    except Exception:
        return {'error':'network'}


def local_server():
    # The browser receives counters, never a Cloudflare credential. Do not write HTML to disk.
    route='/'+secrets.token_urlsafe(32)+'/'
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def send(self,body,kind):
            self.send_response(200)
            self.send_header('Content-Type',kind+'; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if (self.headers.get('Host')!=self.server.authority or self.path!=route or
                    self.headers.get('Sec-Fetch-Site','none') not in ('same-origin','none')):
                return self.send_error(404)
            self.server.last=time.monotonic()
            self.send(render(read(summary)).encode(),'text/html')

        def do_POST(self):
            if (self.headers.get('Host')!=self.server.authority or self.path!=route+'reports' or
                    self.headers.get('Origin')!='http://'+self.server.authority or
                    self.headers.get('X-HexNote-Admin')!='read' or self.headers.get('Content-Length','0')!='0'):
                return self.send_error(403)
            self.server.last=time.monotonic()
            self.send(json.dumps(read(account_data)).encode(),'application/json')

    server=HTTPServer(('127.0.0.1',0),Handler)
    server.authority='127.0.0.1:'+str(server.server_port)
    server.last=time.monotonic()
    server.timeout=4
    return server,'http://'+server.authority+route


def main():
    ROOT.mkdir(exist_ok=True)
    if sys.argv[1:]==['--accounts-verifier'] and not sys.stdout.isatty():
        sys.stdout.write(hashlib.sha256(accounts_token().encode()).hexdigest())
        return
    if sys.argv[1:] == ['--init']:
        if sys.stdout.isatty():
            raise SystemExit('Pipe to Wrangler only')
        token = secrets.token_hex(32)
        with KEY.open('xb') as f:
            f.write(dpapi(token.encode(), True))
        assert dpapi(KEY.read_bytes(), False) == token.encode()
        sys.stdout.write(token)
        return
    if '--check' in sys.argv:
        data,accounts=read(summary),read(account_data)
        print('anonymous',data.get('error',200),'accounts',accounts.get('error',200),
              'enrolled',len(accounts.get('accounts',[])),'games',len(accounts.get('games',[])))
        if 'error' in data or 'error' in accounts:
            raise SystemExit(1)
        return
    server,url=local_server()
    with server:
        os.startfile(url)
        while time.monotonic()-server.last<1200:
            server.handle_request()


if __name__ == '__main__':
    main()
