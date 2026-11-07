#!/usr/bin/env python3
"""
pz_lots.py - OSM -> playable Project Zomboid Build 42 map, buildings included.

Pipeline
  1. osm_to_pz.build_layers() fetches OSM and rasterises ground + vegetation (1 tile = 1 m, UTM 35N).
  2. Every OSM building footprint is rasterised onto the tile grid and turned into a real PZ
     building: exterior walls (W / N / NW corner / SE pillar pieces), party walls between
     attached buildings, a street door, windows, wooden floors, one room per floor, stairs
     between floors and a flat walkable roof.
  3. For every 256x256 cell the three LOT text sources are written
        X_Y.lotheader.source, world_X_Y.lotpack.source, chunkdata_X_Y.bin.source
     in the format PZWorldEd's --export-lot-sources produces.
  4. PZWorldEd.exe (PZ_Mapping_Tools build 20261030+) recalculates navigation and compiles
     the sources into the game's binary .lotheader / .lotpack / chunkdata files.
  5. A Build 42 mod folder is assembled (common/ + 42/media/maps/Istanbul_1to3/...).

Format facts (verified against vanilla Muldraugh 49_6 exported with --export-lot-sources):
  * cell = 256x256 tiles, chunk = 8x8, 32x32 chunks per cell
  * lotpack chunk index = cx * 32 + cy ; square key = "level,x,y" (chunk-local x, y)
  * room rects in the header are cell-local "x,y,w,h"; lotpack per-square room id is -1
Every sprite name used is checked against the game's newtiledefinitions.tiles.txt.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
from argparse import Namespace
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "pz"))
import osm_to_pz as o  # noqa: E402
import tiledefs  # noqa: E402

CELL, CH = 256, 8
NCH = CELL // CH
o.CELL = CELL                                   # Build 42 cell size

WORLDED = HERE / "tools" / "PZ_Mapping_Tools" / "bin" / "PZWorldEd.exe"
MAP_ID = "Istanbul_1to3"

# ------------------------------------------------------------------------------------------
# Sprites
# ------------------------------------------------------------------------------------------
GROUND = {
    o.GRASS:    [f"blends_natural_01_{i}" for i in (16, 21, 22, 23)],
    # vanilla Rules.txt "Dark Asphalt (main roads)"; the 48-55 row renders as pale gravel
    o.ASPHALT:  [f"blends_street_01_{i}" for i in (80, 85, 86, 87)],
    # one sidewalk tile only (the most used one in vanilla Muldraugh); mixing 16/17/18 gave a
    # black-and-grey checkerboard in game
    o.CONCRETE: ["floors_exterior_street_01_0"],   # beige pavers (parke tasi): reads clearly against asphalt
    o.DIRT:     [f"blends_natural_01_{i}" for i in (64, 69, 70, 71)],
    o.WATER:    [f"blends_natural_02_{i}" for i in (0, 5, 6, 7)],
}
TREES = [f"vegetation_trees_01_{i}" for i in (8, 9, 10, 11)]
BUSHES = [f"vegetation_foliage_01_{i}" for i in range(8)]
GRASS_OVERLAYS = [f"blends_grassoverlays_01_{i}" for i in (4, 9, 19, 40)]

EXT = "walls_exterior_house_01_"
# (plain wall base -> W, N, NW, SE pillar = base+0..3, window frame W/N, door frame W/N)
H1, H2 = "walls_exterior_house_01_", "walls_exterior_house_02_"
WALL_STYLES = [(H1, 0, 8, 10), (H1, 4, 12, 14), (H1, 16, 24, 26), (H1, 20, 28, 30), (H1, 36, 40, 42),
               (H1, 48, 56, 58), (H1, 52, 60, 62)]
# Istanbul apartment facades (3B Istanbul / Google Earth, Kadikoy-Moda): white, cream, beige and pastel
# plaster - picked from the game's own wall sets with the same (wall, window, door) layout
PLASTER_STYLES = [(H2, 32, 40, 42), (H2, 48, 56, 58), (H2, 68, 76, 78), (H2, 84, 92, 94), (H1, 32, 40, 42),
                  (H2, 0, 8, 10), (H1, 0, 8, 10)]
PLASTER_WEIGHTS = [0.26, 0.24, 0.10, 0.12, 0.14, 0.08, 0.06]
ROOF_TILE = "roofs_03_22"          # terracotta (kiremit) - the dominant roof colour in old Istanbul
DOOR = {"W": "fixtures_doors_01_0", "N": "fixtures_doors_01_1"}
WINDOW = {"W": "fixtures_windows_01_0", "N": "fixtures_windows_01_1"}
STAIRS_W = ("fixtures_stairs_01_0", "fixtures_stairs_01_1", "fixtures_stairs_01_2")   # bottom, mid, top
FLOORS_HOME = [f"floors_interior_tilesandwood_01_{i}" for i in (44, 40, 36, 47)]
FLOORS_SHOP = [f"floors_interior_tilesandwood_01_{i}" for i in (30, 13, 20)]
ROOF = "roofs_01_22"

# room names must exist in media/lua/server/Items/Distributions.lua or the shop spawns empty
SHOP_ROOMS = ["grocery", "generalstore", "bakery", "cafe", "clothingstore", "electronicstore", "restaurantdining",
              "conveniencestore", "pharmacy", "butcher", "shoestore", "jewelrystore"]
# OSM shop=* / amenity=* -> game room
SHOP_MAP = {
    "supermarket": "grocery", "greengrocer": "grocery", "convenience": "conveniencestore", "kiosk": "cornerstore",
    "bakery": "bakery", "pastry": "bakery", "confectionery": "candystore", "butcher": "butcher",
    "clothes": "clothingstore", "fashion": "clothingstore", "boutique": "clothingstore", "shoes": "shoestore",
    "electronics": "electronicstore", "mobile_phone": "electronicstore", "computer": "electronicstore",
    "jewelry": "jewelrystore", "books": "bookstore", "stationery": "bookstore", "alcohol": "liquorstore",
    "toys": "toystore", "furniture": "furniturestore", "florist": "florist", "hardware": "toolstore",
    "doityourself": "toolstore", "pet": "petstore", "optician": "glassesstore", "gift": "giftstore",
    "music": "musicstore", "sports": "sportstore", "tobacco": "tobaccostore", "houseware": "housewarestore",
    "art": "artstore", "department_store": "departmentstore", "mall": "departmentstore", "bag": "bagstore",
    "cafe": "cafe", "restaurant": "restaurantdining", "fast_food": "burgerdining", "bar": "bar", "pub": "bar",
    "pharmacy": "pharmacy", "bank": "office", "ice_cream": "icecream",
}
HOME_ROOMS = ["livingroom", "kitchen", "bedroom"]
ROOMS_BY_AMENITY = {
    "police": ("policeoffice", ["policestorage", "policelocker", "policeoffice"]),
    "hospital": ("hospitalroom", ["hospitalroom", "medicalstorage", "hospitalroom"]),
    "clinic": ("medicalroom", ["medicalstorage", "medicaloffice"]),
    "pharmacy": ("pharmacy", HOME_ROOMS),
    "fire_station": ("firestorage", ["firestorage"]),
}
LANDMARK_ROOM = {"mosque": "hall", "church": "church", "cathedral": "church", "synagogue": "hall"}


def validate_sprites(defs: dict):
    """Drop sprites missing from the game's tile definitions; fail loudly on critical ones."""
    global TREES, BUSHES, GRASS_OVERLAYS, FLOORS_HOME, FLOORS_SHOP
    for k in list(GROUND):
        GROUND[k] = [s for s in GROUND[k] if s in defs]
        assert GROUND[k], f"no valid ground sprites for {k}"
    TREES, BUSHES, GRASS_OVERLAYS = ([s for s in L if s in defs] for L in (TREES, BUSHES, GRASS_OVERLAYS))
    FLOORS_HOME = [s for s in FLOORS_HOME if s in defs]
    FLOORS_SHOP = [s for s in FLOORS_SHOP if s in defs]
    critical = [ROOF, ROOF_TILE, *DOOR.values(), *WINDOW.values(), *STAIRS_W]
    for E, b, w, d in WALL_STYLES + PLASTER_STYLES:
        critical += [f"{E}{b + i}" for i in range(4)] + [f"{E}{w}", f"{E}{w + 1}", f"{E}{d}", f"{E}{d + 1}"]
    missing = [s for s in critical if s not in defs]
    assert not missing, f"missing critical sprites: {missing}"
    # orientation sanity: these properties are what the game uses to build walls/doors/windows
    for E, b, w, d in WALL_STYLES + PLASTER_STYLES:
        assert "WallW" in defs[f"{E}{b}"] and "WallN" in defs[f"{E}{b + 1}"], (E, b)
        assert "WallNW" in defs[f"{E}{b + 2}"] and "WallSE" in defs[f"{E}{b + 3}"], (E, b)
        assert "WindowW" in defs[f"{E}{w}"] and "WindowN" in defs[f"{E}{w + 1}"], (E, w)
        assert "DoorWallW" in defs[f"{E}{d}"] and "DoorWallN" in defs[f"{E}{d + 1}"], (E, d)
    assert "doorW" in defs[DOOR["W"]] and "doorN" in defs[DOOR["N"]]
    assert "windowW" in defs[WINDOW["W"]] and "windowN" in defs[WINDOW["N"]]
    assert "stairsBW" in defs[STAIRS_W[0]] and "stairsTW" in defs[STAIRS_W[2]]


