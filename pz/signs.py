"""
signs.py - real shop signs (OSM name=*) as custom wall-mounted tiles.

Each sign is a fascia board three tiles long, drawn on the wall plane of a building's street front.
Only fronts the fixed PZ camera actually sees get one: the board sits on the N edge of the sidewalk tile
south of the building (Facing=S, attachedN) or on the W edge of the tile east of it (Facing=E, attachedW),
the same convention Real USA's shop signs use.

Registry: every distinct name gets a slot before any region is rendered, so sprite names are fixed and a
patch rebuild of a few regions stays consistent with the rest. Slot s -> tileset 1 + s // SLOTS_PER_SET,
tiles base..base+2 for the N-edge board, base+3..base+5 for the W-edge board (base = 6 * (s % SLOTS_PER_SET)).

Assets: <name>.pack (PZPK v1 atlas, 128x256 frames like the game's 2x tiles) + <name>.tiles (binary tdef v1)
+ .tiles.txt companion; mod.info needs `pack=IstanbulSigns` and `tiledef=istanbul_signs 7311`.
Text-only boards in our own colours: no brand logos are reproduced.
"""
from __future__ import annotations

import hashlib
import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PACK_NAME = "IstanbulSigns"
TILEDEF_NAME = "istanbul_signs"
TILEDEF_NUMBER = 7311          # mod tiledef file number; Real USA uses 6471-6473
SET_PREFIX = "ist_signs_"
SLOTS_PER_SET = 85             # 85 * 6 = 510 tiles <= 512 per tileset (IsoWorld.LoadTileDefinitions)
COLS = 8
LEN = 3                        # board length in tiles

FONT_DIR = Path(r"C:\Windows\Fonts")
FONTS = ["segoeuib.ttf", "arialbd.ttf"]

# board height on the wall (2x pixels above the floor line); a storey is 192 px
BOARD_LO, BOARD_HI = 154, 190

# colours (bg, fg) for common chains / categories - plain colours, text only
BRAND = {
    "a101": ((0, 84, 166), (255, 255, 255)),
    "bim": ((206, 17, 38), (255, 255, 255)),
    "şok": ((255, 205, 0), (30, 30, 120)),
    "migros": ((255, 120, 0), (255, 255, 255)),
    "migros jet": ((255, 120, 0), (255, 255, 255)),
    "carrefoursa": ((0, 70, 150), (255, 255, 255)),
    "starbucks": ((0, 98, 65), (255, 255, 255)),
    "burger king": ((245, 235, 220), (200, 40, 30)),
    "mcdonald's": ((200, 16, 46), (255, 199, 44)),
    "turkcell": ((255, 204, 0), (0, 40, 100)),
    "vodafone": ((230, 0, 0), (255, 255, 255)),
    "türk telekom": ((0, 60, 140), (255, 255, 255)),
    "garanti bankası": ((0, 120, 80), (255, 255, 255)),
    "türkiye iş bankası": ((0, 50, 140), (255, 255, 255)),
    "ziraat bankası": ((220, 0, 30), (255, 255, 255)),
    "akbank": ((220, 0, 0), (255, 255, 255)),
    "yapı kredi": ((0, 40, 110), (255, 255, 255)),
    "halkbank": ((0, 80, 160), (255, 255, 255)),
    "vakıfbank": ((255, 200, 0), (20, 20, 20)),
    "qnb": ((90, 20, 90), (255, 255, 255)),
    "denizbank": ((0, 70, 150), (255, 255, 255)),
    "istanbul halk ekmek": ((255, 255, 255), (200, 20, 20)),
}
CATEGORY = {
    "pharmacy": ((255, 255, 255), (210, 20, 30)),
    "bank": ((20, 50, 110), (255, 255, 255)),
    "bakery": ((120, 60, 20), (255, 230, 170)),
    "butcher": ((150, 20, 20), (255, 255, 255)),
    "hairdresser": ((20, 20, 20), (240, 240, 240)),
    "barber": ((20, 20, 20), (240, 240, 240)),
}
PALETTE = [
    ((24, 64, 44), (240, 230, 200)), ((20, 30, 70), (255, 255, 255)), ((110, 20, 30), (250, 235, 200)),
    ((25, 25, 25), (230, 190, 90)), ((245, 245, 240), (170, 20, 30)), ((245, 245, 240), (20, 40, 90)),
    ((60, 40, 30), (240, 220, 170)), ((0, 110, 120), (255, 255, 255)), ((200, 80, 20), (255, 255, 255)),
    ((40, 40, 40), (255, 255, 255)),
]


