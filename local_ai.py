"""On-device inference for HexNote. Only loopback HTTP is permitted."""
import base64
import io
import json
import os
import subprocess
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from PIL import Image, ImageOps

import catalog


MODEL = 'qwen3-vl:4b-instruct'
HOME = catalog.DATA_DIR / 'local-ai'
PRIVATE = 'http://127.0.0.1:11566'
STANDARD = 'http://127.0.0.1:11434'
LOCK = threading.Lock()
_server = None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args):
        raise RuntimeError('로컬 모델 서버의 주소가 변경되었습니다. Ollama 설정을 확인하세요.')


def _request(host, route, body=None, timeout=2):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    request = Request(host + '/api/' + route, data=data, headers={'Content-Type': 'application/json'})
    with opener.open(request, timeout=timeout) as response:
        return json.load(response)


def _host():
    global _server
    exe = HOME / 'ollama.exe'
    if not exe.is_file():
        return STANDARD
    try:
        _request(PRIVATE, 'version')
        return PRIVATE
    except OSError:
        pass
    if _server is None or _server.poll() is not None:
        env = dict(os.environ, OLLAMA_HOST='127.0.0.1:11566', OLLAMA_NO_CLOUD='1',
                   OLLAMA_MODELS=str(HOME / 'models'), OLLAMA_NUM_PARALLEL='1')
        _server = subprocess.Popen([str(exe), 'serve'], env=env, cwd=HOME,
                                   creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            _request(PRIVATE, 'version')
            return PRIVATE
        except OSError:
            time.sleep(.25)
    raise RuntimeError('로컬 모델 서버가 시작되지 않았습니다. Ollama 설치를 확인하세요.')


def stop():
    if _server is not None and _server.poll() is None:
        _server.terminate()


def decode(data):
    raw = base64.b64decode(data.split(',', 1)[1], validate=True)
    with Image.open(io.BytesIO(raw)) as source:
        if source.width * source.height > 32_000_000:
            raise ValueError('이미지 해상도가 너무 큽니다. 3200만 화소 이하로 올려 주세요.')
        image = ImageOps.exif_transpose(source).convert('RGB')
    if min(image.size) < 160:
        raise ValueError('캡처가 너무 작습니다. 전체 게임 화면을 올려 주세요.')
    return image


def _image(image):
    image.thumbnail((1024, 576), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, 'JPEG', quality=90)
    return base64.b64encode(buffer.getvalue()).decode('ascii')


def validate(value, schema):
    kind = schema['type']
    if kind == 'object':
        return isinstance(value, dict) and value.keys() == schema['properties'].keys() and all(
            validate(value[name], field) for name, field in schema['properties'].items())
    if kind == 'array':
        return isinstance(value, list) and all(validate(item, schema['items']) for item in value)
    if kind == 'string':
        return isinstance(value, str) and ('enum' not in schema or value in schema['enum'])
    return type(value) is {'integer': int, 'boolean': bool}.get(kind)


def generate(prompt, schema, images=()):
    with LOCK:
        try:
            host = _host()
            tags = _request(host, 'tags')
            if not any(entry.get('name') == MODEL for entry in tags.get('models', [])):
                raise RuntimeError('로컬 모델이 없습니다. Ollama에서 ollama pull qwen3-vl:4b-instruct를 실행해 주세요.')
            body = {
                'model': MODEL, 'stream': False, 'think': False, 'format': schema, 'keep_alive': '15s',
                'options': {'temperature': .3, 'repeat_penalty': 1.1, 'seed': 23, 'num_ctx': 4096 if images else 8192,
                            'num_predict': 128 if images else 1536},
                'messages': [{'role': 'user', 'content': prompt, 'images': [_image(img) for img in images]}],
            }
            response = _request(host, 'chat', body, timeout=300)
            result = json.loads(response['message']['content'])
            if not validate(result, schema):
                raise ValueError('invalid response')
            return result
        except HTTPError as error:
            raise RuntimeError(f'로컬 모델 실행 실패 (HTTP {error.code}). 모델과 사용 가능한 메모리를 확인하세요.') from error
        except (URLError, OSError) as error:
            raise RuntimeError('로컬 AI에 연결할 수 없습니다. Ollama 실행 상태와 qwen3-vl:4b-instruct 설치를 확인하세요.') from error
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise RuntimeError('로컬 AI 결과가 불완전합니다. 장면 수를 줄여 다시 분석해 주세요.') from error
