"""Local, image-free history of completed round reports and board observations."""
from contextlib import closing
from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import NamedTuple
import sqlite3
import threading
import zlib
from game_lifecycle import capture_delay_seconds


def fields(row, names):
    return {k:row[k] for k in names.split() if k in row}


def _direct_icons(holder, gear):
    """Visible, permanent enemy items, including real copies of the same item."""
    from beta_stats import opening_point
    from gear_evidence import permanent
    if (not opening_point(holder,gear) or type(holder.get('team')) is not int or holder['team']!=1
            or holder.get('bannerOverlap') or holder.get('manualGear') or holder.get('gearConfirmed')
            or not isinstance(holder.get('items'),list)):
        return ()
    matches=[m for m in holder['items'] if isinstance(m,dict) and isinstance(m.get('id'),str) and m['id']]
    return tuple(m['id'] for m in permanent(matches) if opening_point(m,gear)
                 and not (m.get('fromResult') or m.get('recovered'))
                 and type(m.get('similarity')) in (int,float) and .76<=m['similarity']<=1)


def direct_icon_count(holder, gear):
    return len(_direct_icons(holder,gear))


class RackEvidence(NamedTuple):
    counts: tuple
    frame: int
    items: Counter
    positions: Counter

    def preserves(self, previous):
        # Movement is possible between two valid captures. Only compare
        # exact markers on the same capture, but always protect true copies.
        return (all(a>=b for a,b in zip(self.counts,previous.counts))
                and previous.items <= self.items
                and (self.frame!=previous.frame or previous.positions <= self.positions))


def opening_rack_evidence(row, *, include_estimates=True):
    gear=row.get('gear') or {}
    racks=named=icons=0
    totals,positions=Counter(),Counter()
    def digest(value):
        return hashlib.sha256(json.dumps(value,separators=(',',':')).encode()).digest()
    for holder in gear.get('holders') or []:
        ids=_direct_icons(holder,gear)
        if not ids:
            continue
        racks+=1
        linked=bool(holder.get('unitId') and not holder.get('manualName')
                    and (include_estimates or '추정' not in str(holder.get('unitSource',''))))
        named+=linked
        icons+=len(ids)
        # Retain multiplicities without keeping coordinates, owner IDs,
        # scores, or the raw board in the receipt.
        totals.update(digest(i) for i in ids)
        xy=holder.get('x'),holder.get('y')
        if all(type(v) in (int,float) and 0<=v<=1 for v in xy):
            anchor=tuple(map(float,xy))
            positions.update(digest((anchor,i)) for i in ids)
            if linked:
                positions[digest(anchor)]+=1
    return RackEvidence((racks,named,icons),gear.get('capture'),totals,positions)


def opening_rack_counts(row, *, include_estimates=True):
    return opening_rack_evidence(row,include_estimates=include_estimates).counts


def clean(value):
    if isinstance(value, dict):
        return {k:clean(v) for k,v in value.items() if not k.startswith('_') and
                k.lower() not in {'image','image_url','screenshot','pixels','base64','thumbnail',
                                  'captures','raw','apikey','capturesession','puuid','riotid'}}
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, str) and ('data:image/' in value.lower() or len(value)>16384):
        return ''
    return value


def pack(value):
    return zlib.compress(json.dumps(clean(value),ensure_ascii=False,allow_nan=False,
                                    separators=(',',':')).encode(),3)


def unpack(blob):
    return json.loads(zlib.decompress(blob))


def record_for_storage(match):
    # Slot labels and timestamps are required for verifying scouting and matching
    # edits to their original board. They contain no pixels or filesystem paths.
    saved = fields(match,'id started ended patch recoveredEnd frameLimit')
    delay = capture_delay_seconds(match)
    if delay:
        saved['captureDelaySeconds'] = delay
    saved.update(archived=True,autoPending=False,status='complete',groups=[])
    for g in match['groups']:
        group = fields(g,'index stage frames frameTimes reviewFrames compactShopFrames viewBreaks '
                          'captureGaps unreadableFrames captureUnavailable reviewFailed')
        report = g.get('review')
        group['review'] = fields(report,'boards perspectives evidence factors endStreak state adjustments '
            'summary unknowns analysisProvider streak verdict decks confidence economy analysisModel '
            'builtin viewBlocked viewBlockedReason gear coachFocus streakReadings catalogRevision reviewPatch') if report else None
        group['error'] = ''
        saved['groups'].append(group)
    return saved


