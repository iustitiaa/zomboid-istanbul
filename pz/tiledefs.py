"""Parse Project Zomboid *.tiles.txt definitions into {sprite_name: {prop: value}}."""
import re
from pathlib import Path

GAME_MEDIA = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media")


def load(paths=None):
    paths = paths or [GAME_MEDIA / "newtiledefinitions.tiles.txt"]
    out = {}
    for p in paths:
        cur_file = cols = None
        name = None
        for line in open(p, encoding="utf-8", errors="replace"):
            s = line.strip()
            if s.startswith("file = "):
                cur_file = s[7:]
            elif s.startswith("size = "):
                cols = int(s[7:].split(",")[0])
            elif s.startswith("xy = "):
                x, y = map(int, s[5:].split(","))
                name = f"{cur_file}_{y * cols + x}"
                out[name] = {}
            elif name and " = " in s or (name and s.endswith(" =")):
                k, _, v = s.partition(" =")
                out[name][k.strip()] = v.strip()
            elif s == "}" and name:
                pass
    return out
