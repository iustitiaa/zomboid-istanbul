"""
icons.py - our own little logos and shop pictograms for the boards, and the parody chain names.

Real chains appear under a one-letter twist of their name (BIM -> DIM, Yapi Kredi -> Yaqi Kredi; foreign brands
get a foreign-sounding twist: Starbucks -> Starbocks) with a logo drawn here from simple shapes - never the real
logo. Ordinary shops get a pictogram for their trade (ring, glasses, scissors, bread, ...).
"""
from __future__ import annotations

import math

from PIL import ImageDraw

# match (casefolded OSM name, exact or startswith) -> (board text, bg, fg, icon)
PARODY = [
    ("bim", "DİM", (210, 20, 40), (255, 255, 255), "sepet"),
    ("a101", "A110", (0, 90, 170), (255, 255, 255), "sepet"),
    ("şok", "ŞAK", (255, 210, 0), (25, 40, 120), "yildiz"),
    ("migros", "Mıgros", (255, 125, 0), (255, 255, 255), "sepet"),
    ("carrefoursa", "CarrefoirSA", (10, 70, 150), (255, 255, 255), "kavsak"),
    ("carrefour", "Carrefoir", (10, 70, 150), (255, 255, 255), "kavsak"),
    ("file", "Fıle", (230, 120, 20), (255, 255, 255), "sepet"),
    ("macrocenter", "Mecrocenter", (20, 20, 20), (220, 180, 90), "sepet"),
    ("starbucks", "Starbocks", (0, 100, 70), (255, 255, 255), "fincan"),
    ("kahve dünyası", "Kahve Dünyesi", (60, 30, 20), (240, 210, 150), "fincan"),
    ("burger king", "Burger Kong", (240, 230, 210), (190, 40, 25), "burger"),
    ("mcdonald's", "McDonelt's", (190, 20, 40), (255, 205, 40), "burger"),
    ("mcdonalds", "McDonelt's", (190, 20, 40), (255, 205, 40), "burger"),
    ("domino's", "Dominno's", (0, 90, 160), (255, 255, 255), "pizza"),
    ("dominos", "Dominno's", (0, 90, 160), (255, 255, 255), "pizza"),
    ("little caesars", "Little Ceasers", (240, 120, 20), (255, 255, 255), "pizza"),
    ("popeyes", "Popeyez", (230, 100, 20), (255, 255, 255), "tavuk"),
    ("kfc", "KFÇ", (190, 20, 40), (255, 255, 255), "tavuk"),
    ("simit sarayı", "Simit Sarayi", (200, 30, 40), (255, 230, 170), "simit"),
    ("mado", "Madu", (110, 20, 40), (255, 230, 200), "dondurma"),
    ("turkcell", "Turkşell", (255, 205, 0), (0, 40, 100), "dalga"),
    ("vodafone", "Vodafome", (225, 0, 0), (255, 255, 255), "dalga"),
    ("türk telekom", "Türk Telekon", (0, 60, 140), (255, 255, 255), "dalga"),
    ("garanti bbva", "Garandi", (0, 120, 80), (255, 255, 255), "banka"),
    ("garanti bankası", "Garandi Bankası", (0, 120, 80), (255, 255, 255), "banka"),
    ("türkiye iş bankası", "Türkiye İç Bankası", (0, 50, 140), (255, 255, 255), "banka"),
    ("iş bankası", "İç Bankası", (0, 50, 140), (255, 255, 255), "banka"),
    ("ziraat bankası", "Zıraat Bankası", (220, 0, 30), (255, 255, 255), "banka"),
    ("akbank", "Akbanq", (220, 0, 0), (255, 255, 255), "banka"),
    ("yapı kredi", "Yaqı Kredi", (0, 40, 110), (255, 255, 255), "banka"),
    ("halkbank", "Halqbank", (0, 80, 160), (255, 255, 255), "banka"),
    ("vakıfbank", "Vakıfbanq", (255, 200, 0), (20, 20, 20), "banka"),
    ("qnb", "QMB", (90, 20, 90), (255, 255, 255), "banka"),
    ("denizbank", "Denizbanq", (0, 70, 150), (255, 255, 255), "banka"),
    ("enpara", "Enpera", (120, 40, 160), (255, 255, 255), "banka"),
    ("gratis", "Gratiz", (230, 20, 120), (255, 255, 255), "damla"),
    ("watsons", "Watsuns", (0, 150, 160), (255, 255, 255), "damla"),
    ("rossmann", "Rossmenn", (200, 20, 40), (255, 255, 255), "damla"),
    ("lc waikiki", "LC Waikoko", (20, 60, 140), (255, 255, 255), "gomlek"),
    ("koton", "Kotan", (30, 30, 30), (255, 255, 255), "gomlek"),
    ("defacto", "DeFakto", (20, 20, 20), (255, 255, 255), "gomlek"),
    ("mavi", "Mavu", (10, 50, 110), (255, 255, 255), "gomlek"),
    ("flo", "Fla", (220, 30, 40), (255, 255, 255), "ayakkabi"),
    ("teknosa", "Teknoza", (0, 60, 130), (255, 210, 0), "telefon"),
    ("mediamarkt", "MediaMurkt", (220, 0, 0), (255, 255, 255), "telefon"),
    ("vatan bilgisayar", "Vatan Bilgisayer", (230, 30, 40), (255, 255, 255), "telefon"),
    ("shell", "Shelf", (255, 210, 0), (210, 20, 20), "damla"),
    ("opet", "Opat", (0, 70, 150), (255, 255, 255), "damla"),
    ("petrol ofisi", "Petrol Ofısı", (220, 20, 30), (255, 255, 255), "damla"),
    ("bp", "BQ", (0, 140, 70), (255, 230, 0), "damla"),
    ("istanbul halk ekmek", "İstanbul Halk Ekmeq", (255, 255, 255), (200, 20, 20), "ekmek"),
    ("ptt", "PTD", (255, 210, 0), (20, 40, 110), "zarf"),
]

