"""Offline evidence for finished recordings only. No player identifiers are persisted."""
import base64
import json
import re
import threading
from time import monotonic
import math
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import armory
import board_cues
import body_vision
import catalog
import enemy_vision
import gear_evidence
from game_lifecycle import capture_delay_seconds
import session_store
import silhouettes
import opening_mana
from recordings import (FRAME_NAMES, blocked_followup, combat_slot, compact_shop_button, read_json, recognition_key,
                        isolated_jump, reviewed_combat_span, temporary_frame_read_error, unique_rounds,
                        verified_opening_link, view_breaks, write_json)

SOURCE = Path(__file__).with_name('trait-signatures.json')
from meta_research import ALIASES
POP = 'DA_Seraphine19_IndieTrait'
ICONS = {f'DA_Seraphine19_{name}Trait': POP for name in ('Superstar', 'RisingStar')}
# Digit shapes in the active-trait counter, sampled inside its dark badge.
NUMBERS = (
    '00100 00100 00100 00100 00100 00100 00100',
    '01110 10001 00001 00010 00100 01000 11111',
    '11110 00001 00001 00110 00001 00001 11110',
    '00010 00110 01010 10010 11111 00010 00010',
    '11111 10000 10000 11110 00001 00001 11110',
    '00110 01000 10000 11110 10001 10001 01110',
    '11111 00001 00010 00100 00100 01000 01000',
    '01110 10001 10001 01110 10001 10001 01110',
    '01110 10001 10001 01111 00001 00010 01100',
)


def normalized(values):
    x = values.astype(np.float32).reshape(len(values), -1)
    x -= x.mean(axis=1, keepdims=True)
    return x / np.maximum(1, np.linalg.norm(x, axis=1, keepdims=True))


@lru_cache(maxsize=1)
def library():
    data = json.loads(SOURCE.read_bytes())
    masks = [np.frombuffer(base64.b64decode(t['mask']), np.uint8).reshape(32, 32)
             for t in data['traits'].values()]
    templates = {}
    for size in (16, 18):
        scaled = [cv2.resize(m, (size, size), interpolation=cv2.INTER_AREA) for m in masks]
        templates[size] = normalized(np.stack(scaled)).T.copy()
    return data, list(data['traits']), templates


def read_number(patch):
    contrast = patch.astype('f') - np.median(patch)
    y, x = np.where(contrast > max(50, contrast.max()*.42))
    if len(x) < 6 or not 7 <= np.ptp(y) <= 12 or np.ptp(x) > 8:
        return None
    if np.ptp(x) <= 2:
        return 1
    pixels = np.maximum(0, contrast[y.min():y.max()+1, x.min():x.max()+1])
    small = cv2.resize(pixels, (5, 7), interpolation=cv2.INTER_AREA)
    shapes = np.array([list(s.replace(' ', '')) for s in NUMBERS], dtype='f')
    scores = (normalized(small[None]) @ normalized(shapes).T)[0]
    idx = np.argsort(-scores)
    if scores[idx[0]] >= .45 and scores[idx[0]]-scores[idx[1]] >= .022:
        return int(idx[0]+1)


def trait_panel(image):
    data, keys, templates = library()
    region = image.crop((0, 0, round(image.height*110/804), image.height)).convert('L')
    strip = np.asarray(region.resize((110, 804), Image.Resampling.BILINEAR))
    found = {}
    for i in range(9):
        y = round(211 + i*39.45)
        scores = []
        for size, matrix in templates.items():
            half = size//2
            cell = strip[y-half-2:y+half+2, 59-half:63+half]
            patches = np.lib.stride_tricks.sliding_window_view(cell, (size, size))
            values = cv2.gemm(normalized(patches.reshape(-1, size, size)), matrix, 1, None, 0)
            scores.append((-values if size == 18 else values).max(axis=0))
        row = np.maximum(*scores)
        ix = np.argsort(-row)
        first = ix[0]
        key = keys[first]
        second = next(j for j in ix[1:] if ICONS.get(keys[j], keys[j]) != ICONS.get(key, key))
        if row[first] < .75 or row[first]-row[second] < .055:
            continue
        active = scores[1][first] > scores[0][first]
        minimum = data['traits'][key]['minimum']
        n = read_number(strip[y-7:y+8, 84:95]) if active else None
        if n is None or n < minimum:
            n = max(1, minimum) if active else 1
        found[ICONS.get(key, key)] = n
    return found


def times(record):
    return tuple(datetime.fromisoformat(record[k]).timestamp() for k in ('started', 'ended'))


def audio_events(logs, record, ids):
    """Only use local, allowlisted in-match event types from this finished time window."""
    start, end = times(record)
    def stamp(t):
        return datetime.fromtimestamp(t, timezone.utc).strftime('[%Y.%m.%d-%H.%M.%S')
    low, high = stamp(start), stamp(end+1)
    actor = re.compile(r'Actor\[TFTCharacter_(\d+) \{(DA_\w+)\}\]')
    action = re.compile(r'Audio\.Event\.VO\.(Unit\.Purchase|Unit\.StarUp\.[23]Star|Unit\.Spell|Army\.Round\.UnitCombatVictory)\]')
    if not logs.exists():
        return []
    backups = sorted(logs.glob('TFT-backup-*.log'), reverse=True)[:8]
    for path in [logs/'TFT.log', *backups]:
        events = []
        try:
            info = path.stat()
            if info.st_mtime < start or info.st_size > 64*1024*1024:
                continue
            with path.open('rb') as stream:
                for line in stream:
                    if b'TFTAudioEventSubsystem:' not in line:
                        continue
                    text = line[:480].decode('ascii', errors='ignore')
                    if not low <= text < high or 'TFT: [Client]' not in text:
                        continue
                    match, event = actor.search(text), action.search(text)
                    if not match or not event:
                        continue
                    unit = ALIASES.get(match[2], match[2])
                    if unit in ids:
                        # The string prefilter is only second-precise. Never
                        # borrow events from the unrecorded part of that second.
                        if text[24:25] != ']':
                            continue
                        try:
                            when = datetime.strptime(text[1:24], '%Y.%m.%d-%H.%M.%S:%f').replace(tzinfo=timezone.utc)
                            timestamp = when.timestamp()
                        except (ValueError, OSError, OverflowError):
                            continue
                        if start <= timestamp <= end:
                            events.append((timestamp, event[1].split('.')[-1], match[1], unit))
        except OSError:
            continue
        if events:
            return events
    return []

def infer_roster(roster, counts, owned, casting, previous, visible):
    """Bounded subset search. An owned bench piece is never enough on its own."""
    available = {k: set(v['traits']) for k, v in roster.items() if v['traits']}
    observed = set(counts)
    if len(counts) < 2:
        return set(casting), set(casting)
    missing_allowed = len(counts) >= 9
    scores = {}
    for unit, traits in available.items():
        if not traits.intersection(observed) and unit not in casting:
            continue
        absent = len(traits - observed)
        if absent and unit not in casting and not (missing_allowed and unit in owned):
            continue
        credit = (6 if unit in casting else 0) + (1.1 if unit in owned else 0)
        credit += .55 if unit in previous else 0
        if unit in owned and owned[unit] >= 2:
            credit += .35
        scores[unit] = credit - 1.25*absent - .68 - (.65 if unit not in owned and roster[unit]['cost'] >= 5 else 0)
    priority = sorted(scores, key=lambda k: -scores[k])[:23]
    # Score how many visible trait counts this roster explains. Emblems can
    # contribute a count, so a missing match is cheaper than claiming an extra.
    beam = [(0., (), Counter())]
    limit = min(12, max(visible, len(casting), 2)+1)
    for unit in priority:
        expanded = []
        for score, team, used in beam:
            if len(team) >= limit:
                continue
            gain = sum(1.65 if used[k] < counts[k] else -2.7 for k in available[unit] & observed)
            size_penalty = 1.45 if len(team) >= visible else 0
            total = score + gain + scores[unit] - size_penalty
            if total <= score and unit not in casting:
                continue
            more = used.copy()
            more.update(available[unit])
            expanded.append((total, team+(unit,), more))
        beam = sorted(beam+expanded, key=lambda b: -b[0])[:160]
    best = set(beam[0][1])
    stable = best.copy()
    for score, team, used in beam[1:]:
        if score < beam[0][0] - .85:
            break
        stable.intersection_update(team)
    stable = {k for k in stable if k in owned or k in previous or
              (len(counts) < 9 and len(available[k]) > 1 and roster[k]['cost'] < 5)}
    return stable | casting, best | casting


def _combat_actors(events, start, end):
    """Use the same camera cutoff for ownership and spell attribution."""
    cutoff = min(start+2, end)
    known = {}
    casts, victories = set(), set()
    for t, kind, actor, unit in events:
        if t > end:
            continue
        key = actor, unit
        if t >= start-1 and kind == 'Spell':
            casts.add(key)
        elif t >= start-1 and kind == 'UnitCombatVictory':
            # An in-fight victory cue can corroborate a known ally. Alone
            # it cannot establish a side or an opponent's cast.
            victories.add(key)
        elif t <= cutoff and kind in ('Purchase', '2Star', '3Star', 'UnitCombatVictory'):
            known[key] = max(known.get(key, 1), int(kind[0]) if kind.endswith('Star') else 1)
    return known, casts, victories, (casts - victories).difference(known)


def identify_teams(roster, panel, events, start, end, previous, visible):
    known, casts, victories, opponents = _combat_actors(events, start, end)
    bought = {}
    for (_, unit), rank in known.items():
        bought[unit] = max(bought.get(unit, 0), rank)
    friendly_casts = {u for a, u in casts if (a, u) in known}
    friendly = friendly_casts | {u for a, u in victories if (a, u) in known}
    allies, potential = infer_roster(roster, panel, bought, friendly, previous, visible)
    rivals = set()
    for _, unit in opponents:
        fits = set(roster[unit]['traits']).issubset(panel)
        if unit in friendly or (not fits and len(panel) >= 3 and unit not in potential
                                and (len(panel) < 9 or unit not in bought)):
            rivals.add(unit)
        elif unit in potential and unit not in friendly and fits:
            allies.add(unit)
    def entry(unit):
        status = ('스킬·보유 기록' if unit in friendly_casts else '승리·보유 기록' if unit in friendly
                  else '특성·보유 기록' if unit in bought else '특성 조합')
        result = dict(id=unit, source=status)
        stars = bought.get(unit, 0)
        if stars > 1:
            result['stars'] = stars
        return result
    return [[entry(u) for u in sorted(allies)], [dict(id=u, source='교전 스킬 추정') for u in sorted(rivals)]]


def captured(directory, group, name):
    if name in group['frames'] and name in FRAME_NAMES:
        return directory / f"{int(group['index'])}-{name}.jpg"


def loading_racks(image, markers):
    """The transition can draw the rectangle before the icon textures load."""
    scale = image.height/804
    for x, y in markers:
        slot = image.crop((x-28*scale, y+11*scale, x-15*scale, y+24*scale))
        if np.mean(np.asarray(slot).max(axis=2) < 16) > .90:
            return True
    return False


def combat_strip(image):
    scale = image.height/804
    center = image.width/2
    box = (center+280*scale, 199*scale, center+349*scale, 228*scale)
    return np.asarray(image.crop(box).convert('L').resize((69, 29)))


def same_fight(current, candidate):
    """Do not pool racks from different moments, or follow the camera to a scout."""
    if any(b < max(2, a-1) for a, b in zip(current['bars'], candidate['bars'])):
        return False
    def items(row, team):
        return [i for h in row['gear']['holders'] if h['team'] == team for i in evidence(h)]
    before, after = items(current, 1), items(candidate, 1)
    allies = items(current, 0)
    if len(after) <= len(before) or shared(before, after) != len(before):
        return False
    if shared(allies, items(candidate, 0)) < max(1, len(allies)-1):
        return False
    a, b = current.get('_strip'), candidate.get('_strip')
    if a is not None and b is not None and min(a.std(), b.std()) > 26:
        # Fixed region of the augment strip, no icon segmentation during the fade.
        score = cv2.matchTemplate(a, b[2:-2, 3:-3], cv2.TM_CCOEFF_NORMED).max()
        if score >= .93 and len(set(before)) >= 2:
            return True
    a, b = current.get('_augment'), candidate.get('_augment')
    if a is not None and b is not None:
        score = cv2.matchTemplate(a, b[3:-3, 3:-3], cv2.TM_CCOEFF_NORMED).max()
        if score < .86:
            return False
        return bool(before) or len(allies) >= 3
    return len(set(before)) >= 2 and len(allies) >= 2


def _retry_delay(group, original, name, path, start):
    # A deferred JPEG's write time can postdate its exposure by several seconds.
    # Compare two timestamps from the same clock, never a write to an exposure.
    times = group.get('frameTimes', {})
    if original in times and name in times:
        return round(times[name] - times[original], 3)
    stamps = group.get('captureTimes')
    if stamps:
        if not isinstance(stamps, dict) or not all(
                type(stamps.get(k)) in (int, float) and 0 < stamps[k] < math.inf
                for k in (original, name)):
            return None
        return round(stamps[name] - stamps[original], 3)
    # Legacy disk recordings without an exposure timeline use two JPEG times.
    return path.stat().st_mtime - start


def retry_opening(directory, group, roster, events, previous, data, bounds, row, start):
    # Only a nearby already-reviewed frame. Preserve the original review and skip
    # any interval containing even one compact-shop (possible scouting) view.
    if group.get('compactShopFrames') or view_breaks(group):
        return row
    original = combat_slot(group)
    if not original:
        return row
    for number, name in enumerate(group.get('reviewFrames', []), 1):
        if name == original or name not in ('both-bars', 'opening-alt', 'opening-late'):
            continue
        if not reviewed_combat_span(group, original, name):
            continue
        path = captured(directory, group, name)
        try:
            delay = _retry_delay(group, original, name, path, start) if path else None
            if delay is None or not .25 <= delay <= 4.6:
                continue
            alternate = inspect_group(directory, group, roster, events, previous, data, bounds, retry=number)
            if alternate and same_fight(row, alternate):
                alternate['recoveredFrom'] = row['gear']['capture']
                return alternate
        except (OSError, ValueError, TypeError, KeyError, IndexError, cv2.error):
            continue
    return row


