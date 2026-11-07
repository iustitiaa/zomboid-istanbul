#!/usr/bin/env python3
"""
pz_city.py - whole-city Istanbul for Project Zomboid Build 42 at reduced scale (default 1:3).

Geography (coastline, Bosphorus, Golden Horn, lakes, roads, rail, parks, forests) is OSM
geometry scaled down by --scale. Roads keep a playable minimum width. Individual buildings
are NOT shrunk: every city block is filled with normal-size, enterable buildings whose
density and height follow the real OSM building density, and landmark buildings (mosques,
churches, hospitals, police, big historic/tourism buildings) are placed at their real
(scaled) location with their own footprint.

Data comes from a Geofabrik .osm.pbf read locally (pz/osm_local.py) - no Overpass.
Cells are generated in parallel regions of --region x --region cells, written as LOT .source
text and compiled to game binaries with PZWorldEd (see pz_lots.py for the format notes).

Usage:
    python pz_city.py --pbf data/turkey-latest.osm.pbf
    python pz_city.py --pbf ... --bbox 28.95 41.00 29.05 41.05      (quick test area)
"""
from __future__ import annotations

import argparse
import json
import math
import re
import multiprocessing as mp
import shutil
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy import ndimage as ndi
from PIL import Image
from pyproj import Transformer
from shapely.geometry import box

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "pz"))
import osm_to_pz as o  # noqa: E402
import pz_lots as L  # noqa: E402
import osm_local  # noqa: E402
import tiledefs  # noqa: E402
import worldmap as WM  # noqa: E402
import blocks as B  # noqa: E402
import streets as ST  # noqa: E402
import signs as SG  # noqa: E402
import landmarks as LM
import facades as FA
import interiors as IN
import streetlife as SL
import shopfit as SF  # noqa: E402
import urban as UR  # noqa: E402

CELL = L.CELL
DEFAULT_BBOX = (28.50, 40.80, 29.40, 41.20)          # W S E N : Buyukcekmece .. Tuzla, Sariyer .. Adalar

MIN_ROAD = {"motorway": 6, "motorway_link": 3, "trunk": 5, "trunk_link": 3, "primary": 4, "primary_link": 3,
            "secondary": 4, "secondary_link": 3, "tertiary": 3, "tertiary_link": 3, "unclassified": 3,
            "residential": 3, "living_street": 3, "service": 2}
SIDEWALK = {"trunk": 1, "primary": 1, "secondary": 1, "tertiary": 1,
            "unclassified": 1, "residential": 1, "living_street": 1}
WALK = {"pedestrian": 3, "footway": 1}
RAIL_W = 2

HUBS = {
    "eminonu": (41.0170, 28.9730), "taksim": (41.0369, 28.9850), "kadikoy": (40.9925, 29.0230),
    "uskudar": (41.0265, 29.0155), "besiktas": (41.0425, 29.0060), "mecidiyekoy": (41.0670, 28.9950),
    "bakirkoy": (40.9790, 28.8740), "sultanahmet": (41.0055, 28.9768), "aksaray": (41.0110, 28.9500),
}
HOMES = {
    "fatih": (41.0195, 28.9497), "balat": (41.0290, 28.9480), "cihangir": (41.0318, 28.9830),
    "kadikoy_moda": (40.9870, 29.0270), "besiktas": (41.0450, 29.0030), "sisli": (41.0602, 28.9877),
    "bakirkoy": (40.9800, 28.8720), "uskudar": (41.0230, 29.0200), "zeytinburnu": (40.9930, 28.9050),
}
SPECIAL_AMENITY = set(L.ROOMS_BY_AMENITY)


class ScaledCanvas(o.Canvas):
    """Canvas whose unit is one game tile = `scale` metres."""

    def __init__(self, x0, y_top, cells_w, cells_h, scale):
        super().__init__(x0, y_top, cells_w, cells_h)
        self.scale = scale

    def latlon_to_px(self, lat, lon):
        x, y = self.to_utm.transform(lon, lat)
        return self.utm_to_px(x / self.scale, y / self.scale)


def full_canvas(bbox, scale):
    t = Transformer.from_crs(4326, o.UTM_EPSG, always_xy=True)
    w, s, e, n = bbox
    xs, ys = t.transform([w, e, w, e], [s, s, n, n])
    minx, maxx, miny, maxy = min(xs) / scale, max(xs) / scale, min(ys) / scale, max(ys) / scale
    cw, ch = math.ceil((maxx - minx) / CELL), math.ceil((maxy - miny) / CELL)
    return ScaledCanvas(minx, maxy, cw, ch, scale)


def box_mean(a, r):
    k = 2 * r + 1
    c = np.pad(a.astype(np.float32), ((r + 1, r), (r + 1, r)), mode="edge").cumsum(0).cumsum(1)
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


# ------------------------------------------------------------------------------------------
# Region worker
# ------------------------------------------------------------------------------------------
SNAP_DEG = 12          # road stretches this close to E-W / N-S are made exactly straight


def straighten(g, width):
    """Simplify a road centreline and snap nearly axis-aligned segments to the axis. A snapped segment's ends
    move at most width/2, so the round-capped buffers of neighbouring segments still overlap (no breaks)."""
    from shapely.geometry import LineString, MultiLineString
    if g is None or g.is_empty:
        return g
    g = g.simplify(1.0)
    lines = list(g.geoms) if hasattr(g, "geoms") else [g]
    segs = []
    tan = math.tan(math.radians(SNAP_DEG))
    for ln in lines:
        c = list(ln.coords)
        for (ax, ay), (bx, by) in zip(c[:-1], c[1:]):
            dx, dy = bx - ax, by - ay
            if abs(dy) <= abs(dx) * tan and abs(dy) <= width:
                my = (ay + by) / 2
                ay = by = my
            elif abs(dx) <= abs(dy) * tan and abs(dx) <= width:
                mx = (ax + bx) / 2
                ax = bx = mx
            segs.append(LineString([(ax, ay), (bx, by)]))
    return MultiLineString(segs) if segs else g


def smooth_mask(m, it=2):
    """3x3 majority filter: removes the one-tile notches and bumps along raster road edges."""
    from scipy import ndimage as ndi
    for _ in range(it):
        m = ndi.uniform_filter(m.astype(np.float32), 3) > 0.5
    return m


