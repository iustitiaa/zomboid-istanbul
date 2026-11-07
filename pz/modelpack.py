"""
modelpack.py - real 3D models for Viewpoint (the way Real USA does it), instead of projected sprite geometry.

Viewpoint draws a sprite bound in a model pack as that model (own mesh, own texture) instead of meshing the
sprite. A pack is media/modelpacks/<id>/pack.properties + OBJ/MTL/PNG files, registered from Lua with
Viewpoint.ModelPacks.register(modId, manifest).
  model.<name>=<file.obj>
  bind.<sprite>=<model>,<degrees>,<x>,<y>,<z>,<scale>
OBJ convention: Z up, +X east, +Y south, 1 unit = 1 tile, origin at the bound sprite's tile centre on its floor.

Each sliced Blender object (pz/slicer.py) is exported once (tools/blender_obj.py --obj, origin at the NW corner
of its footprint). The whole model is bound to one anchor piece (lowest level, first tile) and shifted onto
that tile; every other piece of the object is bound to an empty model so it draws nothing in 3D.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
OBJ_DIR = HERE / "build_assets" / "obj"
PACK_ID = "istanbul_models"
STOREY = 2.4495
LUA = """-- Istanbul_1to3: our own objects as real 3D models in Viewpoint's first-person view (client only, optional).
-- The isometric game uses the tiles either way; without Viewpoint this file does nothing.
if isServer() then return end
local MANIFESTS = { "media/modelpacks/istanbul_models/pack.properties" }
local done = {}
local function register()
    if not Viewpoint or not Viewpoint.ModelPacks then return end
    for _, path in ipairs(MANIFESTS) do
        if not done[path] then
            local ok, res = pcall(Viewpoint.ModelPacks.register, "Istanbul_1to3", path)
            if ok and res then
                done[path] = true
                print("[Istanbul_1to3] Viewpoint models registered: " .. path)
            elseif not ok then
                print("[Istanbul_1to3] Viewpoint models not registered: " .. tostring(res))
            end
        end
    end
end
register()
Events.OnGameBoot.Add(register)
Events.OnGameStart.Add(register)
"""


def build(out_dir: Path, models, disabled=lambda m: False):
    """Write the pack into out_dir/modelpacks/<PACK_ID>/ and the Lua loader into out_dir/lua/. Returns counts."""
    import slicer
    pack = out_dir / "modelpacks" / PACK_ID
    if pack.exists():
        shutil.rmtree(pack)
    pack.mkdir(parents=True)
    (pack / "empty.obj").write_text("# nothing: the object is drawn by its anchor tile's model\n"
                                    "v 0 0 0\nv 0 0 0\nv 0 0 0\nf 1 2 3\n")
    lines = ["# Istanbul_1to3 objects for Viewpoint's 3D view: our own Blender models (tools/blender_obj.py --obj).",
             "# Z up, +X east, +Y south, 1 unit = 1 tile, origin at the bound tile's centre on its floor.",
             f"id={PACK_ID}", "name=Istanbul 1:3 objects", "model.empty=empty.obj"]
    nm = nb = 0
    for model in models:
        src = OBJ_DIR / f"{model}.obj"
        if disabled(model) or not src.exists():
            continue
        keys = slicer.keys(model)
        if not keys:
            continue
        ai, aj, ak = min(keys, key=lambda k: (k[2], k[1], k[0]))
        dx, dy, dz = ai + 0.5, aj + 0.5, ak * STOREY
        out = []
        for ln in src.read_text().splitlines():
            if ln.startswith("v "):
                _, x, y, z = ln.split()
                ln = f"v {float(x) - dx:.5f} {float(y) - dy:.5f} {float(z) - dz:.5f}"
            out.append(ln)
        (pack / f"{model}.obj").write_text("\n".join(out) + "\n")
        shutil.copy2(OBJ_DIR / f"{model}.mtl", pack / f"{model}.mtl")
        shutil.copy2(OBJ_DIR / f"{model}_pal.png", pack / f"{model}_pal.png")
        lines.append(f"model.{model}={model}.obj")
        nm += 1
        for n, k in enumerate(keys):
            spr = f"ist_lm_obj_{model}_{n}"
            lines.append(f"bind.{spr}={model if tuple(k) == (ai, aj, ak) else 'empty'},0,0,0,0,1")
            nb += 1
    (pack / "pack.properties").write_text("\n".join(lines) + "\n", encoding="utf-8")
    lua = out_dir / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "Istanbul_Viewpoint.lua").write_text(LUA, encoding="utf-8")
    return nm, nb
