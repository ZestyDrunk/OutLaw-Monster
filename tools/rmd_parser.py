# -*- coding: utf-8 -*-
"""Parser for Red Stone map files (.rmd) and scenario data (job2.dat).

Supports the scenario versions found in the OutLawStone asset cache
(4.4 / 4.8 / 5.3 / 5.4 / 5.7 / 5.9 / 6.0 / 6.1).

Notes on decoding
-----------------
Scenario buffers from version 5.9 onward are XOR-obfuscated per chunk
(same 71-byte cycle as the client's scenario decoder), including files
whose stored decode key maps to 0.  Older versions are stored as-is.
"""
from __future__ import annotations

import struct

# ---------------------------------------------------------------------------
# XOR tables (client scenario decoder tables)
# ---------------------------------------------------------------------------
AUC_DATA_TABLE = bytes([
    0xAF, 0x7E, 0xF5, 0xE7, 0xDD, 0xF9, 0xBE, 0xEE, 0xED, 0xBE, 0xCF, 0xBE, 0x9F, 0xBB, 0x7B, 0xE7,
    0xE7, 0x5F, 0xF5, 0xEE, 0xF5, 0xEE, 0xBE, 0xF6, 0xED, 0xFA, 0x77, 0x3F, 0xE7, 0x9F, 0xEB, 0x3F,
    0xF3, 0xF3, 0xDE, 0xF3, 0x77, 0xDD, 0xF3, 0xE7, 0x7E, 0xEE, 0xED, 0xDD, 0xE7, 0xF5, 0x3F, 0xEB,
    0x3F, 0x3F, 0x7D, 0x77, 0xFA, 0xD7, 0xEB, 0xED, 0xEE, 0xE7, 0x7E, 0xAF, 0x9F, 0xBB, 0xF3, 0xFC,
    0xDE, 0xDE, 0xBE, 0xDE, 0x7E, 0xF9, 0x9F, 0xF5, 0xBD, 0xFC, 0x7D, 0xF9, 0xDE, 0xBD, 0xDB, 0xDE,
    0x6F, 0xFC, 0xE7, 0xAF, 0xBD, 0x5F, 0x7D, 0x6F, 0x7B, 0x77, 0xBD, 0xF6, 0xDB, 0xAF, 0xF6, 0xB7,
    0x6F, 0xB7, 0xBB, 0xCF, 0x9F, 0x5F, 0xF5, 0x7D, 0xFA, 0x7E, 0x7B, 0xE7, 0xF5, 0xDD, 0x5F, 0xCF,
    0x77, 0xEB, 0xDE, 0xF5, 0x5F, 0x6F, 0x77, 0x9F, 0xAF, 0xEE, 0x7B, 0x6F, 0xCF, 0xDD, 0xDD, 0xBE,
    0xFA, 0x9F, 0xCF, 0x7D, 0xCF, 0xBE, 0x7B, 0xFC, 0xF5, 0xDB, 0xDE, 0xE7, 0xEE, 0xF9, 0xF9, 0xDD,
    0xF3, 0xDE, 0xF5, 0xCF, 0x6F, 0xCF, 0xDB, 0xBB, 0xFA, 0xFC, 0xF9, 0xF6, 0xE7, 0xDB, 0xFC, 0xF3,
    0xB7, 0xCF, 0x6F, 0xDD, 0xD7, 0xF9, 0xBB, 0x7D, 0xBD, 0xDD, 0x3F, 0x5F, 0xDE, 0xF6, 0x7E, 0xE7,
    0xFA, 0xBE, 0xCF, 0xE7, 0xAF, 0xFA, 0xBE, 0xFA, 0xEB, 0xBE, 0xAF, 0xE7, 0xBE, 0xDE, 0xF9, 0x3F,
    0xF3, 0x6F, 0xCF, 0x6F, 0xB7, 0xB7, 0xEE, 0xF6, 0xCF, 0xF3, 0x9F, 0xDB, 0x7B, 0xD7, 0xEB, 0xED,
    0x3F, 0xED, 0xF3, 0x77, 0xAF, 0x00, 0x00, 0x00, 0x40, 0x00, 0x00, 0x00, 0x48, 0x00, 0x00, 0x00,
    0xD4, 0x5A, 0xAE, 0x3F, 0x04, 0x00, 0x00, 0x00, 0x6F, 0x00, 0x00, 0x00, 0x40, 0x00, 0x00, 0x00,
    0x49, 0x00, 0x00, 0x00, 0x45, 0x00, 0x00, 0x00, 0xFD, 0xFE, 0x00, 0x00, 0x09, 0x00, 0x00, 0x00,
    0x08, 0x00, 0x00, 0x00, 0x64, 0x00, 0x00, 0x00, 0x64, 0x00, 0x00, 0x00, 0x7B, 0x7D, 0xB7, 0xBD,
    0xAF, 0xBB, 0x3F, 0x7D, 0xDB, 0xAF, 0xEE, 0xB7, 0x7E, 0x7E, 0xF6, 0x77, 0x77, 0xBB, 0xE7, 0x77,
    0x9F, 0x7B, 0xF6, 0x7D, 0xF5, 0xF5, 0x6F, 0x5F, 0xED, 0x7E, 0xDE, 0xF3, 0xF5, 0xF5, 0x9F, 0xDE,
    0xF3, 0xFC, 0xEB, 0xF9, 0x5F, 0xAF, 0xF3, 0xD7, 0xFA, 0xDD, 0x5F, 0xBB, 0xEB, 0xE7, 0xD7, 0xD7,
    0xF3, 0xD7, 0x7B, 0x7D, 0xF5, 0xEB, 0xBB, 0xF5, 0x7E, 0xDD, 0xFA, 0xCF, 0xED, 0xFA, 0xFA, 0xF6,
    0xEE, 0xF6, 0x6F, 0x00, 0x7B, 0x7D, 0xB7, 0xBD, 0xAF, 0xBB, 0x3F, 0x7D, 0xDB, 0xAF, 0xEE, 0xB7,
    0x7E, 0x7E, 0xF6, 0x77, 0x77, 0xBB, 0xE7, 0x77, 0x9F, 0x7B, 0xF6, 0x7D, 0xF5, 0xF5, 0x6F, 0x5F,
    0xED, 0x7E, 0xDE, 0xF3, 0xF5, 0xF5, 0x9F, 0xDE, 0xF3, 0xFC, 0xEB, 0xF9, 0x5F, 0xAF, 0xF3, 0xD7,
    0xFA, 0xDD, 0x5F, 0xBB, 0xEB, 0xE7, 0xD7, 0xD7, 0xF3, 0xD7, 0x7B, 0x7D, 0xF5, 0xEB, 0xBB, 0xF5,
    0x7E, 0xDD, 0xFA, 0xCF, 0xED, 0xFA, 0xFA, 0xF6, 0xEE, 0xF6, 0x6F, 0x00, 0xD0, 0xC0, 0x7C, 0x00,
    0xC0, 0xC0, 0x7C, 0x00, 0xB4, 0xC0, 0x7C, 0x00, 0xA8, 0xC0, 0x7C, 0x00, 0xA0, 0xC0, 0x7C, 0x00,
    0x98, 0xC0, 0x7C, 0x00, 0xA0, 0x31, 0x7D, 0x00,
])