def raster_region(rc, lay, sea):
    roads, land = lay["roads"], lay["land"]
    lu, nat, ww, lei = o.tag(land, "landuse"), o.tag(land, "natural"), o.tag(land, "waterway"), o.tag(land, "leisure")
    area = o.is_area(land)
    water_inland = land[area & (nat.eq("water") | ww.isin(["riverbank", "dock"]))].geometry
    dense_veg = land[area & (lei.isin(["park", "nature_reserve"]) | lu.eq("forest") | nat.eq("wood"))].geometry
    light_veg = land[area & (lu.isin(["grass", "meadow", "cemetery", "recreation_ground", "village_green",
                                      "farmland", "orchard"])
                             | nat.isin(["scrub", "grassland"]) | lei.isin(["garden", "golf_course", "pitch"]))].geometry
    concrete = land[area & (lu.isin(["commercial", "retail", "industrial"]) | o.tag(land, "place").eq("square")
                            | lei.eq("stadium"))].geometry
    parking = land[area & o.tag(land, "amenity").eq("parking")].geometry
    piers = land[area & o.tag(land, "man_made").isin(["pier", "breakwater"])].geometry
    dirt = land[area & (lu.isin(["construction", "brownfield", "landfill", "quarry", "railway"])
                        | nat.isin(["beach", "sand", "bare_rock"]))].geometry
    rail = land[o.is_line(land) & o.tag(land, "railway").eq("rail") & o.not_underground(land)]

    hw = o.tag(roads, "highway")
    above = o.not_underground(roads)
    car = roads[o.is_line(roads) & hw.isin(list(MIN_ROAD)) & above]
    real = [o.road_width(h, l) for h, l in zip(o.tag(car, "highway"), o.tag(car, "lanes"))]
    w = np.array([max(MIN_ROAD[h], r / rc.scale) for h, r in zip(o.tag(car, "highway"), real)])
    wide = 2 if rc.scale <= 1.5 else 1                  # 1 tile was 3 m at 1:3: 1:1 pavements get 2 tiles
    sw = np.array([SIDEWALK.get(h, 0) * wide for h in o.tag(car, "highway")], float)
    bridge = (o.tag(car, "bridge").notna() & ~o.tag(car, "bridge").eq("no")).values
    walk = roads[o.is_line(roads) & hw.isin(list(WALK)) & above]
    walk_areas = roads[o.is_area(roads) & hw.isin(list(WALK)) & above].geometry

    if len(car):                                   # straighter roads: drop wiggles, snap near-axis stretches
        car = car.set_geometry([straighten(g, ww) for g, ww in zip(car.geometry, w)])
    road_polys = o.buffer_lines(car.geometry, w) if len(car) else []
    has_sw = sw > 0
    sw_polys = o.buffer_lines(car.geometry[has_sw], (w + 2 * sw)[has_sw]) if has_sw.any() else np.array([])
    sw_bridge = bridge[has_sw]
    walk_polys = o.buffer_lines(walk.geometry, [WALK[h] * wide for h in o.tag(walk, "highway")]) if len(walk) else []
    rail_polys = o.buffer_lines(rail.geometry, [RAIL_W] * len(rail)) if len(rail) else []

    base = np.empty((rc.h, rc.w, 3), np.uint8)
    base[:] = o.GRASS
    base[o.raster_mask(rc, list(dirt) + list(rail_polys))] = o.DIRT
    base[o.raster_mask(rc, pd.concat([dense_veg, light_veg]))] = o.GRASS
    lot_concrete = o.raster_mask(rc, concrete)            # commercial/retail land: paved but buildable
    base[lot_concrete] = o.CONCRETE
    base[o.raster_mask(rc, walk_areas)] = o.CONCRETE
    base[o.raster_mask(rc, parking)] = o.ASPHALT
    water = o.raster_mask(rc, list(sea) + list(water_inland))
    base[water] = o.WATER
    base[o.raster_mask(rc, piers)] = o.CONCRETE
    street = np.zeros((rc.h, rc.w), bool)                 # anything a building may front onto
    if len(sw_polys):
        swm = smooth_mask((o.raster_mask(rc, sw_polys[~sw_bridge]) & ~water) | o.raster_mask(rc, sw_polys[sw_bridge]))
        base[swm] = o.CONCRETE
        street |= swm
    wm = o.raster_mask(rc, walk_polys)
    base[wm] = o.CONCRETE
    rm = smooth_mask(o.raster_mask(rc, road_polys))
    base[rm] = o.ASPHALT
    street |= wm | rm
    lot_concrete &= ~street & ~water
    road_t = rm.copy()                                    # bridges included (asphalt over water)
    walk_t = (base == o.CONCRETE).all(-1) & street & ~road_t
    marks = ST.curbs(road_t, walk_t) | ST.centre_lines(rc, car.geometry, w, road_t)

    veg = np.zeros_like(base)
    veg[o.raster_mask(rc, light_veg)] = o.VEG_LIGHT
    veg[o.raster_mask(rc, dense_veg)] = o.VEG_DENSE
    veg[~np.all(base == o.GRASS, axis=-1)] = o.VEG_NONE

    # vector features for the in-game world map / street names (scaled-canvas coordinates)
    cls = [WM.ROAD_CLASS[h] for h in o.tag(car, "highway")]
    vec = {
        "water": list(sea) + list(water_inland),
        "forest": list(dense_veg),
        "roads": {c: [p for p, k in zip(road_polys, cls) if k == c] for c in ("primary", "secondary", "tertiary")},
        "trail": list(walk_polys),
        "rail": list(rail_polys),
        "named": [(n, wd, g) for n, wd, g in zip(o.tag(car, "name"), w, car.geometry) if n],
    }
    return base, veg, street, lot_concrete, vec, dict(road=road_t, walk=walk_t, marks=marks)


GROUP_R = 24         # attached lots within this many tiles share one save record (see pz_lots.render_cell)
GROUP_R_OUT = 48     # outside the spawn districts
LOT_SKIP = 0.12      # share of block lots left unbuilt (rectify already opens gaps)
THIN_OUTSIDE = 0.6   # street-front acceptance outside the spawn districts


def _u(*key):
    return L.h32(*key) / 2 ** 32


def facade(rc, lid, prof):
    """Istanbul apartments (3B Istanbul, Street View): mostly smooth plaster in Istanbul colours with storey
    bands, shutter boxes and marble sills (pz/facades.py) - the odd building in brick."""
    u = _u("fac", rc.x0, rc.y_top, lid)
    share = {B.P_TOWER: 1.0, B.P_CORE: 0.85, B.P_DEFAULT: 0.85, B.P_LOW: 0.8}.get(prof, 0.85)
    if u < share:
        return FA.pick(_u("pal", rc.x0, rc.y_top, lid))
    return ("walls_exterior_house_02_", 36, 44, 46)                 # brick


def roof_of(rc, lid, prof):
    """Old Istanbul is a sea of terracotta tile roofs; newer site blocks have flat concrete roofs."""
    if prof == B.P_TOWER:
        return L.ROOF
    return L.ROOF_TILE if _u("roof", rc.x0, rc.y_top, lid) < 0.85 else L.ROOF


def _px(rc, geoms):
    return [(g.x - rc.x0, rc.y_top - g.y) for g in geoms]


def osm_lot_info(rc, lay, lots, reach=3):
    """Real shops (OSM shop=*, cafes, pharmacies ...) become the ground floor of the lot they stand in or
    next to; OSM building:levels sets the lot's height. Returns ({lot: room}, {lot: levels})."""
    H, W = lots.shape
    shop_room, levels, names = {}, {}, {}

    def lot_near(px, py):
        x0, y0 = int(px), int(py)
        for r in range(reach + 1):
            ys, xs = slice(max(0, y0 - r), min(H, y0 + r + 1)), slice(max(0, x0 - r), min(W, x0 + r + 1))
            w = lots[ys, xs]
            if w.size and w.max() > 0:
                return int(w[w > 0][0])
        return 0
    det = lay.get("details")
    if det is not None and len(det):
        nm_col = det["name"] if "name" in det else [None] * len(det)
        for (px, py), sh, am, nm in zip(_px(rc, det.geometry), det["shop"], det["amenity"], nm_col):
            room = L.SHOP_MAP.get(sh) or L.SHOP_MAP.get(am) or ("generalstore" if isinstance(sh, str) else None)
            if room and 0 <= px < W and 0 <= py < H:
                lid = lot_near(px, py)
                if lid and lid not in shop_room:
                    shop_room[lid] = room
                    if isinstance(nm, str) and " ".join(nm.split()) in _SIGNS:
                        names[lid] = " ".join(nm.split())
    bld = lay["buildings"]
    if "building:levels" in bld:
        tagged = bld[bld["building:levels"].notna()]
        for g, lv in zip(tagged.geometry, tagged["building:levels"]):
            try:
                n = int(float(str(lv).split(";")[0]))
            except ValueError:
                continue
            if not 1 <= n <= 40:
                continue
            px, py = _px(rc, [g.representative_point()])[0]
            if 0 <= px < W and 0 <= py < H:
                lid = lot_near(px, py, ) if lots[int(py), int(px)] == 0 else int(lots[int(py), int(px)])
                if lid:
                    levels[lid] = max(levels.get(lid, 0), min(n, 8))
    return shop_room, levels, names


