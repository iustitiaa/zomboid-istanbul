"""
facades.py - Istanbul apartment facades instead of the game's American clapboard walls.

Every wall piece keeps the shape (alpha) of the game's own wall tile (walls_exterior_house_02_32..43, so
walls, windows and doors line up exactly as before), but the surface is painted: smooth plaster in Istanbul
colours, a horizontal storey band (kat silmesi) at each floor line, and on window pieces a white roller-shutter
box (panjur kutusu) above the opening and a marble sill (denizlik) below it.

Balconies (concrete slab + steel railing, Blender models balkon_n / balkon_w) hang on the street faces.
"""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

TR_WALLS = "ist_tr_walls"
SRC = "walls_exterior_house_02_"
# slot -> source index in the 12-slot layout (0 W, 1 N, 2 NW corner, 3 pillar, 8/9 window W/N, 10/11 door W/N)
SLOTS = {0: 32, 1: 33, 2: 34, 3: 35, 8: 40, 9: 41, 10: 42, 11: 43}
# Istanbul plaster (3B Istanbul / Street View: Kadikoy, Besiktas, Uskudar): (wall rgb, band rgb), weight
COLOURS = {
    "krem": ((236, 224, 196), (250, 246, 236), 0.20),
    "beyaz": ((236, 234, 228), (205, 203, 198), 0.14),
    "bej": ((214, 196, 164), (240, 232, 214), 0.14),
    "sari": ((238, 214, 150), (250, 244, 228), 0.10),
    "somon": ((232, 184, 156), (248, 236, 226), 0.10),
    "pembe": ((228, 196, 192), (248, 240, 236), 0.06),
    "mavi": ((190, 206, 220), (240, 244, 248), 0.07),
    "nane": ((196, 220, 200), (240, 246, 240), 0.06),
    "gri": ((190, 190, 186), (226, 226, 222), 0.08),
    "hardal": ((206, 168, 96), (240, 228, 200), 0.05),
}
NAMES = list(COLOURS)
STYLES = [(f"{TR_WALLS}_", 12 * k, 12 * k + 8, 12 * k + 10) for k in range(len(NAMES))]
WEIGHTS = [COLOURS[n][2] for n in NAMES]
SHUTTER = (238, 238, 234)
SHUTTER_LINE = (150, 150, 146)
SILL = (226, 224, 218)


def _floor_y(X, edge):
    """Floor line (y px) of the wall face at column X in a 128x256 frame."""
    return 192 + (64 - X) / 2 if edge == "W" else 192 + (X - 64) / 2


def paint(src: Image.Image, slot: int, wall, band) -> Image.Image:
    a = np.asarray(src.getchannel("A")) > 8
    lum = np.asarray(src.convert("L"), np.float32)
    # face shading without the clapboard lines: heavy median of the source brightness, normalised
    sm = ndi.median_filter(np.where(a, lum, np.nan_to_num(lum)), size=9)
    ref = float(np.median(sm[a])) if a.any() else 1.0
    shade = np.clip(sm / max(ref, 1.0), 0.72, 1.12)
    rgb = np.zeros(a.shape + (3,), np.float32)
    rgb[:] = wall
    H, W = a.shape
    Y = np.arange(H)[:, None].repeat(W, 1)
    X = np.arange(W)[None, :].repeat(H, 0)
    edges = []
    if slot in (0, 2, 3, 8, 10):
        edges.append(("W", X < 66))
    if slot in (1, 2, 9, 11):
        edges.append(("N", X >= 62))
    for edge, cols in edges:
        fy = _floor_y(X, edge)
        h = fy - Y                       # height above the floor line (px, storey = 192)
        rgb[cols & (h >= 0) & (h < 7)] = band              # storey band at the floor line
        rgb[cols & (h >= 186) & (h < 192)] = band          # and under the slab above
    # window pieces: shutter box above the opening, marble sill under it
    if slot in (8, 9):
        hole = ndi.binary_fill_holes(a) & ~a
        cols = np.nonzero(hole.any(0))[0]
        for x in cols:
            ys = np.nonzero(hole[:, x])[0]
            t, b = ys.min(), ys.max()
            for y in range(max(0, t - 12), t):
                if a[y, x]:
                    rgb[y, x] = SHUTTER_LINE if y >= t - 2 else SHUTTER
            for y in range(b + 1, min(H, b + 4)):
                if a[y, x]:
                    rgb[y, x] = SILL
        # sill runs a little past the opening on both sides
        if len(cols):
            for x in (cols.min() - 2, cols.min() - 1, cols.max() + 1, cols.max() + 2):
                if 0 <= x < W:
                    xs = np.nonzero(hole[:, min(max(x, cols.min()), cols.max())])[0]
                    if len(xs):
                        b = xs.max()
                        for y in range(b + 1, min(H, b + 4)):
                            if a[y, x]:
                                rgb[y, x] = SILL
    noise = np.random.default_rng(slot).normal(0, 3.0, a.shape)[..., None]
    out = np.clip(rgb * shade[..., None] + noise, 0, 255).astype(np.uint8)
    im = Image.fromarray(out, "RGB").convert("RGBA")
    im.putalpha(src.getchannel("A"))
    return im


