"""Post-game numeric HUD evidence. Only inspect confirmed combat frames."""
from collections import Counter
import numpy as np
from PIL import Image

# Normalized digit masks, no portraits or screen captures.
_GLYPHS = np.unpackbits(np.frombuffer(bytes.fromhex(
    '386ec6c6c7c3c3c6c6e67c 1c3cfc1c1c1c1c1c1c1c1f 3c66c7c347060c1810307f '
    'ff86041c383e070383c3fe 0e1e1e362666c6ffff0606 7e606060787e070343c67e '
    '0c3830607ee7c3c3c3633e ff8606040c0c1818303070 3c7e6666343c3e67e3663c '
    '3c66c3c3c3e77f06060c38 '
    '183e666667c3636666763c 061f7fff07070707071f1f 187ec7c3e3460c18307fff '
    '7f7e040c181e0303c3fe38 0c1c1c3c2c6c6eff0c0c0c 7e606060787e070343e77e '
    '0c1c30606cffc3c3637e1c ffff06060c1c1818303030 7ec6c6c67c3cc6c3c3e67c '
    '187ec6c3c3ff76060c3830'), dtype=np.uint8)).reshape(20,11,8)


# Extra antialiasing variants for the highlighted HP plate only.
_PLATE = np.unpackbits(np.frombuffer(bytes.fromhex(
    '7e7e6060607e0303c3fe38 7f7f404060ff0701c3ff3c '
    '3e674363663c67c3c3e37e 387ec6c6e67ec7c3c3fe38'),dtype=np.uint8)).reshape(2,2,11,8)


def digit(mask,*,plate=False):
    y,x=np.where(mask)
    if not len(y) or not 9<=np.ptp(y)+1<=13 or not 4<=np.ptp(x)+1<=10:
        return None
    box=mask[y.min():y.max()+1,x.min():x.max()+1]
    norm=np.asarray(Image.fromarray(box.astype('uint8')*255).resize((8,11),Image.Resampling.BILINEAR))>127
    dist=np.count_nonzero(_GLYPHS!=norm,axis=(1,2)).reshape(2,10).min(axis=0)
    if plate:
        variants=np.count_nonzero(_PLATE!=norm,axis=(2,3)).min(axis=1)
        dist[[5,8]]=np.minimum(dist[[5,8]],variants)
    if x.max()-x.min()>=6:
        dist[1]=90
    else:
        dist[2:]=90
        dist[0]=90
    a,b=dist.argsort()[:2]
    if dist[a]<=18 and dist[b]-dist[a]>=4:
        return int(a)
    return None


def runs(mask):
    edges=np.flatnonzero(np.diff(np.r_[False,mask,False]))
    return zip(edges[::2],edges[1::2])


def _cash_digits(white):
    # Gold is centred. A lone digit left at either edge can be the visible
    # half of a two-digit amount, even if that glyph matches perfectly.
    digits = white[:, 22:42]
    if ((white[:, 21] & digits[:, 0]).any() or (digits[:, -1] & white[:, 42]).any()
            or white[:, 42:].sum() >= 3 or digits[:4].any() or digits[21:].any()):
        return None
    spans = list(runs(digits.any(0)))
    if len(spans) == 1:
        a, b = spans[0]
        if not (4 <= a and b <= 16 and a < 10 < b):
            return None
    elif len(spans) == 2:
        (a, b), (c, d) = spans
        if not (a <= 4 and b <= 10 <= c and d >= 15):
            return None
    else:
        return None
    return [digit(digits[:, left:right]) for left, right in spans]