def h32(*parts) -> int:
    return int.from_bytes(hashlib.blake2b(repr(parts).encode(), digest_size=4).digest(), "little")


# ------------------------------------------------------------------------------------------
# Buildings
# ------------------------------------------------------------------------------------------
def building_labels(canvas, buildings, base):
    """Rasterise footprints to an int32 label grid (0 = no building) and per-building info."""
    b = buildings[o.is_area(buildings)].copy()
    btype = o.tag(b, "building")
    b = b[~btype.isin(["roof", "no", "construction", "ruins", "collapsed"])]
    b = b[b.geometry.intersects(canvas.box)]
    b["area"] = b.geometry.area
    b = b.sort_values("area", ascending=False).reset_index(drop=True)
    img = Image.new("I", (canvas.w, canvas.h), 0)
    draw = ImageDraw.Draw(img)
    for bid, geom in enumerate(b.geometry, start=1):
        for p in o.iter_polys(geom):
            ext = canvas.ring_px(p.exterior.coords)
            if len(ext) >= 3:
                draw.polygon(ext, fill=bid)
            for ring in p.interiors:
                hole = canvas.ring_px(ring.coords)
                if len(hole) >= 3:
                    draw.polygon(hole, fill=0)
    lab = np.asarray(img, dtype=np.int32).copy()
    lab[np.all(base == o.WATER, axis=-1)] = 0

    # remove 1-tile slivers/spikes that would produce paper-thin wall stubs
    for _ in range(3):
        same = np.zeros(lab.shape, np.int8)
        same[1:, :] += lab[1:, :] == lab[:-1, :]
        same[:-1, :] += lab[:-1, :] == lab[1:, :]
        same[:, 1:] += lab[:, 1:] == lab[:, :-1]
        same[:, :-1] += lab[:, :-1] == lab[:, 1:]
        lab[(lab > 0) & (same < 2)] = 0
    counts = np.bincount(lab.ravel(), minlength=len(b) + 1)
    lab[(counts < 12)[lab]] = 0
    counts = np.bincount(lab.ravel(), minlength=len(b) + 1)
    return lab, b, counts


