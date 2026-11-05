"""
osm_local.py - read the layers the PZ pipeline needs straight from a Geofabrik .osm.pbf
(no Overpass), clipped to a WGS84 bbox, and cache them as GeoParquet in UTM 35N.

Layers (same tag columns osm_to_pz.build_layers expects):
    roads      highway lines            highway, lanes, tunnel, bridge, indoor, layer, name
    coast      natural=coastline lines
    land       landcover / water / rail  natural, waterway, leisure, landuse, place, amenity,
                                          man_made, railway, tunnel, indoor  (areas + rail lines)
    buildings  building areas            building, building:levels, amenity, name, height
    pois       amenity points/areas      amenity, name
"""
from __future__ import annotations

import time
from pathlib import Path

import geopandas as gpd
import osmium
import shapely

UTM_EPSG = 32635

ROAD_KEYS = {"highway", "lanes", "tunnel", "bridge", "indoor", "layer", "name"}
LAND_KEYS = {"natural", "waterway", "leisure", "landuse", "place", "amenity", "man_made",
             "railway", "tunnel", "indoor", "name"}
BLD_KEYS = {"building", "building:levels", "amenity", "name", "height", "tourism", "historic"}
POI_AMENITY = {"police", "hospital", "clinic", "pharmacy", "fire_station"}

LAND_VALUES = {
    "natural": {"water", "wood", "scrub", "grassland", "beach", "sand", "bare_rock"},
    "waterway": {"riverbank", "dock"},
    "leisure": {"park", "garden", "pitch", "golf_course", "nature_reserve", "stadium"},
    "landuse": {"grass", "forest", "meadow", "cemetery", "recreation_ground", "commercial", "retail",
                "residential", "construction", "brownfield", "landfill", "quarry", "railway",
                "industrial", "farmland", "orchard", "village_green"},
    "place": {"square"},
    "amenity": {"parking"},
    "man_made": {"pier", "breakwater"},
}
ROAD_VALUES = {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link",
               "secondary", "secondary_link", "tertiary", "tertiary_link", "unclassified",
               "residential", "living_street", "service", "pedestrian", "footway"}


def _tags(t, keys):
    return {k: t.get(k) for k in keys if k in t}


def _in_bbox(bounds, bbox):
    w, s, e, n = bbox
    minx, miny, maxx, maxy = bounds
    return not (maxx < w or minx > e or maxy < s or miny > n)


