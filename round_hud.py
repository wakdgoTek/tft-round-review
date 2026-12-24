"""Offline stage number fallback for PCs without Windows OCR.

Read only the two small stage strip locations. A recognizable dash and
both unambiguous digits are required. MatchCapture confirms a change twice.
"""
from PIL import Image

# Coarse numeral shapes. Zero is a negative example, never a valid stage.
SHAPES = (
    '01110 11011 11011 11011 11011 11011 01110',
    '00110 01110 10110 00110 00110 00110 00110',
    '01110 10011 10011 00011 00110 01100 11111',
    '11111 00011 00110 00111 00011 11011 01110',
    '00111 01111 01011 11011 11111 00011 00011',
    '11111 11000 11110 11111 00011 10011 11110',
    '01110 01100 11110 11111 11011 11011 01110',
    '11111 00011 00011 00110 00110 01100 01100',
    '01110 11011 11011 01110 11011 11011 01110',
    '01110 11011 11011 01111 00011 00110 01100',
)
PATTERNS = tuple(int(bits.replace(' ', ''), 2) for bits in SHAPES)
THRESHOLD = tuple(255 if p >= 102 else 0 for p in range(256))


def digit(part, timer=False):
    # A blurred separator can spill into the first column. Ignore it only
    # when it is isolated from the digit by a full column of background.
    if not timer:
        edge = part.crop((0, 0, 1, part.height)).getbbox()
        if edge and edge[1] >= 7 and edge[3] <= 11 and not part.crop((1, 0, 2, part.height)).getbbox():
            part = part.crop((2, 0, part.width, part.height))
    box = part.getbbox()
    if not box:
        return None
    shape = part.crop(box)
    w, h = shape.size
    if not 9 <= h <= 13 or not 4 <= w <= 10:
        return None
    if w <= 5:
        # The stem of 1 sits at the right, with a short flag at the top.
        if (shape.crop((0, 0, 2, 4)).getbbox() and not shape.crop((0, 5, 1, h)).getbbox()
                and shape.crop((w-2, 0, w-1, h)).histogram()[255] >= h-1):
            return 1
        return None
    bits = 0
    for value in shape.resize((5, 7), Image.Resampling.BOX).tobytes():
        bits = bits * 2 + (value >= 112)
    scores = sorted(((bits ^ pattern).bit_count(), n) for n, pattern in enumerate(PATTERNS))
    error, value = scores[0]
    if value <= 1 and not (timer and value == 0):
        return None
    if error > 8 or scores[1][0] - error < 2:
        return None
    if value == 4:
        # A four has a full crossbar and its stem continues to the baseline.
        if not any(shape.crop((0, y, w, y+1)).histogram()[255] >= w*.8
                   for y in range(h//2, h-2)):
            return None
        if not shape.crop((w-3, h-2, w, h)).getbbox():
            return None
    if value in (5, 6):
        # The lower left side of 6 is closed, while 5 has a break there.
        gap = any(not shape.crop((0, y, w//2, y+1)).getbbox()
                  for y in range(h//2, h-2))
        if gap != (value == 5):
            return None
    return value


def panel(image, x, y, width, height):
    # Keep fractional offsets until resampling. Rounding both edges before
    # resizing shifts narrow digits by a full column on some displays.
    scale = image.height / 804
    left = image.width / 2 + scale*x
    box = (left, scale*y, left + scale*width, scale*(y+height))
    region = image.resize((width, height), Image.Resampling.BICUBIC, box=box)
    return region.convert('L').point(THRESHOLD)


def read_strip(image, early, snap):
    if snap:
        h = image.height
        center = image.width/2 - (.113 if early else .164)*h
        strip = image.crop((round(center-.023*h), round(.003*h),
                            round(center+.023*h), round(.031*h)))
        strip = strip.resize((37, 23), Image.Resampling.BILINEAR)
        mask = strip.convert('L').point(THRESHOLD)
    else:
        mask = panel(image, -109 if early else -150, 2, 37, 23)
    dash = mask.crop((17, 4, 21, 19))
    box = dash.getbbox()
    if not box or box[2]-box[0] < 3 or not 7 <= box[1] <= 9 or not 1 <= box[3]-box[1] <= 3:
        return None
    left = digit(mask.crop((6, 4, 17, 19)))
    right = digit(mask.crop((22 if early else 21, 4, 32, 19)))
    if not left or not right or right > 7:
        return None
    return f'{left}-{right}'


def stage_number(image):
    width, height = image.size
    if height < 600 or width < height:
        return None
    # Some window sizes snap the HUD to integer coordinates. Only retry
    # when a position could not be read. Never choose between two labels.
    labels = []
    for early in (False, True):
        label = read_strip(image, early, False) or read_strip(image, early, True)
        if not label or early != label.startswith('1-'):
            continue
        if not early or label[-1] <= '4':
            labels.append(label)
    return labels[0] if len(labels) == 1 else None


def countdown(image, stage):
    """Require both clock and chevron around one or two timer digits."""
    if not stage or image.height < 600 or image.width < image.height:
        return None
    mask = panel(image, 74 if stage.startswith('1-') else 113, 4, 52, 15)
    clock, arrow = mask.crop((0, 0, 15, 15)).getbbox(), mask.crop((37, 0, 52, 15)).getbbox()
    if not clock or not arrow or not 8 <= clock[3]-clock[1] <= 12 or not 4 <= arrow[3]-arrow[1] <= 8:
        return None
    text = mask.crop((16, 0, 36, 15))
    box = text.getbbox()
    if not box:
        return None
    if box[2]-box[0] <= 10:
        return digit(text, timer=True)
    tens = digit(text.crop((0, 0, 10, 15)))
    ones = digit(text.crop((10, 0, 20, 15)), timer=True)
    if tens and tens <= 6 and ones is not None:
        return tens * 10 + ones
