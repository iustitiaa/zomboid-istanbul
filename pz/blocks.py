"""
blocks.py - Istanbul-style city blocks (bitisik nizam) for the scaled city.

Real Istanbul (Google Earth / OSM footprints): the land between streets is a block whose street edge is a
continuous wall of attached 4-7 storey buildings with a small yard or courtyard in the middle. At 1:3 a real
10-15 m wide parcel would be 3-5 tiles - too small to play - so each block's street ring is cut into
playable lots (8-11 tiles of frontage), every lot one building sharing its side walls with the next.

Only blocks the real OSM footprints actually fill are built this way, and only next to real footprints,
so parks, school yards and empty lots stay open. Heights follow a per-district profile.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

# district (ilce) -> profile
CORE = {"Fatih", "Beyoğlu", "Kadıköy", "Beşiktaş", "Üsküdar", "Şişli", "Bakırköy", "Zeytinburnu", "Kağıthane",
        "Bahçelievler", "Güngören", "Bayrampaşa", "Esenler", "Bağcılar", "Gaziosmanpaşa", "Eyüpsultan",
        "Maltepe", "Kartal", "Küçükçekmece", "Sultangazi"}
TOWER = {"Beylikdüzü", "Esenyurt", "Başakşehir", "Ataşehir", "Avcılar", "Ümraniye", "Sancaktepe"}
LOW = {"Tuzla", "Sarıyer", "Adalar", "Çatalca", "Arnavutköy", "Beykoz", "Silivri", "Şile", "Pendik",
       "Sultanbeyli", "Çekmeköy", "Büyükçekmece"}
P_DEFAULT, P_CORE, P_TOWER, P_LOW = 0, 1, 2, 3

#            levels   ring depth  lot frontage  min block cover
PROFILE = {
    # lighter than the real city on purpose: every attached lot is walls + windows + doors + stairs on
    # every floor, and the dense centre was too heavy for the game (lag around Kadikoy)
    P_CORE:    ((3, 6),  8,         (12, 16),     0.25),
    P_TOWER:   ((4, 6),  8,         (13, 17),     0.22),
    P_DEFAULT: ((3, 5),  8,         (13, 17),     0.25),
    P_LOW:     ((2, 3),  7,         (13, 18),     0.30),
}


def profile_of(name: str) -> int:
    if name in CORE:
        return P_CORE
    if name in TOWER:
        return P_TOWER
    if name in LOW:
        return P_LOW
    return P_DEFAULT


def _clean(lab, min_tiles=30, min_side=5):
    """Drop 1-tile spikes and lots too small / too thin to hold a door and a staircase."""
    for _ in range(3):
        same = np.zeros(lab.shape, np.int8)
        same[1:, :] += lab[1:, :] == lab[:-1, :]
        same[:-1, :] += lab[:-1, :] == lab[1:, :]
        same[:, 1:] += lab[:, 1:] == lab[:, :-1]
        same[:, :-1] += lab[:, :-1] == lab[:, 1:]
        lab[(lab > 0) & (same < 2)] = 0
    ids = np.unique(lab[lab > 0])
    if len(ids) == 0:
        return lab
    objs = ndi.find_objects(lab)
    cnt = np.bincount(lab.ravel())
    bad = []
    for i in ids:
        sl = objs[i - 1]
        if sl is None:
            continue
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if cnt[i] < min_tiles or min(h, w) < min_side:
            bad.append(i)
    if bad:
        lab[np.isin(lab, bad)] = 0
    return lab


def fill_blocks(free, street, cover, prof, rng, first_id, group_r=0, keep=None, group_r_out=None, depth=None,
                min_block=60):
    """free: bool tiles a building may use; street: bool road+sidewalk; cover: bool real OSM footprints;
    prof: int8 profile per tile. Returns (lots int32 label grid with ids >= first_id or 0,
    {lot_id: profile}, built_block mask)."""
    H, W = free.shape
    blocks, nb = ndi.label(free)
    if nb == 0:
        return np.zeros((H, W), np.int32), {}, np.zeros((H, W), bool), {}
    idx = np.arange(1, nb + 1)
    bsize = ndi.sum(np.ones_like(blocks), blocks, idx)
    bcov = ndi.mean(cover, blocks, idx)
    bprof = ndi.median(prof, blocks, idx).astype(int)
    need = np.array([PROFILE[p][3] for p in bprof])
    built_ids = idx[(bcov >= need) & (bsize >= min_block)]
    built = np.isin(blocks, built_ids)

    dist = ndi.distance_transform_cdt(~street, metric="taxicab")
    near_real = ndi.binary_dilation(cover, iterations=3)
    if depth is None:
        depth = np.choose(prof.clip(0, 3), [PROFILE[k][1] for k in range(4)])
    ring = built & (dist <= depth) & near_real
    front = ring & (dist == 1)

    # lot seeds: a Poisson-disc walk along each block's street frontage
    fy, fx = np.nonzero(front)
    seeds, seed_prof = [], []
    if len(fx):
        order = rng.permutation(len(fx))
        taken = np.zeros((H, W), bool)
        for k in order:
            x, y = int(fx[k]), int(fy[k])
            if taken[y, x]:
                continue
            p = int(prof[y, x])
            lo, hi = PROFILE[p][2]
            r = int(rng.integers(lo, hi + 1)) // 2 + 1
            seeds.append((x, y))
            seed_prof.append(p)
            taken[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1] = True
    lots = np.zeros((H, W), np.int32)
    if not seeds:
        return lots, {}, built, {}
    seeds = np.array(seeds)
    sblock = blocks[seeds[:, 1], seeds[:, 0]]
    tree = cKDTree(seeds)
    ry, rx = np.nonzero(ring)
    k = min(6, len(seeds))
    dd, ii = tree.query(np.c_[rx, ry], k=k)
    if k == 1:
        ii = ii[:, None]
    tile_block = blocks[ry, rx]
    choice = np.full(len(rx), -1)
    for j in range(k):                       # nearest seed of the same block
        ok = (choice < 0) & (sblock[ii[:, j]] == tile_block)
        choice[ok] = ii[ok, j]
    has = choice >= 0
    lots[ry[has], rx[has]] = first_id + choice[has]
    lots = _clean(lots)
    lot_prof = {first_id + i: seed_prof[i] for i in range(len(seeds))}

    # save groups: neighbouring lots of the same block within group_r tiles share one building record
    lot_group = {}
    if group_r <= 0:
        return lots, lot_prof, built, {first_id + i: first_id + i for i in range(len(seeds))}
    g_out = group_r_out or group_r
    rad = np.full(len(seeds), group_r)
    if keep is not None:
        rad[~keep[seeds[:, 1], seeds[:, 0]]] = g_out
    cs = max(group_r, g_out)
    centers, grid = [], {}
    for i in rng.permutation(len(seeds)):
        x, y = int(seeds[i][0]), int(seeds[i][1])
        gx, gy = x // cs, y // cs
        near = False
        for ax in (gx - 1, gx, gx + 1):
            for ay in (gy - 1, gy, gy + 1):
                for c in grid.get((ax, ay), ()):
                    if abs(seeds[c][0] - x) + abs(seeds[c][1] - y) <= rad[i]:
                        near = True
                        break
        if not near:
            centers.append(i)
            grid.setdefault((gx, gy), []).append(i)
    centers = np.array(centers)
    ctree = cKDTree(seeds[centers])
    k = min(8, len(centers))
    _, ci = ctree.query(seeds, k=k)
    if k == 1:
        ci = ci[:, None]
    for i in range(len(seeds)):
        g = i
        for j in range(k):
            g = centers[ci[i, j]]       # nearest group centre (may be across a street: a save record only)
            break
        lot_group[first_id + i] = first_id + g
    return lots, lot_prof, built, lot_group


def _largest_rect(m):
    """Largest axis-aligned all-True rectangle in a small bool array: (y0, x0, h, w)."""
    H, W = m.shape
    heights = np.zeros(W, int)
    best = (0, 0, 0, 0, 0)
    for y in range(H):
        heights = np.where(m[y], heights + 1, 0)
        stack = []
        for x in range(W + 1):
            h = heights[x] if x < W else 0
            start = x
            while stack and stack[-1][1] >= h:
                s, sh = stack.pop()
                area = sh * (x - s)
                if area > best[0]:
                    best = (area, y - sh + 1, s, sh, x - s)
                start = s
            stack.append((start, h))
    return best[1:]


def rectify(lots, min_side=4, min_area=24):
    """Turn every lot into the largest straight rectangle inside it: clean square / oblong buildings
    instead of the staircase shapes nearest-seed lots get along diagonal streets. Leftover tiles become
    yard; lots without a min_side x min_side rectangle are dropped."""
    out = np.zeros_like(lots)
    objs = ndi.find_objects(lots)
    for i, sl in enumerate(objs, 1):
        if sl is None:
            continue
        m = lots[sl] == i
        y0, x0, h, w = _largest_rect(m)
        if min(h, w) < min_side or h * w < min_area:
            continue
        oy, ox = sl[0].start + y0, sl[1].start + x0
        out[oy:oy + h, ox:ox + w] = i
    return out


def blockify(lab, min_side=4, min_area=24, max_pieces=6):
    """Real (OSM) footprints of big buildings drawn at 1:3 are often diagonal: their edges become 1-tile
    stair steps, which 3D renderers (and the eye) read as broken walls. Rebuild each building as up to
    max_pieces straight rectangles of at least min_side tiles, taken greedily (largest first)."""
    out = np.zeros_like(lab)
    objs = ndi.find_objects(lab)
    for i, sl in enumerate(objs, 1):
        if sl is None:
            continue
        m = (lab[sl] == i).copy()
        for _ in range(max_pieces):
            y0, x0, h, w = _largest_rect(m)
            if min(h, w) < min_side or h * w < min_area:
                break
            sub = out[sl]
            sub[y0:y0 + h, x0:x0 + w] = i
            m[y0:y0 + h, x0:x0 + w] = False
    return out
