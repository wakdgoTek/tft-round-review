"""Build patch-matched local features from Data Dragon icons. Run with an optional cache folder."""
import base64
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import catalog


def signature(data):
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    small = cv2.resize(image, (18, 18), interpolation=cv2.INTER_AREA)[1:-1:2, 1:-1:2]
    return base64.b64encode(small.tobytes()).decode()


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    armory = json.loads((root / 'armory.json').read_bytes())
    cache = Path(sys.argv[1]) if len(sys.argv) == 2 else None

    def get(item):
        path = cache / (item['id'] + '.png') if cache else None
        if path and path.is_file():
            data = path.read_bytes()
        else:
            data = catalog.get_url(item['icon'])[0]
        return item['id'], signature(data)

    with ThreadPoolExecutor(max_workers=5) as pool:
        features = dict(pool.map(get, [item for item in armory['items'] if item['equipable'] and item['icon']]))
    result = dict(version=armory['version'], set=armory['set'], features=features)
    (root / 'item-signatures.json').write_text(json.dumps(result, separators=(',', ':')), encoding='utf8')