BIG_FOOTPRINT = 1800     # m2 / tiles: an untagged footprint this large is a hall, not an apartment block


def place_footprints(rc, lay, base, bld, rng, max_levels):
    """1:1 maps: every OSM building footprint (>= 12 m2) becomes a building in its real place and shape;
    levels from building:levels (else from its size), real shops from OSM points inside it with their names,
    special buildings (mosques, schools, hospitals ...) by type. Buildings sharing a wall stand attached."""
    b = bld[bld.geometry.area >= 12]
    inner = rc.box.buffer(-2)
    b = b[b.geometry.intersects(inner)]
    if not len(b):
        return np.zeros((rc.h, rc.w), np.int32), {}
    lab, bgdf, counts = L.building_labels(rc, b, base)
    raw = L.plan_buildings(bgdf, counts, lay["pois"], max_levels)
    lab[~np.isin(lab, np.fromiter(raw, int, len(raw)))] = 0
    # attached terraces: rasterising two footprints that share a wall leaves 1-tile slits between them -
    # give such a slit to a neighbour, so the row stands wall to wall like the real street
    water = np.all(base == o.WATER, axis=-1)
    for _ in range(2):
        free = (lab == 0) & ~water
        lft, rgt = np.roll(lab, 1, 1), np.roll(lab, -1, 1)
        up_, dn_ = np.roll(lab, 1, 0), np.roll(lab, -1, 0)
        hfill = free & (lft > 0) & (rgt > 0)
        vfill = free & (up_ > 0) & (dn_ > 0) & ~hfill
        lab = np.where(hfill, lft, np.where(vfill, up_, lab))
    alive = set(np.unique(lab[lab > 0]).tolist())
    shop_room, osm_levels, shop_names = osm_lot_info(rc, lay, lab)
    lv_tag = o.tag(bgdf, "building:levels")
    cnt = np.bincount(lab.ravel())
    plans = {}
    for bid, pl in raw.items():
        if bid not in alive:
            continue
        tiles = int(cnt[bid]) if bid < len(cnt) else 0
        special = (pl["rooms"][0] in ("hall", "church") or pl["amenity"] in SPECIAL_AMENITY
                   or pl["building"] in L.LANDMARK_ROOM)
        if special:
            pl["style"] = facade(rc, bid, B.P_DEFAULT)
            pl["roof"] = roof_of(rc, bid, B.P_DEFAULT)
            plans[bid] = pl
            continue
        tagged = str(lv_tag.iloc[bid - 1]) not in ("None", "nan", "")
        h = L.h32("lv", rc.x0, bid)
        if tiles >= BIG_FOOTPRINT:               # malls, sports halls, schools: wide and low, not 8-storey slabs
            guess = 3 + h % 2
        else:
            guess = int(np.clip(round(3 + tiles / 90) + (h % 3) - 1, 2, 8))
        levels = osm_levels.get(bid) or (pl["levels"] if tagged else guess)
        levels = int(min(max_levels, max(1, levels)))
        shop = shop_room.get(bid)
        ground = shop or "livingroom"
        upper = L.HOME_ROOMS if levels > 1 else ["bedroom"]
        plans[bid] = {
            "levels": levels,
            "rooms": [ground] + [upper[(k - 1) % len(upper)] for k in range(1, levels)],
            "style": facade(rc, bid, B.P_DEFAULT),
            "roof": roof_of(rc, bid, B.P_DEFAULT),
            "floor_home": L.FLOORS_HOME[L.h32("f", rc.x0, bid) % len(L.FLOORS_HOME)],
            "floor_shop": L.FLOORS_SHOP[L.h32("g", rc.x0, bid) % len(L.FLOORS_SHOP)],
            "amenity": "", "building": "generic", "tiles": tiles, "group": bid,
        }
        if bid in shop_names:
            plans[bid]["sign"] = shop_names[bid]
    lab[~np.isin(lab, np.fromiter(plans, int, len(plans)))] = 0
    return lab, plans


OPEN_LANDUSE = {"grass", "construction", "cemetery", "recreation_ground", "railway", "village_green", "brownfield"}
INFILL_COVER = 0.33       # real footprint share around a gap for it to count as a dense block OSM left unmapped
INFILL_DEPTH = 14         # tiles (m) a filled building reaches back from the pavement


def infill_missing(rc, lay, base, veg, street, lot_concrete, cover, lab, plans, rng, max_levels):
    """1:1 maps: OSM misses some footprints inside otherwise dense blocks (Altiyol had a whole block face
    empty). Where a free street frontage sits among real buildings, fill it with attached generic lots
    the way the 1:3 block fill does - never on squares, parks, yards with trees or water."""
    land = lay.get("land")
    open_m = np.zeros((rc.h, rc.w), bool)
    if land is not None and len(land):
        sel = (o.tag(land, "place").notna() | o.tag(land, "leisure").notna()
               | o.tag(land, "amenity").notna() | o.tag(land, "landuse").isin(list(OPEN_LANDUSE)))
        if sel.any():
            open_m = o.raster_mask(rc, land[sel].geometry)
    water = np.all(base == o.WATER, axis=-1)
    ground_ok = (np.all(base == o.GRASS, axis=-1) | lot_concrete) & np.all(veg == o.VEG_NONE, axis=-1)
    near_bld = ndi.binary_dilation(lab > 0, iterations=1)
    free = ground_ok & ~street & ~water & ~open_m & ~near_bld
    dense = box_mean(cover, 25) >= INFILL_COVER
    free &= dense
    m = 4
    free[:m], free[-m:], free[:, :m], free[:, -m:] = False, False, False, False
    nid = int(lab.max()) + 1
    prof = np.full(lab.shape, B.P_CORE, np.int8)
    lots, _, _, _ = B.fill_blocks(free, street, np.ones_like(free), prof, rng, nid, depth=INFILL_DEPTH,
                                  min_block=80)
    lots[~free] = 0
    if not lots.any():
        return lab, plans
    lots = B.rectify(lots)
    lots[~free] = 0
    cnt = np.bincount(lots.ravel())
    shop_room, osm_levels, shop_names = osm_lot_info(rc, lay, lots)
    for lid in np.unique(lots[lots > 0]):
        lid = int(lid)
        if cnt[lid] < 30:                         # slivers left after rectify
            lots[lots == lid] = 0
            continue
        h = L.h32("lv", rc.x0, lid)
        levels = osm_levels.get(lid) or int(np.clip(round(3 + cnt[lid] / 90) + (h % 3) - 1, 3, 7))
        levels = int(min(max_levels, levels))
        ground = shop_room.get(lid) or (str(rng.choice(L.SHOP_ROOMS)) if rng.random() < 0.6 else "livingroom")
        upper = L.HOME_ROOMS if levels > 1 else ["bedroom"]
        plans[lid] = {
            "levels": levels,
            "rooms": [ground] + [upper[(k - 1) % len(upper)] for k in range(1, levels)],
            "style": facade(rc, lid, B.P_DEFAULT),
            "roof": roof_of(rc, lid, B.P_DEFAULT),
            "floor_home": L.FLOORS_HOME[L.h32("f", rc.x0, lid) % len(L.FLOORS_HOME)],
            "floor_shop": L.FLOORS_SHOP[L.h32("g", rc.x0, lid) % len(L.FLOORS_SHOP)],
            "amenity": "", "building": "generic", "tiles": int(cnt[lid]), "group": lid,
        }
        if lid in shop_names:
            plans[lid]["sign"] = shop_names[lid]
    lab = np.where(lots > 0, lots, lab)
    return lab, plans


