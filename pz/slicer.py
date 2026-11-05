"""
slicer.py - cut a Blender render (tools/blender_obj.py) of an object bigger than one tile into PZ tiles.

Every rendered pixel knows its world position (position pass), so it goes to the tile (x, y) and game
level (z // storey) it belongs to. Each (i, j, k) piece becomes a 128x256 frame anchored like a normal
tile at level k, so the game's own draw order stacks the pieces correctly - domes, minarets, towers.

    python pz/slicer.py build_assets/minaret       ->  build_assets/minaret_slices/i_j_k.png + _keys.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

ASSETS = Path(__file__).resolve().parent.parent / "build_assets"


def slice_model(prefix: Path):
    prefix = Path(prefix)
    meta = json.loads(Path(str(prefix) + ".json").read_text())
    ss, storey = meta["ss"], meta["storey"]
    rgba = np.asarray(Image.open(str(prefix) + "_rgba.png").convert("RGBA"))
    pos = np.load(str(prefix) + "_pos.npy")
    H, W = rgba.shape[:2]
    alpha = rgba[..., 3] > 0
    valid = pos[..., 3] > 0.5
    # edge pixels without a clean position: take the nearest valid pixel's position
    idx = ndi.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    p = pos[idx[0], idx[1]]
    ti = np.floor(p[..., 0]).astype(int)
    tj = np.floor(p[..., 1]).astype(int)
    tk = np.maximum(0, np.floor(p[..., 2] / storey + 1e-3)).astype(int)
    ti = np.clip(ti, 0, meta["nx"] - 1)
    tj = np.clip(tj, 0, meta["ny"] - 1)
    ox, oy = meta["origin_px"]
    out_dir = Path(str(prefix) + "_slices")
    out_dir.mkdir(exist_ok=True)
    keys, boxes = [], []
    for (i, j, k) in sorted(set(zip(ti[alpha].tolist(), tj[alpha].tolist(), tk[alpha].tolist()))):
        m = alpha & (ti == i) & (tj == j) & (tk == k)
        if m.sum() < 4 * ss * ss:
            continue
        # 3D box of this piece for Viewpoint (tile-local: x east, z south, y up from the piece's level floor)
        q = p[m & valid] if (m & valid).any() else p[m]
        lx, lz, ly = q[:, 0] - i - 0.5, q[:, 1] - j - 0.5, q[:, 2] - k * storey
        bx = [float(np.clip(np.percentile(lx, 1), -0.5, 0.5)), float(np.clip(np.percentile(lx, 99), -0.5, 0.5))]
        bz = [float(np.clip(np.percentile(lz, 1), -0.5, 0.5)), float(np.clip(np.percentile(lz, 99), -0.5, 0.5))]
        by = [0.0, float(np.clip(np.percentile(ly, 99.5), 0.02, storey))]
        # overlap a couple of pixels into the neighbouring pieces so no seam shows after downscaling
        m = ndi.binary_dilation(m, iterations=2 * ss) & alpha
        ax = ox + ss * ((i - j) * 64)
        ay = oy + ss * ((i + j) * 32 - k * 192)
        x0, y0 = int(round(ax - 64 * ss)), int(round(ay - 192 * ss))
        fr = np.zeros((256 * ss, 128 * ss, 4), np.uint8)
        ys, xs = np.nonzero(m)
        fx, fy = xs - x0, ys - y0
        ok = (fx >= 0) & (fx < 128 * ss) & (fy >= 0) & (fy < 256 * ss)
        fr[fy[ok], fx[ok]] = rgba[ys[ok], xs[ok]]
        im = Image.fromarray(fr, "RGBA")
        # premultiplied downscale so edges do not darken
        a = np.asarray(im, np.float32)
        a[..., :3] *= a[..., 3:4] / 255.0
        small = np.asarray(Image.fromarray(a.astype(np.uint8), "RGBA").resize((128, 256), Image.LANCZOS), np.float32)
        al = np.maximum(small[..., 3:4], 1e-3)
        small[..., :3] = np.clip(small[..., :3] * 255.0 / al, 0, 255)
        Image.fromarray(small.astype(np.uint8), "RGBA").save(out_dir / f"{i}_{j}_{k}.png")
        keys.append([i, j, k])
        boxes.append([bx[0], by[0], bz[0], bx[1], by[1], bz[1]])
    Path(str(prefix) + "_keys.json").write_text(json.dumps(keys))
    Path(str(prefix) + "_boxes.json").write_text(json.dumps(boxes))
    return keys


def keys(model):
    return [tuple(k) for k in json.loads((ASSETS / f"{model}_keys.json").read_text())]


def boxes(model):
    return json.loads((ASSETS / f"{model}_boxes.json").read_text())


def frames(model):
    return [(tuple(k), Image.open(ASSETS / f"{model}_slices" / f"{k[0]}_{k[1]}_{k[2]}.png").convert("RGBA"))
            for k in keys(model)]


def height_boxes(model, G=4, q=0.05):
    """Viewpoint geometry from the position pass: a G x G height field per tile (column from the piece's
    floor up to the highest surface seen in that cell), merged into rectangles. Returns {(i, j, k): [box]}
    with boxes (x0, y0, z0, x1, y1, z1) in tile-local units like boxes()."""
    prefix = ASSETS / model
    meta = json.loads(Path(str(prefix) + ".json").read_text())
    storey, nx, ny = meta["storey"], meta["nx"], meta["ny"]
    rgba = np.asarray(Image.open(str(prefix) + "_rgba.png").convert("RGBA"))
    pos = np.load(str(prefix) + "_pos.npy")
    ok = (rgba[..., 3] > 0) & (pos[..., 3] > 0.5)
    pts = pos[ok]
    gx = np.clip((pts[:, 0] * G).astype(int), 0, nx * G - 1)
    gy = np.clip((pts[:, 1] * G).astype(int), 0, ny * G - 1)
    hf = np.full((ny * G, nx * G), -1.0)
    np.maximum.at(hf, (gy, gx), pts[:, 2])
    # close pin-holes (cells hidden behind thin parts) inside the footprint
    occ = hf >= 0
    filled = ndi.binary_fill_holes(ndi.binary_closing(occ, iterations=1)) | occ
    if (filled & ~occ).any():
        idx = ndi.distance_transform_edt(~occ, return_distances=False, return_indices=True)
        hf = np.where(filled & ~occ, hf[idx[0], idx[1]], hf)
    hf = np.where(filled, np.ceil(np.maximum(hf, 0.02) / q) * q, -1.0)
    out = {}
    for key in keys(model):
        i, j, k = key
        lo = k * storey
        cell = hf[j * G:(j + 1) * G, i * G:(i + 1) * G]
        h = np.where(cell > lo, np.minimum(cell - lo, storey), 0.0)
        used = np.zeros_like(h, bool)
        bx = []
        for r in range(G):
            for c in range(G):
                if used[r, c] or h[r, c] <= 0:
                    continue
                v = h[r, c]
                c1 = c
                while c1 + 1 < G and not used[r, c1 + 1] and h[r, c1 + 1] == v:
                    c1 += 1
                r1 = r
                while r1 + 1 < G and all(not used[r1 + 1, cc] and h[r1 + 1, cc] == v for cc in range(c, c1 + 1)):
                    r1 += 1
                used[r:r1 + 1, c:c1 + 1] = True
                bx.append((c / G - 0.5, 0.0, r / G - 0.5, (c1 + 1) / G - 0.5, float(v), (r1 + 1) / G - 0.5))
        out[tuple(key)] = bx
    return out


if __name__ == "__main__":
    for a in sys.argv[1:]:
        print(a, len(slice_model(Path(a))), "pieces")