def event_cutoff(group, slot, start, end):
    offset = group.get('frameTimes', {}).get(slot)
    if type(offset) in (int, float):
        for t in view_breaks(group):
            if t >= offset:
                end = min(end, start + t - offset - 1)
    return end


def exposure_time(group, slot, path):
    # Session frames carry their original timestamp even after RAM reloading.
    # Legacy disk recordings use the timestamp of the original JPEG.
    stamps = group.get('captureTimes', {})
    stamp = stamps.get(slot) if isinstance(stamps, dict) else None
    if type(stamp) in (int, float) and math.isfinite(stamp) and stamp > 0:
        return stamp
    return path.stat().st_mtime


def verified_opening(group, slot):
    """Require two own-combat captures in the same uninterrupted window."""
    if (slot not in (*enemy_vision.OPENINGS,'planning') or group.get('captureGaps')
            or group.get('captureUnavailable') or group.get('unreadableFrames')):
        return False
    times = group.get('frameTimes', {})
    t = times.get(slot)
    if not isinstance(t, (int,float)) or not math.isfinite(t):
        return False
    cuts = view_breaks(group)
    for name in group.get('compactShopFrames', ()):
        if not isinstance(times.get(name), (int,float)):
            return False
        cuts.append(times[name])
    report = group.get('review') or {}
    views = {v.get('number') for v in report.get('perspectives', ()) if isinstance(v,dict)
             and v.get('view') == '내 실제 교전' and type(v.get('number')) is int}
    slots = group.get('reviewFrames', ())
    stamps = []
    # A planning frame immediately before combat is normal. Explicit camera
    # breaks still get the two-second guard above, including before combat.
    interruptions = []
    for n,name in enumerate(slots,1):
        if n in views and combat_slot(group,n)==name:
            stamps.append(times.get(name))
        elif isinstance(times.get(name),(float,int)):
            interruptions.append(times[name])
        else:
            return False
    return t in stamps and any(isinstance(s,(int,float)) and math.isfinite(s) and s >= t+.5
        and not any(t-2 <= b <= s for b in cuts)
        and not any(t <= b <= s for b in interruptions) for s in stamps)


def mark_banner(points, covered, aspect):
    """Keep the same exclusion region used by the opening texture reader."""
    for p in points:
        p.pop('bannerOverlap', None)
        if (covered and p['team'] == 1 and not p.get('frame')
                and body_vision.banner_overlap(p['x'], p['y'], aspect)):
            p['bannerOverlap'] = True


def inspect_group(directory, group, roster, events, previous, data, bounds, *, retry=None):
    report = group.get('review') or {}
    if report.get('analysisProvider') not in ('local', 'cloud') or not report.get('factors'):
        return
    stage = group.get('stage') or ''
    slot = combat_slot(group, retry)
    if not slot or not re.fullmatch('[2-9]-[12356]', stage):
        return
    number = retry or report['factors'][0]['captureNumber']
    path = captured(directory, group, slot)
    if not path:
        return
    with Image.open(path) as image:
        if compact_shop_button(image) or image.height < 600:
            return
        bars = board_cues.markers(image, equipment=True)
        if min(map(len, bars)) < 2:
            return
        gear = report.get('gear')
        # A mixed legacy rack cannot supply opening items, badges or body cues.
        # Re-read the selected frame as a whole instead of moving correction slots.
        if (not isinstance(gear, dict) or gear.get('capture') != number
                or any(h.get('frame') for h in gear.get('holders', ()))):
            gear = gear_evidence.inspect(image, data, number, bars=bars)
        if gear:
            # Hints belong to this pass only, not the original capture.
            gear = {**gear, 'holders': [dict(h) for h in gear['holders']],
                    'points': [{k: v for k, v in p.items() if k != 'suggestions'}
                               for p in gear.get('points', ())]}
        if not gear or gear['version'] != data['dataVersion']:
            return
        # Cached reports can predate the player-bar and rack-edge filter.
        # Preserve holder indices, drop only unbacked empty markers.
        if gear.get('points'):
            gear['points'] = [pt for pt in gear['points'] if any(
                abs(x/image.width-pt['x']) < .003 and abs(y/image.height-pt['y']) < .004
                for x, y in bars[pt['team']])]
        gear_evidence.recover_opponents(image, gear, bars[1])
        panel = trait_panel(image)
        start = exposure_time(group, slot, path)
        last = captured(directory, group, 'last')
        end = min(exposure_time(group, "last", last)+1.5 if last and last.exists() else start+32, start+46)
        # Skip events after the first possible scout switch. The marker can
        # survive even when no saved JPEG shows the brief camera change.
        end = event_cutoff(group, slot, start, end)
        for name in group.get('compactShopFrames', []):
            other = captured(directory, group, name)
            if other and other.exists():
                observed = exposure_time(group, name, other)
                if observed > start:
                    end = min(end, observed-1)
        if not bounds[0]-2 <= start <= end <= bounds[1]+48:
            events = []
        teams = identify_teams(roster, panel, events, start, end, previous, len(bars[0]))
        badges = {(x,y): star_badge(image,x,y) for x,y in bars[0]}
        # A badge belongs to this health bar in this frame, never to a name
        # carried over from another round. Keep it as an estimate only.
        rival_badges = {(x,y): star_badge(image,x,y) for x,y in bars[1]}
        for pt in gear.get('points', ()):
            pt.pop('badge', None)
            key = (round(pt['x']*image.width), round(pt['y']*image.height))
            rank = (rival_badges if pt['team'] else badges).get(key)
            if rank:
                pt['badge'] = rank
        for h in gear['holders']:
            h['_patch'] = appearance(image, h)
            if h['team']:
                h['badge'] = star_badge(image, round(h['x']*image.width), round(h['y']*image.height))
            else:
                h['badge'] = badges.get((round(h['x']*image.width),round(h['y']*image.height)))
        ranks = Counter(int(y >= image.height*.39) for _,y in bars[0])
        covered = (slot in enemy_vision.OPENINGS or slot == 'planning') and enemy_vision.banner(image)
        row = dict(_bodies=body_vision.scan(image, bars, covered=covered), _strip=combat_strip(image),
                    _casts=opponent_casts(events, start, end), _augment=augment_patch(image),
                    gear=gear, teams=teams, bars=list(map(len, bars)), traits=panel,
                    badgeCounts=Counter((y >= image.height*.39, badge) for (_,y), badge in badges.items()), ranks=ranks)
        if not gear.get('points'):
            # Older records have racks but lack blank health-bar positions.
            # Preserve indices and only restore after the original models run.
            row['_legacyPoints'] = [dict(team=t,x=round(x/image.width,4),y=round(y/image.height,4))
                                    for t,side in enumerate(bars) for x,y in side[:15]]
        mark_banner(gear.get('points') or row.get('_legacyPoints', ()), covered, image.width/image.height)
        row['_opponents'] = enemy_vision.scan(image, bars, covered)
        if covered:
            row['_openingScene'] = (slot, image.size, bars)
        if slot in enemy_vision.OPENINGS or covered:
            rear = opening_mana.scan(image, bars[1])
            row['_readings'] = opening_mana.snapshot(image, bars[1], rear)
            if retry is None:
                row['_opening'] = rear
                row['_size'] = image.size
        if ((slot in enemy_vision.OPENINGS or slot=='planning') and not view_breaks(group)
                and not group.get('captureGaps') and not group.get('compactShopFrames')
                and not group.get('unreadableFrames')):
            row['_trackable'] = True
            silhouettes.capture(image, row, bars, covered)
            silhouettes.stationary(directory, group, slot, image, bars, row, data, combat_strip)
        import opening_tracks
        row['_scene'] = opening_tracks.remember(group, slot, image, bars, row['_strip'], gear)
        import local_parts
        local_parts.collect(row, image, bars, covered)
        if verified_opening(group, slot):
            import formation_evidence
            row['_formation'] = formation_evidence.observe(image,bars)
            row['_textures'] = [(team,x/image.width,y/image.height,local_parts.crop(image,x,y))
                for team,markers in enumerate(bars) for x,y in markers[:14]
                if not (covered and abs(x-image.width/2)<=.196*image.height and y<.18*image.height)]
        if (not group.get('compactShopFrames') and not view_breaks(group)
                and not group.get('captureGaps') and not group.get('unreadableFrames')
                and (slot in enemy_vision.OPENINGS or slot == 'planning')):
            local_parts.collect_continuity(row, image, bars, covered)
        if retry is None and loading_racks(image, bars[1]):
            return retry_opening(directory, group, roster, events, previous, data, bounds, row, start)
        return row


def locate_rear(row, roster):
    """A single unresolved rear cast can only go on a single compatible empty bar."""
    if not row.get('_readings') or len(row['teams'][1])<3:
        return
    used = [p for k in ('bodyMatches', 'positionMatches') for p in row.get(k, ()) if p['team']]
    racks = [h for h in row['gear']['holders'] if h['team']]
    known = {m.get('unitId',m.get('id')) for m in used+racks}
    ranged = [u['id'] for u in row['teams'][1] if u['id'] not in known and u['id'] in roster
              and (roster[u['id']]['stats'].get('range') or 0)>=4]
    if len(ranged)!=1 or not any(u['id']==ranged[0] and u['source']=='교전 스킬 추정' for u in row['teams'][1]):
        return
    # Unnamed item carriers compete with empty bars too. Treating them as
    # already identified can move the caster onto an unrelated bare tile.
    if any(y<=.16 and enemy_vision.shape_fits(roster[ranged[0]]['stats'], y, f)
           and any(not h.get('unitId') and opening_mana.same_point(h,x,y,row['gear']['aspect'])
                   for h in racks) for x,y,f in row['_readings']):
        return
    free = [(x,y,f) for x,y,f in row['_readings'] if y<=.16 and not any(
        opening_mana.same_point(a,x,y,row['gear']['aspect']) for a in racks+used)]
    if len(free)!=1:
        return
    x,y,f=free[0]
    if enemy_vision.shape_fits(roster[ranged[0]]['stats'], y, f):
        row.setdefault('positionMatches', []).append(dict(team=1,id=ranged[0],x=x,y=y,
            source='후열 잔여 칸·스킬 추정',openingMana=round(100*f)))


def check_adjacent(directory, group, row, data, paused):
    """Look for an extra rack under a banner. Never replace the original position."""
    if (not row.get('_openingScene') or group.get('compactShopFrames') or view_breaks(group)
            or group.get('unreadableFrames') or group.get('captureGaps')):
        return
    slot = combat_slot(group, row['gear']['capture'])
    times = group.get('frameTimes', {})
    if slot not in times:
        return
    tried = set()
    for name in ('opening', 'opening-alt', 'opening-late', 'both-bars'):
        if paused():
            return
        t = times.get(name)
        if t is None or t in tried or not 1 <= t-times[slot] <= 4.65 or len(tried) >= 2:
            continue
        if not reviewed_combat_span(group, slot, name):
            continue
        path = captured(directory, group, name)
        if not path:
            continue
        tried.add(t)
        try:
            with Image.open(path) as im:
                if compact_shop_button(im) or abs(im.width/im.height-row['gear']['aspect']) > .002:
                    continue
                import round_hud
                if round_hud.stage_number(im) not in (None, group['stage']):
                    continue
                bars = board_cues.markers(im, equipment=True)
                if min(map(len,bars)) < 2 or len(bars[1]) <= row['bars'][1]:
                    continue
                gear = gear_evidence.inspect(im, data, 1, bars=bars)
                if not gear:
                    continue
                gear_evidence.recover_opponents(im, gear, bars[1])
                peer = dict(gear=gear, bars=list(map(len,bars)), _strip=combat_strip(im), _augment=augment_patch(im))
                if not same_fight(row, peer):
                    continue
                before = [h for h in row['gear']['holders'] if h['team']]
                extra = [h for h in gear['holders'] if h['team'] and len(finished(h)) >= 2
                         and all(shared(finished(h), finished(a)) < min(2, len(finished(h)))
                                 and (not shared(finished(h), finished(a)) or any(
                                     peer is not h and peer['team'] and
                                     shared(finished(peer), finished(a)) == len(finished(a))
                                     for peer in gear['holders'])) for a in before)]
                if extra:
                    row['_later'] = (name, extra)
                    return
        except (ValueError, OSError, cv2.error):
            continue


def resolve_hidden(row, board, *, final_casts=frozenset()):
    """Keep verified later items separate from opening positions and training labels."""
    later = row.pop('_later', None)
    if not later:
        return
    name, extra = later
    loadouts = [(p['id'], stable_items(p['items'])) for p in board or ()]
    witnesses = final_casts if 1 in row.get('confirmed', ()) else (
        {uid for _, uid in unique_casts(row)} &
        {u['id'] for u in row.get('teams', [[], []])[1] if u.get('source') == '교전 스킬 추정'})
    claimed = {a.get('unitId') for a in row['gear']['holders'] if a.get('team') == 1}
    claimed.update(a['id'] for a in row.get('followup', ()))
    proposals = []
    for h in extra:
        items = finished(h)
        if h.get('team') != 1 or h.get('bannerOverlap') or not 2 <= len(items) <= 3:
            continue
        seen = [m['id'] for m in h['items']]
        pairs = [(uid, gear) for uid, gear in loadouts if shared(items, gear) >= 2]
        exact = [uid for uid, gear in pairs if equipment_fits(seen, gear)]
        if len(exact) == 1:
            proposals.append((exact[0], items))
        elif not exact and len(pairs) == 1 and pairs[0][0] in witnesses:
            # A third slot can change later. A cast cannot break a pair tie
            # or establish its own side from the substituted final team.
            uid, gear = pairs[0]
            proposals.append((uid, list((Counter(items) & Counter(gear)).elements())))
        elif (items == seen and all(.80 <= m['similarity'] <= 1 and not m.get('recovered')
                                   and not m.get('fromResult') for m in h['items'])):
            # Same-fight comparison already verified this strip. No wearer,
            # coordinates or synthetic piece enter the board or its statistics.
            clues = row.setdefault('followupGear', [])
            if len(clues) < 2 and not any(Counter(a['items']) == Counter(items) for a in clues):
                clues.append(dict(frame=name, items=items))
    counts = Counter(uid for uid, _ in proposals)
    for uid, items in proposals:
        if uid in claimed or counts[uid] != 1:
            continue
        row.setdefault('followup', []).append(dict(id=uid, items=items, frame=name))