def _gold(light, primary, retry=None):
    # Scaling can close the gap between loops and turn an 8 into a 0.
    # Contrast checks are corroboration within ONE frame, never extra votes.
    if None in primary or 0 in primary or 8 in primary:
        matches = Counter()
        evidence = []
        for threshold in (120, 130, 140, 148, 160, 170, 180):
            row = primary if threshold == 148 else _cash_digits(light > threshold)
            if not row or len(row) != len(primary):
                continue
            evidence.append(row)
            if None in row:
                continue
            if any(a is not None and a != b for a, b in zip(primary, row)):
                return None
            matches[tuple(row)] += 1
        if len(matches) > 1:
            return None
        if sum(matches.values()) < 2:
            if retry is None or None not in primary:
                return None
            value = retry()
            if value is None:
                return None
            digits = tuple(map(int, str(value)))
            if len(digits) != len(primary) or any(
                    a is not None and a != b for row in evidence for a, b in zip(row, digits)):
                return None
            return value
        primary = next(iter(matches))
    if len(primary) == 1:
        return primary[0]
    return 10*primary[0]+primary[1] if primary[0] else None


def _verified_gold(light, primary, retry=None):
    value = _gold(light, primary, retry)
    if value is None or value % 10 not in (0, 3, 5, 8):
        return value
    expected = value % 10
    # Blur can repeat the same template error across consecutive frames.
    # Use greyscale strokes to veto a reading, never to substitute a value.
    digits = light[:, 22:42]
    spans = list(runs((digits > 148).any(0)))
    if not spans:
        return None
    left, right = spans[-1]
    strip = digits[:, left:right]
    rows = np.flatnonzero((strip > 148).any(1))
    glyph = strip[rows[0]:rows[-1]+1]
    if not (6 <= glyph.shape[1] <= 10 and 9 <= glyph.shape[0] <= 13):
        return None
    scaled = Image.fromarray(glyph.astype('uint8')).resize((8, 11), Image.Resampling.BILINEAR)
    pixels = np.asarray(scaled)
    background = np.median(strip[:4])
    if expected in (0, 8):
        # Both digits have side strokes, but only 8 has a central bridge.
        middle = pixels[4:7]
        sides = min(middle[:, :3].max(1).mean(), middle[:, 5:].max(1).mean())
        center = middle[:, 3:5].mean(1).max() - background
        if sides - background >= 80 and (center <= 40 if expected == 0 else center >= 80):
            return value
        return None
    upper = pixels[2:4]
    # The upright stroke of 5 sits on the left, the arc of 3 further right.
    a, b = upper[:, :3].max(1).mean(), upper[:, 3:].max(1).mean()
    support, oppose = (a, b) if expected == 5 else (b, a)
    if support - background >= 80 and support - oppose >= 40:
        return value
    return None


_CASH_BOX = (-29, 656, 60, 24)
_LEVEL_BOX = (-512, 653, 28, 28)


def _scaled_retry(image, region, reader):
    # Preserve fractional HUD coordinates, interpolating only a padded tile.
    # Two filters on one capture are still a single piece of evidence.
    x, y, width, height = region
    scale = image.height / 804
    left, top = image.width / 2 + x * scale, y * scale
    right, bottom = left + width * scale, top + height * scale
    pad = int(2 * max(1, scale)) + 1
    u, v = int(left) - pad, int(top) - pad
    tile = image.crop((u, v, int(right) + pad + 1, int(bottom) + pad + 1)).convert('RGB')
    box = (left - u, top - v, right - u, bottom - v)
    values = []
    for kernel in (Image.Resampling.BICUBIC, Image.Resampling.BILINEAR):
        patch = tile.resize((width, height), kernel, box=box)
        value = reader(np.asarray(patch, dtype=np.int16))
        if value is None:
            return None
        values.append(value)
    return values[0] if values[0] == values[1] else None


def _balance(cash):
    r, g, b = cash.transpose(2, 0, 1)
    coin = ((r>155) & (g>125) & (r-b>40))[5:20, 4:22]
    light = cash.min(2)
    primary = _cash_digits(light > 148) if coin.sum() > 30 else None
    return light, primary, coin