def _h(s: str) -> int:
    return int.from_bytes(hashlib.md5(s.encode("utf-8")).digest()[:4], "little")


def colours(name: str, shop=None, amenity=None):
    k = name.casefold().replace("i̇", "i")
    if k in BRAND:
        return BRAND[k]
    for c in (shop, amenity):
        if isinstance(c, str) and c in CATEGORY:
            return CATEGORY[c]
    return PALETTE[_h(name) % len(PALETTE)]


def display_text(name: str, shop=None, amenity=None) -> str:
    t = " ".join(name.split())
    if amenity == "pharmacy" and "eczane" not in t.casefold():
        t = f"{t} Eczanesi"
    return t


# ---------------------------------------------------------------- registry
def sprite(slot: int, edge: str, k: int) -> str:
    base = 6 * (slot % SLOTS_PER_SET) + (0 if edge == "N" else 3)
    return f"{SET_PREFIX}{slot // SLOTS_PER_SET + 1:03d}_{base + k}"


def build_registry(details, within=None, extra_within=None):
    """details: GeoDataFrame with name/shop/amenity. within: optional shapely geometry (same CRS).
    Returns {name: (slot, text, bg, fg)} - slots sorted by name so they are stable."""
    d = details[details["name"].notna() & (details["kind"] != "tree") & (details["amenity"] != "bench")]
    if within is not None:
        d = d[d.within(within)]
    first = {}
    for nm, sh, am in zip(d["name"], d["shop"], d["amenity"]):
        nm = " ".join(str(nm).split())
        if nm and nm not in first:
            first[nm] = (sh, am)
    reg = {}
    for slot, nm in enumerate(sorted(first)):
        sh, am = first[nm]
        bg, fg = colours(nm, sh, am)
        reg[nm] = (slot, display_text(nm, sh, am), bg, fg)
    # generic Turkish shop-type boards for street fronts without an OSM name (appended: stable slots)
    for k, (txt, bg, fg) in enumerate(GENERIC.values()):
        reg[f"~{txt}"] = (len(first) + k, txt, bg, fg)
    # names from the other hand-made district centres, appended after: earlier slots never move
    if extra_within is not None:
        e = details[details["name"].notna() & (details["kind"] != "tree") & (details["amenity"] != "bench")]
        e = e[e.within(extra_within)]
        more = {}
        for nm, sh, am in zip(e["name"], e["shop"], e["amenity"]):
            nm = " ".join(str(nm).split())
            if nm and nm not in reg and nm not in more:
                more[nm] = (sh, am)
        base = len(reg)
        for k, nm in enumerate(sorted(more)):
            sh, am = more[nm]
            bg, fg = colours(nm, sh, am)
            reg[nm] = (base + k, display_text(nm, sh, am), bg, fg)
    return reg


# room -> generic board (text, background, text colour), like the ground floors on Bahariye
GENERIC = {
    "pharmacy": ("ECZANE", (205, 25, 35), (255, 255, 255)),
    "jewelrystore": ("KUYUMCU", (35, 30, 30), (225, 185, 80)),
    "grocery": ("MARKET", (240, 240, 235), (200, 30, 30)),
    "conveniencestore": ("TEKEL BAYİ", (25, 70, 140), (255, 255, 255)),
    "bakery": ("FIRIN", (150, 70, 25), (255, 235, 190)),
    "cafe": ("KAFE", (40, 40, 40), (240, 240, 240)),
    "restaurantdining": ("LOKANTA", (170, 25, 30), (255, 230, 150)),
    "clothingstore": ("GİYİM", (245, 245, 245), (30, 30, 30)),
    "shoestore": ("AYAKKABI", (90, 20, 35), (255, 255, 255)),
    "electronicstore": ("ELEKTRONİK", (20, 90, 170), (255, 255, 255)),
    "butcher": ("KASAP", (130, 20, 20), (255, 255, 255)),
    "generalstore": ("BÜFE", (250, 200, 30), (30, 30, 30)),
    "emlak": ("EMLAK", (20, 110, 60), (255, 255, 255)),
    "berber": ("BERBER", (240, 240, 240), (30, 60, 140)),
    "optik": ("OPTİK", (30, 30, 30), (255, 255, 255)),
    "pastane": ("PASTANE", (250, 230, 235), (170, 30, 80)),
    "doner": ("DÖNER", (230, 120, 20), (255, 255, 255)),
    "kirtasiye": ("KIRTASİYE", (240, 230, 60), (30, 30, 120)),
}


