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
SLOTS_PER_SET = 64             # 64 * 8 = 512 tiles per tileset (IsoWorld.LoadTileDefinitions)
PER_SLOT = 8                   # 0-2 board on N edge, 3-5 board on W edge, 6 blade on a south front, 7 east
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
def sprite(slot: int, edge: str, k: int = 0) -> str:
    """edge N / W: fascia board tile k (0..2); BS / BE: the blade sign sticking out of a south / east front."""
    off = {"N": 0, "W": 3, "BS": 6, "BE": 7}[edge]
    base = PER_SLOT * (slot % SLOTS_PER_SET) + off
    return f"{SET_PREFIX}{slot // SLOTS_PER_SET + 1:03d}_{base + k}"


STYLES = ("flat", "lightbox", "framed", "twoline")


def _style_of(name):
    return STYLES[_h("st" + name) % len(STYLES)]


def _look(nm, sh, am):
    """(text, bg, fg, style, icon) of a real shop: chains under their parody name and our own logo."""
    import icons as IC
    par = IC.parody(nm)
    if par:
        txt, bg, fg, icon = par
        return txt, bg, fg, "lightbox", icon
    bg, fg = colours(nm, sh, am)
    return display_text(nm, sh, am), bg, fg, _style_of(nm), IC.trade_icon(sh, am)


BANNER_ICON = {"KUYUMCU": "yuzuk", "ECZANE": "eczane", "OPTİK": "gozluk", "KUAFÖR": "makas", "DİŞ KLİNİĞİ": "dis",
               "EMLAK": "ev", "SAAT TAMİRİ": "yuzuk", "İŞİTME CİHAZLARI": "dalga", "TERZİ": "makas",
               "FOTOĞRAFÇI": "yildiz"}


def build_registry(details, within=None, extra_within=None):
    import icons as IC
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
        txt, bg, fg, st, ic = _look(nm, sh, am)
        reg[nm] = (slot, txt, bg, fg, st, "shop", ic)
    # generic Turkish shop-type boards for street fronts without an OSM name (appended: stable slots)
    for k, (key, (txt, bg, fg)) in enumerate(GENERIC.items()):
        reg[f"~{txt}"] = (len(first) + k, txt, bg, fg, "lightbox", "shop", IC.trade_icon(key))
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
            txt, bg, fg, st, ic = _look(nm, sh, am)
            reg[nm] = (base + k, txt, bg, fg, st, "shop", ic)
    # made-up neighbourhood shop names for fronts without an OSM name ("Yildiz Kuyumculuk", "Moda Optik" ...)
    base = len(reg)
    for room, word in POOL_WORDS.items():
        bg0, fg0 = GENERIC[room][1], GENERIC[room][2]
        for i, pre in enumerate(POOL_PREFIX):
            nm = f"{pre} {word}"
            if nm in reg:
                continue
            bg, fg = (bg0, fg0) if i % 3 == 0 else PALETTE[_h(nm) % len(PALETTE)]
            reg[nm] = (base, nm, bg, fg, _style_of(nm), "shop", IC.trade_icon(room))
            base += 1
    # storey-high banners on the first floor (Kadikoy: KUYUMCU, ISITME CIHAZLARI, DIS KLINIGI ...)
    for txt in BANNERS:
        reg[f"^{txt}"] = (base, txt, (245, 245, 240), (190, 20, 30), "framed", "banner", BANNER_ICON.get(txt))
        base += 1
    return reg


POOL_PREFIX = ["Yıldız", "Doğan", "Kardeşler", "Moda", "Lale", "Güneş", "Altın", "Deniz", "Saray", "Ece",
               "Can", "Umut"]
POOL_WORDS = {"pharmacy": "Eczanesi", "jewelrystore": "Kuyumculuk", "grocery": "Market", "conveniencestore": "Tekel",
              "bakery": "Fırını", "cafe": "Kafe", "restaurantdining": "Kebap", "clothingstore": "Giyim",
              "shoestore": "Ayakkabı", "electronicstore": "Elektronik", "butcher": "Et Market", "generalstore": "Büfe",
              "emlak": "Emlak", "berber": "Kuaför", "optik": "Optik", "pastane": "Pastanesi", "doner": "Döner",
              "kirtasiye": "Kırtasiye"}
BANNERS = ["KUYUMCU", "İŞİTME CİHAZLARI", "DİŞ KLİNİĞİ", "DİL KURSU", "AVUKATLIK", "ECZANE", "OPTİK",
           "TERZİ", "KUAFÖR", "SİGORTA", "EMLAK", "DERSHANE", "FOTOĞRAFÇI", "ÇANTA", "SAAT TAMİRİ"]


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


