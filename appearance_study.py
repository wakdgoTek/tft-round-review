"""Consent-only postgame pose samples. No capture files or user identifiers."""
import base64
import re


def select(match, groups, data, paused):
    from beta_stats import independent_groups, opening_point
    from recordings import combat_slot, valid_opening_link
    from unit_evidence import verified_opening
    from lineup_review import markers
    from body_vision import holder
    if match.get('recoveredEnd') or not match.get('ended') or not match.get('inMemory'):
        return []
    known = {u['id'] for u in data['units']}
    best = {}
    for g in independent_groups(match['groups'],groups):
        if paused():
            return []
        r = groups.get(str(g['index']))
        stage = g.get('stage')
        if (not r or r.get('stage') != stage or g.get('error')
                or type(r.get('index')) is not int or r['index']!=g['index']
                or not re.fullmatch('[2-9]-[12356]', str(stage))):
            continue
        slot = combat_slot(g, r['gear'].get('capture'))
        if not slot or not valid_opening_link(g,r) or not verified_opening(g,slot):
            continue
        for side,field,center,dim in ((0,'_bodies',0,720),(1,'_opponents',17,1287)):
            anchors = None
            for pose in r.get(field,()):
                if pose.side != side or not (.22 < pose.x < .78 and .07 < pose.y < .57):
                    continue
                h = holder(r,pose)
                if (not opening_point(h,r['gear']) or h.get('unitSource') not in ('결과 장비 대조','교전 장비·결과 대조')
                        or h.get('manualGear') or h.get('manualName') or h.get('bannerOverlap')
                        or any(not opening_point(item,r['gear']) or item.get('fromResult')
                               or type(item.get('similarity')) not in (int,float)
                               or not .76 <= item['similarity'] <= 1 for item in h['items'])
                        or h.get('unitId') not in known):
                    continue
                # An icon row near a pose does not disambiguate two health
                # bars or a conflicting name. Reuse the opening marker gate,
                # once per side, only when a result-verified pose exists.
                if anchors is None:
                    anchors = {id(m.holder):m.items for m in markers(r,side)
                               if m.holder is not None and not m.point.get('bannerOverlap')}
                finished = {k for k in anchors.get(id(h),()) if 'Component_' not in k}
                if len(finished)<2:
                    continue
                vector = pose.features[center].tobytes()
                if len(vector)!=dim or not 400**2<=sum(x*x for x in memoryview(vector).cast('b'))<=540**2:
                    continue
                # Pick the best exposure before deduplication. An early 2-x
                # observation must not mask a clearer 3-x or 4-x of the wearer.
                key = side,h['unitId']
                rank = (int(stage[0] in '34'),len(finished),
                        min(m['similarity'] for m in h['items'] if m['id'] in finished))
                if key not in best or rank>best[key][0]:
                    best[key] = rank,vector
    order = sorted(best,key=lambda key:(best[key][0][0],key[0],*best[key][0][1:]),reverse=True)
    return [[side,uid,best[side,uid][0][0],base64.b64encode(best[side,uid][1]).decode('ascii')]
            for side,uid in order[:12]]
