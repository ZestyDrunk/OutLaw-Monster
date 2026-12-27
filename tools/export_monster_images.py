#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render monster sprites from raw SAD / PLT files into monsters/*.png.

- Reads the species list from data/monster_data.js (only species used on the site)
- Maps job2 Body -> base SAD via tools/body_sad_table.json
- Variation (`<base>_01.sad` ...) layers are composited on top of the base sprite
- Palette (`<base>.plt`) is selected by job2 Palette
- Output: <site>/monsters/<sad>__p<palette>.png and <site>/data/monster_image_map.js
"""
from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import time
from dataclasses import dataclass
from pathlib import Path

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

READY_ANM = 2
MAGIC_NEW_TYPE = 0x12344321


class SadError(Exception):
    """SAD loading / rendering failure."""


@dataclass(frozen=True)
class SpriteFrame:
    start: int
    end: int
    width: int
    height: int
    left: int
    top: int


@dataclass(frozen=True)
class Animation:
    index: int
    frame_count: int
    anm_type: int
    direct_count: int
    sprites: tuple[int, ...]
    is_refit: bool = False
    refit_positions: tuple[tuple[int, int], ...] = ()


class SadFile:
    """Legacy 8/16-bit SAD sprite reader (static READY pose)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.raw = self.path.read_bytes()
        self.frames: list[SpriteFrame] = []
        self.animations: list[Animation] = []
        self.embedded_palette: bytes | None = None
        self.refit_pos: tuple[int, int] = (0, 0)
        self._parse_header()
        self._parse_frames()
        self._parse_animations()

    def _u8(self, off):
        return self.raw[off]

    def _u16(self, off):
        return struct.unpack_from('<H', self.raw, off)[0]

    def _i16(self, off):
        return struct.unpack_from('<h', self.raw, off)[0]

    def _u32(self, off):
        return struct.unpack_from('<I', self.raw, off)[0]

    def _i32(self, off):
        return struct.unpack_from('<i', self.raw, off)[0]

    def _parse_header(self):
        if len(self.raw) < 0x40:
            raise SadError(f'{self.path.name}: SAD header too short')
        if self._u32(0) == MAGIC_NEW_TYPE:
            raise SadError(f'{self.path.name}: new-format SAD is not supported')
        self.image_count = self._u16(0x38)
        self.anm_count = self._u8(0x36)
        self.high_color = self._u8(0x3F) == 16
        self.has_shadow = bool(self._u8(0x3D))
        self.has_layer = bool(self._u8(0x3C))
        if self.image_count <= 0 or self.image_count > 20000:
            raise SadError(f'{self.path.name}: invalid ImageCount ({self.image_count})')
        if self.anm_count <= 0 or self.anm_count > 64:
            raise SadError(f'{self.path.name}: invalid AnmCount ({self.anm_count})')
        self.pixel_len = 2 if self.high_color else 1
        self.offsets_start = 0x40 if self.high_color else 0x240
        if not self.high_color:
            if self.offsets_start + 512 > len(self.raw):
                raise SadError(f'{self.path.name}: palette missing')
            self.embedded_palette = bytes(self.raw[0x40:0x240])
        if self.offsets_start + (self.image_count + 1) * 4 > len(self.raw):
            raise SadError(f'{self.path.name}: image offset table invalid')

    def _parse_frames(self):
        n = self.image_count
        offsets = struct.unpack_from(f'<{n + 1}I', self.raw, self.offsets_start)
        sprite_start = self.offsets_start + (n + 1) * 4
        total = offsets[-1] * self.pixel_len
        if total < 0 or sprite_start + total > len(self.raw):
            raise SadError(f'{self.path.name}: image data range invalid')
        self.sprite_start = sprite_start
        self.sprite_offsets = offsets
        for i in range(n):
            start = sprite_start + offsets[i] * self.pixel_len
            end = sprite_start + offsets[i + 1] * self.pixel_len
            if start + 8 > len(self.raw):
                raise SadError(f'{self.path.name}: frame {i} offset invalid')
            width = self._u16(start)
            height = self._u16(start + 2)
            if width == 0 or height == 0:
                width = height = 0
                left = top = 0
            else:
                left = self._i16(start + 4)
                top = self._i16(start + 6)
            self.frames.append(SpriteFrame(start, end, width, height, left, top))

    def _skip_block(self, pos, count):
        if pos + (count + 1) * 4 > len(self.raw):
            raise SadError(f'{self.path.name}: extra block offset table invalid')
        size = self._u32(pos + count * 4)
        end = pos + (count + 1) * 4 + size
        if end < pos or end > len(self.raw):
            raise SadError(f'{self.path.name}: extra block range invalid')
        return end

    def _parse_animations(self):
        pos = self.frames[-1].end if self.frames else 0
        if self.has_shadow:
            pos = self._skip_block(pos, self.image_count)
        if self.has_layer:
            pos = self._skip_block(pos, self.image_count)
        else:
            if pos + self.image_count * 4 + 4 > len(self.raw):
                raise SadError(f'{self.path.name}: layer skip invalid')
            size = self._u32(pos + self.image_count * 4)
            pos += self.image_count * 4 + 4 + size
            if pos > len(self.raw):
                raise SadError(f'{self.path.name}: layer skip range invalid')
        if pos + 60 > len(self.raw):
            raise SadError(f'{self.path.name}: animation header invalid')
        self.refit_pos = (self._i32(pos + 40), self._i32(pos + 44))
        pos += 60
        for index in range(self.anm_count):
            if pos + 4 > len(self.raw):
                raise SadError(f'{self.path.name}: animation {index} truncated')
            frame_count = self._u32(pos)
            pos += 4
            if frame_count == 0:
                self.animations.append(Animation(index, 0, 0, 0, ()))
                continue
            if frame_count > 100000:
                raise SadError(f'{self.path.name}: animation {index} frame count invalid')
            if pos + 32 > len(self.raw):
                raise SadError(f'{self.path.name}: animation {index} info invalid')
            anm_type = self._i32(pos)
            direct_count = self._i32(pos + 4)
            is_release = self._i32(pos + 20) != 0
            is_refit = self._i32(pos + 24) != 0
            pos += 32
            if direct_count <= 0 or direct_count > 64:
                raise SadError(f'{self.path.name}: animation {index} direction count invalid')
            pos += frame_count  # IsEvent
            sprite_count = frame_count * direct_count
            if pos + sprite_count * 2 > len(self.raw):
                raise SadError(f'{self.path.name}: animation {index} sprite table invalid')
            sprites = struct.unpack_from(f'<{sprite_count}H', self.raw, pos)
            pos += sprite_count * 2
            pos += sprite_count  # BackFrame
            if is_release:
                pos += direct_count * 4
            refit_positions: tuple[tuple[int, int], ...] = ()
            if is_refit:
                if pos + sprite_count * 4 > len(self.raw):
                    raise SadError(f'{self.path.name}: animation {index} refit table invalid')
                raw_positions = struct.unpack_from(f'<{sprite_count * 2}h', self.raw, pos)
                refit_positions = tuple(zip(raw_positions[0::2], raw_positions[1::2]))
                pos += sprite_count * 4
            if pos > len(self.raw):
                raise SadError(f'{self.path.name}: animation {index} range invalid')
            self.animations.append(Animation(index, frame_count, anm_type, direct_count,
                                             sprites, is_refit, refit_positions))

    def choose_animation(self) -> Animation:
        if len(self.animations) > READY_ANM:
            ready = self.animations[READY_ANM]
            if ready.frame_count > 0:
                return ready
        for animation in self.animations:
            if animation.frame_count > 0:
                return animation
        raise SadError(f'{self.path.name}: no usable animation')

    @staticmethod
    def preferred_direction(animation: Animation) -> int:
        count = animation.direct_count
        if count >= 16:
            return 10  # SW
        if count >= 8:
            return 5   # SW
        if count == 4:
            return 2   # S
        if count == 2:
            return 1 if animation.anm_type == 2 else 0
        return 0

    def choose_sprite(self, animation: Animation) -> tuple[int, int]:
        frame_count = animation.frame_count
        direct_count = animation.direct_count
        first = self.preferred_direction(animation)
        candidates = [first] + [d for d in range(direct_count) if d != first]
        for direct in candidates:
            pos = direct * frame_count
            if pos >= len(animation.sprites):
                continue
            sprite_index = animation.sprites[pos]
            if 0 <= sprite_index < len(self.frames):
                frame = self.frames[sprite_index]
                if frame.width > 0 and frame.height > 0:
                    return sprite_index, direct
        for pos, sprite_index in enumerate(animation.sprites):
            if 0 <= sprite_index < len(self.frames):
                frame = self.frames[sprite_index]
                if frame.width > 0 and frame.height > 0:
                    return sprite_index, pos // frame_count
        raise SadError(f'{self.path.name}: no drawable frame')

    def frame_offset(self, animation: Animation, direct: int, sprite_index: int) -> tuple[int, int]:
        x, y = self.refit_pos
        if animation.is_refit:
            pos = direct * animation.frame_count
            if 0 <= pos < len(animation.refit_positions):
                refit_x, refit_y = animation.refit_positions[pos]
                x += refit_x
                y += refit_y
        frame = self.frames[sprite_index]
        return x + frame.left, y + frame.top

    @staticmethod
    def rgba15(color1: int, color2: int) -> tuple[int, int, int, int]:
        r = (color1 & 0x7C) << 1
        g = ((color1 << 8 | color2) & 0x03E0) >> 2
        b = (color2 & 0x1F) << 3
        return r, g, b, 255

    def render(self, sprite_index: int, palette: bytes | None = None) -> Image.Image:
        if Image is None:
            raise SadError('Pillow (PIL) is required')
        if not (0 <= sprite_index < len(self.frames)):
            raise SadError(f'{self.path.name}: sprite index {sprite_index} out of range')
        frame = self.frames[sprite_index]
        width, height = frame.width, frame.height
        if width <= 0 or height <= 0:
            raise SadError(f'{self.path.name}: frame {sprite_index} is empty')
        rgba = bytearray(width * height * 4)
        pos = frame.start + 8
        if self.high_color:
            for h in range(height):
                unity_count = self._u16(pos)
                pos += 2
                w = 0
                for _ in range(unity_count):
                    w += self._u16(pos)
                    pos += 2
                    unity_w = self._u16(pos)
                    pos += 2
                    for _px in range(unity_w):
                        c2 = self.raw[pos]
                        c1 = self.raw[pos + 1]
                        pos += 2
                        if 0 <= w < width:
                            idx = (h * width + w) * 4
                            rgba[idx:idx + 4] = bytes(self.rgba15(c1, c2))
                        w += 1
        else:
            pal = palette if palette is not None else self.embedded_palette
            if pal is None or len(pal) != 512:
                raise SadError(f'{self.path.name}: palette missing')
            for h in range(height):
                unity_count = self._u8(pos)
                pos += 1
                w = 0
                for _ in range(unity_count):
                    w += self._u8(pos)
                    pos += 1
                    unity_w = self._u8(pos)
                    pos += 1
                    for _px in range(unity_w):
                        ref = self._u8(pos)
                        pos += 1
                        c1 = pal[ref * 2 + 1]
                        c2 = pal[ref * 2]
                        if 0 <= w < width:
                            idx = (h * width + w) * 4
                            rgba[idx:idx + 4] = bytes(self.rgba15(c1, c2))
                        w += 1
        return Image.frombytes('RGBA', (width, height), bytes(rgba))


