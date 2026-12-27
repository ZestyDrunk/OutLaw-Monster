# -*- coding: utf-8 -*-
"""Mirror / duplicate map analysis for OutLawStone maps.

Builds MIRROR_DATA from the generated MONSTER_DATA structure.

Grouping
--------
1. Mirror families: maps whose display name carries a mirror / super token
   (ミラーN, 超級-N) are grouped with their base map.  The base map is located
   by the normalized file stem (``[805]m10_s01_f11_m1.rmd`` -> ``m10_s01_f11``)
   and the core display name (tokens removed).
2. Remaining maps sharing the same coarse signature (same spawn layout) are
   grouped as "同一内容" duplicates.

Variant rules
-------------
* The baseline (original map, or the first variant when no original is cached)
  is always shown in the map list.
* A variant that is completely identical to an already shown variant is hidden
  from the map list (``display: false``, ``sameAs`` points to the shown one);
  the page of that variant lists its name compactly.
* A variant that differs from the baseline gets its own page (``display: true``)
  and a comparison table at the bottom of the page.
"""
from __future__ import annotations

import os
import re
import unicodedata
from collections import defaultdict

EXCLUDED_MAP_NAME_PARTS = ('ギルドホール', 'ギルド攻城戦')

MIRROR_RE = re.compile(r'ミラー\s*(\d+)')
SUPER_RE = re.compile(r'超級\s*[-－ー−]?\s*(\d+)')
SUPER_MIRROR_RE = re.compile(r'超級\s*ミラー\s*(\d+)')
STEM_M_RE = re.compile(r'[_\- ]m(\d+)$', re.I)

IMMUNE_LABELS = {
    'stun': '気絶無効', 'stone': '石化無効', 'charm': '魅了無効', 'freeze': '氷結無効',
    'knockback': 'ノックバック無効', 'physical': '物理無効', 'magic': '魔法無効', 'confuse': '混乱無効',
}

# fields compared for each monster spawn (key, label)
SPAWN_FIELDS = [
    ('npc', '表示名'),
    ('group', 'グループ名'),
    ('min', 'Lv下限'),
    ('max', 'Lv上限'),
    ('chp', 'HP補正'),
    ('cexp', 'EXP補正'),
    ('cap', '攻撃倍率'),
    ('cfinal', '被ダメ倍率'),
    ('sx', '表示倍率X'),
    ('sy', '表示倍率Y'),
    ('pop', 'リポップ'),
    ('cnt', '出現数'),
    ('rev', 'INT⇔WIS'),
    ('invincible', '無敵'),
    ('no_exp', 'EXPなし'),
    ('no_drop_item', 'ドロップなし'),
    ('no_drop_gold', 'Goldなし'),
    ('key_monster', 'キーモンスター'),
    ('block_tame', 'テイム不可'),
    ('immune', '無効'),
    ('points', '配置座標'),
]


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


def spawn_points_key(sp):
    return tuple(sorted((int(p[0]), int(p[1])) for p in sp.get('points', [])))


def spawn_compare_key(sp, include_points=True):
    """Canonical key for full content equality."""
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


def map_level_diffs(mp, base_mp, spawns_by_mid):
    """Human readable map-level differences of mp against base_mp."""
    diffs = []
    if int(mp.get('w', 0)) != int(base_mp.get('w', 0)) or int(mp.get('h', 0)) != int(base_mp.get('h', 0)):
        diffs.append(f"マップサイズ ({base_mp.get('w')}×{base_mp.get('h')} → {mp.get('w')}×{mp.get('h')})")
    if map_npc_key(mp) != map_npc_key(base_mp):
        diffs.append(f"NPC配置 (NPC {len(base_mp.get('npcs', []))}種 → {len(mp.get('npcs', []))}種)")
    if map_portal_key(mp) != map_portal_key(base_mp):
        diffs.append(f"ポータル ({len(base_mp.get('portals', []))} → {len(mp.get('portals', []))})")
    if map_secret_key(mp) != map_secret_key(base_mp):
        diffs.append('秘密ダンジョン入口')
    if map_area_key(mp) != map_area_key(base_mp):
        diffs.append('エリア名')
    return diffs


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
    # lower index prefix is preferred slightly
    return score


def pick_baseline(members):
    """Prefer: maplist + image > image > non-variant > shorter file name > id."""
    def rank(m):
        tok = variant_token(m['name'])
        return (
            0 if (m.get('in_maplist') and m.get('img')) else 1,
            0 if m.get('img') else 1,
            1 if tok else 0,
            file_score(m['file']),
            m['file'].lower(),
            m['id'],
        )
    return sorted(members, key=rank)[0]


def variant_rank(m, baseline):
    if m['id'] == baseline['id']:
        return (0, 0, 0, m['file'].lower())
    tok = variant_token(m['name'])
    if tok:
        order = {'super': 1, 'supermirror': 1, 'mirror': 2}[tok[0]]
        return (1, order, tok[1], m['file'].lower())
    return (2, 0, 0, m['file'].lower())