def tiles(P, props):
    """[(frame or None, props)] for the ist_tr_walls tileset: 12 slots per colour."""
    out = []
    for n in NAMES:
        wall, band, _ = COLOURS[n]
        for i in range(12):
            if i in SLOTS:
                name = f"{SRC}{SLOTS[i]}"
                out.append((paint(P.get(name), i, wall, band), props(name)))
            else:
                out.append((None, []))
    return out


def pick(u: float):
    acc = 0.0
    for st, w in zip(STYLES, WEIGHTS):
        acc += w
        if u < acc:
            return st
    return STYLES[0]


def balconies(lab, plans, overlay, street_ok, every=6):
    """Balconies on the street faces the camera sees (south: outside tile's N edge, east: its W edge),
    on the window columns, every upper floor of generic apartments of 3+ storeys."""
    H, W = lab.shape
    n = 0
    ys, xs = np.nonzero(lab > 0)
    for y, x in zip(ys.tolist(), xs.tolist()):
        b = int(lab[y, x])
        p = plans.get(b)
        if p is None or p.get("building") != "generic" or p["levels"] < 3:
            continue
        if y + 1 < H and lab[y + 1, x] == 0 and street_ok[y + 1, x] and x % every == 1:
            for z in range(1, p["levels"]):
                overlay[(z, x, y + 1)].append("ist_lm_obj_balkon_n_0")
                n += 1
        if x + 1 < W and lab[y, x + 1] == 0 and street_ok[y, x + 1] and y % every == 1:
            for z in range(1, p["levels"]):
                overlay[(z, x + 1, y)].append("ist_lm_obj_balkon_w_0")
                n += 1
    return n


# ---------------------------------------------------------------- landmark facades
# name: (kind, wall rgb, accent rgb) - the look of each special building after Street View / 3B Istanbul
SPECIAL = {
    "saray": ("palace", (238, 236, 230), (250, 249, 246)),        # Dolmabahce, Ciragan, Beylerbeyi: white marble
    "opera": ("neoclassic", (232, 220, 196), (246, 240, 226)),    # Sureyya Operasi
    "pera": ("neoclassic", (226, 196, 170), (244, 232, 218)),     # Pera Palace, Huber Koskü
    "haydarpasa": ("rusticated", (176, 168, 152), (206, 200, 186)),
    "sirkeci": ("banded_arch", (214, 160, 110), (236, 220, 196)),   # orientalist brick / stone bands
    "cami": ("ashlar_arch", (206, 200, 186), (226, 222, 210)),     # Ottoman cut stone, arched windows
    "cami_beyaz": ("ashlar_arch", (236, 234, 228), (248, 247, 244)),
    "ayasofya": ("plaster_arch", (214, 150, 110), (232, 196, 160)),
    "carsi": ("banded", (196, 188, 172), (160, 86, 60)),           # stone with brick courses
    "hisar_tas": ("rubble", (150, 140, 124), (110, 102, 90)),
    # street life: shop ground floors and other building types of the side streets
    "vitrin": ("vitrin", (60, 64, 70), (225, 225, 222)),          # glazed shop front, shutter box above
    "kepenk": ("kepenk", (150, 152, 152), (110, 112, 112)),       # rolled-down steel shutter
    "kaplama": ("panel", (214, 216, 218), (120, 124, 130)),       # 2000s composite panel cladding
    "ahsap": ("ahsap", (150, 120, 92), (226, 214, 190)),          # old wooden house, faded paint
    "ahsap_gri": ("ahsap", (128, 128, 124), (220, 216, 206)),
}
FACADES = "ist_lm_facades"
SPECIAL_NAMES = list(SPECIAL)
GLASS = (58, 66, 76)


