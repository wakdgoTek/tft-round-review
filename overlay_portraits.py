"""Prepare small deck guide portraits during packaging, outside the game."""
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

from PIL import Image, PngImagePlugin


ROOT = Path(__file__).resolve().parent
TILE = 40
COLUMNS = 12


def build():
    armory = json.loads((ROOT / 'armory.json').read_bytes())
    entries = sorted((key, url) for key, url in armory['portraits'].items() if url)
    roster = [key for key, url in entries]
    path = ROOT / 'overlay-portraits.png'
    if path.exists():
        with Image.open(path) as image:
            if (image.info.get('version') == armory['version']
                    and json.loads(image.info.get('roster', '[]')) == roster):
                return

    def fetch(entry):
        _, url = entry
        if not url.startswith('https://ddragon.leagueoflegends.com/cdn/'):
            raise ValueError('Unexpected portrait host')
        with urlopen(url, timeout=12) as response, Image.open(io.BytesIO(response.read())) as portrait:
            return portrait.convert('RGB').resize((TILE, TILE), Image.Resampling.LANCZOS)

    sheet = Image.new('RGB', (COLUMNS * TILE, ((len(roster) + COLUMNS - 1) // COLUMNS) * TILE))
    with ThreadPoolExecutor(max_workers=3) as pool:
        for index, tile in enumerate(pool.map(fetch, entries)):
            sheet.paste(tile, ((index % COLUMNS) * TILE, (index // COLUMNS) * TILE))
    info = PngImagePlugin.PngInfo()
    info.add_text('set', str(armory['set']))
    info.add_text('version', armory['version'])
    info.add_text('roster', json.dumps(roster))
    sheet.save(path, pnginfo=info)


if __name__ == '__main__':
    build()
