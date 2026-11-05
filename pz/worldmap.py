"""
worldmap.py - in-game map data for the generated city (Build 42 formats, verified against
vanilla 'Muldraugh, KY'):

  worldmap.xml              <world><cell x y> (300-tile grid!) <feature> Polygon + properties.
                            Styles in ISMapDefinitions.lua filter on: water=river, natural=forest,
                            highway=primary|secondary|tertiary|trail, railway=*, building=<type>.
  streets.xml               <streets><street name width><points><point x y/> (absolute tiles)
  worldmap-annotations.lua  return function(mapUI) ... symbolsAPI:addUntranslatedText(text, layer, x, y)

Plus the spawn-region override: districts (ilce) become the spawn list instead of Kentucky towns.
"""
from __future__ import annotations

import math
from collections import defaultdict
from xml.sax.saxutils import quoteattr

import numpy as np
import shapely
from shapely.geometry import LineString, MultiLineString, Polygon, box
from shapely.ops import linemerge

MAPCELL = 300          # the world map still uses the legacy 300-tile grid

ROAD_CLASS = {
    "motorway": "primary", "motorway_link": "primary", "trunk": "primary", "trunk_link": "primary",
    "primary": "primary", "primary_link": "primary",
    "secondary": "secondary", "secondary_link": "secondary", "tertiary": "secondary", "tertiary_link": "secondary",
    "unclassified": "tertiary", "residential": "tertiary", "living_street": "tertiary", "service": "tertiary",
}

BUILDING_TYPE_BY_ROOM = {
    "restaurant": "RestaurantsAndEntertainment", "cafe": "RestaurantsAndEntertainment",
    "bakery": "RestaurantsAndEntertainment",
    "grocery": "RetailAndCommercial", "generalstore": "RetailAndCommercial", "clothesstore": "RetailAndCommercial",
    "electronicsstore": "RetailAndCommercial", "office": "RetailAndCommercial", "pharmacy": "Medical",
    "policeoffice": "CommunityServices", "firestorage": "CommunityServices", "hall": "CommunityServices",
    "church": "CommunityServices", "hospitalroom": "Medical", "medicalroom": "Medical",
}

WATER_LABELS = [   # (text, lat, lon, layer, scale, rotation)
    ("Marmara Denizi", 40.930, 28.900, "text-water-nofade", 3.0, 0.0),
    ("İstanbul Boğazı", 41.085, 29.055, "text-water-nofade", 2.0, 300.0),
    ("Haliç", 41.035, 28.950, "text-water-nofade", 1.2, 330.0),
    ("Küçükçekmece Gölü", 41.010, 28.755, "text-water-nofade", 1.2, 0.0),
]


def building_type(plan) -> str:
    if plan.get("amenity") in ("hospital", "clinic", "pharmacy"):
        return "Medical"
    if plan.get("amenity") in ("police", "fire_station"):
        return "CommunityServices"
    return BUILDING_TYPE_BY_ROOM.get(plan["rooms"][0], "Residential")


class ToWorld:
    """Scaled-canvas coordinates (y up) or region pixel coords (y down) -> absolute game tiles."""

    def __init__(self, canvas_x0, canvas_ytop, cell_off, cell=256):
        self.xoff = -canvas_x0 + cell_off[0] * cell
        self.yoff = canvas_ytop + cell_off[1] * cell

    def geom(self, g):
        return shapely.affinity.affine_transform(g, [1, 0, 0, -1, self.xoff, self.yoff])


def _polys(g):
    if g is None or g.is_empty:
        return
    if isinstance(g, Polygon):
        yield g
    elif hasattr(g, "geoms"):
        for p in g.geoms:
            yield from _polys(p)