XOR_KEYS = bytes([
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x3F, 0x5F, 0xB7, 0x7D, 0xE7, 0xCF, 0xFA, 0x5F, 0xDB,
    0xCF, 0xAF, 0xDD, 0x7E, 0xEB, 0xEE, 0xED, 0x7E, 0xDE, 0x77, 0xCF, 0x7E, 0xD7, 0xEE, 0xB7, 0xBD,
    0x6F, 0x9F, 0x7D, 0xBE, 0xE7, 0xED, 0x6F, 0xDD, 0xED, 0xDB, 0xF3, 0xDB, 0xAF, 0x3F, 0xDB, 0xEE,
    0xD7, 0x7D, 0xDD, 0x6F, 0x9F, 0x6F, 0xAF, 0x7E, 0x5F, 0x3F, 0x7E, 0xFA, 0x77, 0xBE, 0xFA, 0x9F,
    0xE7, 0xE7, 0xBB, 0xDD, 0xDD, 0xED, 0xE7, 0xEE, 0x9F, 0x7B, 0xEE, 0xAF, 0x5F, 0xAF, 0xBD, 0xBB,
    0x7E, 0x6F, 0x7D, 0xCF, 0xF3, 0x9F, 0x9F, 0xB7, 0xDD, 0xD7, 0xED, 0x7D, 0xBB, 0xDB, 0xBB, 0xDB,
    0x9F, 0xED, 0xBB, 0xBB, 0xEB, 0xDE, 0xAF, 0xDB, 0x5F, 0xFA, 0x6F, 0xB7, 0xCF, 0xBE, 0xDE, 0xAF,
    0xB7, 0xDD, 0xB7, 0xAF, 0x6F, 0xDE, 0xEB, 0xE7, 0x6F, 0x3F, 0xF3, 0xFA, 0xF3, 0xBB, 0xFC, 0x7E,
    0xDD, 0x7E, 0xE7, 0x7E, 0xB7, 0xBE, 0xEE, 0xFA, 0xF9, 0xB7, 0x5F, 0x7B, 0xED, 0x3F, 0x7B, 0x6F,
    0xB7, 0xD7, 0x6F, 0xFC, 0x9F,
])

