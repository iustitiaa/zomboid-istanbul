"""
urban.py - the "Istanbul" street-furniture pass (after landmarks, before rendering).

From OSM (osm_local.extract_furniture): zebra crossings, traffic lights, IETT bus shelters, taxi-rank booths,
IBB bins, Ottoman cesme fountains, bollards, street lamps, cafe tables, playgrounds, fences / walls / hedges /
tree rows. Generated on top, inside parks: cast-iron benches along the paths, bins, flower beds, globe lamps
and the cat houses every Istanbul park has; simit carts on the big squares by the piers.
Everything is an overlay sprite on the ground level, so walls and roofs are never touched.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

FLOORS = "ist_lm_floor"                  # 5 zebra (bars E-W), 6 zebra (bars N-S)
BENCH = ["furniture_seating_outdoor_01_8", "furniture_seating_outdoor_01_9",
         "furniture_seating_outdoor_01_10", "furniture_seating_outdoor_01_11"]   # cast-iron park benches
CHAIRS = [f"furniture_seating_outdoor_01_{i}" for i in (16, 17, 18, 19)]           # white tea-garden chairs
BENCH_PAIR = ("furniture_seating_outdoor_01_0", "furniture_seating_outdoor_01_1")      # vanilla 2-tile bench
TABLE = "furniture_tables_low_01_0"
FLOWERS = [f"vegetation_ornamental_01_{i}" for i in (16, 17, 18, 20, 21, 22)]
HEDGE = "vegetation_ornamental_01_4"
FENCE = {"W": "fencing_01_64", "N": "fencing_01_65"}                 # black iron railing
WALL = {"W": "fencing_01_40", "N": "fencing_01_41"}                  # low rendered wall
BOLLARD = "fencing_01_7"
LAMP = "lighting_outdoor_01_8"
GLOBE = "lighting_outdoor_01_1"
FOUNTAIN = "location_community_park_01_48"
PLAY = ["location_community_park_01_16", "location_community_park_01_21", "location_community_park_01_49",
        "location_community_park_01_20"]
TREES = ["vegetation_trees_01_8", "vegetation_trees_01_9", "vegetation_trees_01_10", "vegetation_trees_01_11"]
SIMIT_SPOTS = [(40.99180, 29.02350), (41.01750, 28.97180), (41.04180, 29.00630), (41.00630, 28.97660),
               (41.04750, 29.02650), (40.99020, 29.02900), (41.01610, 28.97050), (40.99300, 29.02480),
               (41.02640, 29.01480), (41.02720, 29.01700)]


def zebra(bars_ew: bool, px=64):
    """Zebra crossing floor overlay: white bars on transparent ground."""
    im = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for k in range(0, px, px // 4):
        if bars_ew:
            d.rectangle([4, k + 2, px - 5, k + px // 8], fill=(235, 235, 230, 235))
        else:
            d.rectangle([k + 2, 4, k + px // 8, px - 5], fill=(235, 235, 230, 235))
    return im


def _px(rc, geoms):
    return [(int(round(g.x - rc.x0)), int(round(rc.y_top - g.y))) for g in geoms]


def _line_tiles(rc, g, H, W):
    """Tiles a line passes through (dense sampling)."""
    out = []
    for part in (getattr(g, "geoms", None) or [g]):
        cs = list(part.coords)
        for (ax, ay), (bx, by) in zip(cs[:-1], cs[1:]):
            n = int(max(abs(bx - ax), abs(by - ay)) * 2) + 1
            for t in np.linspace(0, 1, n):
                x, y = int(ax + (bx - ax) * t - rc.x0), int(rc.y_top - (ay + (by - ay) * t))
                if 0 <= x < W and 0 <= y < H:
                    out.append((x, y))
    return out


def furnish(rc, lay, lab, base, veg, gnd, o, L, overlay, ground, quiet, rng, blocked):
    """Adds overlay sprites {(z, x, y): [..]} and ground sprites; returns counts per kind."""
    import slicer
    H, W = lab.shape
    road = gnd["road"]
    walk = gnd["walk"] & (lab == 0)
    grass = np.all(base == o.GRASS, axis=-1) & (lab == 0) & ~road
    used = np.zeros((H, W), bool)
    for (z, x, y) in list(overlay):
        if z == 0 and 0 <= x < W and 0 <= y < H:
            used[y, x] = True
    used |= blocked
    n = {}
    # which municipality each tile belongs to (district benches / bins carry its name)
    dist = np.full((H, W), "", object)
    dg = lay.get("districts")
    if dg is not None and len(dg):
        for nm, key in (("Kadıköy", "kadikoy"), ("Beşiktaş", "besiktas"), ("Fatih", "fatih"), ("Beyoğlu", "beyoglu"), ("Üsküdar", "uskudar"), ("Sarıyer", "sariyer")):
            sel = dg[dg["name"] == nm]
            if len(sel):
                dist[o.raster_mask(rc, sel.geometry)] = key

    def put(x, y, spr, kind):
        overlay[(0, x, y)].append(spr)
        used[y, x] = True
        n[kind] = n.get(kind, 0) + 1

    def obj(model, x, y, kind):
        for k_, (i, j, kz) in enumerate(slicer.keys(model)):
            overlay[(kz, x + i, y + j)].append(f"ist_lm_obj_{model}_{k_}")
            if 0 <= y + j < H and 0 <= x + i < W:
                used[y + j, x + i] = True
        n[kind] = n.get(kind, 0) + 1

    def bench(x, y, kind, ok):
        """Full two-tile bench: municipality model if the district has one, else the vanilla pair."""
        d = dist[y, x]
        if x + 1 < W and ok[y, x + 1] and not used[y, x + 1]:
            if d:
                obj(f"bench_x_{d}", x, y, kind)
            else:
                put(x, y, BENCH_PAIR[0], kind)
                put(x + 1, y, BENCH_PAIR[1], kind)
            used[y, x + 1] = True
            return True
        if d and y + 1 < H and ok[y + 1, x] and not used[y + 1, x]:
            obj(f"bench_y_{d}", x, y, kind)
            return True
        return False

    def trash(x, y, kind):
        d = dist[y, x]
        obj(f"bin_{d}" if d else "ibb_bin", x, y, kind)

    def near_free(x, y, ok, r=3):
        for rr in range(r + 1):
            for dy in range(-rr, rr + 1):
                for dx in range(-rr, rr + 1):
                    xx, yy = x + dx, y + dy
                    if 1 <= xx < W - 2 and 1 <= yy < H - 2 and ok[yy, xx] and not used[yy, xx]:
                        return xx, yy
        return None

    furn = lay.get("furniture")
    if furn is not None and len(furn):
        pts = furn[furn.geometry.geom_type == "Point"]
        lines = furn[furn.geometry.geom_type.isin(["LineString", "MultiLineString"])]
        areas = furn[furn.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
        sidewalk = walk & ~quiet
        for kind, (x, y), shelter in zip(pts["kind"], _px(rc, pts.geometry), pts.get("shelter", [None] * len(pts))):
            if not (2 <= x < W - 3 and 2 <= y < H - 3):
                continue
            if kind == "crossing":
                p = (x, y) if road[y, x] else near_free(x, y, road, 2)
                if p is None:
                    continue
                x, y = p
                runx = runy = 0
                while x + runx < W - 1 and road[y, x + runx] and runx < 14:
                    runx += 1
                while x - runx > 0 and road[y, x - runx] and runx < 14:
                    runx += 1
                while y + runy < H - 1 and road[y + runy, x] and runy < 14:
                    runy += 1
                while y - runy > 0 and road[y - runy, x] and runy < 14:
                    runy += 1
                if runx >= runy:            # road runs E-W: stripes across it, N to S
                    y0 = y
                    while y0 > 0 and road[y0 - 1, x]:
                        y0 -= 1
                    for yy in range(y0, min(H, y0 + 12)):
                        if not road[yy, x]:
                            break
                        for xx in (x, x + 1):
                            if road[yy, xx]:
                                overlay[(0, xx, yy)].append(f"{FLOORS}_5")
                else:
                    x0 = x
                    while x0 > 0 and road[y, x0 - 1]:
                        x0 -= 1
                    for xx in range(x0, min(W, x0 + 12)):
                        if not road[y, xx]:
                            break
                        for yy in (y, y + 1):
                            if road[yy, xx]:
                                overlay[(0, xx, yy)].append(f"{FLOORS}_6")
                n["crossing"] = n.get("crossing", 0) + 1
            elif kind == "bus_stop":
                p = near_free(x, y, sidewalk, 3)
                if p is None:
                    continue
                x, y = p
                if (road[y - 1, x] or road[y + 1, x]) and sidewalk[y, x + 1] and not used[y, x + 1]:
                    obj("durak_x", x, y, "durak")
                elif sidewalk[y + 1, x] and not used[y + 1, x]:
                    obj("durak_y", x, y, "durak")
            elif kind == "bin":
                p = near_free(x, y, sidewalk | (grass & ~quiet), 2)
                if p is not None:
                    trash(p[0], p[1], "bin")
            elif kind in ("taxi", "cesme", "signals"):
                p = near_free(x, y, sidewalk | (grass & ~quiet), 2)
                if p is not None:
                    obj({"taxi": "taksi", "cesme": "cesme", "signals": "trafik"}[kind], p[0], p[1], kind)
            elif kind == "bench":
                ok = sidewalk | grass
                p = near_free(x, y, ok, 2)
                if p is not None:
                    bench(p[0], p[1], "bench", ok)
            elif kind == "bollard":
                p = near_free(x, y, sidewalk, 1)
                if p is not None:
                    put(p[0], p[1], BOLLARD, "bollard")
            elif kind == "lamp":
                p = near_free(x, y, sidewalk | grass, 1)
                if p is not None:
                    put(p[0], p[1], LAMP, "lamp")
            elif kind == "fountain":
                p = near_free(x, y, grass | sidewalk, 2)
                if p is not None:
                    put(p[0], p[1], FOUNTAIN, "fountain")
            elif kind == "seating":
                p = near_free(x, y, sidewalk, 2)
                if p is not None and not used[p[1], p[0] + 1] and sidewalk[p[1], p[0] + 1]:
                    put(p[0], p[1], TABLE, "seating")
                    put(p[0] + 1, p[1], CHAIRS[0], "seating")
            elif kind == "playground":
                p = near_free(x, y, grass, 3)
                if p is not None:
                    put(p[0], p[1], PLAY[int(rng.integers(0, len(PLAY)))], "playground")
        for kind, g in zip(lines["kind"], lines.geometry):
            tiles = set(_line_tiles(rc, g, H, W))
            for (x, y) in tiles:
                if lab[y, x] or road[y, x] or used[y, x] or quiet[y, x]:
                    continue
                if kind == "tree_row":
                    if (x + y) % 3 == 0 and (grass[y, x] or walk[y, x]):
                        put(x, y, TREES[(x * 7 + y) % 4], "tree_row")
                    continue
                horiz = (x - 1, y) in tiles or (x + 1, y) in tiles
                vert = (x, y - 1) in tiles or (x, y + 1) in tiles
                if kind == "hedge":
                    put(x, y, HEDGE, "hedge")
                    continue
                pieces = WALL if kind == "wall" else FENCE
                spr = []
                if horiz or not vert:
                    spr.append(pieces["N"])
                if vert:
                    spr.append(pieces["W"])
                for s in spr:
                    overlay[(0, x, y)].append(s)
                used[y, x] = True
                n[kind] = n.get(kind, 0) + 1
        for g in areas.geometry:                                  # playgrounds: soft floor + a few toys
            m = o.raster_mask(rc, [g]) & grass & ~used
            ys, xs = np.nonzero(m)
            for k in range(0, len(xs), 9):
                put(int(xs[k]), int(ys[k]), PLAY[k % len(PLAY)], "playground")

    # ---- parks: benches along the paths, bins, flower beds, globe lamps, cat houses ----
    land = lay.get("land")
    if land is not None and "leisure" in land:
        parks = land[land["leisure"].isin(["park", "garden"])]
        if len(parks):
            pm = o.raster_mask(rc, parks.geometry) & (lab == 0) & ~road
            path = pm & ~grass
            edge = pm & grass & ~used & ~quiet
            nb = np.zeros_like(path)
            nb[1:, :] |= path[:-1, :]
            nb[:-1, :] |= path[1:, :]
            nb[:, 1:] |= path[:, :-1]
            nb[:, :-1] |= path[:, 1:]
            ys, xs = np.nonzero(edge & nb)
            for x, y in zip(xs.tolist(), ys.tolist()):
                h = (x * 73856093) ^ (y * 19349663)
                if h % 23 == 0 and not used[y, x]:
                    bench(x, y, "park_bench", edge)
                elif h % 61 == 1 and not used[y, x]:
                    trash(x, y, "park_bin")
            ys, xs = np.nonzero(pm & grass & ~used & ~quiet & ~nb)
            for x, y in zip(xs.tolist(), ys.tolist()):
                h = (x * 2654435761 + y * 40503) & 0xFFFFFFF
                if h % 53 == 0:
                    put(x, y, FLOWERS[h % len(FLOWERS)], "flowers")
                elif h % 2400 == 7:
                    obj("kedi_evi", x, y, "kedi_evi")
            ys, xs = np.nonzero(path & ~used & ~quiet)
            for x, y in zip(xs.tolist(), ys.tolist()):
                if (x * 5 + y * 11) % 71 == 0:
                    put(x, y, GLOBE, "park_lamp")

    # ---- simit carts on the big squares ----
    for lat, lon in SIMIT_SPOTS:
        x, y = rc.latlon_to_px(lat, lon)
        x, y = int(round(x)), int(round(y))
        if 3 <= x < W - 3 and 3 <= y < H - 3:
            p = near_free(x, y, (walk | quiet) & (lab == 0) & ~road, 6)
            if p is not None:
                obj("simit", p[0], p[1], "simit")
    return n
