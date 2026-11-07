"""Tram lines (railway=tram) from the PBF for a small bbox, cached: python pz/trams.py"""
from pathlib import Path
import geopandas as gpd
import osmium
import shapely

HERE = Path(__file__).resolve().parent.parent
CACHE = HERE / "data" / "cache" / "trams_all.parquet"     # every tram way in the pbf, shared by all builds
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
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(CACHE)
    return gdf


SCALE = 3.0
FULL_BBOX = (28.50, 40.80, 29.40, 41.20)      # pz_city.DEFAULT_BBOX: tile grid origin of the whole map
PER_SET = 500


def _canvas():
    """(bbox, scale) of the map being built: pz_city sets IST_CANVAS for itself and its workers."""
    import os
    v = os.environ.get("IST_CANVAS")
    if v:
        f = [float(x) for x in v.split(",")]
        return tuple(f[:4]), f[4]
    return FULL_BBOX, SCALE


def grid_origin():
    """(x0, y_top) of the full map canvas in scaled UTM units (pz_city.full_canvas)."""
    from pyproj import Transformer
    import osm_to_pz as o
    t = Transformer.from_crs(4326, o.UTM_EPSG, always_xy=True)
    (w, s_, e, n), SCALE = _canvas()
    xs, ys = t.transform([w, e, w, e], [s_, s_, n, n])
    return min(xs) / SCALE, max(ys) / SCALE


def lines_tiles(within=None):
    """Tram centre lines in full-map tile coordinates (u east, v south); within: lon/lat bbox filter."""
    from pyproj import Transformer
    import osm_to_pz as o
    from shapely.geometry import LineString
    t = Transformer.from_crs(4326, o.UTM_EPSG, always_xy=True)
    x0, yt = grid_origin()
    SCALE = _canvas()[1]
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


def centre_lines():
    """Track only where it is seen: inside the hand-made district centres (landmarks.CENTRES, a little
    bigger) and along the whole Moda loop - every track tile is a texture the game keeps in video memory."""
    from pyproj import Transformer
    from shapely.geometry import Polygon, box as sbox
    from shapely.ops import unary_union
    import osm_to_pz as o
    import landmarks as LM
    t = Transformer.from_crs(4326, o.UTM_EPSG, always_xy=True)
    x0, yt = grid_origin()
    SCALE = _canvas()[1]

    def tiles_poly(lonlat):
        return Polygon([(x / SCALE - x0, yt - y / SCALE) for x, y in (t.transform(lo, la) for lo, la in lonlat)])
    keep = [tiles_poly([(lon, lat) for lat, lon in pts]).buffer(75 / SCALE) for pts, *_r in LM.CENTRES.values()]
    w, s_, e, n = KADIKOY
    keep.append(tiles_poly([(w, s_), (e, s_), (e, n), (w, n)]))
    area = unary_union(keep)
    out = []
    for l in lines_tiles(AREA):
        part = l.intersection(area)
        out += [g for g in getattr(part, "geoms", [part]) if g.geom_type == "LineString" and g.length > 1]
    return out