def _aligned(light, primary, coin):
    # A single digit moves the coin towards the centre. Measure the gap
    # in glyph heights rather than source pixels.
    y, x = np.where(light[:, 22:42] > 148)
    if not len(y) or x.min() == 0 or x.max() == 19:
        return False
    height = np.ptp(y) + 1
    gap = (22 + (x.min() + x.max()) / 2 - (4 + np.where(coin)[1].mean())) / height
    lo, hi = (1.0, 1.52) if len(primary) == 1 else (1.36, 1.95)
    return 9 <= height <= 13 and abs((y.max() + y.min()) / 2 - 12) <= height / 4 and lo <= gap <= hi


def _retry_gold(cash):
    light, primary, coin = _balance(cash)
    if primary and _aligned(light, primary, coin):
        return _verified_gold(light, primary)


def _level_masks(level):
    white = level[3:21].min(2) > 148
    return white[:, 4:15], white[:, 15:24]


def _single_level(first, last):
    # The localized level label follows the digit. Do not mistake a clipped
    # '10' for a single digit, or join it to the adjacent label.
    return (first.any() and not first[[0, -1]].any() and not first[:, [0, -1]].any()
            and not last[:, 0].any() and digit(last) != 0)


def _retry_level(level):
    first, last = _level_masks(level)
    if _single_level(first, last):
        n = digit(first)
        return n if n and n >= 2 else None


def read(image):
    w,h=image.size
    if h<660 or w/h<1.55:
        return {}
    def crop(x,y,dx,dy,base):
        left=round(base+x*h/804)
        top=round(y*h/804)
        box=image.crop((left,top,left+round(dx*h/804),top+round(dy*h/804)))
        return np.asarray(box.convert('RGB').resize((dx,dy)),dtype=np.int16)
    out={}
    light, primary, coin = _balance(crop(*_CASH_BOX, w/2))
    if primary:
        def retry_gold():
            if h != 804 and _aligned(light, primary, coin):
                return _scaled_retry(image, _CASH_BOX, _retry_gold)
        gold = _verified_gold(light, primary, retry_gold)
        if gold is not None:
            out['gold'] = gold
        # Keep the independent level reading if the coin and amount layout
        # are present, even when the digits of the balance are ambiguous.
        first, last = _level_masks(crop(*_LEVEL_BOX, w/2))
        n = digit(first)
        if n == 1:
            n = 10 if digit(last) == 0 else None
        elif n is None and h != 804 and _single_level(first, last) and _aligned(light, primary, coin):
            n = _scaled_retry(image, _LEVEL_BOX, _retry_level)
        if n:
            out['level'] = n
    # The highlighted player's health is larger and farther from the right edge.
    side=crop(-110,85,110,575,w)
    hp=health(side)
    if hp is not None:
        out['health']=hp
    return out


def health(side):
    value=_plate(side,151)
    if value is not None:
        return value
    # Retry the small plate only. Multiple thresholds never count as frames.
    votes=Counter(n for cut in (132,142,160,167) if (n:=_plate(side,cut)) is not None)
    if len(votes)==1 and sum(votes.values())>=2:
        return next(iter(votes))


def _plate(side,cut):
    mask=side[:,18:37].min(2)>cut
    values=[]
    for a,b in runs(mask.any(1)):
        if not (10<=b-a<=13 and a>=18 and b+18<len(side)):
            continue
        y=(a+b)//2
        dark=side[y-10:y+10,12:42].max(2)<90
        if dark.sum()<330:
            continue
        border=side[y-10:y+10,94:107]
        ring=((border[:,:,0]>145)&(border[:,:,1]>110)&(border[:,:,0]-border[:,:,2]>50)).sum()
        # A damaged player's portrait can lose the bright ring. Verify the
        # enlarged black-and-gold number plate above AND below the digits.
        band=side[y-17:y+18,19:42]
        edge=((band[:,:,0]>85)&(band[:,:,1]>60)&(band[:,:,0]-band[:,:,2]>30)).sum(1)
        if ring<40 and (edge[:7].max()<15 or edge[-7:].max()<15):
            continue
        # The third digit at full health can touch the portrait border.
        if (side[a:b,12:18].min(2)>cut).any():
            wide=side[a:b,12:40].min(2)>cut
            if [digit(wide[:,l:r],plate=True) for l,r in runs(wide.any(0))]==[1,0,0]:
                values.append(100)
            continue
        spans=list(runs(mask[a:b].any(0)))
        if len(spans)==1 and 3<=spans[0][0]<=7 and spans[0][1]<=14:
            n=digit(mask[a:b],plate=True)
            if n:
                values.append(n)
        if len(spans)!=2:
            continue
        hi,lo=[digit(mask[a:b,l:r],plate=True)for l,r in spans]
        if hi and lo is not None:
            values.append(10*hi+lo)
    if len(values)==1:
        return values[0]