@dataclass
class Job2Breed:
    id: int
    name: str
    body: int
    variation: int
    palette: int


@dataclass
class ImageJob:
    base_sad_path: Path
    variation_sad_path: Path | None
    plt_path: Path | None
    palette_index: int
    output_name: str
    breeds: list[int]

    @property
    def sad_path(self) -> Path:
        return self.variation_sad_path or self.base_sad_path


def composite_images(layers):
    if Image is None:
        raise SadError('Pillow (PIL) is required')
    if not layers:
        raise SadError('nothing to composite')
    max_x = max(x for _, x, _ in layers)
    max_y = max(y for _, _, y in layers)
    width = max(max_x - x + image.width for image, x, _ in layers)
    height = max(max_y - y + image.height for image, _, y in layers)
    canvas = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    for image, x, y in layers:
        canvas.alpha_composite(image, (max_x - x, max_y - y))
    return canvas


def load_job2(path: Path) -> dict[int, Job2Breed]:
    data = Path(path).read_bytes()
    if struct.unpack_from('<I', data, 0)[0] == 0x12345678:
        count, header = struct.unpack_from('<I', data, 8)[0], 12
    else:
        count, header = struct.unpack_from('<I', data, 0)[0], 4
    if header + count * 328 > len(data):
        raise SadError(f'job2.dat size invalid: count={count}')
    result: dict[int, Job2Breed] = {}
    for i in range(count):
        rec = data[header + i * 328:header + (i + 1) * 328]
        idx = struct.unpack_from('<I', rec, 0)[0]
        name = rec[4:36].split(b'\0', 1)[0].decode('cp932', 'replace')
        result[idx] = Job2Breed(
            id=idx,
            name=name,
            body=struct.unpack_from('<H', rec, 0x24)[0],
            variation=struct.unpack_from('<H', rec, 0x26)[0],
            palette=struct.unpack_from('<H', rec, 0x28)[0],
        )
    return result