def repeated_lineup(rows, targets, boards, roster):
    """Resolve identical frontline copies via precise mana and a second fight.
    Add a name once, never infer a unique slot for indistinguishable twins.
    """
    for row, target in zip(rows, targets):
        if target is None or 1 in row.get('confirmed', ()) or not row.get('_readings'):
            continue
        names = {u['id'] for u in row['teams'][1]}
        peers = {u['id'] for other, rival in zip(rows, targets) if rival == target and other is not row
                 for u in other['teams'][1] if u['source']=='교전 스킬 추정'}
        candidates = {p['id'] for p in boards[target] if p['id'] in roster}
        if not names & candidates or not peers or len(names)>=row['bars'][1]:
            continue
        front = [(x,y,f) for x,y,f in row['_readings'] if y>=.18 and f and .2<=f<=.7]
        for i, (x,y,f) in enumerate(front):
            if not any(abs(v-f)<.01 and abs(y-b)<.008 and .03<abs(x-a)<.09 for a,b,v in front[i+1:]):
                continue
            fits = [uid for uid in candidates if (roster[uid]['stats'].get('range') or 9)<=2
                    and abs((opening_mana.expected(roster[uid]['stats']) or 0)-f) < .012]
            if len(fits)==1 and fits[0] in peers and fits[0] not in names and len(names)<row['bars'][1]:
                row['teams'][1].append(dict(id=fits[0],source='같은 전열 마나·재대결 스킬 추정'))
                names.add(fits[0])


def resolve_opening(row, roster, board, boards):
    """Check lane, full opening mana, combat voices and independent equipment clues."""
    casts = Counter(k for _,k in row['_casts'])
    rear = [(x,y,f) for x,y,f in row['_readings'] if y <= .16]
    racks = [h for h in row['gear']['holders'] if h['team']]
    known = {u['id'] for u in row['teams'][1]}
    ranged = [k for k in casts if k in known and k in roster and (roster[k]['stats'].get('range') or 0)>=4]
    for h in racks:
        items = finished(h)
        if h.get('unitId') or not items or h['y'] > .16 or len(items)!=len(set(items)):
            continue
        reads = [f for x,y,f in rear if abs(x-h['x'])<.003 and abs(y-h['y'])<.005]
        if len(reads)!=1 or reads[0] is None:
            continue
        candidates = [k for k in ranged if casts[k]==1 and opening_mana.expected(roster[k]['stats']) is not None
                      and abs(opening_mana.expected(roster[k]['stats'])-reads[0])<=.04]
        if not candidates or len(rear)>len(ranged):
            continue
        source = '후열 스킬·시작 마나 추정'
        pick = None
        if len(rear)==len(ranged)==1 and len(casts)>=2 and len(candidates)==1:
            pick = candidates[0]
        elif len(rear)==len(ranged)==2 and (len(items)>=2 or len(racks)>=3):
            # A specific completed item on a caster that also appears in a result
            # board. Require an independently identified opponent or a second
            # casting unit AND a separate matching item pair in that lineup.
            matches = []
            for team in ([board] if board else boards):
                if not board and (len(set(casts) & {u['id'] for u in team}) < 2
                                  or not any(other is not h and shared(finished(other), stable_items(u['items']))>=2
                                             for other in racks for u in team)):
                    continue
                for u in team:
                    if u['id'] in candidates and shared(items,stable_items(u['items'])) and not any(
                            h2 is not h and shared(finished(h2),stable_items(u['items'])) for h2 in racks):
                        matches.append(u['id'])
            if len(matches)==1:
                pick = matches[0]
                source = '후열 스킬·장비 이력 추정'
        if pick and not any(a.get('unitId')==pick for a in racks):
            h.update(unitId=pick, unitSource=source, openingMana=round(100*reads[0]))


def assign_opening_gear(row, roster, board, boards, final_casts):
    """Do not let the substituted end roster turn an unresolved spell into a wearer."""
    def assign(fight):
        opening_mana.assign(fight, roster)
        if fight.get('_readings') and fight.get('_casts'):
            resolve_opening(fight, roster, board, boards)

    if 1 not in row.get('confirmed', ()):
        return assign(row)
    if not board or not final_casts or not (row.get('_opening') or row.get('_readings')):
        return
    original = row['gear']['holders']

    def propose(casts):
        # Both mana passes write to the racks. Leave existing links intact.
        copies = [h.copy() for h in original]
        assign(dict(row, gear=dict(row['gear'], holders=copies), _casts=casts))
        return copies

    # Removing an unresolved caster must not itself break a tie. Require
    # agreement with the unfiltered pass only when the two sets differ.
    raw = set(row.get('_casts', ()))
    direct = {(actor, uid) for actor, uid in unique_casts(row) if uid in final_casts}
    proposed = propose(direct)
    baseline = propose(raw) if raw != direct else proposed
    loadouts = {p['id']: stable_items(p['items']) for p in board}
    for h, guess, prior in zip(original, proposed, baseline):
        uid = guess.get('unitId')
        if not h['team'] or h.get('unitId') or uid not in final_casts or prior.get('unitId') != uid:
            continue
        # Extra final items and a completed component are compatible. Rolled
        # glove slots cannot justify a permanent item observed on another bar.
        observed = stable_items([m['id'] for m in h['items']])
        if observed and uid in loadouts and equipment_fits(observed, loadouts[uid]):
            h.update(unitId=uid, unitSource=guess['unitSource'], openingMana=guess['openingMana'])


_FRAME_ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, cv2.error)


def _inspect_rounds(directory, match, roster, events, data, paused):
    previous, groups = set(), {}
    bounds = times(match)
    retries = 2
    for g in match['groups']:
        if paused():
            return None
        try:
            row = inspect_group(directory, g, roster, events, previous, data, bounds)
        except _FRAME_ERRORS as exc:
            if not retries or not temporary_frame_read_error(exc):
                continue
            # Resolve this exact observation before advancing previous.
            # Replaying the whole match would also repeat every model pass.
            retries -= 1
            if paused():
                return None
            try:
                row = inspect_group(directory, g, roster, events, previous, data, bounds)
            except _FRAME_ERRORS:
                continue
        if not row:
            continue
        if paused():
            return None
        # Optional follow-up frames can add evidence but must never erase
        # a valid opening board, or the other fights, if a crop is malformed.
        try:
            check_adjacent(directory, g, row, data, paused)
        except _FRAME_ERRORS:
            row.pop('_later', None)
        if paused():
            return None
        try:
            enemy_vision.supplement(directory, g, row, captured, combat_strip)
        except _FRAME_ERRORS:
            row.pop('_uncovered', None)
            row.pop('_openingScene', None)
        previous = {u['id'] for u in row['teams'][0]}
        row.update(index=g['index'], stage=g['stage'])
        groups[str(g['index'])] = row
    return groups


def analyze(directory, match, data, logs, boards=None, paused=lambda: False, study=None):
    if not match.get('ended') or match.get('status', 'complete') != 'complete':
        return {}
    library_meta = library()[0]
    if data['dataVersion'] != library_meta['version'] or data['set'] != library_meta['set']:
        return {}
    roster = {u['id']:u for u in data['units']}
    events = audio_events(logs, match, roster)
    groups = _inspect_rounds(directory, match, roster, events, data, paused)
    if groups is None or paused():
        return {}
    # An interrupted capture can end several fights before the logged result.
    eligible_last = bool(groups and not match.get('recoveredEnd')
                         and str(match['groups'][-1]['index']) == next(reversed(groups)))
    # Keep the actor IDs local to reconciliation. The final pass only needs counts.
    cast_counts = {key: Counter(uid for _, uid in r['_casts']) for key, r in groups.items()}
    tracks = {}
    linked = {}
    end_boards = result_boards(logs, match, data) if boards is None else boards
    final = reconcile(groups, end_boards, roster, timeline=match['groups'],
                      eligible_last=eligible_last, tracks=tracks, paused=paused, linked=linked)
    if paused():
        return {}
    samples = body_vision.load(catalog.DATA_DIR / 'body-library.json', data, roster)
    body_vision.identify(groups, samples, paused)
    if paused():
        return {}
    opponents = body_vision.load(catalog.DATA_DIR / 'opponent-library.json', data, roster, enemy_vision.DIM)
    extra = body_vision.load(catalog.DATA_DIR / 'opponent-extra.json', data, roster, enemy_vision.DIM)
    gallery = (opponents + extra)[:body_vision.MAX_REFERENCES]
    enemy_vision.identify(groups, gallery, paused)
    if paused():
        return {}
    track_opponents(groups, tracks, paused)
    if paused():
        return {}
    enemy_vision.complete_openings(groups, cast_counts, roster, gallery, paused)
    import pose_classifier

    def check_openings():
        verify_rematches(groups, tracks, roster, paused)
        model = pose_classifier.load(data.get('set'), data.get('dataVersion')).get('enemy')
        paired_openings(groups, tracks, roster, cast_counts, model, paused)

    pose_classifier.complete(groups, roster, data, paused, before_hints=check_openings)
    for row in groups.values():
        locate_rear(row, roster)
    silhouettes.complete(groups, linked, cast_counts, roster, data, paused, equipment_fits)
    if paused():
        return {}
    # Finish all cross-round evidence before adding local visual estimates.
    shared_caster_hints(groups, tracks, cast_counts, roster, paused)
    import opponent_ai
    opponent_ai.complete(groups, cast_counts, roster, data, paused)
    import track_ai
    track_ai.complete(directory, match, groups, cast_counts, roster, data, paused, captured, combat_strip)
    import local_parts
    local_parts.complete(groups, data, roster, paused)
    for row in groups.values():
        if '_legacyPoints' in row:
            row['gear']['points'] = row.pop('_legacyPoints')
    # Freeze witnesses before any last-pass inferences can feed each other.
    witnesses = local_parts.texture_samples(groups, roster, paused)
    local_parts.continuity(groups, data, roster, paused)
    local_parts.match_textures(groups, witnesses, paused)
    local_parts.verify_opponent_shapes(groups, witnesses[1], paused)
    import formation_evidence
    import formation_model
    model = formation_model.load(data.get('set'), data.get('dataVersion'))
    context = {}
    formation_evidence.complete(groups, roster, tracks, paused, model, context)
    if paused():
        return {}
    if study is not None:
        try:
            import appearance_study
            study.extend(appearance_study.select(match, groups, data, paused))
        except Exception:
            study.clear()  # Optional research must never block the primary review.
    textures = {k:r['_textures'] for k,r in groups.items() if r.get('_textures')}
    gauges = {k:r['_formation'] for k,r in groups.items() if r.get('_formation')}
    readings = {k:(r['gear'].get('capture'), r['_readings']) for k,r in groups.items()
                if k in gauges and r.get('_readings')}
    for row in groups.values():
        for field in ('_partial', '_gauges', '_trackable', '_stationary',
                      '_readings', '_opponents', '_uncovered', '_bodies', '_scene', '_parts', '_coveredParts',
                      '_continuity', '_textures', '_formation'):
            row.pop(field, None)
    if paused():
        return {}
    import round_augments
    round_augments.attach(directory, match, groups, data, paused)
    import lineup_review
    result = dict(groups=groups, version=data['dataVersion'], patch=data['patchAtSync'], final=final)
    opponents = [b for b in end_boards if b != final['own']] if final and final.get('own') else []
    # The two passes share transient references. Let the first pass select
    # independent openings before either side can supply an appearance vote.
    observations = (textures, data, context, gauges)
    result = lineup_review.enrich(match, result, roster, paused, opponents, defer=True,
                                  observations=observations)
    if result.get('lineupRevision') and not match.get('recoveredEnd'):
        result = lineup_review.enrich(match, result, roster, paused, observations=observations)
    display_opening_mana(match, result, gauges, readings)
    return result


def display_opening_mana(match, result, gauges, readings):
    """Keep a measured percentage only after the last vote and study selection."""
    import local_parts
    if match.get('recoveredEnd') or not match.get('ended') or match.get('status') != 'complete':
        return
    for group in match.get('groups', ()):
        try:
            key = str(group['index'])
            if key not in readings or group.get('error') or group.get('reviewFailed'):
                continue
            number, samples = readings[key]
            row = result['groups'][key]
            gear = row['gear']
            slot = combat_slot(group, number)
            if (row['index'] != group['index'] or row['stage'] != group['stage']
                    or gear['capture'] != number or type(number) is not int
                    or slot not in ('before-bars', 'both-bars', 'opening', 'opening-alt')
                    or not verified_opening(group, slot)):
                continue
            observed = dict(row, _readings=samples)
            for h in gear['holders']:
                if h['team'] != 1 or 'openingMana' in h or not h.get('items'):
                    continue
                names, racks, points, invalid = local_parts.landmarks(row,h['x'],h['y'])
                if (invalid or names or len(racks)!=1 or len(points)!=1 or
                        (points[0]['x'],points[0]['y']) != (h['x'],h['y'])):
                    continue
                if any(m.get('capture',number)!=number or m.get('opening') is False or
                       any(m.get(f) for f in ('frame','later','bannerOverlap','manual','manualName',
                                             'manualGear','manualStars','unitId','gearConfirmed','fromResult'))
                       for m in (h,points[0],*h['items'])):
                    continue
                values = [v for team,x,y,v in gauges[key] if team==1 and
                          opening_mana.same_point(h,x,y,gear['aspect'])]
                fill = reading(observed,h)
                if (len(values)!=1 or any(type(v) not in (float,int) or not 0<=v<=1 for v in (values[0],fill))
                        or values[0]!=fill):
                    continue
                percent = round(100*fill)
                if (h.get('comparison') or {}).get('currentMana',percent)==percent:
                    h['openingMana'] = percent
        except (KeyError, TypeError, IndexError, AttributeError, ValueError, OverflowError):
            continue  # A malformed optional diagnostic cannot block the review.