# ---------------------------------------------------------------- drawing
def _font(size):
    for f in FONTS:
        p = FONT_DIR / f
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def _flat(text, bg, fg, w, h, ss=3):
    """Upright board texture (supersampled), w x h px after downscale."""
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), bg + (255,))
    d = ImageDraw.Draw(im)
    edge = tuple(max(0, c - 45) for c in bg) + (255,)
    d.rectangle([0, 0, W - 1, H - 1], outline=edge, width=2 * ss)
    pad = 5 * ss
    size = int(H * 0.62)
    while size > 8:
        f = _font(size)
        bb = d.textbbox((0, 0), text, font=f)
        if bb[2] - bb[0] <= W - 2 * pad and bb[3] - bb[1] <= H - 2 * pad:
            break
        size -= ss
    bb = d.textbbox((0, 0), text, font=f)
    d.text(((W - (bb[2] - bb[0])) / 2 - bb[0], (H - (bb[3] - bb[1])) / 2 - bb[1]), text, font=f, fill=fg + (255,))
    return im.resize((w, h), Image.LANCZOS)


def board_tiles(text, bg, fg, LEN=LEN, BOARD_LO=BOARD_LO, BOARD_HI=BOARD_HI):
    """2*LEN 128x256 frames: [N-edge tiles 0..2] + [W-edge tiles 0..2] (tile 0 = lowest x / highest y)."""
    run = 64 * LEN                         # horizontal screen run of the board
    bh = BOARD_HI - BOARD_LO
    flat = _flat(text, bg, fg, run, bh)
    out = []
    for edge in ("N", "W"):
        # global strip: tile k's sprite origin at (64k, +-32k); floor line of N edge: y = 192 + (x-64)/2
        Wg, Hg = 128 + 64 * LEN, 256 + 32 * LEN
        g = Image.new("RGBA", (Wg, Hg))
        if edge == "N":
            # board from x=64 (tile 0 N edge start) to x=64+run, descending 1/2 px per px
            coeffs = (1, 0, -64, -0.5, 1, -(192 - BOARD_HI) + 32)   # inverse map: (X,Y)->(u,v)
            sheared = flat.transform((Wg, Hg), Image.AFFINE, coeffs, Image.BICUBIC)
            g.alpha_composite(sheared)
            origins = [(64 * k, 32 * k) for k in range(LEN)]
        else:
            # W edge rises to the right; tile with the highest y is leftmost on screen
            # tile 0 (highest y) sprite at (0, 32*(LEN-1)); its W edge floor: y = 224 - x/2 (+offset)
            yoff = 32 * (LEN - 1)
            coeffs = (1, 0, 0, 0.5, 1, -(224 - BOARD_HI + yoff))
            sheared = flat.transform((Wg, Hg), Image.AFFINE, coeffs, Image.BICUBIC)
            g.alpha_composite(sheared)
            origins = [(64 * k, yoff - 32 * k) for k in range(LEN)]
        for k, (ox, oy) in enumerate(origins):
            fr = Image.new("RGBA", (128, 256))
            x0 = ox + (64 if edge == "N" else 0)            # columns belonging to this tile's edge
            a = 1 if x0 > 0 else 0                           # 1 px overlap so no seam shows between tiles
            part = g.crop((x0 - a, oy, x0 + 65, oy + 256))
            fr.alpha_composite(part, ((64 if edge == "N" else 0) - a, 0))
            out.append(fr)
    return out


# ---------------------------------------------------------------- writers
def _s(b: bytearray, s: str):
    e = s.encode("utf-8")
    b += struct.pack("<i", len(e)) + e


def write_pack(path: Path, frames: dict, page=2048):
    """frames {sprite: 128x256 RGBA}. PZPK v1, frames cropped to their opaque box."""
    items = []
    for name, im in frames.items():
        bb = im.getbbox()
        if bb is None:
            bb = (0, 0, 1, 1)
        items.append((name, im.crop(bb), bb[0], bb[1]))
    items.sort(key=lambda t: -t[1].height)
    pages, cur, x, y, row = [], [], 0, 0, 0
    for it in items:
        w, h = it[1].size
        if x + w > page:
            x, y, row = 0, y + row + 1, 0
        if y + h > page:
            pages.append(cur)
            cur, x, y, row = [], 0, 0, 0
        cur.append((it, x, y))
        x += w + 1
        row = max(row, h)
    if cur:
        pages.append(cur)
    b = bytearray(b"PZPK" + struct.pack("<ii", 1, len(pages)))
    for pi, pg in enumerate(pages):
        H = max(y + it[1].height for it, x, y in pg)
        H = 1 << (H - 1).bit_length()
        atlas = Image.new("RGBA", (page, H))
        _s(b, f"{PACK_NAME}{pi}")
        b += struct.pack("<ii", len(pg), 1)
        for (name, im, ox, oy), x, y in pg:
            atlas.paste(im, (x, y))
            _s(b, name)
            b += struct.pack("<8i", x, y, im.width, im.height, ox, oy, 128, 256)
        buf = io.BytesIO()
        atlas.save(buf, "PNG", optimize=True)
        b += struct.pack("<i", buf.tell()) + buf.getvalue()
    path.write_bytes(bytes(b))
    return len(pages)