def load_body_table(path: Path) -> tuple[int, list[str]]:
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    return int(data.get('monster_body_start', 201)), list(data['sad_files'])


def load_used_breed_ids(path: Path) -> set[int]:
    text = Path(path).read_text(encoding='utf-8-sig')
    m = re.search(r'const\s+MONSTER_DATA\s*=\s*(\{.*\});', text, re.S)
    if not m:
        raise SadError(f'MONSTER_DATA not found: {path}')
    data = json.loads(m.group(1))
    return {int(b['id']) for b in data.get('breeds', [])}


def load_plt_palette(path: Path | None, palette_index: int) -> bytes | None:
    if path is None or not Path(path).is_file():
        return None
    data = Path(path).read_bytes()
    if len(data) < 2:
        return None
    count = struct.unpack_from('<H', data, 0)[0]
    if count <= 0:
        return None
    idx = 0 if palette_index == 0xFFFF else int(palette_index)
    idx = max(0, min(idx, count - 1))
    off = 2 + idx * 512
    if off + 512 > len(data):
        return None
    return data[off:off + 512]


def build_image_jobs(job2, used_ids, body_start, body_names, sad_dir):
    missing, warnings = [], []
    jobs: dict[tuple, ImageJob] = {}
    breed_to_job: dict[int, tuple] = {}
    # index SAD/PLT files case-insensitively (Windows-style names in job2 tables)
    sad_lookup = {}
    for p in Path(sad_dir).iterdir():
        if p.is_file():
            sad_lookup[p.name.lower()] = p

    for bid in sorted(used_ids):
        breed = job2.get(bid)
        if breed is None:
            missing.append({'id': bid, 'reason': 'not in job2.dat'})
            continue
        if not (body_start <= breed.body < body_start + len(body_names)):
            missing.append({'id': bid, 'name': breed.name, 'body': breed.body,
                            'variation': breed.variation, 'reason': 'no Body->SAD mapping'})
            continue
        base_name = body_names[breed.body - body_start]
        base_sad_path = sad_lookup.get(base_name.lower())
        if base_sad_path is None:
            missing.append({'id': bid, 'name': breed.name, 'body': breed.body,
                            'variation': breed.variation, 'sad': base_name, 'reason': 'base SAD file missing'})
            continue
        variation_sad_path = None
        if breed.variation:
            variation_name = f'{Path(base_name).stem}_{breed.variation:02d}.sad'
            candidate = sad_lookup.get(variation_name.lower())
            if candidate is not None:
                variation_sad_path = candidate
            else:
                warnings.append(f'{breed.name} (id={bid}): {variation_name} missing, using base SAD only')
        palette = 0 if breed.palette == 0xFFFF else int(breed.palette)
        base_plt = sad_lookup.get(Path(base_name).stem.lower() + '.plt')
        plt_source = variation_sad_path or base_sad_path
        plt_path = base_plt if base_plt is not None else sad_lookup.get(plt_source.stem.lower() + '.plt')
        output_source = variation_sad_path or base_sad_path
        output_name = f'{output_source.stem}__p{palette}.png'
        key = (str(base_sad_path.resolve()),
               str(variation_sad_path.resolve()) if variation_sad_path else '',
               str(plt_path.resolve()) if plt_path else '', palette)
        job = jobs.get(key)
        if job is None:
            job = ImageJob(base_sad_path=base_sad_path, variation_sad_path=variation_sad_path,
                           plt_path=plt_path, palette_index=palette, output_name=output_name, breeds=[])
            jobs[key] = job
        job.breeds.append(bid)
        breed_to_job[bid] = key
    return breed_to_job, jobs, missing, warnings