def clean_boards(players, data):
    """Keep only the public end-board fields used for matching, never account fields."""
    if not isinstance(players, list) or not 2 <= len(players) <= 8:
        return []
    units = {u['id'] for u in data['units']}
    items = {i['id'] for i in json.loads(armory.BUNDLED.read_bytes())['items']}
    result = []
    for participant in players:
        team = []
        pieces = participant.get('boardPieces') or []
        for piece in pieces[:16]:
            names = [piece.get(k, '') for k in ('championName', 'endOfGameAlias')]
            uid = next((ALIASES.get(n, n) for n in names if ALIASES.get(n, n) in units), None)
            if uid:
                stars = piece.get('starLevel')
                equipment = [k for k in piece.get('itemNames', []) if k in items][:3]
                team.append(dict(id=uid, stars=stars if stars in (1, 2, 3, 4) else None,
                                 items=equipment, source='경기 결과'))
        if team:
            result.append(team)
    return result


def result_boards(logs, match, data):
    # A later game replaces this file. Reject ties to the wrong session.
    if match.get('recoveredEnd'):
        return []
    start, end = times(match)
    file = logs/'TFTEoGStats.json'
    try:
        meta = file.stat()
        if meta.st_size > 512000 or not max(start, end-100) <= meta.st_mtime <= end+12:
            return []
        stats = json.loads(file.read_bytes())['statsBlock']
        # TFT replaces one shared result file. Discard a read across a
        # replacement, even if the new file has a similar game duration.
        after = file.stat()
        if (meta.st_ino, meta.st_mtime_ns, meta.st_size) != (after.st_ino, after.st_mtime_ns, after.st_size):
            return []
        seconds = stats.get('gameLengthSeconds')
        # Compare a late recording to the whole game, never to both windows.
        # Keep event filters anchored to the first captured frame.
        delay = capture_delay_seconds(match)
        tolerance = min(230, delay / 2) if delay else 230
        if (type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0
                or end <= start or abs(seconds - (end-start+delay)) > tolerance):
            return []
        return clean_boards(stats['players'], data)
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        return []


@lru_cache(maxsize=1)
def recipes():
    return {i['id']: i.get('recipe', []) for i in json.loads(armory.BUNDLED.read_bytes())['items']}


def equipment_fits(observed, final):
    remaining = list(final)
    loose = []
    for item in observed:
        if item in remaining:
            remaining.remove(item)
        else:
            loose.append(item)
    # A component might have been completed later. Never excuse a conflicting
    # completed item, even if the other two slots happen to match.
    return (not loose or len(loose) == 1 and loose[0].startswith('DA_Component_') and
            any(loose[0] in recipes().get(i, []) for i in remaining))


def shared(a, b):
    return sum((Counter(a) & Counter(b)).values())


def augment_patch(image):
    """First visible opponent augment. A shared augment alone never links two fights."""
    scale = image.height/804
    cx = image.width/2
    part = image.crop((cx+202*scale, 191*scale, cx+400*scale, 237*scale))
    gray = np.asarray(part.resize((198, 46)).convert('L'))
    candidate, best = None, 24
    for y in range(6, 13):
        for x in range(54, 108):
            patch = gray[y:y+28, x:x+28]
            if patch.mean() > 89 or patch.std() < 28:
                continue
            edge = np.concatenate((patch[:, :2].ravel(), patch[:2].ravel(),
                                   patch[-2:].ravel(), patch[:, -2:].ravel()))
            outer = (gray[y:y+28, x-3:x].mean()+gray[y-3:y, x:x+28].mean()+
                     gray[y+28:y+31, x:x+28].mean())/3
            if outer-edge.mean() > best:
                best, candidate = outer-edge.mean(), patch
    return candidate


def opponent_casts(events, start, end):
    _, _, _, opponents = _combat_actors(events, start, end)
    return opponents


GLOVES = gear_evidence.GLOVES
CACHE_REVISION = 43


def stable_items(items):
    # The two rolled slots change at each combat. Keep them on screen but
    # never use them to identify either a player or the holder.
    return [k for k in items if k in GLOVES][:1] or items


def evidence(h):
    # Detect the glove before removing reconstructed slots, or its rolls
    # would become positive evidence when the glove itself was obscured.
    return [m['id'] for m in gear_evidence.permanent(h['items'])
            if not m.get('recovered') and not m.get('fromResult') and .76 <= m['similarity'] <= 1]


def board_candidates(h, board, keys, minimum):
    """A faint icon may veto a conflict but cannot resolve a tie on its own."""
    if len(keys) < minimum:
        return []
    visible = stable_items([m['id'] for m in h['items']])
    matches = []
    for piece in board:
        target = stable_items(piece['items'])
        if shared(keys, target) >= minimum and equipment_fits(keys, target):
            matches.append(piece)
    if len(visible) == len(keys):
        return matches
    if len(matches) == 1 and equipment_fits(visible, stable_items(matches[0]['items'])):
        return matches
    return []


def unique_casts(row):
    """A second copy of a champion makes its caster ambiguous for tracking."""
    casts = set(row.get('_casts', ()))
    counts = Counter(uid for _, uid in casts)
    return {(actor, uid) for actor, uid in casts if counts[uid] == 1}


def rematch(left, right):
    if left is right or (left.get('stage') and left['stage'] == right.get('stage')):
        return False
    a, b = left.get('_augment'), right.get('_augment')
    crest = (a is not None and b is not None and
             cv2.matchTemplate(a, b[3:-3, 3:-3], cv2.TM_CCOEFF_NORMED).max() >= .86)
    actors = unique_casts(left) & unique_casts(right)
    items = [[k for h in row['gear']['holders'] if h['team'] for k in evidence(h)]
             for row in (left, right)]
    common = len(set(items[0]) & set(items[1]))
    return bool(len(actors) >= 2 or (actors and (common or crest)) or (crest and common >= 2))


def independent_fights(rows, timeline=None):
    """Return positions that can corroborate a different fight, in capture order.

    After a long HUD gap an old round can reappear under a new index. Keep
    both views for their own reviews, but don't choose a winner between two
    conflicting readings. Missing intervals and skipped stages are fine.
    """
    if timeline is not None:
        # An unreadable or scouted duplicate can be absent from analyzed rows.
        repeated = isolated_jump(timeline)
        if repeated:
            timeline = [g for g in timeline if g.get('stage') != repeated]
        allowed = {(timeline[i]['index'], timeline[i]['stage']) for i in independent_fights(timeline)}
        return {i for i, row in enumerate(rows) if (row.get('index'), row.get('stage')) in allowed}
    valid = set()
    keys = []
    for i, row in enumerate(rows):
        index, stage = row.get('index'), row.get('stage')
        if (type(index) is int and index > 0 and isinstance(stage, str)
                and re.fullmatch('[2-9]-[12356]', stage)):
            keys.append((i, index, int(stage[0])*10 + int(stage[2])))
    # Two passes exclude both ends of a tie or inversion, not just the later one.
    last_index = last_round = 0
    for i, index, number in keys:
        if index > last_index and number > last_round:
            valid.add(i)
        last_index, last_round = max(last_index, index), max(last_round, number)
    next_index = next_round = math.inf
    for i, index, number in reversed(keys):
        if index >= next_index or number >= next_round:
            valid.discard(i)
        next_index, next_round = min(next_index, index), min(next_round, number)
    return valid


def rival_boards(rows, boards, own, *, independent=None):
    """Associate only with independently resolved fights. Never propagate guesses."""
    direct = [match_board(r, 1, boards, own) if own is not None else None for r in rows]
    if own is not None:
        direct = [target if target is not None else exact_loadout(row, boards, own)
                  for row, target in zip(rows, direct)]
    resolved = direct.copy()
    if independent is None:
        independent = independent_fights(rows)
    for j, row in enumerate(rows):
        if direct[j] is not None or j not in independent:
            continue
        candidates = set()
        for k, (other, target) in enumerate(zip(rows, direct)):
            if k not in independent or target is None or not rematch(row, other):
                continue
            hits, items, pairs = overlap(row, 1, boards[target])
            if (hits and items) or pairs or items >= 3:
                candidates.add(target)
        if len(candidates) == 1:
            resolved[j] = candidates.pop()
    return resolved


def finished(h):
    return [k for k in evidence(h) if k not in GLOVES and not k.startswith('DA_Component_')]


def exact_loadout(row, boards, excluded):
    # Three intact items on one bar, corroborated by a different caster and
    # another rack. Do not count scattered matches as a complete loadout.
    racks = [finished(h) for h in row['gear']['holders'] if h['team']]
    casts = {uid for _, uid in row.get('_casts', ())} & {u['id'] for u in row['teams'][1]}
    if not casts or not any(len(r) == 3 for r in racks):
        return None
    matches = []
    for i, board in enumerate(boards):
        if i == excluded:
            continue
        for piece in board:
            items = stable_items(piece['items'])
            if len(items) != 3 or not any(Counter(items) == Counter(r) for r in racks):
                continue
            matches.append((i, piece))
    if len(matches) != 1:
        return None
    i, piece = matches[0]
    others = [p for p in boards[i] if p is not piece]
    if not casts.intersection(p['id'] for p in others):
        return None
    if any(Counter(r) != Counter(piece['items']) and shared(r, stable_items(p['items'])) >= 2
           for r in racks for p in others):
        return i


def restore_casts(rows, targets, boards, *, final_casts=frozenset(), independent=None):
    # Collect from original spell observations only. Never chain guesses.
    proposals = []
    if independent is None:
        independent = independent_fights(rows)
    unique = [unique_casts(row) if i in independent else set() for i, row in enumerate(rows)]
    for row, target, actors in zip(rows, targets, unique):
        if 1 in row.get('confirmed', ()):
            continue
        seen = {u['id'] for team in row['teams'] for u in team}
        missing = set()
        for actor, uid in actors:
            if uid in seen or (target is not None and not any(u['id'] == uid for u in boards[target])):
                continue
            for other, rival, witnesses in zip(rows, targets, unique):
                if (not row.get('stage') or not other.get('stage') or row['stage'] == other['stage']
                        or (actor, uid) not in witnesses
                        or (target is not None and rival is not None and target != rival)):
                    continue
                direct = (uid in final_casts if other is rows[-1] and 1 in other.get('confirmed', ())
                          else any(u['id'] == uid and u.get('source') == '교전 스킬 추정'
                                   for u in other['teams'][1]))
                if (direct and rematch(row, other) and any(
                            set(finished(h)) & set(finished(a))
                            for h in row['gear']['holders'] if h['team']
                            for a in other['gear']['holders'] if a['team'])):
                    missing.add(uid)
                    break
        if missing and len(missing) + len(row['teams'][1]) <= row['bars'][1]:
            proposals.append((row, missing))
    for row, missing in proposals:
        row['teams'][1].extend(dict(id=uid, source='재대결 스킬·장비 추정') for uid in sorted(missing))


def trace_backline(rows, targets, roster, *, independent=None):
    """
    Without a final board, require three independent opening observations.
    One fight must isolate a single backline bar and a single ranged caster.
    """
    tracks = {}
    if independent is None:
        independent = independent_fights(rows)
    for i, (row, target) in enumerate(zip(rows, targets)):
        slots = row.get('_opening')
        if i not in independent or target is not None or not slots or not row.get('_size'):
            continue
        casters = [(actor, uid) for actor, uid in row.get('_casts', ())
                   if (roster.get(uid, {}).get('stats', {}).get('range') or 0) >= 4]
        if len(casters) != 1:
            continue
        actor, uid = casters[0]
        # Mirror champions are possible. opponent_casts already excludes the
        # owned actor, and the track key below includes the enemy actor ID.
        if not any(u['id'] == uid for u in row['teams'][1]):
            continue
        enemies = [h for h in row['gear']['holders'] if h['team']]
        racks = [h for h in enemies if h['y'] <= .16]
        if len(racks) != 1 or any(h.get('unitId') == uid for h in enemies):
            continue
        h = racks[0]
        stats = roster[uid]['stats']
        expected = opening_mana.expected(stats)
        if h.get('unitId') or not finished(h) or expected is None:
            continue
        width, height = row['_size']
        values = [v for x, y, v in slots if abs(x-width*h['x']) <= 2 and abs(y-height*h['y']) <= 2]
        if len(values) != 1 or values[0] is None or abs(values[0]-expected) > .045:
            continue
        # A second matching or unreadable gauge can be the caster instead.
        if sum(v is None or abs(v-expected) <= .045 for _, _, v in slots) != 1:
            continue
        unique = set(finished(h))
        for other in enemies:
            if other is not h:
                unique.difference_update(m['id'] for m in other['items'])
        tracks.setdefault((actor, uid), []).append((row, h, unique))
    for (_, uid), track in tracks.items():
        if len(track) < 3 or not set.intersection(*(keys for _, _, keys in track)):
            continue
        isolated = [(r, h) for r, h, _ in track if len(r['_opening']) == 1 and
                    any(u['id'] == uid and u.get('source') == '교전 스킬 추정' for u in r['teams'][1])]
        if not isolated:
            continue
        origin, anchor = isolated[0]
        ranks = [h['badge'] for _, h, _ in track if h.get('badge')]
        if ranks != sorted(ranks) or any(abs(h['x']-anchor['x']) > .012 or abs(h['y']-anchor['y']) > .018
                                         for _, h, _ in track):
            continue
        if any(not consistent_racks(h, a) for _, h, _ in track for _, a, _ in track):
            continue
        other = [(visual_match(h, anchor), r, h) for r, h, _ in track if r is not origin]
        score, witness, match = max(other, key=lambda entry: entry[0])
        if score < .58 or min(entry[0] for entry in other) < .35:
            continue
        for row, h, _ in track:
            h.update(unitId=uid, unitSource='반복 스킬·시작 마나·배치 추정')
            source, rack = (witness, match) if row is origin else (origin, anchor)
            attach_witness(h, source, rack)


