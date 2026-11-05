"""
iso_preview.py - render generated LOT sources isometrically with the game's own tile textures,
so a layout can be checked without compiling or starting the game.

    python iso_preview.py <lots_dir> <world_x> <world_y> <w> <h> <out.png> [--maxz N] [--tile 32]
world_x/world_y: top-left tile of the window (absolute game tiles).
"""
import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "tools" / "pack"))
import pzpack  # noqa: E402

TP = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media\texturepacks")
CELL, CH = 256, 8
NCH = CELL // CH
LINE = re.compile(r"^\s+(\d+),(\d+),(\d+) = -?\d+ : (.*)$")


def load_squares(lots: Path, x0, y0, w, h):
    sq = defaultdict(list)
    for cx in range(x0 // CELL, (x0 + w - 1) // CELL + 1):
        for cy in range(y0 // CELL, (y0 + h - 1) // CELL + 1):
            f = lots / f"world_{cx}_{cy}.lotpack.source"
            if not f.exists():
                continue
            chunk = None
            for ln in f.read_text(encoding="utf-8").splitlines():
                if ln.startswith("chunk "):
                    chunk = int(ln.split()[1])
                    continue
                m = LINE.match(ln)
                if not m or chunk is None:
                    continue
                z, lx, ly = int(m.group(1)), int(m.group(2)), int(m.group(3))
                ax = cx * CELL + (chunk // NCH) * CH + lx
                ay = cy * CELL + (chunk % NCH) * CH + ly
                if x0 <= ax < x0 + w and y0 <= ay < y0 + h:
                    sq[(z, ax, ay)] = [s.strip() for s in m.group(4).split(",")]
    return sq


def render(sq, x0, y0, w, h, maxz=99, tile=32, extra=()):
    P = pzpack.Pack(TP / "Tiles2x.floor.pack", TP / "Tiles2x.pack", *extra)
    k = tile / 128.0                       # 2x textures: 128 px wide tile
    sw, sh = int(128 * k), int(256 * k)
    cache = {}

    def spr(name):
        if name not in cache:
            # vegetation_trees_01_* are erosion placeholders the game swaps for real trees at load
            real = f"e_americanlinden_1_{8 + int(name.rsplit('_', 1)[1]) % 4}" if name.startswith("vegetation_trees_01_") else name
            im = P.get(real)
            cache[name] = im.resize((sw, sh), Image.LANCZOS) if im else None
        return cache[name]
    zs = [z for z, _, _ in sq if z <= maxz] or [0]
    top = max(zs)
    W = int((w + h) * 64 * k) + sw
    H = int((w + h) * 32 * k + (top + 1) * 192 * k) + sh
    img = Image.new("RGBA", (W, H), (20, 20, 25, 255))
    ox, oy = int(h * 64 * k) + sw // 2, int((top + 1) * 192 * k)
    keys = sorted((k_ for k_ in sq if k_[0] <= maxz), key=lambda t: (t[0], t[1] + t[2], t[1]))
    for z, x, y in keys:
        lx, ly = x - x0, y - y0
        sx = ox + int((lx - ly) * 64 * k)
        sy = oy + int((lx + ly) * 32 * k - z * 192 * k)
        for name in sq[(z, x, y)]:
            im = spr(name)
            if im is not None:
                img.alpha_composite(im, (sx - sw // 2, sy - int(192 * k)))
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lots", type=Path)
    ap.add_argument("x", type=int)
    ap.add_argument("y", type=int)
    ap.add_argument("w", type=int)
    ap.add_argument("h", type=int)
    ap.add_argument("out", type=Path)
    ap.add_argument("--maxz", type=int, default=99)
    ap.add_argument("--tile", type=int, default=32)
    ap.add_argument("--pack", action="append", default=[])
    a = ap.parse_args()
    sq = load_squares(a.lots, a.x, a.y, a.w, a.h)
    render(sq, a.x, a.y, a.w, a.h, a.maxz, a.tile, a.pack).convert("RGB").save(a.out)
    print("squares", len(sq), "->", a.out)


if __name__ == "__main__":
    main()
