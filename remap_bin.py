"""Re-optimise the world map of an existing build and copy worldmap.xml.bin into the installed mod."""
import shutil, sys
from pathlib import Path
from pz import worldmap as WM
from regen_mapfiles import read_worldmap

out = Path(sys.argv[1] if len(sys.argv) > 1 else "build_city") / "mapfiles"
cells = read_worldmap(out / "worldmap.xml")
print("before", sum(len(v) for v in cells.values()), "features,", sum(len(p) for v in cells.values() for _, p in v), "points")
cells = WM.optimize_cells(cells)
print("after ", sum(len(v) for v in cells.values()), "features,", sum(len(p) for v in cells.values() for _, p in v), "points")
WM.write_worldmap_xml(out / "worldmap.xml", cells)
print(WM.write_worldmap_bin(out / "worldmap.xml.bin", cells))
dst = Path.home() / "Zomboid/mods/Istanbul_1to1/common/media/maps/Istanbul_1to1/worldmap.xml.bin"
shutil.copy2(out / "worldmap.xml.bin", dst)
print("installed", dst, dst.stat().st_size)