TILE_PROPS = {
    "N": [("CustomName", "Sign"), ("Facing", "S"), ("attachedN", "")],
    "W": [("CustomName", "Sign"), ("Facing", "E"), ("attachedW", "")],
}


def sign_sets(n_slots: int):
    out = []
    for t in range(max(1, -(-n_slots // SLOTS_PER_SET))):
        ntiles = 6 * min(SLOTS_PER_SET, n_slots - t * SLOTS_PER_SET) if n_slots else 6
        out.append((f"{SET_PREFIX}{t + 1:03d}", [TILE_PROPS["N" if (i % 6) < 3 else "W"] for i in range(ntiles)]))
    return out


def write_tiledef(path: Path, sets):
    """sets: [(tileset_name, [props per tile index: list of (k, v), or None])]."""
    b = bytearray(b"tdef" + struct.pack("<ii", 1, len(sets)))
    txt = ["version = 1"]
    for t, (name, tiles) in enumerate(sets):
        ntiles = len(tiles)
        assert ntiles <= 512 and t < 512, name
        rows = -(-ntiles // COLS)
        b += f"{name}\n{name}.png\n".encode("utf-8") + struct.pack("<iiii", COLS, rows, t + 1, ntiles)
        txt += ["tileset", "{", f"    file = {name}", f"    size = {COLS},{rows}", f"    id = {t + 1}"]
        for i in range(ntiles):
            props = list(tiles[i] or [])
            b += struct.pack("<i", len(props))
            for k, v in props:
                b += f"{k}\n{v}\n".encode("utf-8")
            txt += [f"    // {name}_{i}", "    tile", "    {", f"        xy = {i % COLS},{i // COLS}"]
            txt += [f"        {k} = {v}" for k, v in props] + ["    }"]
        txt.append("}")
    path.write_bytes(bytes(b))
    Path(str(path) + ".txt").write_text("\n".join(txt) + "\n", encoding="utf-8")


STOREY_U = 2.4495            # one game level in tile-geometry units (tiles)
GEOM_SIGN = {"N": [(-0.5, 0.0, -0.5, 0.5, STOREY_U, -0.46)], "W": [(-0.5, 0.0, -0.5, -0.46, STOREY_U, 0.5)]}


def write_geometry(path: Path, sets_geom):
    """tileGeometry.txt for Viewpoint: sets_geom [(tileset, {index: [(x0, y0, z0, x1, y1, z1), ...]})],
    tile-local units (x east, y up, z south, tile centre at 0), written x10000 like the game's file."""
    def v(a, b, c):
        return f"{int(round(a * 10000))}x{int(round(b * 10000))}x{int(round(c * 10000))}"
    out = ["tileGeometry", "{", "    VERSION = 2,", ""]
    for name, tiles in sets_geom:
        if not tiles:
            continue
        out += ["    tileset", "    {", f"        name = {name},", ""]
        for idx in sorted(tiles):
            out += [f"        tile", "        {", f"            xy = {idx % COLS}x{idx // COLS},", ""]
            for (x0, y0, z0, x1, y1, z1) in tiles[idx]:
                out += ["            box", "            {", "                translate = 0x0x0,",
                        "                rotate = 0x0x0,", f"                min = {v(x0, y0, z0)},",
                        f"                max = {v(x1, y1, z1)},", "            }", ""]
            out += ["            properties", "            {", "                Translucent = true,", "            }",
                    "        }", ""]
        out += ["    }", ""]
    out.append("}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


SPARSE = ("ist_signs_", "ist_lm_rail_")      # tilesets whose textures are packed only where the map uses them


def used_sprites(*lot_dirs):
    """Custom sprites placed in the compiled map: every *.lotheader.source lists the tiles of its cell."""
    import re
    pat = re.compile(r"\b(ist_[A-Za-z0-9_]+)\b")
    out = set()
    for d in lot_dirs:
        for f in Path(d).glob("*.lotheader.source"):
            out.update(pat.findall(f.read_text(encoding="utf-8", errors="ignore")))
    return out


def build_assets(reg: dict, out_dir: Path, used=None, extra=None, placed=None):
    """Render boards for every registry entry (or only `used` names) and write pack + tiledef.
    extra: [(tileset_name, [(frame image or None, props)])] - landmark tiles, appended after the signs.
    placed: sprite names the map uses - sign boards and track tiles outside it get no texture (the tile
    definitions stay complete), which keeps the atlas, held in video memory by the game, small."""
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = {}
    sets = sign_sets(len(reg)) if reg else []
    geom = [(name, {i: GEOM_SIGN["N" if (i % 6) < 3 else "W"] for i in range(len(t))}) for name, t in sets]
    for name, tiles in extra or []:
        sets.append((name, [t[1] for t in tiles]))
        geom.append((name, {i: t[2] for i, t in enumerate(tiles) if len(t) > 2 and t[2]}))
        for i, t in enumerate(tiles):
            if t[0] is not None:
                frames[f"{name}_{i}"] = t[0]
    for nm, (slot, text, bg, fg) in reg.items():
        if used is not None and nm not in used:
            continue
        for i, fr in enumerate(board_tiles(text, tuple(bg), tuple(fg))):
            frames[sprite(slot, "N" if i < 3 else "W", i % 3)] = fr
    if placed is not None:
        frames = {k: v for k, v in frames.items() if not k.startswith(SPARSE) or k in placed}
    npages = write_pack(out_dir / f"{PACK_NAME}.pack", frames)
    write_tiledef(out_dir / f"{TILEDEF_NAME}.tiles", sets)
    write_geometry(out_dir / "tileGeometry.txt", geom)
    return len(frames), npages


# ---------------------------------------------------------------- placement
def place(lab, lots_names, reg, doors, outside_ok):
    """Pick a visible 3-tile front for every lot with a registered name.
    lots_names {lid: name}; doors {bid: (x, y, d)}; outside_ok: bool grid of tiles a sign may hang in
    (sidewalk / road / plaza, no building). Returns {(x, y): [sprite...]} in region pixel coords."""
    import numpy as np
    H, W = lab.shape
    out = {}
    for lid, nm in lots_names.items():
        if nm not in reg:
            continue
        slot = reg[nm][0]
        ys, xs = np.nonzero(lab == lid)
        if not len(xs):
            continue
        runs = []
        # south front: building tile (x, y), sign tile (x, y+1) N edge; run along x
        ymax = ys.max()
        for yy in range(ys.min(), ymax + 1):
            row = [x for x in range(xs.min(), xs.max() + 1)
                   if lab[yy, x] == lid and yy + 1 < H and lab[yy + 1, x] == 0 and outside_ok[yy + 1, x]]
            runs += [("N", yy + 1, r) for r in _runs(row)]
        for xx in range(xs.min(), xs.max() + 1):
            col = [y for y in range(ys.min(), ys.max() + 1)
                   if lab[y, xx] == lid and xx + 1 < W and lab[y, xx + 1] == 0 and outside_ok[y, xx + 1]]
            runs += [("W", xx + 1, r) for r in _runs(col)]
        runs = [r for r in runs if len(r[2]) >= LEN]
        if not runs:
            continue
        d = doors.get(lid)

        def score(r):
            edge, fixed, cells = r
            s = len(cells)
            if d is not None:
                dx, dy, dd = d
                if edge == "N" and dd == "N" and dy == fixed and dx in cells:
                    s += 1000
                if edge == "W" and dd == "W" and dx == fixed and dy in cells:
                    s += 1000
            return s
        edge, fixed, cells = max(runs, key=score)
        mid = len(cells) // 2
        if d is not None and score((edge, fixed, cells)) >= 1000:
            mid = cells.index(d[0] if edge == "N" else d[1])
        i0 = min(max(0, mid - LEN // 2), len(cells) - LEN)
        seg = cells[i0:i0 + LEN]
        for k in range(LEN):
            if edge == "N":            # tile 0 = lowest x
                out.setdefault((seg[k], fixed), []).append(sprite(slot, "N", k))
            else:                      # tile 0 = highest y
                out.setdefault((fixed, seg[LEN - 1 - k]), []).append(sprite(slot, "W", k))
    return out


def _runs(v):
    runs, cur = [], []
    for a in v:
        if cur and a != cur[-1] + 1:
            runs.append(cur)
            cur = []
        cur.append(a)
    if cur:
        runs.append(cur)
    return runs