def _flat(text, bg, fg, w, h, ss=3, style="flat", icon=None, icon_top=False):
    """Upright board texture (supersampled), w x h px after downscale. Styles: flat board, lightbox (white
    rim, bright face), framed (dark metal frame), twoline (name over a smaller second line). icon: our own
    pictogram / parody logo (pz/icons.py) in a disc at the left end (or on top for tall blade boards)."""
    import icons as IC
    import brands as BR
    if not icon_top:
        b = BR.render(text, w, h, ss)                    # parody chains: their own font, layout and logo
        if b is not None:
            return b
    fonts = BR.TRADE_FONTS.get(icon) if icon else None
    fname = fonts[_h(text) % len(fonts)] if fonts else None

    def _ff(size):
        return BR.font(fname, size) if fname else _font(size)
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), bg + (255,))
    d = ImageDraw.Draw(im)
    edge = tuple(max(0, c - 45) for c in bg) + (255,)
    if style == "lightbox":
        d.rectangle([0, 0, W - 1, H - 1], outline=(250, 250, 248, 255), width=3 * ss)
        hi = tuple(min(255, c + 25) for c in bg) + (255,)
        d.rectangle([3 * ss, 3 * ss, W - 3 * ss, H // 3], fill=hi)
    elif style == "framed":
        d.rectangle([0, 0, W - 1, H - 1], outline=(45, 45, 48, 255), width=3 * ss)
    else:
        d.rectangle([0, 0, W - 1, H - 1], outline=edge, width=2 * ss)
    x0, y0t, x1, y1t = 0, 0, W, H                       # text area
    if icon:
        disc = tuple(min(255, int(c * 0.25 + 255 * 0.75)) for c in bg) if sum(bg) < 380 else \
            tuple(max(0, int(c * 0.85)) for c in bg)
        def lum(c):
            return 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
        ink = max((fg, bg), key=lambda c: abs(lum(c) - lum(disc)))          # the colour that stands out
        if icon_top:
            s_ = int(W * 0.78)
            IC.draw(d, icon, ((W - s_) / 2, 3 * ss, (W + s_) / 2, 3 * ss + s_), fg, disc, ink)
            y0t = 3 * ss + s_
        else:
            m = 3 * ss
            IC.draw(d, icon, (m, m, H - m, H - m), fg, disc, ink)
            x0 = H - m
    Wt, Ht = x1 - x0, y1t - y0t
    if style == "twoline" and " " in text and not icon_top:
        a, b = text.split(" ", 1)
        for (t, ya, yb, sz) in ((a, 0.06, 0.62, 0.50), (b, 0.60, 0.96, 0.30)):
            size = int(H * sz)
            while size > 6:
                f = _ff(size)
                bb = d.textbbox((0, 0), t, font=f)
                if bb[2] - bb[0] <= Wt - 10 * ss and bb[3] - bb[1] <= (yb - ya) * H:
                    break
                size -= ss
            bb = d.textbbox((0, 0), t, font=f)
            d.text((x0 + (Wt - (bb[2] - bb[0])) / 2 - bb[0], ya * H + ((yb - ya) * H - (bb[3] - bb[1])) / 2 - bb[1]),
                   t, font=f, fill=fg + (255,))
        return im.resize((w, h), Image.LANCZOS)
    pad = 5 * ss
    size = int(Ht * 0.62)
    while size > 8:
        f = _ff(size)
        bb = d.textbbox((0, 0), text, font=f)
        if bb[2] - bb[0] <= Wt - 2 * pad and bb[3] - bb[1] <= Ht - 2 * pad:
            break
        size -= ss
    bb = d.textbbox((0, 0), text, font=f)
    d.text((x0 + (Wt - (bb[2] - bb[0])) / 2 - bb[0], y0t + (Ht - (bb[3] - bb[1])) / 2 - bb[1]), text, font=f,
           fill=fg + (255,))
    return im.resize((w, h), Image.LANCZOS)


def _frame_xy(x, y, z):
    """Tile-local 3D point (x east, y up in storey units, z south) -> 128x256 frame pixel (Viewpoint's mapping)."""
    return 64 * (x - z + 1), 2 * (112 + 16 * (x + z) - 39.191833 * y)


def _quad(flat: Image.Image, tl, tr, bl):
    """Map an upright image onto a 3D rectangle (top-left, top-right, bottom-left corners) of a 128x256 frame."""
    w, h = flat.size
    (X0, Y0), (X1, Y1), (X2, Y2) = _frame_xy(*tl), _frame_xy(*tr), _frame_xy(*bl)
    # output (X, Y) = O + u * (P1 - O) / w + v * (P2 - O) / h  ->  invert for PIL (output -> input)
    ax, ay = (X1 - X0) / w, (Y1 - Y0) / w
    bx, by = (X2 - X0) / h, (Y2 - Y0) / h
    det = ax * by - ay * bx
    ia, ib, ic, id_ = by / det, -bx / det, -ay / det, ax / det
    coeffs = (ia, ib, -(ia * X0 + ib * Y0), ic, id_, -(ic * X0 + id_ * Y0))
    return flat.transform((128, 256), Image.AFFINE, coeffs, Image.BICUBIC)


BLADE_Y = (1.25, 2.05)           # blade sign height (storey units, a storey is 2.4495)


def blade_tiles(text, bg, fg, style, icon=None):
    """Small double-sided board sticking straight out of the front: (south-front frame, east-front frame)."""
    short = (text.split(" ")[-1] if " " in text else text).upper()
    flat = _flat(short, bg, fg, 64, 80, style="lightbox" if style in ("flat", "twoline") else style,
                 icon=icon, icon_top=bool(icon))
    lo, hi = BLADE_Y
    s_ = _quad(flat, (0.0, hi, -0.02), (0.0, hi, -0.50), (0.0, lo, -0.02))      # plane x = 0, out of a N wall
    e_ = _quad(flat, (-0.50, hi, 0.0), (-0.02, hi, 0.0), (-0.50, lo, 0.0))      # plane z = 0, out of a W wall
    return s_, e_


def board_tiles(text, bg, fg, LEN=LEN, BOARD_LO=BOARD_LO, BOARD_HI=BOARD_HI, style="flat", icon=None):
    """2*LEN 128x256 frames: [N-edge tiles 0..2] + [W-edge tiles 0..2] (tile 0 = lowest x / highest y)."""
    run = 64 * LEN                         # horizontal screen run of the board
    bh = BOARD_HI - BOARD_LO
    flat = _flat(text, bg, fg, run, bh, style=style, icon=icon)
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
    # no attachedN / attachedW: the game would merge the board into the wall object and Viewpoint would then
    # stretch it flat over the wall face (stepped boards); as its own object it uses GEOM_SIGN
    "N": [("CustomName", "Sign"), ("Facing", "S")],
    "W": [("CustomName", "Sign"), ("Facing", "E")],
}


def _kind(i):
    j = i % PER_SLOT
    return "N" if j < 3 else ("W" if j < 6 else ("BS" if j == 6 else "BE"))


def sign_sets(n_slots: int):
    out = []
    for t in range(max(1, -(-n_slots // SLOTS_PER_SET))):
        ntiles = PER_SLOT * min(SLOTS_PER_SET, n_slots - t * SLOTS_PER_SET) if n_slots else PER_SLOT
        out.append((f"{SET_PREFIX}{t + 1:03d}",
                    [TILE_PROPS["N" if _kind(i) in ("N", "BE") else "W"] for i in range(ntiles)]))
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
GEOM_BLADE = {"BS": [(-0.03, BLADE_Y[0], -0.5, 0.03, BLADE_Y[1], -0.06)],
              "BE": [(-0.5, BLADE_Y[0], -0.03, -0.06, BLADE_Y[1], 0.03)]}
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
            for g in tiles[idx]:
                if g[0] == "cyl":                       # ("cyl", cx, cy, cz, radius, height): upright cylinder
                    _, cx, cy, cz, r, hh = g
                    out += ["            cylinder", "            {", f"                translate = {v(cx, cy, cz)},",
                            "                rotate = 2700000x0x0,", f"                radius1 = {int(round(r * 10000))},",
                            f"                radius2 = {int(round(r * 10000))},",
                            f"                height = {int(round(hh * 10000))},", "            }", ""]
                    continue
                (x0, y0, z0, x1, y1, z1) = g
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
    geom = [(name, {i: (GEOM_SIGN[_kind(i)] if _kind(i) in ("N", "W") else GEOM_BLADE[_kind(i)])
                    for i in range(len(t))}) for name, t in sets]
    for name, tiles in extra or []:
        sets.append((name, [t[1] for t in tiles]))
        geom.append((name, {i: t[2] for i, t in enumerate(tiles) if len(t) > 2 and t[2]}))
        for i, t in enumerate(tiles):
            if t[0] is not None:
                frames[f"{name}_{i}"] = t[0]
    for nm, (slot, text, bg, fg, style, kind, icon) in reg.items():
        if used is not None and nm not in used:
            continue
        names = [sprite(slot, e, k) for e in ("N", "W") for k in range(3)] + [sprite(slot, "BS"), sprite(slot, "BE")]
        if placed is not None and not any(n in placed for n in names):
            continue                                       # never placed: skip the drawing work too
        lo, hi = (12, 178) if kind == "banner" else (BOARD_LO, BOARD_HI)
        for i, fr in enumerate(board_tiles(text, tuple(bg), tuple(fg), BOARD_LO=lo, BOARD_HI=hi, style=style,
                                           icon=icon)):
            frames[sprite(slot, "N" if i < 3 else "W", i % 3)] = fr
        if kind == "shop":
            bs, be = blade_tiles(text, tuple(bg), tuple(fg), style, icon)
            frames[sprite(slot, "BS")] = bs
            frames[sprite(slot, "BE")] = be
    if placed is not None:
        frames = {k: v for k, v in frames.items() if not k.startswith(SPARSE) or k in placed}
    npages = write_pack(out_dir / f"{PACK_NAME}.pack", frames)
    write_tiledef(out_dir / f"{TILEDEF_NAME}.tiles", sets)
    write_geometry(out_dir / "tileGeometry.txt", geom)
    return len(frames), npages


# ---------------------------------------------------------------- placement
def place(lab, lots_names, reg, doors, outside_ok, overlay=None, banners=None, max_boards=2):
    """Boards on the visible fronts of every lot with a registered name (Kadikoy: every shop shouts).
    lots_names {lid: name}; doors {bid: (x, y, d)}; outside_ok: bool grid of tiles a sign may hang in.
    Up to `max_boards` fascia boards per lot (the door front first, then the longest other fronts), a blade
    sign sticking out next to the first board, and - for lots in `banners` {lid: banner name} - a storey-high
    banner on the first floor above it (into `overlay` at z=1). Returns {(x, y): [sprite...]} at z=0."""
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
        for yy in range(ys.min(), ys.max() + 1):           # south fronts: sign tile (x, y+1), N edge
            row = [x for x in range(xs.min(), xs.max() + 1)
                   if lab[yy, x] == lid and yy + 1 < H and lab[yy + 1, x] == 0 and outside_ok[yy + 1, x]]
            runs += [("N", yy + 1, r) for r in _runs(row)]
        for xx in range(xs.min(), xs.max() + 1):           # east fronts: sign tile (x+1, y), W edge
            col = [y for y in range(ys.min(), ys.max() + 1)
                   if lab[y, xx] == lid and xx + 1 < W and lab[y, xx + 1] == 0 and outside_ok[y, xx + 1]]
            runs += [("W", xx + 1, r) for r in _runs(col)]
        runs = [r for r in runs if len(r[2]) >= LEN]
        if not runs:
            continue
        d = doors.get(lid)

        def has_door(r):
            edge, fixed, cells = r
            return d is not None and d[2] == edge and (d[1] if edge == "N" else d[0]) == fixed and \
                (d[0] if edge == "N" else d[1]) in cells
        runs.sort(key=lambda r: (not has_door(r), -len(r[2])))
        for bi, (edge, fixed, cells) in enumerate(runs[:max_boards]):
            mid = cells.index(d[0] if edge == "N" else d[1]) if has_door((edge, fixed, cells)) else len(cells) // 2
            i0 = min(max(0, mid - LEN // 2), len(cells) - LEN)
            seg = cells[i0:i0 + LEN]
            for k in range(LEN):
                if edge == "N":        # tile 0 = lowest x
                    out.setdefault((seg[k], fixed), []).append(sprite(slot, "N", k))
                else:                  # tile 0 = highest y
                    out.setdefault((fixed, seg[LEN - 1 - k]), []).append(sprite(slot, "W", k))
            if bi == 0:
                # blade sign one tile beyond the board (or at its far end), sticking out into the street
                rest = [c for c in cells if c not in seg]
                bc = rest[0] if rest else seg[-1]
                key = (bc, fixed) if edge == "N" else (fixed, bc)
                out.setdefault(key, []).append(sprite(slot, "BS" if edge == "N" else "BE"))
                if banners and lid in banners and overlay is not None and banners[lid] in reg:
                    bslot = reg[banners[lid]][0]
                    for k in range(LEN):
                        if edge == "N":
                            overlay[(1, seg[k], fixed)].append(sprite(bslot, "N", k))
                        else:
                            overlay[(1, fixed, seg[LEN - 1 - k])].append(sprite(bslot, "W", k))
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
