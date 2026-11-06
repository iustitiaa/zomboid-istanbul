"""
interiors.py - Istanbul apartment floors: a stair hall, one or two flats per floor, rooms inside each flat.

Every generic apartment of 2+ storeys gets, on each floor:
  * the stair hall (the 5x2 stair block of pz_lots.choose_stairs) as the common landing,
  * the rest split into flats on either side of the hall along the building's long axis (one flat on small
    floors), each with its own door onto the landing,
  * each flat split into rooms (salon, kitchen, bedrooms, bathroom) by a few straight walls, with a door
    in every wall so the whole flat connects.
Ground floors that are shops stay one open shop.

Only walls and doors: the save holds every room record in one fixed 10 MB buffer (map_meta.bin), so the
game's room records stay one per floor; the partition is what the player walks through.
"""
from __future__ import annotations

import numpy as np

HALL = 1


def _split(mask, ids, nid, doors, rng, min_area=14):
    """Recursive straight cuts inside a flat. Writes room ids into `ids`, door edges into `doors`."""
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return nid
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    w, h = x1 - x0, y1 - y0
    area = len(xs)
    if area <= min_area or (w < 5 and h < 5):
        ids[mask] = nid
        return nid + 1
    if w >= h:
        cut = x0 + w // 2 + int(rng.integers(-1, 2)) * (w >= 8)
        a = mask & (np.arange(mask.shape[1])[None, :] < cut)
    else:
        cut = y0 + h // 2 + int(rng.integers(-1, 2)) * (h >= 8)
        a = mask & (np.arange(mask.shape[0])[:, None] < cut)
    b = mask & ~a
    if a.sum() < 4 or b.sum() < 4:
        ids[mask] = nid
        return nid + 1
    # one door in the new wall, near its middle, where both sides are this flat
    if w >= h:
        rows = [y for y in range(y0, y1) if a[y, cut - 1] and b[y, cut]]
        if rows:
            doors[(cut, rows[len(rows) // 2], "W")] = "room"
    else:
        cols = [x for x in range(x0, x1) if a[cut - 1, x] and b[cut, x]]
        if cols:
            doors[(cols[len(cols) // 2], cut, "N")] = "room"
    nid = _split(a, ids, nid, doors, rng, min_area)
    return _split(b, ids, nid, doors, rng, min_area)


def partition(lab, plans, stairs, shop_rooms, seed=0):
    """-> (part_ground, part_upper, doors): int16 grids of sub-space ids inside buildings (0 = none,
    1 = stair hall) and a dict of interior door edges {(x, y, 'W'|'N'): 'flat' | 'room'} in region coordinates (room doors are
    open doorways: a door frame without a door object, much lighter for the game)."""
    H, W = lab.shape
    up = np.zeros((H, W), np.int16)
    gr = np.zeros((H, W), np.int16)
    doors = {}
    rng = np.random.default_rng(seed)
    ys_all, xs_all = np.nonzero(lab)
    if not len(xs_all):
        return gr, up, doors
    order = np.argsort(lab[ys_all, xs_all], kind="stable")
    ys_all, xs_all = ys_all[order], xs_all[order]
    bids = lab[ys_all, xs_all]
    cuts = np.nonzero(np.diff(bids))[0] + 1
    for ys, xs in zip(np.split(ys_all, cuts), np.split(xs_all, cuts)):
        bid = int(lab[ys[0], xs[0]])
        p = plans.get(bid)
        if p is None or p.get("building") != "generic" or p["levels"] < 2 or bid not in stairs or len(xs) < 20:
            continue
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        m = lab[y0:y1, x0:x1] == bid
        ids = np.zeros(m.shape, np.int16)
        sx, sy = stairs[bid]
        hx, hy = sx - x0, sy - y0
        hall = np.zeros_like(m)
        hall[hy:hy + 2, hx:hx + 5] = True
        hall &= m
        ids[hall] = HALL
        rest = m & ~hall
        bd = {}
        long_x = (x1 - x0) >= (y1 - y0)
        nflats = 2 if rest.sum() >= 40 else 1
        if nflats == 2:
            gx = np.arange(m.shape[1])[None, :].repeat(m.shape[0], 0)
            gy = np.arange(m.shape[0])[:, None].repeat(m.shape[1], 1)
            side = (gx < hx + 2.5) if long_x else (gy < hy + 1)
            flats = [rest & side, rest & ~side]
        else:
            flats = [rest]
        nid = 2
        for f in flats:
            if f.sum() < 6:
                continue
            first = nid
            nid = _split(f, ids, nid, bd, rng)
            # flat door onto the landing: a hall tile next to this flat, on the landing / entry columns first
            cand = []
            for (hx_, hy_) in [(hx, hy), (hx, hy + 1), (hx + 4, hy), (hx + 4, hy + 1)] + \
                              [(hx + k, hy + j) for k in range(1, 4) for j in (0, 1)]:
                if not (0 <= hy_ < m.shape[0] and 0 <= hx_ < m.shape[1]) or not hall[hy_, hx_]:
                    continue
                for dx, dy, edge in ((-1, 0, "W"), (1, 0, "E"), (0, -1, "N"), (0, 1, "S")):
                    ax, ay = hx_ + dx, hy_ + dy
                    if 0 <= ay < m.shape[0] and 0 <= ax < m.shape[1] and f[ay, ax] and first <= ids[ay, ax] < nid:
                        # store as the W / N edge of the east / south tile of the pair
                        if edge == "W":
                            cand.append((hx_, hy_, "W"))
                        elif edge == "E":
                            cand.append((ax, ay, "W"))
                        elif edge == "N":
                            cand.append((hx_, hy_, "N"))
                        else:
                            cand.append((ax, ay, "N"))
            if cand:
                bd[cand[0]] = "flat"
        up[y0:y1, x0:x1][m] = ids[m]
        shop = p["rooms"][0] in shop_rooms
        if not shop:
            gr[y0:y1, x0:x1][m] = ids[m]
        for (dx, dy, e), kind in bd.items():
            doors[(int(dx + x0), int(dy + y0), e)] = kind
    return gr, up, doors
