#!/usr/bin/env python3
"""
osm_to_pz.py - OpenStreetMap -> Project Zomboid WorldEd raster pipeline
Target: 1:1 scale central Istanbul (Historic Peninsula + Beyoglu + Kadikoy waterfront).

Outputs (in --out, default ./build):
    base_map.png        W x H px, 24-bit RGB, exact WorldEd palette colours, no anti-aliasing
    veg_map.png         W x H px, 24-bit RGB vegetation mask
    preview.png         downscaled composite for a quick visual check
    buildings.csv       per-building placement data (cell, local offset, rotation, facing, template pool)
    buildings_mask.png  1-bit footprint overlay to load as a WorldEd/TileZed reference layer
    spawnpoints.lua     generated from real OSM police/hospital positions + residential anchors
    landmarks.json      tile/cell coordinates of transit hubs (for objects.lua / zombie intensity zones)
    manifest.json       canvas origin (UTM), bbox, cell grid - keep this so later scripts line up

Projection: UTM zone 35N (EPSG:32635). Web Mercator (EPSG:3857) is NOT used, because at
latitude 41 deg its scale factor is ~1/cos(41) = 1.33, i.e. 1 "metre" would be 0.75 m on the ground.
UTM 35N scale error over Istanbul is < 0.01 %, so 1 px = 1 tile = 1 m holds.

Pixel (0, 0) is the north-west corner of the canvas. +x = east, +y = south (PZ convention).

Requires: python >= 3.10, osmnx >= 1.9 (2.x preferred), geopandas >= 0.14, shapely >= 2.0,
          pyproj, numpy, pandas, pillow
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import shapely
from PIL import Image, ImageDraw
from pyproj import Transformer
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

Image.MAX_IMAGE_PIXELS = None  # 9000x6000 trips Pillow's decompression-bomb guard otherwise

# --------------------------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------------------------
CELL = 300                 # tiles per cell edge
UTM_EPSG = 32635           # WGS 84 / UTM zone 35N
WGS_EPSG = 4326

# Default canvas: 30 x 20 cells centred so that Haseki/Capa (west), Taksim (north),
# Kadikoy Rihtim (south-east) and Eminonu / Golden Horn all fall inside.
DEFAULT_CENTER = (41.0125, 28.9850)   # lat, lon
DEFAULT_CELLS = (30, 20)

# Base layer palette (must match rules.txt exactly)
WATER    = (0, 138, 255)
ASPHALT  = (100, 100, 100)
CONCRETE = (150, 150, 150)
DIRT     = (120, 90, 60)
GRASS    = (90, 160, 60)
BASE_PALETTE = {WATER, ASPHALT, CONCRETE, DIRT, GRASS}

# Vegetation palette
VEG_NONE  = (0, 0, 0)
VEG_LIGHT = (100, 255, 0)
VEG_DENSE = (0, 150, 0)
VEG_PALETTE = {VEG_NONE, VEG_LIGHT, VEG_DENSE}

# Carriageway width (m) per highway class, used when no usable `lanes` tag exists.
ROAD_WIDTH = {
    "motorway": 14, "motorway_link": 7,
    "trunk": 12, "trunk_link": 6,
    "primary": 8, "primary_link": 5,
    "secondary": 7, "secondary_link": 5,
    "tertiary": 6, "tertiary_link": 4,
    "unclassified": 4, "residential": 4, "living_street": 4,
    "service": 3,
}
# Extra sidewalk band (m, each side) drawn as concrete under urban roads.
SIDEWALK_WIDTH = {
    "trunk": 2.0, "primary": 2.5, "secondary": 2.0, "tertiary": 2.0,
    "unclassified": 1.5, "residential": 1.5, "living_street": 1.0,
}
WALKWAY_WIDTH = {"pedestrian": 4, "footway": 2}
LANE_WIDTH = 3.25
RAIL_WIDTH = 6

# Building -> template pool
SPECIAL_AMENITY = {"police", "hospital", "pharmacy", "clinic", "fire_station"}
LANDMARK_BUILDING = {"mosque", "church", "synagogue", "cathedral", "palace", "castle",
                     "train_station", "transportation", "government", "public"}

# Approximate anchors (lat, lon). Spawn points are snapped to the nearest walkable pixel,
# so a few tens of metres of error here does not matter.
TRANSIT_HUBS = {
    "eminonu_square":   (41.0170, 28.9730),
    "taksim_square":    (41.0369, 28.9850),
    "istiklal_mid":     (41.0335, 28.9780),
    "karakoy":          (41.0225, 28.9770),
    "sultanahmet":      (41.0055, 28.9768),
    "kadikoy_rihtim":   (40.9925, 29.0230),
    "uskudar_square":   (41.0265, 29.0155),
}
RESIDENTIAL_ANCHORS = {
    "fatih_center":     (41.0195, 28.9497),
    "balat":            (41.0290, 28.9480),
    "kumkapi":          (41.0040, 28.9650),
    "cihangir":         (41.0318, 28.9830),
    "kadikoy_moda":     (40.9870, 29.0270),
    "kadikoy_bahariye": (40.9895, 29.0290),
}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --------------------------------------------------------------------------------------------
# Canvas / projection
# --------------------------------------------------------------------------------------------
class Canvas:
    """Maps UTM metres to pixel/tile coordinates. 1 m == 1 px."""

    def __init__(self, x0: float, y_top: float, cells_w: int, cells_h: int):
        self.x0 = math.floor(x0)
        self.y_top = math.ceil(y_top)
        self.cells_w, self.cells_h = cells_w, cells_h
        self.w, self.h = cells_w * CELL, cells_h * CELL
        self.box = box(self.x0, self.y_top - self.h, self.x0 + self.w, self.y_top)
        self.to_wgs = Transformer.from_crs(UTM_EPSG, WGS_EPSG, always_xy=True)
        self.to_utm = Transformer.from_crs(WGS_EPSG, UTM_EPSG, always_xy=True)

    @classmethod
    def from_center(cls, lat, lon, cells_w, cells_h):
        t = Transformer.from_crs(WGS_EPSG, UTM_EPSG, always_xy=True)
        cx, cy = t.transform(lon, lat)
        w, h = cells_w * CELL, cells_h * CELL
        return cls(cx - w / 2, cy + h / 2, cells_w, cells_h)

    @classmethod
    def from_bbox(cls, min_lat, min_lon, max_lat, max_lon):
        t = Transformer.from_crs(WGS_EPSG, UTM_EPSG, always_xy=True)
        xs, ys = t.transform([min_lon, max_lon, min_lon, max_lon], [min_lat, min_lat, max_lat, max_lat])
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
        cells_w = math.ceil((maxx - minx) / CELL)
        cells_h = math.ceil((maxy - miny) / CELL)
        # centre the whole-cell canvas on the requested bbox
        cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
        return cls(cx - cells_w * CELL / 2, cy + cells_h * CELL / 2, cells_w, cells_h)

    def query_bbox_wgs(self, margin_m: float = 250):
        """(west, south, east, north) covering the canvas plus a margin."""
        b = self.box.buffer(margin_m, join_style="mitre")
        minx, miny, maxx, maxy = b.bounds
        lons, lats = self.to_wgs.transform([minx, maxx, minx, maxx], [miny, miny, maxy, maxy])
        return min(lons), min(lats), max(lons), max(lats)

    def latlon_to_px(self, lat, lon):
        x, y = self.to_utm.transform(lon, lat)
        return self.utm_to_px(x, y)

    def utm_to_px(self, x, y):
        return int(math.floor(x - self.x0)), int(math.floor(self.y_top - y))

    def inside(self, px, py):
        return 0 <= px < self.w and 0 <= py < self.h

    def ring_px(self, coords):
        x0, yt = self.x0, self.y_top
        return [(x - x0, yt - y) for x, y, *_ in coords]


# --------------------------------------------------------------------------------------------
# OSM fetching
# --------------------------------------------------------------------------------------------
OSMNX_MAJOR = int(ox.__version__.split(".")[0])
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api",
    "https://overpass.private.coffee/api",
    "https://overpass.kumi.systems/api",
]


def configure_osmnx(cache_dir: Path):
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(cache_dir)
    ox.settings.log_console = False
    for attr in ("requests_timeout", "timeout"):      # 2.x / 1.x names
        if hasattr(ox.settings, attr):
            setattr(ox.settings, attr, 900)


def fetch(bbox_wgs, tags: dict, label: str) -> gpd.GeoDataFrame:
    """Query Overpass via osmnx and return a GeoDataFrame in UTM 35N (empty if nothing found)."""
    west, south, east, north = bbox_wgs
    log(f"Overpass: {label} ...")
    attempts = 3 * len(OVERPASS_ENDPOINTS)
    for attempt in range(attempts):
        endpoint = OVERPASS_ENDPOINTS[attempt % len(OVERPASS_ENDPOINTS)]
        ox.settings.overpass_url = endpoint
        # only the main server exposes a reliable /status endpoint for osmnx's rate limiter
        ox.settings.overpass_rate_limit = endpoint == OVERPASS_ENDPOINTS[0]
        try:
            if OSMNX_MAJOR >= 2:
                gdf = ox.features_from_bbox(bbox=(west, south, east, north), tags=tags)
            else:
                gdf = ox.features_from_bbox(north, south, east, west, tags=tags)
            break
        except Exception as exc:  # osmnx raises InsufficientResponseError on empty results
            if "Insufficient" in type(exc).__name__:
                log(f"  {label}: no features")
                return gpd.GeoDataFrame(geometry=[], crs=UTM_EPSG)
            if attempt == attempts - 1:
                raise
            wait = min(15 * 2 ** (attempt // len(OVERPASS_ENDPOINTS)), 120)
            first_line = str(exc).strip().splitlines()[0][:120] if str(exc).strip() else type(exc).__name__
            log(f"  {endpoint} failed ({first_line}); retrying on next mirror in {wait}s")
            time.sleep(wait)
    gdf = gdf.reset_index()
    el = "element" if "element" in gdf.columns else "element_type"
    oid = "id" if "id" in gdf.columns else "osmid"
    gdf["osm_ref"] = gdf[el].astype(str) + "/" + gdf[oid].astype(str)
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty].to_crs(UTM_EPSG)
    log(f"  {label}: {len(gdf)} features")
    return gdf


def tag(gdf: gpd.GeoDataFrame, key: str) -> pd.Series:
    if key in gdf.columns:
        return gdf[key].astype("object").where(gdf[key].notna(), None)
    return pd.Series([None] * len(gdf), index=gdf.index, dtype="object")


def is_area(gdf):
    return gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])


def is_line(gdf):
    return gdf.geometry.geom_type.isin(["LineString", "MultiLineString"])


def not_underground(gdf) -> pd.Series:
    """Drop tunnels (Marmaray, Avrasya, Kabatas funicular...), culverts and indoor ways."""
    tunnel = tag(gdf, "tunnel")
    indoor = tag(gdf, "indoor")
    ok_tunnel = tunnel.isna() | tunnel.isin(["no", "building_passage"])
    ok_indoor = indoor.isna() | (indoor == "no")
    return ok_tunnel & ok_indoor


# --------------------------------------------------------------------------------------------
# Rasterisation helpers
# --------------------------------------------------------------------------------------------
def iter_polys(geom):
    if geom is None or geom.is_empty:
        return
    if isinstance(geom, Polygon):
        yield geom
    elif isinstance(geom, MultiPolygon):
        yield from geom.geoms
    elif hasattr(geom, "geoms"):
        for g in geom.geoms:
            yield from iter_polys(g)


def raster_mask(canvas: Canvas, geoms) -> np.ndarray:
    """Rasterise polygons (with holes) to a bool mask. No anti-aliasing - hard pixel edges."""
    polys = [p for g in geoms for p in iter_polys(g) if p.intersects(canvas.box)]
    # big polygons first so a smaller polygon sitting in a bigger polygon's hole survives
    polys.sort(key=lambda p: p.area, reverse=True)
    img = Image.new("L", (canvas.w, canvas.h), 0)
    draw = ImageDraw.Draw(img)
    for p in polys:
        ext = canvas.ring_px(p.exterior.coords)
        if len(ext) >= 3:
            draw.polygon(ext, fill=255, outline=255)
        for ring in p.interiors:
            hole = canvas.ring_px(ring.coords)
            if len(hole) >= 3:
                draw.polygon(hole, fill=0, outline=0)
    return np.asarray(img) > 0


def buffer_lines(geoms: gpd.GeoSeries, widths) -> np.ndarray:
    """Vectorised buffer of centrelines by full width (half each side)."""
    arr = np.asarray(geoms.values, dtype=object)
    half = np.asarray(widths, dtype=float) / 2.0
    return shapely.buffer(arr, half, quad_segs=4, cap_style="round", join_style="round")


def road_width(row_highway: str, lanes) -> float:
    default = ROAD_WIDTH.get(row_highway, 4)
    try:
        n = float(str(lanes).split(";")[0])
        if n >= 1:
            return float(np.clip(n * LANE_WIDTH, 3, 30))
    except (TypeError, ValueError):
        pass
    return float(default)


# --------------------------------------------------------------------------------------------
# Sea from coastline
# --------------------------------------------------------------------------------------------
def sea_polygons(coast: gpd.GeoDataFrame, canvas: Canvas):
    """Build sea polygons inside the canvas from natural=coastline ways.

    OSM convention: land is on the LEFT of the way direction, water on the RIGHT. We split the
    canvas into faces with the coastlines, then let sample points just right/left of each
    coastline segment vote on which faces are water.
    """
    lines = []
    for g in coast.geometry:
        if isinstance(g, (Polygon, MultiPolygon)):          # closed island ways
            for p in iter_polys(g):
                lines.append(LineString(p.exterior.coords))
        elif g.geom_type == "LineString":
            lines.append(g)
        elif g.geom_type == "MultiLineString":
            lines.extend(g.geoms)
    if not lines:
        log("  no coastline in canvas -> no sea")
        return []

    # A coastline that stops inside the canvas (a way missing from the extract) leaves a gap through which
    # one face spans land and sea; the votes then flood the whole side (this put Anatolian Istanbul under
    # water). Extend every open end straight outward along its last segment until it leaves the canvas.
    from shapely.ops import linemerge
    merged = linemerge(lines)
    merged = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    inner = canvas.box.buffer(-0.5)
    far = 2 * (canvas.box.bounds[2] - canvas.box.bounds[0] + canvas.box.bounds[3] - canvas.box.bounds[1])
    fixed = []
    for ln in merged:
        c = list(ln.coords)
        if len(c) >= 2 and c[0] != c[-1]:
            for head in (True, False):
                (ex, ey), (px_, py_) = (c[0], c[1]) if head else (c[-1], c[-2])
                if inner.contains(Point(ex, ey)):
                    d = math.hypot(ex - px_, ey - py_) or 1.0
                    ext = (ex + (ex - px_) / d * far, ey + (ey - py_) / d * far)
                    c = [ext] + c if head else c + [ext]
                    log(f"  coastline open end inside canvas at {ex:.0f},{ey:.0f}: extended outward")
        fixed.append(LineString(c))
    lines = fixed
    noded = unary_union([canvas.box.boundary] + lines)
    faces = [f for f in polygonize(noded) if canvas.box.contains(f.representative_point())]
    if not faces:
        return []
    tree = STRtree(faces)
    votes = np.zeros(len(faces))
    eps = 1.0
    for ln in lines:
        c = np.asarray(ln.coords)[:, :2]
        if len(c) < 2:
            continue
        step = max(1, (len(c) - 1) // 200)            # cap samples per way
        for i in range(0, len(c) - 1, step):
            (ax, ay), (bx, by) = c[i], c[i + 1]
            dx, dy = bx - ax, by - ay
            seg = math.hypot(dx, dy)
            if seg < 1e-6:
                continue
            mx, my = (ax + bx) / 2, (ay + by) / 2
            if not canvas.box.contains(Point(mx, my)):
                continue
            nx, ny = dy / seg, -dx / seg               # right-hand normal
            for sign, vote in ((1, 1.0), (-1, -1.0)):
                p = Point(mx + sign * nx * eps, my + sign * ny * eps)
                for idx in tree.query(p, predicate="within"):
                    votes[idx] += vote
    sea = [f for f, v in zip(faces, votes) if v > 0]
    log(f"  coastline split canvas into {len(faces)} faces, {len(sea)} classified as sea")
    return sea


# --------------------------------------------------------------------------------------------
# Main pipeline
# --------------------------------------------------------------------------------------------
def build_layers(canvas: Canvas, bbox_wgs, args):
    # ---------------- fetch -----------------------------------------------------------------
    hw_classes = list(ROAD_WIDTH) + list(WALKWAY_WIDTH)
    roads = fetch(bbox_wgs, {"highway": hw_classes}, "highways")
    coast = fetch(bbox_wgs, {"natural": "coastline"}, "coastline")
    land = fetch(bbox_wgs, {
        "natural": ["water", "wood", "scrub", "grassland"],
        "waterway": ["riverbank", "dock"],
        "leisure": ["park", "garden"],
        "landuse": ["grass", "forest", "meadow", "cemetery", "recreation_ground",
                    "commercial", "retail", "residential",
                    "construction", "brownfield", "landfill", "quarry", "railway"],
        "place": ["square"],
        "amenity": ["parking"],
        "man_made": ["pier"],
        "railway": ["rail", "light_rail", "tram"],
    }, "landcover / water / rail")
    buildings = gpd.GeoDataFrame(geometry=[], crs=UTM_EPSG)
    if not args.skip_buildings:
        buildings = fetch(bbox_wgs, {"building": True}, "buildings (slow)")
    pois = fetch(bbox_wgs, {"amenity": sorted(SPECIAL_AMENITY)}, "municipal POIs")

    # ---------------- classify ---------------------------------------------------------------
    lu, nat, ww, lei = tag(land, "landuse"), tag(land, "natural"), tag(land, "waterway"), tag(land, "leisure")
    area = is_area(land)

    water_inland = land[area & (nat.eq("water") | ww.isin(["riverbank", "dock"]))].geometry
    dense_veg    = land[area & (lei.eq("park") | lu.eq("forest") | nat.eq("wood"))].geometry
    light_veg    = land[area & (lu.isin(["grass", "meadow", "cemetery", "recreation_ground"])
                                | nat.isin(["scrub", "grassland"]) | lei.eq("garden"))].geometry
    green_base   = pd.concat([dense_veg, light_veg])
    concrete_lu  = ["commercial", "retail"] + (["residential"] if args.residential_concrete else [])
    concrete_ar  = land[area & (lu.isin(concrete_lu) | tag(land, "place").eq("square"))].geometry
    parking      = land[area & tag(land, "amenity").eq("parking")].geometry
    piers        = land[area & tag(land, "man_made").eq("pier")].geometry
    dirt_ar      = land[area & lu.isin(["construction", "brownfield", "landfill", "quarry", "railway"])].geometry
    rail = land[is_line(land) & tag(land, "railway").eq("rail") & not_underground(land)]

    hw = tag(roads, "highway")
    above = not_underground(roads)
    car = roads[is_line(roads) & hw.isin(list(ROAD_WIDTH)) & above].copy()
    car["w"] = [road_width(h, l) for h, l in zip(tag(car, "highway"), tag(car, "lanes"))]
    car["sw"] = [SIDEWALK_WIDTH.get(h, 0.0) for h in tag(car, "highway")]
    car["bridge"] = tag(car, "bridge").notna() & ~tag(car, "bridge").eq("no")
    walk_lines = roads[is_line(roads) & hw.isin(list(WALKWAY_WIDTH)) & above]
    walk_areas = roads[is_area(roads) & hw.isin(list(WALKWAY_WIDTH)) & above].geometry

    log("Buffering road / walkway / rail centrelines ...")
    road_polys = buffer_lines(car.geometry, car["w"])
    sw_mask_rows = car["sw"].values > 0
    sidewalk_polys = buffer_lines(car.geometry[sw_mask_rows], (car["w"] + 2 * car["sw"])[sw_mask_rows])
    sidewalk_is_bridge = car["bridge"].values[sw_mask_rows]
    walk_polys = buffer_lines(walk_lines.geometry,
                              [WALKWAY_WIDTH[h] for h in tag(walk_lines, "highway")])
    rail_polys = buffer_lines(rail.geometry, [RAIL_WIDTH] * len(rail))

    log("Computing sea from coastline ...")
    sea = sea_polygons(coast, canvas)

    # ---------------- base_map ---------------------------------------------------------------
    log("Rasterising base layer ...")
    base = np.empty((canvas.h, canvas.w, 3), dtype=np.uint8)
    base[:] = GRASS                                                   # 1 default ground

    def paint(mask, colour):
        base[mask] = colour

    paint(raster_mask(canvas, list(dirt_ar) + list(rail_polys)), DIRT)  # 2 dirt / rail beds
    paint(raster_mask(canvas, green_base), GRASS)                     # 3 parks re-assert grass
    paint(raster_mask(canvas, list(concrete_ar) + list(walk_areas)), CONCRETE)  # 4 plazas
    paint(raster_mask(canvas, parking), ASPHALT)                      # 5 parking lots
    water_mask = raster_mask(canvas, list(sea) + list(water_inland))
    paint(water_mask, WATER)                                          # 6 sea, Halic, ponds, docks
    paint(raster_mask(canvas, piers), CONCRETE)                       # 7 ferry piers over water
    land_sw = raster_mask(canvas, sidewalk_polys[~sidewalk_is_bridge]) & ~water_mask
    bridge_sw = raster_mask(canvas, sidewalk_polys[sidewalk_is_bridge])
    paint(land_sw | bridge_sw, CONCRETE)                              # 8 sidewalks (not into sea)
    paint(raster_mask(canvas, walk_polys), CONCRETE)                  # 9 footways / pedestrian
    paint(raster_mask(canvas, road_polys), ASPHALT)                   # 10 carriageways + bridges

    # ---------------- veg_map ----------------------------------------------------------------
    log("Rasterising vegetation layer ...")
    veg = np.zeros_like(base)
    veg[raster_mask(canvas, light_veg)] = VEG_LIGHT
    veg[raster_mask(canvas, dense_veg)] = VEG_DENSE
    on_grass = np.all(base == GRASS, axis=-1)
    veg[~on_grass] = VEG_NONE                     # no trees on roads, water, plazas, dirt

    return base, veg, roads, car, buildings, pois


# --------------------------------------------------------------------------------------------
# Buildings -> placement list
# --------------------------------------------------------------------------------------------
def building_table(canvas: Canvas, buildings: gpd.GeoDataFrame, car_roads: gpd.GeoDataFrame,
                   pois: gpd.GeoDataFrame, cell_off):
    b = buildings[is_area(buildings)].copy()
    if b.empty:
        return []
    b["area_m2"] = b.geometry.area
    b["cent"] = b.geometry.centroid
    b = b[b["cent"].within(canvas.box)]
    log(f"Placement table for {len(b)} buildings ...")

    # attach amenity from POI nodes sitting inside footprints (pharmacies are usually nodes)
    b["amenity_all"] = tag(b, "amenity")
    if not pois.empty:
        pts = pois.copy()
        pts["geometry"] = pts.geometry.representative_point()
        j = gpd.sjoin(pts[["geometry", "amenity"]], b[["geometry"]], predicate="within", how="inner")
        first = j.groupby("index_right")["amenity"].first()
        b.loc[first.index, "amenity_all"] = b.loc[first.index, "amenity_all"].fillna(first)

    # oriented bounding box -> long-axis angle and dimensions
    mrr = shapely.minimum_rotated_rectangle(np.asarray(b.geometry.values, dtype=object))
    angles, lengths, widths = [], [], []
    for r in mrr:
        if r.geom_type != "Polygon":
            angles.append(0.0); lengths.append(0.0); widths.append(0.0); continue
        c = np.asarray(r.exterior.coords)[:3, :2]
        e0, e1 = c[1] - c[0], c[2] - c[1]
        l0, l1 = np.hypot(*e0), np.hypot(*e1)
        long_e = e0 if l0 >= l1 else e1
        angles.append(math.degrees(math.atan2(long_e[1], long_e[0])) % 180.0)
        lengths.append(max(l0, l1)); widths.append(min(l0, l1))
    b["angle"], b["len_m"], b["wid_m"] = angles, lengths, widths

    # facing: direction from centroid to nearest drivable road (front door side)
    b["facing"] = ""
    if not car_roads.empty:
        cent = gpd.GeoDataFrame(geometry=b["cent"].values, index=b.index, crs=UTM_EPSG)
        rd = gpd.GeoDataFrame(geometry=car_roads.geometry.values, crs=UTM_EPSG).reset_index(drop=True)
        nn = gpd.sjoin_nearest(cent, rd, how="inner", max_distance=60)
        nn = nn[~nn.index.duplicated()]
        if not nn.empty:
            sl = shapely.shortest_line(np.asarray(nn.geometry.values, dtype=object),
                                       np.asarray(rd.geometry.values[nn["index_right"].values], dtype=object))
            facing = []
            for s in sl:
                (ax, ay), (bx, by) = s.coords[0], s.coords[-1]
                dx, dy = bx - ax, by - ay                 # UTM: +y = north
                facing.append(("E" if dx > 0 else "W") if abs(dx) > abs(dy) else ("N" if dy > 0 else "S"))
            b.loc[nn.index, "facing"] = facing

    rows = []
    btype, levels, name = tag(b, "building"), tag(b, "building:levels"), tag(b, "name")
    for i, r in b.iterrows():
        px, py = canvas.utm_to_px(r["cent"].x, r["cent"].y)
        am, bt, a = r["amenity_all"], btype[i], r["area_m2"]
        if am in SPECIAL_AMENITY:
            cat, pool, manual = "municipal", f"municipal_{am}", True
        elif bt in LANDMARK_BUILDING:
            cat, pool, manual = "landmark", f"landmark_{bt}", True
        elif a < 80:
            cat, pool, manual = "small", "small_shop_kiosk", False
        elif a <= 300:
            cat, pool, manual = "mid", "apartment_3to5_mixed_use", False
        else:
            cat, pool, manual = "large", "large_block_manual", True
        rot = (round(r["angle"] / 90.0) * 90) % 180       # PZ buildings are axis aligned
        rows.append({
            "osm_ref": r["osm_ref"], "name": name[i] or "", "building": bt or "",
            "amenity": am or "", "levels": levels[i] or "",
            "area_m2": round(a, 1), "len_m": round(r["len_m"], 1), "wid_m": round(r["wid_m"], 1),
            "tile_x": px, "tile_y": py,
            "cell_x": px // CELL + cell_off[0], "cell_y": py // CELL + cell_off[1],
            "local_x": px % CELL, "local_y": py % CELL,
            "rot_raw_deg": round(r["angle"], 1),
            "rot_snap_deg": rot, "skew_deg": round(abs(((r["angle"] - rot + 90) % 180) - 90), 1),
            "facing": r["facing"], "category": cat, "template_pool": pool, "manual": int(manual),
        })
    return rows


# --------------------------------------------------------------------------------------------
# Spawn points / landmarks
# --------------------------------------------------------------------------------------------
def snap_walkable(base, px, py, radius=80):
    h, w = base.shape[:2]
    x0, x1 = max(0, px - radius), min(w, px + radius + 1)
    y0, y1 = max(0, py - radius), min(h, py + radius + 1)
    if x0 >= x1 or y0 >= y1:
        return None
    win = base[y0:y1, x0:x1]
    for colours in ((CONCRETE,), (ASPHALT,), (GRASS, DIRT)):
        m = np.zeros(win.shape[:2], dtype=bool)
        for c in colours:
            m |= np.all(win == c, axis=-1)
        pts = np.argwhere(m)
        if len(pts):
            d = (pts[:, 0] + y0 - py) ** 2 + (pts[:, 1] + x0 - px) ** 2
            yy, xx = pts[int(np.argmin(d))]
            return int(x0 + xx), int(y0 + yy)
    return None


def spawn_entry(px, py, cell_off, comment):
    return {"worldX": px // CELL + cell_off[0], "worldY": py // CELL + cell_off[1],
            "posX": px % CELL, "posY": py % CELL, "posZ": 0, "comment": comment}


def build_spawns(canvas, base, pois, cell_off):
    spawns = {"unemployed": [], "policeofficer": [], "doctor": [], "nurse": []}

    def add(prof, lat=None, lon=None, px=None, py=None, label=""):
        if px is None:
            px, py = canvas.latlon_to_px(lat, lon)
        if not canvas.inside(px, py):
            log(f"  spawn '{label}' is outside the canvas - skipped")
            return
        s = snap_walkable(base, px, py)
        if s:
            spawns[prof].append(spawn_entry(*s, cell_off, label))

    if not pois.empty:
        p = pois.copy()
        p["pt"] = p.geometry.representative_point()
        names = tag(p, "name")
        seen = set()
        for i, r in p.iterrows():
            px, py = canvas.utm_to_px(r["pt"].x, r["pt"].y)
            label = f"{r['amenity']}: {names[i] or r['osm_ref']}"
            if label in seen:            # same facility mapped as node + building
                continue
            seen.add(label)
            if r["amenity"] == "police" and len(spawns["policeofficer"]) < 6:
                add("policeofficer", px=px, py=py, label=label)
            elif r["amenity"] == "hospital" and len(spawns["doctor"]) < 6:
                add("doctor", px=px, py=py, label=label)
                add("nurse", px=px, py=py, label=label)
    for label, (lat, lon) in RESIDENTIAL_ANCHORS.items():
        add("unemployed", lat, lon, label=label)
    if not spawns["policeofficer"]:
        spawns["policeofficer"] = list(spawns["unemployed"])
    for k in ("doctor", "nurse"):
        if not spawns[k]:
            spawns[k] = list(spawns["unemployed"])
    return spawns


def write_spawnpoints_lua(path: Path, spawns: dict):
    out = ["-- Generated by osm_to_pz.py. Points are snapped to the nearest sidewalk/road pixel;",
           "-- after placing buildings in WorldEd, move them inside a nearby building interior.",
           "function SpawnPoints()", "    return {"]
    for prof, pts in spawns.items():
        out.append(f"        {prof} = {{")
        for s in pts:
            out.append(f"            {{ worldX = {s['worldX']}, worldY = {s['worldY']}, "
                       f"posX = {s['posX']}, posY = {s['posY']}, posZ = {s['posZ']} }}, "
                       f"-- {s['comment']}")
        out.append("        },")
    out += ["    }", "end", ""]
    path.write_text("\n".join(out), encoding="utf-8")


# --------------------------------------------------------------------------------------------
# Output helpers
# --------------------------------------------------------------------------------------------
def check_palette(arr, allowed, label):
    flat = arr.reshape(-1, 3).astype(np.uint32)
    codes = np.unique((flat[:, 0] << 16) | (flat[:, 1] << 8) | flat[:, 2])
    found = {((c >> 16) & 255, (c >> 8) & 255, c & 255) for c in codes.tolist()}
    stray = found - allowed
    if stray:
        raise RuntimeError(f"{label}: non-palette colours {sorted(stray)[:5]}")
    log(f"  {label}: palette OK ({len(found)} colours)")


def save_rgb(arr, path: Path, compress: int):
    Image.fromarray(arr).save(path, format="PNG", compress_level=compress, optimize=False)
    log(f"  wrote {path} ({path.stat().st_size / 1e6:.1f} MB)")


def save_preview(base, veg, path: Path, factor=6):
    prev = base.copy()
    prev[np.all(veg == VEG_LIGHT, axis=-1)] = (130, 190, 70)
    prev[np.all(veg == VEG_DENSE, axis=-1)] = (30, 100, 30)
    img = Image.fromarray(prev)
    img.resize((img.width // factor, img.height // factor), Image.NEAREST).save(path)


def save_building_mask(canvas, buildings, path: Path):
    m = raster_mask(canvas, buildings[is_area(buildings)].geometry) if not buildings.empty \
        else np.zeros((canvas.h, canvas.w), bool)
    Image.fromarray(m.astype(np.uint8) * 255).convert("1").save(path)


# --------------------------------------------------------------------------------------------
def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="OSM -> Project Zomboid WorldEd raster pipeline")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--bbox", nargs=4, type=float, metavar=("MIN_LAT", "MIN_LON", "MAX_LAT", "MAX_LON"),
                   help="canvas is rounded UP to whole 300 m cells and centred on this bbox")
    g.add_argument("--center", nargs=2, type=float, metavar=("LAT", "LON"),
                   help=f"canvas centre (default {DEFAULT_CENTER})")
    ap.add_argument("--cells", nargs=2, type=int, metavar=("W", "H"), default=DEFAULT_CELLS,
                    help="cell grid when using --center (default 30 20 = 9000x6000 px)")
    ap.add_argument("--cell-offset", nargs=2, type=int, metavar=("CX", "CY"), default=(0, 0),
                    help="world cell coordinate of the canvas' NW cell (for spawn/lot coordinates)")
    ap.add_argument("--out", type=Path, default=Path("build"))
    ap.add_argument("--cache", type=Path, default=Path("osm_cache"))
    ap.add_argument("--png-compress", type=int, default=0, choices=range(0, 10),
                    help="PNG deflate level; 0 = stored/uncompressed (~160 MB per 9000x6000 image)")
    ap.add_argument("--residential-concrete", action="store_true",
                    help="paint landuse=residential as concrete instead of grass (denser urban look)")
    ap.add_argument("--skip-buildings", action="store_true", help="skip the (slow) building query")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    configure_osmnx(args.cache)

    if args.bbox:
        canvas = Canvas.from_bbox(*args.bbox)
    else:
        lat, lon = args.center or DEFAULT_CENTER
        canvas = Canvas.from_center(lat, lon, *args.cells)
    bbox_wgs = canvas.query_bbox_wgs()
    log(f"Canvas {canvas.cells_w}x{canvas.cells_h} cells = {canvas.w}x{canvas.h} px, "
        f"UTM35N origin (NW) = ({canvas.x0}, {canvas.y_top})")
    log(f"Overpass bbox (W,S,E,N) = {tuple(round(v, 5) for v in bbox_wgs)}")

    base, veg, roads, car, buildings, pois = build_layers(canvas, bbox_wgs, args)

    log("Validating and writing rasters ...")
    check_palette(base, BASE_PALETTE, "base_map")
    check_palette(veg, VEG_PALETTE, "veg_map")
    save_rgb(base, args.out / "base_map.png", args.png_compress)
    save_rgb(veg, args.out / "veg_map.png", args.png_compress)
    save_preview(base, veg, args.out / "preview.png")

    if not args.skip_buildings:
        rows = building_table(canvas, buildings, car, pois, args.cell_offset)
        if rows:
            with open(args.out / "buildings.csv", "w", newline="", encoding="utf-8") as f:
                wr = csv.DictWriter(f, fieldnames=list(rows[0]))
                wr.writeheader()
                wr.writerows(rows)
            cats = pd.Series([r["category"] for r in rows]).value_counts().to_dict()
            log(f"  buildings.csv: {len(rows)} rows {cats}")
        save_building_mask(canvas, buildings, args.out / "buildings_mask.png")

    log("Spawn points and landmarks ...")
    spawns = build_spawns(canvas, base, pois, args.cell_offset)
    write_spawnpoints_lua(args.out / "spawnpoints.lua", spawns)
    landmarks = {}
    for name, (lat, lon) in TRANSIT_HUBS.items():
        px, py = canvas.latlon_to_px(lat, lon)
        landmarks[name] = {"lat": lat, "lon": lon, "tile_x": px, "tile_y": py,
                           "inside": canvas.inside(px, py),
                           **({k: v for k, v in spawn_entry(px, py, args.cell_offset, "").items()
                               if k in ("worldX", "worldY", "posX", "posY")})}
    (args.out / "landmarks.json").write_text(json.dumps(landmarks, indent=2), encoding="utf-8")

    manifest = {
        "crs": f"EPSG:{UTM_EPSG}", "origin_nw_utm": [canvas.x0, canvas.y_top],
        "cells": [canvas.cells_w, canvas.cells_h], "pixels": [canvas.w, canvas.h],
        "cell_offset": list(args.cell_offset), "query_bbox_wsen": list(bbox_wgs),
        "palette_base": {"water": WATER, "asphalt": ASPHALT, "concrete": CONCRETE,
                         "dirt": DIRT, "grass": GRASS},
        "palette_veg": {"none": VEG_NONE, "light": VEG_LIGHT, "dense": VEG_DENSE},
        "osm_attribution": "(c) OpenStreetMap contributors, ODbL",
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log(f"Done -> {args.out.resolve()}")


if __name__ == "__main__":
    sys.exit(main())
