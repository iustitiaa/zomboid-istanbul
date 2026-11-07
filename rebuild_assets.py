"""Rebuild only the custom tile assets (sign boards + landmark tiles + Viewpoint geometry) of a build,
without re-rendering any map cell:  python rebuild_assets.py build_city3"""
import sys
from pathlib import Path
import shapely
import pz_city as C

out = Path(sys.argv[1])
args = C.argparse.ArgumentParser if False else None
w, s, e, n = C.DEFAULT_BBOX
margin = 0.01
bb = (w - margin, s - margin, e + margin, n + margin)
cache = Path("build_city") / "osm" / ("_".join(f"{v:.3f}" for v in C.DEFAULT_BBOX))
pbf = C.HERE / "data" / "turkey-latest.osm.pbf"
details = C.osm_local.extract_details(pbf, bb, cache)
adm = C.osm_local.extract_admin(pbf, bb, Path("build_city") / "osm" / "admin")["admin"]
area = adm[(adm.admin_level == 6) & adm.name.str.casefold().isin({"kadıköy"})]
reg = C.SG.build_registry(details, shapely.union_all(area.geometry.values), extra_within=C.LM.centres_utm(C.o))
print("signs:", len(reg))
nfr, npg = C.SG.build_assets(reg, out / "signs", extra=C.LM.assets(), placed=C.SG.used_sprites(out / "lots"))
print("tiles:", nfr, "pages:", npg)

import modelpack as MP
print("models:", MP.build(out / "signs", C.LM.OBJ_MODELS, C.LM.disabled))
