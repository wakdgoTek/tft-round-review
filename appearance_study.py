"""Consent-only postgame pose samples. No capture files or user identifiers."""
import base64
import re


def select(match, groups, data, paused):
    from recordings import combat_slot
    from unit_evidence import verified_opening
    from lineup_review import items_of
    from body_vision import holder
    if match.get('recoveredEnd') or not match.get('ended') or not match.get('inMemory'):
        return []
    known = {u['id'] for u in data['units']}
    candidates = [[], []]
    seen = set()
    for g in match['groups']:
        if paused():
            return []
        r = groups.get(str(g['index']))
        stage = g.get('stage')
        if (not r or r.get('stage') != stage or g.get('error')
                or not re.fullmatch('[2-9]-[12356]', str(stage))):
            continue
        slot = combat_slot(g, r['gear'].get('capture'))
        if not slot or not verified_opening(g,slot):
            continue
        for side,key,center,dim in ((0,'_bodies',0,720),(1,'_opponents',17,1287)):
            for pose in r.get(key,()):
                if pose.side != side or not (.22 < pose.x < .78 and .07 < pose.y < .57):
                    continue
                h = holder(r,pose)
                if (not h or h.get('frame') or h.get('unitSource') not in ('결과 장비 대조','교전 장비·결과 대조')
                        or h.get('unitId') not in known or (side,h['unitId']) in seen):
                    continue
                items = items_of(h)
                if len(set(items))<2 or any('Component_' in k for k in items):
                    continue
                vector = pose.features[center].tobytes()
                if len(vector)!=dim:
                    continue
                seen.add((side,h['unitId']))
                candidates[side].append([side,h['unitId'],int(stage[0] in '34'),base64.b64encode(vector).decode('ascii')])
    # Balance sides with a preference for mid-game, without duplicating labels.
    for rows in candidates:
        rows.sort(key=lambda x:-x[2])
    return [rows[i] for i in range(12) for rows in reversed(candidates) if i<len(rows)][:12]
