"""Preview a HexNote release number. Only --write updates VERSION."""
import argparse
from pathlib import Path

from store.prepare import plan, version


VERSION_FILE = Path(__file__).with_name('VERSION')
LEVELS = ('major', 'minor', 'patch')


def next_version(current, level):
    parts = version(current, 3)
    index = LEVELS.index(level)
    result = parts[:index] + (parts[index] + 1,) + (0,) * (2 - index)
    candidate = '.'.join(map(str, result))
    # Validate the Store package mapping before changing the app version.
    plan('v' + candidate, '0.0.0.0', False)
    return candidate


def main(argv=None, path=VERSION_FILE):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('level', choices=LEVELS)
    parser.add_argument('--write', action='store_true', help='Update VERSION locally')
    args = parser.parse_args(argv)
    try:
        current = path.read_text(encoding='ascii').strip()
        candidate = next_version(current, args.level)
        if args.write:
            path.write_text(candidate + '\n', encoding='ascii', newline='\n')
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print('Updated' if args.write else 'Preview', f'v{current} -> v{candidate}')


if __name__ == '__main__':
    main()