# shop / amenity tag or our room / generic key -> pictogram
TRADE = {
    "pharmacy": "eczane", "chemist": "damla", "jewelry": "yuzuk", "jewelrystore": "yuzuk", "optician": "gozluk",
    "optik": "gozluk", "hairdresser": "makas", "barber": "makas", "berber": "makas", "bakery": "ekmek",
    "pastry": "pasta", "confectionery": "pasta", "pastane": "pasta", "cafe": "fincan", "coffee": "fincan",
    "restaurant": "sis", "restaurantdining": "sis", "fast_food": "sis", "doner": "sis", "supermarket": "sepet",
    "convenience": "sepet", "grocery": "sepet", "greengrocer": "elma", "kiosk": "gazete", "generalstore": "gazete",
    "conveniencestore": "sise", "alcohol": "sise", "clothes": "gomlek", "clothingstore": "gomlek",
    "shoes": "ayakkabi", "shoestore": "ayakkabi", "electronics": "telefon", "mobile_phone": "telefon",
    "electronicstore": "telefon", "butcher": "biçak", "estate_agent": "ev", "emlak": "ev", "stationery": "kalem",
    "kirtasiye": "kalem", "books": "kitap", "bank": "banka", "florist": "cicek", "bar": "kadeh", "pub": "kadeh",
    "ice_cream": "dondurma", "dentist": "dis", "clinic": "arti", "doctors": "arti",
}


def parody(name: str):
    k = " ".join(name.casefold().replace("i̇", "i").split())
    for m, txt, bg, fg, icon in PARODY:
        if k == m or k.startswith(m + " "):
            rest = " ".join(name.split()[len(m.split()):])           # keep "Express", "Market", "Gurme" ...
            return (f"{txt} {rest}" if rest else txt), bg, fg, icon
    return None


def trade_icon(*keys):
    for k in keys:
        if isinstance(k, str) and k in TRADE:
            return TRADE[k]
    return None


