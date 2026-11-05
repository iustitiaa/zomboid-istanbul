"""Top-down (map-like) render of LOT sources: each tile coloured by the average colour of its top-most sprite."""
import sys
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parent))
import iso_preview as I

_cache = {}


def sprite_color(P, name):
    if name not in _cache:
        real = f"e_americanlinden_1_{8 + int(name.rsplit('_', 1)[1]) % 4}" if name.startswith("vegetation_trees_01_") else name
        im = P.get(real)
        if im is None:
            _cache[name] = None
        else:
            a = np.asarray(im, np.float32)
            m = a[..., 3] > 128
            _cache[name] = tuple(a[m][:, :3].mean(0)) if m.any() else None
    return _cache[name]


def topdown(sq, x0, y0, w, h):
    P = I.pzpack.Pack(I.TP / "Tiles2x.floor.pack", I.TP / "Tiles2x.pack")
    img = np.zeros((h, w, 3), np.float32)
    top = {}
    for (z, x, y), spr in sq.items():
        if (x, y) not in top or z >= top[(x, y)][0]:
            top[(x, y)] = (z, spr)
    for (x, y), (z, spr) in top.items():
        col = None
        for s in reversed(spr):           # last drawn sprite that has colour
            if "trafficlines" in s or "curbs" in s:
                continue
            col = sprite_color(P, s)
            if col:
                break
        if col:
            shade = 1.0 + 0.04 * z      # taller = a touch lighter
            img[y - y0, x - x0] = np.clip(np.array(col) * shade, 0, 255)
    return Image.fromarray(img.astype(np.uint8))
