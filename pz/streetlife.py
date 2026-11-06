"""
streetlife.py - the side streets of Kadikoy (Street View): no two buildings alike, every shop shouting.

Per generic building a type is drawn from a hash, so neighbours differ:
  eski     2-5 storeys: old house - wooden or plaster walls, cumba (bay windows) on the street fronts
  apartman 4-8 storeys: 1970s block - plaster, balconies, striped window awnings, AC units
  yeni     6-9 storeys: 2000s block - composite panel cladding, balconies, AC units
Shops: ground floor painted as a glass shop front or a rolled-down steel shutter (kepenk), a made-up
neighbourhood name when OSM has none, sometimes a storey-high banner on the first floor, and the game's own
shop fixtures (clothes racks, produce bins, sale signs) or a market stall out on the pavement.
Rooftops: water tanks and satellite dishes.
"""
from __future__ import annotations

import numpy as np

SHOP_ROOMS = {"grocery", "generalstore", "bakery", "cafe", "clothingstore", "electronicstore", "restaurantdining",
              "conveniencestore", "pharmacy", "butcher", "shoestore", "jewelrystore"}
EXTRA = ["emlak", "berber", "optik", "pastane", "doner", "kirtasiye"]
BANNER_FOR = {"jewelrystore": "KUYUMCU", "pharmacy": "ECZANE"}
CUMBA = ("krem", "kahve", "beyaz", "yesil")
TENTE = ("kirmizi", "yesil", "mavi", "bej")
# game fixtures out on the pavement in front of a shop (location_shop_generic_01)
GOODS = {"clothingstore": ["location_shop_generic_01_36", "location_shop_generic_01_37", "location_shop_generic_01_48",
                           "location_shop_generic_01_49", "location_shop_generic_01_52"],
         "shoestore": ["location_shop_generic_01_120", "location_shop_generic_01_121"],
         "grocery": ["location_shop_generic_01_88", "location_shop_generic_01_89", "location_shop_generic_01_92",
                     "location_shop_generic_01_93"],
         "generalstore": ["location_shop_generic_01_70", "location_shop_generic_01_71"],
         "electronicstore": ["location_shop_generic_01_70"]}


def _h(*k):
    import hashlib
    return int.from_bytes(hashlib.blake2b(repr(k).encode(), digest_size=4).digest(), "little")


def kind_of(bid, levels, salt):
    u = _h("tip", salt, bid) % 100
    if levels <= 5 and u < 30:
        return "eski"
    if levels >= 6 and u >= 75:
        return "yeni"
    return "apartman"