def confirmed(images, views, *, conflicts=None, health_samples=None):
    readings=[]
    for im,view in zip(images,views):
        if view['view']=='내 실제 교전':
            readings.append(read(im))
    result={}
    for field in ('gold','health','level'):
        votes=Counter(r[field] for r in readings if field in r)
        if len(votes)>1 and conflicts is not None:
            conflicts.append(field)
        if field in ('gold','level'):
            # An unreadable fight frame may hide a changed amount. Do not
            # choose a majority or quote an interest budget across that gap.
            if sum(votes.values())!=len(readings):
                continue
        if len(votes)==1 and sum(votes.values())>=2:
            result[field]=str(next(iter(votes)))
            if field=='health' and health_samples is not None:
                # Agreement during combat says nothing about the final damage.
                health_samples.update(seen=sum(votes.values()), total=len(readings))
    return result


def missing_in_combat(group, directory, stopped):
    """Re-read missing fields for display only. These are in-fight estimates,
    never planning balances, exact damage or amounts spent between rounds.
    """
    from recordings import combat_slot, compact_shop_button, load_capture

    report = group['review']
    state = report.get('state') or {}
    bounds = {'gold': (0, 99), 'health': (1, 100), 'level': (2, 10)}
    if not isinstance(state, dict):
        return {}
    fields = [k for k in bounds if state.get(k) in (None, '', '미확인')]
    if not fields:
        return {}
    # The recorder has validated the ordered pair and its perspective list.
    slots, views = group['reviewFrames'], report['perspectives']
    times = group.get('frameTimes', {})
    sources = []
    for i, (slot, view) in enumerate(zip(slots, views), 1):
        if view.get('view') != '내 실제 교전':
            continue
        if not combat_slot(group, i) or slot not in times or slot == 'last':
            return {}
        sources.append((slot, times[slot]))
    if len(sources) < 2 or any(b[1] <= a[1] for a, b in zip(sources, sources[1:])):
        return {}

    samples = []
    for slot, stamp in sources:
        if stopped():
            return {}
        frame = load_capture(directory / f"{group['index']}-{slot}.jpg", slot, encoded=False)
        if not frame:
            return {}
        with frame['_frame'] as image:
            if compact_shop_button(image):
                return {}
            # Compare the board, not changing HUD digits, chat or the clock.
            w, h = image.size
            area = (int(w/2-h*.42), int(h*.10), int(w/2+h*.42), int(h*.68))
            board = image.resize((32, 20), Image.Resampling.BOX, box=area).convert('L')
            samples.append((stamp, np.asarray(board, dtype=np.int16), read(image)))

    out = {}
    for key in fields:
        votes = [(t, b, values[key]) for t, b, values in samples if key in values]
        if key in ('gold','level') and len(votes) != len(samples):
            continue
        # Even a dissenting near-duplicate blocks this field. Never vote down
        # an actual level-up or a change of balance during the fight.
        if len({v for _, _, v in votes}) != 1:
            continue
        value = votes[0][2]
        lo, hi = bounds[key]
        if type(value) is int and lo <= value <= hi and any(
                t2 - t1 >= 1 and np.abs(b2 - b1).mean() >= 3
                for i, (t1, b1, _) in enumerate(votes) for t2, b2, _ in votes[i+1:]):
            out[key] = value
    return out