def plan_buildings(b, counts, pois, max_levels):
    """Per-building levels, room names, wall style and floor sprite."""
    amen = o.tag(b, "amenity").copy()
    if not pois.empty:
        pts = pois.copy()
        pts["geometry"] = pts.geometry.representative_point()
        j = pts[["geometry", "amenity"]].sjoin(b[["geometry"]], predicate="within", how="inner")
        first = j.groupby("index_right")["amenity"].first()
        amen.loc[first.index] = amen.loc[first.index].fillna(first)
    btype = o.tag(b, "building")
    lv_tag = o.tag(b, "building:levels")
    plans = {}
    for i in range(len(b)):
        bid = i + 1
        tiles = int(counts[bid]) if bid < len(counts) else 0
        if tiles == 0:
            continue
        rnd = np.random.default_rng(h32("b", bid))
        am, bt = amen.iloc[i], btype.iloc[i]
        try:
            levels = int(round(float(str(lv_tag.iloc[i]).split(";")[0])))
        except (TypeError, ValueError):
            levels = 2 if tiles < 80 else 4 if tiles <= 300 else 5
        if bt in LANDMARK_ROOM:
            levels, ground, upper = 1, LANDMARK_ROOM[bt], []
        elif am in ROOMS_BY_AMENITY:
            ground, upper = ROOMS_BY_AMENITY[am]
        elif tiles > 300:
            ground, upper = str(rnd.choice(SHOP_ROOMS)), ["office", "livingroom", "office"]
        else:
            ground, upper = str(rnd.choice(SHOP_ROOMS)), HOME_ROOMS
        levels = int(np.clip(levels, 1, max_levels))
        names = [ground] + [upper[(k - 1) % len(upper)] if upper else ground for k in range(1, levels)]
        plans[bid] = {
            "levels": levels, "rooms": names, "style": WALL_STYLES[h32("s", bid) % len(WALL_STYLES)],
            "floor_home": FLOORS_HOME[h32("f", bid) % len(FLOORS_HOME)],
            "floor_shop": FLOORS_SHOP[h32("g", bid) % len(FLOORS_SHOP)],
            "amenity": am or "", "building": bt or "", "tiles": tiles,
        }
    return plans


def levels_grid(lab, plans):
    lut = np.zeros(lab.max() + 1, np.int16)
    for bid, p in plans.items():
        lut[bid] = p["levels"]
    return lut[lab]


def wall_edges(L):
    """Boolean W/N wall masks for a label grid (wall on the tile's west / north edge)."""
    left = np.zeros_like(L)
    left[:, 1:] = L[:, :-1]
    up = np.zeros_like(L)
    up[1:, :] = L[:-1, :]
    wW = (L != left) & ((L > 0) | (left > 0))
    wN = (L != up) & ((L > 0) | (up > 0))
    ownW = np.where(L > 0, L, left)
    ownN = np.where(L > 0, L, up)
    extW = wW & ((L == 0) | (left == 0))
    extN = wN & ((L == 0) | (up == 0))
    return wW, wN, ownW, ownN, extW, extN