_AUD_LEN = 272          # AUC_DATA_TABLE[:272] is the lookup area
_XOR_LEN = 201
_CYCLE = 0x47           # 71


def generate_scenario_decode_key(raw_key: int) -> int:
    """raw seed (-1 / 1 / other) -> decode key (0 / 2 / 1)."""
    if raw_key == -1:
        return 0
    return 2 - (1 if raw_key != 1 else 0)


def decode_scenario_buffer(data: bytes, decode_key: int) -> bytes:
    """XOR-decode one scenario chunk (counter restarts at 0 per chunk)."""
    table_offset = decode_key * 0x47
    result = bytearray(len(data))
    enc_counter = 0
    for i, b in enumerate(data):
        idx = enc_counter + table_offset
        xor_b = (AUC_DATA_TABLE[idx % _AUD_LEN] + XOR_KEYS[idx % _XOR_LEN]) & 0xFF
        result[i] = b ^ xor_b
        enc_counter += 1
        if enc_counter >= _CYCLE:
            enc_counter = 0
    return bytes(result)


def decode_text(raw: bytes) -> str:
    """Decode a fixed-size CP932 (Shift_JIS) field up to the first NUL."""
    return raw.split(b'\x00', 1)[0].decode('cp932', 'replace')


# ---------------------------------------------------------------------------
# AreaInfo helpers
# ---------------------------------------------------------------------------
AREA_HEADER_SIZE = 0xA2
AREA_NAME_OFFSET = 0x1A
AREA_NAME_SIZE = 32
AREA_DOOR_LINK_SECRET_OFFSET = 0x3C + 0x24
AREA_KIND_DOOR = 2
AREA_KIND_PORTAL = 3
AREA_KIND_NAMED = 6


def _area_center(body: bytes):
    x1, y1, x2, y2 = struct.unpack_from('<iiii', body, 0x02)
    return int((x1 + x2) / 2), int((y1 + y2) / 2)


