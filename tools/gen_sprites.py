"""Write tiny pixel-art PNG icons for shop items and common effects."""
from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "icons"
SHOP = ROOT / "data" / "shop_items.json"


def png_rgba(width: int, height: int, pixels: list[tuple[int, int, int, int]]) -> bytes:
    raw = b""
    for y in range(height):
        raw += b"\x00"
        for x in range(width):
            r, g, b, a = pixels[y * width + x]
            raw += bytes((r, g, b, a))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def hash_color(key: str) -> tuple[int, int, int]:
    h = 2166136261
    for ch in key:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    r = 80 + (h & 0x7F)
    g = 60 + ((h >> 8) & 0x7F)
    b = 90 + ((h >> 16) & 0x7F)
    return r, g, b


def make_icon(key: str) -> bytes:
    size = 16
    base = hash_color(key)
    pixels = []
    for y in range(size):
        for x in range(size):
            if x in (0, size - 1) or y in (0, size - 1):
                pixels.append((20, 10, 28, 255))
            elif (x + y) % 4 == 0:
                pixels.append((min(255, base[0] + 40), min(255, base[1] + 20), min(255, base[2] + 40), 255))
            else:
                pixels.append((*base, 255))
    cx, cy = 8, 8
    for y in range(size):
        for x in range(size):
            if abs(x - cx) + abs(y - cy) <= 3:
                i = y * size + x
                pixels[i] = (255, 230, 120, 255)
    return png_rgba(size, size, pixels)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ids = []
    if SHOP.exists():
        ids.extend(item["id"] for item in json.loads(SHOP.read_text(encoding="utf-8")))
    ids.extend([
        "double_damage_wrong", "half_score_gain", "extra_damage_wrong_answer",
        "reckless_sacrifice", "traitor_mark", "traitor_bonus", "echo_room_buff",
        "leader_protected", "debt_risk", "silent_tower_buff", "silent_tower_debuff",
        "bonded", "echo_cave_buff", "doubt_shackles_active", "logo",
    ])
    for item_id in ids:
        (OUT / f"{item_id}.png").write_bytes(make_icon(item_id))
    (ROOT / "static" / "images").mkdir(parents=True, exist_ok=True)
    (ROOT / "static" / "images" / "logo.png").write_bytes(make_icon("logo"))
    print("wrote", len(ids), "icons")


if __name__ == "__main__":
    main()
