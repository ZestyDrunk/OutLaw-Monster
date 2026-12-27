#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Convert raw map terrain images (*.rmd.tga) to web PNGs under maps/.

- Input : <raw-dir>/map/**/*.rmd.tga (recursive)
- Output: <site-dir>/maps/<rmd stem>.png  (e.g. [000]T01.rmd.tga -> [000]T01.png)
- Long side is limited to --max-size (default 1024 px); smaller images are kept.
- TGA images are 16bpp; Pillow reads them directly.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    print('Pillow is required: pip install Pillow', file=sys.stderr)
    raise SystemExit(1)

TGA_SUFFIX = '.rmd.tga'


def output_name(tga_name: str) -> str:
    if tga_name.lower().endswith(TGA_SUFFIX):
        return tga_name[:-len(TGA_SUFFIX)] + '.png'
    return os.path.splitext(tga_name)[0] + '.png'


def convert_one(src: str, dst: str, max_size: int) -> tuple[int, int]:
    with Image.open(src) as im:
        im.load()
        if im.mode in ('RGBA', 'LA'):
            if im.getchannel('A').getextrema() == (255, 255):
                im = im.convert('RGB')
            else:
                im = im.convert('RGBA')
        else:
            im = im.convert('RGB')
        if max(im.size) > max_size:
            im.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        im.save(dst, format='PNG', optimize=True, compress_level=9)
        return im.size


def export(raw_dir: str, site_dir: str, max_size: int = 1024) -> dict:
    t0 = time.time()
    map_dir = os.path.join(raw_dir, 'map')
    out_dir = os.path.join(site_dir, 'maps')
    os.makedirs(out_dir, exist_ok=True)
    files = []
    for root, _dirs, names in os.walk(map_dir):
        for n in names:
            if n.lower().endswith(TGA_SUFFIX):
                files.append(os.path.join(root, n))
    files.sort(key=lambda p: os.path.relpath(p, map_dir).lower())
    errors = []
    total_bytes = 0
    # Remove stale PNGs that no longer have a TGA source.
    expected = {output_name(os.path.basename(p)) for p in files}
    for n in os.listdir(out_dir):
        if n.lower().endswith('.png') and n not in expected:
            os.remove(os.path.join(out_dir, n))
    for i, src in enumerate(files, 1):
        dst = os.path.join(out_dir, output_name(os.path.basename(src)))
        try:
            convert_one(src, dst, max_size)
            total_bytes += os.path.getsize(dst)
        except Exception as exc:
            errors.append((os.path.basename(src), str(exc)))
        if i % 100 == 0 or i == len(files):
            print(f'  map images {i}/{len(files)}')
    print(f'maps/: {len(files) - len(errors)} PNG ({total_bytes / 1024 / 1024:.1f}MB) errors={len(errors)} elapsed={time.time() - t0:.1f}s')
    for name, err in errors[:10]:
        print('  ERR', name, err)
    return {'files': len(files), 'errors': errors}


def main(argv=None) -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    default_site = os.path.dirname(here)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--raw-dir', default=os.path.join(default_site, 'raw'))
    ap.add_argument('--site-dir', default=default_site)
    ap.add_argument('--max-size', type=int, default=1024)
    args = ap.parse_args(argv)
    res = export(args.raw_dir, args.site_dir, args.max_size)
    return 1 if res['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