def bind_rival(row, board, *, final_casts=frozenset()):
    """Names require a cast or multiple independent item clusters in this fight."""
    team = row['teams'][1]
    names = {e['id'] for e in team}
    # A confirmed end roster describes who was there. It cannot establish
    # that a particular champion cast or broke a tie between two item strips.
    witnesses = (final_casts if 1 in row.get('confirmed', ()) else
                 {uid for _, uid in unique_casts(row)} & names if '_casts' in row else names.copy())
    hits, n, pairs = overlap(row, 1, board)
    strong = (pairs >= 2 and n >= 5) or (pairs and hits >= 2 and n >= 3)
    allies = {e['id'] for e in row['teams'][0]}
    # A champion may fit our trait panel but belong to the opponent instead.
    for uid in sorted({k for _, k in row.get('_casts', ())} - names - allies):
        if strong and any(p['id'] == uid for p in board) and len(team) < row['bars'][1]:
            team.append(dict(id=uid, source='교전 스킬·상대 덱 대조'))
            names.add(uid)
    holders = [h for h in row['gear']['holders'] if h['team']]
    choices = {}
    for j, h in enumerate(holders):
        keys = evidence(h)
        if not keys:
            continue
        matches = board_candidates(h, board, keys, 1)
        if len(matches) > 1:
            # A second tank may share the same pair. Only let an independently
            # observed cast break the tie when the entire loadout also matches.
            exact = [p for p in matches if Counter(keys) == Counter(p['items']) and p['id'] in witnesses]
            if len(exact) == 1 and len(keys) >= 2 and strong:
                matches = exact
        if len(matches) != 1:
            continue
        piece = matches[0]
        uid = piece['id']
        common = shared(keys, piece['items'])
        if uid not in names and common == 2 and any(
                other is not h and shared(evidence(other), piece['items']) >= 2 for other in holders):
            continue
        if common >= 2 and (uid in names or strong or hits >= 2 or
                            (common == 3 and hits and n >= 5 and len(finished(h)) == 3)):
            choices[j] = uid, '교전 장비·결과 대조'
        elif keys[0] in GLOVES and strong and len(h['items']) == 3:
            choices[j] = uid, '도적의 장갑·상대 덱 추정'
        elif common == 1 and uid in witnesses and strong:
            key = next(k for k in keys if k in piece['items'])
            if (not key.startswith('DA_Component_')
                    and any(m['id'] == key and .82 <= m['similarity'] <= 1
                            and not m.get('recovered') and not m.get('fromResult') for m in h['items'])
                    and sum(key in evidence(other) for other in holders) == 1):
                choices[j] = uid, '교전 스킬·장비 추정'
    for j, (uid, source) in choices.items():
        if sum(k == uid for k, _ in choices.values()) != 1:
            continue
        if uid not in names:
            if len(team) >= row['bars'][1]:
                continue
            team.append(dict(id=uid, source=source))
            names.add(uid)
        holders[j].update(unitId=uid, unitSource=source)


def corroborate_gloves(rows, targets):
    """A unique glove at game end may have moved. Verify its wearer separately."""
    proposals = []
    for r, target in zip(rows, targets):
        for h in r['gear']['holders']:
            if h.get('unitSource') != '도적의 장갑·상대 덱 추정':
                continue
            uid = h['unitId']
            # A current cast or independently identified roster entry suffices.
            if any(u['id'] == uid and u.get('source') != h['unitSource'] for u in r['teams'][1]):
                continue
            witness = None
            for other, rival in zip(rows, targets):
                if r is other or target is None or target != rival or not rematch(r, other):
                    continue
                matches = [k for k in other['gear']['holders'] if k['team'] and k.get('unitId') == uid
                           and evidence(h) == evidence(k) and abs(h['y']-k['y']) <= .045
                           and visual_match(h, k) >= .80]
                if len(matches) == 1:
                    witness = other, matches[0]
                    break
            proposals.append((r, h, uid, witness))
    for row, h, uid, witness in proposals:
        if witness:
            other, anchor = witness
            attach_witness(h, other, anchor)
            h['unitSource'] = '재대결 외형·도적의 장갑 추정'
        else:
            row['teams'][1] = [u for u in row['teams'][1] if u['id'] != uid or u.get('source') != h['unitSource']]
            h.pop('unitSource')
            h.pop('unitId')


def witness_point(row, anchor):
    return dict(index=row['index'], stage=row['stage'], capture=row['gear']['capture'],
                aspect=row['gear']['aspect'], x=anchor['x'], y=anchor['y'])


def attach_witness(holder, row, anchor):
    if 'index' in row:
        holder['witness'] = witness_point(row, anchor)


def revisit_opponents(rows, targets, boards):
    links = []
    for row, target in zip(rows, targets):
        if target is None:
            continue
        known = {u['id'] for u in row['teams'][1]}
        occupied = {h.get('unitId') for h in row['gear']['holders'] if h['team']}
        choices, witnesses = {}, {}
        for j, h in enumerate(row['gear']['holders']):
            if not h['team'] or h.get('unitId') or '_patch' not in h:
                continue
            items = evidence(h)
            if not items or items[0] in GLOVES or not any(not k.startswith('DA_Component_') for k in items):
                continue
            # A spare component can move. To allow a different last slot require
            # two intact equipment matches plus an independent visual match.
            visible = stable_items([m['id'] for m in h['items']])
            complete = [k for k in visible if not k.startswith('DA_Component_')]
            final = [p for p in boards[target] if equipment_fits(complete, stable_items(p['items']))]
            if len(final) != 1 or final[0]['id'] in occupied:
                continue
            uid = final[0]['id']
            changed = not equipment_fits(visible, stable_items(final[0]['items']))
            if sum(bool(set(evidence(o)) & set(complete)) for o in row['gear']['holders'] if o['team']) != 1:
                continue
            votes = []
            for other, rival in zip(rows, targets):
                if other is row or rival != target or not rematch(row, other):
                    continue
                for anchor in other['gear']['holders']:
                    if (not anchor['team'] or anchor.get('unitId') != uid or '_patch' not in anchor
                            or not shared(complete, evidence(anchor))):
                        continue
                    if not consistent_racks(h, anchor):
                        # A different completed item may indicate a transfer.
                        fixed = [k for k in evidence(anchor) if not k.startswith('DA_Component_')]
                        if not (equipment_fits(complete, fixed) or equipment_fits(fixed, complete)):
                            continue
                    similarity = visual_match(h, anchor)
                    same_rank = h.get('badge') and h['badge'] == anchor.get('badge')
                    aligned = abs(h['y']-anchor['y']) <= .052
                    same_column = abs(h['x']-anchor['x'])*row['gear'].get('aspect', 2) < .043
                    unique = unique_casts(other)
                    repeat_cast = any(k == uid for _, k in unique_casts(row) & unique)
                    # An animation can hide a portrait. Require independent
                    # same-tile witnesses, each with a direct spell observation.
                    if (not changed and aligned and same_column and uid in {u for _, u in unique}
                            and anchor.get('unitSource') in ('교전 장비·결과 대조', '교전 스킬·장비 추정')
                            and shared(finished(h), finished(anchor))):
                        votes.append((similarity, other, anchor))
                    if changed:
                        if (shared(complete, evidence(anchor)) >= 2 and same_rank and aligned
                                and similarity >= .70):
                            choices[j] = uid
                            witnesses[j] = other, anchor
                    elif ((aligned and (similarity > .75 or (same_column and (uid in known or same_rank))))
                          or (repeat_cast and same_column and similarity >= .68)):
                        choices[j] = uid
                        witnesses[j] = other, anchor
            if votes:
                score, origin, anchor = max(votes, key=lambda vote: vote[0])
                # With just one witness also require a unique finished pair
                # and an independently identified shared caster in this fight.
                casters = {k for _, k in row.get('_casts', ())} & {p['id'] for p in boards[target]}
                if ((len({v[1].get('stage') for v in votes if v[1].get('stage')}) >= 2 and score >= .55)
                        or (len(finished(h)) >= 2 and casters & known and len(casters) >= 2)):
                    choices[j] = uid
                    witnesses[j] = origin, anchor
        for j, uid in choices.items():
            if list(choices.values()).count(uid) == 1:
                links.append((row, j, uid, *witnesses[j]))
    for row, j, uid, other, anchor in links:
        team = row['teams'][1]
        source = '재대결 장비·배치 추정'
        if not any(e['id'] == uid for e in team):
            if len(team) >= row['bars'][1]:
                continue
            team.append(dict(id=uid, source=source))
        holder = row['gear']['holders'][j]
        holder.update(unitId=uid, unitSource=source)
        attach_witness(holder, other, anchor)


def overlap(row, side, board):
    ids = {u['id'] for u in board}
    spells = {u['id'] for u in row['teams'][side]}
    hits = len(ids & spells)
    pieces = [stable_items(u['items']) for u in board if u['items']]
    clusters = [evidence(h) for h in row['gear']['holders'] if h['team'] == side]
    n = shared([it for group in clusters for it in group], [it for group in pieces for it in group])
    # Two similar racks on screen cannot both count for one end-board piece.
    match_sets = [[i for i, target in enumerate(pieces) if shared(group, target) >= 2]
                  for group in clusters]
    counts = Counter(i for matches in match_sets for i in matches)
    pairs = sum(len(matches) == 1 and counts[matches[0]] == 1 for matches in match_sets)
    return hits, n, pairs


def match_board(row, side, boards, excluded=None):
    results = []
    for i, board in enumerate(boards):
        if i == excluded:
            continue
        hits, items, pairs = overlap(row, side, board)
        score = hits*3 + items + 3*pairs
        results.append((score, i, hits, items, pairs))
    if not results:
        return None
    results.sort(reverse=True)
    score, i, hits, items, pairs = results[0]
    if len(results) > 1 and score-results[1][0] < 4:
        return None
    if (hits >= 2 and items >= 2 and pairs) or (hits >= 3 and items >= 3) or (pairs >= 2 and items >= 5):
        return i
    return None


def star_badge(image, x, y):
    # The badge is immediately to the left of a full health bar.
    size = image.height/804
    badge = image.crop((x-40*size, y-3*size, x-26*size, y+9*size)).resize((14, 12))
    r, g, b = np.asarray(badge, dtype=np.int16).transpose(2, 0, 1)
    if ((b > 135) & (g > 114) & (r > 82) & (b > r + 8)).sum() >= 23:
        return 2
    if ((r > 178) & (g > 148) & (r > b+50) & (g > b+38)).sum() >= 12:
        return 3


def bind_equipment(row, side, roster, board=None, previous=(), *, final_casts=frozenset()):
    """Only bind a name to a specific bar with discriminating evidence."""
    if side:
        if board:
            bind_rival(row, board, final_casts=final_casts)
        return
    entries = row['teams'][side]
    names = {u['id'] for u in entries}
    holders = [h for h in row['gear']['holders'] if h['team'] == side]
    choices = {}
    for j, h in enumerate(holders):
        items = evidence(h)
        matches = board_candidates(h, board or (), items, 2)
        if len(matches) == 1 and matches[0]['id'] in names:
            choices[j] = matches[0]['id'], '결과 장비 대조'
            continue
        # Require the item pair, location and a compatible lineup on both sides of the transition.
        links = [p for p in previous if p.get('unitId') in names and p['team'] == side
                 and shared(items, evidence(p)) >= 2 and h['back'] == p['back']
                 and consistent_racks(h, p) and p.get('unitSource') != '직전 교전 장비·위치'
                 and abs(h['x']-p['x']) < .025 and abs(h['y']-p['y']) < .035]
        if len(links) == 1:
            choices[j] = links[0]['unitId'], '직전 교전 장비·위치'
            continue
        if abs(len(entries)-row['bars'][side]) > 1 or len(entries) < 2:
            continue
        eligible = [u for u in entries if (roster[u['id']]['stats']['range'] > 2) == h['back']]
        if h.get('badge'):
            same = [u for u in eligible if u.get('stars') == h['badge']]
            if len(same) == 1 and row['badgeCounts'].get((h['back'], h['badge'])) == 1:
                choices[j] = same[0]['id'], '성급·사거리 추정'
                continue
        if len(entries) == row['bars'][side] and len(eligible) == 1 and row['ranks'][int(h['back'])] == 1:
            choices[j] = eligible[0]['id'], '사거리·위치 추정'
    for j, (unit, source) in choices.items():
        if sum(other == unit for other, _ in choices.values()) == 1:
            holders[j].update(unitId=unit, unitSource=source)
            if unit not in names:
                entries.append(dict(id=unit, source=source))


TRACK_SOURCE = '재대결 기물 추적'


def track_pairs(rows, targets, paused=lambda: False, *, independent=None):
    '''Snapshot only independently supported matches before removing spell data.'''
    links = {}
    unique = [unique_casts(r) for r in rows]
    if independent is None:
        independent = independent_fights(rows)
    inventory = [{k for h in r['gear']['holders'] if h['team'] for k in finished(h)} for r in rows]
    for i, row in enumerate(rows):
        if paused():
            return {}
        for j in range(i+1, min(len(rows), i+13)):
            other = rows[j]
            if i not in independent or j not in independent:
                continue
            left, right = targets[i], targets[j]
            both = left is not None and right is not None
            if both and left != right:
                continue
            actors = unique[i] & unique[j]
            if not actors and not both:
                continue
            common = len(inventory[i] & inventory[j])
            if not common or not (actors or common >= 2 and both):
                continue
            if not rematch(row, other):
                continue
            for current, origin in ((i, j), (j, i)):
                links.setdefault(current, []).append((origin, {u for _, u in actors}, both, common))
    return links


