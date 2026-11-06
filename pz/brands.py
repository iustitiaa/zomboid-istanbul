"""
brands.py - a look of its own for every parody chain: font, case, slant, colours, layout and logo - each one a
wink at the real shop front without copying any of it - plus trade-dependent lettering for ordinary shops.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FD = Path(r"C:\Windows\Fonts")


def font(name, size):
    try:
        return ImageFont.truetype(str(FD / name), size)
    except OSError:
        return ImageFont.truetype(str(FD / "arialbd.ttf"), size)


# trade -> fonts that suit it (ordinary shops pick one by hash)
TRADE_FONTS = {
    "yuzuk": ["georgiab.ttf", "palab.ttf", "constanb.ttf"], "pasta": ["segoescb.ttf", "Gabriola.ttf", "georgiaz.ttf"],
    "fincan": ["segoeprb.ttf", "Inkfree.ttf", "georgiab.ttf"], "sis": ["impact.ttf", "ariblk.ttf"],
    "sepet": ["ariblk.ttf", "verdanab.ttf"], "eczane": ["verdanab.ttf", "tahomabd.ttf"],
    "gozluk": ["trebucbd.ttf", "corbelb.ttf"], "makas": ["segoescb.ttf", "candarab.ttf"], "ev": ["cambriab.ttf"],
    "telefon": ["bahnschrift.ttf", "verdanab.ttf"], "gomlek": ["corbelb.ttf", "candarab.ttf", "georgiab.ttf"],
    "ayakkabi": ["trebucbd.ttf"], "kalem": ["comicbd.ttf"], "ekmek": ["georgiab.ttf", "palab.ttf"],
    "biçak": ["impact.ttf"], "gazete": ["verdanab.ttf"], "sise": ["georgiaz.ttf", "ariblk.ttf"],
    "elma": ["comicbd.ttf", "trebucbd.ttf"], "cicek": ["segoescb.ttf"], "kadeh": ["georgiaz.ttf"],
}


def text_in(d, txt, box, fnt_name, fill, max_frac=0.7, shear=0.0, spacing=0, outline=None):
    """Fit and draw txt centred in box with the given font; optional letter spacing and outline."""
    x0, y0, x1, y1 = box
    W, H = x1 - x0, y1 - y0
    size = int(H * max_frac)
    while size > 6:
        f = font(fnt_name, size)
        tw = sum(d.textlength(c, font=f) for c in txt) + spacing * (len(txt) - 1)
        bb = d.textbbox((0, 0), txt, font=f)
        if tw <= W * 0.94 and bb[3] - bb[1] <= H * 0.92:
            break
        size -= 2
    f = font(fnt_name, size)
    bb = d.textbbox((0, 0), txt, font=f)
    tw = sum(d.textlength(c, font=f) for c in txt) + spacing * (len(txt) - 1)
    x = x0 + (W - tw) / 2
    y = y0 + (H - (bb[3] - bb[1])) / 2 - bb[1]
    for c in txt:
        if outline:
            d.text((x, y), c, font=f, fill=fill, stroke_width=max(1, size // 14), stroke_fill=outline)
        else:
            d.text((x, y), c, font=f, fill=fill)
        x += d.textlength(c, font=f) + spacing


def _slant(im, k):
    if not k:
        return im
    w, h = im.size
    return im.transform((w, h), Image.AFFINE, (1, k, -k * h / 2, 0, 1, 0), Image.BICUBIC)


# ---------------------------------------------------------------- brand looks
def _emblem(d, kind, box, c1, c2):
    x0, y0, x1, y1 = box
    s = min(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    u = s / 10

    def P(px, py):
        return (cx + px * u, cy + py * u)
    if kind == "m_daire":                      # round badge with a two-peak M
        d.ellipse([*P(-4.6, -4.6), *P(4.6, 4.6)], fill=c1)
        d.polygon([P(-3, 2.4), P(-3, -2.2), P(0, 0.6), P(3, -2.2), P(3, 2.4), P(1.8, 2.4), P(1.8, 0),
                   P(0, 2.0), P(-1.8, 0), P(-1.8, 2.4)], fill=c2)
    elif kind == "oklar":                       # two arrow heads facing each other
        d.polygon([P(-4.4, 0), P(-0.6, -3.6), P(-0.6, 3.6)], fill=c1)
        d.polygon([P(4.4, 0), P(0.6, -3.6), P(0.6, 3.6)], fill=c2)
    elif kind == "rozet_yildiz":                # round badge, star and cup
        d.ellipse([*P(-4.8, -4.8), *P(4.8, 4.8)], fill=c2)
        d.ellipse([*P(-4.2, -4.2), *P(4.2, 4.2)], fill=c1)
        pts = [P((3.0 if i % 2 == 0 else 1.2) * math.cos(-math.pi / 2 + i * math.pi / 5),
                 (3.0 if i % 2 == 0 else 1.2) * math.sin(-math.pi / 2 + i * math.pi / 5) - 0.6) for i in range(10)]
        d.polygon(pts, fill=c2)
        d.rectangle([*P(-1.4, 2.2), *P(1.4, 3.4)], fill=c2)
    elif kind == "dunya":
        d.ellipse([*P(-4.4, -4.4), *P(4.4, 4.4)], outline=c1, width=max(1, int(u * 0.8)))
        d.ellipse([*P(-2.0, -4.4), *P(2.0, 4.4)], outline=c1, width=max(1, int(u * 0.6)))
        d.line([P(-4.4, 0), P(4.4, 0)], fill=c1, width=max(1, int(u * 0.6)))
    elif kind == "ekmekarasi":                  # bun halves (text sits between them)
        d.chord([*P(-5, -5), *P(5, 1)], 180, 360, fill=c1)
        d.chord([*P(-5, -1), *P(5, 5)], 0, 180, fill=c1)
    elif kind == "ters_kemer":                  # the arches, upside down
        lw = max(2, int(u * 1.3))
        d.arc([*P(-4.4, -4.0), *P(0.2, 4.6)], 0, 180, fill=c1, width=lw)
        d.arc([*P(-0.2, -4.0), *P(4.4, 4.6)], 0, 180, fill=c1, width=lw)
    elif kind == "domino":
        tile = Image.new("RGBA", (int(s * 0.6), int(s * 0.95)), (0, 0, 0, 0))
        td = ImageDraw.Draw(tile)
        tw, th = tile.size
        td.rectangle([0, 0, tw - 1, th // 2], fill=c1)
        td.rectangle([0, th // 2, tw - 1, th - 1], fill=c2)
        r = tw * 0.12
        for (px, py) in ((0.5, 0.25), (0.3, 0.7), (0.7, 0.8)):
            td.ellipse([px * tw - r, py * th - r, px * tw + r, py * th + r], fill=(255, 255, 255, 255))
        tile = tile.rotate(25, expand=True, resample=Image.BICUBIC)
        d._image.alpha_composite(tile, (int(cx - tile.width / 2), int(cy - tile.height / 2)))
    elif kind == "tac_simit":
        d.ellipse([*P(-3.6, -1.6), *P(3.6, 4.4)], outline=c1, width=max(2, int(u * 1.5)))
        d.polygon([P(-3, -1.8), P(-3, -4.4), P(-1.5, -2.8), P(0, -4.8), P(1.5, -2.8), P(3, -4.4), P(3, -1.8)], fill=c1)
    elif kind == "yaprak":
        d.ellipse([*P(-4.4, -2.0), *P(0.6, 2.0)], fill=c1)
        d.ellipse([*P(-0.6, -3.4), *P(4.4, 0.6)], fill=c1)
    elif kind == "tirnak":                      # white disc, red quotation mark
        d.ellipse([*P(-4.6, -4.6), *P(4.6, 4.6)], fill=c2)
        d.ellipse([*P(-1.6, -2.8), *P(1.6, 0.4)], fill=c1)
        d.polygon([P(-1.6, -1.2), P(1.4, -0.2), P(-2.4, 3.4)], fill=c1)
    elif kind == "yonca":
        for dx, dy in ((-1.6, -1.6), (1.6, -1.6), (-1.6, 1.6), (1.6, 1.6)):
            d.ellipse([*P(dx - 1.9, dy - 1.9), *P(dx + 1.9, dy + 1.9)], fill=c1)
    elif kind == "dalga_a":
        d.polygon([P(-4, 4), P(0, -4.4), P(4, 4), P(2.4, 4), P(0, -0.8), P(-2.4, 4)], fill=c1)
        d.arc([*P(-4.4, 0.6), *P(4.4, 6.0)], 200, 340, fill=c2, width=max(2, int(u)))
    elif kind == "kareler":                     # four little coloured squares
        for i, col in enumerate(((230, 40, 50), (0, 160, 220), (250, 190, 0), (110, 180, 60))):
            x = -4.2 + i * 2.2
            d.rectangle([*P(x, -1.0), *P(x + 1.8, 0.8)], fill=col + (255,))
    elif kind == "basak":
        d.line([P(0, 4.4), P(0, -4.0)], fill=c1, width=max(1, int(u * 0.6)))
        for i in range(5):
            y = -3.4 + i * 1.5
            d.ellipse([*P(-1.9, y - 0.6), *P(-0.2, y + 0.6)], fill=c1)
            d.ellipse([*P(0.2, y - 0.6), *P(1.9, y + 0.6)], fill=c1)
    elif kind == "raf":                         # a SHELF where the seashell would be
        d.rectangle([*P(-4, -4), *P(4, 4)], outline=c1, width=max(2, int(u * 0.8)))
        for y in (-1.4, 1.4):
            d.rectangle([*P(-4, y - 0.3), *P(4, y + 0.3)], fill=c1)
        for x in (-2.6, -1.4, 0.2, 2.0):
            d.rectangle([*P(x, -3.6), *P(x + 0.7, -1.8)], fill=c1)
    elif kind == "aycicegi":
        for i in range(12):
            a = i * math.pi / 6
            d.ellipse([*P(3.0 * math.cos(a) - 1.2, 3.0 * math.sin(a) - 1.2),
                       *P(3.0 * math.cos(a) + 1.2, 3.0 * math.sin(a) + 1.2)], fill=c1)
        d.ellipse([*P(-2.0, -2.0), *P(2.0, 2.0)], fill=c2)
    elif kind == "boru":                        # post horn
        d.arc([*P(-3.6, -3.0), *P(2.6, 3.2)], 30, 330, fill=c1, width=max(2, int(u * 1.1)))
        d.polygon([P(1.6, -1.6), P(4.6, -3.0), P(4.6, 3.0), P(1.6, 1.6)], fill=c1)
    elif kind == "seritler":                    # three slanted speed stripes
        for i in range(3):
            x = -3.6 + i * 2.4
            d.polygon([P(x, 4), P(x + 1.2, 4), P(x + 3.0, -4), P(x + 1.8, -4)], fill=c1)
    elif kind == "dondurma":
        d.polygon([P(-2, 0), P(2, 0), P(0, 4.6)], fill=c1)
        d.ellipse([*P(-2.4, -4.0), *P(2.4, 0.6)], fill=c2)
    elif kind == "damla":
        d.polygon([P(0, -4.4), P(-2.8, 0.8), P(2.8, 0.8)], fill=c1)
        d.ellipse([*P(-2.9, -1.2), *P(2.9, 4.4)], fill=c1)


# key: (bg, layout, emblem, (c1, c2), font, case, colour, shear, extra)
#   layout: left = emblem + word, word = word only, under = word with accent bar, bun = word between bun halves
B = {
    "DİM": ((205, 20, 35), "word", None, None, "ariblk.ttf", "upper", (255, 255, 255), 0.0, "inset"),
    "A110": ((0, 82, 165), "under", None, ((220, 30, 40), None), "ariblk.ttf", "upper", (255, 255, 255), -0.15, None),
    "ŞAK": ((255, 205, 0), "word", None, None, "impact.ttf", "upper", (25, 45, 140), -0.25, "outline_white"),
    "Mıgros": ((255, 120, 0), "left", "m_daire", ((255, 255, 255), (255, 120, 0)), "trebucbd.ttf", "lower",
               (255, 255, 255), 0.0, None),
    "CarrefoirSA": ((245, 245, 245), "left", "oklar", ((20, 70, 160), (220, 30, 40)), "trebucbd.ttf", "lower",
                    (20, 70, 160), 0.0, None),
    "Carrefoir": ((245, 245, 245), "left", "oklar", ((20, 70, 160), (220, 30, 40)), "trebucbd.ttf", "lower",
                  (20, 70, 160), 0.0, None),
    "Fıle": ((240, 120, 30), "word", None, None, "candarab.ttf", "lower", (255, 255, 255), 0.0, None),
    "Mecrocenter": ((20, 20, 20), "word", None, None, "georgiab.ttf", "lower", (215, 175, 90), 0.0, "spaced"),
    "Starbocks": ((0, 98, 68), "left", "rozet_yildiz", ((0, 98, 68), (250, 250, 245)), "georgiab.ttf", "upper",
                  (250, 250, 245), 0.0, "spaced"),
    "Kahve Dünyesi": ((70, 38, 22), "left", "dunya", ((240, 215, 160), None), "segoescb.ttf", "title",
                      (240, 215, 160), 0.0, None),
    "Burger Kong": ((20, 70, 150), "bun", "ekmekarasi", ((245, 160, 40), None), "ariblk.ttf", "upper",
                    (200, 30, 25), 0.0, None),
    "McDonelt's": ((190, 20, 35), "left", "ters_kemer", ((255, 200, 30), None), "ariblk.ttf", "title",
                   (255, 255, 255), 0.0, None),
    "Dominno's": ((250, 250, 250), "left", "domino", ((0, 90, 165), (220, 30, 45)), "ariblk.ttf", "title",
                  (0, 90, 165), 0.0, None),
    "Little Ceasers": ((240, 120, 20), "word", None, None, "georgiaz.ttf", "title", (255, 255, 255), 0.0, None),
    "Popeyez": ((235, 100, 20), "word", None, None, "segoescb.ttf", "title", (255, 255, 255), -0.1, None),
    "KFÇ": ((190, 20, 40), "word", None, None, "ariblk.ttf", "upper", (255, 255, 255), 0.0, "stripes"),
    "Simit Sarayi": ((195, 25, 35), "left", "tac_simit", ((250, 215, 120), None), "georgiaz.ttf", "title",
                     (250, 230, 180), 0.0, None),
    "Madu": ((110, 20, 40), "left", "dondurma", ((230, 190, 120), (250, 240, 230)), "palabi.ttf", "title",
             (250, 235, 210), 0.0, None),
    "Turkşell": ((255, 205, 0), "left", "yaprak", ((0, 40, 110), None), "trebucbd.ttf", "title",
                 (0, 40, 110), 0.0, None),
    "Vodafome": ((225, 0, 0), "left", "tirnak", ((225, 0, 0), (255, 255, 255)), "trebuc.ttf", "lower",
                 (255, 255, 255), 0.0, None),
    "Türk Telekon": ((0, 45, 120), "under", None, ((0, 190, 210), None), "corbelb.ttf", "title", (255, 255, 255),
                     0.0, None),
    "Garandi": ((0, 115, 75), "left", "yonca", ((255, 255, 255), None), "verdanab.ttf", "upper", (255, 255, 255),
                0.0, None),
    "Garandi Bankası": ((0, 115, 75), "left", "yonca", ((255, 255, 255), None), "verdanab.ttf", "upper",
                        (255, 255, 255), 0.0, None),
    "Akbanq": ((220, 0, 0), "left", "dalga_a", ((255, 255, 255), (255, 255, 255)), "tahomabd.ttf", "title",
               (255, 255, 255), 0.0, None),
    "Yaqı Kredi": ((0, 35, 100), "left", "kareler", None, "corbelb.ttf", "upper", (255, 255, 255), 0.0, None),
    "Zıraat Bankası": ((215, 0, 30), "left", "basak", ((255, 255, 255), None), "georgiab.ttf", "upper",
                       (255, 255, 255), 0.0, None),
    "Türkiye İç Bankası": ((0, 45, 130), "under", None, ((0, 160, 225), None), "constanb.ttf", "upper",
                           (255, 255, 255), 0.0, None),
    "İç Bankası": ((0, 45, 130), "under", None, ((0, 160, 225), None), "constanb.ttf", "upper", (255, 255, 255), 0.0,
                   None),
    "Halqbank": ((0, 80, 160), "word", None, None, "bahnschrift.ttf", "lower", (255, 255, 255), 0.0, None),
    "Vakıfbanq": ((255, 200, 0), "word", None, None, "georgiab.ttf", "upper", (20, 20, 20), 0.0, "spaced"),
    "QMB": ((85, 20, 85), "word", None, None, "ariblk.ttf", "upper", (255, 255, 255), 0.0, None),
    "Denizbanq": ((0, 70, 150), "under", None, ((120, 200, 240), None), "trebucbd.ttf", "title", (255, 255, 255),
                  0.0, None),
    "Enpera": ((115, 40, 155), "word", None, None, "segoeuib.ttf", "lower", (255, 255, 255), 0.0, None),
    "Gratiz": ((230, 20, 120), "word", None, None, "segoescb.ttf", "lower", (255, 255, 255), 0.0, None),
    "Watsuns": ((0, 150, 160), "word", None, None, "trebucbd.ttf", "lower", (255, 255, 255), 0.0, None),
    "Rossmenn": ((200, 20, 40), "word", None, None, "ariblk.ttf", "upper", (255, 255, 255), 0.0, None),
    "LC Waikoko": ((20, 55, 135), "under", None, ((220, 30, 40), None), "ariblk.ttf", "upper", (255, 255, 255), 0.0,
                   None),
    "Kotan": ((15, 15, 15), "word", None, None, "bahnschrift.ttf", "upper", (255, 255, 255), 0.0, "spaced"),
    "DeFakto": ((245, 245, 245), "word", None, None, "ariblk.ttf", "upper", (15, 15, 15), 0.0, None),
    "Mavu": ((10, 45, 105), "word", None, None, "georgiaz.ttf", "lower", (255, 255, 255), 0.0, None),
    "Fla": ((215, 30, 40), "word", None, None, "ariblk.ttf", "upper", (255, 255, 255), -0.25, None),
    "Teknoza": ((0, 55, 125), "left", "seritler", ((255, 205, 0), None), "ariblk.ttf", "title", (255, 205, 0),
                -0.15, None),
    "MediaMurkt": ((220, 0, 0), "word", None, None, "trebucbd.ttf", "title", (255, 255, 255), 0.0, "outline_black"),
    "Vatan Bilgisayer": ((225, 30, 40), "word", None, None, "ariblk.ttf", "upper", (255, 255, 255), 0.0, None),
    "Shelf": ((255, 210, 0), "left", "raf", ((210, 20, 20), None), "ariblk.ttf", "title", (210, 20, 20), 0.0, None),
    "Opat": ((0, 65, 145), "under", None, ((255, 120, 0), None), "impact.ttf", "upper", (255, 255, 255), 0.0, None),
    "Petrol Ofısı": ((215, 20, 30), "left", "damla", ((255, 255, 255), None), "verdanab.ttf", "title",
                     (255, 255, 255), 0.0, None),
    "BQ": ((0, 130, 65), "left", "aycicegi", ((255, 220, 0), (255, 255, 255)), "ariblk.ttf", "upper",
           (255, 220, 0), 0.0, None),
    "İstanbul Halk Ekmeq": ((255, 255, 255), "word", None, None, "georgiab.ttf", "title", (200, 20, 20), 0.0, None),
    "PTD": ((255, 205, 0), "left", "boru", ((20, 40, 110), None), "ariblk.ttf", "upper", (20, 40, 110), 0.0, None),
}


def look(text):
    """Brand look for a parody board text (also with a kept suffix like 'CarrefoirSA Express')."""
    for k in sorted(B, key=len, reverse=True):
        if text == k or text.startswith(k + " "):
            return k
    return None


def render(text, w, h, ss=3):
    """Board image for a parody chain (or None if the text is not one)."""
    key = look(text)
    if key is None:
        return None
    bg, layout, emb, cols, fnt, case, col, shear, extra = B[key]
    W, H = w * ss, h * ss
    im = Image.new("RGBA", (W, H), bg + (255,))
    d = ImageDraw.Draw(im)
    txt = {"upper": text.upper(), "lower": text.lower(), "title": text}.get(case, text)
    if extra == "inset":
        m = int(H * 0.12)
        d.rectangle([m, m, W - m, H - m], outline=(255, 255, 255, 255), width=max(2, int(H * 0.05)))
    if extra == "stripes":
        for i in range(0, W, int(H * 0.5)):
            d.rectangle([i, 0, i + int(H * 0.22), int(H * 0.16)], fill=(255, 255, 255, 255))
    area = (int(H * 0.15), 0, W - int(H * 0.15), H)
    if extra == "inset":
        area = (int(H * 0.35), int(H * 0.2), W - int(H * 0.35), H - int(H * 0.2))
    if layout == "left" and emb:
        c1, c2 = cols if cols else ((255, 255, 255), (255, 255, 255))
        c1 = (c1 or (255, 255, 255)) + (255,)
        c2 = (c2 or bg) + (255,)
        _emblem(d, emb, (int(H * 0.08), int(H * 0.08), int(H * 0.92), int(H * 0.92)), c1, c2)
        area = (int(H * 1.0), 0, W - int(H * 0.15), H)
    elif layout == "under":
        acc = cols[0] + (255,)
        d.rectangle([0, int(H * 0.80), W, H], fill=acc)
        area = (int(H * 0.15), 0, W - int(H * 0.15), int(H * 0.82))
    elif layout == "bun":
        c1 = cols[0] + (255,)
        bw = min(W * 0.42, H * 3.2)                         # wide bun, the name squeezed in its middle
        d.chord([int(W / 2 - bw / 2), 0, int(W / 2 + bw / 2), int(H * 0.62)], 180, 360, fill=c1)
        d.chord([int(W / 2 - bw / 2), int(H * 0.38), int(W / 2 + bw / 2), H], 0, 180, fill=c1)
        area = (int(W / 2 - bw / 2), int(H * 0.30), int(W / 2 + bw / 2), int(H * 0.70))
    sp = int(H * 0.06) if extra == "spaced" else 0
    ol = {"outline_white": (255, 255, 255, 255), "outline_black": (0, 0, 0, 255)}.get(extra)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    text_in(ImageDraw.Draw(layer), txt, area, fnt, col + (255,), max_frac=0.66, spacing=sp, outline=ol)
    im.alpha_composite(_slant(layer, shear))
    d.rectangle([0, 0, W - 1, H - 1], outline=tuple(max(0, c - 50) for c in bg) + (255,), width=max(1, ss))
    return im.resize((w, h), Image.LANCZOS)
