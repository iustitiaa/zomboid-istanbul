"""Install an already compiled build (pz_city.py --no-install) into the Zomboid mods folder.
    python install_build.py build_city3          (the whole city, 1:3)
    python install_build.py build_kadikoy        (Kadikoy 1:1)
The build's build.json (written by pz_city.py) gives the map id, title and canvas; older builds without one are
the whole city at 1:3."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parent / "pz"))
import pz_lots as L

out = Path(sys.argv[1])
meta = {"map_id": L.MAP_ID, "title": "Istanbul 1:3", "cells": [100, 61], "cell_offset": [100, 5]}
if (out / "build.json").exists():
    meta.update(json.loads((out / "build.json").read_text(encoding="utf-8")))
L.MAP_ID = meta["map_id"]
canvas = SimpleNamespace(w=meta["cells"][0] * L.CELL, h=meta["cells"][1] * L.CELL)
m = L.write_mod(Path.home() / "Zomboid" / "mods", out / "lots", canvas, {}, tuple(meta["cell_offset"]),
                title=meta["title"], extra_dir=out / "mapfiles")
print("Installed mod ->", m)