def track_opponents(groups, links, paused):
    '''Vote once per distinct fight. Do not propagate a tracked label.'''
    rows = list(groups.values())
    proposals = []
    for i, rivals in links.items():
        if paused():
            return
        row = rows[i]
        team = row['teams'][1]
        known = {u['id'] for u in team}
        racks = [h for h in row['gear']['holders'] if h['team']]
        used = {h.get('unitId') for h in racks}
        choices = []
        for h in racks:
            items = set(finished(h))
            if h.get('unitId') or not items or any(items <= set(finished(o)) for o in racks if o is not h):
                continue
            if any(m['team'] and not m.get('frame') and abs(h['x']-m['x']) < .006 and
                   abs(h['y']-m['y']) < .006 for m in row.get('bodyMatches', ())):
                continue
            votes = {}
            for j, actors, same_board, common in rivals:
                source = rows[j]
                candidates = [a for a in source['gear']['holders'] if a['team'] and
                              items & set(finished(a)) and consistent_racks(h, a)]
                if len(candidates) != 1:
                    continue
                anchor = candidates[0]
                uid = anchor.get('unitId')
                if not uid or uid in used or (common < 2 and uid not in actors):
                    continue
                if abs(h['x']-anchor['x'])*row['gear']['aspect'] > .04 or abs(h['y']-anchor['y']) > .04:
                    continue
                if h.get('badge') and anchor.get('badge') and (h['badge']-anchor['badge'])*(i-j) < 0:
                    continue
                shared_pair = len(items & set(finished(anchor))) >= 2
                direct = anchor.get('unitSource') in body_vision.DIRECT
                visual = anchor.get('unitSource') == body_vision.SOURCE
                if not (direct or visual or same_board and anchor.get('unitSource') == '재대결 장비·배치 추정'):
                    continue
                current_cast = any(u['id'] == uid and u.get('source') == '교전 스킬 추정' for u in team)
                strong = (uid in actors or uid in known and shared_pair or
                          current_cast and bool(actors) and common >= 2) and (visual or direct)
                votes.setdefault(uid, []).append((strong, shared_pair, same_board, direct, j, anchor))
            if len(votes) != 1:
                continue
            uid, support = next(iter(votes.items()))
            # A single shared tank item is insufficient to invent an unseen name.
            strong = any(v[0] for v in support)
            if not strong and not (len(support) >= 2 and (
                    all(v[1] for v in support) or
                    all(v[2] for v in support) and any(v[3] for v in support))):
                continue
            if uid in {m['id'] for m in row.get('bodyMatches', ()) if m['team']}:
                continue
            if uid not in known and (1 in row.get('confirmed', ()) or not (
                    any(v[1] for v in support) or len(support) >= 2)):
                continue
            best = max(support, key=lambda v: (v[0], v[3], -abs(i-v[4])))
            choices.append((uid, h, rows[best[4]], best[5]))
        counts = Counter(v[0] for v in choices)
        room = len(team) + len(set(counts)-known) <= row['bars'][1]
        for uid, h, origin, anchor in choices:
            if counts[uid] == 1 and (uid in known or room):
                proposals.append((row, h, uid, origin, anchor, uid in known))
    for row, h, uid, origin, anchor, present in proposals:
        if not present:
            row['teams'][1].append(dict(id=uid, source=TRACK_SOURCE))
        h.update(unitId=uid, unitSource=TRACK_SOURCE)
        attach_witness(h, origin, anchor)


# Only independent observations can serve as references. In particular,
# neither track_opponents nor this pass can turn a guess into another vote.
OPENING_SOURCES = frozenset((body_vision.SOURCE, '외형·시작 마나 대조', '외형·명단 대조',
                             '교전 스킬·마나·위치 추정', '외형·마나·위치 추정'))


def same_body(current, h, other, a):
    def features(row, rack):
        poses = [p for p in row.get('_opponents', ()) if body_vision.holder(row, p) is rack]
        if len(poses) == 1:
            return body_vision.unit_vectors(poses[0].features)
    left, right = features(current, h), features(other, a)
    if left is None or right is None:
        return False
    return cv2.gemm(left, right, 1, None, 0, flags=cv2.GEMM_2_T).max() >= .55


def reading(row, holder):
    # None means a measured but obscured gauge. Missing/ambiguous positions
    # must fail the shape check, even for champions with zero starting mana.
    values = [v for x, y, v in row.get('_readings', ())
              if opening_mana.same_point(holder, x, y, row['gear']['aspect'])]
    return values[0] if len(values) == 1 else -1


def rematch_support(rows, i, h, links, roster, casters):
    """Recheck the current rack against other fights with a shared spell actor."""
    current = rows[i]
    items = finished(h)
    fill = reading(current, h)
    votes = {}
    names = set()
    for j, actors, _, common in links:
        other = rows[j]
        if not actors or other['stage'] == current['stage']:
            continue
        racks = [a for a in other['gear']['holders'] if a['team'] and
                 shared(items, finished(a)) and consistent_racks(h, a)]
        if len(racks) != 1:
            continue
        a = racks[0]
        uid = a.get('unitId')
        if not uid or abs(h['x']-a['x'])*current['gear']['aspect'] > .025 or abs(h['y']-a['y']) > .025:
            continue
        names.add(uid)
        if (uid not in roster or a.get('unitSource') not in OPENING_SOURCES or
                h.get('badge') and a.get('badge') and (h['badge']-a['badge'])*(i-j) < 0):
            continue
        stats = roster[uid]['stats']
        before = reading(other, a)
        if not enemy_vision.shape_fits(stats, a['y'], before):
            continue
        count = shared(items, finished(a))
        # Require a second shared item for positive mana. Missing readings
        # and empty bars require a matching pair on this exact rack.
        if fill is not None and not enemy_vision.shape_fits(stats, h['y'], fill):
            continue
        gauge = fill is not None and fill >= .18 and abs(fill-before) <= .045 and common >= 2
        if not gauge:
            if count < 2:
                continue
            if fill is None and (uid not in actors or uid not in casters):
                continue
            if fill is not None and uid not in actors and not same_body(current, h, other, a):
                continue
        votes.setdefault(other['stage'], (uid, j, a, gauge, count))
    if len(names) != 1 or not votes:
        return
    support = list(votes.values())
    uid = support[0][0]
    # One observation needs an independently identified local caster and
    # positive mana. Otherwise require two distinct stages and matching racks.
    if len(support) < 2 and not (uid in casters and support[0][3]):
        return
    selected = sorted(support, key=lambda v: (-v[4], abs(i-v[1])))[:2]
    if not any(v[3] for v in selected):
        common_items = Counter(items)
        for _, _, a, _, _ in selected:
            common_items &= Counter(finished(a))
        if sum(common_items.values()) < 2:
            return
    return uid, selected


def verify_rematches(groups, links, roster, paused):
    rows = list(groups.values())
    proposals = []
    for i, rivals in links.items():
        if paused():
            return
        row = rows[i]
        team = row['teams'][1]
        known = Counter(u['id'] for u in team)
        casters = {u['id'] for u in team if u.get('source') == '교전 스킬 추정'}
        racks = [h for h in row['gear']['holders'] if h['team']]
        marks = [m for key in ('bodyMatches', 'positionMatches') for m in row.get(key, ()) if m['team']]
        used = {a.get('unitId') for a in racks} | {m['id'] for m in marks}
        choices = []
        for h in racks:
            items = finished(h)
            if (h.get('unitId') or not items or
                    any(shared(items, finished(a)) == len(items) for a in racks if a is not h) or
                    any(opening_mana.same_point(m, h['x'], h['y'], row['gear']['aspect']) for m in marks)):
                continue
            result = rematch_support(rows, i, h, rivals, roster, casters)
            if not result:
                continue
            uid, votes = result
            if uid not in used and known[uid] <= 1 and (known[uid] or 1 not in row.get('confirmed', ())):
                choices.append((uid, h, votes))
        counts = Counter(c[0] for c in choices)
        room = len(team) + len(counts.keys() - known.keys()) <= row['bars'][1]
        for uid, h, votes in choices:
            if counts[uid] == 1 and (known[uid] or room):
                proposals.append((row, h, uid, votes, known[uid]))
    for row, h, uid, votes, present in proposals:
        if not present:
            row['teams'][1].append(dict(id=uid, source=TRACK_SOURCE))
        h.update(unitId=uid, unitSource=TRACK_SOURCE)
        fill = reading(row, h)
        if fill is not None:
            h['openingMana'] = round(fill*100)
        for key, (_, j, a, _, count) in zip(('witness', 'secondWitness'), votes):
            h[key] = witness_point(rows[j], a)
            h[key]['sharedItems'] = count


PAIR_SOURCE = '교전 간 외형·장비 대조'


def valid_opponent_features(features):
    return (isinstance(features, np.ndarray) and features.ndim == 2 and len(features) > 0
            and features.shape[1] == enemy_vision.DIM and np.isfinite(features).all())


def paired_openings(groups, links, roster, casts, classifier, paused):
    """Compare equipped opponents without assuming matching players.

    The spell log is not a team label. An actor can belong to the player's
    own team, so even a unique cast never places a champion by itself.
    """
    import pose_classifier
    rows = list(groups.values())
    observations = []
    occupied = []
    for i, (key, row) in enumerate(groups.items()):
        if paused():
            return
        racks = [h for h in row['gear']['holders'] if h['team']]
        marks = [m for field in ('bodyMatches', 'positionMatches') for m in row.get(field, ()) if m['team']]
        occupied.append({h.get('unitId') for h in racks} | {m['id'] for m in marks})
        for h in racks:
            items = finished(h)
            if (not items or any(m['id'].endswith('_Emblem') for m in h['items'])
                    or any(shared(items, finished(a)) == len(items) for a in racks if a is not h)):
                continue
            if h.get('unitId'):
                if h.get('unitSource') not in OPENING_SOURCES:
                    continue
            elif any(opening_mana.same_point(m, h['x'], h['y'], row['gear']['aspect']) for m in marks):
                continue
            fill = reading(row, h)
            if fill is None or (fill != 0 and not .18 <= fill <= .85):
                continue
            poses = [p for p in row.get('_opponents', ()) if body_vision.holder(row, p) is h]
            if len(poses) != 1:
                continue
            if not valid_opponent_features(poses[0].features):
                continue
            observations.append((i, h, Counter(items), fill, poses[0], casts[key]))

    # Gather all votes before changing any names. A new estimate cannot
    # become a reference for another rack, even one with identical items.
    proposals = []
    for i, h, items, fill, pose, actors in observations:
        if paused():
            return
        if h.get('unitId'):
            continue
        row = rows[i]
        votes = {}
        for j, a, other, gauge, peer, other_actors in observations:
            if (i == j or row['stage'] == rows[j]['stage'] or abs(fill-gauge) > .04
                    or abs(pose.y-peer.y) > .045 or items.keys().isdisjoint(other) or not consistent_racks(h, a)):
                continue
            overlap = sum((items & other).values())
            uid = a.get('unitId')
            if not fill:
                # Empty bars are common. Require the exact same three
                # completed items, a local cast and TWO named observations.
                if not uid or overlap != 3 or actors[uid] != 1 or other_actors[uid] != 1:
                    continue
            elif uid:
                if not any(n == j and common for n, common, _, _ in links.get(i, ())):
                    continue
                if other_actors[uid] != 1:
                    continue
            elif classifier:
                uid = pose_classifier.paired_prediction(pose, peer, classifier)
                team = rows[j]['teams'][1]
                instances = sum(u['id'] == uid for u in team)
                if uid in occupied[j] or instances > 1 or (not instances
                        and (1 in rows[j].get('confirmed', ()) or len(team) >= rows[j]['bars'][1])):
                    continue
            if (uid not in roster or max(actors[uid], other_actors[uid]) != 1
                    or not enemy_vision.shape_fits(roster[uid]['stats'], pose.y, fill)
                    or not enemy_vision.shape_fits(roster[uid]['stats'], peer.y, gauge)
                    or not enemy_vision.similar_openings(pose, peer)):
                continue
            votes.setdefault(uid, {})[rows[j]['stage']] = (j, a, overlap)
        if len(votes) != 1:
            continue
        uid, refs = next(iter(votes.items()))
        if not fill and len(refs) < 2:
            continue
        team = row['teams'][1]
        known = sum(u['id'] == uid for u in team)
        if known > 1 or uid in occupied[i] or (not known and 1 in row.get('confirmed', ())):
            continue
        proposals.append((i, h, uid, fill, known, sorted(refs.values(), key=lambda v: (-v[2], abs(i-v[0])))))

    counts = Counter((i, uid) for i, _, uid, *_ in proposals)
    extra = Counter(i for i, _, _, _, known, _ in proposals if not known)
    for i, h, uid, fill, known, refs in proposals:
        row = rows[i]
        team = row['teams'][1]
        if counts[i, uid] != 1 or (not known and len(team) + extra[i] > row['bars'][1]):
            continue
        if not known:
            team.append(dict(id=uid, source=PAIR_SOURCE))
            extra[i] -= 1
        h.update(unitId=uid, unitSource=PAIR_SOURCE, openingMana=round(fill*100))
        for key, (j, a, n) in zip(('witness','secondWitness'), refs):
            h[key] = dict(witness_point(rows[j], a), sharedItems=n,
                          openingMana=round(reading(rows[j], a)*100))

    # Resolve only from the current round, after every cross-round vote.
    # Neither the result nor a nearby frame becomes a reference label.
    for i, h, items, fill, pose, actors in observations:
        if paused():
            return
        if not h.get('unitId') and fill == 0 and opening_mana.lane(pose.y) == 'rear':
            check_rear_caster(rows[i], h, pose, actors, roster, classifier)

    compare_unresolved(rows, observations, links, paused)


REAR_SOURCE = '후열 스킬·장비·마나 추정'


def check_rear_caster(row, h, pose, actors, roster, classifier):
    # First find a unique *existing* enemy caster. Even a range-three
    # unit or an unknown range could explain the back row instead.
    import pose_classifier
    team = row['teams'][1]
    names = Counter(u['id'] for u in team)
    if len(team) > row['bars'][1] or len(names.keys() & actors.keys()) < 2:
        return
    ranged = []
    for uid in names.keys() | actors.keys():
        reach = roster.get(uid, {}).get('stats', {}).get('range')
        if not reach or reach == 3:
            return
        if reach >= 4:
            ranged.append(uid)
    if len(ranged) != 1:
        return
    uid = ranged[0]
    stats = roster[uid]['stats']
    if (names[uid] != 1 or actors[uid] != 1 or stats.get('startMana') != 0 or (stats.get('maxMana') or 0) <= 0
            or not any(u['id'] == uid and u.get('source') == '교전 스킬 추정' for u in team)
            or any(u['id'] == uid for u in row['teams'][0])
            or any(a.get('unitId') == uid for a in row['gear']['holders'])
            or any(m['id'] == uid for field in ('bodyMatches','positionMatches') for m in row.get(field, ()))):
        return

    readings = row['_readings']
    rear = [v for _, y, v in readings if y < .185]
    if (len(readings) != row['bars'][1] or rear.count(0) != 1
            or any(v is None or (v != 0 and v < .18) for v in rear)
            or len(h['items']) < 2 or any(m['similarity'] < .82 for m in h['items'])):
        return
    if classifier:
        winner, score, gap = pose_classifier.predict(pose, 'enemy', classifier)
        if winner != uid and score >= .32 and gap >= .08:
            return
    proof = dict(bars=len(rear))
    if row.get('_uncovered'):
        # This frame already passed the scout, shop and stability checks.
        # Verify the same body, without borrowing its position or items.
        slot, later = row['_uncovered']
        aspect = row['gear']['aspect']
        if slot not in enemy_vision.OPENINGS or len(rear) != 1 or len(later) != 1:
            return
        other = later[0]
        if (other.side != 1 or abs(other.x-pose.x)*aspect > .025 or abs(other.y-pose.y) > .02
                or not valid_opponent_features(other.features)):
            return
        scores = enemy_vision.opening_similarity(pose, other, .60)
        if scores is None or scores[1] < .55:
            return
        proof['followup'] = dict(frame=slot, x=other.x, y=other.y, aspect=aspect)
    elif len(rear) < 2 or len(finished(h)) < 2 or stats['maxMana'] < 10:
        # Without a second frame, require two permanent items and a
        # contrasting positive gauge on every other visible rear bar.
        return
    h.update(unitId=uid, unitSource=REAR_SOURCE, openingMana=0, rearCheck=proof)