def choose_doors(lab, base):
    """One street door per building on the ground floor -> {bid: (x, y, 'W'|'N')}."""
    wW, wN, ownW, ownN, extW, extN = wall_edges(lab)
    walk_rank = np.full(lab.shape, 9, np.int8)
    for rank, col in enumerate((o.CONCRETE, o.ASPHALT, o.GRASS, o.DIRT)):
        walk_rank[np.all(base == col, axis=-1)] = rank
    rows = []
    for d, ext, own in (("W", extW, ownW), ("N", extN, ownN)):
        ys, xs = np.nonzero(ext)
        inside_is_here = lab[ys, xs] > 0
        if d == "W":
            ox, oy = np.where(inside_is_here, xs - 1, xs), ys
        else:
            ox, oy = xs, np.where(inside_is_here, ys - 1, ys)
        ok = (ox >= 0) & (oy >= 0)
        ys, xs, ox, oy = ys[ok], xs[ok], ox[ok], oy[ok]
        rows.append(pd.DataFrame({"bid": own[ys, xs], "x": xs, "y": ys, "d": d,
                                  "rank": walk_rank[oy, ox]}))
    df = pd.concat(rows)
    df = df[df["rank"] < 9]
    doors = {}
    for bid, g in df.groupby("bid"):
        g = g[g["rank"] == g["rank"].min()].sort_values(["x", "y"])
        r = g.iloc[len(g) // 2]
        doors[int(bid)] = (int(r.x), int(r.y), r.d)
    return doors


def choose_stairs(lab, plans, doors):
    """Stair runs (west-ascending) needing a 5x2 interior block -> {bid: (x, y)}."""
    stairs = {}
    H, W = lab.shape
    door_tiles = set()
    for x, y, d in doors.values():
        door_tiles.update({(x, y), (x - 1, y), (x, y - 1)})
    ys_all, xs_all = np.nonzero(lab)
    bb = pd.DataFrame({"b": lab[ys_all, xs_all], "x": xs_all, "y": ys_all}).groupby("b").agg(
        x0=("x", "min"), x1=("x", "max"), y0=("y", "min"), y1=("y", "max"), cx=("x", "mean"), cy=("y", "mean"))
    for bid, p in plans.items():
        if p["levels"] < 2 or bid not in bb.index:
            continue
        r = bb.loc[bid]
        x0, x1, y0, y1 = int(r.x0), int(r.x1) + 1, int(r.y0), int(r.y1) + 1
        sub = lab[y0:y1, x0:x1] == bid
        if sub.shape[1] < 5 or sub.shape[0] < 2:
            continue
        run = np.ones((sub.shape[0] - 1, sub.shape[1] - 4), bool)
        for dx in range(5):
            run &= sub[:-1, dx:dx + sub.shape[1] - 4] & sub[1:, dx:dx + sub.shape[1] - 4]
        cand = np.argwhere(run)
        if len(cand) == 0:
            continue
        cy, cx = r.cy - y0, r.cx - x0
        order = np.argsort((cand[:, 0] - cy) ** 2 + (cand[:, 1] - cx) ** 2)
        for k in order:
            sy, sx = int(cand[k, 0] + y0), int(cand[k, 1] + x0)
            if not any((sx + dx, sy + dy) in door_tiles for dx in range(5) for dy in range(2)):
                stairs[bid] = (sx, sy)
                break
    return stairs


def stair_tiles(stairs, plans):
    """{(z, x, y): sprite} for stair pieces and {(z, x, y)} floor holes above them."""
    pieces, holes = {}, set()
    for bid, (sx, sy) in stairs.items():
        for z in range(plans[bid]["levels"] - 1):
            row = sy + (z % 2)                     # alternate rows so flights never overlap
            # ascending westward: landing sx, top sx+1, mid sx+2, bottom sx+3, entry sx+4
            pieces[(z, sx + 1, row)] = STAIRS_W[2]
            pieces[(z, sx + 2, row)] = STAIRS_W[1]
            pieces[(z, sx + 3, row)] = STAIRS_W[0]
            holes.update({(z + 1, sx + 1, row), (z + 1, sx + 2, row), (z + 1, sx + 3, row)})
    return pieces, holes


# ------------------------------------------------------------------------------------------
# Per-cell rendering
# ------------------------------------------------------------------------------------------
def rects_of(mask):
    """Greedy row-run rectangle decomposition -> [(x, y, w, h)]."""
    rects, open_ = [], {}
    for y in range(mask.shape[0]):
        row = mask[y]
        if not row.any():
            for r in open_.values():
                rects.append(r)
            open_ = {}
            continue
        d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
        starts, ends = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        spans = set(zip(starts.tolist(), ends.tolist()))
        new_open = {}
        for s, e in spans:
            if (s, e) in open_:
                x, yy, w, hh = open_.pop((s, e))
                new_open[(s, e)] = (x, yy, w, hh + 1)
            else:
                new_open[(s, e)] = (s, y, e - s, 1)
        rects.extend(open_.values())
        open_ = new_open
    rects.extend(open_.values())
    return rects


def render_cell(cx0, cy0, lab, lvl, base, veg, plans, doors, stair_pieces, holes, marks=None, signs=None,
                ground_over=None, overlay=None, parts=None):
    """Return (squares {(z,x,y): [sprites]}, rooms [(name, z, rects)], buildings {bid: [room idx]})."""
    x0, y0 = cx0 * CELL, cy0 * CELL
    H, W = lab.shape
    # one tile of margin west/north (walls depend on west/north neighbour)
    mx0, my0 = max(0, x0 - 1), max(0, y0 - 1)
    sl = (slice(my0, y0 + CELL), slice(mx0, x0 + CELL))
    offx, offy = x0 - mx0, y0 - my0
    L0, LV = lab[sl], lvl[sl]
    squares = defaultdict(list)
    rng = np.random.default_rng(h32("cell", cx0, cy0))

    # ---- ground (z=0) ----
    b = base[y0:y0 + CELL, x0:x0 + CELL]
    v = veg[y0:y0 + CELL, x0:x0 + CELL]
    bl = L0[offy:, offx:]
    pick = rng.integers(0, 1 << 30, size=(CELL, CELL))
    roll = rng.random((CELL, CELL))
    for col, sprites in GROUND.items():
        ys, xs = np.nonzero(np.all(b == col, axis=-1) & (bl == 0))
        for y, x in zip(ys.tolist(), xs.tolist()):
            squares[(0, x, y)].append(sprites[pick[y, x] % len(sprites)])
    dense = np.all(v == o.VEG_DENSE, axis=-1) & (bl == 0)
    light = np.all(v == o.VEG_LIGHT, axis=-1) & (bl == 0)
    for y, x in zip(*np.nonzero(dense & (roll < 0.22))):
        squares[(0, int(x), int(y))].append(TREES[pick[y, x] % len(TREES)])
    for y, x in zip(*np.nonzero((dense & (roll >= 0.22) & (roll < 0.32)) | (light & (roll < 0.08)))):
        squares[(0, int(x), int(y))].append(BUSHES[pick[y, x] % len(BUSHES)])
    if GRASS_OVERLAYS:
        for y, x in zip(*np.nonzero(light & (roll >= 0.08) & (roll < 0.35))):
            squares[(0, int(x), int(y))].append(GRASS_OVERLAYS[pick[y, x] % len(GRASS_OVERLAYS)])

    if ground_over:
        for (ax, ay), s in ground_over.items():
            if x0 <= ax < x0 + CELL and y0 <= ay < y0 + CELL and bl[ay - y0, ax - x0] == 0:
                squares[(0, ax - x0, ay - y0)] = [s]
    if marks is not None:
        import streets as ST
        mk = marks[y0:y0 + CELL, x0:x0 + CELL]
        for y, x in zip(*np.nonzero((mk > 0) & (bl == 0))):
            squares[(0, int(x), int(y))].extend(ST.sprites_for(int(mk[y, x]), int(pick[y, x]), int(x + y)))

    # ---- buildings, level by level ----
    maxz = int(LV.max()) if LV.size else 0
    rooms, bld_rooms = [], defaultdict(list)
    for z in range(0, maxz + 1):
        Lz = np.where(LV > z, L0, 0)
        roof = (LV == z) & (L0 > 0)
        cl = Lz[offy:, offx:]
        # floors
        for y, x in zip(*np.nonzero(cl > 0)):
            x, y = int(x), int(y)
            if (z, x + x0, y + y0) in holes:
                continue
            p = plans[int(cl[y, x])]
            squares[(z, x, y)].append(p["floor_shop"] if z == 0 else p["floor_home"])
        if z > 0:
            rl = L0[offy:, offx:]
            for y, x in zip(*np.nonzero(roof[offy:, offx:])):
                p = plans[int(rl[y, x])]
                rt = p.get("roof_tiles")
                squares[(z, int(x), int(y))].append(rt.get((int(x) + x0, int(y) + y0), p.get("roof", ROOF))
                                                    if rt else p.get("roof", ROOF))
        if not (Lz > 0).any():
            continue
        wW, wN, ownW, ownN, extW, extN = wall_edges(Lz)
        # interior walls of apartment floors (pz/interiors.py): where the sub-space changes inside a building
        iW = iN = None
        idoors = {}
        if parts is not None:
            P = (parts[0] if z == 0 else parts[1])[sl]
            idoors = parts[2]
            Lp = np.where(Lz > 0, Lz.astype(np.int64) * 256 + P, 0)
            pW, pN = wall_edges(Lp)[:2]
            iW, iN = pW & ~wW, pN & ~wN
            wW, wN = wW | iW, wN | iN
        # pillar on SE corners: tile has no W/N wall, but north tile has W wall and west tile has N wall
        pil = np.zeros_like(wW)
        pil[1:, 1:] = ~wW[1:, 1:] & ~wN[1:, 1:] & wW[:-1, 1:] & wN[1:, :-1]
        ys, xs = np.nonzero((wW | wN | pil)[offy:, offx:])
        for y, x in zip(ys.tolist(), xs.tolist()):
            gy, gx = y + offy, x + offx                   # index in margin arrays
            ax, ay = x + x0, y + y0                       # absolute tile
            spr = []
            hasW, hasN = bool(wW[gy, gx]), bool(wN[gy, gx])
            kindW = kindN = "wall"
            if hasW:
                bid = int(ownW[gy, gx])
                if z == 0 and doors.get(bid) == (ax, ay, "W"):
                    kindW = "door"
                elif extW[gy, gx] and (ay % 3 == 1) and not plans[bid].get("nowin")                         and not (z == 0 and _near_door(doors.get(bid), ax, ay)):
                    kindW = "window"
            if hasN:
                bid = int(ownN[gy, gx])
                if z == 0 and doors.get(bid) == (ax, ay, "N"):
                    kindN = "door"
                elif extN[gy, gx] and (ax % 3 == 1) and not plans[bid].get("nowin")                         and not (z == 0 and _near_door(doors.get(bid), ax, ay)):
                    kindN = "window"
            if iW is not None and iW[gy, gx]:
                kindW = {"flat": "door", "room": "doorway"}.get(idoors.get((ax, ay, "W")), "wall")
            if iN is not None and iN[gy, gx]:
                kindN = {"flat": "door", "room": "doorway"}.get(idoors.get((ax, ay, "N")), "wall")
            if hasW and hasN and kindW == kindN == "wall":
                E, base_i = _style(plans[int(ownW[gy, gx])], z)[:2]
                spr.append(f"{E}{base_i + 2}")
            else:
                for d, has, kind, own in (("W", hasW, kindW, ownW), ("N", hasN, kindN, ownN)):
                    if not has:
                        continue
                    E, wb, ww, wd = _style(plans[int(own[gy, gx])], z)
                    off = 0 if d == "W" else 1
                    if kind == "wall":
                        spr.append(f"{E}{wb + off}")
                    elif kind == "window":
                        spr += [f"{E}{ww + off}", WINDOW[d]]
                    elif kind == "doorway":
                        spr.append(f"{E}{wd + off}")               # open doorway: frame, no door object
                    else:
                        spr += [f"{E}{wd + off}", DOOR[d]]
            if pil[gy, gx]:
                bid = int(Lz[gy - 1, gx]) or int(Lz[gy, gx - 1]) or int(Lz[gy - 1, gx - 1])
                if bid in plans:
                    st = _style(plans[bid], z)
                    spr.append(f"{st[0]}{st[1] + 3}")
            if spr:
                squares[(z, x, y)].extend(spr)
        # rooms: one per building group per level, clipped to this cell. Attached lots of one block share a
        # group: their walls, doors and stairs stay separate, but the save (map_meta.bin, a fixed 10 MB
        # buffer holding every room and building of the world) holds one building and one room per floor.
        present = np.unique(cl[cl > 0]).tolist()
        by_group = defaultdict(list)
        for bid in present:
            by_group[plans[bid].get("group", bid)].append(bid)
        for gid, members in by_group.items():
            m = np.isin(cl, members) if len(members) > 1 else (cl == members[0])
            name = plans[members[0]]["rooms"][z]
            rooms.append((name, z, rects_of(m)))
            bld_rooms[gid].append(len(rooms) - 1)
    for (z, ax, ay), s in stair_pieces.items():
        if x0 <= ax < x0 + CELL and y0 <= ay < y0 + CELL:
            squares[(z, ax - x0, ay - y0)].append(s)
    if signs:
        for (ax, ay), ss in signs.items():
            if x0 <= ax < x0 + CELL and y0 <= ay < y0 + CELL:
                squares[(0, ax - x0, ay - y0)].extend(ss)
    if overlay:
        for (z, ax, ay), ss in overlay.items():
            if x0 <= ax < x0 + CELL and y0 <= ay < y0 + CELL:
                squares[(z, ax - x0, ay - y0)].extend(ss)
    return squares, rooms, bld_rooms


def _style(p, z):
    """Wall set of a building at level z (landmarks may band their facade by storey: style_z)."""
    sz = p.get("style_z")
    return sz[min(z, len(sz) - 1)] if sz else p["style"]


def _near_door(door, ax, ay):
    return door is not None and abs(door[0] - ax) + abs(door[1] - ay) <= 1


# ------------------------------------------------------------------------------------------
# Source writers
# ------------------------------------------------------------------------------------------
def write_sources(out: Path, wx, wy, squares, rooms, bld_rooms, density):
    maxz = max([z for z, _, _ in squares] + [0])
    tiles = sorted({s for v in squares.values() for s in v})
    # header
    hl = ["lotheader", "version = 1", f"chunkWidth = {CH}", f"chunkHeight = {CH}", "minLevel = 0",
          f"maxLevel = {maxz}", f"tiles = {len(tiles)}", "{"]
    hl += [f"    {t}" for t in tiles] + ["}", f"rooms = {len(rooms)}", "{"]
    for i, (name, z, rects) in enumerate(rooms):
        hl += [f"    room {i}", "    {", f"        name = {name}", f"        level = {z}",
               f"        rects = {len(rects)}", "        {"]
        hl += [f"            {x},{y},{w},{h}" for x, y, w, h in rects]
        hl += ["        }", "        objects = 0", "    }"]
    hl += ["}", f"buildings = {len(bld_rooms)}", "{"]
    for i, (bid, idxs) in enumerate(bld_rooms.items()):
        hl += [f"    building {i}", "    {", f"        rooms = {len(idxs)}", "        {"]
        hl += [f"            {k}" for k in idxs] + ["        }", "    }"]
    hl += ["}", f"zombieDensity = {NCH * NCH}", "{"]
    for cx in range(NCH):
        hl.append("   " + "".join(f"{int(density[cx, cy]):<4d}" for cy in range(NCH)))
    hl += ["}", ""]
    (out / f"{wx}_{wy}.lotheader.source").write_text("\n".join(hl), encoding="utf-8")

    # lotpack
    by_chunk = defaultdict(list)
    for (z, x, y), spr in squares.items():
        by_chunk[(x // CH) * NCH + (y // CH)].append((z, x % CH, y % CH, spr))
    pl = ["lotpack", "version = 1", f"chunks = {NCH * NCH}", f"chunkWidth = {CH}", f"chunkHeight = {CH}",
          "minLevel = 0", f"maxLevel = {maxz}"]
    for idx in range(NCH * NCH):
        pl += [f"chunk {idx}", "{"]
        for z, x, y, spr in sorted(by_chunk.get(idx, [])):
            pl.append(f"    {z},{x},{y} = -1 : {', '.join(spr)}")
        pl.append("}")
    pl.append("")
    (out / f"world_{wx}_{wy}.lotpack.source").write_text("\n".join(pl), encoding="utf-8")

    # chunkdata: placeholder, navigation is recalculated by PZWorldEd afterwards
    cl = ["chunkdata", "version = 1", f"chunks = {NCH * NCH}"]
    cl += [f"chunk {i} = 0" for i in range(NCH * NCH)] + [""]
    (out / f"chunkdata_{wx}_{wy}.bin.source").write_text("\n".join(cl), encoding="utf-8")


def zombie_density(lab_cell, base_cell, hubs_px, x0, y0):
    """0-4 per chunk: buildings raise it, transit hubs max it, water zeroes it."""
    d = np.zeros((NCH, NCH), int)
    for cx in range(NCH):
        for cy in range(NCH):
            blk = lab_cell[cy * CH:(cy + 1) * CH, cx * CH:(cx + 1) * CH]
            wat = np.all(base_cell[cy * CH:(cy + 1) * CH, cx * CH:(cx + 1) * CH] == o.WATER, axis=-1).mean()
            val = 1 + 2 * (blk > 0).mean()
            gx, gy = x0 + cx * CH + 4, y0 + cy * CH + 4
            if any((gx - hx) ** 2 + (gy - hy) ** 2 < 200 ** 2 for hx, hy in hubs_px):
                val += 2
            d[cx, cy] = 0 if wat > 0.8 else int(np.clip(round(val), 0, 4))
    return d


def run_worlded(*args):
    cmd = [str(WORLDED), *args]
    o.log("PZWorldEd " + " ".join(args))
    r = subprocess.run(cmd, capture_output=True, text=True)
    tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-6:])
    print(tail)
    if r.returncode != 0:
        raise RuntimeError(f"PZWorldEd failed ({r.returncode})")
    return r.stdout + r.stderr


# ------------------------------------------------------------------------------------------
# Mod packaging
# ------------------------------------------------------------------------------------------
def write_mod(mod_root: Path, lots: Path, canvas, spawns, cell_off, title="Istanbul 1:3", extra_dir=None):
    """Standalone world (as Real USA does it): the map lives in common/media/maps (the World Select
    screen only looks there), its map.info has no lots= line, so Kentucky is not loaded at all, and
    every spawn district is a small folder of its own (map.info lots=<this map> + spawnpoints.lua)."""
    if extra_dir and (extra_dir / "spawns").exists():
        return write_mod_standalone(mod_root, lots, canvas, cell_off, title, extra_dir)
    m = mod_root / MAP_ID
    mapdir = m / "42" / "media" / "maps" / MAP_ID
    if m.exists():
        shutil.rmtree(m)
    # B42's MapGroups.createGroups() skips a mod entirely unless common/media/maps exists,
    # even when the map itself lives in 42/media/maps (verified from the game bytecode).
    (m / "common" / "media" / "maps").mkdir(parents=True)
    (m / "common" / "media" / "maps" / "README.txt").write_text(
        "Build 42 scans mods for maps only if common/media/maps exists; the map lives in 42/media/maps.\n",
        encoding="utf-8")
    mapdir.mkdir(parents=True)
    for f in lots.iterdir():
        if f.suffix in (".lotheader", ".lotpack", ".bin") and not f.name.endswith(".source"):
            shutil.copy2(f, mapdir / f.name)
    mod_info = (f"name={title} (OSM)\nid={MAP_ID}\n"
                f"description={title}: Istanbul generated from OpenStreetMap data "
                "(c) OpenStreetMap contributors, ODbL.\nposter=poster.png\nversionMin=42.0.0\n")
    (m / "42" / "mod.info").write_text(mod_info, encoding="utf-8")
    poster = Image.open(lots / "preview.png").convert("RGB")
    poster.thumbnail((512, 512))
    poster.save(m / "42" / "poster.png")
    cx = cell_off[0] * CELL + canvas.w // 2
    cy = cell_off[1] * CELL + canvas.h // 2
    (mapdir / "map.info").write_text(
        f"title={title}\nlots=Muldraugh, KY\nfixed2x=true\ndescription={title}, generated from "
        f"OpenStreetMap. Chunk size is 8x8, Cell size is 256x256\nzoomX={cx}\nzoomY={cy}\nzoomS=13.5\n",
        encoding="utf-8")
    lines = ["function SpawnPoints()", "    return {"]
    for prof, pts in spawns.items():
        lines.append(f"        {prof} = {{")
        lines += [f"            {{ posX = {x}, posY = {y}, posZ = 0 }}, -- {c}" for x, y, c in pts]
        lines.append("        },")
    lines += ["    }", "end", ""]
    (mapdir / "spawnpoints.lua").write_text("\n".join(lines), encoding="utf-8")
    (mapdir / "objects.lua").write_text("objects = {\n}\n", encoding="utf-8")
    if extra_dir:
        for name in ("worldmap.xml", "worldmap.xml.bin", "streets.xml", "worldmap-annotations.lua"):
            if (extra_dir / name).exists():
                shutil.copy2(extra_dir / name, mapdir / name)
        for sub, dest in (("lua_shared", "shared"), ("lua_client", "client")):
            if (extra_dir / sub).exists():
                d = m / "42" / "media" / "lua" / dest
                shutil.copytree(extra_dir / sub, d, dirs_exist_ok=True)
    return m


def write_mod_standalone(mod_root: Path, lots: Path, canvas, cell_off, title, extra_dir: Path):
    m = mod_root / MAP_ID
    if m.exists():
        shutil.rmtree(m)
    maps = m / "common" / "media" / "maps"
    mapdir = maps / MAP_ID
    mapdir.mkdir(parents=True)
    for f in lots.iterdir():
        if f.suffix in (".lotheader", ".lotpack", ".bin") and not f.name.endswith(".source"):
            shutil.copy2(f, mapdir / f.name)
    (m / "42").mkdir(parents=True, exist_ok=True)
    info = (f"name={title} (OSM)\nid={MAP_ID}\ndescription={title}: Istanbul generated from OpenStreetMap data "
            "(c) OpenStreetMap contributors, ODbL.\nposter=poster.png\nversionMin=42.0.0\n")
    import signs as SG
    sdir = extra_dir.parent / "signs"
    if (sdir / f"{SG.PACK_NAME}.pack").exists():
        (m / "42" / "media" / "texturepacks").mkdir(parents=True, exist_ok=True)
        shutil.copy2(sdir / f"{SG.PACK_NAME}.pack", m / "42" / "media" / "texturepacks")
        for f in (f"{SG.TILEDEF_NAME}.tiles", f"{SG.TILEDEF_NAME}.tiles.txt"):
            shutil.copy2(sdir / f, m / "42" / "media" / f)
        info += f"pack={SG.PACK_NAME}\ntiledef={SG.TILEDEF_NAME} {SG.TILEDEF_NUMBER}\n"
        # Viewpoint (3D) support: tile geometry for our custom tiles + the ZombieBuddy bridge that hands it
        # to the renderer (source in tools/java, built to tools/java/Istanbul_1to3.jar)
        geo = sdir / "tileGeometry.txt"
        jar = HERE / "tools" / "java" / "Istanbul_1to3.jar"
        if geo.exists():
            (m / "common" / "media").mkdir(parents=True, exist_ok=True)
            shutil.copy2(geo, m / "common" / "media" / "tileGeometry.txt")
        # Viewpoint model packs (pz/modelpack.py): real 3D models for our objects + the Lua that registers them
        if (sdir / "modelpacks").exists():
            dst = m / "42" / "media" / "modelpacks"
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(sdir / "modelpacks", dst)
            (m / "42" / "media" / "lua" / "client").mkdir(parents=True, exist_ok=True)
            lua = (sdir / "lua" / "Istanbul_Viewpoint.lua").read_text(encoding="utf-8")
            # the pack registers under this mod's own id (Kadikoy_1to1 ...), not the one it was written with
            (m / "42" / "media" / "lua" / "client" / "Istanbul_Viewpoint.lua").write_text(
                lua.replace("Istanbul_1to3", MAP_ID), encoding="utf-8")
        if geo.exists() and jar.exists():
            (m / "42" / "media" / "java").mkdir(parents=True, exist_ok=True)
            shutil.copy2(jar, m / "42" / "media" / "java" / "Istanbul_1to3.jar")
            info += ("require=\\ZombieBuddy\njavaJarFile=media/java/Istanbul_1to3.jar\njavaPkgName=istanbul1to3\n"
                     "ZBVersionMin=2.3.0\n")
    (m / "42" / "mod.info").write_text(info, encoding="utf-8")
    poster = Image.open(lots / "preview.png").convert("RGB")
    poster.thumbnail((512, 512))
    poster.save(m / "42" / "poster.png")
    cx = cell_off[0] * CELL + canvas.w // 2
    cy = cell_off[1] * CELL + canvas.h // 2
    # ASCII here (map.info is not read as UTF-8); the Turkish title comes from Translate/<LANG>/<dir>.json
    (mapdir / "map.info").write_text(
        f"title={title}\nfixed2x=true\ndescription={title}, generated from OpenStreetMap.\n"
        f"zoomX={cx}\nzoomY={cy}\nzoomS=13.5\n", encoding="utf-8")
    (mapdir / "objects.lua").write_text("objects = {\n}\n", encoding="utf-8")
    # the vector data is in worldmap.xml.bin; the XML stays as an empty stub like Real USA's
    (mapdir / "worldmap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<world version="1.0" cellSize="256">\n</world>\n', encoding="utf-8")
    for name in ("worldmap.xml.bin", "worldmap-annotations.lua", "istanbul_streets.xml"):
        if (extra_dir / name).exists():
            shutil.copy2(extra_dir / name, mapdir / name)
    shutil.copytree(extra_dir / "spawns", maps, dirs_exist_ok=True)
    for sub, dest in (("lua_shared", "shared"), ("lua_client", "client")):
        if (extra_dir / sub).exists():
            shutil.copytree(extra_dir / sub, m / "42" / "media" / "lua" / dest, dirs_exist_ok=True)
    return m


def pick_spawns(canvas, lab, plans, doors, pois, cell_off):
    """Spawn inside a ground-floor room next to its door, near the requested anchors."""
    ox, oy = cell_off[0] * CELL, cell_off[1] * CELL
    inside = {}
    for bid, (x, y, d) in doors.items():
        ix, iy = (x, y) if lab[y, x] == bid else ((x - 1, y) if d == "W" else (x, y - 1))
        inside[bid] = (ix, iy)
    if not inside:
        return {"unemployed": []}
    ids = np.array(list(inside))
    xy = np.array([inside[b] for b in ids])

    def nearest(px, py, want=None, n=3):
        sel = np.array([want is None or plans[b]["amenity"] == want for b in ids])
        if not sel.any():
            return []
        d = ((xy[:, 0] - px) ** 2 + (xy[:, 1] - py) ** 2).astype(float)
        d[~sel] = np.inf
        out = []
        for k in np.argsort(d)[:n]:
            if np.isfinite(d[k]):
                out.append((int(xy[k, 0] + ox), int(xy[k, 1] + oy), f"{plans[ids[k]]['rooms'][0]} #{ids[k]}"))
        return out

    spawns = {"unemployed": [], "policeofficer": [], "doctor": [], "nurse": []}
    for lat, lon in o.RESIDENTIAL_ANCHORS.values():
        px, py = canvas.latlon_to_px(lat, lon)
        if canvas.inside(px, py):
            spawns["unemployed"] += nearest(px, py, n=2)
    for hub in ("eminonu_square", "sultanahmet", "karakoy"):
        px, py = canvas.latlon_to_px(*o.TRANSIT_HUBS[hub])
        if canvas.inside(px, py):
            spawns["unemployed"] += nearest(px, py, n=2)
    cxm, cym = canvas.w // 2, canvas.h // 2
    spawns["policeofficer"] = nearest(cxm, cym, "police") or spawns["unemployed"][:3]
    spawns["doctor"] = nearest(cxm, cym, "hospital") or nearest(cxm, cym, "clinic") or spawns["unemployed"][:3]
    spawns["nurse"] = spawns["doctor"]
    if not spawns["unemployed"]:
        spawns["unemployed"] = nearest(cxm, cym, n=5)
    return spawns


# ------------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--center", nargs=2, type=float, default=(41.0130, 28.9745), metavar=("LAT", "LON"))
    ap.add_argument("--cells", nargs=2, type=int, default=(4, 4), metavar=("W", "H"))
    ap.add_argument("--cell-offset", nargs=2, type=int, default=(0, 0), metavar=("CX", "CY"))
    ap.add_argument("--max-levels", type=int, default=6)
    ap.add_argument("--out", type=Path, default=Path("build_b42"))
    ap.add_argument("--cache", type=Path, default=Path("osm_cache"))
    ap.add_argument("--mods-dir", type=Path, default=Path.home() / "Zomboid" / "mods",
                    help="where the finished mod is installed")
    ap.add_argument("--no-install", action="store_true")
    args = ap.parse_args(argv)

    defs = tiledefs.load()
    validate_sprites(defs)
    o.configure_osmnx(args.cache)
    canvas = o.Canvas.from_center(*args.center, *args.cells)
    o.log(f"B42 canvas {canvas.cells_w}x{canvas.cells_h} cells ({canvas.w}x{canvas.h} tiles)")
    lots = args.out / "lots"
    if lots.exists():
        shutil.rmtree(lots)
    lots.mkdir(parents=True)

    ns = Namespace(residential_concrete=False, skip_buildings=False)
    base, veg, _roads, _car, buildings, pois = o.build_layers(canvas, canvas.query_bbox_wgs(), ns)
    o.save_preview(base, veg, lots / "preview.png", factor=2)

    o.log("Planning buildings ...")
    lab, bgdf, counts = building_labels(canvas, buildings, base)
    plans = plan_buildings(bgdf, counts, pois, args.max_levels)
    lab[~np.isin(lab, np.fromiter(plans, int))] = 0
    lvl = levels_grid(lab, plans)
    doors = choose_doors(lab, base)
    stairs = choose_stairs(lab, plans, doors)
    pieces, holes = stair_tiles(stairs, plans)
    o.log(f"  {len(plans)} buildings, {len(doors)} doors, {len(stairs)} staircases, "
          f"levels histogram {np.bincount([p['levels'] for p in plans.values()]).tolist()}")

    hubs_px = [canvas.latlon_to_px(*ll) for ll in o.TRANSIT_HUBS.values()]
    for cy in range(canvas.cells_h):
        for cx in range(canvas.cells_w):
            wx, wy = cx + args.cell_offset[0], cy + args.cell_offset[1]
            sq, rooms, bld = render_cell(cx, cy, lab, lvl, base, veg, plans, doors, pieces, holes)
            dens = zombie_density(lab[cy * CELL:(cy + 1) * CELL, cx * CELL:(cx + 1) * CELL],
                                  base[cy * CELL:(cy + 1) * CELL, cx * CELL:(cx + 1) * CELL],
                                  hubs_px, cx * CELL, cy * CELL)
            write_sources(lots, wx, wy, sq, rooms, bld, dens)
            o.log(f"  cell {wx}_{wy}: {len(sq)} squares, {len(rooms)} rooms, {len(bld)} buildings")

    src = str(lots.resolve())
    run_worlded(f"--check-lot-sources={src}")
    run_worlded(f"--import-lot-sources={src}")                  # binaries first: nav rebuild needs them
    run_worlded(f"--rebuild-lot-source-navigation={src}", f"--source-tiledef={tiledefs.GAME_MEDIA}")

    spawns = pick_spawns(canvas, lab, plans, doors, pois, args.cell_offset)
    o.log(f"Spawns: { {k: len(v) for k, v in spawns.items()} }")
    if not args.no_install:
        m = write_mod(args.mods_dir, lots, canvas, spawns, args.cell_offset)
        o.log(f"Installed mod -> {m}")


if __name__ == "__main__":
    main()
