"""GitHub-hosted MSIX sync. No permanent Microsoft credential or interactive login."""
from copy import deepcopy
from datetime import datetime, timezone
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID
from zipfile import ZipFile

from .prepare import PRODUCT, REPO, api, plan, prepare, require

RESOURCE = 'https://manage.devcenter.microsoft.com'
ROOT = RESOURCE + '/v1.0/my/applications/' + PRODUCT
AUDIENCE = 'api://AzureADTokenExchange'
BUSY = {'CommitStarted', 'PreProcessing', 'Certification', 'Publishing', 'PendingPublication', 'Release'}


def request(url, method='GET', data=None, headers=None, *, stage='Blob upload'):
    # No redirects. Never include tokens, SAS URLs, API responses or raw errors in job logs.
    parts = urlsplit(url)
    require(parts.scheme == 'https' and not parts.username and parts.port in (None, 443), 'Invalid URL')
    conn = HTTPSConnection(parts.hostname, timeout=180)
    try:
        conn.request(method, parts.path + ('?' + parts.query if parts.query else ''), data, headers or {})
        response = conn.getresponse()
        if not 200 <= response.status < 300:
            detail = ''
            try:
                error = json.loads(response.read(16384))
                code = error.get('code') or error.get('error')
                if isinstance(code, dict):
                    code = code.get('code')
                if code in ('Forbidden', 'Unauthorized', 'AccessDenied', 'InvalidOperation',
                            'InvalidRequest', 'NotFound', 'InvalidApplication', 'invalid_client'):
                    detail = ' ' + code
                if stage == 'Entra':
                    match = re.search(r'AADSTS[0-9]{4,10}', str(error.get('error_description')))
                    if match:
                        detail += ' ' + match.group()
            except (ValueError, AttributeError):
                pass
            raise RuntimeError(f'{stage} HTTP {response.status} during {method}{detail}')
        if hasattr(data, 'read'):
            return None
        return json.loads(response.read() or b'{}')
    finally:
        conn.close()