def rail_tiles():
    """{(u, v): sprite index} plus a list of distinct 64x64 top-down images: every tile the track crosses.
    Inside each tile the track is the straight piece between the points where the line enters and leaves a
    slightly bigger box, snapped to 1/32 tile - so neighbouring tiles join up, and the thousands of tiles along
    straight stretches share a few hundred images (the game keeps every atlas page in video memory)."""
    global _TILES
    if _TILES is not None:
        return _TILES
    import math
    from PIL import Image, ImageDraw
    from shapely.geometry import box, LineString
    from shapely.strtree import STRtree
    Q = 8.0                                      # crossings snapped to 1/8 tile along each tile edge

    def quantise(l):
        """The line through the points where it crosses tile edges, each snapped to 1/Q tile along the edge:
        two tiles sharing an edge share the crossing exactly, and only a few hundred tile pieces exist."""
        pts = [l.coords[0]]
        cs = list(l.coords)
        for (x0, y0), (x1, y1) in zip(cs, cs[1:]):
            ts = []
            for k in range(math.floor(min(x0, x1)) + 1, math.ceil(max(x0, x1))):
                ts.append((k - x0) / (x1 - x0))
            for k in range(math.floor(min(y0, y1)) + 1, math.ceil(max(y0, y1))):
                ts.append((k - y0) / (y1 - y0))
            for t in sorted(ts):
                x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                if abs(x - round(x)) < 1e-9:
                    pts.append((round(x), round(y * Q) / Q))
                else:
                    pts.append((round(x * Q) / Q, round(y)))
        pts.append(cs[-1])
        pts = [(round(x * Q) / Q, round(y * Q) / Q) for x, y in pts]
        out = [pts[0]]
        for p_ in pts[1:]:
            if p_ != out[-1]:
                out.append(p_)
        return LineString(out) if len(out) > 1 else None
    ls = [q for q in (quantise(l.simplify(0.05)) for l in centre_lines()) if q is not None]
    tree = STRtree(ls)
    cand = set()
    for l in ls:
        n = int(l.length * 3) + 2
        for i in range(n + 1):
            q = l.interpolate(l.length * i / n)
            for du in (-1, 0, 1):
                for dv in (-1, 0, 1):
                    cand.add((math.floor(q.x) + du, math.floor(q.y) + dv))
    S, ss = 64, 4
    images, index, where = [], {}, {}
    for (u, v) in sorted(cand):
        big = box(u - 1, v - 1, u + 2, v + 2)
        segs = []
        for i in tree.query(big):
            part = ls[i].intersection(big)
            for g in getattr(part, "geoms", [part]):
                if g.geom_type != "LineString" or g.length < 0.01:
                    continue
                cs = g.coords
                for (x0, y0), (x1, y1) in zip(cs, cs[1:]):
                    a = (round((x0 - u) * Q), round((y0 - v) * Q))
                    b = (round((x1 - u) * Q), round((y1 - v) * Q))
                    if a != b:
                        segs.append(tuple(sorted((a, b))))
        if not segs:
            continue
        key = tuple(sorted(set(segs)))
        if key not in index:
            lines = [LineString([(a[0] / Q, a[1] / Q), (b[0] / Q, b[1] / Q)]) for a, b in key]
            cell = box(0, 0, 1, 1)
            layers = [([l.buffer(0.7, cap_style="flat") for l in lines], (78, 76, 72, 200)),
                      ([l.offset_curve(d).buffer(0.1, cap_style="flat") for l in lines for d in (-0.42, 0.42)],
                       (30, 28, 26, 255)),
                      ([l.offset_curve(d).buffer(0.045, cap_style="flat") for l in lines for d in (-0.42, 0.42)],
                       (205, 205, 210, 255))]
            if sum(g.intersection(cell).area for g in layers[0][0]) < 0.02:
                index[key] = None
            else:
                im = Image.new("RGBA", (S * ss, S * ss), (0, 0, 0, 0))
                d = ImageDraw.Draw(im)
                for geoms, col in layers:
                    for g in geoms:
                        part = g.intersection(cell)
                        for pg in getattr(part, "geoms", [part]):
                            if pg.geom_type == "Polygon" and not pg.is_empty:
                                d.polygon([(x * S * ss, y * S * ss) for x, y in pg.exterior.coords], fill=col)
                index[key] = len(images)
                images.append(im.resize((S, S), Image.LANCZOS))
        if index[key] is not None:
            where[(u, v)] = index[key]
    _TILES = (where, images)
    return _TILES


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
    """{(u, v): sprite} for every track tile."""
    where, _ = rail_tiles()
    return {k: f"ist_lm_rail_{i // PER_SET:02d}_{i % PER_SET}" for k, i in where.items()}


if __name__ == "__main__":
    g = load()
    print(len(g), "tram ways;", round(g.to_crs(32635).length.sum()), "m")
