"""Local dashboard launcher for a single Windows account. Never ship with the app."""
import base64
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


def main():
    ROOT.mkdir(exist_ok=True)
    if sys.argv[1:] == ['--init']:
        if sys.stdout.isatty():
            raise SystemExit('Pipe to Wrangler only')
        token = secrets.token_hex(32)
        with KEY.open('xb') as f:
            f.write(dpapi(token.encode(), True))
        assert dpapi(KEY.read_bytes(), False) == token.encode()
        sys.stdout.write(token)
        return
    try:
        data = summary()
    except Exception:
        data = {'error': 'network'}
    out = ROOT / 'beta.html'
    out.write_text(render(data), encoding='utf-8')
    if '--check' in sys.argv:
        print('status', data.get('error', 200), 'days', len(data.get('days', [])))
        if 'error' in data:
            raise SystemExit(1)
    else:
        os.startfile(out)


if __name__ == '__main__':
    main()
