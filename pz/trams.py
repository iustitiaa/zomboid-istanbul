"""Tram lines (railway=tram) from the PBF for a small bbox, cached: python pz/trams.py"""
from pathlib import Path
import geopandas as gpd
import osmium
import shapely

HERE = Path(__file__).resolve().parent.parent
CACHE = HERE / "build_city" / "osm" / "trams_all.parquet"
BBOX = (28.50, 40.80, 29.40, 41.20)
KADIKOY = (29.010, 40.975, 29.050, 41.000)   # Moda tram: the only line with bollard balls
AREA = (28.940, 40.975, 29.060, 41.050)       # rails are drawn only here (the hand-made district centres)


def load():
    if CACHE.exists():
        return gpd.read_parquet(CACHE)
    wkb = osmium.geom.WKBFactory()
    rows = []
    fp = (osmium.FileProcessor(str(HERE / "data" / "turkey-latest.osm.pbf")).with_locations()
          .with_filter(osmium.filter.TagFilter(("railway", "tram"))))
    for obj in fp:
        if not obj.is_way():
            continue
        try:
            g = shapely.from_wkb(wkb.create_linestring(obj))
        except Exception:
            continue
        x0, y0, x1, y1 = g.bounds
        if x1 < BBOX[0] or x0 > BBOX[2] or y1 < BBOX[1] or y0 > BBOX[3]:
            continue
        rows.append({"name": obj.tags.get("name"), "geometry": g})
    gdf = gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
    gdf.to_parquet(CACHE)
    return gdf


SCALE = 3.0
FULL_BBOX = (28.50, 40.80, 29.40, 41.20)      # pz_city.DEFAULT_BBOX: tile grid origin of the whole map
PER_SET = 500


def grid_origin():
    """(x0, y_top) of the full map canvas in scaled UTM units (pz_city.full_canvas)."""
    from pyproj import Transformer
    import osm_to_pz as o
    t = Transformer.from_crs(4326, o.UTM_EPSG, always_xy=True)
    w, s_, e, n = FULL_BBOX
    xs, ys = t.transform([w, e, w, e], [s_, s_, n, n])
    return min(xs) / SCALE, max(ys) / SCALE


def lines_tiles(within=None):
    """Tram centre lines in full-map tile coordinates (u east, v south); within: lon/lat bbox filter."""
    from pyproj import Transformer
    import osm_to_pz as o
    from shapely.geometry import LineString
    t = Transformer.from_crs(4326, o.UTM_EPSG, always_xy=True)
    x0, yt = grid_origin()
    out = []
    for geom in load().geometry:
        if within is not None:
            b = geom.bounds
            if b[2] < within[0] or b[0] > within[2] or b[3] < within[1] or b[1] > within[3]:
                continue
        for line in getattr(geom, "geoms", [geom]):
            xs, ys = t.transform(*zip(*line.coords))
            out.append(LineString([(x / SCALE - x0, yt - y / SCALE) for x, y in zip(xs, ys)]))
    return out


_TILES = None


def rail_tiles():
    """{(u, v): 64x64 top-down RGBA} - every tile the track crosses, drawn from the real line so diagonal and
    curved stretches stay continuous across tiles. Sorted keys give the sprite order."""
    global _TILES
    if _TILES is not None:
        return _TILES
    import math
    from PIL import Image, ImageDraw
    from shapely.geometry import box
    from shapely.ops import unary_union
    ls = [l.simplify(0.05) for l in lines_tiles(AREA)]
    layers = [(unary_union([l.buffer(0.7, cap_style="flat") for l in ls]), (78, 76, 72, 200)),
              (unary_union([l.offset_curve(d).buffer(0.1, cap_style="flat") for l in ls for d in (-0.42, 0.42)]),
               (30, 28, 26, 255)),
              (unary_union([l.offset_curve(d).buffer(0.045, cap_style="flat") for l in ls for d in (-0.42, 0.42)]),
               (205, 205, 210, 255))]
    strip = layers[0][0]
    from shapely.prepared import prep
    from shapely.strtree import STRtree
    cand = set()                                  # only cells along the lines, not the whole bounding box
    for l in ls:
        n = int(l.length * 3) + 2
        for i in range(n + 1):
            q = l.interpolate(l.length * i / n)
            for du in (-1, 0, 1):
                for dv in (-1, 0, 1):
                    cand.add((math.floor(q.x) + du, math.floor(q.y) + dv))
    tiles = {}
    S, ss = 64, 4
    parts = [(list(getattr(g, "geoms", [g])), col) for g, col in layers]
    trees = [(STRtree(gs), gs, col) for gs, col in parts]
    for (u, v) in sorted(cand):
        cell = box(u, v, u + 1, v + 1)
        if True:
            hit = [trees[0][1][i] for i in trees[0][0].query(cell)]
            if not any(h.intersects(cell) for h in hit) or sum(h.intersection(cell).area for h in hit) < 0.02:
                continue
            im = Image.new("RGBA", (S * ss, S * ss), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            for tree, gs, col in trees:
                part = [gs[i].intersection(cell) for i in tree.query(cell)]
                for pg in [g for pp in part for g in getattr(pp, "geoms", [pp])]:
                    if pg.geom_type != "Polygon" or pg.is_empty:
                        continue
                    d.polygon([((x - u) * S * ss, (y - v) * S * ss) for x, y in pg.exterior.coords], fill=col)
            tiles[(u, v)] = im.resize((S, S), Image.LANCZOS)
    _TILES = tiles
    return tiles


def ball_spots(step=3.0, side=2.0, clear=1.3):
    """Tiles for Bahariye's bollard balls: every `step` tiles along the real line, `side` tiles to each side,
    only where the tile centre is at least `clear` tiles from any track."""
    from shapely.geometry import Point
    from shapely.ops import unary_union
    allg = unary_union(lines_tiles())
    ls = lines_tiles(KADIKOY)
    out = set()
    for l in ls:
        d = step / 2
        while d < l.length:
            p, q = l.interpolate(d), l.interpolate(min(l.length, d + 0.5))
            dx, dy = q.x - p.x, q.y - p.y
            n = (dx * dx + dy * dy) ** 0.5 or 1.0
            for sgn in (-1, 1):
                x, y = p.x - sgn * dy / n * side, p.y + sgn * dx / n * side
                t = (int(x // 1), int(y // 1))
                if allg.distance(Point(t[0] + 0.5, t[1] + 0.5)) >= clear:
                    out.add(t)
            d += step
    return sorted(out)


def sprite_names():
    """{(u, v): sprite} for rail_tiles()."""
    keys = sorted(rail_tiles())
    return {k: f"ist_lm_rail_{i // PER_SET:02d}_{i % PER_SET}" for i, k in enumerate(keys)}


if __name__ == "__main__":
    g = load()
    print(len(g), "tram ways;", round(g.to_crs(32635).length.sum()), "m")
