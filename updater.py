import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from windows_instance import launch_helper


REPOSITORY = 'wakdgoTek/tft-round-review'
LATEST_URL = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'
RELEASE_URL = f'https://github.com/{REPOSITORY}/releases'
EXE_NAME = 'TFT-Round-Review.exe'
MAX_EXE_SIZE = 128 * 1024 * 1024
CHECK_INTERVAL_MS = 30 * 60 * 1000
STAGE_PREFIX = '.tft-review-update-'
STAGE_NAME = re.compile(re.escape(STAGE_PREFIX) + r'[\w-]{8}', re.ASCII)
VERSION = re.compile(r'(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})')
DIGEST = re.compile(r'[a-f0-9]{64}')
DOWNLOAD_HOSTS = {'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com'}


class UpdateError(RuntimeError):
    pass


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        target = urlsplit(new_url)
        if (target.scheme != 'https' or target.netloc not in DOWNLOAD_HOSTS
                or urlsplit(request.full_url).netloc == 'api.github.com'):
            raise UpdateError('GitHub 다운로드 주소를 확인할 수 없습니다.')
        return super().redirect_request(request, fp, code, message, headers, new_url)


def version_number(value):
    match = VERSION.fullmatch(value)
    if not match:
        raise UpdateError('앱 버전 형식을 확인할 수 없습니다.')
    return tuple(int(part) for part in match.groups())


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    digest: str


def release_candidate(metadata, installed_version):
    tag = metadata.get('tag_name', '')
    if metadata.get('draft') is not False or metadata.get('prerelease') is not False:
        return None
    if not isinstance(tag, str) or not tag.startswith('v'):
        return None
    version = tag[1:]
    if not VERSION.fullmatch(version) or version_number(version) <= version_number(installed_version):
        return None

    expected_url = f'{RELEASE_URL}/download/{tag}/{EXE_NAME}'
    asset = next((item for item in metadata.get('assets', []) if item.get('name') == EXE_NAME), {})
    size, digest = asset.get('size'), asset.get('digest')
    if (asset.get('state') != 'uploaded' or asset.get('browser_download_url') != expected_url
            or type(size) is not int or not 0 < size <= MAX_EXE_SIZE or not isinstance(digest, str)
            or not digest.startswith('sha256:') or not DIGEST.fullmatch(digest[7:])):
        raise UpdateError('최신 릴리스의 EXE 또는 SHA-256 정보가 아직 준비되지 않았습니다.')
    return Release(version, expected_url, size, digest[7:])


def open_github(url, accept):
    request = Request(url, headers={'Accept': accept, 'User-Agent': 'TFT-Round-Review-Updater'})
    return build_opener(ReleaseRedirect()).open(request, timeout=20)


def latest_release(installed_version):
    with open_github(LATEST_URL, 'application/vnd.github+json') as response:
        payload = response.read(1024 * 1024 + 1)
    if len(payload) > 1024 * 1024:
        raise UpdateError('GitHub 릴리스 응답이 너무 큽니다.')
    return release_candidate(json.loads(payload), installed_version)


