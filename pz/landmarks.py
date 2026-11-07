"""
landmarks.py - hand-made Kadikoy landmarks stamped over the generated city.

Each landmark is anchored on its real OSM feature (centroid of the named footprint, or a known point),
then built axis-aligned in game tiles at the city's 1:3 scale:

  stadium     Fenerbahce Sukru Saracoglu (Chobani Stadyumu): striped pitch with real markings, six
              stepped tiers of yellow / navy seats, navy outer facade, FENERBAHCE boards
  iskele      Kadikoy ferry terminal: white two-storey hall, slate roof, clock tower, KADIKOY board,
              timber piers with white railings
  rihtim      seafront from Haydarpasa to the iskele: stone promenade, white railings, lamps, benches
  haydarpasa  Haydarpasa station: stone block with slate roof and two tall corner towers on the sea side
  opera       Sureyya Operasi: cream three-storey hall with its name board
  boga        Kadikoy Bogasi at Altiyol: bronze bull on a stone plinth in a small paved square

All custom art (recoloured walls / roofs, seat and pitch floors, boards, the bull) goes into the mod's own
tile pack through signs.build_assets(extra=assets()).
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

HERE = Path(__file__).resolve().parent
TP = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media\texturepacks")

# ---------------------------------------------------------------- custom tiles (names are fixed)
WALLS = "ist_lm_walls"           # 12 slots per colour: 0-3 wall W/N/NW/SE, 8-9 window W/N, 10-11 door W/N
WALL_COLOURS = {                 # name: rgb multiplier on a grey plaster wall
    "navy": (0.22, 0.27, 0.52),
    "stone": (0.84, 0.81, 0.74),
    "white": (1.05, 1.05, 1.03),
    "cream": (1.02, 0.94, 0.78),
    "yellow": (1.10, 0.92, 0.25),
    "concrete": (0.56, 0.57, 0.59),      # stadium base / stand risers
    "glass": (0.20, 0.25, 0.32),         # dark glazed band of the stadium facade
    "lightgrey": (0.88, 0.89, 0.90),     # stadium cladding
    "marble": (0.98, 0.97, 0.94),        # Dolmabahce / Ciragan / mosques
    "colonnade": (0.96, 0.96, 0.95),     # Tupras stadium: white columns with dark gaps (drawn in assets)
    "stonegrey": (0.80, 0.80, 0.77),     # Sultanahmet / Suleymaniye / bazaars
    "ochre": (1.00, 0.80, 0.62),         # Ayasofya, Sirkeci
    "hisar": (0.62, 0.58, 0.51),         # Rumeli Hisari rubble stone
}
OBJ_MODELS = ["minaret", "minaret_tall", "mosque_dome", "mosque_dome_big", "palace_dome", "clock_tower",
              "cone_roof", "barbaros", "eagle", "ayasofya_roof", "sultanahmet_roof", "suleymaniye_roof",
              "yenicami_roof", "beyazit_roof", "minaret_3", "obelisk", "german_fountain",
              "durak_x", "durak_y", "taksi", "ibb_bin", "cesme", "simit", "kedi_evi", "trafik"] +              [f"{a}_{d}" for d in ("kadikoy", "besiktas", "fatih", "beyoglu", "uskudar", "sariyer") for a in ("bench_x", "bench_y", "bin")] +              ["galata", "cumhuriyet", "tram_x", "tram_y", "kiz_kulesi", "camlica_roof", "hisar_big", "hisar_small"] + [f"top_{k}" for k in range(6)] + ["kafe", "balkon_n", "balkon_w", "boga", "cone_roof_x3", "depo", "tezgah_x", "tezgah_y", "klima_n", "klima_w"] + [f"cumba_{e}_{c}" for e in "nw" for c in ("krem", "kahve", "beyaz", "yesil")] + [f"tente_{e}_{c}" for e in "nw" for c in ("kirmizi", "yesil", "mavi", "bej")]
SOLID_OBJ = {"tezgah_x", "tezgah_y", "boga", "top_0", "top_1", "top_2", "top_3", "top_4", "top_5", "hisar_big", "hisar_small", "kiz_kulesi", "galata", "cumhuriyet", "obelisk", "german_fountain", "clock_tower", "barbaros", "eagle", "tram_x",
             "tram_y", "ibb_bin", "cesme", "trafik", "taksi", "simit"}
WALL_SRC = ("walls_exterior_house_02_", 32, 40, 42)
ROOFS = "ist_lm_roofs"           # 0 slate, 1 light grey, 2 membrane, 3 black fascia, 4/5 membrane + truss
FLOORS = "ist_lm_floor"          # 0 yellow seats, 1 navy seats, 2 timber deck
PROPS = "ist_lm_props"           # 0 Kadikoy Bogasi
BOARDS = "ist_lm_boards"
PITCH = "ist_lm_pitch"           # ist_lm_pitch_a / _b / _c, 500 tiles each
PER_PITCH_SET = 500

def _map_k():
    """How many times bigger the hand-built landmarks are drawn than at 1:3 (1:1 maps: 3). pz_city sets
    IST_CANVAS (bbox + scale) for itself and its workers."""
    import os
    v = os.environ.get("IST_CANVAS")
    sc = float(v.split(",")[4]) if v else 3.0
    return max(1, int(round(3.0 / sc)))


K = _map_k()
FIELD_W, FIELD_H = 27 * K, 39 * K   # pitch incl. grass margin (E-W x N-S) - real 105 x 68 m
TIERS, BAND = 4, 3 * K
STAND_LV = 2 if K > 1 else 1        # storeys per stand band: a 9-tile band only 1 storey high is far too flat


def set_scale(scale):
    """Re-derive the landmark sizes for a map scale (the main process imports this module before it knows)."""
    global K, FIELD_W, FIELD_H, BAND, STAND_LV
    K = max(1, int(round(3.0 / scale)))
    FIELD_W, FIELD_H, BAND = 27 * K, 39 * K, 3 * K
    STAND_LV = 2 if K > 1 else 1

BOARD_LIST = [                   # (key, text, bg, fg, length in tiles)
    ("fb", "FENERBAHÇE", (16, 28, 78), (255, 214, 0), 12, 20, 180),
    ("ss", "ŞÜKRÜ SARACOĞLU", (255, 214, 0), (16, 28, 78), 14, 20, 180),
    ("kadikoy", "KADIKÖY", (20, 40, 90), (255, 255, 255), 6, 128, 186),
    ("opera", "SÜREYYA OPERASI", (110, 20, 30), (240, 210, 140), 8, 100, 175),
    ("bjk", "BEŞİKTAŞ", (15, 15, 15), (255, 255, 255), 12, 20, 180),
    ("tupras", "TÜPRAŞ STADYUMU", (245, 245, 245), (15, 15, 15), 14, 20, 180),
]


def wall_style(colour):
    import facades as FA
    if colour in FA.SPECIAL:                     # hand-made landmark facades (pz/facades.py)
        return FA.special_style(colour)
    k = list(WALL_COLOURS).index(colour)
    return (f"{WALLS}_", 12 * k, 12 * k + 8, 12 * k + 10)


def roof(k):
    return f"{ROOFS}_{k}"


def floor(k):
    return f"{FLOORS}_{k}"


def board_sprite(key, edge, k):
    i = [b[0] for b in BOARD_LIST].index(key)
    base = sum(2 * b[4] for b in BOARD_LIST[:i])
    return f"{BOARDS}_{base + (0 if edge == 'N' else BOARD_LIST[i][4]) + k}"


_PITCH = {}


def _pitch_tiles():
    """(index per pitch tile, distinct tile crops): most of a pitch is the same mowing stripe, so identical
    tiles share one sprite (a 1:1 pitch is 9,477 tiles but only a few hundred different ones)."""
    key = (FIELD_W, FIELD_H)
    if key not in _PITCH:
        img, px = _pitch_image()
        idx, uniq, seen = {}, [], {}
        for y in range(FIELD_H):
            for x in range(FIELD_W):
                crop = img.crop((x * px, y * px, (x + 1) * px, (y + 1) * px))
                h = crop.tobytes()
                if h not in seen:
                    seen[h] = len(uniq)
                    uniq.append(crop)
                idx[(x, y)] = seen[h]
        _PITCH[key] = (idx, uniq)
    return _PITCH[key]


def pitch_sprite(x, y):
    t = _pitch_tiles()[0][(x, y)]
    return f"{PITCH}_{'abcdefghijklmnopqrstuvwxyz'[t // PER_PITCH_SET]}_{t % PER_PITCH_SET}"


def iso_floor(sq: Image.Image) -> Image.Image:
    """Square top-down texture (u east, v south) -> 128x256 floor diamond frame."""
    S = sq.size[0]
    fr = sq.convert("RGBA").transform((128, 256), Image.AFFINE,
                                      (S / 128, S / 64, -3.5 * S, -S / 128, S / 64, -2.5 * S), Image.BILINEAR)
    m = Image.new("L", (128, 256), 0)
    ImageDraw.Draw(m).polygon([(64, 191), (129, 224), (64, 257), (-1, 224)], fill=255)
    fr.putalpha(Image.composite(fr.getchannel("A"), m, m))
    return fr


def _tint(im, rgb, flat=False, ref=None):
    """Grey version of `im` multiplied by rgb. flat: brightness normalised so the reference tile's
    opaque pixels average ~0.8 (same gain for every tile of a set, so window/door pieces match)."""
    a = im.getchannel("A")
    g = np.asarray(ImageOps.grayscale(im.convert("RGB")), np.float32) / 255.0
    if flat:
        r = ref if ref is not None else im
        rg = np.asarray(ImageOps.grayscale(r.convert("RGB")), np.float32) / 255.0
        ra = np.asarray(r.getchannel("A")) > 128
        g = g * (0.8 / max(0.05, float(rg[ra].mean())))
    arr = g[..., None] * np.array(rgb, np.float32)[None, None] * 255
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    out.putalpha(a)
    return out


def _pitch_image(px=16):
    W, H = FIELD_W * px, FIELD_H * px
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for k in range(0, H, 2 * px):            # mowing stripes across the pitch
        d.rectangle([0, k, W, k + 2 * px - 1], fill=(58, 128, 48) if (k // (2 * px)) % 2 else (70, 146, 56))
    m = 2 * px                               # margin to the touchline
    x0, y0, x1, y1 = m, m, W - m - 1, H - m - 1
    lw, c = 2, (240, 240, 235)
    L = (y1 - y0)                            # 105 m long
    s = L / 105.0
    d.rectangle([x0, y0, x1, y1], outline=c, width=lw)
    cy, cx = (y0 + y1) / 2, (x0 + x1) / 2
    d.line([x0, cy, x1, cy], fill=c, width=lw)
    r = 9.15 * s
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=c, width=lw)
    d.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill=c)
    for top in (True, False):
        sgn = 1 if top else -1
        ye = y0 if top else y1
        pw, pd = 40.3 * s, 16.5 * s
        gw, gd = 18.3 * s, 5.5 * s
        def box(depth, width):
            a, b = sorted((ye, ye + sgn * depth))
            d.rectangle([cx - width / 2, a, cx + width / 2, b], outline=c, width=lw)
        box(16.5 * s, 40.3 * s)                      # penalty area
        box(5.5 * s, 18.3 * s)                       # goal area
        sp = ye + sgn * 11 * s
        d.ellipse([cx - 2, sp - 2, cx + 2, sp + 2], fill=c)
        a0, a1 = (37, 143) if top else (217, 323)
        d.arc([cx - r, sp - r, cx + r, sp + r], a0, a1, fill=c, width=lw)
        # goal frame + net just behind the goal line
        a, b = sorted((ye, ye - sgn * 2.0 * s))
        d.rectangle([cx - 3.66 * s, a, cx + 3.66 * s, b], fill=(205, 210, 205), outline=(255, 255, 255), width=2)
    for (ax, ay) in ((x0, y0), (x1, y0), (x0, y1), (x1, y1)):
        d.ellipse([ax - 4, ay - 4, ax + 4, ay + 4], outline=c, width=1)
    return im, px


def _seats(rgb, px=32):
    im = Image.new("RGB", (px, px), tuple(int(v * 0.55) for v in rgb))
    d = ImageDraw.Draw(im)
    for r in range(4):                       # 4 seat rows per tile, back rest darker
        y = r * px // 4
        d.rectangle([0, y + 2, px, y + px // 4 - 2], fill=rgb)
        d.line([0, y + px // 4 - 2, px, y + px // 4 - 2], fill=tuple(int(v * 0.4) for v in rgb), width=2)
        for x in range(0, px, px // 4):
            d.line([x, y + 2, x, y + px // 4 - 3], fill=tuple(int(v * 0.7) for v in rgb), width=1)
    return im


def _cushion(px=64, along="v", half=0):
    """Half of a 2-tile-wide roof cushion strip running radially (along v = N-S or u = E-W)."""
    yy, xx = np.mgrid[0:px, 0:px].astype(np.float32) / px
    t = (half + (xx if along == "v" else yy)) / 2.0           # 0..1 across the 2-tile strip
    sh = 1.0 - 0.28 * np.abs(2 * t - 1) ** 2.2
    arr = np.clip(np.stack([sh * 240, sh * 240, sh * 243], -1), 0, 255).astype(np.uint8)
    im = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(im)
    if along == "v":
        d.line([(0 if half == 0 else px - 1), 0, (0 if half == 0 else px - 1), px], fill=(150, 154, 160), width=3)
    else:
        d.line([0, (0 if half == 0 else px - 1), px, (0 if half == 0 else px - 1)], fill=(150, 154, 160), width=3)
    return im


def _membrane(px=64, fascia=False, truss=0):
    """Top-down tile of the stadium's white PTFE cushion roof (3B Istanbul): pillowed panels with grey
    seams; fascia = the black inner edge facing the pitch; truss = steel corner truss (+1 NW-SE, -1 NE-SW)."""
    if fascia:
        im = Image.new("RGB", (px, px), (38, 38, 42))
        ImageDraw.Draw(im).rectangle([0, 0, px - 1, px - 1], outline=(70, 70, 75), width=2)
        return im
    yy, xx = np.mgrid[0:px, 0:px].astype(np.float32) / px
    pil = 1.0 - 0.22 * ((np.abs(xx - 0.5) * 2) ** 3 + (np.abs(yy - 0.5) * 2) ** 3)   # cushion shading
    arr = np.clip(np.stack([pil * 238, pil * 238, pil * 240], -1), 0, 255).astype(np.uint8)
    im = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, px - 1, px - 1], outline=(165, 168, 172), width=2)
    if truss:
        a, b = ((0, 0), (px, px)) if truss > 0 else ((px, 0), (0, px))
        for off in (-6, 6):
            o = (off, -off) if truss > 0 else (off, off)
            d.line([a[0] + o[0], a[1] + o[1], b[0] + o[0], b[1] + o[1]], fill=(85, 90, 96), width=5)
        for t in range(0, px, 8):                   # lattice between the two chords
            if truss > 0:
                d.line([t - 8, t + 8, t + 8, t - 8], fill=(105, 110, 116), width=3)
            else:
                d.line([px - t - 8, t - 8, px - t + 8, t + 8], fill=(105, 110, 116), width=3)
    return im


def _colonnade(im):
    """Dark gaps between tall white columns on a wall frame (both the W and the N face)."""
    a = np.asarray(im).copy()
    op = a[..., 3] > 0
    for x0 in (6, 22, 38, 54, 70, 86, 102, 118):
        band = np.zeros(op.shape, bool)
        band[:, x0:x0 + 6] = True
        sel = band & op
        sel[200:, :] = False                     # keep the plinth
        sel[:24, :] = False                      # and the entablature
        a[sel, :3] = (a[sel, :3] * 0.28).astype(np.uint8)
    return Image.fromarray(a, "RGBA")


def _smalldome(px=64):
    """One small lead dome per tile (bazaar / courtyard arcade roofs), seen from above."""
    yy, xx = np.mgrid[0:px, 0:px].astype(np.float32) / px - 0.5
    r = np.hypot(xx, yy) / 0.42
    base = np.full((px, px), 0.50, np.float32)
    dome = np.clip(1 - r ** 2, 0, 1)
    light = np.clip(0.55 + 0.45 * dome - 0.35 * (xx + yy), 0.3, 1.0)
    v = np.where(r < 1, light, base)
    v = np.where((r >= 1) & (r < 1.1), 0.36, v)
    arr = np.stack([v * 175, v * 182, v * 192], -1).clip(0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def _deck(px=32):
    im = Image.new("RGB", (px, px), (120, 86, 55))
    d = ImageDraw.Draw(im)
    for k in range(0, px, px // 6):
        d.line([0, k, px, k], fill=(84, 58, 36), width=1)
    return im


# hand-made Viewpoint geometry for objects a height field cannot describe (open shelters):
# boxes in model space (x east, y south in tiles from the model's NW corner, z up), like blender_obj.box
def _durak_geom(along):
    L = 2.0
    bs = []
    for a in (0.15, L - 0.15):
        bs += [(a - 0.04, 0.15, a + 0.04, 0.23, 0, 1.9), (a - 0.04, 0.75, a + 0.04, 0.83, 0, 1.9)]
    bs += [(0.1, 0.12, L - 0.1, 0.17, 0.15, 1.8), (0.0, 0.05, L, 0.95, 1.9, 2.0),
           (L - 0.25, 0.2, L - 0.12, 0.8, 0.2, 1.75), (0.3, 0.25, L - 0.45, 0.5, 0.0, 0.48)]
    return bs if along == "x" else [(b0, a0, b1, a1, z0, z1) for (a0, b0, a1, b1, z0, z1) in bs]


def _kafe_geom():
    """table top + stem, two chairs (seat + back) - a few boxes instead of a height field"""
    return [(0.36, 0.36, 0.64, 0.64, 0.70, 0.74), (0.47, 0.47, 0.53, 0.53, 0.0, 0.70),
            (0.40, 0.12, 0.60, 0.30, 0.0, 0.45), (0.40, 0.10, 0.60, 0.13, 0.45, 0.85),
            (0.40, 0.70, 0.60, 0.88, 0.0, 0.45), (0.40, 0.87, 0.60, 0.90, 0.45, 0.85)]


def _balkon_geom(edge):
    """slab, front railing, two side railings (the bars come from the texture's alpha)"""
    D = 0.42
    bs = [(0.04, 0.0, 0.96, D, 0.0, 0.12), (0.04, D - 0.03, 0.96, D, 0.12, 1.07),
          (0.04, 0.0, 0.07, D, 0.12, 1.07), (0.93, 0.0, 0.96, D, 0.12, 1.07)]
    return bs if edge == "n" else [(b0, a0, b1, a1, z0, z1) for (a0, b0, a1, b1, z0, z1) in bs]


HAND_GEOM = {"durak_x": _durak_geom("x"), "durak_y": _durak_geom("y"), "kafe": _kafe_geom(),
             "balkon_n": _balkon_geom("n"), "balkon_w": _balkon_geom("w")}
HAND_GEOM.update({f"top_{k}": [("cyl", 0.0, 0.21, 0.0, 0.21, 0.42)] for k in range(6)})   # tile-local


def _wall_geom(edge, boxes):
    """boxes in wall coordinates (a along, d out, z up) -> model space for the 'n' / 'w' edge variant."""
    return boxes if edge == "n" else [(d0, a0, d1, a1, z0, z1) for (a0, d0, a1, d1, z0, z1) in boxes]


for _e in "nw":
    HAND_GEOM[f"klima_{_e}"] = _wall_geom(_e, [(0.25, 0.02, 0.75, 0.31, 1.04, 1.48)])
    for _c in ("krem", "kahve", "beyaz", "yesil"):
        HAND_GEOM[f"cumba_{_e}_{_c}"] = _wall_geom(_e, [(0.02, 0.0, 0.98, 0.56, 0.0, 2.36)])
    for _c in ("kirmizi", "yesil", "mavi", "bej"):
        HAND_GEOM[f"tente_{_e}_{_c}"] = _wall_geom(_e, [(0.08, 0.0, 0.92, 0.56, 1.42, 2.06)])
HAND_GEOM["depo"] = [(0.18, 0.26, 0.70, 0.78, 0.0, 0.95), (0.62, 0.62, 0.98, 0.98, 0.0, 0.80)]
HAND_GEOM["tezgah_x"] = [(0.10, 0.20, 1.90, 0.80, 0.0, 0.92), (0.05, 0.10, 1.95, 0.90, 1.90, 2.0)]
HAND_GEOM["tezgah_y"] = [(0.20, 0.10, 0.80, 1.90, 0.0, 0.92), (0.10, 0.05, 0.90, 1.95, 1.90, 2.0)]


def _hand_geom(model, meta):
    st = meta["storey"]
    out = {}
    for (x0, y0, x1, y1, z0, z1) in HAND_GEOM[model]:
        for i in range(int(x0), int(np.ceil(x1))):
            for j in range(int(y0), int(np.ceil(y1))):
                for k in range(int(z0 // st), int(np.ceil(z1 / st))):
                    a0, a1 = max(x0, i) - i - 0.5, min(x1, i + 1) - i - 0.5
                    c0, c1 = max(y0, j) - j - 0.5, min(y1, j + 1) - j - 0.5
                    h0, h1 = max(z0, k * st) - k * st, min(z1, (k + 1) * st) - k * st
                    if a1 > a0 and c1 > c0 and h1 > h0:
                        out.setdefault((i, j, k), []).append((a0, h0, c0, a1, h1, c1))
    return out


def assets():
    """[(tileset, [(frame, props)])] for signs.build_assets(extra=...)."""
    import sys
    sys.path.insert(0, str(HERE.parent / "tools" / "pack"))
    import pzpack
    import signs as SG
    import tiledefs
    import urban as U
    import facades as FA
    defs = tiledefs.load()
    P = pzpack.Pack(TP / "Tiles2x.floor.pack", TP / "Tiles2x.pack")

    def props(name):
        return list(defs.get(name, {}).items())

    out = []
    # walls
    E, b, w, dd = WALL_SRC
    src = {0: b, 1: b + 1, 2: b + 2, 3: b + 3, 8: w, 9: w + 1, 10: dd, 11: dd + 1}
    tiles = []
    for col, rgb in WALL_COLOURS.items():
        for i in range(12):
            if i in src:
                n = f"{E}{src[i]}"
                if col == "colonnade":
                    im = _colonnade(_tint(P.get(n), rgb, flat=True, ref=P.get(f"{E}{b}")))
                else:                                # smooth plaster / stone instead of clapboard
                    w = tuple(int(min(255, 232 * c)) for c in rgb)
                    im = FA.paint(P.get(n), i, w, tuple(int(min(255, c * 1.08 + 12)) for c in w))
                tiles.append((im, props(n)))
            else:
                tiles.append((None, []))
    out.append((WALLS, tiles))
    out.append((FA.TR_WALLS, FA.tiles(P, props)))          # Istanbul apartment facades
    out.append((FA.FACADES, FA.special_tiles(P, props)))   # landmark facades
    # Istanbul curbs: yellow / white painted, alternating tile by tile (S edge 0/1, E edge 2/3)
    cs, ce = P.get("street_curbs_01_8"), P.get("street_curbs_01_15")
    ylw, wht = (1.25, 1.05, 0.25), (1.25, 1.25, 1.22)
    out.append(("ist_lm_curb", [(_tint(cs, ylw), props("street_curbs_01_8"), [(-0.5, 0.0, 0.40, 0.5, 0.10, 0.5)]),
                                (_tint(cs, wht), props("street_curbs_01_8"), [(-0.5, 0.0, 0.40, 0.5, 0.10, 0.5)]),
                                (_tint(ce, ylw), props("street_curbs_01_15"), [(0.40, 0.0, -0.5, 0.5, 0.10, 0.5)]),
                                (_tint(ce, wht), props("street_curbs_01_15"), [(0.40, 0.0, -0.5, 0.5, 0.10, 0.5)])]))
    # roofs
    r = P.get("roofs_01_22")
    rp = props("roofs_01_22")
    out.append((ROOFS, [(_tint(r, (0.47, 0.49, 0.52), True), rp), (_tint(r, (0.92, 0.92, 0.9), True), rp),
                        (iso_floor(_membrane()), rp), (iso_floor(_membrane(fascia=True)), rp),
                        (iso_floor(_membrane(truss=1)), rp), (iso_floor(_membrane(truss=-1)), rp),
                        (iso_floor(_cushion(along="v", half=0)), rp), (iso_floor(_cushion(along="v", half=1)), rp),
                        (iso_floor(_cushion(along="u", half=0)), rp), (iso_floor(_cushion(along="u", half=1)), rp),
                        (iso_floor(_smalldome()), rp)]))
    # floors: seats (walkable like a stone floor), timber deck
    fl = props("floors_exterior_tilesandstone_01_5")
    out.append((FLOORS, [(iso_floor(_seats((250, 205, 20))), fl), (iso_floor(_seats((30, 52, 130))), fl),
                         (iso_floor(_deck()), props("floors_interior_tilesandwood_01_40")),
                         (iso_floor(_seats((48, 48, 52))), fl), (iso_floor(_seats((225, 225, 225))), fl),
                         (iso_floor(U.zebra(True)), [], [(-0.5, 0.0, -0.5, 0.5, 0.025, 0.5)]),
                         (iso_floor(U.zebra(False)), [], [(-0.5, 0.0, -0.5, 0.5, 0.025, 0.5)]),
                         (iso_floor(_rails(True)), [], [(-0.5, 0.0, -0.5, 0.5, 0.025, 0.5)]),
                         (iso_floor(_rails(False)), [], [(-0.5, 0.0, -0.5, 0.5, 0.025, 0.5)]),
                         (iso_floor(_cobble()), fl), (iso_floor(_granite()), fl)]))
    # sliced Blender objects (pz/slicer.py): domes, minarets, towers, statues
    import slicer
    for model in OBJ_MODELS:
        if disabled(model):
            continue
        fr = slicer.frames(model)
        bxs = slicer.boxes(model)
        meta = json.loads((slicer.ASSETS / f"{model}.json").read_text())
        nx, ny = meta["nx"], meta["ny"]
        solid = model in SOLID_OBJ or model.startswith("bin_")
        if model in HAND_GEOM and HAND_GEOM[model] and HAND_GEOM[model][0][0] == "cyl":
            geo = {tuple(k): list(HAND_GEOM[model]) for k in slicer.keys(model)}      # already tile-local
        elif model in HAND_GEOM:
            geo = _hand_geom(model, meta)
        else:
            geo = slicer.height_boxes(model, G=10 if model == "boga" else 4)
        tiles = []
        for (k, im), b in zip(fr, bxs):
            boxes = geo.get(tuple(k)) or [tuple(b)]
            tiles.append((im, [("alwaysDraw", "")] + ([("solidtrans", "")] if solid and k[2] == 0 else []),
                          boxes))
        out.append((f"ist_lm_obj_{model}", tiles))
    # tram track tiles, drawn from the real line (pz/trams.py)
    import trams
    _, imgs = trams.rail_tiles()
    for si in range(0, len(imgs), trams.PER_SET):
        out.append((f"ist_lm_rail_{si // trams.PER_SET:02d}",
                    [(iso_floor(im), [], [(-0.5, 0.0, -0.5, 0.5, 0.025, 0.5)]) for im in imgs[si:si + trams.PER_SET]]))
    # props: the bull (blocks movement like a statue)
    bull = Image.open(HERE / "assets" / "boga.png").convert("RGBA")
    fener = Image.open(HERE / "assets" / "fener.png").convert("RGBA")
    solid = [("BlocksPlacement", ""), ("solidtrans", ""), ("alwaysDraw", "")]
    out.append((PROPS, [(bull, [("CustomName", "Kadikoy Bogasi")] + solid,
                         [(-0.48, 0.0, -0.32, 0.48, 0.55, 0.32), (-0.42, 0.55, -0.22, 0.48, 1.45, 0.22)]),
                        (fener, [("CustomName", "Haydarpasa Feneri"), ("LightRadius", "6"), ("lightR", "120"),
                                 ("lightG", "255"), ("lightB", "120")] + solid,
                         [(-0.42, 0.0, -0.42, 0.42, 0.18, 0.42), (-0.22, 0.18, -0.22, 0.22, 2.2, 0.22)])]))
    # boards
    bt = []
    for key, text, bg, fg, n, lo, hi in BOARD_LIST:
        frames = SG.board_tiles(text, bg, fg, LEN=n, BOARD_LO=lo, BOARD_HI=hi)
        bt += [(f, SG.TILE_PROPS["N"], SG.GEOM_SIGN["N"]) for f in frames[:n]] +               [(f, SG.TILE_PROPS["W"], SG.GEOM_SIGN["W"]) for f in frames[n:]]
    out.append((BOARDS, bt))
    # pitch
    grass = props("blends_natural_01_16")
    allt = [(iso_floor(t), grass) for t in _pitch_tiles()[1]]
    for k in range(0, len(allt), PER_PITCH_SET):
        out.append((f"{PITCH}_{'abcdefghijklmnopqrstuvwxyz'[k // PER_PITCH_SET]}", allt[k:k + PER_PITCH_SET]))
    return out


# ---------------------------------------------------------------- stamping
# hand-made street props switched off (2026-11-07: to be redone from scratch the way Real USA's work in Viewpoint)
DISABLED_PREFIX = ()          # all props back: Viewpoint now draws them as real models (pz/modelpack.py)


def disabled(model):
    return model.startswith(DISABLED_PREFIX)


class Ctx:
    def __init__(self, rc, lay, lab, plans, base, veg, o, L):
        self.rc, self.lay, self.lab, self.plans, self.base, self.veg, self.o, self.L = rc, lay, lab, plans, base, veg, o, L
        self.H, self.W = lab.shape
        self.overlay = defaultdict(list)          # (z, x, y) -> sprites, drawn last
        self.ground = {}                          # (x, y) -> ground sprite replacing the generated one
        self.quiet = np.zeros(lab.shape, bool)    # no generated street furniture here
        self.nid = int(lab.max()) + 1
        self.done = []

    def px(self, lat, lon):
        x, y = self.rc.latlon_to_px(lat, lon)
        return int(round(x)), int(round(y))

    def centre_of(self, name, near=None):
        b = self.lay["buildings"]
        sel = b[b["name"] == name] if "name" in b else b.iloc[0:0]
        if not len(sel):
            return None
        cs = [(int(round(g.centroid.x - self.rc.x0)), int(round(self.rc.y_top - g.centroid.y))) for g in sel.geometry]
        if near is not None:                       # several buildings share the name: take the right one
            nx, ny = self.px(*near)
            cs.sort(key=lambda p: (p[0] - nx) ** 2 + (p[1] - ny) ** 2)
            if (cs[0][0] - nx) ** 2 + (cs[0][1] - ny) ** 2 > 60 ** 2:
                return None
        return cs[0]

    def centre_of_land(self, name):
        land = self.lay.get("land")
        if land is None or "name" not in land:
            return None
        sel = land[land["name"] == name]
        if not len(sel):
            return None
        c = sel.geometry.iloc[0].centroid
        return int(round(c.x - self.rc.x0)), int(round(self.rc.y_top - c.y))

    def aligned(self, name, shrink=True, near=None):
        """Axis-aligned rectangle (x0, y0, x1, y1) standing in for a rotated OSM footprint: the long side
        follows the nearer grid axis, the area matches the real one."""
        import math
        b = self.lay["buildings"]
        sel = b[b["name"] == name] if "name" in b else b.iloc[0:0]
        if not len(sel):
            return None
        g = sel.geometry.iloc[0]
        if near is not None and len(sel) > 1:
            nx, ny = self.px(*near)
            g = min(sel.geometry, key=lambda q: (q.centroid.x - self.rc.x0 - nx) ** 2
                    + (self.rc.y_top - q.centroid.y - ny) ** 2)
        if near is not None:
            nx, ny = self.px(*near)
            if (g.centroid.x - self.rc.x0 - nx) ** 2 + (self.rc.y_top - g.centroid.y - ny) ** 2 > 80 ** 2:
                return None
        r = list(g.minimum_rotated_rectangle.exterior.coords)
        e = [(math.hypot(r[i + 1][0] - r[i][0], r[i + 1][1] - r[i][1]),
              math.degrees(math.atan2(r[i + 1][1] - r[i][1], r[i + 1][0] - r[i][0]))) for i in range(2)]
        (L, aL), (S, _) = sorted(e, reverse=True)
        k = math.sqrt(g.area / max(1e-6, L * S)) if shrink else 1.0
        L, S = max(3, round(L * k)), max(3, round(S * k))
        horiz = abs(((aL + 90) % 180) - 90) <= 45
        w, h = (L, S) if horiz else (S, L)
        c = g.centroid
        cx, cy = int(round(c.x - self.rc.x0)), int(round(self.rc.y_top - c.y))
        return cx - w // 2, cy - h // 2, cx - w // 2 + w, cy - h // 2 + h

    def obj(self, model, x0, y0, z0=0):
        """Place a sliced Blender object with its footprint's NW corner on tile (x0, y0) at level z0."""
        if disabled(model):
            return
        import slicer
        for n, (i, j, k) in enumerate(slicer.keys(model)):
            self.overlay[(z0 + k, x0 + i, y0 + j)].append(f"ist_lm_obj_{model}_{n}")

    def paving(self, mask, sprite="floors_exterior_tilesandstone_01_3"):
        water = np.all(self.base == self.o.WATER, axis=-1)
        road = np.all(self.base == self.o.ASPHALT, axis=-1)
        m = mask & ~water & ~road & (self.lab == 0)
        for yy, xx in zip(*np.nonzero(m)):
            self.ground.setdefault((int(xx), int(yy)), sprite)
        self.veg[m] = self.o.VEG_NONE
        self.quiet |= m

    def fits(self, x0, y0, x1, y1, m=5):
        return x0 >= m and y0 >= m and x1 <= self.W - m and y1 <= self.H - m

    def clear(self, mask, ground=None):
        lab, plans = self.lab, self.plans
        for bid in np.unique(lab[mask]).tolist():
            if bid == 0:
                continue
            whole = lab == bid
            if (mask & whole).sum() > 0.25 * whole.sum():
                lab[whole] = 0
                plans.pop(bid, None)
            else:
                lab[mask & whole] = 0
        self.veg[mask] = self.o.VEG_NONE
        if ground is not None:
            self.base[mask] = ground
        self.quiet |= mask

    def building(self, mask, levels, style, roof_s, rooms, floor_s=None, group=None, amenity=""):
        bid = self.nid
        self.nid += 1
        self.lab[mask] = bid
        fl = floor_s or self.L.FLOORS_SHOP[0]
        self.plans[bid] = {"levels": levels, "rooms": (rooms * levels)[:levels], "style": style, "roof": roof_s,
                           "floor_home": fl, "floor_shop": fl, "amenity": amenity, "building": "landmark",
                           "tiles": int(mask.sum()), "group": group or bid}
        return bid

    def rect(self, x0, y0, x1, y1):
        m = np.zeros(self.lab.shape, bool)
        m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = True
        return m

    def board(self, key, edge, x, y, z):
        """Board starting at tile (x, y): edge N runs east along x, edge W runs north along y."""
        n = [b for b in BOARD_LIST if b[0] == key][0][4]
        for k in range(n):
            if edge == "N":
                self.overlay[(z, x + k, y)].append(board_sprite(key, "N", k))
            else:
                self.overlay[(z, x, y - k)].append(board_sprite(key, "W", k))


def stadium(c: Ctx):
    """Sukru Saracoglu after 3B Istanbul: stepped stands (north stand yellow, the rest navy) on grey
    concrete risers, a banded grey / glass / white facade and the white cushion roof over every stand,
    open above the pitch, black fascia on its inner edge and steel trusses over the corners."""
    p = c.centre_of("Chobani Stadyumu Fenerbahçe Şükrü Saracoğlu Spor Kompleksi")
    if p is None:
        return
    conc, glass, grey, white = (wall_style(n) for n in ("concrete", "glass", "lightgrey", "white"))
    # 1:1: the real bowl is ~30 m high - each stand band rises two storeys, so the facade is 9 storeys:
    # concrete plinth, glass shop/office band, grey cladding, the white top band under the roof
    fz = ([conc, glass, glass] + [grey] * (TIERS * STAND_LV - 2) + [white]) if STAND_LV > 1 else         [conc, glass, grey, grey, white]
    if _stadium(c, p, floor(0), floor(1), fz, ("fb", "ss")):
        c.done.append("stadium")
        _stadium_annex(c, "Fenerium Alt Fenerium")


def _stadium_annex(c: Ctx, name):
    """The club store block on the stadium's west side: a low navy-and-glass shop hall with a flat roof
    (Street View: big glass front, navy cladding), not a generic apartment."""
    q = c.centre_of(name)
    if q is None:
        return
    x, y = q
    win = c.lab[max(0, y - 15):y + 16, max(0, x - 15):x + 16]   # the centroid may fall outside an odd shape
    ids, n = np.unique(win[win > 0], return_counts=True)
    ids = [int(i) for i, _ in sorted(zip(ids, n), key=lambda t: -t[1])
           if int(i) in c.plans and c.plans[int(i)].get("building") != "landmark"]
    if not ids:
        return
    bid = ids[0]
    pl = c.plans[bid]
    pl["levels"] = 2
    pl["rooms"] = ["clothingstore", "office"]
    pl["style"] = wall_style("glass")
    pl["style_z"] = [wall_style("glass"), wall_style("lightgrey")]
    pl["roof"] = roof(2)
    pl["nowin"] = True


def tupras(c: Ctx):
    """Tupras Stadyumu (Besiktas) after 3B Istanbul: oval bowl, black seats, the white colonnade facade
    towards Dolmabahce and a cream cushion roof."""
    p = c.centre_of_land("Tüpraş Stadyumu")
    if p is None:
        return
    col = wall_style("colonnade")
    if _stadium(c, p, floor(3), floor(3), [wall_style("concrete"), col, col, col, wall_style("white")],
                ("bjk", "tupras"), rounded=True, trusses=False):
        c.done.append("tupras")


def _stadium(c: Ctx, p, seat_north, seat_other, facade_z, boards, rounded=False, trusses=True):
    cx, cy = p
    fx0, fy0 = cx - FIELD_W // 2, cy - FIELD_H // 2
    fx1, fy1 = fx0 + FIELD_W, fy0 + FIELD_H
    R = TIERS * BAND
    OUT = R + 1                                   # 1-tile facade ring round the stands
    sx0, sy0, sx1, sy1 = fx0 - OUT, fy0 - OUT, fx1 + OUT, fy1 + OUT
    if not c.fits(sx0 - 4, sy0 - 4, sx1 + 4, sy1 + 4):
        return False
    yy, xx = np.mgrid[0:c.H, 0:c.W]
    dx = np.maximum(np.maximum(fx0 - xx, xx - (fx1 - 1)), 0)
    dy = np.maximum(np.maximum(fy0 - yy, yy - (fy1 - 1)), 0)
    d = np.maximum(dx, dy)
    if rounded:                                   # circular corners: oval bowl
        d = np.where((dx > 0) & (dy > 0), np.ceil(np.hypot(dx, dy)).astype(d.dtype), d)
    c.clear(c.rect(sx0 - 3, sy0 - 3, sx1 + 3, sy1 + 3) & (d <= OUT + 3), c.o.CONCRETE)
    stands = (d > 0) & (d <= R)
    band = (d - 1) // BAND + 1
    north = (yy < fy0) & (dy >= dx)
    conc = wall_style("concrete")
    group = None
    for b in range(1, TIERS + 1):
        m = stands & (band == b)
        bid = c.building(m, b * STAND_LV, conc, seat_other, ["hall"], c.L.FLOORS_SHOP[0], group)
        c.plans[bid]["nowin"] = True
        c.plans[bid]["roof_tiles"] = {(int(x), int(y)): seat_north for y, x in zip(*np.nonzero(m & north))}
        group = group or bid
    top = TIERS * STAND_LV + 1
    ring = d == OUT
    fid = c.building(ring, top, conc, roof(2), ["hall"], c.L.FLOORS_SHOP[0], group)
    c.plans[fid]["roof_tiles"] = {(int(x), int(y)): (roof(6 + int(x) % 2) if dy[y, x] >= dx[y, x] else roof(8 + int(y) % 2))
                                  for y, x in zip(*np.nonzero(ring))}
    c.plans[fid]["nowin"] = True
    c.plans[fid]["style_z"] = facade_z
    # cushion roof at the facade's top level over the stands, open above the pitch and the first rows
    OPEN = 3 * K
    corner = (dx > 0) & (dy > 0)
    for y, x in zip(*np.nonzero(stands & (d >= OPEN))):
        y, x = int(y), int(x)
        if d[y, x] == OPEN:
            s = roof(3)
        elif trusses and corner[y, x] and abs(int(dx[y, x]) - int(dy[y, x])) == 0:
            nw_se = (x < fx0) == (y < fy0)
            s = roof(4 if nw_se else 5)
        elif dy[y, x] >= dx[y, x]:              # north / south stands: cushions run N-S (radial)
            s = roof(6 + x % 2)
        else:                                    # east / west stands: cushions run E-W
            s = roof(8 + y % 2)
        c.overlay[(top, x, y)].append(s)
    for y in range(FIELD_H):
        for x in range(FIELD_W):
            c.ground[(fx0 + x, fy0 + y)] = pitch_sprite(x, y)
    c.quiet[fy0:fy1, fx0:fx1] = True
    # name boards on the white top band of the two facades the camera sees (south / east)
    c.board(boards[0], "N", cx - 6 * K, fy1 + OUT, top - 1)
    c.board(boards[1], "W", fx1 + OUT, cy + 7 * K, top - 1)
    return True


def iskele(c: Ctx):
    """Kadikoy ferry terminal after 3B Istanbul: a long cream-white hall standing out into the water,
    dark grey roof, a taller middle hall under a white roof, KADIKOY over the land-side front."""
    p = c.centre_of("Kadıköy İskelesi")
    if p is None:
        return
    cx, cy = p
    x0, y0, x1, y1 = cx - 13 * K, cy - 3 * K, cx + 13 * K, cy + 3 * K
    if not c.fits(x0 - 3, y0 - 3, x1 + 3, y1 + 3):
        return
    c.clear(c.rect(x0 - 1, y0 - 1, x1 + 1, y1 + 1), c.o.CONCRETE)
    for yy, xx in zip(*np.nonzero(c.rect(x0 - 1, y0 - 1, x1 + 1, y1 + 1) & ~c.rect(x0, y0, x1, y1))):
        c.ground[(int(xx), int(yy))] = floor(2)                 # timber apron round the hall
    white, slate = wall_style("white"), roof(0)
    rooms = ["generalstore", "office"]
    g = c.building(c.rect(x0, y0, cx - 3 * K, y1), 2, white, slate, rooms)
    c.building(c.rect(cx - 3 * K, y0, cx + 3 * K, y1), 3, white, roof(1), rooms + ["office"], group=g)
    c.building(c.rect(cx + 3 * K, y0, x1, y1), 2, white, slate, rooms, group=g)
    c.board("kadikoy", "N", cx - 3, y1, 1)
    c.done.append("iskele")
    piers(c, cx, cy)


def piers(c: Ctx, cx, cy, reach=60 * K):
    land = c.lay.get("land")
    if land is None or "man_made" not in land:
        return
    sel = land[land["man_made"] == "pier"]
    if not len(sel):
        return
    m = c.o.raster_mask(c.rc, sel.geometry)
    near = c.rect(cx - reach, cy - reach, cx + reach, cy + reach)
    m &= near & (c.lab == 0)
    for y, x in zip(*np.nonzero(m)):
        c.ground[(int(x), int(y))] = floor(2)
    c.quiet |= m
    water = np.all(c.base == c.o.WATER, axis=-1) & ~m
    _railings(c, m, water)


def _railings(c: Ctx, walk, water):
    """White balustrade on every edge between `walk` and `water`."""
    H, W = walk.shape
    ys, xs = np.nonzero(walk)
    for y, x in zip(ys.tolist(), xs.tolist()):
        if x > 0 and water[y, x - 1]:
            c.overlay[(0, x, y)].append("fixtures_railings_01_64")
        if y > 0 and water[y - 1, x]:
            c.overlay[(0, x, y)].append("fixtures_railings_01_65")
        if x + 1 < W and water[y, x + 1]:
            c.overlay[(0, x + 1, y)].append("fixtures_railings_01_64")
        if y + 1 < H and water[y + 1, x]:
            c.overlay[(0, x, y + 1)].append("fixtures_railings_01_65")


def rihtim(c: Ctx):
    """Seafront promenade between Haydarpasa and Moda burnu."""
    (ax, ay), (bx, by) = c.px(41.0000, 29.0150), c.px(40.9860, 29.0300)
    x0, x1, y0, y1 = max(0, min(ax, bx)), min(c.W, max(ax, bx)), max(0, min(ay, by)), min(c.H, max(ay, by))
    if x1 - x0 < 10 or y1 - y0 < 10:
        return
    box = c.rect(x0, y0, x1, y1)
    water = np.all(c.base == c.o.WATER, axis=-1)
    road = np.all(c.base == c.o.ASPHALT, axis=-1)
    land = ~water & (c.lab == 0) & ~road & box
    edge = np.zeros_like(land)
    edge[:, 1:] |= land[:, 1:] & water[:, :-1]
    edge[:, :-1] |= land[:, :-1] & water[:, 1:]
    edge[1:, :] |= land[1:, :] & water[:-1, :]
    edge[:-1, :] |= land[:-1, :] & water[1:, :]
    if not edge.any():
        return
    # 3-tile stone promenade along the water
    prom = edge.copy()
    for _ in range(2):
        g = prom.copy()
        g[1:, :] |= prom[:-1, :]
        g[:-1, :] |= prom[1:, :]
        g[:, 1:] |= prom[:, :-1]
        g[:, :-1] |= prom[:, 1:]
        prom = g & land
    for y, x in zip(*np.nonzero(prom)):
        if (int(x), int(y)) not in c.ground:
            c.ground[(int(x), int(y))] = "floors_exterior_tilesandstone_01_7"
    c.veg[prom] = c.o.VEG_NONE
    c.quiet |= prom
    _railings(c, edge, water)
    # lamps and benches one tile in from the railing
    inner = prom & ~edge
    ys, xs = np.nonzero(inner)
    for y, x in zip(ys.tolist(), xs.tolist()):
        if (x * 7 + y * 3) % 17 == 0:
            c.overlay[(0, x, y)].append("lighting_outdoor_01_8")
        elif (x * 5 + y * 11) % 23 == 0 and x + 1 < c.W and inner[y, x + 1]:
            c.overlay[(0, x, y)].append("furniture_seating_outdoor_01_0")
            c.overlay[(0, x + 1, y)].append("furniture_seating_outdoor_01_1")
    c.done.append("rihtim")


def restyle(c: Ctx, name, levels, style, roof_s):
    """Give an OSM landmark that the generator already placed a hand-picked height and look."""
    b = c.lay["buildings"]
    sel = b[b["name"] == name] if "name" in b else b.iloc[0:0]
    if not len(sel):
        return
    m = c.o.raster_mask(c.rc, sel.geometry)
    for bid in np.unique(c.lab[m]).tolist():
        if bid and bid in c.plans:
            p = c.plans[bid]
            p["levels"], p["style"], p["roof"] = levels, style, roof_s
            p["rooms"] = (p["rooms"] * levels)[:levels]
    c.done.append(name)


def small_piers(c: Ctx):
    for nm in ("Kadıköy (Beşiktaş) İskelesi",):
        restyle(c, nm, 1, wall_style("white"), roof(0))


def haydarpasa(c: Ctx):
    p = c.centre_of("Haydarpaşa Tren İstasyonu")
    if p is None:
        return
    cx, cy = p
    x0, y0, x1, y1 = cx - 7 * K, cy - 13 * K, cx + 7 * K, cy + 13 * K
    if not c.fits(x0 - 3, y0 - 3, x1 + 3, y1 + 3):
        return
    c.clear(c.rect(x0 - 2, y0 - 2, x1 + 2, y1 + 2), c.o.CONCRETE)
    stone, slate = wall_style("haydarpasa"), roof(0)
    body = c.rect(x0, y0, x1, y1)
    T = 4 * K
    towers = c.rect(x0, y0, x0 + T, y0 + T) | c.rect(x0, y1 - T, x0 + T, y1)     # sea side (west)
    g = c.building(body & ~towers, 5, stone, slate, ["office", "generalstore"])
    c.building(c.rect(x0, y0, x0 + T, y0 + T), 7, stone, slate, ["office"], group=g)
    c.building(c.rect(x0, y1 - T, x0 + T, y1), 7, stone, slate, ["office"], group=g)
    cone = "cone_roof" if K == 1 else f"cone_roof_x{K}"
    c.obj(cone, x0, y0, 7)                                          # pointed slate caps (3B Istanbul)
    c.obj(cone, x0, y1 - T, 7)
    # stone quay round the station and the breakwaters with their lights (3B Istanbul)
    water = np.all(c.base == c.o.WATER, axis=-1)
    quay = c.rect(x0 - 5 * K, y0 - 5 * K, x1 + 5 * K, y1 + 5 * K) & ~water & (c.lab == 0) & ~np.all(c.base == c.o.ASPHALT, axis=-1)
    for yy, xx in zip(*np.nonzero(quay)):
        c.ground.setdefault((int(xx), int(yy)), "floors_exterior_tilesandstone_01_3")
    c.quiet |= quay
    land = c.lay.get("land")
    if land is not None and "man_made" in land:
        for g_ in land[land["man_made"] == "breakwater"].geometry:
            m = c.o.raster_mask(c.rc, [g_]) & (c.lab == 0)
            ys, xs = np.nonzero(m)
            if not len(xs):
                continue
            for yy, xx in zip(ys.tolist(), xs.tolist()):
                c.ground[(xx, yy)] = "floors_exterior_tilesandstone_01_4"
            c.quiet |= m
            k = int(np.argmax((xs - cx) ** 2 + (ys - cy) ** 2))     # far tip
            c.overlay[(0, int(xs[k]), int(ys[k]))].append(f"{PROPS}_1")
    c.done.append("haydarpasa")


def opera(c: Ctx):
    p = c.centre_of("Süreyya Operası")
    if p is None:
        return
    cx, cy = p
    x0, y0, x1, y1 = cx - 9 * K, cy - 5 * K, cx + 9 * K, cy + 5 * K
    if not c.fits(x0 - 3, y0 - 3, x1 + 3, y1 + 3):
        return
    plaza = c.rect(x0 - 2 * K, y0 - 2 * K, x1 + 5 * K, y1 + 6 * K)   # open square in front, like Bahariye
    c.clear(plaza, c.o.CONCRETE)
    for yy, xx in zip(*np.nonzero(plaza & ~c.rect(x0, y0, x1, y1))):
        c.ground[(int(xx), int(yy))] = "floors_exterior_tilesandstone_01_13"
    c.building(c.rect(x0, y0, x1, y1), 3, wall_style("opera"), roof(1), ["hall"])
    c.board("opera", "N", cx - 4 * K, y1, 1)
    c.done.append("opera")


def boga(c: Ctx):
    x, y = c.px(40.99049, 29.02921)
    if not c.fits(x - 4, y - 4, x + 4, y + 4):
        return
    sq = c.rect(x - 2, y - 2, x + 3, y + 3)
    c.clear(sq, c.o.CONCRETE)
    for yy, xx in zip(*np.nonzero(sq)):
        c.ground[(int(xx), int(yy))] = "floors_exterior_tilesandstone_01_5"
    c.obj("boga", x - 1, y, 0)                  # sliced Blender model (2 x 1 tiles) - proper Viewpoint shape
    for dx, dy in ((-2, -2), (2, -2), (-2, 2), (2, 2)):
        c.overlay[(0, x + dx, y + dy)].append("lighting_outdoor_01_8")
    c.done.append("boga")


def mosque(c: Ctx, name, near, n=9, dome="mosque_dome_big", minarets=("NW", "NE"), tall="minaret_tall",
           plaza=4, levels=2):
    if K > 1:                                    # no 1:1 dome / minaret models yet: keep the real footprint
        return
    """Ottoman mosque: marble prayer hall, lead dome on a windowed drum, pencil minarets, paved precinct."""
    p = c.centre_of(name, near)
    if p is None:
        return
    cx, cy = p
    x0, y0 = cx - n // 2, cy - n // 2
    x1, y1 = x0 + n, y0 + n
    if not c.fits(x0 - plaza - 2, y0 - plaza - 2, x1 + plaza + 2, y1 + plaza + 2):
        return
    area = c.rect(x0 - plaza, y0 - plaza, x1 + plaza, y1 + plaza)
    c.clear(c.rect(x0 - 1, y0 - 1, x1 + 1, y1 + 1), c.o.CONCRETE)
    c.paving(area, "floors_exterior_tilesandstone_01_3")
    c.building(c.rect(x0, y0, x1, y1), levels, wall_style("cami"), roof(0), ["hall"])
    dn = 8 if dome.endswith("big") else 6
    c.obj(dome, cx - dn // 2, cy - dn // 2, levels)
    spots = {"NW": (x0 - 1, y0 - 1), "NE": (x1, y0 - 1), "SW": (x0 - 1, y1), "SE": (x1, y1)}
    for k in minarets:
        mx, my = spots[k]
        c.clear(c.rect(mx, my, mx + 1, my + 1))
        c.obj(tall, mx, my, 0)
    c.done.append(name)


def dolmabahce(c: Ctx):
    """Dolmabahce Sarayi: marble wings with lead roofs along the shore, the Muayede hall under its dome,
    the clock tower by the gate."""
    parts = [("Dolmabahçe Sarayı Selamlık Bölümü", 3), ("Dolmabahçe Sarayı Muayede Salonu", 4),
             ("Dolmabahçe Sarayı Harem Bölümü", 3), ("Milli Saraylar Resim Müzesi;Resim Müzesi", 2),
             ("Dolmabahçe Sarayı Hazine-i Hassa Dairesi", 2), ("Domabahçe Sarayı Mefruşat Dairesi", 2)]
    done = False
    g = None
    land = c.lay.get("land")
    if land is not None and "name" in land:
        park = land[land["name"] == "Dolmabahçe Sarayı"]
        if len(park):
            pm = c.o.raster_mask(c.rc, park.geometry)
            if pm.any():
                c.clear(pm)                       # no generated apartments inside the palace grounds
    for name, lv in parts:
        r = c.aligned(name)
        if r is None or not c.fits(r[0] - 3, r[1] - 3, r[2] + 3, r[3] + 3):
            continue
        x0, y0, x1, y1 = r
        b = c.lay["buildings"]
        real = c.o.raster_mask(c.rc, b[b["name"] == name].geometry)
        c.clear(c.rect(x0, y0, x1, y1) | real, c.o.CONCRETE)
        c.paving(c.rect(x0 - 2, y0 - 2, x1 + 2, y1 + 2), "floors_exterior_tilesandstone_01_13")
        bid = c.building(c.rect(x0, y0, x1, y1), lv, wall_style("saray"), roof(0), ["hall"], group=g)
        g = g or bid
        if "Muayede" in name:
            mx, my = (x0 + x1) // 2 - 6, (y0 + y1) // 2 - 6
            c.obj("palace_dome", mx, my, lv)
        done = True
    r = c.aligned("Dolmabahçe Saat Kulesi", shrink=False)
    if r is not None and c.fits(r[0] - 3, r[1] - 3, r[2] + 3, r[3] + 3):
        cx, cy = (r[0] + r[2]) // 2, (r[1] + r[3]) // 2
        c.clear(c.rect(cx - 3, cy - 3, cx + 4, cy + 4), c.o.CONCRETE)
        c.paving(c.rect(cx - 3, cy - 3, cx + 4, cy + 4), "floors_exterior_tilesandstone_01_13")
        c.obj("clock_tower", cx - 1, cy - 1, 0)
        done = True
    if done:
        c.done.append("dolmabahce")


def ciragan(c: Ctx):
    for nm in ("Çırağan Sarayı", "Çırağan Sarayı Kempinski"):
        restyle(c, nm, 3, wall_style("saray"), roof(0))


def monuments_besiktas(c: Ctx):
    x, y = c.px(41.04158, 29.00636)                    # Barbaros Hayreddin Pasa Aniti, Besiktas iskele
    if 0 <= x < c.W and 0 <= y < c.H:                  # on a region edge: nudge it inside this region
        x, y = min(max(x, 9), c.W - 9), min(max(y, 9), c.H - 9)
        sq = c.rect(x - 5, y - 5, x + 6, y + 6)
        c.clear(sq, c.o.CONCRETE)
        for yy, xx in zip(*np.nonzero(sq)):
            c.ground[(int(xx), int(yy))] = "floors_exterior_tilesandstone_01_13"
        c.quiet |= sq
        c.obj("barbaros", x - 1, y - 1, 0)
        c.done.append("barbaros")
    x, y = c.px(41.04355, 29.0042)                     # BJK 100. yil Kartal heykeli
    if 0 <= x < c.W and 0 <= y < c.H:
        x, y = min(max(x, 7), c.W - 7), min(max(y, 7), c.H - 7)
        sq = c.rect(x - 2, y - 2, x + 4, y + 4)
        c.clear(sq, c.o.CONCRETE)
        for yy, xx in zip(*np.nonzero(sq)):
            c.ground[(int(xx), int(yy))] = "floors_exterior_tilesandstone_01_5"
        c.quiet |= sq
        c.obj("eagle", x, y, 0)
        c.done.append("kartal")


def mosques_besiktas(c: Ctx):
    mosque(c, "Bezmialem Valide Sultan Camii", (41.03675, 28.99531), minarets=("NW", "SW"))   # Dolmabahce C.
    mosque(c, "Büyük Mecidiye Camii", (41.04729, 29.02682), minarets=("NW", "NE"))            # Ortakoy Camii
    mosque(c, "Sinan Paşa Camisi", (41.04234, 29.00618), n=10, dome="mosque_dome", minarets=("NW",),
           tall="minaret")


def imperial_mosque(c: Ctx, name, near, n, roof_model, wall, levels=3, court=True, minarets=(),
                    minaret_model="minaret_tall", qibla_minaret="minaret_3", precinct=5):
    """Classical Ottoman mosque complex: square prayer hall under its dome cascade (sliced Blender roof),
    arcaded courtyard of small lead domes with a sadirvan, pencil minarets, paved precinct.
    minarets: subset of {"hall", "court_far", "court_near"} - corners of the hall / of the courtyard."""
    r = c.aligned(name, near=near)
    if r is None:
        return
    x0, y0, x1, y1 = r
    w, h = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    if court:
        if w >= h:                  # qibla to the south-east: hall on the east, courtyard to the west
            hx0, hy0 = cx, cy - n // 2
            kx0, ky0 = cx - n, hy0
        else:                       # hall to the south, courtyard to the north
            hx0, hy0 = cx - n // 2, cy
            kx0, ky0 = hx0, cy - n
    else:
        hx0, hy0 = cx - n // 2, cy - n // 2
        kx0 = ky0 = None
    allx0 = min(hx0, kx0 if kx0 is not None else hx0)
    ally0 = min(hy0, ky0 if ky0 is not None else hy0)
    allx1 = max(hx0 + n, (kx0 + n) if kx0 is not None else hx0 + n)
    ally1 = max(hy0 + n, (ky0 + n) if ky0 is not None else hy0 + n)
    if not c.fits(allx0 - precinct - 1, ally0 - precinct - 1, allx1 + precinct + 1, ally1 + precinct + 1):
        return
    b = c.lay["buildings"]
    real = c.o.raster_mask(c.rc, b[b["name"] == name].geometry)
    c.clear(c.rect(allx0 - precinct + 3, ally0 - precinct + 3, allx1 + precinct - 3, ally1 + precinct - 3) | real,
            c.o.CONCRETE)
    c.paving(c.rect(allx0 - precinct, ally0 - precinct, allx1 + precinct, ally1 + precinct),
             "floors_exterior_tilesandstone_01_3")
    g = c.building(c.rect(hx0, hy0, hx0 + n, hy0 + n), levels, wall_style(wall), roof(0), ["hall"])
    c.obj(roof_model, hx0, hy0, levels)
    if court:
        ring = c.rect(kx0, ky0, kx0 + n, ky0 + n) & ~c.rect(kx0 + 2, ky0 + 2, kx0 + n - 2, ky0 + n - 2)
        ring &= c.lab == 0
        a = c.building(ring, 1, wall_style(wall), roof(10), ["hall"], group=g)
        c.plans[a]["nowin"] = True
        inner = c.rect(kx0 + 2, ky0 + 2, kx0 + n - 2, ky0 + n - 2)
        for yy, xx in zip(*np.nonzero(inner)):
            c.ground[(int(xx), int(yy))] = "floors_exterior_tilesandstone_01_13"
        c.quiet |= inner
        c.overlay[(0, kx0 + n // 2, ky0 + n // 2)].append("location_community_park_01_48")   # sadirvan
    spots = []
    if "hall" in minarets:
        spots += [(hx0 - 1, hy0 - 1, qibla_minaret), (hx0 + n, hy0 - 1, qibla_minaret),
                  (hx0 - 1, hy0 + n, qibla_minaret), (hx0 + n, hy0 + n, qibla_minaret)]
    if court and ("court_far" in minarets or "court_near" in minarets):
        if w >= h:
            far = [(kx0 - 1, ky0 - 1), (kx0 - 1, ky0 + n)]
            near_ = [(kx0 + n - 1, ky0 - 1), (kx0 + n - 1, ky0 + n)]
        else:
            far = [(kx0 - 1, ky0 - 1), (kx0 + n, ky0 - 1)]
            near_ = [(kx0 - 1, ky0 + n - 1), (kx0 + n, ky0 + n - 1)]
        if "court_far" in minarets:
            spots += [(x, y, minaret_model) for x, y in far]
        if "court_near" in minarets:
            spots += [(x, y, minaret_model) for x, y in near_]
    for mx, my, mm in spots:
        if (mx, my) in {(k[1], k[2]) for k in c.overlay if k[0] == 0 and "minaret" in " ".join(c.overlay[k])}:
            continue
        c.lab[my, mx] = 0
        c.obj(mm, mx, my, 0)
    c.done.append(name)


def bazaar(c: Ctx, land_name=None, building_name=None, near=None, levels=1):
    """Kapalicarsi / Misir Carsisi: every building of the bazaar under small lead domes, stone walls."""
    m = None
    if land_name:
        land = c.lay.get("land")
        if land is not None and "name" in land:
            sel = land[land["name"] == land_name]
            if len(sel):
                m = c.o.raster_mask(c.rc, sel.geometry)
    elif building_name:
        b = c.lay["buildings"]
        sel = b[b["name"] == building_name]
        if len(sel):
            m = c.o.raster_mask(c.rc, sel.geometry)
    if m is None or not m.any():
        return
    if land_name:
        # Kapalicarsi: shop blocks between covered streets - the streets stay open ground (doors face them)
        # with a roof of small lead domes one level up, so from outside the whole bazaar is one domed roof
        from scipy import ndimage as ndi
        c.clear(m, c.o.CONCRETE)
        yy, xx = np.mgrid[0:c.H, 0:c.W]
        lane = m & (((xx % 9) < 2) | ((yy % 8) < 2))
        blocks, nb = ndi.label(m & ~lane)
        made = 0
        for k in range(1, nb + 1):
            bm = blocks == k
            if bm.sum() < 8:
                lane |= bm
                continue
            bid = c.building(bm, 1, wall_style("carsi"), roof(10),
                             [c.L.SHOP_ROOMS[(k * 7) % len(c.L.SHOP_ROOMS)]])
            made += 1
        for yy_, xx_ in zip(*np.nonzero(lane)):
            c.ground[(int(xx_), int(yy_))] = "floors_exterior_tilesandstone_01_13"
            c.overlay[(1, int(xx_), int(yy_))].append(roof(10))
        c.quiet |= lane
        if made:
            c.done.append(land_name)
        return
    n = 0
    for bid in np.unique(c.lab[m]).tolist():
        if bid and bid in c.plans:
            p = c.plans[bid]
            if p.get("building") == "landmark":
                continue
            p["levels"], p["style"], p["roof"] = levels, wall_style("carsi"), roof(10)
            p["rooms"] = (p["rooms"] * levels)[:levels]
            n += 1
    if n:
        c.done.append(land_name or building_name)


def hippodrome(c: Ctx):
    """Sultanahmet Meydani: paved square with the Theodosius obelisk, the Walled obelisk, the serpent
    column and the German fountain."""
    land = c.lay.get("land")
    if land is not None and "name" in land:
        sel = land[land["name"] == "Sultanahmet Meydanı"]
        if len(sel):
            m = c.o.raster_mask(c.rc, sel.geometry)
            if m.any():
                c.clear(m)
                c.paving(m, "floors_exterior_tilesandstone_01_5")
        park = land[land["name"] == "Sultan Ahmet Parkı"]
        if len(park):
            m = c.o.raster_mask(c.rc, park.geometry)
            for bid in np.unique(c.lab[m]).tolist():     # the park between the two mosques has no blocks
                if bid and c.plans.get(bid, {}).get("building") != "landmark":
                    c.lab[c.lab == bid] = 0
                    c.plans.pop(bid, None)
    placed = []
    for model, (lat, lon) in (("obelisk", (41.00594, 28.97529)), ("obelisk", (41.00533, 28.97477)),
                              ("german_fountain", (41.00711, 28.97668))):
        x, y = c.px(lat, lon)
        if not c.fits(x - 3, y - 3, x + 3, y + 3):
            continue
        c.clear(c.rect(x - 1, y - 1, x + 3, y + 3), c.o.CONCRETE)
        c.paving(c.rect(x - 2, y - 2, x + 4, y + 4), "floors_exterior_tilesandstone_01_5")
        c.obj(model, x, y, 0)
        placed.append(model)
    x, y = c.px(41.00566, 28.97511)                          # serpent column: a slim bronze post
    if c.fits(x - 2, y - 2, x + 2, y + 2):
        c.overlay[(0, x, y)].append("fixtures_railings_01_79")
    if placed:
        c.done.append("hipodrom")


def fatih(c: Ctx):
    imperial_mosque(c, "Ayasofya", (41.00854, 28.97997), 24, "ayasofya_roof", "ayasofya", levels=3, court=False,
                    minarets=("hall",), qibla_minaret="minaret_tall", precinct=12)
    imperial_mosque(c, "Sultanahmet Camii", (41.00535, 28.97673), 22, "sultanahmet_roof", "cami", levels=3,
                    minarets=("hall", "court_far"), precinct=8)
    imperial_mosque(c, "Süleymaniye Camii", (41.0162, 28.96387), 20, "suleymaniye_roof", "cami", levels=3,
                    minarets=("court_far", "court_near"))
    imperial_mosque(c, "Yeni Camii", (41.01693, 28.9721), 14, "yenicami_roof", "cami", levels=2,
                    minarets=("court_near",))
    imperial_mosque(c, "Beyazıt Camii", (41.01024, 28.9653), 14, "beyazit_roof", "cami", levels=2,
                    minarets=("court_near",))
    bazaar(c, land_name="Kapalı Çarşı")
    bazaar(c, building_name="Mısır Çarşısı", levels=2)
    restyle(c, "İstanbul-Sirkeci", 2, wall_style("sirkeci"), roof(0))
    hippodrome(c)


def plaza(c: Ctx, x, y, r, sprite="floors_exterior_tilesandstone_01_5"):
    sq = c.rect(x - r, y - r, x + r + 1, y + r + 1)
    c.clear(sq, c.o.CONCRETE)
    for yy, xx in zip(*np.nonzero(sq)):
        c.ground[(int(xx), int(yy))] = sprite
    c.quiet |= sq


def galata_tower(c: Ctx):
    x, y = c.px(41.02562, 28.97417)
    if not c.fits(x - 9, y - 9, x + 9, y + 9):
        return
    plaza(c, x, y, 6, "floors_exterior_tilesandstone_01_13")
    c.obj("galata", x - 3, y - 3, 0)
    c.done.append("galata")


def taksim(c: Ctx):
    land = c.lay.get("land")
    if land is not None and "name" in land:
        sel = land[land["name"] == "Taksim Meydanı"]
        if len(sel):
            m = c.o.raster_mask(c.rc, sel.geometry)
            if m.any():
                c.clear(m, c.o.CONCRETE)
                c.paving(m, "floors_exterior_tilesandstone_01_5")
    x, y = c.px(41.03697, 28.98518)
    if c.fits(x - 6, y - 6, x + 6, y + 6):
        ring = c.rect(x - 4, y - 4, x + 5, y + 5)
        c.clear(ring, c.o.CONCRETE)
        for yy, xx in zip(*np.nonzero(ring)):
            c.ground[(int(xx), int(yy))] = "floors_exterior_tilesandstone_01_13"
        c.quiet |= ring
        c.obj("cumhuriyet", x - 2, y - 2, 0)
        c.done.append("cumhuriyet")
    restyle(c, "Taksim Cumhuriyet Sanat Galerisi", 1, wall_style("lightgrey"), roof(1))
    mosque(c, "Taksim Camii", (41.03698, 28.98406), n=10, minarets=("NW", "NE"), plaza=3)
    r = c.aligned("Atatürk Kültür Merkezi")               # new AKM: glass base, light cladding above
    if r is not None and c.fits(r[0] - 3, r[1] - 3, r[2] + 3, r[3] + 3):
        x0, y0, x1, y1 = r
        b_ = c.lay["buildings"]
        real = c.o.raster_mask(c.rc, b_[b_["name"] == "Atatürk Kültür Merkezi"].geometry)
        c.clear(c.rect(x0, y0, x1, y1) | real, c.o.CONCRETE)
        c.paving(c.rect(x0 - 2, y0 - 2, x1 + 2, y1 + 2), "floors_exterior_tilesandstone_01_5")
        bid = c.building(c.rect(x0, y0, x1, y1), 4, wall_style("lightgrey"), roof(1), ["hall"])
        c.plans[bid]["nowin"] = True
        c.plans[bid]["style_z"] = [wall_style("glass"), wall_style("glass"), wall_style("lightgrey"),
                                   wall_style("lightgrey")]
        c.done.append("akm")


def istiklal_trams(c: Ctx):
    import math
    r = c.lay["roads"]
    ist = r[r["name"].fillna("").str.contains("İstiklal")] if "name" in r else r.iloc[0:0]
    ist = ist[ist.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    if not len(ist):
        return
    for lat, lon in ((41.03357, 28.97750), (41.03530, 28.98140), (41.03150, 28.97520)):
        x, y = c.px(lat, lon)
        if not c.fits(x - 5, y - 5, x + 5, y + 5):
            continue
        from shapely.geometry import Point
        p = Point(x + c.rc.x0, c.rc.y_top - y)
        g = min(ist.geometry, key=lambda q: q.distance(p))
        if g.distance(p) > 15:
            continue
        cs = list(getattr(g, "geoms", [g])[0].coords) if g.geom_type != "LineString" else list(g.coords)
        dx, dy = cs[-1][0] - cs[0][0], cs[-1][1] - cs[0][1]
        horiz = abs(dx) >= abs(dy)
        q = g.interpolate(g.project(p))
        x, y = int(round(q.x - c.rc.x0)), int(round(c.rc.y_top - q.y))
        if horiz:
            c.clear(c.rect(x - 1, y, x + 2, y + 1))
            c.obj("tram_x", x - 1, y, 0)
        else:
            c.clear(c.rect(x, y - 1, x + 1, y + 2))
            c.obj("tram_y", x, y - 1, 0)
        c.done.append("tram")


def beyoglu(c: Ctx):
    galata_tower(c)
    taksim(c)
    istiklal_trams(c)
    mosque(c, "Nusretiye Camii", (41.02738, 28.98315), n=8, dome="mosque_dome", minarets=("NW", "NE"), plaza=3)
    mosque(c, "Kılıç Ali Paşa Camii", (41.02642, 28.98095), n=8, dome="mosque_dome", minarets=("NE",),
           tall="minaret", plaza=3)
    restyle(c, "Pera Palace Hotel", 5, wall_style("pera"), roof(0))


def kiz_kulesi(c: Ctx):
    """Kiz Kulesi on its islet off Salacak: the islet is made land (stone), the tower is a sliced object."""
    x, y = c.px(41.02113, 29.00413)
    if not c.fits(x - 6, y - 6, x + 8, y + 8):
        return
    isl = c.rect(x - 3, y - 3, x + 4, y + 3)
    c.base[isl] = c.o.CONCRETE
    c.lab[isl] = 0
    for yy, xx in zip(*np.nonzero(isl)):
        c.ground[(int(xx), int(yy))] = "floors_exterior_tilesandstone_01_4"
    c.quiet |= isl
    c.obj("kiz_kulesi", x - 3, y - 3, 0)
    c.done.append("kiz_kulesi")


def uskudar(c: Ctx):
    kiz_kulesi(c)
    mosque(c, "Mihrimah Sultan Camii", (41.02681, 29.01597), n=10, dome="mosque_dome_big",
           minarets=("NW", "NE"), plaza=4)
    mosque(c, "Yeni Valide Camii", (41.02476, 29.01507), n=10, dome="mosque_dome_big",
           minarets=("NW", "NE"), plaza=3)
    mosque(c, "Atik Valide Camii", (41.01891, 29.02366), n=10, dome="mosque_dome_big",
           minarets=("NW", "NE"), plaza=4)
    mosque(c, "Büyük Selimiye Camii", (41.00964, 29.01636), n=9, dome="mosque_dome_big",
           minarets=("NW", "NE"), plaza=3)
    mosque(c, "Rum Mehmet Paşa Camii", (41.02464, 29.01086), n=7, dome="mosque_dome", minarets=("NE",),
           tall="minaret", plaza=2)
    mosque(c, "Ayazma Cami", (41.0226, 29.00885), n=7, dome="mosque_dome", minarets=("NW", "NE"),
           tall="minaret", plaza=2)
    imperial_mosque(c, "Büyük Çamlıca Camii", (41.03436, 29.07037), 24, "camlica_roof", "cami_beyaz", levels=3,
                    minarets=("hall", "court_far"), qibla_minaret="minaret_3", minaret_model="minaret_3",
                    precinct=8)
    restyle(c, "Beylerbeyi Sarayı", 3, wall_style("saray"), roof(0))
    mosque(c, "Beylerbeyi Camii", (41.04514, 29.04575), n=8, dome="mosque_dome", minarets=("NW", "NE"),
           tall="minaret", plaza=2)


def rumeli_hisari(c: Ctx):
    """Rumeli Hisari: curtain walls along the real OSM outline (two levels, walkable rampart), the three
    great towers (north / south by the water, Saruca on the hill) and small towers along the walls."""
    from scipy import ndimage as ndi
    b = c.lay["buildings"]
    sel = b[b["name"] == "Rumeli Hisarı"] if "name" in b else b.iloc[0:0]
    if not len(sel):
        return
    from shapely.geometry import Polygon
    filled = [Polygon(p.exterior) for g in sel.geometry for p in c.o.iter_polys(g)]
    m = c.o.raster_mask(c.rc, filled)                 # the OSM footprint is the wall ring: fill its outline
    if m.sum() < 50:
        return
    ys, xs = np.nonzero(m)
    if xs.min() < 8 or ys.min() < 8 or xs.max() > c.W - 9 or ys.max() > c.H - 9:
        return
    area = ndi.binary_dilation(m, iterations=3)
    c.clear(area)
    ring = m & ~ndi.binary_erosion(m, structure=np.ones((3, 3), bool))   # 4-connected, no gaps on diagonals
    inside = m & ~ring
    for yy, xx in zip(*np.nonzero(inside)):                       # inner bailey: grass and stone paths
        c.ground[(int(xx), int(yy))] = ("floors_exterior_tilesandstone_01_3" if (xx + yy) % 9 == 0
                                        else "blends_natural_01_16")
    c.quiet |= area
    # towers: northmost, southmost, westmost (hill) points of the outline
    pts = list(zip(xs.tolist(), ys.tolist()))
    big = [min(pts, key=lambda p: p[1]), max(pts, key=lambda p: p[1])]
    rpts = list(zip(*np.nonzero(m & ~ndi.binary_erosion(m, structure=np.ones((3, 3), bool)))[::-1]))
    big.append(max(rpts, key=lambda p: min((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 for q in big)))
    tower = np.zeros_like(m)
    for (tx, ty) in big:
        tower[max(0, ty - 4):ty + 4, max(0, tx - 4):tx + 4] = True
    rys, rxs = np.nonzero(ring & ~tower)
    order = np.lexsort((rxs, rys))
    small = []
    for k in order[::22]:
        sx, sy = int(rxs[k]), int(rys[k])
        if all(abs(sx - a) + abs(sy - b2) > 12 for a, b2 in big + small):
            small.append((sx, sy))
    for (sx, sy) in small:
        tower[max(0, sy - 1):sy + 2, max(0, sx - 1):sx + 2] = True
    walls = ring & ~tower
    bid = c.building(walls, 2, wall_style("hisar_tas"), "floors_exterior_tilesandstone_01_3", ["hall"])
    c.plans[bid]["nowin"] = True
    c.lab[tower] = 0
    for (tx, ty) in big:
        c.obj("hisar_big", tx - 4, ty - 4, 0)
    for (sx, sy) in small:
        c.obj("hisar_small", sx - 1, sy - 1, 0)
    c.done.append(f"rumeli_hisari ({len(small)} small towers)")


def sariyer(c: Ctx):
    rumeli_hisari(c)
    restyle(c, "Huber Köşkü", 2, wall_style("pera"), roof(0))
    restyle(c, "Büyük Tarabya Oteli", 6, wall_style("white"), roof(1))


# District centres after Street View: a continuous street wall of attached blocks, a shop with a board on
# every street-front ground floor, the district's paving instead of grass, cafe tables in the alleys
CENTRES = {
    # name: (polygon lat/lon, storeys (min, max), ground ("cobble" / "granite" / None), cafes per 100 front tiles)
    "kadikoy": ([(40.9935, 29.0215), (40.9935, 29.0345), (40.9850, 29.0345), (40.9815, 29.0300),
                 (40.9815, 29.0215)], (5, 9), None, 0),
    "besiktas": ([(41.0465, 29.0000), (41.0465, 29.0095), (41.0410, 29.0095), (41.0410, 29.0000)],
                 (4, 7), "cobble", 6),
    "fatih": ([(41.0180, 28.9600), (41.0180, 28.9790), (41.0055, 28.9790), (41.0055, 28.9600)],
              (3, 5), "granite", 2),
    "beyoglu": ([(41.0380, 28.9700), (41.0380, 28.9880), (41.0240, 28.9880), (41.0240, 28.9700)],
                (5, 7), "granite", 3),
    "uskudar": ([(41.0290, 29.0110), (41.0290, 29.0230), (41.0215, 29.0230), (41.0215, 29.0110)],
                (3, 5), "cobble", 2),
}
CARSI = CENTRES["kadikoy"][0]


def centres_utm(o, skip=("kadikoy",)):
    """Union of the other centre polygons in UTM metres (the CRS of osm_local details before scaling)."""
    from pyproj import Transformer
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    t = Transformer.from_crs(4326, o.UTM_EPSG, always_xy=True)
    return unary_union([Polygon([t.transform(lon, lat) for lat, lon in pts])
                        for n, (pts, *_rest) in CENTRES.items() if n not in skip])
EXTRA_SIGNS = ["emlak", "berber", "optik", "pastane", "doner", "kirtasiye"]


def centre_mask(c, name):
    from shapely.geometry import Polygon
    pts = [c.rc.latlon_to_px(a, b) for a, b in CENTRES[name][0]]
    return c.o.raster_mask(c.rc, [Polygon([(x + c.rc.x0, c.rc.y_top - y) for x, y in pts])])


def dense_centre(c: Ctx, name):
    from scipy import ndimage as ndi
    import signs as SG
    M = centre_mask(c, name)
    if M.sum() < 100:
        return
    _, (lv0, lv1), ground, cafes = CENTRES[name]
    water = np.all(c.base == c.o.WATER, axis=-1)
    street = c.street
    road = np.all(c.base == c.o.ASPHALT, axis=-1)
    land = c.lay.get("land")
    park = np.zeros_like(M)
    if land is not None and len(land):
        lei = c.o.tag(land, "leisure")
        sel = land[lei.isin(["park", "garden", "playground"])]
        if len(sel):
            park = c.o.raster_mask(c.rc, sel.geometry)
    generic = {b for b, p in c.plans.items() if p.get("building") == "generic"}
    # 1) close the gaps: grow the generic lots into soft ground of their block within 7 tiles of a street
    soft = np.all(c.base == c.o.GRASS, axis=-1) | np.all(c.base == c.o.DIRT, axis=-1)
    near = ndi.distance_transform_cdt(~street, metric="taxicab") <= 7
    if c.rc.scale <= 1.5:                                                               # 1:1: real footprints only
        near[:] = False
    free = M & (c.lab == 0) & soft & near & ~street & ~water & ~park & ~c.quiet
    gl = np.where(np.isin(c.lab, list(generic)), c.lab, 0)
    grown = 0
    for _ in range(7):
        if not free.any():
            break
        best = np.zeros_like(gl)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            sh = np.roll(np.roll(gl, dy, 0), dx, 1)
            best = np.where((best == 0) & (sh > 0), sh, best)
        take = free & (best > 0)
        if not take.any():
            break
        gl[take] = best[take]
        c.lab[take] = best[take]
        free &= ~take
        grown += int(take.sum())
    for b in generic:
        if b in c.plans:
            c.plans[b]["tiles"] = int((c.lab == b).sum())
    # 2) paving: no lawns except the real parks; the district's stone on every pavement
    grass = np.all(c.base == c.o.GRASS, axis=-1)
    lawn = M & grass & ~park & (c.lab == 0)
    c.paving(lawn)
    c.base[lawn] = c.o.CONCRETE
    if ground:
        spr = floor(9 if ground == "cobble" else 10)
        walk = M & (c.lab == 0) & ~road & ~water & ~park & np.all(c.base == c.o.CONCRETE, axis=-1)
        for yy, xx in zip(*np.nonzero(walk)):
            c.ground[(int(xx), int(yy))] = spr
    # 3) every street-front ground floor is a shop with a board
    adj = np.zeros_like(street)
    adj[1:] |= street[:-1]
    adj[:-1] |= street[1:]
    adj[:, 1:] |= street[:, :-1]
    adj[:, :-1] |= street[:, 1:]
    shops = 0
    for b in generic:
        pl = c.plans.get(b)
        if pl is None:
            continue
        m = c.lab == b
        if not (m & M).any() or not (m & adj).any():
            continue
        h = c.L.h32("carsi", c.rc.x0, b)
        if pl["rooms"][0] not in c.L.SHOP_ROOMS:
            pl["rooms"][0] = c.L.SHOP_ROOMS[h % len(c.L.SHOP_ROOMS)]
        pl["levels"] = min(max(pl["levels"], lv0 + h % (lv1 - lv0 + 1)), lv1)
        pl["rooms"] = (pl["rooms"] + [c.L.HOME_ROOMS[k % 3] for k in range(pl["levels"])])[:pl["levels"]]
        if not pl.get("sign"):
            room = pl["rooms"][0]
            key = EXTRA_SIGNS[(h >> 8) % len(EXTRA_SIGNS)] if (h >> 4) % 4 == 0 else room
            pl["sign"] = "~" + SG.GENERIC[key][0]
        shops += 1
    # 4) cafe tables on pedestrian tiles right in front of a building
    nk = 0
    if cafes:
        bld = c.lab > 0
        nb = np.zeros_like(bld)
        nb[1:] |= bld[:-1]
        nb[:, 1:] |= bld[:, :-1]
        nb[:-1] |= bld[1:]
        nb[:, :-1] |= bld[:, 1:]
        spots = M & nb & (c.lab == 0) & ~road & ~water & ~c.quiet & np.all(c.base == c.o.CONCRETE, axis=-1)
        for yy, xx in zip(*np.nonzero(spots)):
            xx, yy = int(xx), int(yy)
            if c.L.h32("kafe", xx + int(c.rc.x0), yy) % 100 < cafes and not c.overlay.get((0, xx, yy)):
                c.obj("kafe", xx, yy, 0)
                c.quiet[yy, xx] = True
                nk += 1
    c.done.append(f"centre_{name} (+{grown} tiles, {shops} shops, {nk} cafes)")


def kadikoy_carsi(c: Ctx):
    dense_centre(c, "kadikoy")


def centres_other(c: Ctx):
    for n in ("besiktas", "fatih", "beyoglu", "uskudar"):
        dense_centre(c, n)


def sariyer_coast(c: Ctx):
    """Bosphorus shore after Street View (Rumelihisari, Bebek): a lawn strip between the coast road and the
    water with benches by the water and lamps along the road, no buildings on it."""
    from scipy import ndimage as ndi
    x0, y1 = c.px(41.070, 29.035)
    x1, y0 = c.px(41.120, 29.075)
    box_ = c.rect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    if not box_.any():
        return
    water = np.all(c.base == c.o.WATER, axis=-1)
    road = np.all(c.base == c.o.ASPHALT, axis=-1)
    shore = box_ & ~water & ~road & (ndi.distance_transform_cdt(~water, metric="taxicab") <= 2) & ~c.quiet
    shore &= c.lab == 0
    if shore.sum() < 20:
        return
    c.base[shore] = c.o.GRASS
    c.veg[shore] = c.o.VEG_NONE
    nb = nl = 0
    for yy, xx in zip(*np.nonzero(shore)):
        xx, yy = int(xx), int(yy)
        h = c.L.h32("sahil", xx + int(c.rc.x0), yy + int(c.rc.y_top))
        nearw = water[max(0, yy - 1):yy + 2, max(0, xx - 1):xx + 2].any()
        if nearw and h % 9 == 0:
            c.overlay[(0, xx, yy)].append("furniture_seating_outdoor_01_0")
            nb += 1
        elif not nearw and h % 11 == 0:
            c.overlay[(0, xx, yy)].append("lighting_outdoor_01_8")
            nl += 1
    c.quiet |= shore
    c.done.append(f"sariyer_coast ({int(shore.sum())} tiles, {nb} benches, {nl} lamps)")

def _cobble(px=128):
    """Arnavut kaldirimi: rounded grey-brown setts in staggered rows (floor 9)."""
    import random
    rnd = random.Random(9)
    im = Image.new("RGBA", (px, px), (70, 66, 60, 255))
    d = ImageDraw.Draw(im)
    r = px // 8
    for row in range(-1, 9):
        off = (row % 2) * r // 2
        for col in range(-1, 9):
            x, y = col * r + off + rnd.randint(-1, 1), row * r + rnd.randint(-1, 1)
            g = rnd.randint(105, 150)
            d.rounded_rectangle([x + 1, y + 1, x + r - 2, y + r - 2], radius=r // 3,
                                fill=(g, g - 4, g - 12, 255))
    return im


def _granite(px=128):
    """Big light granite slabs (Istiklal, Divanyolu) with thin joints (floor 10)."""
    import random
    rnd = random.Random(10)
    im = Image.new("RGBA", (px, px), (120, 118, 114, 255))
    d = ImageDraw.Draw(im)
    h = px // 4
    for row in range(4):
        x = -(row % 2) * h
        while x < px:
            w = h * rnd.choice((1, 2))
            g = rnd.randint(168, 190)
            d.rectangle([x + 1, row * h + 1, x + w - 2, row * h + h - 2], fill=(g, g - 2, g - 6, 255))
            x += w
    return im


def _rails(ns: bool, px=64):
    """Tram track set in the paving: granite strip, two steel rails with their grooves (7 N-S, 8 E-W)."""
    im = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for a0, a1, col in ((6, 58, (78, 76, 72, 200)), (13, 21, (30, 28, 26, 255)), (43, 51, (30, 28, 26, 255)),
                        (15, 19, (205, 205, 210, 255)), (45, 49, (205, 205, 210, 255))):
        d.rectangle([a0, 0, a1 - 1, px - 1] if ns else [0, a0, px - 1, a1 - 1], fill=col)
    return im


def moda_tram(c: Ctx):
    """Kadikoy - Moda nostalgic tram (OSM railway=tram): rails along the line, Bahariye's painted bollard
    balls every few tiles on both sides where the line runs through the pedestrian street."""
    import trams
    g = trams.load()
    if not len(g):
        return
    road = np.all(c.base == c.o.ASPHALT, axis=-1)
    rail = {}
    for geom in g.geometry:
        for line in getattr(geom, "geoms", [geom]):
            pts = [c.rc.latlon_to_px(lat, lon) for lon, lat in line.coords]
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                n = int(max(abs(x1 - x0), abs(y1 - y0)) * 4) + 1
                ns = abs(y1 - y0) >= abs(x1 - x0)
                for t in np.linspace(0, 1, n + 1):
                    x, y = int(np.floor(x0 + (x1 - x0) * t)), int(np.floor(y0 + (y1 - y0) * t))
                    if 2 <= x < c.W - 2 and 2 <= y < c.H - 2:
                        rail.setdefault((x, y), ns)
    if not rail:
        return
    gx, gy = trams.grid_origin()
    ox, oy = int(round(c.rc.x0 - gx)), int(round(gy - c.rc.y_top))
    placed = 0
    for (u, v), spr in trams.sprite_names().items():
        x, y = u - ox, v - oy
        if 0 <= x < c.W and 0 <= y < c.H:
            if c.plans.get(int(c.lab[y, x]), {}).get("building") == "generic":
                c.lab[y, x] = 0
            if c.lab[y, x]:
                continue
            c.overlay[(0, x, y)].append(spr)
            c.quiet[y, x] = True
            placed += 1
    balls = 0
    for (u, v) in trams.ball_spots():          # pedestrian stretches only: never on a road or in a building
        x, y = u - ox, v - oy
        if not (3 <= x < c.W - 3 and 3 <= y < c.H - 3) or road[y - 3:y + 4, x - 3:x + 4].any() or c.lab[y, x] \
                or c.overlay.get((0, x, y)):
            continue
        c.obj(f"top_{c.L.h32('top', x + ox, y + oy) % 6}", x, y, 0)
        c.quiet[y, x] = True
        balls += 1
    c.done.append(f"moda_tram ({placed} rail tiles, {balls} balls)")


ALL = [stadium, iskele, small_piers, rihtim, haydarpasa, opera, boga,
       kadikoy_carsi, moda_tram, tupras, dolmabahce, ciragan, mosques_besiktas, monuments_besiktas, fatih, beyoglu, uskudar, sariyer,
       centres_other, sariyer_coast]




def apply(rc, lay, lab, plans, base, veg, o, L, street=None):
    c = Ctx(rc, lay, lab, plans, base, veg, o, L)
    c.street = street if street is not None else np.all(base == o.ASPHALT, axis=-1)
    for f in ALL:
        f(c)
    return c
