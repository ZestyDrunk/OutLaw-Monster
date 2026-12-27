# -*- coding: utf-8 -*-
"""Mirror / duplicate map analysis for OutLawStone maps.

Builds MIRROR_DATA from the generated MONSTER_DATA structure.

Grouping
--------
1. Mirror families: maps whose display name carries a mirror / super token
   (ミラーN, 超級-N) are grouped together (variants only).  The family key is
   the normalized file stem (``[805]m10_s01_f11_m1.rmd`` -> ``m10_s01_f11``)
   plus the core display name (tokens removed).
   The original (low level) map is recorded as ``origin`` but is NOT part of
   the comparison: mirror differences are always measured against
   **ミラー1** (or **超級-1** for super series), never against the original.
2. Remaining maps sharing the same coarse signature (same spawn layout) are
   grouped as "同一内容" duplicates and compared against their representative.

Variant rules
-------------
* The comparison baseline (ミラー1 / 超級-1, or the representative for
  "同一内容" groups) is always shown in the map list.
* A variant that is completely identical to an already shown variant is hidden
  from the map list (``display: false``, ``sameAs`` points to the shown one);
  the baseline page lists those names compactly.
* A variant that differs from the baseline gets its own page
  (``display: true``) and a comparison table at the bottom of the page.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from collections import defaultdict

EXCLUDED_MAP_NAME_PARTS = ('ギルドホール', 'ギルド攻城戦')

MIRROR_RE = re.compile(r'ミラー\s*(\d+)')
SUPER_RE = re.compile(r'超級\s*[-－ー−]?\s*(\d+)')
SUPER_MIRROR_RE = re.compile(r'超級\s*ミラー\s*(\d+)')
STEM_M_RE = re.compile(r'[_\- ]m(\d+)$', re.I)


def nfkc(text: str) -> str:
    return unicodedata.normalize('NFKC', text or '')


def is_guild_map(name: str) -> bool:
    return any(p in (name or '') for p in EXCLUDED_MAP_NAME_PARTS)


def variant_token(name: str):
    """Return (kind, number) for mirror/super named maps, else None."""
    n = nfkc(name)
    m = SUPER_MIRROR_RE.search(n)
    if m:
        return ('supermirror', int(m.group(1)))
    m = SUPER_RE.search(n)
    if m:
        return ('super', int(m.group(1)))
    m = MIRROR_RE.search(n)
    if m:
        return ('mirror', int(m.group(1)))
    return None


def core_name(name: str) -> str:
    n = nfkc(name)
    n = SUPER_MIRROR_RE.sub('', n)
    n = SUPER_RE.sub('', n)
    n = MIRROR_RE.sub('', n)
    n = re.sub(r'[\s\u3000]+', ' ', n)
    return n.strip()


def base_stem(file_name: str) -> str:
    s = file_name[:-4] if file_name.lower().endswith('.rmd') else file_name
    s = re.sub(r'^\[\d+\]\s*', '', s)
    s = STEM_M_RE.sub('', s)
    return s.strip().lower()


def role_label(token) -> str:
    kind, num = token
    if kind == 'mirror':
        return f'ミラー{num}'
    if kind == 'super':
        return f'超級-{num}'
    return f'超級ミラー{num}'


def variant_order(m):
    """Order key for mirror/super variants: 超級-1, 超級-2, ..., ミラー1, ミラー2, ..."""
    tok = variant_token(m.get('name', ''))
    if tok:
        family = 0 if tok[0] in ('super', 'supermirror') else 1
        return (family, tok[1], m['file'].lower(), m['id'])
    return (2, 0, m['file'].lower(), m['id'])


def spawn_points_key(sp):
    return tuple(sorted((int(p[0]), int(p[1])) for p in sp.get('points', [])))


def spawn_compare_key(sp, include_points=True):
    """Canonical key for spawn content comparison."""
    immune = tuple(sorted((sp.get('immune') or {}).items()))
    base = (
        sp.get('npc', ''), sp.get('group', ''), sp.get('min', 0), sp.get('max', 0),
        sp.get('chp', 100), sp.get('cexp', 100), sp.get('cap', 100), sp.get('cfinal', 10000),
        sp.get('sx', 100), sp.get('sy', 100), sp.get('pop', 0), sp.get('cnt', 0),
        bool(sp.get('rev')), bool(sp.get('invincible')), bool(sp.get('no_exp')),
        bool(sp.get('no_drop_item')), bool(sp.get('no_drop_gold')), bool(sp.get('key_monster')),
        bool(sp.get('block_tame')), immune,
    )
    if include_points:
        base = base + (spawn_points_key(sp),)
    return base


def map_npc_key(mp):
    return tuple(sorted(
        (n.get('name', ''), n.get('type', 0), n.get('cnt', 0),
         tuple(sorted((int(p[0]), int(p[1])) for p in n.get('points', []))))
        for n in mp.get('npcs', [])
    ))


def map_portal_key(mp):
    return tuple(sorted((int(p['x']), int(p['y']), p.get('to', '')) for p in mp.get('portals', [])))


def map_secret_key(mp):
    return tuple(sorted((int(p['x']), int(p['y'])) for p in mp.get('secret_entrances', [])))


def map_area_key(mp):
    return tuple(sorted((int(p['x']), int(p['y']), p.get('name', '')) for p in mp.get('areas', [])))


def map_full_key(mp, spawns_by_mid):
    """Full content key used to decide whether two variants are identical."""
    spawns = tuple(sorted(
        (bid, iid, spawn_compare_key(sp, True))
        for bid, iid, sp in spawns_by_mid.get(mp['id'], [])
    ))
    return (
        spawns,
        map_npc_key(mp), map_portal_key(mp), map_secret_key(mp), map_area_key(mp),
        int(mp.get('w', 0)), int(mp.get('h', 0)),
    )


def file_score(file_name: str) -> int:
    base = file_name.lower()
    if base.endswith('.rmd'):
        base = base[:-4]
    score = len(base)
    if STEM_M_RE.search(base):
        score += 1000
    if re.search(r'_gh\d+$', base):
        score += 1000
    if re.search(r'm\d+$', base):
        score += 500
    if 'mirror' in base or 'mira' in base:
        score += 1000
    return score


def pick_representative(members):
    """For non-mirror duplicate groups: maplist+image > image > shorter file name > id."""
    def rank(m):
        return (
            0 if (m.get('in_maplist') and m.get('img')) else 1,
            0 if m.get('img') else 1,
            file_score(m['file']),
            m['file'].lower(),
            m['id'],
        )
    return sorted(members, key=rank)[0]


def build_mirror_data(data: dict) -> dict:
    maps = [m for m in data.get('maps', []) if not is_guild_map(m.get('name', ''))]
    spawns_by_mid = defaultdict(list)
    for b in data.get('breeds', []):
        for sp in b.get('maps', []):
            spawns_by_mid[sp['mid']].append((b['id'], sp['iid'], sp))

    # ---- 1. mirror / super families (variants only) ------------------------
    variants_by_key = defaultdict(list)
    for m in maps:
        tok = variant_token(m.get('name', ''))
        if not tok:
            continue
        key = (base_stem(m['file']), core_name(m['name']))
        variants_by_key[key].append(m)

    # origin maps (low level originals) are recorded per family key
    origins_by_key = {}
    for m in maps:
        if variant_token(m.get('name', '')):
            continue
        key = (base_stem(m['file']), core_name(m['name']))
        if key in variants_by_key:
            cur = origins_by_key.get(key)
            if cur is None or pick_representative([cur, m])['id'] == m['id']:
                origins_by_key[key] = m

    in_family_ids = set()
    raw_groups = []
    for key, vs in variants_by_key.items():
        uniq = list({m['id']: m for m in vs}.values())
        if len(uniq) < 2:
            # A lone "ミラー" without siblings has nothing to compare; leave it as a normal map.
            continue
        in_family_ids.update(m['id'] for m in uniq)
        origin = origins_by_key.get(key)
        if origin is not None:
            in_family_ids.add(origin['id'])
        raw_groups.append({'source': 'mirror', 'members': uniq, 'origin': origin})

    # ---- 2. remaining maps sharing the same coarse signature --------------
    sig_groups = defaultdict(list)
    for m in maps:
        if m['id'] in in_family_ids:
            continue
        sig_groups[m.get('sig', '')].append(m)
    for sig, members in sig_groups.items():
        if len(members) >= 2 and sig:
            raw_groups.append({'source': 'sig', 'members': members, 'origin': None})

    # ---- 3. build groups ---------------------------------------------------
    groups = []
    by_map = {}
    by_origin = {}

    def next_gid():
        return len(groups) + 1

    for raw in raw_groups:
        members = raw['members']
        if raw['source'] == 'mirror':
            ordered = sorted(members, key=variant_order)
            baseline = ordered[0]            # ミラー1 / 超級-1
            origin = raw['origin']
        else:
            baseline = pick_representative(members)
            rest = sorted((m for m in members if m['id'] != baseline['id']),
                          key=lambda m: (file_score(m['file']), m['file'].lower(), m['id']))
            ordered = [baseline] + rest
            origin = None

        base_key = map_full_key(baseline, spawns_by_mid)
        kept = []          # [(full_key, map)]
        entries = []
        any_diff = False

        for m in ordered:
            fk = map_full_key(m, spawns_by_mid)
            same_as = None
            for km, other in kept:
                if km == fk:
                    same_as = other
                    break
            if m['id'] == baseline['id']:
                display = True
            elif same_as is not None:
                display = False
            else:
                display = True
            if fk != base_key:
                any_diff = True

            if raw['source'] == 'mirror':
                role = role_label(variant_token(m['name'])) or 'ミラー'
            else:
                if m['id'] == baseline['id']:
                    role = 'オリジナル'
                elif core_name(m['name']) == core_name(baseline['name']):
                    role = '同一名ファイル'
                else:
                    role = '別名マップ'

            entry = {
                'mapId': m['id'],
                'file': m['file'],
                'name': m['name'],
                'role': role,
                'isBaseline': m['id'] == baseline['id'],
                'display': display,
                'sameAs': (same_as['id'] if same_as is not None else None),
                'hasImage': bool(m.get('img')),
                'inMaplist': bool(m.get('in_maplist')),
            }
            entries.append(entry)
            if display:
                kept.append((fk, m))

        if raw['source'] == 'mirror':
            kinds = {variant_token(m['name'])[0] for m in ordered}
            category = '超級シリーズ' if ('super' in kinds or 'supermirror' in kinds) else 'ミラー'
            if origin is not None:
                gname = origin['name']
            else:
                gname = core_name(baseline['name']) or baseline['name']
        else:
            category = '同一内容'
            gname = baseline['name']

        gid = next_gid()
        origin_entry = None
        if origin is not None:
            origin_entry = {'mapId': origin['id'], 'name': origin['name'], 'file': origin['file']}
        group = {
            'id': gid,
            'category': category,
            'source': raw['source'],
            'name': gname,
            'baselineId': baseline['id'],
            'hasDiff': bool(any_diff),
            'origin': origin_entry,
            'variants': entries,
        }
        groups.append(group)
        for e in entries:
            by_map[str(e['mapId'])] = {
                'groupId': gid,
                'role': e['role'],
                'baselineId': baseline['id'],
                'display': e['display'],
                'sameAs': e['sameAs'],
                'hasDiff': bool(any_diff),
                'category': category,
            }
        if origin_entry is not None:
            by_origin[str(origin['id'])] = {
                'groupId': gid,
                'baselineId': baseline['id'],
                'hasDiff': bool(any_diff),
                'category': category,
            }

    return {'groups': groups, 'byMap': by_map, 'byOrigin': by_origin}


def write_mirror_js(site_dir: str, mirror_data: dict) -> str:
    path = os.path.join(site_dir, 'data', 'mirror_data.js')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('// Auto-generated by tools/generate_monster_data.py (mirror analysis)\n')
        f.write('const MIRROR_DATA = ')
        f.write(json.dumps(mirror_data, ensure_ascii=False, separators=(',', ':')))
        f.write(';\n')
    return path
