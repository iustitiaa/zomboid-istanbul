"""
streets.py - street detail for the scaled city: curbs, lane markings, street lamps, sidewalk trees, bins.

Everything is decided per tile on the region raster and stored as bit flags in one uint16 grid
(`marks`), which pz_lots.render_cell turns into overlay sprites on the ground floor.

Sprite orientation (checked with iso_preview.py against the game's own textures):
  street_trafficlines_01_8 / _10   white line on the tile's W / N edge
  street_curbs_01_8 / _15          curb on the tile's S / E edge
So every road/sidewalk boundary is drawn with an S or E curb on whichever of the two tiles lies
north / west of the boundary.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage as ndi

# bit flags
LINE_N = 1        # lane line on N edge (road running E-W)
LINE_W = 2        # lane line on W edge (road running N-S)
CURB_S = 4
CURB_E = 8
LAMP_A = 16       # street lamp, arm towards +x/+y road side variants
LAMP_B = 32
TREE = 64
BIN = 128
LIGHT_GLOBE = 256  # pedestrian / park globe lamp
BENCH_A = 512     # park bench, west half (facing S)
BENCH_B = 1024    # park bench, east half

SPRITES = {
    LINE_N: "street_trafficlines_01_10",
    LINE_W: "street_trafficlines_01_8",
    CURB_S: "street_curbs_01_8",
    CURB_E: "street_curbs_01_15",
    LAMP_A: "lighting_outdoor_01_8",
    LAMP_B: "lighting_outdoor_01_11",
    BIN: "trashcontainers_01_18",
    LIGHT_GLOBE: "lighting_outdoor_01_1",
    BENCH_A: "furniture_seating_outdoor_01_0",
    BENCH_B: "furniture_seating_outdoor_01_1",
}
STREET_TREES = ["vegetation_trees_01_8", "vegetation_trees_01_9", "vegetation_trees_01_10", "vegetation_trees_01_11"]

LAMP_SPACING = 11      # tiles between street lamps along a curb
TREE_SPACING = 6
BIN_SPACING = 23
LINE_MIN_WIDTH = 4     # roads at least this wide (tiles) get a dashed centre line


def _segments(geom):
    if geom is None or geom.is_empty:
        return
    if geom.geom_type == "LineString":
        c = list(geom.coords)
        for a, b in zip(c[:-1], c[1:]):
            yield a, b
    elif hasattr(geom, "geoms"):
        for g in geom.geoms:
            yield from _segments(g)


def centre_lines(rc, lines, widths, road):
    """Dashed centre lines for wide roads: axis-aligned stretches only (a staircase of edge lines
    on a diagonal road looks broken). Returns uint16 flags."""
    H, W = road.shape
    out = np.zeros((H, W), np.uint16)
    x0, yt = rc.x0, rc.y_top
    for g, w in zip(lines, widths):
        if w < LINE_MIN_WIDTH:
            continue
        for (ax, ay), (bx, by) in _segments(g):
            px0, py0, px1, py1 = ax - x0, yt - ay, bx - x0, yt - by
            dx, dy = px1 - px0, py1 - py0
            n = int(math.hypot(dx, dy) * 2) + 1
            if n < 4:
                continue
            if abs(dx) > 3 * abs(dy):          # E-W road: line on the N edge of row round(y)
                t = np.linspace(0, 1, n)
                xs = np.floor(px0 + dx * t).astype(int)
                ys = np.rint(py0 + dy * t).astype(int)
                ok = (xs >= 0) & (xs < W) & (ys >= 1) & (ys < H)
                xs, ys = xs[ok], ys[ok]
                both = road[ys, xs] & road[ys - 1, xs]
                dash = (xs // 2) % 2 == 0
                out[ys[both & dash], xs[both & dash]] |= LINE_N
            elif abs(dy) > 3 * abs(dx):        # N-S road: line on the W edge of column round(x)
                t = np.linspace(0, 1, n)
                xs = np.rint(px0 + dx * t).astype(int)
                ys = np.floor(py0 + dy * t).astype(int)
                ok = (xs >= 1) & (xs < W) & (ys >= 0) & (ys < H)
                xs, ys = xs[ok], ys[ok]
                both = road[ys, xs] & road[ys, xs - 1]
                dash = (ys // 2) % 2 == 0
                out[ys[both & dash], xs[both & dash]] |= LINE_W
    return out


def curbs(road, walk):
    """Curb sprites wherever a road tile meets a sidewalk tile."""
    H, W = road.shape
    out = np.zeros((H, W), np.uint16)
    # boundary between row y and y+1
    a = walk[:-1, :] & road[1:, :]          # sidewalk north of road
    b = road[:-1, :] & walk[1:, :]          # road north of sidewalk
    out[:-1, :][a | b] |= CURB_S
    # boundary between column x and x+1
    a = walk[:, :-1] & road[:, 1:]
    b = road[:, :-1] & walk[:, 1:]
    out[:, :-1][a | b] |= CURB_E
    return out


def furniture(road, walk, blocked, rng, grass=None):
    """Street lamps, trees and bins on sidewalk tiles that touch the road. `blocked`: tiles where
    nothing may stand (doors, building fronts' door tiles, crossings)."""
    H, W = road.shape
    out = np.zeros((H, W), np.uint16)
    edge = walk & ~blocked & (ndi.binary_dilation(road, structure=np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]])))
    # keep things off corners: a tile with road on two sides is an intersection corner
    rn = np.zeros((H, W), np.int8)
    rn[1:, :] += road[:-1, :]
    rn[:-1, :] += road[1:, :]
    rn[:, 1:] += road[:, :-1]
    rn[:, :-1] += road[:, 1:]
    edge &= rn == 1
    # deep sidewalk: a second walkable tile behind the edge tile (room for a tree without blocking)
    deep = np.zeros((H, W), bool)
    deep[1:-1, :] |= road[2:, :] & walk[:-2, :]        # road to the S, sidewalk continues to the N
    deep[1:-1, :] |= road[:-2, :] & walk[2:, :]
    deep[:, 1:-1] |= road[:, 2:] & walk[:, :-2]
    deep[:, 1:-1] |= road[:, :-2] & walk[:, 2:]
    deep &= edge
    ys, xs = np.nonzero(edge)
    if not len(xs):
        return out
    # space items along the curb with a coarse hash grid: one lamp per LAMP_SPACING-sized cell etc.
    jitter = rng.integers(0, 1 << 16, len(xs))

    def pick(spacing, salt):
        key = (xs // spacing) * 100003 + (ys // spacing) * 7919 + salt
        order = np.lexsort((jitter, key))
        first = np.ones(len(order), bool)
        first[1:] = key[order][1:] != key[order][:-1]
        return order[first]

    taken = np.zeros(len(xs), bool)
    for i in pick(LAMP_SPACING, 1):
        x, y = xs[i], ys[i]
        # arm over the road: road to the E or S -> variant A, to the W or N -> variant B
        a = (x + 1 < W and road[y, x + 1]) or (y + 1 < H and road[y + 1, x])
        out[y, x] |= LAMP_A if a else LAMP_B
        taken[i] = True
    for i in pick(TREE_SPACING, 2):
        if not taken[i] and deep[ys[i], xs[i]]:
            out[ys[i], xs[i]] |= TREE
            taken[i] = True
    for i in pick(BIN_SPACING, 3):
        if not taken[i]:
            out[ys[i], xs[i]] |= BIN
            taken[i] = True
    # roadside / median grass strips: a row of trees (Istanbul boulevards are tree-lined)
    if grass is not None:
        verge = grass & ~blocked & ndi.binary_dilation(road, iterations=1) & ~ndi.binary_dilation(out > 0)
        gy, gx = np.nonzero(verge)
        if len(gx):
            jit = rng.integers(0, 1 << 16, len(gx))
            key = (gx // 4) * 100003 + (gy // 4) * 7919
            order = np.lexsort((jit, key))
            first = np.ones(len(order), bool)
            first[1:] = key[order][1:] != key[order][:-1]
            sel = order[first]
            out[gy[sel], gx[sel]] |= TREE
    return out


CURB_TR = {CURB_S: ("ist_lm_curb_0", "ist_lm_curb_1"), CURB_E: ("ist_lm_curb_2", "ist_lm_curb_3")}


def sprites_for(flags: int, pick: int, parity: int = 0):
    """Overlay sprites (in draw order) for one tile's flags. Curbs: Istanbul yellow / white, alternating."""
    s = []
    for bit in (LINE_N, LINE_W, CURB_S, CURB_E):
        if flags & bit:
            s.append(CURB_TR[bit][parity & 1] if bit in CURB_TR else SPRITES[bit])
    if flags & TREE:
        s.append(STREET_TREES[pick % len(STREET_TREES)])
    for bit in (LAMP_A, LAMP_B, BIN, LIGHT_GLOBE, BENCH_A, BENCH_B):
        if flags & bit:
            s.append(SPRITES[bit])
    return s


def osm_points(out, pts, road, walk, grass, blocked):
    """Real OSM trees and benches (pixel coords) onto the nearest free sidewalk / grass tile."""
    H, W = road.shape
    free = (walk | grass) & ~road & ~blocked & (out & (TREE | LAMP_A | LAMP_B | BIN | BENCH_A | BENCH_B) == 0)
    n = {"tree": 0, "bench": 0}
    for kind, px, py in pts:
        x0, y0 = int(px), int(py)
        best = None
        for r in range(0, 3):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    x, y = x0 + dx, y0 + dy
                    if not (0 <= x < W - 1 and 0 <= y < H) or not free[y, x]:
                        continue
                    if kind == "bench" and not free[y, x + 1]:
                        continue
                    best = (x, y)
                    break
                if best:
                    break
            if best:
                break
        if not best:
            continue
        x, y = best
        if kind == "tree":
            out[y, x] |= TREE
            free[y, x] = False
        else:
            out[y, x] |= BENCH_A
            out[y, x + 1] |= BENCH_B
            free[y, x] = free[y, x + 1] = False
        n[kind] += 1
    return n
