#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate data/monster_data.js from raw game data (maplist + job2 + RMD).

Inputs (under --raw-dir):
  maplist.dat                     map slot table (display names)
  job2.dat                        breed (species) definitions
  map/**/*.rmd                    map spawn definitions
  map/**/*.rmd.tga                terrain images (to detect which maps have images)

Outputs (under --site-dir):
  data/monster_data.js            const MONSTER_DATA = { maps, breeds };
  data/build_info.json            build summary (counts)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import time

from rmd_parser import RmdMap, collect_area_markers, decode_text, parse_job2
from mirror_analysis import build_mirror_data, write_mirror_js, variant_token, core_name, base_stem

CHAR_TYPE_MONSTER = 2


def load_maplist(path: str) -> dict[str, dict]:
    """Return {stem_lower: {slot, name, file, w, h, flag}} for valid slots."""
    data = open(path, 'rb').read()
    result: dict[str, dict] = {}
    for i in range(len(data) // 136):
        rec = data[i * 136:(i + 1) * 136]
        slot, w, h, flag = struct.unpack_from('<HHHH', rec, 0)
        name = decode_text(rec[8:72])
        fname = decode_text(rec[72:136]).strip('\x00 ')
        if not fname or not name:
            continue
        stem = fname[:-4] if fname.lower().endswith('.rmd') else fname
        result[stem.lower()] = {
            'idx': i, 'slot': slot, 'name': name, 'file': fname, 'w': w, 'h': h, 'flag': flag,
        }
    return result


def scan_files(raw_dir: str):
    """Return (rmd_paths, tga_stems_lower) found recursively under raw/map."""
    map_dir = os.path.join(raw_dir, 'map')
    rmd_paths, tga_stems = [], set()
    for root, _dirs, files in os.walk(map_dir):
        for f in files:
            low = f.lower()
            if low.endswith('.rmd.tga'):
                tga_stems.add(f[:-len('.rmd.tga')].lower())
            elif low.endswith('.rmd'):
                rmd_paths.append(os.path.join(root, f))
    rmd_paths.sort(key=lambda p: os.path.relpath(p, map_dir).lower().replace('\\', '/'))
    return rmd_paths, tga_stems


def load_existing_map_ids(monster_data_js: str) -> dict[str, int]:
    """Preserve file -> map id assignments from the previous monster_data.js."""
    if not os.path.exists(monster_data_js):
        return {}
    try:
        text = open(monster_data_js, encoding='utf-8-sig').read()
        m = text.find('MONSTER_DATA')
        start = text.find('{', m)
        end = text.rfind('}')
        if m < 0 or start < 0 or end < 0:
            return {}
        data = json.loads(text[start:end + 1])
        ids = {}
        for mp in data.get('maps', []):
            f, mid = mp.get('file'), mp.get('id')
            if f and isinstance(mid, int) and not isinstance(mid, bool):
                ids[f] = mid
        return ids
    except Exception as exc:  # pragma: no cover - defensive
        print(f'  WARN: could not read existing map ids ({exc})')
        return {}


def build(raw_dir: str, site_dir: str) -> dict:
    t0 = time.time()
    maplist_path = os.path.join(raw_dir, 'maplist.dat')
    job2_path = os.path.join(raw_dir, 'job2.dat')
    maplist = load_maplist(maplist_path)
    breeds = parse_job2(open(job2_path, 'rb').read())
    rmd_paths, tga_stems = scan_files(raw_dir)
    print(f'maplist={len(maplist)} job2={len(breeds)} rmd={len(rmd_paths)} tga={len(tga_stems)}')

    out_js = os.path.join(site_dir, 'data', 'monster_data.js')
    existing_ids = load_existing_map_ids(out_js)
    used_mids: set[int] = set()

    maps = []
    errors = []
    skipped_no_monster = 0
    unresolved_singles = 0
    unresolved_maps = 0

    # First pass: parse every RMD and build the raw map records.
    parsed = []
    for n, path in enumerate(rmd_paths):
        fname = os.path.basename(path)
        stem = fname[:-4]
        try:
            rmd = RmdMap(open(path, 'rb').read())
        except Exception as exc:
            errors.append({'file': fname, 'error': str(exc)})
            continue
        ml = maplist.get(stem.lower())
        parsed.append((stem, fname, ml, rmd))

    # Assign stable map IDs:
    #  - keep IDs recorded in the existing monster_data.js
    #  - maplist maps default to their slot number (0..1000)
    #  - everything else gets a new sequential ID above 1000
    assigned: dict[str, int] = {}
    for stem, fname, ml, rmd in parsed:
        if fname in existing_ids and existing_ids[fname] not in used_mids:
            assigned[stem.lower()] = existing_ids[fname]
            used_mids.add(existing_ids[fname])
    next_mid = max([1000] + list(used_mids) + [ml['slot'] for _, _, ml, _ in parsed if ml] +
                   [v for v in existing_ids.values()]) + 1
    for stem, fname, ml, rmd in parsed:
        key = stem.lower()
        if key in assigned:
            continue
        if ml and ml['slot'] not in used_mids and ml['slot'] >= 0:
            mid = ml['slot']
        else:
            while next_mid in used_mids:
                next_mid += 1
            mid = next_mid
            next_mid += 1
        assigned[key] = mid
        used_mids.add(mid)

    # Mirror / super variants are built from the origin map's terrain.  The game
    # asset manifest ships no TGA for them, so borrow the origin map's image
    # when the variant itself has no TGA (same width/height and terrain layout).
    parsed_named = [(stem, fname, ml, rmd, ((ml['name'] if ml else '') or rmd.map_name or fname))
                    for stem, fname, ml, rmd in parsed]
    origins_by_key = {}
    for entry in parsed_named:
        stem, fname, ml, rmd, name = entry
        if variant_token(name):
            continue
        key = (base_stem(fname), core_name(name))
        cur = origins_by_key.get(key)
        def _rank(e):
            return (0 if e[0].lower() in tga_stems else 1, 0 if e[2] else 1, len(e[1]), e[1].lower())
        if cur is None or _rank(entry) < _rank(cur):
            origins_by_key[key] = entry
    shared_img: dict[str, str] = {}
    for stem, fname, ml, rmd, name in parsed_named:
        if not variant_token(name):
            continue
        if stem.lower() in tga_stems:
            continue
        origin = origins_by_key.get((base_stem(fname), core_name(name)))
        if origin is not None and origin[0].lower() in tga_stems:
            shared_img[stem.lower()] = origin[0]

    for stem, fname, ml, rmd, name in parsed_named:
        mid = assigned[stem.lower()]
        portals, secret_entrances, named_areas = collect_area_markers(rmd.areas)

        spawn_map: dict[tuple[int, int], dict] = {}
        npc_groups: dict[tuple, dict] = {}
        map_unresolved = 0
        for single in rmd.npc_singles:
            iid = single['internal_id']
            x = int(single['x'])
            y = int(single['y'])
            ctype = single['char_type']
            if ctype != CHAR_TYPE_MONSTER:
                npc_name = (single['name'] or '').strip()
                if npc_name:
                    nkey = (ctype, npc_name)
                    if nkey not in npc_groups:
                        npc_groups[nkey] = {
                            'name': npc_name,
                            'type': int(ctype),
                            'points': [],
                        }
                    npc_groups[nkey]['points'].append([x, y])
                continue

            g = rmd.npc_groups.get(iid)
            if g is None:
                map_unresolved += 1
                continue
            job2_index = g.get('job2_index')
            if job2_index not in breeds:
                ci = g.get('char_index')
                if ci in breeds:
                    job2_index = ci
            if job2_index is None or job2_index not in breeds:
                map_unresolved += 1
                continue
            key = (iid, job2_index)
            if key not in spawn_map:
                spawn_map[key] = {
                    'mid': mid,
                    'iid': iid,
                    'npc': single['name'] or g.get('name') or '',
                    'group': g.get('name') or '',
                    'min': g.get('min_level', 0),
                    'max': g.get('max_level', 0),
                    'pop': single['pop_speed'],
                    'chp': g.get('correct_hp', 100),
                    'cexp': g.get('correct_exp', 100),
                    'cap': g.get('correct_ap', 100),
                    'cfinal': g.get('correct_final_damage', 10000),
                    'sx': g.get('scale_x', 100),
                    'sy': g.get('scale_y', 100),
                    'rev': g.get('rev', False),
                    'invincible': g.get('invincible', False),
                    'no_drop_gold': g.get('no_drop_gold', False),
                    'no_drop_item': g.get('no_drop_item', False),
                    'no_exp': g.get('no_exp', False),
                    'key_monster': g.get('key_monster', False),
                    'block_tame': g.get('block_tame', False),
                    'immune': g.get('immune', {}),
                    'points': [],
                    'cnt': 0,
                }
            spawn_map[key]['points'].append([x, y])

        if map_unresolved:
            unresolved_singles += map_unresolved
            unresolved_maps += 1

        if not spawn_map:
            skipped_no_monster += 1
            continue

        bids = []
        for (iid, job2_index), sp in spawn_map.items():
            sp['cnt'] = len(sp['points'])
            breeds[job2_index]['maps'].append(sp)
            if job2_index not in bids:
                bids.append(job2_index)
        bids.sort()

        npc_list = list(npc_groups.values())
        for npc in npc_list:
            npc['cnt'] = len(npc['points'])

        has_tga = stem.lower() in tga_stems
        origin_stem = shared_img.get(stem.lower())
        if has_tga:
            img = f'maps/{stem}.png'
        elif origin_stem:
            img = f'maps/{origin_stem}.png'   # mirror/super variants share the origin map image
        else:
            img = None
        sig_src = '|'.join(sorted(
            f"{job2}:{sp['iid']}:{sp['min']}:{sp['max']}:{sp['npc']}:{sp['chp']}:{sp['cexp']}:{sp['cap']}"
            + (':bt' if sp.get('block_tame') else '')
            for (iid, job2), sp in spawn_map.items()
        ))
        sig = hashlib.sha1(sig_src.encode('utf-8')).hexdigest()[:16]

        maps.append({
            'id': mid,
            'name': name,
            'file': fname,
            'bids': bids,
            'w': int(rmd.width or 0),
            'h': int(rmd.height or 0),
            'img': img,
            'npcs': npc_list,
            'portals': portals,
            'secret_entrances': secret_entrances,
            'areas': named_areas,
            'sig': sig,
            'in_maplist': bool(ml),
            **({'img_shared': True, 'img_from': f'{origin_stem}.rmd'} if (not has_tga and origin_stem) else {}),
        })

    maps.sort(key=lambda m: m['id'])

    used = set()
    for m in maps:
        used.update(m['bids'])
    breed_list = [b for b in breeds.values() if b['id'] in used]
    for b in breed_list:
        b['maps'].sort(key=lambda x: (x['mid'], x['min'], x['iid']))
    breed_list.sort(key=lambda b: (b['name'], b['id']))

    data = {'maps': maps, 'breeds': breed_list}
    os.makedirs(os.path.dirname(out_js), exist_ok=True)
    with open(out_js, 'w', encoding='utf-8', newline='\n') as f:
        f.write('// Auto-generated by tools/generate_monster_data.py\n')
        f.write('const MONSTER_DATA = ')
        f.write(json.dumps(data, ensure_ascii=False, separators=(',', ':')))
        f.write(';\n')

    mirror_data = build_mirror_data(data)
    write_mirror_js(site_dir, mirror_data)
    shown_maps = [m for m in maps
                  if not any(p in m['name'] for p in ('ギルドホール', 'ギルド攻城戦'))
                  and mirror_data['byMap'].get(str(m['id']), {}).get('display', True)]
    mirror_summary = {
        'groups': len(mirror_data['groups']),
        'groups_with_diff': sum(1 for g in mirror_data['groups'] if g['hasDiff']),
        'groups_identical': sum(1 for g in mirror_data['groups'] if not g['hasDiff']),
        'maps_in_groups': sum(len(g['variants']) for g in mirror_data['groups']),
        'maps_shown_in_list': len(shown_maps),
        'maps_hidden_as_identical': len(maps) - len(shown_maps),
    }

    info = {
        'rmd_files': len(rmd_paths),
        'maplist_entries': len(maplist),
        'job2_breeds': len(breeds),
        'maps_with_monsters': len(maps),
        'maps_with_image': sum(1 for m in maps if m['img']),
        'maps_with_shared_image': sum(1 for m in maps if m.get('img_shared')),
        'maps_without_image': sum(1 for m in maps if not m['img']),
        'maps_from_maplist': sum(1 for m in maps if m['in_maplist']),
        'maps_extra': sum(1 for m in maps if not m['in_maplist']),
        'breeds_used': len(breed_list),
        'spawns': sum(len(b['maps']) for b in breed_list),
        'points': sum(len(sp['points']) for b in breed_list for sp in b['maps']),
        'skipped_no_monster': skipped_no_monster,
        'unresolved_singles': unresolved_singles,
        'unresolved_maps': unresolved_maps,
        'parse_errors': errors,
        'mirrors': mirror_summary,
    }
    with open(os.path.join(site_dir, 'data', 'build_info.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    print(f"monster_data.js: maps={info['maps_with_monsters']} (img={info['maps_with_image']} noimg={info['maps_without_image']}, "
          f"maplist={info['maps_from_maplist']} extra={info['maps_extra']}) breeds={info['breeds_used']} "
          f"spawns={info['spawns']} points={info['points']} skipped_no_monster={skipped_no_monster} "
          f"unresolved_singles={unresolved_singles} errors={len(errors)}")
    for e in errors[:10]:
        print('  ERR', e)
    print(f"mirror_data.js: groups={mirror_summary['groups']} (diff={mirror_summary['groups_with_diff']} "
          f"identical={mirror_summary['groups_identical']}) maps_in_groups={mirror_summary['maps_in_groups']} "
          f"listed={mirror_summary['maps_shown_in_list']} hidden_identical={mirror_summary['maps_hidden_as_identical']}")
    return info


def main(argv=None) -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    default_site = os.path.dirname(here)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--raw-dir', default=os.path.join(default_site, 'raw'))
    ap.add_argument('--site-dir', default=default_site)
    args = ap.parse_args(argv)
    build(args.raw_dir, args.site_dir)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
