"""Build small HUD trait masks from the same Data Dragon version as catalog.json."""
import base64
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import catalog


def build(cache=None):
    data = json.loads(catalog.BUNDLED.read_bytes())
    base = f"{catalog.DDRAGON}/cdn/{data['dataVersion']}"
    traits = json.loads(catalog.get_url(base + '/data/ko_KR/tft-trait.json')[0])['data']
    scaling = json.loads(catalog.get_url(f"{catalog.STATS_HOST}/set{data['set']}/ko_kr/traits")[0])

    def mask(key):
        name = traits[key]['image']['full']
        local = cache / name if cache else None
        raw = local.read_bytes() if local and local.exists() else catalog.get_url(base+'/img/tft-trait/'+name)[0]
        img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        alpha = cv2.resize(img[:, :, 3], (32, 32), interpolation=cv2.INTER_AREA)
        thresholds = [b['needed'] for b in scaling.get(key, {}).get('bonuses', [])]
        return key, dict(name=traits[key]['name'], minimum=min(thresholds or [1]),
                         mask=base64.b64encode(alpha.tobytes()).decode())

    with ThreadPoolExecutor(max_workers=4) as pool:
        masks = dict(pool.map(mask, sorted(traits)))
    result = dict(version=data['dataVersion'], set=data['set'], traits=masks)
    target = catalog.BUNDLED.with_name('trait-signatures.json')
    target.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')), encoding='utf8')


if __name__ == '__main__':
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