# ---------------------------------------------------------------------------
# Map parser
# ---------------------------------------------------------------------------
class RmdMap:
    """Parsed .rmd contents needed by the site generator."""

    def __init__(self, raw: bytes):
        self.raw = raw
        self.data = bytearray(raw)
        self.pos = 0
        self.ver = 0.0
        self.dk = 0
        self.pao = 0
        self.map_name = ''
        self.width = 0
        self.height = 0
        self.version = 0.0
        self.type_flags = 0
        self.npc_groups: dict[int, dict] = {}
        self.group_order: list[int] = []
        self.char_indexes: list[int] = []
        self.npc_singles: list[dict] = []
        self.areas: list[dict] = []
        self._parse()

    # -- primitive readers -------------------------------------------------
    def _u8(self):
        v = self.data[self.pos]
        self.pos += 1
        return v

    def _u16(self):
        v = struct.unpack_from('<H', self.data, self.pos)[0]
        self.pos += 2
        return v

    def _i16(self):
        v = struct.unpack_from('<h', self.data, self.pos)[0]
        self.pos += 2
        return v

    def _u32(self):
        v = struct.unpack_from('<I', self.data, self.pos)[0]
        self.pos += 4
        return v

    def _i32(self):
        v = struct.unpack_from('<i', self.data, self.pos)[0]
        self.pos += 4
        return v

    def _skip(self, n):
        self.pos += n

    def _seek(self, p):
        self.pos = p

    # -- encrypted field readers --------------------------------------------
    def _enc_bytes(self, n):
        if n <= 0:
            return b''
        p = self.pos
        chunk = bytes(self.data[p:p + n])
        if self.ver >= 5.9:
            dec = decode_scenario_buffer(chunk, self.dk)
            self.data[p:p + n] = dec
        else:
            dec = chunk
        self.pos += n
        return dec

    def _enc_read_i32(self):
        return struct.unpack('<i', self._enc_bytes(4))[0]

    def _decrypt_value_i32(self, raw_val):
        if self.ver >= 5.9:
            p = self.pos - 4
            dec = decode_scenario_buffer(struct.pack('<i', raw_val), self.dk)
            self.data[p:p + 4] = dec
            return struct.unpack('<i', dec)[0]
        return raw_val

    # -- nested structures ---------------------------------------------------
    def _karma_item(self):
        dec = self._enc_bytes(0x20)
        flags = struct.unpack_from('<H', dec, 28)[0]
        msg_len = flags & 0x7FFF
        is_unk2 = (flags >> 15) & 1
        if not is_unk2 and msg_len > 0:
            self._enc_bytes(msg_len)

    def _karma(self):
        dec = self._enc_bytes(0x10)
        cmd_count, cond_count, msg_len = struct.unpack_from('<HHH', dec, 4)
        if msg_len > 0:
            self._enc_bytes(msg_len)
        for _ in range(cond_count):
            self._karma_item()
        for _ in range(cmd_count):
            self._karma_item()

    def _event(self):
        dec = self._enc_bytes(0x0C)
        msg_len = struct.unpack_from('<h', dec, 2)[0]
        sel_count, occ_cond_count = struct.unpack_from('<HH', dec, 4)
        if msg_len > 0:
            self._enc_bytes(msg_len)
        for _ in range(occ_cond_count):
            self._karma_item()
        for _ in range(sel_count):
            karma_count = self._u16()
            msg_len2 = self._u16()
            if msg_len2 > 0:
                self._enc_bytes(msg_len2)
            for _ in range(karma_count):
                self._karma()

    def _npc_group(self, struct_length):
        chunk = self._enc_bytes(struct_length)
        iid = struct.unpack_from('<H', chunk, 0x00)[0]
        f0 = struct.unpack_from('<I', chunk, 0x28)[0] if struct_length >= 0x2C else 0
        rec = {
            'internal_id': iid,
            'base_job': struct.unpack_from('<H', chunk, 0x02)[0],
            'min_level': struct.unpack_from('<H', chunk, 0x04)[0],
            'name': decode_text(chunk[0x06:0x1A]),
            'correct_exp': struct.unpack_from('<H', chunk, 0x1A)[0],
            'correct_hp': struct.unpack_from('<H', chunk, 0x1C)[0],
            'correct_ap': struct.unpack_from('<H', chunk, 0x1E)[0],
            'correct_final_damage': struct.unpack_from('<H', chunk, 0x20)[0],
            'scale_x': struct.unpack_from('<H', chunk, 0x22)[0],
            'scale_y': struct.unpack_from('<H', chunk, 0x24)[0],
            'max_level': struct.unpack_from('<H', chunk, 0x26)[0] if struct_length >= 0x28 else 0,
            'job2_index': None,
            # CCharacterBaseInfo flags (offset 0x28, u32)
            'rev': bool(f0 & 0x04000000),          # bit26 IsReviseIntelligence
            'invincible': bool(f0 & 0x01),         # bit0
            'no_drop_gold': bool(f0 & 0x02),       # bit1
            'no_drop_item': bool(f0 & 0x04),       # bit2
            'no_exp': bool(f0 & 0x08),             # bit3
            'key_monster': bool(f0 & 0x1000),      # bit12
            'immune': {
                'stun': bool(f0 & 0x00200000),     # bit21
                'stone': bool(f0 & 0x00400000),    # bit22
                'charm': bool(f0 & 0x00800000),    # bit23
                'freeze': bool(f0 & 0x01000000),   # bit24
                'knockback': bool(f0 & 0x02000000),  # bit25
                'physical': bool(f0 & 0x08000000),  # bit27
                'magic': bool(f0 & 0x10000000),    # bit28
                'confuse': bool(f0 & 0x20000000),  # bit29
            },
            'block_tame': bool(f0 & 0x80000000),   # bit31 IsBlockToTame
        }
        self.npc_groups[iid] = rec
        self.group_order.append(iid)

        event_count = self._i32()
        for _ in range(event_count):
            self._i32()
            karma_count = self._u16()
            comment_len = self._i16()
            if comment_len > 0:
                self._enc_bytes(comment_len)
            for _ in range(karma_count):
                self._karma()

    def _npc_single(self):
        chunk = self._enc_bytes(0xB0)
        self.npc_singles.append({
            'index': struct.unpack_from('<I', chunk, 0x00)[0],
            'internal_id': struct.unpack_from('<H', chunk, 0x04)[0],
            'char_type': struct.unpack_from('<H', chunk, 0x06)[0],
            'direct': struct.unpack_from('<H', chunk, 0x08)[0],
            'pop_speed': struct.unpack_from('<I', chunk, 0x0C)[0],
            'x': struct.unpack_from('<I', chunk, 0x88)[0],
            'y': struct.unpack_from('<I', chunk, 0x8C)[0],
            'name': decode_text(chunk[0x90:0xA0]),
        })
        event_count = self._i16()
        if event_count > 0:
            self._u16()
            self._u16()
            for _ in range(event_count):
                self._event()

    def _area_info(self):
        body = self._enc_bytes(AREA_HEADER_SIZE)
        skip_pos = self._i32() if self.ver > 4.4 else self._i16() + 2
        event_count = self._i16() if skip_pos > 1 else 0
        if event_count > 0:
            self._u32()
            for _ in range(event_count):
                self._event()
        portal_str_off = self._i32()
        portal_text = ''
        if portal_str_off != -1:
            return_pos = self.pos
            target = portal_str_off + self.pao
            if 0 <= target < len(self.data):
                self._seek(target)
                str_len = self._i32()
                if 0 <= str_len < 500:
                    portal_text = decode_text(bytes(self.data[self.pos:self.pos + str_len]))
                self._skip(str_len + 1)
            self._seek(return_pos)
        self.areas.append({'body': body, 'text': portal_text, 'portal_str_off': portal_str_off})

    def _shop(self):
        self._skip(0x38)
        self._u16()
        self._u16()
        self._u32()
        self._u16()
        self._u16()
        if self.ver >= 5.4:
            self._u16()
        item_count = self._u16()
        for _ in range(item_count):
            self._skip(4 + 2 + 1 + 1 + 2 + 12 + 4 + 2 + 2 + 2 + 4)

    # -- top-level -----------------------------------------------------------
    def _parse(self):
        data = self.data
        p = self.pos
        file_size = struct.unpack_from('<I', data, p)[0]
        p += 4
        self.pao = struct.unpack_from('<i', data, p)[0]
        p += 4
        scenario_raw = bytes(data[p:p + 0x38])
        p += 0x38
        version_str = scenario_raw[24:27].decode('ascii', 'replace').strip('\x00')
        try:
            self.ver = float(version_str)
        except ValueError:
            self.ver = 0.0
        self.version = self.ver
        field_offset = struct.unpack_from('<i', data, p)[0]
        p += 4
        # MapHeader (200 bytes)
        self.width, self.height = struct.unpack_from('<II', data, p)
        p += 8
        self.map_name = decode_text(bytes(data[p:p + 0x40]))
        p += 0x40
        p += 4          # unknown_0
        self.type_flags = data[p]
        p += 1          # TypeAndFlags
        p += 1          # MinimapAndOther
        p += 4 + 4      # unknown_1, unknown_2
        p += 0x3A       # unknown_3
        p += 4          # unknown_4
        p += 12 + 12    # magic_decline / magic_rising
        p += 0x1C       # unknown_5

        if self.ver > 6.0:
            raw_key = struct.unpack_from('<i', data, p)[0]
            p += 4
            self.dk = generate_scenario_decode_key(raw_key)
        else:
            self.dk = 0

        p += 4                           # unknown_x
        p += self.width * self.height * 6   # tile data
        door_num = struct.unpack_from('<i', data, p)[0]
        p += 4 + door_num * 8
        p += self.width * self.height    # block map
        next_offset = struct.unpack_from('<i', data, p)[0]
        self.pos = next_offset

        # Target 1: NpcLength (charIndexes -> job2 index per group)
        raw_next = self._i32()
        n_npc = self._decrypt_value_i32(raw_next)
        if not (0 <= n_npc <= 10000):
            raise ValueError(f'NpcLength out of range: {n_npc} (pos=0x{self.pos - 4:X}, ver={self.ver})')
        char_bytes = self._enc_bytes(n_npc * 2)
        self.char_indexes = list(struct.unpack(f'<{n_npc}H', char_bytes)) if n_npc > 0 else []

        # Target 2: NpcGroupInfo
        self._i32()
        struct_len = self._i32() if self.ver > 5.4 else 0x2C
        for _ in range(n_npc):
            self._npc_group(struct_len)
        # MapActorGroup.base_job (group struct +0x02) is the authoritative job2
        # index.  Some maps (towns / special fields) store unusable values in the
        # charIndexes table for groups past the first ~28 entries; keep both so
        # the generator can fall back to charIndexes only when needed.
        for i, iid in enumerate(self.group_order):
            if iid not in self.npc_groups:
                continue
            g = self.npc_groups[iid]
            ci = self.char_indexes[i] if i < len(self.char_indexes) else None
            g['char_index'] = ci
            g['job2_index'] = g['base_job'] if g['base_job'] else ci

        # Target 3: NpcSingleInfo
        self._i32()
        n_singles = self._enc_read_i32()
        if not (0 <= n_singles <= 100000):
            raise ValueError(f'NpcSingleInfo count out of range: {n_singles} (pos=0x{self.pos - 4:X})')
        for _ in range(n_singles):
            self._npc_single()

        # Target 4: AreaInfo
        raw_next = self._i32()
        n_areas = self._decrypt_value_i32(raw_next)
        if not (0 <= n_areas <= 100000):
            raise ValueError(f'AreaInfo count out of range: {n_areas} (pos=0x{self.pos - 4:X})')
        for _ in range(n_areas):
            self._area_info()

        # Target 5: ShopInfo
        self._i32()
        n_shops = self._i16()
        for _ in range(n_shops):
            self._shop()

        self.file_size = file_size
        self.field_offset = field_offset