def compare_unresolved(rows, observations, links, paused):
    """Offer local crops, never another vote or a name. Run after all placements."""
    # A directly recognized peer can supply a crop, never its estimated
    # name. Discard peers that just acquired a label from paired_openings.
    peers = [obs for obs in observations if obs[1].get('unitSource') not in (PAIR_SOURCE, REAR_SOURCE)
             and 'index' in rows[obs[0]] and 'capture' in rows[obs[0]]['gear']]
    for i, h, items, fill, pose, _ in peers:
        if paused():
            return
        if h.get('unitId'):
            continue
        band = opening_mana.lane(pose.y)
        if not band:
            continue
        matches = []
        for j, a, other, gauge, peer, _ in peers:
            if (i == j or abs(i-j) > 12 or rows[i]['stage'] == rows[j]['stage']
                    or abs(fill-gauge) > .04 or abs(pose.y-peer.y) > .04
                    or band != opening_mana.lane(peer.y) or items.keys().isdisjoint(other)
                    or not consistent_racks(h, a)):
                continue
            overlap = sum((items & other).values())
            # One common item is too weak on its own. Require a shared
            # actor and nearly identical position, even for a preview.
            if overlap == 1:
                dx = (pose.x-.5)*rows[i]['gear']['aspect'] - (peer.x-.5)*rows[j]['gear']['aspect']
                if (abs(dx) > .025 or abs(pose.y-peer.y) > .02
                        or not any(n == j and actors for n, actors, _, _ in links.get(i, ()))):
                    continue
            scores = enemy_vision.opening_similarity(pose, peer, .50 if overlap == 1 else .55)
            if scores is None or scores[1] < (.65 if overlap == 1 else .60):
                continue
            matches.append((overlap, sum(scores), j, a, gauge))
        if matches:
            overlap, _, j, peer, gauge = max(matches, key=lambda v: (v[0], v[1], -abs(i-v[2])))
            h['comparison'] = dict(witness_point(rows[j], peer), sharedItems=overlap,
                                   openingMana=round(gauge*100), currentMana=round(fill*100))


def shared_caster_hints(groups, links, casts, roster, paused):
    """A repeated spell can narrow manual choices, never identify a wearer.

    Use the same pair of crops that passed compare_unresolved. This runs
    after all placement and pose votes, so hints cannot train or vote.
    """
    rows = list(groups.values())
    by_index = {r['index']: i for i, r in enumerate(rows)}
    counters = [casts[key] for key in groups]

    def available(i, uid):
        row = rows[i]
        team = [u for u in row['teams'][1] if u['id'] == uid]
        # In a mirror, require a separately observed owned actor. The
        # opponent count excludes every purchased actor for that champion.
        own = [u for u in row['teams'][0] if u['id'] == uid]
        return (len(team) == 1 and team[0].get('source') == '교전 스킬 추정'
                and counters[i][uid] == 1
                and (not own or (len(own) == 1 and own[0].get('source') == '스킬·보유 기록'))
                and not any(h['team'] and h.get('unitId') == uid for h in row['gear']['holders'])
                and not any(m['team'] and m['id'] == uid for field in ('bodyMatches', 'positionMatches')
                            for m in row.get(field, ())))

    for i, row in enumerate(rows):
        if paused():
            return
        gear = row['gear']
        proposals = []
        for h in gear['holders']:
            ref = h.get('comparison')
            if not h['team'] or h.get('unitId') or not ref or not ref.get('sharedItems'):
                continue
            j = by_index.get(ref['index'])
            if j is None or i == j or rows[j]['stage'] != ref['stage']:
                continue
            actors = next((a for n, a, _, _ in links.get(i, ()) if n == j), ())
            candidates = [uid for uid in actors if uid in roster and available(i, uid) and available(j, uid)]
            if len(candidates) != 1:
                continue
            uid = candidates[0]
            stats = roster[uid]['stats']
            # Empty or very short gauges are not evidence of identity.
            # Only use these readings to veto contradictory candidates.
            expected = 0 if stats.get('startMana') == 0 else opening_mana.expected(stats)
            if expected is None or any(abs(v/100 - expected) > .05 for v in
                                       (ref['currentMana'], ref['openingMana'])):
                continue
            peer = rows[j]['gear']
            others = [a for a in peer['holders'] if a['team'] and
                      opening_mana.same_point(a, ref['x'], ref['y'], peer['aspect'])]
            if len(others) != 1 or others[0].get('unitId'):
                continue
            # A nearby crop alone is insufficient. The other rack must
            # independently pick this exact spot as its best comparison.
            back = others[0].get('comparison')
            if not back or back['index'] != row['index'] or not opening_mana.same_point(
                    back, h['x'], h['y'], gear['aspect']):
                continue
            points = [p for p in gear.get('points', ()) if p['team'] and
                      opening_mana.same_point(p, h['x'], h['y'], gear['aspect'])]
            if len(points) == 1 and not points[0].get('suggestions'):
                proposals.append((points[0], uid, ref['index']))

        counts = Counter(uid for _, uid, _ in proposals)
        for point, uid, index in proposals:
            if counts[uid] == 1:
                point['suggestions'] = [dict(id=uid, basis='공통 스킬·장비', peer=index)]


def result_window(ordered, timeline, independent, eligible_last):
    """Check the actual last three openings without reaching past a disputed tail."""
    if timeline is None:
        # Legacy callers supply observations without the capture manifest.
        return ordered[-3:], eligible_last
    indexed = unique_rounds(timeline)
    recent = []
    for i in range(max(0,len(ordered)-3),len(ordered)):
        row = ordered[i]
        group = indexed.get(row.get('index'))
        number = row['gear'].get('capture')
        if (i not in independent or not group or group.get('stage')!=row.get('stage')
                or group.get('error') or group.get('reviewFailed') or type(number) is not int
                or not combat_slot(group,number)):
            continue
        recent.append(row)
    # A later failed capture is not permission to move the end roster back.
    last = bool(eligible_last and recent and recent[-1] is ordered[-1] and
                indexed[ordered[-1]['index']] is timeline[-1])
    return recent, last


def reconcile(rows, boards, roster, *, eligible_last=False, tracks=None, paused=lambda: False, linked=None,
              timeline=None):
    if not rows:
        return {}
    ordered = list(rows.values())
    independent = independent_fights(ordered, timeline)
    recent, eligible_last = result_window(ordered, timeline, independent, eligible_last)
    picks = Counter(i for row in recent if (i := match_board(row, 0, boards)) is not None)
    own = picks.most_common(1)[0][0] if len(picks) == 1 else None
    if own is not None:
        names = {u['id'] for u in boards[own]}
        support = max(len(names & {u['id'] for u in r['teams'][0]}) for r in recent)
        if support < 2:
            own = None
    previous = []
    prior = None
    targets = rival_boards(ordered, boards, own, independent=independent)
    # Keep direct board matches for the fight itself. Never use a conflicting
    # round as an equipment or lineup witness for a different fight.
    peer_targets = [target if i in independent else None for i, target in enumerate(targets)]
    if tracks is not None:
        tracks.update(track_pairs(ordered, targets, paused, independent=independent))
    if linked is not None:
        for i,r in enumerate(ordered):
            for j in range(i+1, min(i+13,len(ordered))):
                s = ordered[j]
                if (i not in independent or j not in independent
                        or not r.get('_trackable') or not s.get('_trackable')
                        or (None not in (targets[i],targets[j]) and targets[i]!=targets[j])):
                    continue
                if r['_casts'] & s['_casts'] and rematch(r,s):
                    linked.setdefault(i,[]).append(j)
                    linked.setdefault(j,[]).append(i)
    final_casts = frozenset()
    for i,(row, opponent) in enumerate(zip(ordered, targets)):
        if prior and (i not in independent or i-1 not in independent or not consecutive(prior, row)):
            previous = []
        for side, target in enumerate((own, opponent)):
            if eligible_last and row is ordered[-1] and target is not None:
                # Only substitute the final lineup if the last recorded fight
                # independently agrees on the bar count and worn item clusters.
                board = boards[target]
                hits, n, pairs = overlap(row, side, board)
                total = sum(len(stable_items(piece['items'])) for piece in board)
                if (hits >= 2 and pairs >= 2 and n >= max(5, .75*total)
                        and len(board) == row['bars'][side] and len({u['id'] for u in board}) == len(board)):
                    if side == 1:
                        # Freeze just the names supported before replacement,
                        # and only if they survived on this exact final board.
                        seen = {uid for _, uid in unique_casts(row)} & {u['id'] for u in board}
                        final_casts = frozenset(u['id'] for u in row['teams'][1]
                            if u.get('source') == '교전 스킬 추정' and u['id'] in seen)
                    row['teams'][side] = [dict(id=u['id'], stars=u.get('stars'), source='최종 결과 대조')
                                          for u in board]
                    row.setdefault('confirmed', []).append(side)
            bind_equipment(row, side, roster, boards[target] if target is not None else None, previous,
                           final_casts=final_casts)
        prior = row
        previous = row['gear']['holders']
        row.pop('badgeCounts', None)
        row.pop('ranks', None)
    restore_casts(ordered, targets, boards, final_casts=final_casts, independent=independent)
    corroborate_gloves(ordered, peer_targets)
    revisit_opponents(ordered, peer_targets, boards)
    trace_backline(ordered, targets, roster, independent=independent)
    for row, target in zip(ordered, targets):
        if target is not None and 1 not in row.get('confirmed', ()):
            # A second witness for the shared spell is the independently
            # matched pair worn in this fight and at the end.
            if any(h.get('unitSource') == '재대결 장비·배치 추정' and len(finished(h)) >= 2
                   for h in row['gear']['holders'] if h['team']):
                known = {p['id'] for team in row['teams'] for p in team}
                extra = ({uid for _, uid in row.get('_casts', ())} - known) & {p['id'] for p in boards[target]}
                if len(extra) + len(row['teams'][1]) <= row['bars'][1]:
                    row['teams'][1].extend(dict(id=uid, source='교전 스킬·상대 덱 대조') for uid in sorted(extra))
        board = boards[target] if target is not None else None
        assign_opening_gear(row, roster, board, boards, final_casts)
        resolve_hidden(row, board, final_casts=final_casts)
        row.pop('_opening', None)
        row.pop('_size', None)
        row.pop('_strip', None)
        row.pop('_augment', None)
        row.pop('_casts', None)
    repeated_lineup(ordered, peer_targets, boards, roster)
    carry_links(rows, independent=independent)
    final = {}
    if own is not None:
        final['own'] = boards[own]
        if eligible_last and opponent is not None:
            final['opponent'] = boards[opponent]
    return final

LOCK = threading.Lock()


def compatible_cache(existing, record, cache):
    # Older releases stored only the indices. Preserve their roster evidence
    # after TFT rotates the logs, but never import an older or mismatched view.
    try:
        if cache.stat().st_mtime_ns < (cache.parent / 'match.json').stat().st_mtime_ns:
            return False
        groups = {str(g['index']): g for g in record['groups']}
        for key, row in existing['groups'].items():
            group = groups[key]
            primary = combat_slot(group)
            actual = combat_slot(group, row['gear']['capture'])
            if (row['stage'] != group['stage'] or not primary or not actual
                    or not reviewed_combat_span(group, primary, actual) or blocked_followup(group, actual)):
                return False
        return not record.get('recoveredEnd') or not existing.get('final')
    except (AttributeError, KeyError, TypeError, ValueError, OSError):
        return False


def retain_review_candidates(record, existing, result, data, cache):
    """Keep display-only leads when refreshing after TFT has rotated its log.

    Old roster entries lack actor provenance. Never restore them as casts,
    names, or point suggestions consumed by the recognition pipeline.
    """
    if not existing or record.get('recoveredEnd') or record.get('status') != 'complete':
        return
    try:
        if (existing.get('version') != data['dataVersion'] or existing.get('patch') != data['patchAtSync']
                or not data.get('dataRevision') or existing.get('catalogRevision') != data['dataRevision']
                or existing.get('indices') != result['indices']
                or not result.get('evidenceKey') or existing.get('evidenceKey',result['evidenceKey']) != result['evidenceKey']
                or ('evidenceKey' not in existing and not compatible_cache(existing,record,cache))):
            return
        roster = {u['id']: u['stats'] for u in data['units']}
        import lineup_review
        for group in record['groups']:
            key = str(group['index'])
            before, row = existing['groups'].get(key), result['groups'].get(key)
            if not before or not row or group.get('error') or group.get('reviewFailed'):
                continue
            past, now = before['gear'], row['gear']
            frame = now['capture']
            slot = combat_slot(group,frame)
            if (before['stage'] != row['stage'] or row['stage'] != group['stage']
                    or before['index'] != row['index'] or row['index'] != group['index']
                    or before['bars'] != row['bars'] or past['capture'] != frame or past['aspect'] != now['aspect']
                    or not slot or not verified_opening(group,slot) or blocked_followup(group,slot)
                    or 1 in row.get('confirmed',()) or 1 in before.get('confirmed',())):
                continue
            direct = {u['id'] for u in before['teams'][1] if u.get('source') == '교전 스킬 추정'
                      and not u.get('manualName') and not u.get('frame')}
            taken = {u['id'] for u in row['teams'][1]}
            taken.update(h['unitId'] for h in now['holders'] if h.get('unitId') and h['team']==1)
            for field in ('bodyMatches','positionMatches'):
                taken.update(m['id'] for m in row.get(field,()) if m['team']==1)
            for marker in lineup_review.markers(row,1):
                h, p = marker.holder, marker.point
                if (marker.name or marker.hints or not marker.items or p.get('bannerOverlap')
                        or h.get('manualGear') or h.get('manualName') or h.get('bannerOverlap')
                        or any(m.get('fromResult') for m in h['items'])
                        or type(h.get('openingMana')) is not int or not 0 <= h['openingMana'] <= 100):
                    continue
                def same(v):
                    return v['team']==1 and opening_mana.same_point(p,v['x'],v['y'],now['aspect'])
                racks = [v for v in past['holders'] if same(v)]
                if len(racks)!=1 or lineup_review.items_of(racks[0]) != marker.items:
                    continue
                old = racks[0]
                if (old.get('unitId') or old.get('frame') or old.get('manualGear') or old.get('manualName')
                        or old.get('bannerOverlap') or any(m.get('fromResult') for m in old['items'])
                        or (old['x'],old['y']) != (p['x'],p['y'])):
                    continue
                previous = [q for q in past.get('points',()) if same(q)]
                if len(previous)>1 or previous and (previous[0].get('frame') or previous[0].get('bannerOverlap')
                        or (previous[0]['x'],previous[0]['y']) != (p['x'],p['y'])):
                    continue
                prior = set(previous[0].get('reviewCandidates',())) if previous else set()
                candidates = sorted(uid for uid in (direct | prior) - taken if uid in roster and
                    enemy_vision.shape_fits(roster[uid],p['y'],h['openingMana']/100))
                if 0 < len(candidates) <= 3:
                    p['reviewCandidates'] = candidates
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return  # Incomplete legacy observations must never block a fresh review.


