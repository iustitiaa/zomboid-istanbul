# Istanbul for Project Zomboid (B42)

**TR** · İstanbul'un tamamını OpenStreetMap verisinden 1:3 ölçekte Project Zomboid Build 42 haritasına
çeviren araç zinciri. Altı ilçe (Kadıköy, Beşiktaş, Fatih, Beyoğlu, Üsküdar, Sarıyer) ayrıca elle
düzenlendi. Simge yapılar, gerçek dükkan tabelaları, İstanbul apartman cepheleri ve tramvay hatları var.
Viewpoint 3D modunda da görünüyor.

**EN** · A toolchain that turns the whole of Istanbul into a Project Zomboid Build 42 map from OpenStreetMap
at 1:3 scale. Six districts get extra hand work: landmarks, real shop signs, Istanbul apartment facades and
tram lines. All of it also shows up in the Viewpoint first-person 3D mod.

![Kadıköy, Boğa / Altıyol](docs/img/kadikoy_boga.jpg)

| | |
|---|---|
| ![Bahariye](docs/img/bahariye_tram.jpg) | ![Beyoğlu](docs/img/beyoglu.jpg) |
| ![Fatih](docs/img/fatih.jpg) | ![Sarıyer](docs/img/sariyer.jpg) |

## What's in it / Neler var

- **City generator** (`pz_city.py`, `pz_lots.py`, `osm_to_pz.py`, `pz/blocks.py`, `pz/streets.py`):
  - OSM roads, sidewalks, parks and water become ground tiles.
  - Real footprints become buildings. Block fill makes continuous street walls of apartments, with heights from `building:levels`.
  - Shops come from OSM POIs. Lot sources and the world map are written out and compiled with PZWorldEd.
  - Region patch mode (`--patch-bbox … --patch-into …`) rebuilds a single district.
- **Landmarks** (`pz/landmarks.py`):
  - Kadıköy: Fenerbahçe stadium, Haydarpaşa, Süreyya Opera, the Boğa statue.
  - Beşiktaş: Dolmabahçe, Çırağan, Tüpraş Stadium.
  - Fatih: Ayasofya, Sultanahmet, Süleymaniye, Kapalıçarşı.
  - Beyoğlu: Galata, Taksim and AKM.
  - Üsküdar and Sarıyer: Kız Kulesi, Çamlıca, Rumeli Hisarı.
- **Blender objects** (`tools/blender_obj.py` + `pz/slicer.py`):
  - Domes, minarets, towers, statues, trams, benches, bus shelters and balconies are rendered headless.
  - Renders use an orthographic 2:1 camera with a position pass.
  - Each render is cut into per-tile, per-level sprites.
- **Facades** (`pz/facades.py`):
  - Istanbul plaster in ten colours with storey bands, roller-shutter boxes and marble sills.
  - Landmark styles: palace marble, neoclassical, rusticated stone, Ottoman ashlar with arched windows, brick and stone bands, rubble.
- **Street life** (`pz/urban.py`, `pz/signs.py`, `pz/trams.py`):
  - Shop boards with OSM names (text only, no logos).
  - Benches and bins with each municipality's name.
  - Tram rails drawn from the real line geometry. Bahariye gets its painted bollard balls.
- **Viewpoint support**:
  - `tileGeometry.txt` gives 3D shapes for every custom tile: height fields from the position pass, plus hand-made boxes.
  - A small ZombieBuddy Java bridge (`tools/java/src`) merges these shapes into the game's geometry.

## Building / Derleme

Requirements:
- Python 3.12 and `pip install -r requirements.txt`
- Project Zomboid B42 (Steam). The game's own tile packs and tile definitions are read from the install.
- PZWorldEd from the [PZ Mapping Tools](https://theindiestone.com/forums/) package. It goes in `tools/PZ_Mapping_Tools/`.
- Blender 4+/5, used headless for the objects.
- A JDK, only to rebuild the Viewpoint bridge.
- `data/turkey-latest.osm.pbf` from [Geofabrik](https://download.geofabrik.de/europe/turkey.html).

```bash
python pz_city.py --out build_city3 --no-install --max-levels 6        # whole city (hours)
python pz_city.py --out build_patch --no-install --patch-bbox 29.012 40.950 29.112 41.013 --patch-into build_city3
python install_build.py build_city3                                     # copy into ~/Zomboid/mods (game closed)
python iso_preview.py build_city3/lots X Y W H out.png --pack build_city3/signs/IstanbulSigns.pack
```

Blender objects: `blender -b -P tools/blender_obj.py -- MODEL build_assets/MODEL`, then `python pz/slicer.py build_assets/MODEL`.

## Data, assets and licences / Veri, grafik ve lisanslar

- **Code**: MIT (see `LICENSE`).
- **Map data**: © OpenStreetMap contributors, under the [ODbL](https://www.openstreetmap.org/copyright).
  Map files built from it are a derived database and must be shared under the ODbL with attribution.
- **Project Zomboid** is © The Indie Stone. This repository holds no game files.
  - Several tiles (facades, walls) are generated at build time by repainting the game's own wall sprites.
  - Those generated packs are not committed. They ship only inside the Workshop mod, under the game's modding terms.
- **Not included**:
  - Street View and 3B İstanbul imagery. These were used only as visual reference while hand-building districts.
  - Third-party tools.
- Shop names appear as plain text from OSM. No brand logos are used.
