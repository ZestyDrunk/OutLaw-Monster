#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build all generated site assets from raw game data.

Steps (run in order):
  1. tools/generate_monster_data.py  -> data/monster_data.js, data/mirror_data.js, data/build_info.json
  2. tools/export_map_images.py      -> maps/*.png
  3. tools/export_monster_images.py  -> monsters/*.png, data/monster_image_map.js
  4. tools/generate_skill_data.py    -> data/skill_data.js

Usage:
  python tools/build_site.py --raw-dir raw --site-dir .
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REQUIRED_RAW = [
    'maplist.dat', 'job2.dat', 'skill2.dat', 'effect_data.dat',
    os.path.join('map'), os.path.join('monsters'),
]

STEPS = [
    ('monster data / mirror analysis', 'generate_monster_data.py'),
    ('map images', 'export_map_images.py'),
    ('monster images', 'export_monster_images.py'),
    ('skill data', 'generate_skill_data.py'),
]


def main(argv=None) -> int:
    default_site = os.path.dirname(HERE)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--raw-dir', default=os.path.join(default_site, 'raw'))
    ap.add_argument('--site-dir', default=default_site)
    ap.add_argument('--only', action='append', default=[], help='run only steps whose script name contains this text (repeatable)')
    args = ap.parse_args(argv)

    raw_dir = os.path.abspath(args.raw_dir)
    site_dir = os.path.abspath(args.site_dir)
    missing = [p for p in REQUIRED_RAW if not os.path.exists(os.path.join(raw_dir, p))]
    if missing:
        print(f'ERROR: raw data missing under {raw_dir}: {", ".join(missing)}', file=sys.stderr)
        return 1
    os.makedirs(site_dir, exist_ok=True)

    t0 = time.time()
    for label, script in STEPS:
        if args.only and not any(x in script for x in args.only):
            continue
        print(f'=== [{label}] {script}')
        cmd = [sys.executable, os.path.join(HERE, script), '--raw-dir', raw_dir, '--site-dir', site_dir]
        res = subprocess.run(cmd)
        if res.returncode != 0:
            print(f'ERROR: {script} failed (exit {res.returncode})', file=sys.stderr)
            return res.returncode or 1
    print(f'=== build complete in {time.time() - t0:.1f}s -> {site_dir}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