def draw(d: ImageDraw.ImageDraw, icon: str, box, fg, bg, ink=None):
    """Pictogram `icon` inside box (x0, y0, x1, y1) in colour fg on a disc of bg."""
    x0, y0, x1, y1 = box
    s = min(x1 - x0, y1 - y0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    r = s * 0.46
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg + (255,), outline=fg + (255,), width=max(1, int(s * 0.04)))
    f = fg + (255,)
    if ink is not None:
        f = ink + (255,)
    u = s / 10.0
    lw = max(1, int(u * 0.7))

    def P(px, py):
        return (cx + px * u, cy + py * u)
    if icon == "sepet":                                   # shopping basket
        d.polygon([P(-3.2, -0.5), P(3.2, -0.5), P(2.4, 2.6), P(-2.4, 2.6)], fill=f)
        d.arc([*P(-2.2, -3.2), *P(2.2, 1.0)], 180, 360, fill=f, width=lw)
    elif icon == "yildiz":
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            rr = 3.4 if i % 2 == 0 else 1.4
            pts.append(P(rr * math.cos(a), rr * math.sin(a)))
        d.polygon(pts, fill=f)
    elif icon == "kavsak":                                 # crossroads arrows
        d.polygon([P(-3.4, 0), P(-1.2, -2.2), P(-1.2, 2.2)], fill=f)
        d.polygon([P(3.4, 0), P(1.2, -2.2), P(1.2, 2.2)], fill=f)
        d.rectangle([*P(-0.5, -2.8), *P(0.5, 2.8)], fill=f)
    elif icon == "fincan":
        d.rectangle([*P(-2.4, -1.2), *P(1.6, 2.4)], fill=f)
        d.arc([*P(0.8, -0.6), *P(3.2, 1.8)], 270, 90, fill=f, width=lw)
        for xx in (-1.4, 0.0):
            d.line([P(xx, -3.4), P(xx + 0.5, -2.0)], fill=f, width=lw)
    elif icon == "burger":
        d.chord([*P(-3.2, -3.0), *P(3.2, 1.0)], 180, 360, fill=f)
        d.rectangle([*P(-3.2, -0.2), *P(3.2, 0.8)], fill=f)
        d.rounded_rectangle([*P(-3.2, 1.3), *P(3.2, 2.6)], radius=u, fill=f)
    elif icon == "pizza":
        d.pieslice([*P(-3.4, -3.4), *P(3.4, 3.4)], 30, 150, fill=f)
        d.ellipse([*P(-0.6, 1.2), *P(0.4, 2.2)], fill=bg + (255,))
    elif icon == "tavuk":
        d.ellipse([*P(-2.8, -2.6), *P(1.4, 1.6)], fill=f)
        d.line([P(0.6, 0.8), P(2.8, 3.0)], fill=f, width=lw * 2)
    elif icon == "simit":
        d.ellipse([*P(-3.2, -3.2), *P(3.2, 3.2)], outline=f, width=int(u * 1.6))
    elif icon == "dondurma":
        d.polygon([P(-1.6, 0), P(1.6, 0), P(0, 3.6)], fill=f)
        d.ellipse([*P(-1.8, -3.2), *P(1.8, 0.4)], fill=f)
    elif icon == "dalga":                                  # signal waves
        for rr in (1.2, 2.4, 3.6):
            d.arc([*P(-rr, -rr), *P(rr, rr)], 220, 320, fill=f, width=lw)
        d.ellipse([*P(-0.5, -0.5), *P(0.5, 0.5)], fill=f)
    elif icon == "banka":                                  # columns under a pediment
        d.polygon([P(-3.4, -1.4), P(0, -3.4), P(3.4, -1.4)], fill=f)
        for xx in (-2.6, -0.9, 0.8, 2.5):
            d.rectangle([*P(xx - 0.3, -1.0), *P(xx + 0.3, 2.0)], fill=f)
        d.rectangle([*P(-3.4, 2.2), *P(3.4, 2.9)], fill=f)
    elif icon == "damla":
        d.polygon([P(0, -3.6), P(-2.2, 0.6), P(2.2, 0.6)], fill=f)
        d.ellipse([*P(-2.3, -1.2), *P(2.3, 3.2)], fill=f)
    elif icon == "gomlek":
        d.polygon([P(-1.2, -3), P(1.2, -3), P(3.4, -1.6), P(2.4, 0), P(1.8, -0.6), P(1.8, 3), P(-1.8, 3),
                   P(-1.8, -0.6), P(-2.4, 0), P(-3.4, -1.6)], fill=f)
    elif icon == "ayakkabi":
        d.polygon([P(-3.2, -2), P(-1.2, -2), P(-0.6, 0), P(3.2, 0.8), P(3.2, 2.2), P(-3.2, 2.2)], fill=f)
    elif icon == "telefon":
        d.rounded_rectangle([*P(-1.8, -3.4), *P(1.8, 3.4)], radius=u * 0.8, fill=f)
        d.rectangle([*P(-1.3, -2.6), *P(1.3, 2.0)], fill=bg + (255,))
    elif icon == "ekmek":
        d.ellipse([*P(-3.4, -1.8), *P(3.4, 2.2)], fill=f)
        for xx in (-1.6, 0, 1.6):
            d.line([P(xx - 0.6, -0.6), P(xx + 0.6, 1.0)], fill=bg + (255,), width=lw)
    elif icon == "zarf":
        d.rectangle([*P(-3.2, -2.0), *P(3.2, 2.2)], outline=f, width=lw)
        d.line([P(-3.2, -2.0), P(0, 0.6), P(3.2, -2.0)], fill=f, width=lw)
    elif icon == "eczane":                                 # the red E of Turkish pharmacies
        for yy in (-3, -0.5, 2.0):
            d.rectangle([*P(-1.6, yy), *P(2.4, yy + 1.0)], fill=f)
        d.rectangle([*P(-2.4, -3), *P(-1.0, 3)], fill=f)
    elif icon == "yuzuk":
        d.ellipse([*P(-2.4, -1.2), *P(2.4, 3.4)], outline=f, width=int(u * 0.9))
        d.polygon([P(-1.2, -1.4), P(0, -3.4), P(1.2, -1.4), P(0, -0.6)], fill=f)
    elif icon == "gozluk":
        for xx in (-1.8, 1.8):
            d.ellipse([*P(xx - 1.4, -1.2), *P(xx + 1.4, 1.6)], outline=f, width=lw)
        d.line([P(-0.4, 0), P(0.4, 0)], fill=f, width=lw)
    elif icon == "makas":
        for yy in (-1.8, 1.8):
            d.ellipse([*P(-3.2, yy - 1.0), *P(-1.2, yy + 1.0)], outline=f, width=lw)
        d.line([P(-1.4, -1.2), P(3.2, 1.6)], fill=f, width=lw)
        d.line([P(-1.4, 1.2), P(3.2, -1.6)], fill=f, width=lw)
    elif icon == "pasta":
        d.rectangle([*P(-3.0, -0.4), *P(3.0, 2.8)], fill=f)
        d.rectangle([*P(-3.0, -0.4), *P(3.0, 0.3)], fill=bg + (255,))
        d.ellipse([*P(-0.6, -2.4), *P(0.6, -1.0)], fill=f)
        d.line([P(0, -1.0), P(0, -0.4)], fill=f, width=lw)
    elif icon == "sis":                                    # doner / kebab skewer
        d.line([P(0, -3.6), P(0, 3.6)], fill=f, width=lw)
        d.polygon([P(-1.4, -2.6), P(1.4, -2.6), P(2.0, 2.0), P(-2.0, 2.0)], fill=f)
    elif icon == "elma":
        d.ellipse([*P(-2.8, -1.8), *P(2.8, 3.2)], fill=f)
        d.line([P(0, -1.8), P(0.6, -3.2)], fill=f, width=lw)
    elif icon == "gazete":
        d.rectangle([*P(-2.8, -2.6), *P(2.8, 2.6)], outline=f, width=lw)
        for yy in (-1.4, 0, 1.4):
            d.line([P(-1.8, yy), P(1.8, yy)], fill=f, width=lw)
    elif icon == "sise":
        d.rectangle([*P(-1.0, -1.2), *P(1.0, 3.2)], fill=f)
        d.rectangle([*P(-0.4, -3.4), *P(0.4, -1.2)], fill=f)
    elif icon == "biçak":
        d.polygon([P(-3.2, 0.6), P(2.0, -2.4), P(2.4, -1.2), P(-1.6, 1.4)], fill=f)
        d.rectangle([*P(-3.4, 0.4), *P(-1.8, 2.6)], fill=f)
    elif icon == "ev":
        d.polygon([P(-3.2, -0.4), P(0, -3.2), P(3.2, -0.4)], fill=f)
        d.rectangle([*P(-2.2, -0.4), *P(2.2, 2.8)], fill=f)
        d.rectangle([*P(-0.6, 1.0), *P(0.6, 2.8)], fill=bg + (255,))
    elif icon == "kalem":
        d.polygon([P(-3.0, 3.0), P(-2.2, 1.0), P(1.8, -3.0), P(3.0, -1.8), P(-1.0, 2.2)], fill=f)
    elif icon == "kitap":
        d.rectangle([*P(-3.0, -2.2), *P(-0.2, 2.6)], fill=f)
        d.rectangle([*P(0.2, -2.2), *P(3.0, 2.6)], fill=f)
    elif icon == "cicek":
        for i in range(5):
            a = i * 2 * math.pi / 5
            d.ellipse([*P(1.6 * math.cos(a) - 1.1, 1.6 * math.sin(a) - 1.1 - 0.6),
                       *P(1.6 * math.cos(a) + 1.1, 1.6 * math.sin(a) + 1.1 - 0.6)], fill=f)
        d.ellipse([*P(-0.7, -1.3), *P(0.7, 0.1)], fill=bg + (255,))
    elif icon == "kadeh":
        d.polygon([P(-2.0, -3.0), P(2.0, -3.0), P(0, 0.4)], fill=f)
        d.line([P(0, 0.4), P(0, 2.6)], fill=f, width=lw)
        d.line([P(-1.4, 2.8), P(1.4, 2.8)], fill=f, width=lw)
    elif icon == "dis":
        d.polygon([P(-2.6, -2.8), P(2.6, -2.8), P(2.2, 0.6), P(1.2, 3.2), P(0, 0.8), P(-1.2, 3.2),
                   P(-2.2, 0.6)], fill=f)
    elif icon == "arti":
        d.rectangle([*P(-0.9, -3.0), *P(0.9, 3.0)], fill=f)
        d.rectangle([*P(-3.0, -0.9), *P(3.0, 0.9)], fill=f)
