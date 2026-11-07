"""
regen_mapfiles.py - re-write the in-game map files of an existing build without re-rendering cells:
optimise worldmap.xml (merge/simplify, one point per line), thin streets.xml, and move all Turkish
text (labels, district names) into translation JSON. Then copy them into the installed mod.

    python regen_mapfiles.py --out build_city
"""
import argparse
import re
import shutil
from pathlib import Path

from pz import worldmap as WM

MAP_ID = "Istanbul_1to3"
TOWN_FIX = {}


def read_worldmap(path):
    cells = {}
    txt = path.read_text(encoding="utf-8")
    for cm in re.finditer(r'<cell x="(-?\d+)" y="(-?\d+)">(.*?)</cell>', txt, re.S):
        key = (int(cm.group(1)), int(cm.group(2)))
        feats = []
        for fm in re.finditer(r'<geometry[^>]*>(.*?)</geometry><properties>(.*?)</properties>', cm.group(3), re.S):
            rings = [[(int(a), int(b)) for a, b in re.findall(r'x="(-?\d+)" y="(-?\d+)"', c)]
                     for c in re.findall(r'<coordinates>(.*?)</coordinates>', fm.group(1), re.S)]
            pts = rings if len(rings) > 1 else rings[0]
            props = tuple(re.findall(r'name="(\w+)" value="([^"]*)"', fm.group(2)))
            feats.append((props, pts))
        cells[key] = feats
    return cells


def read_streets(path):
    out = []
    txt = path.read_text(encoding="utf-8")
    for m in re.finditer(r'<street name="([^"]*)" width="(\d+)">(.*?)</street>', txt, re.S):
        pts = [(float(a), float(b)) for a, b in re.findall(r'x="([\d.-]+)" y="([\d.-]+)"', m.group(3))]
        name = (m.group(1).replace("&quot;", '"').replace("&apos;", "'").replace("&lt;", "<")
                .replace("&gt;", ">").replace("&amp;", "&"))
        out.append((name, int(m.group(2)), pts))
    return out


def read_labels(path):
    txt = path.read_text(encoding="utf-8")
    labels = []
    for blk in txt.split("symbol = symbolsAPI:addUntranslatedText(")[1:]:
        m = re.match(r'"((?:[^"\\]|\\.)*)", "([\w-]+)", (-?\d+), (-?\d+)\)', blk)
        text = m.group(1).replace('\\"', '"').replace("\\\\", "\\")
        sc = float(re.search(r"setScale\(([\d.]+)\)", blk).group(1))
        rot = float(re.search(r"setRotation\((-?[\d.]+)\)", blk).group(1))
        mz = float(re.search(r"setMinZoom\(([\d.]+)\)", blk).group(1))
        if m.group(2) == "text-town":
            text = TOWN_FIX.get(text, text)
        labels.append((text, m.group(2), int(m.group(3)), int(m.group(4)), sc, rot, mz))
    return labels


def read_regions(path):
    txt = path.read_text(encoding="utf-8")
    regions = []
    for m in re.finditer(r'\{ name = "([^"]*)", zoomX = (-?\d+), zoomY = (-?\d+), zoomS = [\d.]+,\s*points = \{(.*?)\n      \} \},', txt, re.S):
        pts = {}
        for pm in re.finditer(r'(\w+) = \{ (.*?) \},\n', m.group(4) + "\n"):
            pts[pm.group(1)] = [(int(a), int(b)) for a, b in re.findall(r'posX = (-?\d+), posY = (-?\d+)', pm.group(2))]
        regions.append({"name": m.group(1), "zoomX": int(m.group(2)), "zoomY": int(m.group(3)), "points": pts})
    return regions


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("build_city"))
    ap.add_argument("--mods-dir", type=Path, default=Path.home() / "Zomboid" / "mods")
    a = ap.parse_args()
    src = a.out / "mapfiles"
    new = a.out / "mapfiles_v2"
    if new.exists():
        shutil.rmtree(new)
    (new / "lua_shared").mkdir(parents=True)
    (new / "lua_client").mkdir(parents=True)

    import geopandas as gpd
    for nm in gpd.read_parquet(a.out / "osm" / "admin" / "admin.parquet").name:
        TOWN_FIX[nm.upper()] = nm.replace("i", "İ").replace("ı", "I").upper()  # Turkish dotted İ

    cells = read_worldmap(src / "worldmap.xml")
    n0 = sum(len(v) for v in cells.values())
    cells = WM.optimize_cells(cells)
    print(f"worldmap features {n0:,} -> {sum(len(v) for v in cells.values()):,}")
    WM.write_worldmap_xml(new / "worldmap.xml", cells)
    print("bin cells/features", WM.write_worldmap_bin(new / "worldmap.xml.bin", cells))

    streets = read_streets(src / "streets.xml")
    s2 = WM.filter_streets(streets)
    print(f"streets {len(streets):,} -> {len(s2):,}")
    WM.write_streets_xml(new / "streets.xml", s2)

    tr = {}
    labels = read_labels(src / "worldmap-annotations.lua")
    WM.write_annotations(new / "worldmap-annotations.lua", labels, tr)
    WM.write_streets_xml(new / WM.STREETS_FILE, s2)
    regions = read_regions(src / "lua_shared" / "IstanbulSpawnRegions.lua")
    titles = WM.write_spawn_folders(new / "spawns", regions, MAP_ID, "Istanbul 1:3")
    titles[MAP_ID] = {"title": "İstanbul 1:3",
                      "description": "İstanbul, OpenStreetMap verisinden 1:3 ölçekte. "
                                     "Harita verisi (c) OpenStreetMap katkıcıları, ODbL."}
    WM.write_translations_v2(new / "lua_shared", tr, titles)
    WM.write_client_lua(new / "lua_client" / "IstanbulMap.lua", MAP_ID)
    print(f"labels {len(labels)}, spawn folders {len(regions)}")

    # repackage the already-compiled lots as a standalone world
    import pz_lots as L
    from types import SimpleNamespace
    lots = a.out / "lots_compiled"
    xs, ys = set(), set()
    for f in lots.glob("*.lotheader"):
        x, y = f.stem.split("_")
        xs.add(int(x)); ys.add(int(y))
    off = (min(xs), min(ys))
    canvas = SimpleNamespace(w=(max(xs) - min(xs) + 1) * 256, h=(max(ys) - min(ys) + 1) * 256)
    m = L.write_mod(a.mods_dir, lots, canvas, None, off, title="Istanbul 1:3", extra_dir=new)
    print("installed ->", m)


if __name__ == "__main__":
    main()