def special_style(name):
    k = SPECIAL_NAMES.index(name)
    return (f"{FACADES}_", 12 * k, 12 * k + 8, 12 * k + 10)


def _face_coords(shape, slot):
    """Per-pixel (u along the face 0..64, h above the floor line) and the face mask for each wall face."""
    H, W = shape
    Y = np.arange(H)[:, None].repeat(W, 1).astype(np.float32)
    X = np.arange(W)[None, :].repeat(H, 0).astype(np.float32)
    faces = []
    if slot in (0, 2, 3, 8, 10):
        faces.append((X < 66, 64 - X, _floor_y(X, "W") - Y))
    if slot in (1, 2, 9, 11):
        faces.append((X >= 62, X - 64, _floor_y(X, "N") - Y))
    return faces


def paint_special(src: Image.Image, slot: int, kind: str, wall, accent) -> Image.Image:
    a = np.asarray(src.getchannel("A")) > 8
    lum = np.asarray(src.convert("L"), np.float32)
    sm = ndi.median_filter(lum, size=9)
    ref = float(np.median(sm[a])) if a.any() else 1.0
    shade = np.clip(sm / max(ref, 1.0), 0.72, 1.12)
    rng = np.random.default_rng(hash(kind) % 2 ** 31 + slot)
    rgb = np.zeros(a.shape + (3,), np.float32)
    rgb[:] = wall
    wall_a, acc_a = np.array(wall, np.float32), np.array(accent, np.float32)
    for cols, u, h in _face_coords(a.shape, slot):
        f = cols & a
        if kind in ("ashlar_arch", "rusticated", "cami"):
            rh, jw, jt = (16, 32, 2.6) if kind == "rusticated" else (12, 24, 1.4)
            row = np.floor(h / rh)
            joint = ((h % rh) < jt) | (((u + (row % 2) * jw / 2) % jw) < jt)
            tone = 1.0 + 0.05 * np.sin(row * 2.3 + np.floor((u + (row % 2) * jw / 2) / jw) * 1.7)
            rgb[f] = (wall_a * tone[f][:, None])
            rgb[f & joint] = wall_a * 0.72
            if kind == "rusticated":
                rgb[f & (h < 30)] = rgb[f & (h < 30)] * 0.86          # heavier base course
        elif kind in ("banded", "banded_arch"):
            band = (h % 24) < 8
            brick = (160, 86, 60) if kind == "banded" else (178, 96, 66)
            rgb[f & band] = brick
            rgb[f & band & (((u + np.floor(h / 4) % 2 * 4) % 8) < 1)] = (120, 70, 52)
            rgb[f & ~band] = wall_a if kind == "banded_arch" else wall_a
            rgb[f & (np.abs((h % 24) - 8) < 1)] = wall_a * 0.8
        elif kind == "rubble":
            pts = rng.uniform([0, 0], [64, 200], (90, 2))
            from scipy.spatial import cKDTree
            t = cKDTree(pts)
            q = np.stack([u[f], np.clip(h[f], 0, 199)], -1)
            d, i = t.query(q, k=2)
            tone = 0.85 + 0.3 * ((i[:, 0] * 37) % 11) / 10.0
            col = wall_a[None] * tone[:, None]
            col[(d[:, 1] - d[:, 0]) < 1.3] = acc_a * 0.8
            rgb[f] = col
        if kind == "vitrin":
            glass = f & (h >= 10) & (h < 146) & (u >= 4) & (u < 60)
            rgb[f] = acc_a                                               # aluminium frame
            rgb[glass] = wall_a[None] * (1.0 + 0.25 * ((u[glass] + h[glass] * 0.5) % 24 < 3))[:, None]   # glints
            rgb[f & (h >= 146) & (h < 176)] = (238, 238, 234)            # shutter box / sign band
            rgb[f & (h >= 146) & (h < 148)] = (150, 150, 146)
            rgb[f & (h >= 176)] = acc_a * 0.9
        elif kind == "kepenk":
            sh = f & (h >= 4) & (h < 150)
            rgb[sh] = wall_a[None] * (0.88 + 0.12 * ((h[sh] % 6) < 3))[:, None]      # corrugated slats
            rgb[f & (h >= 150) & (h < 176)] = (226, 226, 222)
            rgb[f & (h >= 176)] = (196, 190, 180)
            rgb[f & (h < 4)] = acc_a
        elif kind == "panel":
            joint = ((h % 48) < 2) | ((u % 32) < 1.5)
            rgb[f] = wall_a
            rgb[f & joint] = acc_a
        elif kind == "ahsap":
            board = (h % 7) < 1.2
            rgb[f] = wall_a[None] * (0.95 + 0.05 * np.sin(h[f] * 0.9))[:, None]
            rgb[f & board] = wall_a * 0.72
            rgb[f & ((u < 4) | (u > 60))] = acc_a                         # corner boards
        # pilasters at the tile ends and a deep cornice for the classical buildings
        if kind in ("palace", "neoclassic"):
            rgb[f & ((u < 6) | (u > 58))] = acc_a
            rgb[f & ((u >= 6) & (u < 7) | (u > 57) & (u <= 58))] = wall_a * 0.82
        if kind in ("palace", "neoclassic", "rusticated", "ashlar_arch", "banded_arch", "plaster_arch"):
            rgb[f & (h >= 176) & (h < 190)] = acc_a                      # cornice
            rgb[f & (h >= 174) & (h < 176)] = wall_a * 0.7
            rgb[f & (h >= 0) & (h < 8)] = acc_a * 0.95                  # plinth / string course
    # window pieces: arched heads, frames, pediments
    if slot in (8, 9):
        hole = ndi.binary_fill_holes(a) & ~a
        cols = np.nonzero(hole.any(0))[0]
        if len(cols):
            cx, hw = (cols.min() + cols.max()) / 2.0, max(1.0, (cols.max() - cols.min()) / 2.0)
            for x in cols:
                ys = np.nonzero(hole[:, x])[0]
                t, b = ys.min(), ys.max()
                r = max(0.0, 1 - ((x - cx) / (hw + 0.5)) ** 2)
                if kind in ("vitrin", "kepenk"):
                    continue
                if kind in ("ashlar_arch", "banded_arch", "plaster_arch", "neoclassic", "rusticated"):
                    ah = int(round(hw * 0.95 * np.sqrt(r)))
                    for y in range(max(0, t - ah), t):
                        if a[y, x]:
                            rgb[y, x] = GLASS                          # arched glazing above the opening
                    for y in range(max(0, t - ah - 3), max(0, t - ah)):
                        if a[y, x]:
                            rgb[y, x] = acc_a                          # arch moulding
                if kind == "palace":
                    for y in range(max(0, t - 4), t):
                        if a[y, x]:
                            rgb[y, x] = acc_a
                    ph = int(round(8 * (1 - abs(x - cx) / (hw + 2))))  # triangular pediment
                    for y in range(max(0, t - 6 - ph), max(0, t - 5)):
                        if a[y, x]:
                            rgb[y, x] = acc_a * 0.97
                if kind == "ahsap":                                    # window frame boards
                    for y in list(range(max(0, t - 4), t)) + list(range(b + 1, min(a.shape[0], b + 4))):
                        if a[y, x]:
                            rgb[y, x] = acc_a
                    continue
                for y in range(b + 1, min(a.shape[0], b + 4)):         # sill
                    if a[y, x]:
                        rgb[y, x] = acc_a
    noise = rng.normal(0, 2.5, a.shape)[..., None]
    out = np.clip(rgb * shade[..., None] + noise, 0, 255).astype(np.uint8)
    im = Image.fromarray(out, "RGB").convert("RGBA")
    im.putalpha(src.getchannel("A"))
    return im


def special_tiles(P, props):
    out = []
    for n in SPECIAL_NAMES:
        kind, wall, acc = SPECIAL[n]
        for i in range(12):
            if i in SLOTS:
                name = f"{SRC}{SLOTS[i]}"
                out.append((paint_special(P.get(name), i, kind, wall, acc), props(name)))
            else:
                out.append((None, []))
    return out
