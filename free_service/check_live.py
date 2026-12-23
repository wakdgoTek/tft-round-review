import argparse
import os
import tempfile
import time
from pathlib import Path

from public_data import DEFAULT_PUBLIC_API_URL, PublicTftStats
from tft_stats import PUBLIC_QUEUES, RiotError, parse_riot_id, platform_region


MAX_SNAPSHOT_AGE = 3 * 60 * 60


def check_live(client, platform, riot_id):
    platform_region(platform)
    status = client.public_request('status')
    if status.get('history') is not True or platform not in status.get('tierPlatforms', []):
        raise RuntimeError('The configured server has not enabled both shared features.')

    parse_riot_id(riot_id)
    matches = client.history(riot_id, platform, '', 10)['matches']
    if not matches or any(game['queue'] not in PUBLIC_QUEUES or not game.get('reviewRef') for game in matches):
        raise RuntimeError('The test account must return completed public TFT matches.')

    snapshot = client.sample_tiers(platform, '')
    published = snapshot.get('updated')
    if type(published) not in (int, float) or not 0 <= time.time() - published <= MAX_SNAPSHOT_AGE:
        raise RuntimeError('A recent shared tier snapshot is required.')
    if snapshot.get('sampling') is not True or not any(
        patch.get('matches', 0) > 0 and patch.get('decks')
        for patch in snapshot['patches'].values()
    ):
        raise RuntimeError('The shared tier snapshot must include sampled ranked decks.')

    print(f'Keyless history returned {len(matches)} completed games. Fresh ranked tiers are available for {platform}.')


def main():
    parser = argparse.ArgumentParser(description='Verify the live shared TFT service.')
    parser.add_argument('--url', default=DEFAULT_PUBLIC_API_URL, help='Check a server before making it the app default.')
    args = parser.parse_args()
    if not args.url:
        print('This build uses local TFT data access.')
        return

    riot_id = os.environ.get('TFT_RELEASE_TEST_RIOT_ID', '')
    platform = os.environ.get('TFT_RELEASE_TEST_PLATFORM', 'KR')
    try:
        with tempfile.TemporaryDirectory() as directory:
            check_live(PublicTftStats(Path(directory), args.url), platform, riot_id)
    except (RiotError, RuntimeError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f'Live TFT check failed. {error}') from None


if __name__ == '__main__':
    main()