def access_token():
    require(os.environ['GITHUB_REPOSITORY'] == REPO and os.environ['GITHUB_REF'] == 'refs/heads/main',
            'Unexpected runner identity')
    tenant = UUID(os.environ['STORE_TENANT_ID'])
    client = UUID(os.environ['STORE_CLIENT_ID'])
    endpoint = os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']
    host = urlsplit(endpoint).hostname or ''
    require(host.endswith('.actions.githubusercontent.com'), 'Unexpected OIDC provider')
    url = endpoint + ('&' if '?' in endpoint else '?') + urlencode({'audience': AUDIENCE})
    jwt = request(url, headers={'Authorization': 'Bearer ' + os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']},
                  stage='GitHub OIDC')['value']
    body = urlencode(dict(grant_type='client_credentials', client_id=str(client), scope=RESOURCE + '/.default',
                          client_assertion_type='urn:ietf:params:oauth:client-assertion-type:jwt-bearer',
                          client_assertion=jwt))
    return request(f'https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token', 'POST', body,
                   {'Content-Type':'application/x-www-form-urlencoded'}, stage='Entra')['access_token']


def partner(token):
    def call(path='', method='GET', data=None):
        headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
        stage = 'Store product' if not path else 'Store status' if path.endswith('/status') else 'Store submission'
        try:
            return request(ROOT + path, method, json.dumps(data).encode() if data is not None else None,
                           headers, stage=stage)
        except RuntimeError as exc:
            if not path and method == 'GET' and str(exc).startswith(('Store product HTTP 403','Store product HTTP 404')):
                listing = request(ROOT.rsplit('/', 1)[0], headers=headers, stage='Store list')
                print('Store list accessible, product included', any(row.get('id') == PRODUCT
                      for row in listing.get('value', [])), flush=True)
            raise
    return call


def submission_id(row):
    identifier = str(row['id'])
    require(re.fullmatch('[0-9]+', identifier), 'Invalid submission ID')
    return identifier


def previous_package(row):
    items = row['applicationPackages']
    require(len(items) == 1 and items[0]['architecture'].lower() == 'x64'
            and items[0]['fileStatus'] == 'Uploaded', 'Expected a single uploaded x64 package')
    return items[0]


def free_pricing(row):
    pricing = row.get('pricing') or {}
    if not isinstance(pricing, dict):
        return False
    markets = pricing.get('marketSpecificPricings', {})
    return (pricing.get('priceId') == 'Free' and isinstance(markets, dict)
            and all(price in ('Base', 'Free', 'NotAvailable') for price in markets.values()))


def validate_settings(row, published):
    # Microsoft may recalculate account eligibility for paid tiers on PUT.
    # Only this boolean may differ, never price, sales, trial or market settings.
    def terms(item):
        require(free_pricing(item), 'Check Store free pricing before submission')
        pricing = dict(item['pricing'])
        flag = pricing.pop('isAdvancedPricingModel', False)
        require(type(flag) is bool, 'Invalid Store price tier metadata')
        return pricing
    require(terms(row) == terms(published), 'Store pricing settings changed')
    require(row.get('targetPublishMode') == published.get('targetPublishMode') == 'Immediate',
            'Manual or scheduled publishing requires review')
    # With immediate publishing there is no scheduled date. IDs and processing
    # fields change between submissions. Keep all other metadata, including
    # listings, device families, visibility and any new fields, unchanged.
    excluded = {'id', 'status', 'statusDetails', 'fileUploadUrl', 'pricing', 'applicationPackages',
                'targetPublishDate', 'friendlyName'}
    differences = {k for k in row.keys() | published.keys() if k not in excluded
                   and row.get(k) != published.get(k)}
    if differences:
        allowed = {'applicationCategory','visibility','listings','hardwarePreferences',
                   'gamingOptions','trailers','packageDeliveryOptions','notesForCertification',
                   'enterpriseLicensing','allowTargetFutureDeviceFamilies'}
        print('Metadata differences', sorted(allowed & differences), 'other count', len(differences-allowed))
        raise ValueError('Inherited Store settings changed')


def validate_staged(row, published, identifier, filename):
    require(submission_id(row) == identifier and row.get('status') == 'PendingCommit',
            'Store draft identity or status changed')
    validate_settings(row, published)
    old = previous_package(published)
    files = row.get('applicationPackages') or []
    deleted = [p for p in files if p.get('fileStatus') == 'PendingDelete']
    pending = [p for p in files if p.get('fileStatus') == 'PendingUpload']
    require(len(files)==2 and len(deleted)==len(pending)==1, 'Unexpected draft package set')
    require(deleted[0].get('version') == old['version'] and
            deleted[0].get('architecture','').lower() == 'x64' and
            deleted[0].get('fileName') == old.get('fileName'), 'Unexpected package removal')
    require(pending[0].get('fileName') == filename, 'Unexpected pending package')


def inspect_pending(row):
    # Diagnostic only. Never log the returned submission, URLs or untrusted fields.
    pricing = row.get('pricing') or {}
    def category(value):
        if value is None:
            return 'absent'
        if value in ('Base', 'Free', 'NotAvailable'):
            return value
        return 'tier' if re.fullmatch(r'Tier[0-9]+', str(value)) else 'other'
    overrides = pricing.get('marketSpecificPricings') or {}
    print('Pricing category', category(pricing.get('priceId')), 'market categories',
          sorted({category(v) for v in overrides.values()}), 'free verified', free_pricing(row),
          'immediate publication', row.get('targetPublishMode') == 'Immediate')
    try:
        package = previous_package(row)
        number = package['version']
        if re.fullmatch(r'[0-9]{1,5}([.][0-9]{1,5}){3}', number):
            print('Pending x64 package', number)
            return
    except (KeyError, ValueError, TypeError, AttributeError):
        pass
    print('Pending package metadata not ready or not single x64')


def upload_available(row):
    # A SAS query is a secret. Report only whether it is still usable.
    try:
        parts = urlsplit(row.get('fileUploadUrl') or '')
        query = parse_qs(parts.query)
        expiry = datetime.fromisoformat(query['se'][0].replace('Z', '+00:00'))
        return bool(parts.scheme == 'https' and re.fullmatch('[a-z0-9]+[.]blob[.]core[.]windows[.]net', parts.netloc)
                    and query.get('sig') and expiry > datetime.now(timezone.utc))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        return False


def inspect_draft(row, published, target):
    """Only emit fixed labels, booleans and counts. Never dump API objects."""
    inspect_pending(row)
    old = previous_package(published)
    files = row.get('applicationPackages') or []
    pending = [p for p in files if p.get('fileStatus') == 'PendingUpload']
    deleted = [p for p in files if p.get('fileStatus') == 'PendingDelete']
    expected = f'HexNote-{target}-x64.msix'
    print('Draft checks', 'pending', row.get('status') == 'PendingCommit',
          'upload available', upload_available(row), 'files', len(files),
          'uploads', len(pending), 'deletes', len(deleted),
          'filename matches', len(pending)==1 and pending[0].get('fileName') == expected,
          'published match', len(deleted)==1 and deleted[0].get('version') == old.get('version'))
    fields = ('pricing','targetPublishMode','applicationCategory','visibility','allowTargetFutureDeviceFamilies',
              'listings','hardwarePreferences','notesForCertification','isNotesForCertificationManual',
              'gamingOptions','trailers','enterpriseLicensing','applicationPackages')
    print('Draft differences', [k for k in fields if row.get(k) != published.get(k)])
    a, b = row.get('pricing') or {}, published.get('pricing') or {}
    print('Pricing differences', [k for k in ('priceId','marketSpecificPricings','trialPeriod',
          'sales','isAdvancedPricingModel','isAdvancedPricingModelEnabled','price','availability')
          if a.get(k) != b.get(k)], 'same markets',
          (a.get('marketSpecificPricings') or {}) == (b.get('marketSpecificPricings') or {}))


def replacement(draft, published, package_name):
    require(draft['status'] == 'PendingCommit', 'Unexpected draft status')
    copy = deepcopy(draft)
    old = previous_package(copy)
    require(old['version'] == previous_package(published)['version'], 'Published version changed')
    validate_settings(draft, published)
    old['fileStatus'] = 'PendingDelete'
    copy['applicationPackages'].append(dict(fileName=package_name, fileStatus='PendingUpload',
        minimumDirectXVersion=old.get('minimumDirectXVersion') or 'None',
        minimumSystemRam=old.get('minimumSystemRam') or 'None'))
    return copy


def package_zip(package, directory):
    path = Path(directory) / 'payload.zip'
    with ZipFile(path, 'w') as archive:
        archive.write(package, package.name)
    return path


def rehearse(row, release):
    """Simulate the next draft locally, without using the live submission's upload URL."""
    current = previous_package(row)['version']
    state, target = plan(release['tag_name'], current, False)
    if state != 'ready':
        return
    require(free_pricing(row), 'Check Store free pricing before submission')
    package = Path(prepare(release, target)['package'])
    payload = replacement(dict(row, status='PendingCommit'), row, package.name)
    old, new = payload['applicationPackages']
    require(old['fileStatus'] == 'PendingDelete' and new['fileStatus'] == 'PendingUpload'
            and payload['pricing'] == row['pricing'], 'Unexpected simulated replacement')
    with tempfile.TemporaryDirectory() as directory:
        with ZipFile(package_zip(package, directory)) as archive:
            require(archive.namelist() == [new['fileName']] and archive.testzip() is None,
                    'Invalid simulated upload')
    print('Read-only replacement and ZIP verified', current, 'to', target, 'no upload or commit')


def upload(url, package):
    parts = urlsplit(url)
    require(parts.scheme == 'https' and re.fullmatch('[a-z0-9]+[.]blob[.]core[.]windows[.]net', parts.netloc)
            and parts.query, 'Unexpected upload destination')
    with tempfile.TemporaryDirectory() as directory:
        path = package_zip(package, directory)
        with path.open('rb') as stream:
            request(url, 'PUT', stream, {'x-ms-blob-type':'BlockBlob', 'x-ms-version':'2021-12-02',
                                         'Content-Type':'application/zip','Content-Length':str(path.stat().st_size)})


def finish(store, release, published, identifier, package, target):
    path = '/submissions/' + identifier
    def recheck():
        app = store()
        require(app.get('id') == PRODUCT and app.get('packageIdentityName') == os.environ['STORE_IDENTITY']
                and submission_id(app['pendingApplicationSubmission']) == identifier
                and submission_id(app['lastPublishedApplicationSubmission']) == submission_id(published),
                'Store product or submission changed')
        current = api('releases/latest')
        def assets(item):
            return sorted((a['id'], a['name'], a.get('digest')) for a in item['assets'])
        require(current['id'] == release['id'] and current['tag_name'] == release['tag_name']
                and assets(current) == assets(release), 'Release changed before Store commit')
        staged = store(path)
        validate_staged(staged, published, identifier, package.name)
        return staged
    staged = recheck()
    require(upload_available(staged), 'Store upload link unavailable or expired')
    upload(staged['fileUploadUrl'], package)
    recheck()
    store(path + '/commit', 'POST')
    status = store(path + '/status')['status']
    require(status in BUSY | {'Published'}, 'Check the submission status before retrying')
    return 'Store submission ' + identifier + ' for ' + target + ': ' + status


def sync(store, release, publish):
    tag = release['tag_name']
    app = store()
    require(app['id'] == PRODUCT and app['packageIdentityName'] == os.environ['STORE_IDENTITY'],
            'Partner Center ID mismatch')
    if os.environ.get('STORE_MODE'):
        print('Partner Center product verified', PRODUCT, flush=True)
    pending = app.get('pendingApplicationSubmission')
    if pending:
        path = '/submissions/' + submission_id(pending)
        status = store(path + '/status')['status']
        if status == 'PendingCommit' and not publish and app.get('lastPublishedApplicationSubmission'):
            published = store('/submissions/' + submission_id(app['lastPublishedApplicationSubmission']))
            row = store(path)
            require(submission_id(row) == submission_id(pending), 'Draft identifier mismatch')
            _, target = plan(tag, previous_package(published)['version'], False)
            inspect_draft(row, published, target)
            validate_staged(row, published, submission_id(pending), f'HexNote-{target}-x64.msix')
            print('Verified draft for', target)
            rehearse(published, release)
            return 'Read-only draft inspection complete. No upload or commit.'
        require(status in BUSY, 'Existing draft, rejection or failed submission. Inspect Partner Center.')
        if not publish:
            row = store(path)
            inspect_pending(row)
            # A submitted update may still reference both packages while the
            # Store processes the ZIP. Only rehearse the first submission.
            if not app.get('lastPublishedApplicationSubmission'):
                rehearse(row, release)
        return 'Waiting for current submission: ' + status
    live = app.get('lastPublishedApplicationSubmission')
    if not live:
        return 'Waiting for the first Store publication'
    published = store('/submissions/' + submission_id(live))
    require(published['status'] == 'Published', 'Unexpected publication status')
    current = previous_package(published)['version']
    state, target = plan(tag, current, False)
    if state == 'current':
        return 'Store is current: ' + current
    require(free_pricing(published), 'Check Store free pricing before submission')
    require(published['targetPublishMode'] == 'Immediate', 'Review Store publishing settings')
    package = Path(prepare(release, target)['package'])
    if not publish:
        return 'Read-only check passed for ' + target
    latest = store()
    require(not latest.get('pendingApplicationSubmission') and latest.get('lastPublishedApplicationSubmission') == live
            and api('releases/latest')['id'] == release['id'], 'State changed before submission')
    draft = store('/submissions', 'POST')
    identifier = submission_id(draft)
    if os.environ.get('STORE_MODE') == 'publish':
        print('Created Store submission ' + identifier + ' for ' + target, flush=True)
    path = '/submissions/' + identifier
    payload = replacement(draft, published, package.name)
    store(path, 'PUT', payload)
    # Inspect the persisted draft instead of assuming PUT echoes every field.
    return finish(store, release, published, identifier, package, target)


def main():
    mode = os.environ.get('STORE_MODE', '')
    release = api('releases/latest')
    require(not release['draft'] and not release['prerelease'], 'Expected a stable release')
    if mode == 'verify':
        _, target = plan(release['tag_name'], '0.0.0.0', False)
        result = prepare(release, target)
        print('MSIX verified against public EXE:', target, 'run', result['run'])
        return
    require(mode in ('check','publish'), 'Invalid operation')
    if mode == 'publish':
        require(os.environ.get('GITHUB_EVENT_NAME') in ('schedule', 'workflow_run'), 'Manual submit is disabled')
    print('Store operation', mode, 'for', release['tag_name'], flush=True)
    print(sync(partner(access_token()), release, mode == 'publish'))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Do not echo potentially sensitive URLs or service payloads on errors.
        msg = str(exc) if type(exc) in (ValueError, RuntimeError) and re.fullmatch(r'[a-zA-Z0-9 .,()-]+', str(exc)) else type(exc).__name__
        print('Store sync stopped:', msg, file=sys.stderr)
        sys.exit(1)
