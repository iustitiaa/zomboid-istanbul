"""Install an already compiled build (pz_city.py --no-install) into the Zomboid mods folder.
    python install_build.py build_city2"""
import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parent / "pz"))
import pz_lots as L

out = Path(sys.argv[1])
canvas = SimpleNamespace(w=100 * L.CELL, h=61 * L.CELL)
m = L.write_mod(Path.home() / "Zomboid" / "mods", out / "lots", canvas, {}, (100, 5), title="Istanbul 1:3",
                extra_dir=out / "mapfiles")
print("Installed mod ->", m)