def dictionary(catalog):
    import armory
    version,season = catalog['dataVersion'],catalog['set']
    cached = armory.CACHE.with_name(f'armory-{season}-{version}.json')
    for path in (armory.BUNDLED,cached,armory.CACHE):
        try:
            gear = json.loads(path.read_bytes())
            if armory.valid(gear,version,season) and armory.matches(gear,catalog):
                break
        except (OSError,ValueError,KeyError,TypeError):
            pass
    else:
        return None
    roster = fields(catalog,'set patchAtSync dataVersion dataRevision')
    roster['units'] = [fields(u,'id name label cost stats traits') for u in catalog['units']]
    items = fields(gear,'set version profiles')
    items['items'] = [fields(i,'id name recipe type category stats kind equipable') for i in gear['items']]
    return dict(roster=roster,gear=items)


class Archive:
    def __init__(self, folder):
        self.path = Path(folder)/'reviews.sqlite3'
        self.lock = threading.Lock()
        self.problem = ''
        self.saved = None
        self.units_saved = None

    def _open(self):
        return sqlite3.connect(self.path,timeout=2)

    def save(self, match, summary, evidence_key, units=None, catalog=None):
        if not match.get('inMemory') or not match.get('ended') or not summary['analyzed']:
            return
        identifier = match['id']
        stamp = (identifier,evidence_key)
        if units is not None and units.get('evidenceKey')!=evidence_key:
            return
        with self.lock:
            if units is not None and self.units_saved==stamp and not self.problem:
                return
            record = record_for_storage(match)
            info = dict(summary,archived=True,autoPending=False,status='complete',captures=0,
                        analysisError='',evidenceKey=evidence_key)
            self.path.parent.mkdir(exist_ok=True,parents=True)
            with closing(self._open()) as db, db:
                db.execute('CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, started TEXT, '
                           'summary TEXT, report BLOB, boards BLOB, revision TEXT)')
                db.execute('CREATE INDEX IF NOT EXISTS recent ON reviews(started DESC)')
                db.execute('CREATE TABLE IF NOT EXISTS catalogs(revision TEXT PRIMARY KEY, labels BLOB)')
                prior = db.execute('SELECT summary,boards,revision FROM reviews WHERE id=?',(identifier,)).fetchone()
                boards, revision = None, None
                if prior:
                    old = json.loads(prior[0])
                    if old['analyzed']>info['analyzed']:
                        return
                    boards, revision = prior[1:]
                    # A newly analysed round can change the combat frames
                    # before its board pass runs. Keep the last intact pair
                    # until the report and board refer to the same evidence.
                    if boards and units is None and old.get('evidenceKey') != evidence_key:
                        if self.saved == identifier:
                            self.saved = None
                        self.problem = '새 배치를 확인할 때까지 이전 복기와 배치를 유지합니다.'
                        return
                if units is not None:
                    boards = pack(fields(units,'groups final patch version catalogRevision evidenceKey revision lineupRevision'))
                    revision = str(catalog.get('dataRevision') or catalog['dataVersion'])
                    if not db.execute('SELECT 1 FROM catalogs WHERE revision=?',(revision,)).fetchone():
                        labels = dictionary(catalog)
                        if labels:
                            db.execute('INSERT INTO catalogs VALUES(?,?)',(revision,pack(labels)))
                info['hasBoards'] = bool(boards)
                db.execute('INSERT OR REPLACE INTO reviews VALUES(?,?,?,?,?,?)',
                           (identifier,record['started'],json.dumps(info,ensure_ascii=False),
                            pack(record),boards,revision))
            self.saved = identifier
            if units is not None:
                self.units_saved = stamp
            self.problem = ''

    def history(self,limit,exclude):
        if not self.path.exists():
            return [],0
        with self.lock, closing(self._open()) as db:
            # Only the current in-memory recording can overlap with this archive.
            excluded = exclude or ''
            total = db.execute('SELECT count(*) FROM reviews WHERE id<>?',(excluded,)).fetchone()[0]
            rows = db.execute('SELECT summary FROM reviews WHERE id<>? ORDER BY started DESC LIMIT ?',
                              (excluded,limit if limit is not None else -1))
            return [json.loads(s) for (s,) in rows],total

    def load(self, identifier, *, boards=False):
        if not self.path.exists():
            return None
        with self.lock, closing(self._open()) as db:
            if not boards:
                row = db.execute('SELECT report FROM reviews WHERE id=?',(identifier,)).fetchone()
                return unpack(row[0]) if row else None
            row = db.execute('SELECT boards,labels,summary FROM reviews LEFT JOIN catalogs USING(revision) '
                             'WHERE id=?',(identifier,)).fetchone()
            if not row:
                return None
            key = json.loads(row[2])['evidenceKey']
            result = unpack(row[0]) if row[0] else {}
            # Older interrupted updates may already contain a newer report
            # and a stale board. Do not assign its item holders to new frames.
            if not key or result.get('evidenceKey') != key:
                return {'groups':{},'evidenceKey':key}
            if row[1]:
                result['dictionary'] = unpack(row[1])
            return result


ARCHIVE_ERRORS = (OSError,sqlite3.Error,ValueError,TypeError,KeyError,zlib.error,RecursionError)