def dress(lab, plans, overlay, open_ok, reg, FA, salt, defs=None):
    """Types, facades, shop fronts, names, banners and the objects on the fronts. Returns (banners, counts)."""
    H, W = lab.shape
    n = {"eski": 0, "apartman": 0, "yeni": 0, "isim": 0, "afis": 0, "cumba": 0, "tente": 0, "balkon": 0,
         "klima": 0, "depo": 0, "esya": 0, "tezgah": 0}
    banners = {}
    pools = {}
    for nm in (reg or {}):
        if " " in nm and not nm.startswith(("~", "^")):
            pools.setdefault(nm.split(" ", 1)[1], []).append(nm)
    gen = [b for b, p in plans.items() if p.get("building") == "generic"]
    for b in gen:
        p = plans[b]
        k = kind_of(b, p["levels"], salt)
        p["tip"] = k
        n[k] += 1
        h = _h("fa", salt, b)
        if k == "eski":
            p["style"] = FA.special_style("ahsap" if h % 3 == 0 else "ahsap_gri") if h % 5 < 2 else p["style"]
        elif k == "yeni":
            p["style"] = FA.special_style("kaplama") if h % 3 else p["style"]
        shop = p["rooms"][0] in SHOP_ROOMS
        if shop:
            front = FA.special_style("kepenk" if h % 10 < 3 else "vitrin")
            p["style_z"] = [front] + [p["style"]] * (p["levels"] - 1)
            if not p.get("sign") or p["sign"].startswith("~"):
                room = p["rooms"][0]
                key = EXTRA[(h >> 8) % len(EXTRA)] if (h >> 4) % 4 == 0 else room
                pool = sorted(pools.get(_word(key), []))
                if pool and (h >> 12) % 10 < 7:
                    p["sign"] = pool[(h >> 16) % len(pool)]
                else:
                    p["sign"] = "~" + _generic(key)
                n["isim"] += 1
            if p["levels"] >= 3 and (h >> 20) % 4 == 0:
                bt = BANNER_FOR.get(p["rooms"][0]) or _banner_list()[(h >> 22) % len(_banner_list())]
                banners[b] = "^" + bt
                n["afis"] += 1
    # objects on the street fronts the camera sees: south front = N edge of the tile below, east = W edge
    ys, xs = np.nonzero(lab > 0)
    for y, x in zip(ys.tolist(), xs.tolist()):
        b = int(lab[y, x])
        p = plans.get(b)
        if p is None or p.get("building") != "generic":
            continue
        k = p.get("tip", "apartman")
        h = _h("ob", salt, b)
        for edge, (ox, oy), along in (("n", (x, y + 1), x), ("w", (x + 1, y), y)):
            if not (0 <= ox < W and 0 <= oy < H) or lab[oy, ox] != 0 or not open_ok[oy, ox]:
                continue
            for z in range(1, p["levels"]):
                r = _h("t", salt, b, z, along) % 100
                if along % 3 == 1:                       # window columns
                    if k == "eski" and along % 6 == 4 and z <= 2:
                        overlay[(z, ox, oy)].append(f"ist_lm_obj_cumba_{edge}_{CUMBA[h % 4]}_0")
                        n["cumba"] += 1
                    elif k != "eski" and along % 12 == 1 and p["levels"] >= 3:
                        overlay[(z, ox, oy)].append(f"ist_lm_obj_balkon_{edge}_0")
                        n["balkon"] += 1
                        if k == "apartman" and r < 20:
                            overlay[(z, ox, oy)].append(f"ist_lm_obj_tente_{edge}_{TENTE[(h >> 3) % 4]}_0")
                            n["tente"] += 1
                    elif k == "apartman" and along % 12 == 7 and r < 20:
                        overlay[(z, ox, oy)].append(f"ist_lm_obj_tente_{edge}_{TENTE[(h >> 3) % 4]}_0")
                        n["tente"] += 1
                elif along % 3 == 0 and k != "eski" and r < 6:
                    overlay[(z, ox, oy)].append(f"ist_lm_obj_klima_{edge}_0")
                    n["klima"] += 1
    # rooftops: a water tank / dish on most flat-roofed blocks
    seen = set()
    for y, x in zip(ys.tolist(), xs.tolist()):
        b = int(lab[y, x])
        p = plans.get(b)
        if b in seen or p is None or p.get("building") != "generic" or p["levels"] < 3:
            continue
        if not (1 <= y < H - 1 and 1 <= x < W - 1) or not (lab[y - 1:y + 2, x - 1:x + 2] == b).all():
            continue
        seen.add(b)
        if _h("dp", salt, b) % 10 < 6:
            overlay[(p["levels"], x, y)].append("ist_lm_obj_depo_0")
            n["depo"] += 1
    return banners, n


def goods(lab, plans, doors, overlay, walk_ok, salt):
    """The game's shop fixtures out on the pavement in front of shops; a market stall at some greengrocers."""
    H, W = lab.shape
    n = {"esya": 0, "tezgah": 0}
    for b, p in plans.items():
        if p.get("building") != "generic" or p["rooms"][0] not in GOODS:
            continue
        ys, xs = np.nonzero(lab == b)
        if not len(xs):
            continue
        d = doors.get(b)
        h = _h("gd", salt, b)
        # tiles in front of the south / east fronts, away from the door
        spots = []
        for y, x in zip(ys.tolist(), xs.tolist()):
            for ox, oy in ((x, y + 1), (x + 1, y)):
                if 0 <= ox < W and 0 <= oy < H and lab[oy, ox] == 0 and walk_ok[oy, ox] \
                        and not (d and abs(d[0] - ox) + abs(d[1] - oy) <= 1) and not overlay.get((0, ox, oy)):
                    spots.append((ox, oy))
        spots = sorted(set(spots))
        if not spots:
            continue
        room = p["rooms"][0]
        if room == "grocery" and h % 3 == 0 and len(spots) >= 2:
            (x0, y0), (x1, y1) = spots[0], spots[1]
            if y0 == y1 and x1 == x0 + 1:
                overlay[(0, x0, y0)].append("ist_lm_obj_tezgah_x_0")
                overlay[(0, x1, y1)].append("ist_lm_obj_tezgah_x_1")
                n["tezgah"] += 1
                continue
        for i, (ox, oy) in enumerate(spots[: 1 + h % 3]):
            items = GOODS[room]
            overlay[(0, ox, oy)].append(items[(h >> (3 + i)) % len(items)])
            n["esya"] += 1
    return n


def _word(key):
    import signs as SG
    return SG.POOL_WORDS.get(key, "")


def _generic(key):
    import signs as SG
    return SG.GENERIC[key][0]


def _banner_list():
    import signs as SG
    return SG.BANNERS