def collect_area_markers(areas):
    portals, secret_entrances, named_areas = [], [], []
    for area in areas or []:
        body = area.get('body') or b''
        if len(body) < AREA_HEADER_SIZE:
            continue
        kind = struct.unpack_from('<H', body, 0x12)[0]
        if kind == AREA_KIND_PORTAL:
            x, y = _area_center(body)
            to = str(area.get('text') or '').replace('\\', '/').strip().strip('\x00')
            portals.append({'x': x, 'y': y, 'to': to.split('/')[-1].strip() if to else ''})
        elif kind == AREA_KIND_DOOR:
            link_secret = struct.unpack_from('<H', body, AREA_DOOR_LINK_SECRET_OFFSET)[0]
            if link_secret not in (0, 0xFFFF):
                x, y = _area_center(body)
                secret_entrances.append({'x': x, 'y': y})
        elif kind == AREA_KIND_NAMED:
            name = decode_text(body[AREA_NAME_OFFSET:AREA_NAME_OFFSET + AREA_NAME_SIZE]).strip()
            if name:
                x, y = _area_center(body)
                named_areas.append({'x': x, 'y': y, 'name': name})
    return portals, secret_entrances, named_areas


# ---------------------------------------------------------------------------
# job2.dat
# ---------------------------------------------------------------------------
RACE = {0: 'アンデッド', 1: '人間', 2: '悪魔', 3: '動物', 4: '神獣'}
LINEAGE = {
    0: '一般１', 1: '一般２', 2: '一般３', 3: '一般４',
    4: 'セミボス１', 5: 'セミボス２', 6: 'セミボス３',
    7: 'ボス１', 8: 'ボス２', 9: 'ボス３',
}


