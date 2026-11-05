"""contact_sheet.py SHEET [SHEET...] -> compare/sheet_<name>.png : every tile of a game tilesheet with its index."""
import sys
from pathlib import Path
sys.path[:0] = ["tools/pack", "pz"]
import pzpack, tiledefs
from PIL import Image, ImageDraw
TP = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media\texturepacks")
P = pzpack.Pack(TP / "Tiles2x.floor.pack", TP / "Tiles2x.pack")
d = tiledefs.load()
for sheet in sys.argv[1:]:
    idx = sorted(int(n.rsplit("_", 1)[1]) for n in d if n.rsplit("_", 1)[0] == sheet)
    cols = 10; w, h = 96, 192
    rows = -(-len(idx) // cols)
    img = Image.new("RGB", (cols * w, rows * h), (70, 75, 85))
    dr = ImageDraw.Draw(img)
    for k, i in enumerate(idx):
        im = P.get(f"{sheet}_{i}")
        x, y = (k % cols) * w, (k // cols) * h
        if im:
            img.paste(im.resize((w, h)), (x, y), im.resize((w, h)))
        dr.text((x + 3, y + 3), str(i), fill=(255, 255, 0))
        dr.rectangle([x, y, x + w - 1, y + h - 1], outline=(50, 50, 55))
    img.save(f"compare/sheet_{sheet}.png")
    print(sheet, len(idx))
