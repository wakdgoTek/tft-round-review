"""Prepare the latest verified HexNote MSIX for Partner Center, without storing credentials."""
import argparse
import hashlib
import os
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree
from zipfile import ZipFile

REPO = 'wakdgoTek/tft-round-review'
PRODUCT = '9NLNQMSBPKJ3'
WORKFLOW = '.github/workflows/windows-release.yml'
EXE = 'TFT-Round-Review.exe'
OUT = Path(__file__).resolve().parents[1] / 'build' / 'store-update'


def require(ok, error):
    if not ok:
        raise ValueError(error)


def version(text, count):
    parts = text.split('.')
    require(len(parts) == count and all(re.fullmatch('0|[1-9][0-9]{0,4}', p) for p in parts),
            'Expected a numeric release version')
    result = tuple(map(int, parts))
    require(max(result) <= 65535, 'Version exceeds MSIX component limit')
    return result


def plan(tag, published, pending):
    require(tag.startswith('v'), 'Not a release tag')
    major, minor, patch = version(tag[1:], 3)
    require(major < 65535, 'MSIX major version overflow')
    target = (major + 1, minor, patch, 0)
    state = 'hold' if pending else 'current' if version(published, 4) >= target else 'ready'
    return state, '.'.join(map(str, target))


def gh(*args):
    return subprocess.check_output(['gh', *args], encoding='utf8', timeout=60).strip()


def api(path):
    return json.loads(gh('api', f'repos/{REPO}/{path}'))


def file_digest(stream):
    return 'sha256:' + hashlib.file_digest(stream, 'sha256').hexdigest()


def verify(package, target, identity, digest):
    with ZipFile(package) as z:
        names = z.namelist()
        require(len(names) == len(set(names)) and sum(f.file_size for f in z.infolist()) < 512*1024**2,
                'Unexpected package entries')
        require(z.testzip() is None and 'AppxSignature.p7x' not in names, 'Not an unsigned Store candidate')
        root = ElementTree.fromstring(z.read('AppxManifest.xml'))
        item = root.find('{*}Identity')
        require(item is not None and all(item.get(k) == v for k, v in {
            'Version': target, 'Name': identity['STORE_IDENTITY'], 'Publisher': identity['STORE_PUBLISHER'],
            'ProcessorArchitecture': 'x64'}.items()), 'Store identity or version mismatch')
        require(item.get('Name') != 'HexNote.PackageTest'
                and root.findtext('{*}Properties/{*}DisplayName') == identity['STORE_APP_NAME']
                and root.findtext('{*}Properties/{*}PublisherDisplayName') == identity['STORE_PUBLISHER_NAME'],
                'Preview package or display name mismatch')
        apps = root.findall('{*}Applications/{*}Application')
        require(len(apps) == 1 and apps[0].get('Executable') == EXE, 'Unexpected entry point')
        with z.open(EXE) as binary:
            require(file_digest(binary) == digest, 'Store EXE differs from GitHub release')


def stage(archive, artifact, target, identity, digest, destination):
    with archive.open('rb') as f:
        require(file_digest(f) == artifact['digest'], 'Workflow artifact digest mismatch')
    name = f'HexNote-{target}-x64.msix'
    candidate = archive.parent / name
    with ZipFile(archive) as z:
        require(z.namelist() == [name] and z.getinfo(name).file_size < 512*1024**2,
                'Expected exactly one versioned x64 package')
        with z.open(name) as src, candidate.open('xb') as dst:
            shutil.copyfileobj(src, dst)
    verify(candidate, target, identity, digest)
    destination.mkdir(exist_ok=True, parents=True)
    return candidate.replace(destination / name)


def eligible(run, sha, tag):
    return (run['path'] == WORKFLOW and run['event'] == 'push' and run['conclusion'] == 'success'
            and run['head_sha'] == sha and run['head_branch'] in (tag, 'feature/round-experiment-p0', 'main')
            and run['head_repository']['full_name'].lower() == REPO.lower())


def prepare(release, target):
    tag = release['tag_name']
    sha = api('commits/' + tag)['sha']
    require(re.fullmatch('[0-9a-f]{40}', sha), 'Invalid commit')
    assets = [a for a in release['assets'] if a['name'] == EXE]
    require(len(assets) == 1 and re.fullmatch('sha256:[a-f0-9]{64}', assets[0].get('digest') or ''),
            'Missing release EXE digest')
    runs = api('actions/runs?event=push&status=success&head_sha=' + sha)['workflow_runs']
    identity = {k: os.environ[k] if os.environ.get('GITHUB_ACTIONS') == 'true' else gh('variable', 'get', k, '-R', REPO) for k in (
        'STORE_IDENTITY', 'STORE_PUBLISHER', 'STORE_PUBLISHER_NAME', 'STORE_APP_NAME')}
    require(all(identity.values()), 'Missing Partner Center identity')
    OUT.mkdir(parents=True, exist_ok=True)
    failures = []
    for run in runs:
        if not eligible(run, sha, tag):
            continue
        items = api(f"actions/runs/{int(run['id'])}/artifacts")['artifacts']
        for item in items:
            if item['name'] != 'HexNote-Unsigned-MSIX' or item['expired']:
                continue
            with tempfile.TemporaryDirectory(dir=OUT) as tmp:
                archive = Path(tmp) / 'artifact.zip'
                with archive.open('wb') as f:
                    subprocess.run(['gh', 'api', f"repos/{REPO}/actions/artifacts/{int(item['id'])}/zip"],
                                   stdout=f, check=True, timeout=240)
                try:
                    package = stage(archive, item, target, identity, assets[0]['digest'], OUT)
                except ValueError as err:
                    failures.append(str(err))
                    continue
                require(api('releases/latest')['id'] == release['id'] and api('commits/' + tag)['sha'] == sha,
                        'Release changed during verification. Recheck the latest version.')
                return {'package': str(package), 'commit': sha, 'run': run['id']}
    raise ValueError('No verified workflow artifact. Do not upload. ' + ' '.join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--published', required=True, help='Actual published MSIX version, or 0.0.0.0 for offline verification')
    parser.add_argument('--pending', action='store_true', help='A submission or draft is already pending')
    args = parser.parse_args()
    release = api('releases/latest')
    require(not release['draft'] and not release['prerelease'], 'Expected a stable public release')
    tag = release['tag_name']
    state, target = plan(tag, args.published, args.pending)
    result = dict(product=PRODUCT, tag=tag, target=target, state=state)
    if state == 'ready':
        result.update(prepare(release, target))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
