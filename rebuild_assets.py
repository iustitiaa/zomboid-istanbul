"""Rebuild only the custom tile assets (sign boards + landmark tiles + Viewpoint geometry) of a build,
without re-rendering any map cell:  python rebuild_assets.py build_kadikoy"""
import sys
from pathlib import Path
import shapely
import pz_city as C

out = Path(sys.argv[1])
import json, os
if (out / "build.json").exists():                  # a 1:1 build: same canvas / landmark sizes as when it was made
    _m = json.loads((out / "build.json").read_text(encoding="utf-8"))
    os.environ["IST_CANVAS"] = ",".join(str(v) for v in (*_m["bbox"], _m["scale"]))
    C.LM.set_scale(_m["scale"])
BBOX = tuple(_m["bbox"]) if (out / "build.json").exists() else C.DEFAULT_BBOX
w, s, e, n = BBOX
margin = 0.01
bb = (w - margin, s - margin, e + margin, n + margin)
osm_dir = (out if (out / "build.json").exists() else Path("build_city")) / "osm"   # where pz_city cached it
cache = osm_dir / ("_".join(f"{v:.3f}" for v in BBOX))
pbf = C.HERE / "data" / "turkey-latest.osm.pbf"
details = C.osm_local.extract_details(pbf, bb, cache)
adm = C.osm_local.extract_admin(pbf, bb, osm_dir / "admin")["admin"]
area = adm[(adm.admin_level == 6) & adm.name.str.casefold().isin({"kadıköy"})]
reg = C.SG.build_registry(details, shapely.union_all(area.geometry.values), extra_within=C.LM.centres_utm(C.o))
print("signs:", len(reg))
nfr, npg = C.SG.build_assets(reg, out / "signs", extra=C.LM.assets(), placed=C.SG.used_sprites(out / "lots"))
print("tiles:", nfr, "pages:", npg)

import modelpack as MP
print("models:", MP.build(out / "signs", C.LM.OBJ_MODELS, C.LM.disabled))