def parse_job2(data: bytes) -> dict[int, dict]:
    """Parse job2.dat (u32 count + 328-byte records, or magic header variant)."""
    u32 = lambda buf, o: struct.unpack_from('<I', buf, o)[0]
    u16 = lambda buf, o: struct.unpack_from('<H', buf, o)[0]
    i16 = lambda buf, o: struct.unpack_from('<h', buf, o)[0]

    if u32(data, 0) == 0x12345678:
        count, header = u32(data, 8), 12
    else:
        count, header = u32(data, 0), 4
    if header + count * 328 > len(data):
        raise ValueError(f'job2.dat size mismatch: count={count}')
    breeds: dict[int, dict] = {}
    for i in range(count):
        rec = data[header + i * 328: header + (i + 1) * 328]
        idx = struct.unpack_from('<I', rec, 0)[0]
        flags46 = u16(rec, 46)
        tame_flags = u16(rec, 0x2A)
        drops = []
        for d in range(10):
            o = 94 + d * 8
            typ, cf, prob = u16(rec, o), u16(rec, o + 2), struct.unpack_from('<I', rec, o + 4)[0]
            if typ != 0xFFFF and prob > 0:
                drops.append({'item_type': typ, 'count': cf & 0x3FF, 'flags': cf >> 10, 'prob': prob})
        skills = []
        for s in range(10):
            o = 174 + s * 4
            sid, lv = u16(rec, o), u16(rec, o + 2)
            if sid != 0xFFFF and sid > 0:
                skills.append({'id': sid, 'lv': lv})
        race_id = u16(rec, 50)
        lineage_id = u16(rec, 78)
        breeds[idx] = {
            'id': idx,
            'name': rec[4:36].split(b'\x00', 1)[0].decode('cp932', 'replace'),
            'body': u16(rec, 0x24),
            'variation': u16(rec, 0x26),
            'palette': u16(rec, 0x28),
            'race_id': race_id,
            'race': RACE.get(race_id, str(race_id)),
            'lineage_id': lineage_id,
            'lineage': LINEAGE.get(lineage_id, str(lineage_id)),
            'sf': u16(rec, 52),
            'rev': bool(flags46 & 0x40),              # IsReviseIntCalc
            'tame': bool(tame_flags & 0x01),          # IsEnableTameMonster
            'tame_res': (tame_flags >> 1) & 0x7FFF,   # TameResistanceValue
            'tame_rebirth': (flags46 >> 7) & 0x07,    # RequireRebirthCountForTame
            'lb': u16(rec, 264),
            'sb': u16(rec, 266),
            'dhp': struct.unpack_from('<I', rec, 252)[0],
            'dcp': struct.unpack_from('<I', rec, 256)[0],
            'str': u16(rec, 268),
            'agi': u16(rec, 270),
            'con': u16(rec, 272),
            'wis': u16(rec, 274),
            'int': u16(rec, 276),
            'cha': u16(rec, 278),
            'lck': u16(rec, 280),
            'atk_min': u16(rec, 284),
            'atk_max': u16(rec, 286),
            'atk_min_g': u16(rec, 54),
            'atk_max_g': u16(rec, 56),
            'def': u16(rec, 288),
            'db': u16(rec, 58),
            'move_spd': u16(rec, 60),
            'atk_spd': u16(rec, 62),
            'blocking': u16(rec, 72),
            'limit_level': u16(rec, 74),
            'fatal': i16(rec, 80),
            'dec': i16(rec, 82),
            'exp': struct.unpack_from('<I', rec, 84)[0],
            'mag': [i16(rec, 292 + j * 2) for j in range(6)],
            'abn': [i16(rec, 304 + j * 2) for j in range(9)],
            'all_abn': i16(rec, 322),
            'all_dec': i16(rec, 324),
            'all_sp': i16(rec, 326),
            'drops': drops,
            'skills': skills,
            'maps': [],
        }
    return breeds
