"""Build the offline item icon archive from the pinned Data Dragon URLs."""
import concurrent.futures
import io
import json
import re
import time
import urllib.request
import zipfile
from pathlib import Path

from PIL import Image


def fetch(url):
    if not re.fullmatch(r'https://ddragon\.leagueoflegends\.com/cdn/[0-9.]+/img/tft-item/[a-zA-Z0-9_.-]+\.png', url):
        raise ValueError(url)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=12) as response:
                data = response.read(262145)
            with Image.open(io.BytesIO(data)) as icon:
                if len(data) > 262144 or icon.format != 'PNG' or max(icon.size) > 512:
                    raise ValueError('Unexpected icon')
                icon.verify()
            return data
        except OSError:
            if attempt == 2:
                raise
            time.sleep(attempt + 1)


if __name__ == '__main__':
    root = Path(__file__).parent
    items = json.loads((root/'armory.json').read_bytes())['items']
    urls = sorted({i['icon'] for i in items if i.get('icon')})
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        assets = list(pool.map(fetch, urls))
    with zipfile.ZipFile(root/'item-icons.zip', 'w') as archive:
        for url, asset in zip(urls, assets):
            archive.writestr(zipfile.ZipInfo(url.split('/cdn/')[1]), asset)
    print('Bundled', len(urls), 'icons for', len(items), 'items')
