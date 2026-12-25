"""Offline Data Dragon icon index for the bundled set. No player images."""
import base64
import json
from pathlib import Path

from PIL import Image

import catalog


def build(folder):
    data = json.loads(Path('catalog.json').read_bytes())
    version = data['dataVersion']
    prefix = f'{catalog.DDRAGON}/cdn/{version}'
    entries = json.loads(catalog.get_url(prefix+'/data/ko_KR/tft-augments.json')[0])['data']
    folder.mkdir(parents=True, exist_ok=True)
    records = {}
    for uid, item in sorted(entries.items()):
        name = item['image']['full']
        if Path(name).name != name or not name.endswith('.png'):
            continue
        path = folder/name
        if not path.exists():
            try:
                path.write_bytes(catalog.get_url(prefix+'/img/tft-augment/'+name)[0])
            except OSError:
                continue
        with Image.open(path) as src:
            base = Image.new('RGBA', src.size, (20, 20, 20, 255))
            icon = Image.alpha_composite(base, src.convert('RGBA')).convert('RGB')
            sig = base64.b64encode(icon.resize((12, 12), Image.Resampling.BILINEAR).tobytes()).decode()
            records[uid] = [item['name'], sig]
    if len(records) < len(entries)*.95:
        raise ValueError('Incomplete Data Dragon catalog')
    doc = dict(version=version, season=data['set'], icons=records)
    Path('augment-signatures.json').write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf8')


if __name__ == '__main__':
    import sys
    build(Path(sys.argv[1]))
