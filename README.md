# Kadıköy 1:1 for Project Zomboid (B42)

> **Proje durduruldu (Aralık 2026).** Son durum: Kadıköy 1:1 derlenip oyuna kuruldu, ama oyunda test edilmedi.
> Diğer ilçelere geçilmedi. Kod olduğu gibi duruyor.
>
> **Project discontinued (December 2026).** Last state: Kadıköy 1:1 built and installed, never tested in game.
> No other districts were added. The code is left as it is.

**TR** · Kadıköy'ü OpenStreetMap verisinden **1:1 ölçekte** Project Zomboid Build 42 haritasına çeviren araç zinciri.
- Her OSM binası gerçek yerinde ve gerçek şekliyle duruyor.
- Simge yapılar gerçek boyutlarında: Şükrü Saracoğlu, Haydarpaşa, Süreyya Operası, iskele ve Boğa.
- Dükkanlarda parodi tabelalar var ve içleri ne dükkanı olduklarına göre döşeniyor.
- Binalarda İstanbul apartman cepheleri var ve daireler ayrı ayrı bölünmüş.
- Moda tramvayı da haritada.
- Her şey Viewpoint 3D modunda da görünüyor.

**EN** · A toolchain that turns Kadıköy (Istanbul) into a Project Zomboid Build 42 map from OpenStreetMap at **1:1 scale**.
- Every OSM building stands in its real place and shape.
- Landmarks are at their real size: Şükrü Saracoğlu stadium, Haydarpaşa station, Süreyya Opera, the pier and the Boğa statue.
- Shops carry parody signs and are fitted out by trade.
- Buildings have Istanbul apartment facades, and each one is split into separate flats.
- The Moda tram line is on the map.
- All of it also shows up in the Viewpoint first-person 3D mod.

![Altıyol](docs/img/kadikoy_altiyol.jpg)

| | |
|---|---|
| ![Bahariye](docs/img/kadikoy_bahariye.jpg) | ![Şükrü Saracoğlu](docs/img/kadikoy_stadyum.jpg) |
| ![Haydarpaşa](docs/img/kadikoy_haydarpasa.jpg) | ![Cepheler](docs/img/facades_apartments.jpg) |

## What's in it / Neler var

- **Map generator** (`pz_city.py`, `pz_lots.py`, `osm_to_pz.py`, `pz/streets.py`):
  - OSM roads, two-tile pavements with yellow-white curbs, parks and water become ground tiles.
  - Every OSM footprint becomes a building (`place_footprints`). Attached terraces stand wall to wall.
  - Dense block faces that OSM left unmapped are filled in (`infill_missing`).
  - Heights come from `building:levels`, or from the footprint's size when the tag is missing.
  - Region patch mode (`--patch-bbox … --patch-into …`) rebuilds a single area.
- **Interiors** (`pz/interiors.py`, `pz/shopfit.py`):
  - Each apartment has a stair hall and is split into separate flats and rooms.
  - Shops are fitted out by trade with vanilla furniture, so the loot fits: a market gets shelves, a pharmacy gets medicine.
- **Landmarks** (`pz/landmarks.py`): their sizes scale with the map (`K`). They include the stadium, Haydarpaşa with its cone roofs, the opera, the piers and the Boğa.
- **Signs** (`pz/signs.py`, `pz/brands.py`, `pz/icons.py`):
  - Shop names come from OSM.
  - Brands appear as one-letter parodies, each with its own logo and font: DİM, Yaqı Kredi, Starbocks, Burger Kong …
  - Shops also get blade signs and upper-floor banners.
- **Facades and street life** (`pz/facades.py`, `pz/streetlife.py`):
  - Istanbul plaster in ten colours, plus brick facades.
  - Shop fronts with roller shutters (kepenk), bay windows (cumba), balconies, awnings, AC units and market stalls.
- **Viewpoint support**:
  - Custom objects are real OBJ models in a Viewpoint model pack (`pz/modelpack.py`, `tools/blender_obj.py`).
  - Custom tiles get shapes in `tileGeometry.txt`. A small ZombieBuddy Java bridge (`tools/java/src`) loads them.

## Building / Derleme

Requirements:
- Python 3.12 and `pip install -r requirements.txt`.
- Project Zomboid B42 (Steam). The game's own tile packs and definitions are read from the install.
- PZWorldEd from the [PZ Mapping Tools](https://theindiestone.com/forums/), placed in `tools/PZ_Mapping_Tools/`.
- Blender 4+/5, run headless for the objects.
- A JDK, only needed to rebuild the Viewpoint bridge.
- `data/turkey-latest.osm.pbf` from [Geofabrik](https://download.geofabrik.de/europe/turkey.html).

```bash
python pz_city.py --out build_kadikoy --no-install --bbox 29.0148 40.95 29.1112 41.0123 --scale 1 --max-levels 8 --map-id Kadikoy_1to1 --title "Kadıköy 1:1" --districts Kadıköy --sign-districts Kadıköy
python install_build.py build_kadikoy        # copies into ~/Zomboid/mods (game closed)
python rebuild_assets.py build_kadikoy       # sign / landmark tiles and the model pack only
python iso_preview.py build_kadikoy/lots X Y W H out.png --pack build_kadikoy/signs/IstanbulSigns.pack
```

The build is about 9 GB and is not in this repository. It is generated from the steps above.

## Data, assets and licences / Veri, grafik ve lisanslar

- **Code**: MIT (see `LICENSE`).
- **Map data**: © OpenStreetMap contributors, under the [ODbL](https://www.openstreetmap.org/copyright).
  - The map files built from it are a derived database.
  - They must be shared under the ODbL, with attribution.
- **Project Zomboid** is © The Indie Stone. This repository holds no game files.
  - Some tiles (facades, walls) are made at build time by repainting the game's own sprites.
  - Those generated packs are not committed. They ship only inside the Workshop mod.
- **Brand signs** are parodies drawn from scratch. No real logos are used.
- **Not included**: Street View and satellite imagery. They were used only as visual reference.