def download_release(release, output, progress):
    sha256 = hashlib.sha256()
    count = 0
    with open_github(release.url, 'application/octet-stream') as response, output.open('xb') as destination:
        while block := response.read(128 * 1024):
            count += len(block)
            if count > release.size:
                raise UpdateError('업데이트 파일 크기가 일치하지 않습니다.')
            destination.write(block)
            sha256.update(block)
            progress(count * 100 // release.size)
    if count != release.size or sha256.hexdigest() != release.digest:
        raise UpdateError('업데이트 파일의 SHA-256 검증에 실패했습니다.')


def checksum(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        while block := stream.read(128 * 1024):
            digest.update(block)
    return digest.hexdigest()


def child_options():
    return {'env': {**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'},
            'creationflags': subprocess.CREATE_NO_WINDOW}


def stage_update(target, release, port, reopen_browser, progress, browser_mode=False, check_idle=lambda: None):
    stage = Path(tempfile.mkdtemp(prefix=STAGE_PREFIX, dir=target.parent))
    try:
        payload = stage / 'download.exe'
        download_release(release, payload, progress)
        check_idle()
        test = subprocess.run([str(payload), '--smoke-test', '--expected-version', release.version],
                              timeout=35, check=False, **child_options())
        if test.returncode != 0:
            raise UpdateError('새 EXE의 버전 또는 실행 검사에 실패했습니다.')
        helper = stage / 'apply.exe'
        shutil.copyfile(target, helper)
        manifest = {'target': target.name, 'port': port, 'version': release.version, 'reopen': reopen_browser, 'browser': browser_mode,
                    'current': checksum(helper), 'download': release.digest}
        (stage / 'update.json').write_text(json.dumps(manifest), encoding='utf-8')
        check_idle()
        launch_helper(stage, lambda: subprocess.Popen([str(helper), '--apply-update'], **child_options()), check_idle)
    except Exception:
        cleanup_stage(target, stage.name, attempts=1)
        raise


def load_manifest(stage):
    if not STAGE_NAME.fullmatch(stage.name) or stage.is_symlink():
        raise UpdateError('업데이트 파일 위치를 확인할 수 없습니다.')
    manifest = json.loads((stage / 'update.json').read_text(encoding='utf-8'))
    name = manifest['target']
    if (not isinstance(name, str) or not name.lower().endswith('.exe') or Path(name).name != name
            or ':' in name or type(manifest['port']) is not int or not 1 <= manifest['port'] <= 65535
            or type(manifest['reopen']) is not bool or type(manifest.get('browser', False)) is not bool
            or not DIGEST.fullmatch(manifest['current']) or not DIGEST.fullmatch(manifest['download'])):
        raise UpdateError('업데이트 설치 정보를 확인할 수 없습니다.')
    return manifest


def replace_when_closed(source, target, current_digest, timeout=30):
    deadline = time.monotonic() + timeout
    delay = 0.25
    while True:
        if checksum(target) != current_digest:
            raise UpdateError('실행 파일이 이미 변경되었습니다. 앱을 다시 열어 버전을 확인해 주세요.')
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise UpdateError('실행 파일을 교체할 수 없습니다. 같은 앱이 여러 개 열려 있다면 닫아 주세요.') from None
            # An EXE may still be held by the one-file bootloader. Avoid
            # hashing the entire executable four times per second for 30 s.
            time.sleep(min(delay, max(0, deadline - time.monotonic())))
            delay = min(2, delay * 2)


def apply_update(helper, current_version):
    stage = helper.parent
    manifest = load_manifest(stage)
    if helper.name != 'apply.exe' or version_number(manifest['version']) <= version_number(current_version):
        raise UpdateError('최신 버전으로 업데이트할 수 없습니다.')
    target = stage.parent / manifest['target']
    payload = stage / 'download.exe'
    backup = stage / 'previous.exe'
    restart = ['--port', str(manifest['port']), '--cleanup-update', stage.name]
    if manifest.get('browser'):
        restart.append('--browser')
    if not manifest['reopen']:
        restart.append('--no-browser')
    applied = False
    try:
        if checksum(helper) != manifest['current'] or checksum(payload) != manifest['download']:
            raise UpdateError('교체할 실행 파일을 다시 검증하지 못했습니다.')
        shutil.copyfile(helper, backup)
        replace_when_closed(payload, target, manifest['current'])
        applied = True
        subprocess.Popen([str(target), *restart], **child_options())
    except (OSError, UpdateError) as error:
        if applied:
            replace_when_closed(backup, target, manifest['download'])
        message = str(error) if isinstance(error, UpdateError) else '실행 파일을 교체하거나 다시 실행하지 못했습니다.'
        if checksum(target) == manifest['current']:
            subprocess.Popen([str(target), *restart, '--update-error', message], **child_options())
        else:
            raise UpdateError(message) from error


def cleanup_stage(target, name, attempts=90):
    if not STAGE_NAME.fullmatch(name):
        return
    stage = target.parent / name
    if not stage.is_dir() or stage.is_symlink() or getattr(stage, 'is_junction', lambda: False)():
        return
    for _ in range(attempts):
        try:
            for filename in ('apply.exe', 'previous.exe', 'download.exe', 'update.json'):
                (stage / filename).unlink(missing_ok=True)
            stage.rmdir()
            return
        except PermissionError:
            time.sleep(0.25)
        except OSError:
            return


class Updater:
    def __init__(self, target, version, port, message='', browser_mode=False, auto_install_on_start=False, store=False):
        self.target = target
        self.version = version
        self.port = port
        self.browser_mode = browser_mode
        self.lock = threading.Lock()
        self.release = None
        self.install_hold = None
        self.state = {'version': version, 'phase': ('error' if message else 'idle') if target else 'disabled',
                      'message': message, 'latest': None, 'progress': 0, 'automatic': False,
                      'autoInstallOnStart': auto_install_on_start, 'lastChecked': None}

        if store:
            self.state.update(phase='store', autoInstallOnStart=False,
                              message='앱 업데이트는 Microsoft Store에서 관리합니다.')

    def snapshot(self):
        with self.lock:
            return self.state.copy()

    def _check_idle(self):
        if self.install_hold:
            reason = self.install_hold()
            if reason:
                raise UpdateError(reason)

    def check(self, install_automatically=False):
        # Do not delay starting the recorder behind a network check mid-match.
        hold = self.install_hold() if install_automatically and self.install_hold else ''
        with self.lock:
            if self.state['phase'] in ('disabled', 'store', 'checking', 'downloading', 'restarting'):
                return False
            self.startup_hold = hold
            self.state.update(phase='checking', automatic=install_automatically and not hold,
                              message='GitHub에서 최신 버전을 확인하고 있습니다.')
        threading.Thread(target=self._check, daemon=True).start()
        return True

    def _check(self):
        try:
            release = latest_release(self.version)
        except (OSError, ValueError, AttributeError, TypeError, UpdateError) as error:
            message = str(error) if isinstance(error, UpdateError) else 'GitHub에 연결하지 못했습니다. 나중에 다시 확인해 주세요.'
            with self.lock:
                self.state.update(phase='available' if self.release else 'error', message=message, automatic=False,
                                  lastChecked=time.time())
            return
        auto = False
        with self.lock:
            self.release = release
            self.state['lastChecked'] = time.time()
            if release:
                auto = self.state['automatic']
                self.state.update(phase='available', latest=release.version,
                                  message=self.startup_hold or f'새 버전 v{release.version}을 설치할 수 있습니다.')
                if auto:
                    self._begin_install()
            else:
                self.state.update(phase='current', latest=None, automatic=False, message='최신 정식 버전을 사용 중입니다.')
        if auto:
            self._install(release, True)

    def _begin_install(self):
        self.state.update(phase='downloading', progress=0, message='업데이트 파일을 내려받고 있습니다.')

    def install(self, reopen_browser=True):
        with self.lock:
            if self.state['phase'] != 'available' or not self.release:
                return False
            release = self.release
            self._begin_install()
        threading.Thread(target=self._install, args=(release, reopen_browser), daemon=True).start()
        return True

    def _install(self, release, reopen_browser):
        def progress(percent):
            with self.lock:
                self.state['progress'] = percent

        try:
            self._check_idle()
            import experiments
            experiments.backup()
            stage_update(self.target, release, self.port, reopen_browser, progress, self.browser_mode, self._check_idle)
        except (OSError, UpdateError, subprocess.TimeoutExpired) as error:
            message = str(error) if isinstance(error, UpdateError) else '업데이트를 설치할 수 없습니다. EXE 폴더의 쓰기 권한과 인터넷 연결을 확인해 주세요.'
            with self.lock:
                self.state.update(phase='available', message=message, progress=0, automatic=False)
            return
        with self.lock:
            self.state.update(phase='restarting', message='검증을 마쳤습니다. 앱을 다시 열고 있습니다.')