def cell_features(features, core_box):
    """features: [(props_tuple, geometry in world tiles)] -> {(cx, cy): [(props, [[x,y],...])]}.
    Only the part inside core_box is kept so neighbouring regions never duplicate features."""
    out = defaultdict(list)
    for props, g in features:
        if g is None or g.is_empty:
            continue
        g = g.intersection(core_box)
        if g.is_empty:
            continue
        minx, miny, maxx, maxy = g.bounds
        for cx in range(int(minx // MAPCELL), int(maxx // MAPCELL) + 1):
            for cy in range(int(miny // MAPCELL), int(maxy // MAPCELL) + 1):
                cb = box(cx * MAPCELL, cy * MAPCELL, (cx + 1) * MAPCELL, (cy + 1) * MAPCELL)
                part = g.intersection(cb)
                for p in _polys(part):
                    if p.area < 3:
                        continue
                    p = p.simplify(0.8)
                    if p.is_empty or not isinstance(p, Polygon):
                        continue
                    ox, oy = cx * MAPCELL, cy * MAPCELL
                    rings = [_ring(p.exterior.coords, 10 ** 6, ox, oy)]
                    rings += [r for r in (_ring(h.coords, 10 ** 6, ox, oy) for h in p.interiors) if len(r) >= 3]
                    if len(rings[0]) >= 3:
                        out[(cx, cy)].append((props, rings if len(rings) > 1 else rings[0]))
    return out


def rect_union(mask, x0w, y0w, rects_of):
    """Union of a boolean grid's row-run rectangles, offset to world tiles."""
    if not mask.any():
        return None
    rects = [box(x0w + x, y0w + y, x0w + x + w, y0w + y + h) for x, y, w, h in rects_of(mask)]
    return shapely.union_all(rects)


def _ring(coords, hi, ox=0, oy=0):
    q = []
    for x, y in list(coords)[:-1]:
        t = (int(round(min(hi, max(0, x - ox)))), int(round(min(hi, max(0, y - oy)))))
        if not q or q[-1] != t:
            q.append(t)
    if len(q) > 1 and q[0] == q[-1]:
        q.pop()
    return q


def _rings(pts):
    """Feature geometry is either one ring [(x, y), ...] or [outer, hole, ...]."""
    return pts if pts and isinstance(pts[0], list) else [pts]


BLD_MAP = (("building", "Residential"),)
KEEP_BLD_TYPES = {"Medical", "CommunityServices"}


def optimize_cells(cells, min_area=(("highway", 60), ("building", 100), ("natural", 80), ("water", 30))):
    """Merge each map cell's same-typed polygons (closing joins touching buildings / road pieces),
    simplify, and drop tiny bits. Every polygon is loaded and triangulated by the map screen, the HUD
    minimap and terrain mods (RollingHills reads every outline at game start), so keep the count low:
    ordinary buildings of every type merge into one block outline per city block; only hospitals and
    police / fire stations keep their own colour."""
    min_a = dict(min_area)
    out = {}
    for key, feats in cells.items():
        groups = defaultdict(list)
        for props, pts in feats:
            rs = _rings(pts)
            if len(rs[0]) >= 3:
                if props[0][0] == "building" and props[0][1] not in KEEP_BLD_TYPES:
                    props = BLD_MAP
                groups[props].append(Polygon(rs[0], rs[1:]))
        res = []
        for props, polys in groups.items():
            kind = props[0][0]
            if props in ((("highway", "trail"),), (("highway", "tertiary"),)):
                # footpaths: noise; tertiary streets: ~90k OSM way pieces, far past what the map renderer
                # handles - side streets still read as the gaps between building blocks (plus their names)
                continue
            g = shapely.union_all([p.buffer(0) for p in polys])
            r = 2.5 if kind == "building" else 1.0       # join attached buildings into block outlines
            g = g.buffer(r, join_style=2).buffer(-r, join_style=2).simplify(2.0 if kind == "building" else 1.5)
            for p in _polys(g):
                if p.area < min_a.get(kind, 10):
                    continue
                ring = _ring(p.exterior.coords, 300)
                if len(ring) < 3:
                    continue
                # only roads keep (big) holes - a road loop around a block; write_worldmap_bin cuts them into
                # hole-free pieces. Everything else: holes filled (courtyards / islands are map noise).
                holes = [_ring(h.coords, 300) for h in p.interiors
                         if kind == "highway" and Polygon(h).area >= 150] if kind == "highway" else []
                holes = [h for h in holes if len(h) >= 3]
                res.append((props, [ring] + holes if holes else ring))
        if res:
            out[key] = res
    return out


def _dehole(p, depth=0):
    """Split a polygon with holes into hole-free pieces by cutting through each hole (the game's map
    renderer mis-handles multi-ring polygons: index buffer overflow, then a GPU driver crash)."""
    if not p.interiors or depth > 40:
        yield p
        return
    hx = Polygon(p.interiors[0]).centroid.x
    minx, miny, maxx, maxy = p.bounds
    for half in (box(minx - 1, miny - 1, hx, maxy + 1), box(hx, miny - 1, maxx + 1, maxy + 1)):
        for q in _polys(p.intersection(half)):
            yield from _dehole(q, depth + 1)


def write_worldmap_bin(path, cells300, cell=256):
    """worldmap.xml.bin (format 'IGMB' v2, reverse-engineered from zombie.worldMap.WorldMapBinary and
    verified against vanilla Muldraugh): little-endian; the game loads it far faster than the XML (which it
    DOM-parses on a worker thread - for a city this size that never finished in game).
      magic 'IGMB', int version=2, int cellSize=256, int w, int h, string table (int n; n x (short len, utf8)),
      w*h cell slots: int x (-1 = empty) | int x, int y, int nFeatures, features:
        short typeIdx, byte nParts, parts: (short nPoints, nPoints x (short x, short y) cell-local),
        byte nProps, nProps x (short keyIdx, short valueIdx)"""
    import struct
    from shapely.geometry import box as _box
    out = defaultdict(list)
    for (cx, cy), feats in cells300.items():
        ox, oy = cx * MAPCELL, cy * MAPCELL
        for props, pts in feats:
            rs = _rings(pts)
            g = Polygon([(x + ox, y + oy) for x, y in rs[0]], [[(x + ox, y + oy) for x, y in h] for h in rs[1:]])
            if not g.is_valid:
                g = g.buffer(0)
            minx, miny, maxx, maxy = g.bounds
            for bx in range(int(minx // cell), int((maxx - 1e-9) // cell) + 1):
                for by in range(int(miny // cell), int((maxy - 1e-9) // cell) + 1):
                    part = g.intersection(_box(bx * cell, by * cell, (bx + 1) * cell, (by + 1) * cell))
                    for p in (d for pp in _polys(part) for d in _dehole(pp)):
                        if p.area < 1:
                            continue
                        q = _ring(p.exterior.coords, cell, bx * cell, by * cell)
                        if len(q) >= 3:
                            out[(bx, by)].append((props, [q]))
    strings, index = [], {}

    def sid(s):
        if s not in index:
            index[s] = len(strings)
            strings.append(s)
        return index[s]
    sid("Polygon")
    body = bytearray()
    for (bx, by) in sorted(out):
        feats = out[(bx, by)]
        body += struct.pack("<iii", bx, by, len(feats))
        for props, q in feats:
            body += struct.pack("<hB", sid("Polygon"), len(q))
            for r in q:
                body += struct.pack("<h", len(r))
                body += struct.pack(f"<{2 * len(r)}h", *[v for xy in r for v in xy])
            body += struct.pack("<B", len(props))
            for k, v in props:
                body += struct.pack("<hh", sid(k), sid(v))
    head = bytearray(b"IGMB") + struct.pack("<iiii", 2, cell, len(out), 1)
    head += struct.pack("<i", len(strings))
    for s in strings:
        b = s.encode("utf-8")
        head += struct.pack("<h", len(b)) + b
    with open(path, "wb") as f:
        f.write(head + body)
    return len(out), sum(len(v) for v in out.values())


def write_worldmap_xml(path, cells):
    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<world version="1.0">\n')
        for (cx, cy) in sorted(cells):
            f.write(f'<cell x="{cx}" y="{cy}">\n')
            for props, pts in cells[(cx, cy)]:
                f.write('<feature><geometry type="Polygon">')
                # One point per line: WorldMapXML sizes its point buffer from the child-node count
                # (text nodes included), so points packed on one line overflow it (IndexOutOfBounds).
                for r in _rings(pts):
                    f.write('<coordinates>\n' + "".join(f'<point x="{x}" y="{y}"/>\n' for x, y in r)
                            + '</coordinates>')
                f.write('</geometry><properties>')
                f.write("".join(f'<property name="{k}" value="{v}"/>' for k, v in props))
                f.write('</properties></feature>\n')
            f.write('</cell>\n')
        f.write('</world>\n')


def filter_streets(streets, min_len=300.0):
    """Keep only streets long enough to matter on the map screen (every one is a rendered label)."""
    def length(pts):
        return sum(math.dist(pts[i - 1], pts[i]) for i in range(1, len(pts)))
    return [s for s in streets if length(s[2]) >= min_len]


def streets_from_lines(named, core_box):
    """named: [(name, width, LineString world)] -> merged, clipped street polylines."""
    by_name = defaultdict(list)
    width = {}
    for name, w, g in named:
        g = g.intersection(core_box)
        if g.is_empty:
            continue
        by_name[name].append(g)
        width[name] = max(width.get(name, 0), w)
    out = []
    for name, parts in by_name.items():
        merged = shapely.union_all(parts) if len(parts) > 1 else parts[0]
        if isinstance(merged, MultiLineString) or merged.geom_type == "GeometryCollection":
            try:
                merged = linemerge(merged)
            except ValueError:
                pass
        lines = merged.geoms if isinstance(merged, MultiLineString) or hasattr(merged, "geoms") else [merged]
        for ln in lines:
            if not isinstance(ln, LineString) or ln.length < 12:
                continue
            ln = ln.simplify(1.0)
            out.append((name, int(max(3, min(17, round(width[name])))), [(round(x, 1), round(y, 1)) for x, y in ln.coords]))
    return out


def write_streets_xml(path, streets):
    with open(path, "w", encoding="utf-8") as f:
        f.write('<streets version="1">\n')
        for name, w, pts in streets:
            f.write(f'    <street name={quoteattr(name)} width="{w}">\n        <points>\n')
            f.writelines(f'            <point x="{x:.1f}" y="{y:.1f}"/>\n' for x, y in pts)
            f.write('        </points>\n    </street>\n')
        f.write('</streets>\n')


def _lua_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_translations(lua_shared_dir, entries):
    """Non-ASCII text in mod Lua sources is mangled by the game's Lua loader (Beşiktaş -> Be_ikta_),
    so every Turkish string goes through a UTF-8 JSON translation file and getText()."""
    import json
    for lang in ("EN", "TR"):
        d = lua_shared_dir / "Translate" / lang
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "IG_UI.json", "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=4)


def write_annotations(path, labels, translations):
    """labels: [(text, layer, x, y, scale, rotation, minzoom)]; texts are added to `translations`."""
    lines = ["return function(mapUI)", "\tlocal mapAPI = mapUI.javaObject:getAPIv3()",
             "\tlocal symbolsAPI = mapAPI:getSymbolsAPIv2()", "\tlocal symbol"]
    for i, (text, layer, x, y, scale, rot, minzoom) in enumerate(labels):
        key = f"IGUI_IstLbl_{i}"
        translations[key] = text
        lines += [f"\tsymbol = symbolsAPI:addUntranslatedText(getText(\"{key}\"), \"{layer}\", {int(x)}, {int(y)})",
                  "\tsymbol:setRGBA(0.000, 0.000, 0.000, 0.000)", f"\tsymbol:setScale({scale:.3f})",
                  "\tsymbol:setAnchor(0.50, 0.50)", f"\tsymbol:setRotation({rot:.1f})",
                  "\tsymbol:setMatchPerspective(true)", "\tsymbol:setApplyZoom(true)",
                  f"\tsymbol:setMinZoom({minzoom:.2f})", "\tsymbol:setMaxZoom(24.00)",
                  "\tsymbol:setUserDefined(false)", ""]
    lines.append("end")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def write_spawn_lua(shared_path, client_path, regions, map_dir, translations):
    """regions: [{name, zoomX, zoomY, points: {prof: [(x, y)]}}]; names go to `translations`."""
    out = ["-- Generated: Istanbul districts used as the new-game spawn list.", "IstanbulSpawnRegions = {"]
    for i, r in enumerate(regions):
        key = f"IGUI_IstDistrict_{i}"
        translations[key] = r["name"]
        out.append(f"    {{ key = \"{key}\", zoomX = {r['zoomX']}, zoomY = {r['zoomY']}, zoomS = 15.0,")
        out.append("      points = {")
        for prof, pts in r["points"].items():
            body = ", ".join(f"{{ posX = {x}, posY = {y}, posZ = 0 }}" for x, y in pts)
            out.append(f"        {prof} = {{ {body} }},")
        out.append("      } },")
    out.append("}")
    with open(shared_path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    client = f'''-- Generated: replace the Kentucky spawn towns with Istanbul districts.
require "IstanbulSpawnRegions"

local function copyRegions()
    local t = {{}}
    for i, r in ipairs(IstanbulSpawnRegions) do
        t[i] = {{ name = getText(r.key), points = r.points, zoomX = r.zoomX, zoomY = r.zoomY, zoomS = r.zoomS }}
    end
    return t
end

local origGet = SpawnRegionMgr.getSpawnRegions
function SpawnRegionMgr.getSpawnRegions()
    if isClient() or not IstanbulSpawnRegions or #IstanbulSpawnRegions == 0 then
        return origGet()
    end
    local regions = copyRegions()
    triggerEvent("OnSpawnRegionsLoaded", regions)
    return regions
end

Events.OnGameBoot.Add(function()
    if not MapSpawnSelect or MapSpawnSelect.__istanbul then return end
    MapSpawnSelect.__istanbul = true
    local origFill = MapSpawnSelect.fillList
    MapSpawnSelect.fillList = function(self, ...)
        local r = origFill(self, ...)
        pcall(function()
            self.mapPanel:initMapData("media/maps/{map_dir}")
            -- fillList sized the panel before any data existed (0x0 = hidden); size it again now
            self.mapPanel.hasResetView = false
            self:recalculateMapSize()
        end)
        for _, it in ipairs(self.listbox.items) do
            local d = it.item
            if d and d.region and d.region.zoomX then
                d.zoomX, d.zoomY, d.zoomS = d.region.zoomX, d.region.zoomY, d.region.zoomS
            end
        end
        return r
    end
end)
'''
    with open(client_path, "w", encoding="utf-8") as f:
        f.write(client)


# ---------------------------------------------------------------------------------------------
# Standalone world (the Real USA layout): spawn districts as map folders, translated titles,
# street names loaded only by the map UI.
# ---------------------------------------------------------------------------------------------
_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜâÂîÎûÛ", "cgiosuCGIOSUaAiIuU")
STREETS_FILE = "istanbul_streets.xml"   # NOT streets.xml: the game would also turn those into Nav zones


def ascii_name(s):
    return s.translate(_ASCII)


def write_spawn_folders(spawn_root, regions, map_id, title):
    """One folder per district: map.info (lots=<map_id>) + spawnpoints.lua. Returns {folder: json} with the
    Turkish title/description for Translate/<LANG>/<folder>.json (map.info stays ASCII)."""
    out = {}
    for i, r in enumerate(regions, 1):
        folder = f"IST Spawn {i:02d} {ascii_name(r['name'])}"
        d = spawn_root / folder
        d.mkdir(parents=True, exist_ok=True)
        (d / "map.info").write_text(
            f"title={ascii_name(r['name'])}\nlots={map_id}\nfixed2x=true\n"
            f"description={ascii_name(r['name'])}, {title}\nzoomX={r['zoomX']}\nzoomY={r['zoomY']}\nzoomS=13.0\n",
            encoding="utf-8")
        lines = ["function SpawnPoints()", "    return {"]
        for prof, pts in r["points"].items():
            lines.append(f"        {prof} = {{")
            lines += [f"            {{ posX = {x}, posY = {y}, posZ = 0 }}," for x, y in pts]
            lines.append("        },")
        lines += ["    }", "end", ""]
        (d / "spawnpoints.lua").write_text("\n".join(lines), encoding="utf-8")
        n = r["name"]
        out[folder] = {"title": n,
                       "description": f"<CENTRE> <SIZE:medium> {n.replace("i", "İ").upper()} <LINE> <LINE><LEFT> <SIZE:small> "
                                      f"{n}, İstanbul. {title.replace('Istanbul', 'İstanbul')} haritasında bu ilçedeki bir binada uyanırsın."}
    return out


def write_translations_v2(lua_shared_dir, ig_ui, map_titles):
    import json
    for lang in ("EN", "TR"):
        d = lua_shared_dir / "Translate" / lang
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "IG_UI.json", "w", encoding="utf-8") as f:
            json.dump(ig_ui, f, ensure_ascii=False, indent=4)
        for folder, js in map_titles.items():
            with open(d / f"{folder}.json", "w", encoding="utf-8") as f:
                json.dump(js, f, ensure_ascii=False, indent=4)


def write_client_lua(path, map_id):
    """World map: load our street names (map UI only). World Select: name the world after the map
    (vanilla calls a world of several folders "World N")."""
    path.write_text(f'''-- Generated by pz_city.py: Istanbul world map streets and World Select name. Client only.
if isServer() then return end
require "ISUI/Maps/ISWorldMap"

local MAP_ID = "{map_id}"
local STREETS = "media/maps/{map_id}/{STREETS_FILE}"

local function inIstanbul()
    local w = getWorld()
    local m = w and tostring(w:getMap() or "") or ""
    return string.find(m, MAP_ID, 1, true) ~= nil
end

local baseInit = ISWorldMap.initDataAndStyle
function ISWorldMap:initDataAndStyle()
    baseInit(self)
    if MainScreen.instance and MainScreen.instance.inGame and inIstanbul() and fileExists(STREETS) then
        self.javaObject:getAPIv3():getStreetsAPI():addStreetData(STREETS)
    end
end

local function wrapWorldSelect()
    if not WorldSelect or not WorldSelect.fillList or WorldSelect.__istanbul then return end
    WorldSelect.__istanbul = true
    local fill = WorldSelect.fillList
    function WorldSelect:fillList()
        fill(self)
        local info = getMapInfo(MAP_ID)
        if not info or not info.title then return end
        for _, row in ipairs(self.listbox.items) do
            local item = row.item
            if item and item.mapDirs then
                for i = 0, item.mapDirs:size() - 1 do
                    if item.mapDirs:get(i) == MAP_ID then
                        row.text = info.title
                        item.name = info.title
                        break
                    end
                end
            end
        end
    end
end
wrapWorldSelect()
Events.OnMainMenuEnter.Add(wrapWorldSelect)
''', encoding="utf-8")