def extract(pbf: Path, bbox, cache_dir: Path, force=False) -> dict[str, gpd.GeoDataFrame]:
    """bbox = (west, south, east, north) in WGS84."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    names = ["roads", "coast", "land", "buildings", "pois"]
    paths = {n: cache_dir / f"{n}.parquet" for n in names}
    if not force and all(p.exists() for p in paths.values()):
        return {n: gpd.read_parquet(p) for n, p in paths.items()}

    t0 = time.time()
    wkb = osmium.geom.WKBFactory()
    rows = {n: [] for n in names}
    fp = (osmium.FileProcessor(str(pbf))
          .with_locations()
          .with_areas()
          .with_filter(osmium.filter.KeyFilter("highway", "natural", "waterway", "leisure", "landuse",
                                               "place", "amenity", "man_made", "railway", "building")))
    n_seen = 0
    for obj in fp:
        n_seen += 1
        if n_seen % 2_000_000 == 0:
            print(f"  ... {n_seen:,} objects, {time.time() - t0:.0f}s", flush=True)
        t = obj.tags
        try:
            if obj.is_node():
                if t.get("amenity") in POI_AMENITY:
                    lon, lat = obj.location.lon, obj.location.lat
                    if _in_bbox((lon, lat, lon, lat), bbox):
                        rows["pois"].append((wkb.create_point(obj), _tags(t, {"amenity", "name"})))
            elif obj.is_way():
                hw, nat, rw = t.get("highway"), t.get("natural"), t.get("railway")
                if hw in ROAD_VALUES or nat == "coastline" or rw == "rail":
                    nodes = obj.nodes
                    if len(nodes) < 2 or not nodes[0].location.valid():
                        continue
                    a, b = nodes[0].location, nodes[len(nodes) - 1].location
                    if not (_in_bbox((a.lon, a.lat, a.lon, a.lat), bbox) or _in_bbox((b.lon, b.lat, b.lon, b.lat), bbox)):
                        g = shapely.from_wkb(wkb.create_linestring(obj))
                        if not _in_bbox(g.bounds, bbox):
                            continue
                        line = g.wkb
                    else:
                        line = wkb.create_linestring(obj)
                    if hw in ROAD_VALUES and t.get("area") != "yes":
                        rows["roads"].append((line, _tags(t, ROAD_KEYS)))
                    elif nat == "coastline":
                        rows["coast"].append((line, {"natural": "coastline"}))
                    elif rw == "rail":
                        rows["land"].append((line, _tags(t, LAND_KEYS)))
            elif obj.is_area():
                is_bld = "building" in t and t.get("building") != "no"
                is_land = any(t.get(k) in v for k, v in LAND_VALUES.items())
                is_ped = t.get("highway") in ("pedestrian", "footway") and t.get("area") == "yes"
                is_poi = t.get("amenity") in POI_AMENITY
                if not (is_bld or is_land or is_ped or is_poi):
                    continue
                g = shapely.from_wkb(wkb.create_multipolygon(obj))
                if not _in_bbox(g.bounds, bbox):
                    continue
                if is_bld:
                    rows["buildings"].append((g.wkb, _tags(t, BLD_KEYS)))
                if is_land:
                    rows["land"].append((g.wkb, _tags(t, LAND_KEYS)))
                if is_ped:
                    rows["roads"].append((g.wkb, _tags(t, ROAD_KEYS)))
                if is_poi and not is_bld:
                    rows["pois"].append((g.wkb, _tags(t, {"amenity", "name"})))
        except (osmium.InvalidLocationError, RuntimeError):
            continue
    print(f"  PBF scan done in {time.time() - t0:.0f}s: " + ", ".join(f"{k}={len(v):,}" for k, v in rows.items()),
          flush=True)

    out = {}
    for n in names:
        geoms = shapely.from_wkb([g for g, _ in rows[n]]) if rows[n] else []
        attrs = [a for _, a in rows[n]]
        gdf = gpd.GeoDataFrame(attrs, geometry=list(geoms), crs=4326) if rows[n] else \
            gpd.GeoDataFrame(geometry=[], crs=4326)
        gdf = gdf.to_crs(UTM_EPSG)
        gdf["osm_ref"] = [f"{n}/{i}" for i in range(len(gdf))]
        gdf.to_parquet(paths[n])
        out[n] = gdf
    return out


PLACE_VALUES = {"city", "town", "suburb", "quarter", "neighbourhood", "island", "village"}


def extract_admin(pbf: Path, bbox, cache_dir: Path, force=False) -> dict[str, gpd.GeoDataFrame]:
    """Administrative areas (admin_level 6 = ilce, 8 = mahalle in Turkey) and named place nodes."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    paths = {n: cache_dir / f"{n}.parquet" for n in ("admin", "places")}
    if not force and all(p.exists() for p in paths.values()):
        return {n: gpd.read_parquet(p) for n, p in paths.items()}
    t0 = time.time()
    wkb = osmium.geom.WKBFactory()
    rows = {"admin": [], "places": []}
    fp = (osmium.FileProcessor(str(pbf)).with_locations().with_areas()
          .with_filter(osmium.filter.KeyFilter("boundary", "place")))
    for obj in fp:
        t = obj.tags
        name = t.get("name")
        if not name:
            continue
        try:
            if obj.is_node() and t.get("place") in PLACE_VALUES:
                lon, lat = obj.location.lon, obj.location.lat
                if _in_bbox((lon, lat, lon, lat), bbox):
                    rows["places"].append((wkb.create_point(obj), {"name": name, "place": t.get("place")}))
            elif obj.is_area() and t.get("boundary") == "administrative" and t.get("admin_level") in ("6", "8"):
                g = shapely.from_wkb(wkb.create_multipolygon(obj))
                if _in_bbox(g.bounds, bbox):
                    rows["admin"].append((g.wkb, {"name": name, "admin_level": int(t.get("admin_level"))}))
        except (osmium.InvalidLocationError, RuntimeError):
            continue
    print(f"  admin scan done in {time.time() - t0:.0f}s: "
          + ", ".join(f"{k}={len(v):,}" for k, v in rows.items()), flush=True)
    out = {}
    for n, r in rows.items():
        if r:
            gdf = gpd.GeoDataFrame([a for _, a in r], geometry=list(shapely.from_wkb([g for g, _ in r])), crs=4326)
        else:
            gdf = gpd.GeoDataFrame({"name": []}, geometry=[], crs=4326)
        gdf = gdf.to_crs(UTM_EPSG)
        gdf.to_parquet(paths[n])
        out[n] = gdf
    return out


DETAIL_AMENITY = {"cafe", "restaurant", "fast_food", "bar", "pub", "pharmacy", "bank", "ice_cream", "bench"}