def _cache_observations(path, value):
    try:
        write_json(path, value)
    except session_store.SessionFull:
        # The cache is optional. Even if the volatile reserve is exhausted,
        # let the finished pass reach the archive. Never spill to disk.
        if not isinstance(path, session_store.Entry):
            raise


def _refresh_sources(record, existing):
    """Only a matching, independently verifiable v42 board can serve as a fallback."""
    if (existing.get('revision') != 42 or not existing.get('groups')
            or (record.get('recoveredEnd') and existing.get('final'))):
        return
    rounds = unique_rounds(record['groups'])
    sources = []
    for key, row in existing['groups'].items():
        if not isinstance(row, dict) or type(row.get('index')) is not int or str(row['index']) != key:
            return
        group = rounds.get(row['index'])
        gear = row.get('gear')
        if (not group or group.get('error') or group.get('reviewFailed')
                or row.get('stage') != group.get('stage') or not verified_opening_link(group, row) or not isinstance(gear, dict)
                or type(gear.get('capture')) is not int or not isinstance(gear.get('holders'), list)):
            return
        main = combat_slot(group)
        actual = combat_slot(group, gear['capture'])
        if not main or not actual or not reviewed_combat_span(group, main, actual):
            return
        for slot in {main, actual}:
            sources.append((group, slot))
    return sources


def _refresh_stamp(directory, sources):
    # Checking the file entries is enough to avoid starting a whole-match
    # vision pass when the original frames have already expired.
    stamps = []
    try:
        for group, slot in sources:
            path = captured(directory, group, slot)
            info = path.stat() if path else None
            if not info or not info.st_size:
                return None
            stamps.append((group['index'], slot, info.st_size, info.st_mtime_ns))
    except OSError:
        return None
    return tuple(stamps)


def _keeps_openings(record, previous, fresh):
    """Replace the snapshot as a whole. Never splice two recognition passes."""
    from review_archive import opening_rack_counts
    rows = fresh.get('groups') if isinstance(fresh, dict) else None
    if not isinstance(rows, dict):
        return False
    rounds = unique_rounds(record['groups'])
    for key, old in previous['groups'].items():
        row = rows.get(key)
        group = rounds.get(old['index'])
        if (not group or not isinstance(row, dict) or row.get('index') != old['index']
                or not verified_opening_link(group, row)
                or row.get('stage') != old['stage'] or not isinstance(row.get('gear'), dict)
                or type(row['gear'].get('capture')) is not int or not isinstance(row['gear'].get('holders'), list)):
            return False
        # A retry may have failed after the first frame showed empty racks.
        # An edit tied to the recovered frame cannot travel to that earlier one.
        if old.get('recoveredFrom') and row['gear'].get('capture') != old['gear']['capture']:
            return False
        # Old estimates may legitimately disappear after a model update.
        # Do not let a partial read erase directly observed opposing gear.
        if not (record.get('recoveredEnd') or group.get('compactShopFrames') or view_breaks(group)):
            before = opening_rack_counts(old, include_estimates=False)
            after = opening_rack_counts(row, include_estimates=False)
            if any(a < b for a,b in zip(after,before)):
                return False
    return True


def cached(recorder, identifier, data, snapshot_only=False):
    """A sidecar leaves earlier reviews and any manual corrections untouched."""
    if not data or not recorder:
        return {}

    def paused():
        return recorder.active or recorder.shutdown.is_set()

    with LOCK:
        record = recorder.match(identifier)
        if not record or record['status'] != 'complete' or not record.get('ended'):
            return {}
        if record.get('patch') not in (data['patchAtSync'], data['dataVersion']):
            return {}
        directory = recorder.root / identifier
        logs = recorder.root.parent.parent / 'TFT' / 'Saved' / 'Logs'
        cache = directory/'postgame-units.json'
        snapshot = directory/'end-boards.json'
        fingerprint = [g['index'] for g in record['groups'] if (g.get('review') or {}).get('factors')]
        library_stamp = []
        for name in ('body-library.json', 'opponent-library.json', 'opponent-extra.json'):
            try:
                library_stamp.append((catalog.DATA_DIR / name).stat().st_mtime_ns)
            except OSError:
                library_stamp.append(0)
        existing = read_json(cache, {})
        key = recognition_key(record)
        previous = None
        if (isinstance(existing, dict) and isinstance(existing.get('groups'), dict)
                and existing.get('bodyLibrary') == library_stamp
                and existing.get('version') == data['dataVersion']
                and existing.get('catalogRevision') == data.get('dataRevision')
                and existing.get('patch') == data['patchAtSync']
                and existing.get('indices') == fingerprint):
            exact = existing.get('evidenceKey') == key
            if existing.get('revision') == CACHE_REVISION and (exact or
                    ('evidenceKey' not in existing and compatible_cache(existing, record, cache))):
                import lineup_review
                # Old disk reviews can reuse structured evidence without
                # rebuilding the entire match or replacing the saved result.
                result = dict(existing, evidenceKey=key)
                if result.get('groups') and result.get('lineupRevision') != lineup_review.REVISION:
                    return lineup_review.enrich(record, result, {u['id']: u for u in data['units']}, paused)
                return result
            sources = _refresh_sources(record, existing) if exact else None
            if sources:
                stamp = None if snapshot_only else _refresh_stamp(directory, sources)
                if not stamp:
                    return existing
                # Reopening a truncated frame should not rerun the entire
                # match on every click. A repaired source can retry immediately.
                attempt = (identifier, key, stamp)
                hold = getattr(recorder, '_failed_unit_refresh', None)
                if isinstance(hold, tuple) and hold[0] == attempt and monotonic() < hold[1]:
                    return existing
                previous = existing
        if paused():
            return {}
        boards = []
        if not record.get('recoveredEnd'):
            boards = read_json(snapshot, [])
            if not boards:
                boards = result_boards(logs, record, data)
                if boards:
                    _cache_observations(snapshot, boards)
        if snapshot_only or not fingerprint:
            return {}
        vault = getattr(recorder, 'vault', None)
        study = [] if (record.get('inMemory') and vault and vault.study_allowed(identifier) is True) else None
        try:
            result = analyze(directory, record, data, logs, boards, paused, study)
        except _FRAME_ERRORS:
            if not previous:
                raise
            result = {}
        if (result or previous) and not paused():
            # A manual request can fill another round while this pass is running.
            latest = recorder.match(identifier)
            if not latest or latest.get('status') != 'complete' or recognition_key(latest) != key or paused():
                return {}
            if previous and not _keeps_openings(latest, previous, result):
                recorder._failed_unit_refresh = (attempt, monotonic() + 60)
                return previous
            if previous:
                recorder._failed_unit_refresh = None
            result.update(revision=CACHE_REVISION, bodyLibrary=library_stamp, indices=fingerprint, evidenceKey=key,
                          patch=data['patchAtSync'], catalogRevision=data.get('dataRevision'))
            retain_review_candidates(record, existing, result, data, cache)
            _cache_observations(cache, result)
            if study:
                result = dict(result, _study=study)
            return result
        return {}

def appearance(image, h):
    """A temporary color patch below the item bar. Never persisted."""
    x, y, scale = h['x']*image.width, h['y']*image.height, image.height/804
    patch = image.crop((x-26*scale,y+28*scale,x+26*scale,y+75*scale)).resize((26,24))
    return np.asarray(patch)


def consecutive(a, b):
    """Skip only PvE and carousel stages. Do not bridge a missing PvP capture."""
    def number(row):
        stage = row.get('stage') or ''
        if re.fullmatch('[2-9]-[12356]', stage):
            return int(stage[0])*5+'12356'.index(stage[2])
    left, right = number(a), number(b)
    return left is not None and right == left+1


def consistent_racks(a, b):
    """Allow incomplete reads and component completion, not conflicting full items."""
    left, right = (stable_items([m['id'] for m in h['items']]) for h in (a, b))
    return equipment_fits(left, right) or equipment_fits(right, left)


def visual_match(h, anchor):
    if '_patch' not in h or '_patch' not in anchor:
        return 0
    sample = anchor['_patch'][3:-3, 3:-3]
    # A flat colored square can have high RGB variance but no spatial texture.
    if sample.std() < 22 or sample.std(axis=(0, 1)).mean() < 16:
        return 0
    return float(cv2.matchTemplate(h['_patch'], sample, cv2.TM_CCOEFF_NORMED).max())


def own_path(rows, start, end, holder, anchor, trail=None):
    """An uninterrupted trail requires one unique permanent item at the same tile."""
    uid = anchor['unitId']
    keys = set(evidence(holder)) & set(evidence(anchor))
    keys = {k for k in keys if k not in GLOVES and not k.startswith('DA_Component_')}
    if not keys or not consistent_racks(holder, anchor):
        return False
    previous, rank = None, 0
    for row in rows[min(start, end):max(start, end)+1]:
        if previous and not consecutive(previous, row):
            return False
        previous = row
        if sum(e['id'] == uid for e in row['teams'][0]) != 1:
            return False
        ours = [h for h in row['gear']['holders'] if not h['team']]
        near = [h for h in ours if abs(h['x']-holder['x']) < .018 and abs(h['y']-holder['y']) < .024]
        if len(near) != 1:
            return False
        candidate = near[0]
        if trail is not None:
            trail.append(candidate)
        if candidate.get('unitId', uid) != uid or any(
                h is not candidate and h.get('unitId') == uid for h in ours):
            return False
        if not consistent_racks(candidate, anchor) or not consistent_racks(candidate, holder):
            return False
        # A badge decreasing along the track suggests a replacement.
        badge = candidate.get('badge') or rank
        if badge < rank:
            return False
        rank = badge
        keys.intersection_update(evidence(candidate))
        for other in ours:
            if other is not candidate:
                keys.difference_update(m['id'] for m in other['items'])
        if not keys:
            return False
    return True


def repeated_pair(trail, holder, anchor):
    # A brief occlusion may hide one slot. The permanent pair must recur
    # along the same uninterrupted path with the same named unit present.
    pair = Counter(finished(holder)) & Counter(finished(anchor))
    if sum(pair.values()) < 2 or len(trail) < 3:
        return False
    support = [h for h in trail if not pair - Counter(finished(h))]
    if len(support) < max(3, len(trail)-1):
        return False
    # Require a textured anchor and a second matching pose in the track.
    return (visual_match(holder, anchor) >= .40 and
            any(h is not anchor and h is not holder and visual_match(holder, h) >= .63 for h in support))


def carry_links(rows, *, independent=None):
    # Proposals are applied together. Neither a copied name nor an item from
    # Thief's Gloves can seed another association.
    ordered = list(rows.values())
    if independent is None:
        # Standalone callers provide a preselected sequence, not a timeline.
        independent = range(len(ordered))
    # Keep the full sequence for distance and patch cleanup. Removing a
    # disputed row could turn two disconnected observations into neighbours.
    blocked = [0]
    for i in range(len(ordered)):
        blocked.append(blocked[-1] + (i not in independent))
    anchors = [[h for h in r['gear']['holders'] if not h['team'] and h.get('unitId')
                and h.get('unitSource') in ('결과 장비 대조', '성급·사거리 추정', '사거리·위치 추정')]
               for r in ordered]
    proposals = []
    for i, row in enumerate(ordered):
        choices = {}
        holders = row['gear']['holders']
        for j, h in enumerate(holders):
            if h['team'] or h.get('unitId') or '_patch' not in h or not evidence(h):
                continue
            possible = {}
            radius = 12 if len(finished(h)) >= 2 else 4
            for k in range(max(0, i-radius), min(len(ordered), i+radius+1)):
                if i == k or blocked[max(i,k)+1]!=blocked[min(i,k)]:
                    continue
                for other in anchors[k]:
                    if abs(h['x']-other['x']) >= .018 or abs(h['y']-other['y']) >= .024:
                        continue
                    trail = []
                    if not own_path(ordered, i, k, h, other, trail):
                        continue
                    common = shared(evidence(h), evidence(other))
                    rating = visual_match(h, other)
                    close = abs(i-k) <= 4 and rating >= (.62 if common >= 2 else .80)
                    if not close and not repeated_pair(trail, h, other):
                        continue
                    uid = other['unitId']
                    if uid not in possible or rating > possible[uid][0]:
                        possible[uid] = rating, k, other
            if len(possible) == 1:
                uid, (_, k, other) = next(iter(possible.items()))
                choices[j] = uid, k, other
        counts = Counter(value[0] for value in choices.values())
        for j, (uid, k, other) in choices.items():
            if counts[uid] == 1:
                proposals.append((holders[j], uid, ordered[k], other))
    for h, uid, origin, anchor in proposals:
        h.update(unitId=uid, unitSource='연속 교전 외형·장비 추정')
        attach_witness(h, origin, anchor)
    for row in ordered:
        for h in row['gear']['holders']:
            h.pop('_patch', None)
