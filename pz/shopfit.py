"""
shopfit.py - shop interiors that match the board outside, so the game spawns the right loot.

The game fills containers by room type (grocery, pharmacy, jewelrystore ...) - an empty shop has nothing to
loot. Every generic shop ground floor gets the game's own single-tile fixtures for its trade:
  walls    shelves / fridges / glass display cases / bakery cases / clothes racks backed against the walls,
           facing into the shop (against the N wall -> Facing S, W wall -> E, S wall -> N, E wall -> W)
  aisles   free-standing shelf rows for markets and pharmacies, every third row left as a walkway
  till     a counter with a cash register next to the street door
The stair block and the tiles round every door stay free.
"""
from __future__ import annotations

import re
from collections import defaultdict

import numpy as np

SHOPS = {
    # room: (wall containers in order of preference, aisle container or None, counter till?)
    "grocery": (["fridge", "shelves"], "shelves", True),
    "conveniencestore": (["shelves", "fridge"], "shelves", True),
    "generalstore": (["shelves", "shelvesmag"], None, True),
    "pharmacy": (["shelves"], "shelves", True),
    "jewelrystore": (["displaycase"], "displaycase", True),
    "clothingstore": (["clothingrack", "shelves"], "clothingrack", True),
    "shoestore": (["shelves"], "shelves", True),
    "electronicstore": (["shelves", "displaycase"], "shelves", True),
    "bakery": (["displaycasebakery", "shelves"], None, True),
    "butcher": (["fridge", "displaycasebutcher"], None, True),
    "cafe": (["counter", "fridge"], None, True),
    "restaurantdining": (["counter", "fridge", "restaurantdisplay"], None, True),
}
PREFER = ("location_shop_generic_01", "furniture_shelving_01", "appliances_refrigeration_01", "fixtures_counters_01",
          "location_shop_accessories_01", "location_restaurant_generic_01")
_CAT = None


def catalog(defs):
    """{container: {facing: [single-tile sprites]}} from the game's tile definitions."""
    global _CAT
    if _CAT is not None:
        return _CAT
    cat = defaultdict(lambda: defaultdict(list))
    for name, p in defs.items():
        c = p.get("container")
        f = p.get("Facing")
        if not c or f not in ("N", "S", "E", "W") or "SpriteGridPos" in p:
            continue
        if not name.startswith(PREFER) or "Corner" in (p.get("GroupName") or ""):
            continue
        cat[c][f].append(name)
    for c in cat:
        for f in cat[c]:
            cat[c][f].sort(key=lambda n: (PREFER.index(next(s for s in PREFER if n.startswith(s))),
                                          int(re.search(r"(\d+)$", n).group(1))))
    _CAT = cat
    return cat


def _pick(cat, conts, facing, h):
    for c in conts:
        opts = cat.get(c, {}).get(facing)
        if opts:
            return opts[h % min(3, len(opts))]
    return None


def furnish(lab, plans, doors, stairs, overlay, defs, salt=0):
    """Fit out every generic shop ground floor. Returns the number of fixtures placed."""
    from streetlife import _h
    cat = catalog(defs)
    till_c = cat.get("counter", {})
    regs = cat.get("cashregister", {})
    H, W = lab.shape
    n = 0
    ids = [b for b, p in plans.items() if p.get("building") == "generic" and p["rooms"][0] in SHOPS]
    if not ids:
        return 0
    ys_all, xs_all = np.nonzero(np.isin(lab, ids))
    by = defaultdict(list)
    for y, x in zip(ys_all.tolist(), xs_all.tolist()):
        by[int(lab[y, x])].append((x, y))
    for b, tiles in by.items():
        p = plans[b]
        walls, aisle, till = SHOPS[p["rooms"][0]]
        keep = set()
        d = doors.get(b)
        if d:
            for dx in range(-2, 3):
                for dy in range(-2, 3):
                    keep.add((d[0] + dx, d[1] + dy))
        if b in stairs:
            sx, sy = stairs[b]
            keep |= {(sx + i, sy + j) for i in range(-1, 6) for j in range(-1, 3)}
        tset = set(tiles)
        used = set()
        h0 = _h("fit", salt, b)
        # till: counter + register on the first free inside tile next to the door zone
        if till and d:
            for (tx, ty) in sorted(tset - keep, key=lambda t: abs(t[0] - d[0]) + abs(t[1] - d[1])):
                f = "S" if (tx, ty - 1) not in tset else ("E" if (tx - 1, ty) not in tset else None)
                if f and till_c.get(f) and regs.get(f):
                    overlay[(0, tx, ty)] += [till_c[f][0], regs[f][0]]
                    used.add((tx, ty))
                    n += 1
                    break
        xs = [t[0] for t in tiles]
        ys = [t[1] for t in tiles]
        x0, y0 = min(xs), min(ys)
        for (x, y) in sorted(tset - keep - used):
            hh = _h("it", salt, b, x, y)
            facing = None
            if (x, y - 1) not in tset:
                facing = "S"
            elif (x - 1, y) not in tset:
                facing = "E"
            elif (x, y + 1) not in tset:
                facing = "N"
            elif (x + 1, y) not in tset:
                facing = "W"
            if facing:                                   # backed against a wall
                if (x + y) % 2:                          # every other tile: shelves with room between them
                    continue
                spr = _pick(cat, walls, facing, h0)
            elif aisle and len(tiles) >= 30 and (y - y0) % 3 == 2 and (x - x0) % 6 != 0 and (x - x0) % 2 == 0:
                spr = _pick(cat, [aisle], "S", h0)       # free-standing aisle row
            else:
                continue
            if spr:
                overlay[(0, x, y)].append(spr)
                n += 1
    return n