def export_images(raw_dir: Path, site_dir: Path, body_table: Path, dry_run: bool = False) -> dict:
    t0 = time.time()
    job2 = load_job2(raw_dir / 'job2.dat')
    body_start, body_names = load_body_table(body_table)
    used_ids = load_used_breed_ids(site_dir / 'data' / 'monster_data.js')
    sad_dir = raw_dir / 'monsters'
    breed_to_job, jobs, missing, warnings = build_image_jobs(job2, used_ids, body_start, body_names, sad_dir)

    cache: dict[Path, SadFile] = {}
    images, errors = [], []
    map_entries: dict[str, str] = {}
    out_dir = site_dir / 'monsters'
    out_dir.mkdir(parents=True, exist_ok=True)

    for number, (key, job) in enumerate(sorted(jobs.items(), key=lambda kv: kv[1].output_name), 1):
        try:
            base_sad = cache.get(job.base_sad_path)
            if base_sad is None:
                base_sad = SadFile(job.base_sad_path)
                cache[job.base_sad_path] = base_sad
            animation = base_sad.choose_animation()
            sprite_index, direct = base_sad.choose_sprite(animation)
            palette = load_plt_palette(job.plt_path, job.palette_index)
            base_image = base_sad.render(sprite_index, palette)
            base_offset = base_sad.frame_offset(animation, direct, sprite_index)
            layers = [(base_image, base_offset[0], base_offset[1])]

            variation_sad = None
            if job.variation_sad_path is not None:
                try:
                    variation_sad = cache.get(job.variation_sad_path)
                    if variation_sad is None:
                        variation_sad = SadFile(job.variation_sad_path)
                        cache[job.variation_sad_path] = variation_sad
                    cand = variation_sad.animations[animation.index] if animation.index < len(variation_sad.animations) else None
                    if cand is None or cand.frame_count <= 0:
                        warnings.append(f'{job.output_name}: variation SAD lacks animation {animation.index}; base only')
                    elif direct >= cand.direct_count:
                        warnings.append(f'{job.output_name}: variation SAD lacks direction {direct}; base only')
                    else:
                        pos = direct * cand.frame_count
                        if pos >= len(cand.sprites):
                            warnings.append(f'{job.output_name}: variation sprite table out of range; base only')
                        else:
                            vsi = cand.sprites[pos]
                            if not (0 <= vsi < len(variation_sad.frames)):
                                warnings.append(f'{job.output_name}: variation sprite index out of range; base only')
                            else:
                                vf = variation_sad.frames[vsi]
                                if vf.width <= 0 or vf.height <= 0:
                                    warnings.append(f'{job.output_name}: variation frame empty; base only')
                                else:
                                    try:
                                        vimage = variation_sad.render(vsi, palette)
                                        voff = variation_sad.frame_offset(cand, direct, vsi)
                                        layers.append((vimage, voff[0], voff[1]))
                                    except Exception as exc:
                                        warnings.append(f'{job.output_name}: variation render failed ({exc}); base only')
                except Exception as exc:
                    warnings.append(f'{job.output_name}: variation SAD load failed ({exc}); base only')

            image = composite_images(layers) if len(layers) > 1 else base_image
            output_path = out_dir / job.output_name
            if not dry_run:
                image.save(output_path, 'PNG', optimize=True)
            rel_path = f'monsters/{job.output_name}'
            for bid in job.breeds:
                map_entries[str(bid)] = rel_path
            images.append({
                'file': rel_path, 'sad': job.sad_path.name, 'base_sad': job.base_sad_path.name,
                'variation_sad': job.variation_sad_path.name if job.variation_sad_path else None,
                'palette': job.palette_index, 'breeds': job.breeds, 'composite': len(layers) > 1,
                'width': image.width, 'height': image.height,
            })
            if number % 50 == 0 or number == len(jobs):
                print(f'  monster images {number}/{len(jobs)}')
        except Exception as exc:
            errors.append({'sad': job.sad_path.name, 'base_sad': job.base_sad_path.name,
                           'palette': job.palette_index, 'breeds': job.breeds, 'error': str(exc)})
            print(f'  ERROR {job.sad_path.name} p{job.palette_index}: {exc}')

    if not dry_run:
        lines = ['// Auto-generated by tools/export_monster_images.py', 'const MONSTER_IMAGES = {']
        for bid in sorted(map_entries, key=lambda x: int(x)):
            lines.append(f'  "{bid}": {json.dumps(map_entries[bid], ensure_ascii=False)},')
        lines.append('};')
        (site_dir / 'data' / 'monster_image_map.js').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')

    # Remove stale PNGs no longer referenced.
    if not dry_run:
        keep = {Path(x['file']).name for x in images}
        for p in out_dir.iterdir():
            if p.is_file() and p.name not in keep:
                p.unlink()

    manifest = {
        'used_breeds': len(used_ids), 'image_jobs': len(jobs), 'generated_images': len(images),
        'mapped_breeds': len(map_entries), 'missing': missing, 'warnings': warnings, 'errors': errors,
        'images': images,
    }
    print(f'monsters/: jobs={len(jobs)} images={len(images)} mapped_breeds={len(map_entries)}/{len(used_ids)} '
          f'missing={len(missing)} warnings={len(warnings)} errors={len(errors)} elapsed={time.time() - t0:.1f}s')
    for m in missing[:8]:
        print('  MISSING', m)
    for w in warnings[:8]:
        print('  WARN', w)
    return manifest


def main(argv=None) -> int:
    here = Path(__file__).resolve().parent
    default_site = here.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--raw-dir', type=Path, default=default_site / 'raw')
    ap.add_argument('--site-dir', type=Path, default=default_site)
    ap.add_argument('--body-table', type=Path, default=here / 'body_sad_table.json')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)
    try:
        manifest = export_images(args.raw_dir, args.site_dir, args.body_table, args.dry_run)
    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 1 if manifest['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