def place_buildings(rc, lay, base, veg, street, lot_concrete, rng, max_levels):
    """Landmarks at their scaled footprint + generic street-front buildings by OSM density."""
    bld = lay["buildings"]
    bld = bld[o.is_area(bld)]
    cover = o.raster_mask(rc, bld.geometry) if len(bld) else np.zeros((rc.h, rc.w), bool)
    dens = box_mean(cover, 10)
    # spawn districts keep full density; elsewhere fewer street-front buildings and no infill, so the
    # whole city stays under the game's 10 MB map_meta.bin save buffer (IsoMetaGrid.save / SliceY)
    keep_g = lay.get("keep")
    if keep_g is None:
        keep = np.ones((rc.h, rc.w), bool)
    else:
        keep = o.raster_mask(rc, keep_g.geometry) if len(keep_g) else np.zeros((rc.h, rc.w), bool)
    prof = np.zeros((rc.h, rc.w), np.int8)
    dg = lay.get("districts")
    if dg is not None and len(dg):
        for pv in (B.P_CORE, B.P_TOWER, B.P_LOW):
            sel = dg[dg.prof == pv]
            if len(sel):
                prof[o.raster_mask(rc, sel.geometry)] = pv

    if rc.scale <= 1.5:                          # 1:1 - every real OSM footprint is a building of its own
        lab, plans = place_footprints(rc, lay, base, bld, rng, max_levels)
        return infill_missing(rc, lay, base, veg, street, lot_concrete, cover, lab, plans, rng, max_levels)

    # ---- landmarks ----
    S2 = rc.scale ** 2
    am, bt = o.tag(bld, "amenity"), o.tag(bld, "building")
    real_area = bld.geometry.area * S2
    lm_mask = (am.isin(SPECIAL_AMENITY) | bt.isin(list(L.LANDMARK_ROOM)) | o.tag(bld, "tourism").notna()
               | o.tag(bld, "historic").notna() | (real_area >= 800))
    inner = rc.box.buffer(-4)
    lm = bld[lm_mask & bld.geometry.centroid.within(inner)].copy()
    small = lm.geometry.area < 36
    lm.loc[small, "geometry"] = lm.geometry[small].centroid.buffer(4, cap_style="square")
    lm = lm[lm.geometry.within(inner)]
    if len(lm):
        lab, bgdf, counts = L.building_labels(rc, lm, base)
        plans = L.plan_buildings(bgdf, counts, lay["pois"], max_levels)
        lab[~np.isin(lab, np.fromiter(plans, int, len(plans)))] = 0
        lab = B.blockify(lab)                    # straight pieces instead of diagonal stair-step outlines
        alive = set(np.unique(lab[lab > 0]).tolist())
        plans = {k: v for k, v in plans.items() if k in alive}
        for bid, pl in plans.items():            # Istanbul look unless it is a mosque / church / hall
            if pl["rooms"][0] not in ("hall", "church"):
                pl["style"] = facade(rc, bid, B.P_DEFAULT)
                pl["roof"] = roof_of(rc, bid, B.P_DEFAULT)
    else:
        lab, plans = np.zeros((rc.h, rc.w), np.int32), {}

    # ---- generic fill ----
    road = street
    occ0 = lab > 0
    occ0 = occ0 | np.roll(occ0, 1, 0) | np.roll(occ0, -1, 0) | np.roll(occ0, 1, 1) | np.roll(occ0, -1, 1)
    ground_ok = (np.all(base == o.GRASS, axis=-1) & np.all(veg == o.VEG_NONE, axis=-1)) | lot_concrete
    buildable = ground_ok & (dens >= 0.04) & ~occ0 & ~street
    m = 4
    buildable[:m], buildable[-m:], buildable[:, :m], buildable[:, -m:] = False, False, False, False
    adj = np.zeros_like(road)
    adj[1:] |= road[:-1]
    adj[:-1] |= road[1:]
    adj[:, 1:] |= road[:, :-1]
    adj[:, :-1] |= road[:, 1:]
    front = buildable & adj
    ys, xs = np.nonzero(front)
    occ = lab > 0
    H, W = lab.shape
    nid = int(lab.max()) + 1

    def tier(d):
        if d >= 0.45:
            return (9, 17), (10, 19), (4, 8), 0
        if d >= 0.2:
            return (8, 14), (8, 15), (2, 5), 1
        return (7, 11), (7, 11), (1, 3), 2

    def commit(x0, y0, x1, y1, d, lv):
        nonlocal nid
        lab[y0:y1, x0:x1] = nid
        occ[y0:y1, x0:x1] = True
        levels = int(min(max_levels, rng.integers(*lv)))
        if d >= 0.2:
            ground = str(rng.choice(L.SHOP_ROOMS)) if rng.random() < 0.7 else "livingroom"
            upper = L.HOME_ROOMS
        else:
            ground, upper = "livingroom", ["bedroom", "kitchen"]
        plans[nid] = {
            "levels": levels,
            "rooms": [ground] + [upper[(k - 1) % len(upper)] for k in range(1, levels)],
            "style": facade(rc, nid, B.P_DEFAULT),
            "roof": roof_of(rc, nid, B.P_DEFAULT),
            "floor_home": L.FLOORS_HOME[L.h32("f", rc.x0, nid) % len(L.FLOORS_HOME)],
            "floor_shop": L.FLOORS_SHOP[L.h32("g", rc.x0, nid) % len(L.FLOORS_SHOP)],
            "amenity": "", "building": "generic", "tiles": (x1 - x0) * (y1 - y0),
        }
        nid += 1

    def fits(x0, y0, x1, y1, gap):
        if x0 < m or y0 < m or x1 > W - m or y1 > H - m:
            return False
        if not buildable[y0:y1, x0:x1].all():
            return False
        return not occ[max(0, y0 - gap):y1 + gap, max(0, x0 - gap):x1 + gap].any()

    # blocks: attached street-wall lots wherever real footprints fill a block (pz/blocks.py)
    free = ground_ok & ~occ0 & ~street
    free[:m], free[-m:], free[:, :m], free[:, -m:] = False, False, False, False
    lots, lot_prof, built, lot_group = B.fill_blocks(free, street, cover, prof, rng, nid, GROUP_R, keep, GROUP_R_OUT)
    # leave some lots empty (yards / gaps between buildings): lighter for the game and less wall-to-wall
    ids = np.unique(lots[lots > 0])
    if len(ids):
        lots[np.isin(lots, ids[rng.random(len(ids)) < LOT_SKIP])] = 0
    lots = B.rectify(lots)                       # straight rectangular buildings, no staircase shapes
    lot_tiles = np.bincount(lots.ravel()) if lots.any() else np.zeros(1, int)
    shop_room, osm_levels, shop_names = osm_lot_info(rc, lay, lots)
    for lid in np.unique(lots[lots > 0]):
        lid = int(lid)
        pr = lot_prof[lid]
        lv = B.PROFILE[pr][0]
        levels = int(min(max_levels, rng.integers(lv[0], lv[1])))
        if lid in osm_levels:                         # real height where OSM knows it
            levels = osm_levels[lid]
        shop = pr in (B.P_CORE, B.P_DEFAULT, B.P_TOWER) and rng.random() < 0.2
        ground = shop_room.get(lid) or (str(rng.choice(L.SHOP_ROOMS)) if shop else "livingroom")
        upper = L.HOME_ROOMS if levels > 1 else ["bedroom"]
        plans[lid] = {
            "levels": levels,
            "rooms": [ground] + [upper[(k - 1) % len(upper)] for k in range(1, levels)],
            "style": facade(rc, lid, pr),
            "roof": roof_of(rc, lid, pr),
            "floor_home": L.FLOORS_HOME[L.h32("f", rc.x0, lid) % len(L.FLOORS_HOME)],
            "floor_shop": L.FLOORS_SHOP[L.h32("g", rc.x0, lid) % len(L.FLOORS_SHOP)],
            "amenity": "", "building": "generic", "tiles": int(lot_tiles[lid]),
            "group": lot_group.get(lid, lid),
        }
        if lid in shop_names:
            plans[lid]["sign"] = shop_names[lid]
    if lots.any():
        lab[lots > 0] = lots[lots > 0]
        occ |= lots > 0
        nid = int(lots.max()) + 1
    buildable &= ~built        # the rest of a built block stays its courtyard

    # pass 1: street-front buildings, trying the rectangle left/centre/right of the start tile
    for i in rng.permutation(len(xs)):
        x, y = int(xs[i]), int(ys[i])
        if occ[y, x]:
            continue
        d = float(dens[y, x])
        if rng.random() > min(1.0, d * 3.0) * (1.0 if keep[y, x] else THIN_OUTSIDE):
            continue
        if road[y - 1, x]:
            dx, dy = 0, 1
        elif road[y + 1, x]:
            dx, dy = 0, -1
        elif road[y, x - 1]:
            dx, dy = 1, 0
        else:
            dx, dy = -1, 0
        wr, dr, lv, gap = tier(d)
        placed = False
        for attempt in range(4):
            wd = int(rng.integers(*wr)) - 2 * attempt
            dp = int(rng.integers(*dr)) - 2 * attempt
            if wd < 6 or dp < 6:
                break
            for along in (0, wd // 2, wd - 1):
                if dy:
                    x0 = x - along
                    y0 = y if dy > 0 else y - dp + 1
                    x1, y1 = x0 + wd, y0 + dp
                else:
                    y0 = y - along
                    x0 = x if dx > 0 else x - dp + 1
                    x1, y1 = x0 + dp, y0 + wd
                if fits(x0, y0, x1, y1, gap):
                    commit(x0, y0, x1, y1, d, lv)
                    placed = True
                    break
            if placed:
                break

    # pass 2: block interiors / courtyards in built-up areas (door may face a yard)
    ys2, xs2 = np.nonzero(buildable & ~occ & (dens >= 0.25) & keep & False)   # replaced by blocks
    for i in rng.permutation(len(xs2)):
        x, y = int(xs2[i]), int(ys2[i])
        if occ[y, x]:
            continue
        d = float(dens[y, x])
        wr, dr, lv, gap = tier(d)
        for attempt in range(3):
            wd = int(rng.integers(*wr)) - 2 * attempt
            dp = int(rng.integers(*dr)) - 2 * attempt
            if wd < 6 or dp < 6:
                break
            if fits(x, y, x + wd, y + dp, max(gap, 1)):
                commit(x, y, x + wd, y + dp, d, lv)
                break
    return lab, plans


def process_region(job):
    (rx, ry, rcx0, rcy0, rcw, rch, canvas_x0, canvas_ytop, scale, lay, sea, out, cell_off, max_levels, hubs) = job
    t0 = time.time()
    L.validate_sprites(_DEFS)
    rc = ScaledCanvas(canvas_x0 + rcx0 * CELL, canvas_ytop - rcy0 * CELL, rcw, rch, scale)
    rng = np.random.default_rng(L.h32("region", rx, ry))
    base, veg, street, lot_concrete, vec, gnd = raster_region(rc, lay, sea)
    lab, plans = place_buildings(rc, lay, base, veg, street, lot_concrete, rng, max_levels)
    lmc = LM.apply(rc, lay, lab, plans, base, veg, o, L, street)
    banners, ndress = SL.dress(lab, plans, lmc.overlay, (lab == 0) & ~np.all(base == o.WATER, axis=-1), _SIGNS, FA,
                               L.h32('sl', rx, ry))
    if lmc.done:
        print(f"  region {rx},{ry}: landmarks {', '.join(lmc.done)}", flush=True)
    if DEBUG_DIR:
        dbg = base.copy()
        dbg[np.all(veg == o.VEG_DENSE, axis=-1)] = (30, 100, 30)
        dbg[lab > 0] = (150, 60, 50)
        wW, wN, *_ = L.wall_edges(lab)
        dbg[wW | wN] = (40, 20, 20)
        Image.fromarray(dbg).save(Path(DEBUG_DIR) / f"region_{rx}_{ry}.png")
    lvl = L.levels_grid(lab, plans) if plans else np.zeros(lab.shape, np.int16)
    doors = L.choose_doors(lab, base) if plans else {}
    stairs = L.choose_stairs(lab, plans, doors) if plans else {}
    pieces, holes = L.stair_tiles(stairs, plans)
    parts = IN.partition(lab, plans, stairs, set(L.SHOP_ROOMS) | set(L.SHOP_MAP.values()), L.h32('in', rx, ry))
    blocked = lab > 0
    for (x, y, d) in doors.values():
        blocked[max(0, y - 2):y + 2, max(0, x - 2):x + 2] = True
    marks = gnd["marks"] | ST.furniture(gnd["road"], gnd["walk"] & (lab == 0), blocked, rng,
                                         grass=(base == o.GRASS).all(-1) & (lab == 0))
    det = lay.get("details")
    if det is not None and len(det):
        sel = det[(det["kind"] == "tree") | ((det["amenity"] == "bench") & ("furniture" not in lay))]
        pts = [("tree" if k == "tree" else "bench", px, py)
               for k, (px, py) in zip(sel["kind"], _px(rc, sel.geometry))]
        ST.osm_points(marks, pts, gnd["road"], gnd["walk"] & (lab == 0),
                      (base == o.GRASS).all(-1) & (lab == 0), blocked)
    marks[lmc.quiet] = 0
    if lay.get("furniture") is not None:
        busy = blocked | ((marks & ~np.uint16(ST.LINE_N | ST.LINE_W | ST.CURB_S | ST.CURB_E)) > 0)
        nf = UR.furnish(rc, lay, lab, base, veg, gnd, o, L, lmc.overlay, lmc.ground, lmc.quiet, rng, busy)
        if nf:
            print(f"  region {rx},{ry}: furniture " + ", ".join(f"{k} {v}" for k, v in sorted(nf.items())), flush=True)
    ngoods = SL.goods(lab, plans, doors, lmc.overlay, gnd["walk"] & (lab == 0), L.h32('gd', rx, ry))
    ngoods["dukkan_esya"] = SF.furnish(lab, plans, doors, stairs, lmc.overlay, _DEFS, L.h32('fit', rx, ry))
    print(f"  region {rx},{ry}: streets " + ", ".join(f"{k} {v}" for k, v in {**ndress, **ngoods}.items() if v), flush=True)
    signs = {}
    named = {b: p["sign"] for b, p in plans.items() if p.get("sign")}
    if named:
        signs = SG.place(lab, named, _SIGNS, doors, (lab == 0) & (gnd["walk"] | gnd["road"]), lmc.overlay, banners)
    hubs_px = [(hx - rcx0 * CELL, hy - rcy0 * CELL) for hx, hy in hubs]
    for cy in range(rch):
        for cx in range(rcw):
            wx, wy = rcx0 + cx + cell_off[0], rcy0 + cy + cell_off[1]
            sq, rooms, bld = L.render_cell(cx, cy, lab, lvl, base, veg, plans, doors, pieces, holes, marks, signs,
                                              lmc.ground, lmc.overlay, parts)
            dens = L.zombie_density(lab[cy * CELL:(cy + 1) * CELL, cx * CELL:(cx + 1) * CELL],
                                    base[cy * CELL:(cy + 1) * CELL, cx * CELL:(cx + 1) * CELL],
                                    hubs_px, cx * CELL, cy * CELL)
            L.write_sources(out, wx, wy, sq, rooms, bld, dens)
    # spawn candidates: inside tile next to each door (absolute world tiles)
    cands = []
    for bid, (x, y, d) in doors.items():
        ix, iy = (x, y) if lab[y, x] == bid else ((x - 1, y) if d == "W" else (x, y - 1))
        cands.append((int(ix + rcx0 * CELL + cell_off[0] * CELL), int(iy + rcy0 * CELL + cell_off[1] * CELL),
                      plans[bid]["amenity"], plans[bid]["rooms"][0]))
    # ---- in-game world map features (absolute game tiles) ----
    tw = WM.ToWorld(canvas_x0, canvas_ytop, cell_off, CELL)
    x0w, y0w = (rcx0 + cell_off[0]) * CELL, (rcy0 + cell_off[1]) * CELL
    core = box(x0w, y0w, x0w + rcw * CELL, y0w + rch * CELL)

    def U(geoms):
        geoms = [g for g in geoms if g is not None and not g.is_empty]
        return tw.geom(shapely.union_all(geoms)) if geoms else None

    feats = [((("water", "river"),), U(vec["water"])), ((("natural", "forest"),), U(vec["forest"])),
             ((("highway", "trail"),), U(vec["trail"])), ((("railway", "*"),), U(vec["rail"]))]
    # roads one polygon per OSM way (not unioned): a unioned street network is one huge polygon full of
    # holes, which the game's map renderer cannot draw (index buffer overflow -> GPU driver crash)
    for c in ("tertiary", "secondary", "primary"):
        for g in vec["roads"][c]:
            if g is not None and not g.is_empty:
                feats.append(((("highway", c),), tw.geom(g.simplify(0.5))))
    if plans:
        types = sorted({WM.building_type(p) for p in plans.values()})
        lut = np.zeros(int(lab.max()) + 1, np.int16)
        for bid, pl in plans.items():
            lut[bid] = types.index(WM.building_type(pl)) + 1
        tgrid = lut[lab]
        for k, t in enumerate(types, 1):
            feats.append(((("building", t),), WM.rect_union(tgrid == k, x0w, y0w, L.rects_of)))
    map_cells = WM.cell_features(feats, core)
    streets = WM.streets_from_lines([(n, wd, tw.geom(g)) for n, wd, g in vec["named"]], core)

    prev = base.copy()
    prev[np.all(veg == o.VEG_DENSE, axis=-1)] = (30, 100, 30)
    prev[lab > 0] = (150, 60, 50)
    prev = np.asarray(Image.fromarray(prev).resize((max(1, rc.w // 8), max(1, rc.h // 8)), Image.NEAREST))
    return dict(rx=rx, ry=ry, cands=cands, preview=prev, n_bld=len(plans), secs=time.time() - t0,
                map_cells=dict(map_cells), streets=streets)


_DEFS = None
DEBUG_DIR = None
_SIGNS = {}


def _init(defs, debug_dir=None, signs_reg=None):
    global _DEFS, DEBUG_DIR, _SIGNS
    _DEFS, DEBUG_DIR, _SIGNS = defs, debug_dir, signs_reg or {}


# ------------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Whole-city Istanbul for PZ Build 42 at reduced scale")
    ap.add_argument("--pbf", type=Path, default=HERE / "data" / "turkey-latest.osm.pbf")
    ap.add_argument("--bbox", nargs=4, type=float, default=DEFAULT_BBOX, metavar=("W", "S", "E", "N"))
    ap.add_argument("--scale", type=float, default=3.0)
    ap.add_argument("--region", type=int, default=8, help="region size in cells per worker job")
    ap.add_argument("--workers", type=int, default=max(1, (mp.cpu_count() or 4) - 2))
    ap.add_argument("--max-levels", type=int, default=5)
    ap.add_argument("--cell-offset", nargs=2, type=int, default=(100, 5),
                    help="world cell of the NW corner; default sits east of vanilla Kentucky (cells 0-77)")
    ap.add_argument("--out", type=Path, default=HERE / "build_city")
    ap.add_argument("--mods-dir", type=Path, default=Path.home() / "Zomboid" / "mods")
    ap.add_argument("--no-install", action="store_true")
    ap.add_argument("--skip-compile", action="store_true")
    ap.add_argument("--debug-dir", type=Path, help="save full-resolution region previews here")
    ap.add_argument("--districts", help="comma separated district names for the spawn list (default: all)")
    ap.add_argument("--patch-bbox", nargs=4, type=float, metavar=("W", "S", "E", "N"),
                    help="rebuild only the regions touching this area (same canvas as the full city), compile "
                         "them and copy the cells into --patch-into and the installed mod; map files untouched")
    ap.add_argument("--patch-into", type=Path, help="full build to update in --patch-bbox mode (e.g. build_city2)")
    ap.add_argument("--sign-districts", default="Kadıköy",
                    help="comma separated districts whose OSM-named shops get real signs ('' = none)")
    ap.add_argument("--map-id", help="mod / map id (default pz_lots.MAP_ID, Istanbul_1to3); e.g. Kadikoy_1to1")
    ap.add_argument("--title", help="map title (default 'Istanbul 1:<scale>')")
    args = ap.parse_args(argv)
    if args.map_id:
        L.MAP_ID = args.map_id

    defs = tiledefs.load()
    L.validate_sprites(defs)
    canvas = full_canvas(args.bbox, args.scale)
    import os
    os.environ["IST_CANVAS"] = ",".join(str(v) for v in (*args.bbox, args.scale))   # pz/trams.py tile grid
    LM.set_scale(args.scale)                   # landmarks were imported before IST_CANVAS was set
    if not args.patch_bbox:                      # what install_build.py needs to install this build later
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "build.json").write_text(json.dumps({
            "map_id": L.MAP_ID, "title": args.title or f"Istanbul 1:{args.scale:g}", "scale": args.scale,
            "bbox": list(args.bbox), "cells": [canvas.cells_w, canvas.cells_h],
            "cell_offset": list(args.cell_offset)}, ensure_ascii=False, indent=1), encoding="utf-8")
    o.log(f"1:{args.scale:g} canvas: {canvas.cells_w} x {canvas.cells_h} cells = "
          f"{canvas.cells_w * canvas.cells_h} cells ({canvas.w} x {canvas.h} tiles)")

    # ---- data ----
    margin = 0.01
    w, s, e, n = args.bbox
    cache = args.out / "osm" / ("_".join(f"{v:.3f}" for v in args.bbox))
    lay = osm_local.extract(args.pbf, (w - margin, s - margin, e + margin, n + margin), cache)
    lay["details"] = osm_local.extract_details(args.pbf, (w - margin, s - margin, e + margin, n + margin), cache)
    lay["furniture"] = osm_local.extract_furniture(args.pbf, (w - margin, s - margin, e + margin, n + margin), cache)
    # real shop signs: a fixed slot per name (before scaling, in UTM)
    signs_reg = {}
    if args.sign_districts:
        want_s = {x.strip().casefold() for x in args.sign_districts.split(",")}
        adm_s = osm_local.extract_admin(args.pbf, (w - margin, s - margin, e + margin, n + margin),
                                        args.out / "osm" / "admin")["admin"]
        area = adm_s[(adm_s.admin_level == 6) & adm_s.name.str.casefold().isin(want_s)]
        if len(area):
            signs_reg = SG.build_registry(lay["details"], shapely.union_all(area.geometry.values),
                                          extra_within=LM.centres_utm(o))
        o.log(f"  shop signs: {len(signs_reg):,} names in {args.sign_districts}")
    for k in lay:
        lay[k] = lay[k].set_geometry(lay[k].geometry.scale(1 / args.scale, 1 / args.scale, origin=(0, 0)))
        o.log(f"  {k}: {len(lay[k]):,}")
    if args.districts:
        want = {x.strip().casefold() for x in args.districts.split(",")}
        adm0 = osm_local.extract_admin(args.pbf, (w - margin, s - margin, e + margin, n + margin),
                                       args.out / "osm" / "admin")["admin"]
        keep = adm0[(adm0.admin_level == 6) & adm0.name.str.casefold().isin(want)].copy()
        keep = keep.set_geometry(keep.geometry.scale(1 / args.scale, 1 / args.scale, origin=(0, 0)))
        lay["keep"] = keep[["name", "geometry"]].reset_index(drop=True)
        o.log(f"  full-density districts: {len(keep)}")
    adm_all = osm_local.extract_admin(args.pbf, (w - margin, s - margin, e + margin, n + margin),
                                      args.out / "osm" / "admin")["admin"]
    dist_all = adm_all[adm_all.admin_level == 6][["name", "geometry"]].copy()
    dist_all["prof"] = [B.profile_of(nm) for nm in dist_all.name]
    lay["districts"] = dist_all.set_geometry(dist_all.geometry.scale(1 / args.scale, 1 / args.scale,
                                                                      origin=(0, 0))).reset_index(drop=True)
    o.log("Global sea polygons from coastline ...")
    sea = o.sea_polygons(lay["coast"], canvas)
    sea_union = shapely.union_all(sea) if sea else shapely.Polygon()

    lots = args.out / "lots"
    if lots.exists():
        shutil.rmtree(lots)
    lots.mkdir(parents=True)
    if args.debug_dir:
        args.debug_dir.mkdir(parents=True, exist_ok=True)

    hubs = [canvas.latlon_to_px(*ll) for ll in HUBS.values()]
    R = args.region
    jobs = []
    sidx = {k: v.sindex for k, v in lay.items()}
    for ry in range(math.ceil(canvas.cells_h / R)):
        for rx in range(math.ceil(canvas.cells_w / R)):
            rcx0, rcy0 = rx * R, ry * R
            rcw, rch = min(R, canvas.cells_w - rcx0), min(R, canvas.cells_h - rcy0)
            x0 = canvas.x0 + rcx0 * CELL
            yt = canvas.y_top - rcy0 * CELL
            rbox = box(x0 - 30, yt - rch * CELL - 30, x0 + rcw * CELL + 30, yt + 30)
            sub = {k: lay[k].iloc[sidx[k].query(rbox, predicate="intersects")] for k in lay}
            rsea = [g for g in o.iter_polys(sea_union.intersection(rbox))] if not sea_union.is_empty else []
            jobs.append((rx, ry, rcx0, rcy0, rcw, rch, canvas.x0, canvas.y_top, args.scale, sub, rsea,
                         lots, tuple(args.cell_offset), args.max_levels, hubs))
    if args.patch_bbox:
        pw_, ps_, pe_, pn_ = args.patch_bbox
        (ax, ay), (bx, by) = canvas.latlon_to_px(pn_, pw_), canvas.latlon_to_px(ps_, pe_)
        cx0, cy0, cx1, cy1 = ax // CELL, ay // CELL, bx // CELL, by // CELL
        jobs = [j for j in jobs if j[2] <= cx1 and j[2] + j[4] > cx0 and j[3] <= cy1 and j[3] + j[5] > cy0]
        o.log(f"patch mode: cells x {cx0}..{cx1}, y {cy0}..{cy1}")
    o.log(f"{len(jobs)} regions on {args.workers} workers ...")

    map_cells, streets = {}, []
    cands, previews, t0 = [], {}, time.time()
    with mp.get_context("spawn").Pool(args.workers, initializer=_init,
                                         initargs=(defs, str(args.debug_dir) if args.debug_dir else None, signs_reg)) as pool:
        for k, r in enumerate(pool.imap_unordered(process_region, jobs), 1):
            cands += r["cands"]
            previews[(r["rx"], r["ry"])] = r["preview"]
            for key, fl in r["map_cells"].items():
                map_cells.setdefault(key, []).extend(fl)
            streets += r["streets"]
            el = time.time() - t0
            o.log(f"  region {r['rx']},{r['ry']} done ({r['n_bld']} buildings, {r['secs']:.0f}s) "
                  f"[{k}/{len(jobs)}, eta {el / k * (len(jobs) - k) / 60:.0f} min]")

    # preview mosaic
    pw, ph = canvas.w // 8, canvas.h // 8
    mosaic = np.zeros((ph, pw, 3), np.uint8)
    for (rx, ry), p in previews.items():
        y0, x0 = ry * R * CELL // 8, rx * R * CELL // 8
        mosaic[y0:y0 + p.shape[0], x0:x0 + p.shape[1]] = p[:ph - y0, :pw - x0]
    Image.fromarray(mosaic).save(lots / "preview.png")

    # map_meta.bin budget: the game saves every room (10 B) and building (23 B) of the world into one fixed
    # 10 MB buffer; measured in game: 9.96 MB for 488k rooms + 133k buildings, i.e. ~1.25x this estimate
    nr = nb = 0
    for f in lots.glob("*.lotheader.source"):
        t = f.read_text(encoding="utf-8")
        nr += int(re.search(r"^rooms = (\d+)", t, re.M).group(1))
        nb += int(re.search(r"^buildings = (\d+)", t, re.M).group(1))
    meta = 1.25 * (nr * 10 + nb * 23) / 1e6
    o.log(f"map_meta.bin estimate: {meta:.2f} MB ({nr:,} rooms, {nb:,} buildings; game limit 10.49 MB)")
    if meta > 9.0 and not args.skip_compile:
        raise SystemExit("map_meta.bin estimate over 9.0 MB: saves would overflow. Thin more buildings.")
    sign_dir = (args.patch_into or args.out) / "signs"
    placed = SG.used_sprites(lots, *([args.patch_into / "lots"] if args.patch_into else []))
    nfr, npg = SG.build_assets(signs_reg, sign_dir, extra=LM.assets(), placed=placed)
    import modelpack as MP
    nmod, nbind = MP.build(sign_dir, LM.OBJ_MODELS, LM.disabled)
    o.log(f"Viewpoint model pack: {nmod} models, {nbind} sprites bound")
    o.log(f"Custom tile assets (signs + landmarks): {nfr:,} tiles on {npg} atlas pages -> {sign_dir}")
    if not args.skip_compile:
        src = str(lots.resolve())
        L.run_worlded(f"--check-lot-sources={src}")
        L.run_worlded(f"--import-lot-sources={src}")          # binaries first: nav rebuild needs them
        tdefs = [f"--source-tiledef={tiledefs.GAME_MEDIA}"]
        if (sign_dir / (SG.TILEDEF_NAME + '.tiles.txt')).exists():
            tdefs.append(f"--source-tiledef={(sign_dir / (SG.TILEDEF_NAME + '.tiles.txt')).resolve()}")
        L.run_worlded(f"--rebuild-lot-source-navigation={src}", *tdefs)

    if args.patch_bbox:
        if args.skip_compile:
            return
        dests = [d for d in (args.patch_into / "lots" if args.patch_into else None,
                             None if args.no_install else args.mods_dir / L.MAP_ID / "common" / "media" / "maps" / L.MAP_ID)
                 if d is not None]
        n = 0
        for f in lots.iterdir():
            if f.suffix in (".lotheader", ".lotpack") or (f.name.startswith("chunkdata_") and f.suffix == ".bin"):
                for d in dests:
                    if d.exists():
                        shutil.copy2(f, d / f.name)
                n += 1
        for f in lots.glob("*.source"):
            if args.patch_into:
                shutil.copy2(f, args.patch_into / "lots" / f.name)
        o.log(f"Patched {n} compiled files into: {', '.join(str(d) for d in dests)}")
        return

    # spawns: nearest candidate buildings to well-known anchors
    cdf = pd.DataFrame(cands, columns=["x", "y", "amenity", "room"])
    ox, oy = args.cell_offset[0] * CELL, args.cell_offset[1] * CELL

    def near(lat, lon, n=2, amen=None):
        px, py = canvas.latlon_to_px(lat, lon)
        df = cdf if amen is None else cdf[cdf.amenity == amen]
        if df.empty:
            return []
        d = (df.x - ox - px) ** 2 + (df.y - oy - py) ** 2
        return [(int(r.x), int(r.y), f"{r.room}") for r in df.loc[d.nsmallest(n).index].itertuples()]

    spawns = {"unemployed": [], "policeofficer": [], "doctor": [], "nurse": []}
    for name, ll in HOMES.items():
        spawns["unemployed"] += [(x, y, f"{c} near {name}") for x, y, c in near(*ll)]
    for name, ll in list(HUBS.items())[:4]:
        spawns["policeofficer"] += near(*ll, n=1, amen="police")
        spawns["doctor"] += near(*ll, n=1, amen="hospital")
    spawns["policeofficer"] = list(dict.fromkeys(spawns["policeofficer"])) or spawns["unemployed"][:4]
    spawns["doctor"] = list(dict.fromkeys(spawns["doctor"])) or spawns["unemployed"][:4]
    spawns["nurse"] = spawns["doctor"]
    (args.out / "spawns.json").write_text(json.dumps(spawns, indent=1), encoding="utf-8")
    o.log(f"Spawns: { {k: len(v) for k, v in spawns.items()} }, buildings total {len(cands):,}")

    # ---- in-game map: world map, street names, place labels, district spawn list ----
    import pickle
    (args.out / "map_cells_raw.pkl").write_bytes(pickle.dumps(map_cells))   # re-optimise without re-rasterising
    map_cells = WM.optimize_cells(map_cells)
    streets = WM.filter_streets(streets)
    o.log(f"World map: {sum(len(v) for v in map_cells.values()):,} features in {len(map_cells):,} map cells, "
          f"{len(streets):,} named streets")
    extra = args.out / "mapfiles"
    if extra.exists():
        shutil.rmtree(extra)
    (extra / "lua_shared").mkdir(parents=True)
    (extra / "lua_client").mkdir(parents=True)
    WM.write_worldmap_xml(extra / "worldmap.xml", map_cells)
    WM.write_worldmap_bin(extra / "worldmap.xml.bin", map_cells)
    WM.write_streets_xml(extra / WM.STREETS_FILE, streets)

    adm = osm_local.extract_admin(args.pbf, (w - margin, s - margin, e + margin, n + margin), args.out / "osm" / "admin")
    tw = WM.ToWorld(canvas.x0, canvas.y_top, args.cell_offset, CELL)
    admin = adm["admin"].copy()
    admin["geometry"] = [tw.geom(g) for g in admin.geometry.scale(1 / args.scale, 1 / args.scale, origin=(0, 0))]
    world_box = box(args.cell_offset[0] * CELL, args.cell_offset[1] * CELL,
                    args.cell_offset[0] * CELL + canvas.w, args.cell_offset[1] * CELL + canvas.h)
    admin = admin[admin.geometry.representative_point().within(world_box)]
    places = adm["places"].copy()
    places["geometry"] = [tw.geom(g) for g in places.geometry.scale(1 / args.scale, 1 / args.scale, origin=(0, 0))]
    places = places[places.geometry.within(world_box)]

    labels = []
    for r in admin[admin.admin_level == 6].itertuples():
        pt = r.geometry.representative_point()
        labels.append((r.name.replace("i", "İ").replace("ı", "I").upper(), "text-town", pt.x, pt.y, 1.5, 0.0, 0.0))
    small = admin[admin.admin_level == 8]
    for r in small.itertuples():
        pt = r.geometry.representative_point()
        labels.append((r.name, "text-place", pt.x, pt.y, 0.8, 0.0, 14.0))
    if small.empty:
        for r in places[places.place.isin(["suburb", "quarter", "neighbourhood"])].itertuples():
            labels.append((r.name, "text-place", r.geometry.x, r.geometry.y, 0.8, 0.0, 14.0))
    for r in places[places.place == "island"].itertuples():
        labels.append((r.name, "text-place", r.geometry.x, r.geometry.y, 1.0, 0.0, 0.0))
    for text, lat, lon, layer, sc, rot in WM.WATER_LABELS:
        px, py = canvas.latlon_to_px(lat, lon)
        if canvas.inside(px, py):
            labels.append((text, layer, px + args.cell_offset[0] * CELL, py + args.cell_offset[1] * CELL, sc, rot, 0.0))
    translations = {}
    WM.write_annotations(extra / "worldmap-annotations.lua", labels, translations)

    # spawn list: one entry per district (ilce), points = doors of buildings inside it
    cgdf = gpd.GeoDataFrame(cdf, geometry=gpd.points_from_xy(cdf.x, cdf.y))
    dist = admin[admin.admin_level == 6][["name", "geometry"]].reset_index(drop=True)
    dist = gpd.GeoDataFrame(dist, geometry="geometry").set_crs(None, allow_override=True)  # game tiles, no CRS
    j = gpd.sjoin(cgdf, gpd.GeoDataFrame(dist, geometry="geometry"), predicate="within", how="inner")
    only = [x.strip().casefold() for x in args.districts.split(",")] if args.districts else None
    regions = []
    rng = np.random.default_rng(7)
    for name, g in sorted(j.groupby("name"), key=lambda kv: kv[0]):
        if only is not None and name.casefold() not in only:
            continue
        homes = g[~g.amenity.isin(["police", "hospital", "clinic"])]
        pick = lambda df, k: [(int(r.x), int(r.y)) for r in df.iloc[rng.permutation(len(df))[:k]].itertuples()]
        pts = {"unemployed": pick(homes, 12)}
        pts["policeofficer"] = pick(g[g.amenity == "police"], 4) or pts["unemployed"][:4]
        pts["doctor"] = pick(g[g.amenity.isin(["hospital", "clinic"])], 4) or pts["unemployed"][:4]
        pts["nurse"] = pts["doctor"]
        if not pts["unemployed"]:
            continue
        c = dist[dist.name == name].geometry.iloc[0].representative_point()
        regions.append({"name": name, "zoomX": int(c.x), "zoomY": int(c.y), "points": pts})
    title = args.title or f"Istanbul 1:{args.scale:g}"
    titles = WM.write_spawn_folders(extra / "spawns", regions, L.MAP_ID, title)
    titles[L.MAP_ID] = {"title": args.title or f"İstanbul 1:{args.scale:g}",
                        "description": f"İstanbul, OpenStreetMap verisinden 1:{args.scale:g} ölçekte. "
                                       "Harita verisi (c) OpenStreetMap katkıcıları, ODbL."}
    WM.write_translations_v2(extra / "lua_shared", translations, titles)
    WM.write_client_lua(extra / "lua_client" / "IstanbulMap.lua", L.MAP_ID)
    o.log(f"Map labels: {len(labels)}, spawn districts: {len(regions)} ({', '.join(r['name'] for r in regions)})")

    if not args.no_install and not args.skip_compile:
        m = L.write_mod(args.mods_dir, lots, canvas, spawns, args.cell_offset, title=title,
                        extra_dir=extra)
        o.log(f"Installed mod -> {m}")


if __name__ == "__main__":
    main()
