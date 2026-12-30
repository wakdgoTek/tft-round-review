"""One-time continuation of the pre-upload stop in Store sync run 52622139958."""
import os
from pathlib import Path
import re
import sys

from . import cloud
from .prepare import PRODUCT, REPO, api, plan, prepare, require

SUBMISSION = '1152921505702884691'
TAG = 'v0.80.6'
SHA = '71277e1a121f2d66543e20f27c8c18e903d25210'


def resume(store, release):
    require(release['id'] == 499747831 and release['tag_name'] == TAG
            and not release['draft'] and not release['prerelease'], 'Release changed')
    app = store()
    require(app['id'] == PRODUCT and app['packageIdentityName'] == os.environ['STORE_IDENTITY']
            and cloud.submission_id(app['pendingApplicationSubmission']) == SUBMISSION,
            'Expected original Store sync submission')
    live = store('/submissions/' + cloud.submission_id(app['lastPublishedApplicationSubmission']))
    require(live['status'] == 'Published' and cloud.previous_package(live)['version'] == '1.0.0.0',
            'Published package changed')
    state, target = plan(TAG, '1.0.0.0', False)
    require(state == 'ready' and target == '1.80.6.0', 'Unexpected Store version')
    path = '/submissions/' + SUBMISSION
    require(store(path+'/status')['status'] == 'PendingCommit', 'Draft is not pending commit')
    filename = 'HexNote-1.80.6.0-x64.msix'
    cloud.validate_staged(store(path), live, SUBMISSION, filename)
    build = prepare(release, target)
    package = Path(build['package'])
    require(build['commit'] == SHA and package.name == filename, 'Original release build required')
    print('Recovery verified for', target, flush=True)
    return cloud.finish(store, release, live, SUBMISSION, package, target)


if __name__ == '__main__':
    try:
        require(os.environ.get('GITHUB_EVENT_NAME') == 'push' and os.environ.get('STORE_MODE') == 'resume'
                and os.environ.get('GITHUB_REPOSITORY') == REPO and os.environ.get('GITHUB_REF') == 'refs/heads/main'
                and os.environ.get('GITHUB_RUN_ATTEMPT') == '1', 'Unexpected runner')
        print(resume(cloud.partner(cloud.access_token()), api('releases/latest')))
    except Exception as exc:
        message = str(exc) if type(exc) in (ValueError, RuntimeError) and re.fullmatch(r'[a-zA-Z0-9 .,()-]+', str(exc)) else type(exc).__name__
        print('Store sync stopped:', message, file=sys.stderr)
        sys.exit(1)