def build_mirror_data(data: dict) -> dict:
    maps = [m for m in data.get('maps', []) if not is_guild_map(m.get('name', ''))]
    by_id = {m['id']: m for m in maps}
    spawns_by_mid = defaultdict(list)
    for b in data.get('breeds', []):
        for sp in b.get('maps', []):
            spawns_by_mid[sp['mid']].append((b['id'], sp['iid'], sp))

    # ---- 1. mirror families ------------------------------------------------
    families = defaultdict(list)      # key -> [maps]
    variants = defaultdict(list)      # key -> [variant maps]
    for m in maps:
        tok = variant_token(m.get('name', ''))
        if not tok:
            continue
        key = (base_stem(m['file']), core_name(m['name']))
        variants[key].append(m)
    for m in maps:
        tok = variant_token(m.get('name', ''))
        if tok:
            continue
        key = (base_stem(m['file']), core_name(m['name']))
        if key in variants:
            families[key].append(m)
    for key, vs in variants.items():
        families[key].extend(vs)

    in_family = set()
    raw_groups = []
    for key, members in families.items():
        # dedupe preserving order
        uniq = list({m['id']: m for m in members}.values())
        in_family.update(m['id'] for m in uniq)
        raw_groups.append({'source': 'family', 'members': uniq})

    # ---- 2. remaining maps sharing the same coarse signature --------------
    sig_groups = defaultdict(list)
    for m in maps:
        if m['id'] in in_family:
            continue
        sig_groups[m.get('sig', '')].append(m)
    for sig, members in sig_groups.items():
        if len(members) >= 2 and sig:
            raw_groups.append({'source': 'sig', 'members': members})

    # ---- 3. build groups ---------------------------------------------------
    groups = []
    by_map = {}
    for gid, raw in enumerate(sorted(raw_groups, key=lambda g: (
            -max((m.get('id', 0) for m in g['members'])), g['members'][0]['file'].lower())), 1):
        members = raw['members']
        if len(members) < 2:
            continue
        baseline = pick_baseline(members)
        ordered = sorted(members, key=lambda m: variant_rank(m, baseline))

        # map-level diff per member (vs baseline)
        map_notes_by_mid = {}
        for m in ordered:
            if m['id'] == baseline['id']:
                continue
            md = map_level_diffs(m, baseline, spawns_by_mid)
            if md:
                map_notes_by_mid[m['id']] = md

        # decide display / sameAs
        kept = []                      # [(full_key, map)]
        variant_entries = []
        any_diff = False
        for idx, m in enumerate(ordered):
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
            # role
            if m['id'] == baseline['id']:
                tok = variant_token(m['name'])
                if raw['source'] == 'sig':
                    role = 'オリジナル'
                elif tok:
                    role = role_label(tok)
                else:
                    role = 'オリジナル'
            else:
                tok = variant_token(m['name'])
                if tok:
                    role = role_label(tok)
                elif raw['source'] == 'sig':
                    role = '別名マップ' if core_name(m['name']) != core_name(baseline['name']) else '同一名ファイル'
                else:
                    role = 'オリジナル' if m['id'] == baseline['id'] else '別名マップ'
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
            variant_entries.append(entry)
            if display:
                kept.append((fk, m))
            # diff vs baseline (spawn table values + map level)
            if m['id'] != baseline['id']:
                if m['id'] in map_notes_by_mid:
                    any_diff = True
                if spawns_compare_to_baseline(m, baseline, spawns_by_mid):
                    any_diff = True

        # category
        kinds = {variant_token(m['name'])[0] for m in ordered if variant_token(m['name'])}
        if raw['source'] == 'sig':
            category = '同一内容'
        elif 'super' in kinds or 'supermirror' in kinds:
            category = '超級シリーズ'
        elif 'mirror' in kinds:
            category = 'ミラー'
        else:
            category = '同一内容'

        group = {
            'id': gid,
            'category': category,
            'source': raw['source'],
            'name': baseline['name'],
            'baselineId': baseline['id'],
            'hasDiff': bool(any_diff),
            'variants': variant_entries,
        }
        groups.append(group)
        for e in variant_entries:
            by_map[str(e['mapId'])] = {
                'groupId': gid,
                'role': e['role'],
                'baselineId': baseline['id'],
                'display': e['display'],
                'sameAs': e['sameAs'],
                'hasDiff': bool(any_diff),
                'category': category,
            }

    return {
        'groups': groups,
        'byMap': by_map,
    }


def spawns_compare_to_baseline(m, baseline, spawns_by_mid):
    """True if any monster spawn differs in the table-relevant fields."""
    a = {(bid, iid): sp for bid, iid, sp in spawns_by_mid.get(baseline['id'], [])}
    b = {(bid, iid): sp for bid, iid, sp in spawns_by_mid.get(m['id'], [])}
    if set(a) != set(b):
        return True
    for k in a:
        ka = spawn_compare_key(a[k], include_points=False)
        kb = spawn_compare_key(b[k], include_points=False)
        if ka != kb:
            return True
    return False


def write_mirror_js(site_dir: str, mirror_data: dict) -> str:
    import json
    path = os.path.join(site_dir, 'data', 'mirror_data.js')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('// Auto-generated by tools/generate_monster_data.py (mirror analysis)\n')
        f.write('const MIRROR_DATA = ')
        f.write(json.dumps(mirror_data, ensure_ascii=False, separators=(',', ':')))
        f.write(';\n')
    return path
