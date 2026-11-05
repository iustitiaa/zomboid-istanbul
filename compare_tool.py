"""Side-by-side: real OSM footprints (scaled 1:3) vs generated buildings (ground floor rooms) + streets."""
import re, sys, geopandas as gpd
from PIL import Image, ImageDraw
from shapely.geometry import box
import pz_city as C
build, bbox, out = sys.argv[1], tuple(map(float, sys.argv[2:6])), sys.argv[6]
places = {"Besiktas": (41.0440, 29.0040), "Kadikoy": (40.9905, 29.0270)}
canvas = C.full_canvas(bbox, 3)
src = "build_city/osm/28.500_40.800_29.400_41.200"
b = gpd.read_parquet(f"{src}/buildings.parquet"); r = gpd.read_parquet(f"{src}/roads.parquet")
rows = []
for name, (lat, lon) in places.items():
    px, py = canvas.latlon_to_px(lat, lon); S = 170
    wx, wy = int(px) + 100 * 256, int(py) + 5 * 256; x0, y0 = wx - S, wy - S
    bb = box((canvas.x0 + px - S) * 3, (canvas.y_top - py - S) * 3, (canvas.x0 + px + S) * 3, (canvas.y_top - py + S) * 3)
    P = lambda x, y: ((x / 3 - canvas.x0) - px + S, (canvas.y_top - y / 3) - py + S)
    def roads(d):
        for g in r[r.intersects(bb)].geometry:
            if g.geom_type == "LineString": d.line([P(*c) for c in g.coords], fill=(120, 120, 120), width=2)
    real = Image.new("RGB", (2 * S, 2 * S), (205, 205, 195)); d = ImageDraw.Draw(real); roads(d)
    for g in b[b.intersects(bb)].geometry:
        for p in getattr(g, "geoms", [g]): d.polygon([P(*c) for c in p.exterior.coords], fill=(170, 70, 55))
    ours = Image.new("RGB", (2 * S, 2 * S), (205, 205, 195)); d = ImageDraw.Draw(ours); roads(d)
    for cx in range(x0 // 256, (x0 + 2 * S) // 256 + 1):
        for cy in range(y0 // 256, (y0 + 2 * S) // 256 + 1):
            try: t = open(f"{build}/lots/{cx}_{cy}.lotheader.source", encoding="utf-8").read()
            except FileNotFoundError: continue
            for i, m in enumerate(re.finditer(r"level = 0\n        rects = \d+\n        \{\n((?:            \d+,\d+,\d+,\d+\n)+)", t)):
                col = (170 + (i * 37) % 50, 60 + (i * 53) % 40, 50)
                for rx, ry, rw, rh in re.findall(r"(\d+),(\d+),(\d+),(\d+)", m.group(1)):
                    X, Y = cx * 256 + int(rx) - x0, cy * 256 + int(ry) - y0
                    d.rectangle([X, Y, X + int(rw) - 1, Y + int(rh) - 1], fill=col)
    im = Image.new("RGB", (4 * S + 10, 2 * S + 16), (255, 255, 255)); im.paste(real, (0, 16)); im.paste(ours, (2 * S + 10, 16))
    ImageDraw.Draw(im).text((4, 2), f"{name}: OSM gercek (sol) / yeni bizim (sag)", fill=(0, 0, 0)); rows.append(im)
f = Image.new("RGB", (rows[0].width, sum(i.height for i in rows)), (255, 255, 255)); y = 0
for i in rows: f.paste(i, (0, y)); y += i.height
f.resize((f.width * 2, f.height * 2), Image.NEAREST).save(out)