def extract_details(pbf: Path, bbox, cache_dir: Path, force=False) -> gpd.GeoDataFrame:
    """Street-level points: shops (shop=*), shop-like amenities, benches and single trees. Points only;
    a shop mapped as a building area is represented by its centroid."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / "details.parquet"
    if not force and path.exists():
        cached = gpd.read_parquet(path)
        if "name" in cached.columns:
            return cached
    t0 = time.time()
    wkb = osmium.geom.WKBFactory()
    rows = []
    fp = (osmium.FileProcessor(str(pbf)).with_locations().with_areas()
          .with_filter(osmium.filter.KeyFilter("shop", "amenity", "natural")))
    for obj in fp:
        t = obj.tags
        kind = None
        if "shop" in t:
            kind = "shop"
        elif t.get("amenity") in DETAIL_AMENITY:
            kind = "amenity"
        elif t.get("natural") == "tree" and obj.is_node():
            kind = "tree"
        if kind is None:
            continue
        try:
            if obj.is_node():
                lon, lat = obj.location.lon, obj.location.lat
                if not _in_bbox((lon, lat, lon, lat), bbox):
                    continue
                g = shapely.from_wkb(wkb.create_point(obj))
            elif obj.is_area():
                g = shapely.from_wkb(wkb.create_multipolygon(obj))
                if not _in_bbox(g.bounds, bbox):
                    continue
                g = g.representative_point()
            else:
                continue
        except (osmium.InvalidLocationError, RuntimeError):
            continue
        rows.append((g, {"kind": kind, "shop": t.get("shop"), "amenity": t.get("amenity"),
                         "name": t.get("name"), "brand": t.get("brand")}))
    gdf = gpd.GeoDataFrame([a for _, a in rows], geometry=[g for g, _ in rows], crs=4326).to_crs(UTM_EPSG) \
        if rows else gpd.GeoDataFrame({"kind": []}, geometry=[], crs=UTM_EPSG)
    gdf.to_parquet(path)
    print(f"  details scan {time.time() - t0:.0f}s: {len(gdf):,} points", flush=True)
    return gdf


FURN_NODE = {
    ("amenity", "bench"): "bench", ("amenity", "waste_basket"): "bin", ("amenity", "recycling"): "bin",
    ("amenity", "waste_disposal"): "bin", ("highway", "bus_stop"): "bus_stop", ("amenity", "taxi"): "taxi",
    ("amenity", "fountain"): "fountain", ("amenity", "drinking_water"): "cesme", ("barrier", "bollard"): "bollard",
    ("highway", "crossing"): "crossing", ("highway", "traffic_signals"): "signals",
    ("highway", "street_lamp"): "lamp", ("leisure", "outdoor_seating"): "seating",
    ("leisure", "playground"): "playground", ("amenity", "bicycle_parking"): "bike",
}
FURN_LINE = {("barrier", "fence"): "fence", ("barrier", "wall"): "wall", ("barrier", "hedge"): "hedge",
             ("natural", "tree_row"): "tree_row", ("barrier", "guard_rail"): "fence"}


def extract_furniture(pbf: Path, bbox, cache_dir: Path, force=False) -> gpd.GeoDataFrame:
    """Street furniture for the 'Istanbul' pass: benches, bins, stops, crossings, lamps (points),
    fences / walls / hedges / tree rows (lines) and playgrounds (areas)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / "furniture.parquet"
    if not force and path.exists():
        return gpd.read_parquet(path)
    t0 = time.time()
    wkb = osmium.geom.WKBFactory()
    rows = []
    fp = (osmium.FileProcessor(str(pbf)).with_locations().with_areas()
          .with_filter(osmium.filter.KeyFilter("amenity", "highway", "barrier", "leisure", "natural")))
    for obj in fp:
        t = obj.tags
        try:
            if obj.is_node():
                kind = next((v for (k, val), v in FURN_NODE.items() if t.get(k) == val), None)
                if kind is None:
                    continue
                lon, lat = obj.location.lon, obj.location.lat
                if not _in_bbox((lon, lat, lon, lat), bbox):
                    continue
                g = shapely.from_wkb(wkb.create_point(obj))
            elif obj.is_way():
                kind = next((v for (k, val), v in FURN_LINE.items() if t.get(k) == val), None)
                if kind is None:
                    continue
                g = shapely.from_wkb(wkb.create_linestring(obj))
                if not _in_bbox(g.bounds, bbox):
                    continue
            elif obj.is_area() and t.get("leisure") == "playground":
                kind = "playground"
                g = shapely.from_wkb(wkb.create_multipolygon(obj))
                if not _in_bbox(g.bounds, bbox):
                    continue
            else:
                continue
        except (osmium.InvalidLocationError, RuntimeError):
            continue
        rows.append((g, {"kind": kind, "shelter": t.get("shelter"), "name": t.get("name")}))
    gdf = gpd.GeoDataFrame([a for _, a in rows], geometry=[g for g, _ in rows], crs=4326).to_crs(UTM_EPSG) \
        if rows else gpd.GeoDataFrame({"kind": []}, geometry=[], crs=UTM_EPSG)
    gdf.to_parquet(path)
    print(f"  furniture scan {time.time() - t0:.0f}s: {len(gdf):,} features", flush=True)
    return gdf
