"""
blender_obj.py - model a landmark piece in Blender and render it for the PZ slicer (pz/slicer.py).

    blender -b -P tools/blender_obj.py -- MODEL OUT_PREFIX

Writes OUT_PREFIX_rgba.png (beauty, transparent), OUT_PREFIX_pos.exr (world position per pixel) and
OUT_PREFIX.json (footprint, projection of the world origin, pixel scale).
World: 1 Blender unit = 1 game tile horizontally; tile +x = Blender +X, tile +y (south) = Blender -Y;
a game storey is STOREY units high. The model's footprint starts at (0, 0) and spans +X / -Y.
Camera: PZ 2:1 dimetric, orthographic, from the south-east, SS x the game's 2x tile resolution.
"""
import json
import math
import sys

import bpy
import mathutils

argv = sys.argv[sys.argv.index("--") + 1:]
MODEL, OUT = argv[0], __import__("os").path.abspath(argv[1])
SS = 4                                  # supersampling vs the 128 px tile
PX_PER_UNIT = 128 / math.sqrt(2)        # horizontal: 1 unit along X projects to 64 px -> |(1,0)| = 90.5 px
STOREY = 192 / (PX_PER_UNIT * math.cos(math.radians(30)))   # 2.45 units = one game level (192 px)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def mat(name, rgb, metal=0.0, rough=0.5, emit=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    return m


M = {
    "marble": mat("marble", (0.86, 0.85, 0.82), 0, 0.45),
    "lead": mat("lead", (0.42, 0.45, 0.49), 0.5, 0.45),
    "gold": mat("gold", (0.85, 0.65, 0.2), 1.0, 0.3),
    "dark": mat("dark", (0.08, 0.09, 0.1), 0, 0.6),
    "slate": mat("slate", (0.27, 0.30, 0.36), 0.2, 0.5),
    "bronze": mat("bronze", (0.22, 0.13, 0.06), 0.8, 0.45),
    "stone": mat("stone", (0.60, 0.58, 0.54), 0, 0.8),
    "clock": mat("clock", (0.95, 0.95, 0.9), 0, 0.4),
}


def add(o, m):
    o.data.materials.append(M[m])
    return o


def cyl(x, y, z0, h, r1, r2=None, m="marble", v=32):
    bpy.ops.mesh.primitive_cone_add(vertices=v, radius1=r1, radius2=r1 if r2 is None else r2, depth=h,
                                    location=(x, -y, z0 + h / 2))
    o = bpy.context.object
    bpy.ops.object.shade_smooth()
    return add(o, m)


def box(x0, y0, x1, y1, z0, z1, m="marble"):
    bpy.ops.mesh.primitive_cube_add(size=1, location=((x0 + x1) / 2, -(y0 + y1) / 2, (z0 + z1) / 2))
    o = bpy.context.object
    o.scale = (x1 - x0, y1 - y0, z1 - z0)
    return add(o, m)


def dome(x, y, z0, r, m="lead", squash=1.0):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=r, location=(x, -y, z0))
    o = bpy.context.object
    o.scale.z = squash
    bpy.ops.object.mode_set(mode="EDIT")
    import bmesh
    bm = bmesh.from_edit_mesh(o.data)
    for v in [v for v in bm.verts if v.co.z < -1e-4]:
        bm.verts.remove(v)
    bmesh.update_edit_mesh(o.data)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.shade_smooth()
    return add(o, m)


def finial(x, y, z0, s=1.0):
    cyl(x, y, z0, 0.25 * s, 0.04 * s, 0.02 * s, "gold", 12)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.07 * s, location=(x, -y, z0 + 0.3 * s))
    add(bpy.context.object, "gold")


# ---------------------------------------------------------------- models
def mosque_dome(n=6, r=None, drum=0.9):
    """Dome on a windowed drum centred on an n x n footprint, sitting on the hall roof (z=0 here)."""
    c = n / 2
    r = r or n * 0.36
    cyl(c, c, 0, drum, r * 1.02, r * 1.02, "marble", 48)
    for k in range(16):                                   # drum windows
        a = 2 * math.pi * k / 16
        box(c + math.cos(a) * r * 0.98 - 0.06, c + math.sin(a) * r * 0.98 - 0.06,
            c + math.cos(a) * r * 0.98 + 0.06, c + math.sin(a) * r * 0.98 + 0.06, drum * 0.25, drum * 0.8, "dark")
    dome(c, c, drum, r, "lead", 0.9)
    finial(c, c, drum + r * 0.9)
    for (sx, sy) in ((0.6, 0.6), (n - 0.6, 0.6), (0.6, n - 0.6), (n - 0.6, n - 0.6)):   # corner turrets
        cyl(sx, sy, 0, 0.7, 0.28, 0.28, "marble", 16)
        dome(sx, sy, 0.7, 0.28, "lead")
    return n, n


def minaret(levels=7, ser=(0.55, 0.78)):
    """Slender Ottoman minaret on a 1x1 tile: base, fluted shaft, two serefe balconies, lead cone."""
    H = levels * STOREY
    c = 0.5
    cyl(c, c, 0, 1.2, 0.36, 0.34, "marble", 16)
    cyl(c, c, 1.2, H * 0.78 - 1.2, 0.27, 0.24, "marble", 16)
    for f in ser:
        cyl(c, c, H * f - 0.12, 0.12, 0.40, 0.40, "marble", 24)          # serefe balcony
        cyl(c, c, H * f, 0.18, 0.40, 0.40, "dark", 24)                    # railing (dark band)
        cyl(c, c, H * f - 0.4, 0.28, 0.24, 0.40, "marble", 24)            # corbel
    cyl(c, c, H * 0.78, H * 0.08, 0.22, 0.21, "marble", 16)
    cyl(c, c, H * 0.86, H * 0.12, 0.25, 0.0, "lead", 24)                  # cone
    finial(c, c, H * 0.98, 0.8)
    return 1, 1


def clock_tower(levels=6):
    """Dolmabahce Saat Kulesi: four-storey baroque tower on a 2x2 tile footprint, clock faces, lead dome."""
    H = levels * STOREY
    box(0.15, 0.15, 1.85, 1.85, 0, H * 0.18, "marble")
    box(0.3, 0.3, 1.7, 1.7, H * 0.18, H * 0.62, "marble")
    for (x, y) in ((0.3, 0.3), (1.7, 0.3), (0.3, 1.7), (1.7, 1.7)):
        cyl(x, y, H * 0.18, H * 0.44, 0.09, 0.09, "marble", 12)          # corner pilasters
    box(0.4, 0.4, 1.6, 1.6, H * 0.62, H * 0.78, "marble")
    for (x, y, rot) in ((1.0, 1.61, 0), (1.61, 1.0, 90)):              # clock faces on the visible sides
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.38, depth=0.04,
                                            location=(x, -y, H * 0.70),
                                            rotation=(math.radians(90), 0, math.radians(rot)))
        add(bpy.context.object, "clock")
    cyl(1, 1, H * 0.78, H * 0.06, 0.62, 0.62, "marble", 32)
    dome(1, 1, H * 0.84, 0.6, "lead", 1.1)
    finial(1, 1, H * 0.84 + 0.62)
    return 2, 2


def cone_roof(n=4, h=2.6):
    """Pointed slate cap for a round corner turret (Haydarpasa), on an n x n tower top."""
    c = n / 2
    cyl(c, c, 0, 0.25, n * 0.5, n * 0.5, "stone", 32)
    cyl(c, c, 0.25, h, n * 0.52, 0.05, "slate", 32)
    finial(c, c, 0.25 + h, 0.8)
    return n, n


def barbaros(levels=3):
    """Barbaros Hayreddin Pasa monument: stepped stone plinth with flanking figures, bronze admiral."""
    box(0.0, 0.0, 3.0, 3.0, 0, 0.35, "stone")
    box(0.5, 0.5, 2.5, 2.5, 0.35, 2.2, "stone")
    for (x, y) in ((0.45, 1.5), (2.55, 1.5), (1.5, 2.55)):              # sailors at the plinth
        cyl(x, y, 0.35, 0.9, 0.16, 0.12, "bronze", 12)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.11, location=(x, -y, 1.35))
        add(bpy.context.object, "bronze")
    box(0.8, 0.8, 2.2, 2.2, 2.2, 2.5, "stone")
    cyl(1.5, 1.5, 2.5, 1.3, 0.32, 0.24, "bronze", 16)                   # admiral, cloak
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.17, location=(1.5, -1.5, 3.95))
    add(bpy.context.object, "bronze")
    box(1.62, 1.35, 2.05, 1.5, 3.3, 3.42, "bronze")                     # arm pointing to the sea
    return 3, 3


def eagle():
    """BJK centenary eagle: black eagle with spread wings on a white column."""
    cyl(1, 1, 0, 0.3, 0.6, 0.6, "stone", 24)
    cyl(1, 1, 0.3, 2.6, 0.22, 0.2, "marble", 24)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.3, location=(1, -1, 3.2))
    o = add(bpy.context.object, "dark")
    o.scale = (0.8, 0.6, 1.2)
    for s in (-1, 1):                                                    # wings, raised
        bpy.ops.mesh.primitive_cube_add(size=1, location=(1 + s * 0.75, -1, 3.55))
        o = add(bpy.context.object, "dark")
        o.scale = (1.3, 0.12, 0.45)
        o.rotation_euler = (0, math.radians(-30 * s), 0)
    bpy.ops.mesh.primitive_cone_add(vertices=12, radius1=0.12, radius2=0.0, depth=0.3,
                                    location=(1, -1.25, 3.55), rotation=(math.radians(-90), 0, 0))
    add(bpy.context.object, "gold")
    return 2, 2


M["ochre"] = mat("ochre", (0.80, 0.62, 0.46), 0, 0.7)       # Ayasofya's plastered walls
M["grey"] = mat("grey", (0.72, 0.72, 0.70), 0, 0.6)         # Sultanahmet / Suleymaniye stone
M["granite"] = mat("granite", (0.55, 0.38, 0.36), 0.1, 0.5)
M["green"] = mat("green", (0.20, 0.42, 0.33), 0.4, 0.4)


def semidome(x, y, z0, r, out, m="lead", squash=0.85):
    """Half dome on the edge of the central square, opening towards the centre; out = (dx, dy) outward."""
    import bmesh
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=r, location=(x, -y, z0))
    o = bpy.context.object
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(o.data)
    ox, oy = out[0], -out[1]
    for v in [v for v in bm.verts if v.co.z < -1e-4 or (v.co.x * ox + v.co.y * oy) < -1e-4]:
        bm.verts.remove(v)
    bmesh.ops.holes_fill(bm, edges=bm.edges, sides=0)          # close the cut: a solid half dome
    bmesh.update_edit_mesh(o.data)
    bpy.ops.object.mode_set(mode="OBJECT")
    o.scale.z = squash
    bpy.ops.object.shade_smooth()
    return add(o, m)


def imperial(n=22, R=4.0, semi="NSEW", drum=1.2, wall="grey", corner=True, turrets=True, buttress=False):
    """Classical Ottoman / Byzantine roofscape on an n x n hall top (z = 0 = hall roof): central dome on a
    windowed drum, semi-domes on the given sides, small corner domes, weight turrets with little domes."""
    c = n / 2
    box(c - R - 0.6, c - R - 0.6, c + R + 0.6, c + R + 0.6, 0, drum * 0.55, wall)      # square base of the drum
    cyl(c, c, 0, drum, R * 1.03, R * 1.03, wall, 64)
    for k in range(24 if R > 4.5 else 20):
        a = 2 * math.pi * k / (24 if R > 4.5 else 20)
        px, py = c + math.cos(a) * R * 1.0, c + math.sin(a) * R * 1.0
        box(px - 0.1, py - 0.1, px + 0.1, py + 0.1, drum * 0.3, drum * 0.85, "dark")
    dome(c, c, drum, R, "lead", 0.62 if R > 4.5 else 0.75)
    finial(c, c, drum + R * (0.62 if R > 4.5 else 0.75), 1.4)
    sides = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
    for s in semi:
        dx, dy = sides[s]
        semidome(c + dx * R, c + dy * R, 0, R, (dx, dy), "lead", 0.8)
        for t in (-1, 1):                                   # small exedra domes flanking each semi-dome
            ex, ey = c + dx * R * 1.35 + (t * R * 0.75 if dy else 0), c + dy * R * 1.35 + (t * R * 0.75 if dx else 0)
            semidome(ex, ey, 0, R * 0.38, (dx, dy), "lead", 0.85)
    if corner:
        for sx in (-1, 1):
            for sy in (-1, 1):
                kx, ky = c + sx * R * 1.45, c + sy * R * 1.45
                cyl(kx, ky, 0, 0.35, R * 0.42, R * 0.42, wall, 32)
                dome(kx, ky, 0.35, R * 0.42, "lead", 0.85)
                finial(kx, ky, 0.35 + R * 0.36, 0.6)
    if turrets:
        for sx in (-1, 1):
            for sy in (-1, 1):
                tx, ty = c + sx * (R + 0.4), c + sy * (R + 0.4)
                cyl(tx, ty, 0, drum + 1.3, 0.45, 0.45, wall, 8)
                dome(tx, ty, drum + 1.3, 0.45, "lead", 1.1)
                finial(tx, ty, drum + 1.8, 0.5)
    if buttress:                                            # Ayasofya's massive N / S buttress piers
        for sx in (-1, 1):
            for y in (c - R * 0.8, c + R * 0.8):
                box(c + sx * (R + 1.2) - 0.7, y - 0.6, c + sx * (R + 1.2) + 0.7, y + 0.6, 0, drum + 0.6, wall)
    return n, n


def obelisk():
    """Dikilitas (Theodosius obelisk): pink granite needle on a marble pedestal, 1x1 tile."""
    box(0.1, 0.1, 0.9, 0.9, 0, 0.9, "marble")
    box(0.18, 0.18, 0.82, 0.82, 0.9, 1.2, "stone")
    bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=0.33, radius2=0.2, depth=7.0, location=(0.5, -0.5, 4.7),
                                    rotation=(0, 0, math.radians(45)))
    add(bpy.context.object, "granite")
    bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=0.2, radius2=0.0, depth=0.5, location=(0.5, -0.5, 8.45),
                                    rotation=(0, 0, math.radians(45)))
    add(bpy.context.object, "granite")
    return 1, 1


def german_fountain():
    """Alman Cesmesi: octagonal neo-Byzantine kiosk, green-and-gold dome, 2x2 tiles."""
    cyl(1, 1, 0, 0.25, 0.95, 0.95, "marble", 8)
    for k in range(8):
        a = 2 * math.pi * k / 8 + math.pi / 8
        cyl(1 + math.cos(a) * 0.8, 1 + math.sin(a) * 0.8, 0.25, 1.6, 0.08, 0.08, "granite", 12)
    cyl(1, 1, 0.25, 1.4, 0.55, 0.55, "marble", 8)
    cyl(1, 1, 1.85, 0.25, 0.95, 0.95, "marble", 8)
    dome(1, 1, 2.1, 0.9, "green", 0.9)
    finial(1, 1, 2.9, 0.9)
    return 2, 2


M["red"] = mat("red", (0.62, 0.06, 0.05), 0.1, 0.4)
M["yellow"] = mat("yellow", (0.95, 0.72, 0.05), 0.1, 0.4)
M["wood"] = mat("wood", (0.40, 0.25, 0.13), 0, 0.7)
M["steel"] = mat("steel", (0.30, 0.32, 0.35), 0.8, 0.35)
M["glass"] = mat("glass", (0.55, 0.70, 0.78), 0.2, 0.08)
M["navy"] = mat("navy", (0.06, 0.12, 0.32), 0.2, 0.4)
M["simit"] = mat("simit", (0.55, 0.30, 0.10), 0, 0.6)


def durak(along="x"):
    """IETT bus shelter: steel frame, glass back wall, dark roof, lit advert panel, bench. 2 tiles long."""
    L = 2.0

    def B(a0, b0, a1, b1, z0, z1, m):
        return box(a0, b0, a1, b1, z0, z1, m) if along == "x" else box(b0, a0, b1, a1, z0, z1, m)
    for a in (0.15, L - 0.15):
        B(a - 0.04, 0.15, a + 0.04, 0.23, 0, 1.9, "steel")
        B(a - 0.04, 0.75, a + 0.04, 0.83, 0, 1.9, "steel")
    B(0.1, 0.12, L - 0.1, 0.17, 0.15, 1.8, "glass")                     # back glass (north / west side)
    B(0.0, 0.05, L, 0.95, 1.9, 2.0, "navy")                             # roof
    B(L - 0.25, 0.2, L - 0.12, 0.8, 0.2, 1.75, "clock")                  # advert panel (lit)
    B(0.3, 0.25, L - 0.45, 0.5, 0.42, 0.48, "wood")                     # bench
    return (2, 1) if along == "x" else (1, 2)


def taksi():
    """Istanbul taxi rank booth: small yellow kiosk with a black TAKSI roof sign."""
    box(0.2, 0.2, 0.8, 0.8, 0, 1.6, "yellow")
    box(0.25, 0.79, 0.75, 0.81, 0.7, 1.3, "glass")
    box(0.15, 0.15, 0.85, 0.85, 1.6, 1.7, "dark")
    box(0.3, 0.4, 0.7, 0.6, 1.7, 1.95, "yellow")
    return 1, 1


def ibb_bin():
    """IBB street bin: grey drum with a green lid on a short post."""
    cyl(0.5, 0.5, 0, 0.12, 0.05, 0.05, "steel", 8)
    cyl(0.5, 0.5, 0.12, 0.62, 0.17, 0.17, "grey", 16)
    cyl(0.5, 0.5, 0.74, 0.08, 0.19, 0.16, "green", 16)
    return 1, 1


def cesme():
    """Ottoman street fountain (cesme): marble block with an arched niche, tap and trough."""
    box(0.1, 0.1, 0.9, 0.35, 0, 1.6, "marble")
    box(0.05, 0.05, 0.95, 0.38, 1.6, 1.75, "marble")
    box(0.3, 0.34, 0.7, 0.36, 0.45, 1.25, "stone")
    cyl(0.5, 0.35, 1.25, 0.02, 0.2, 0.2, "stone", 16)
    box(0.25, 0.35, 0.75, 0.6, 0, 0.35, "marble")                      # trough
    box(0.47, 0.36, 0.53, 0.45, 0.8, 0.86, "gold")                     # tap
    return 1, 1


def simit():
    """Simit cart: red cart on bicycle wheels with a glass case full of simit."""
    for x in (0.25, 0.75):
        bpy.ops.mesh.primitive_torus_add(major_radius=0.17, minor_radius=0.025, location=(x, -0.5, 0.2),
                                         rotation=(math.radians(90), 0, 0))
        add(bpy.context.object, "dark")
    box(0.12, 0.3, 0.88, 0.7, 0.35, 0.7, "red")
    box(0.15, 0.33, 0.85, 0.67, 0.7, 1.05, "glass")
    for k in range(6):
        bpy.ops.mesh.primitive_torus_add(major_radius=0.07, minor_radius=0.025,
                                         location=(0.25 + 0.1 * k, -0.5, 0.76 + 0.06 * (k % 2)))
        add(bpy.context.object, "simit")
    box(0.1, 0.28, 0.9, 0.72, 1.05, 1.1, "red")
    return 1, 1


def kedi_evi():
    """Street cat house: little wooden hut with a pitched roof and a food bowl (Istanbul's cats)."""
    box(0.25, 0.3, 0.75, 0.7, 0, 0.35, "wood")
    bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=0.38, radius2=0.0, depth=0.22, location=(0.5, -0.5, 0.46),
                                    rotation=(0, 0, math.radians(45)))
    add(bpy.context.object, "red")
    box(0.42, 0.69, 0.58, 0.71, 0.05, 0.22, "dark")                    # door
    cyl(0.75, 0.82, 0, 0.05, 0.08, 0.1, "steel", 16)                   # bowl
    return 1, 1


def trafik():
    """Traffic light: grey pole, arm, three-lamp head."""
    cyl(0.5, 0.5, 0, 2.3, 0.05, 0.05, "steel", 12)
    box(0.42, 0.55, 0.58, 0.7, 1.6, 2.2, "dark")
    for k, m in enumerate(("red", "yellow", "green")):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.05, location=(0.5, -0.71, 2.1 - 0.19 * k))
        add(bpy.context.object, m)
    return 1, 1


DISTRICTS = {   # plate colour, two text lines
    "kadikoy": ((0.0, 0.42, 0.36), "KADIKÖY", "BELEDİYESİ"),
    "besiktas": ((0.05, 0.05, 0.05), "BEŞİKTAŞ", "BELEDİYESİ"),
    "fatih": ((0.45, 0.07, 0.10), "FATİH", "BELEDİYESİ"),
    "beyoglu": ((0.08, 0.16, 0.42), "BEYOĞLU", "BELEDİYESİ"),
    "uskudar": ((0.10, 0.36, 0.20), "ÜSKÜDAR", "BELEDİYESİ"),
    "sariyer": ((0.0, 0.30, 0.55), "SARIYER", "BELEDİYESİ"),
}
_FONT = None


def text(s, size, loc, rot, m="clock"):
    global _FONT
    if _FONT is None:
        _FONT = bpy.data.fonts.load(r"C:\Windows\Fonts\segoeuib.ttf")
    cu = bpy.data.curves.new("t", "FONT")
    cu.body = s
    cu.font = _FONT
    cu.size = size
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.extrude = 0.004
    o = bpy.data.objects.new("t", cu)
    o.location = loc
    o.rotation_euler = rot
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(M[m])
    return o


def plate_text(d, cx, cy, z, along, w, h, one_line=False):
    """District plate (colour + two lines of text) on the face the camera sees."""
    col, l1, l2 = DISTRICTS[d]
    pm = mat("plate_" + d, col, 0.1, 0.5)
    M["plate_" + d] = pm
    if along == "x":            # face towards +y tile (south), Blender -Y
        box(cx - w / 2, cy, cx + w / 2, cy + 0.02, z - h / 2, z + h / 2, "plate_" + d)
        rot, loc = (math.radians(90), 0, 0), lambda dz: (cx, -(cy + 0.025), z + dz)
    else:                       # face towards +x tile (east)
        box(cx, cy - w / 2, cx + 0.02, cy + w / 2, z - h / 2, z + h / 2, "plate_" + d)
        rot, loc = (math.radians(90), 0, math.radians(90)), lambda dz: (cx + 0.025, -cy, z + dz)
    if one_line:
        text(f"{l1} {l2}", h * 0.62, loc(0), rot)
    else:
        text(l1, h * min(0.46, 1.9 * w / h / max(1, len(l1)) * 0.9), loc(h * 0.2), rot)
        text(l2, h * 0.30, loc(-h * 0.25), rot)


def bench(d, along="x"):
    """Istanbul municipal bench: wooden slats on black iron legs, backrest plate with the municipality."""
    def B(a0, b0, a1, b1, z0, z1, m):
        return box(a0, b0, a1, b1, z0, z1, m) if along == "x" else box(b0, a0, b1, a1, z0, z1, m)
    for a in (0.2, 1.0, 1.8):
        B(a - 0.04, 0.3, a + 0.04, 0.72, 0, 0.42, "dark")             # legs / frame
        B(a - 0.04, 0.28, a + 0.04, 0.34, 0.42, 1.05, "dark")          # backrest posts
    for k in range(4):                                                 # seat slats
        B(0.1, 0.36 + 0.09 * k, 1.9, 0.43 + 0.09 * k, 0.42, 0.47, "wood")
    B(0.1, 0.30, 1.9, 0.34, 0.50, 0.55, "wood")                         # lower back slat
    if along == "x":
        plate_text(d, 1.0, 0.345, 0.80, "x", 1.72, 0.40, one_line=True)
    else:
        plate_text(d, 0.345, 1.0, 0.80, "y", 1.72, 0.40, one_line=True)
    return (2, 1) if along == "x" else (1, 2)


def bin_d(d):
    """Municipal street bin: grey steel box on a post, district plate on the two faces the camera sees."""
    cyl(0.5, 0.5, 0, 0.25, 0.04, 0.04, "steel", 8)
    box(0.2, 0.2, 0.8, 0.8, 0.25, 1.15, "grey")
    box(0.18, 0.18, 0.82, 0.82, 1.15, 1.21, "dark")
    plate_text(d, 0.5, 0.8, 0.72, "x", 0.6, 0.62)
    plate_text(d, 0.8, 0.5, 0.72, "y", 0.6, 0.62)
    return 1, 1


def galata():
    """Galata Kulesi: rubble-stone cylinder, window rows, the upper gallery with arches, conical lead cap.
    16 m across, 67 m high -> 6x6 tiles, ~9 storeys at 1:3."""
    c = 3.0
    R = 2.7
    H = 7.6 * STOREY
    stone = mat("galata_stone", (0.62, 0.58, 0.52), 0, 0.9)
    M["gstone"] = stone
    cyl(c, c, 0, H * 0.78, R, R * 0.93, "gstone", 48)
    for f in (0.22, 0.42, 0.62):                                   # small window rows
        for k in range(10):
            a = 2 * math.pi * k / 10
            px, py = c + math.cos(a) * R * 0.96, c + math.sin(a) * R * 0.96
            box(px - 0.12, py - 0.12, px + 0.12, py + 0.12, H * f, H * f + 0.5, "dark")
    cyl(c, c, H * 0.78, 0.25, R * 1.05, R * 1.05, "stone", 48)     # gallery floor ring
    cyl(c, c, H * 0.78 + 0.25, H * 0.12, R * 0.9, R * 0.9, "gstone", 48)
    for k in range(14):                                            # gallery arches
        a = 2 * math.pi * k / 14
        px, py = c + math.cos(a) * R * 0.9, c + math.sin(a) * R * 0.9
        box(px - 0.18, py - 0.18, px + 0.18, py + 0.18, H * 0.80, H * 0.88, "dark")
    cyl(c, c, H * 0.78 + 0.25, 0.12, R * 1.08, R * 1.08, "dark", 48)  # balcony rail
    cyl(c, c, H * 0.90, 0.15, R * 0.95, R * 0.95, "stone", 48)
    cyl(c, c, H * 0.90 + 0.15, H * 0.30, R * 0.98, 0.08, "lead", 48)  # cone
    finial(c, c, H * 1.20 + 0.1, 1.3)
    return 6, 6


def cumhuriyet():
    """Taksim Cumhuriyet Aniti: round stepped plinth, marble pylon with bronze figure groups, 4x4 tiles."""
    cyl(2, 2, 0, 0.25, 1.95, 1.95, "stone", 48)
    cyl(2, 2, 0.25, 0.25, 1.6, 1.6, "marble", 48)
    box(1.0, 1.5, 3.0, 2.5, 0.5, 3.4, "marble")                     # central pylon
    box(0.9, 1.4, 3.1, 2.6, 3.4, 3.6, "marble")
    for (x, y, h) in ((1.4, 2.65, 1.5), (2.0, 2.7, 1.7), (2.6, 2.65, 1.5),     # front group (south face)
                      (3.15, 1.75, 1.5), (3.2, 2.25, 1.6)):                       # side group (east face)
        cyl(x, y, 0.5, h, 0.17, 0.13, "bronze", 12)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.12, location=(x, -y, 0.5 + h + 0.1))
        add(bpy.context.object, "bronze")
    return 4, 4


def tram(along="x"):
    """Istiklal nostalgic tram: red-and-cream single car with a pantograph, 3 tiles long."""
    def B(a0, b0, a1, b1, z0, z1, m):
        return box(a0, b0, a1, b1, z0, z1, m) if along == "x" else box(b0, a0, b1, a1, z0, z1, m)
    cream = mat("cream", (0.92, 0.86, 0.70), 0, 0.5)
    M["cream"] = cream
    B(0.1, 0.25, 2.9, 0.75, 0.15, 0.45, "dark")                       # bogies / underframe
    B(0.1, 0.22, 2.9, 0.78, 0.45, 1.0, "red")
    B(0.1, 0.22, 2.9, 0.78, 1.0, 1.55, "cream")
    for k in range(8):                                                  # windows
        a = 0.3 + 0.32 * k
        B(a, 0.215, a + 0.22, 0.785, 1.07, 1.45, "glass")
    B(0.05, 0.2, 2.95, 0.8, 1.55, 1.68, "red")                         # roof
    B(1.3, 0.45, 1.7, 0.55, 1.68, 1.75, "dark")
    B(1.48, 0.48, 1.52, 0.52, 1.75, 2.25, "steel")                     # pantograph
    return (3, 1) if along == "x" else (1, 3)


def kiz_kulesi():
    """Kiz Kulesi: stone islet platform, white one-storey building, square tower with a lead-domed lantern,
    tall spire and the Turkish flag. 7x6 tiles."""
    stone = mat("islet", (0.62, 0.60, 0.56), 0, 0.9)
    M["islet"] = stone
    box(0.2, 0.3, 6.8, 5.7, 0, 0.35, "islet")                          # platform / quay
    box(0.6, 1.0, 6.2, 5.0, 0.35, 0.45, "stone")
    box(1.0, 1.4, 5.0, 4.6, 0.45, 2.1, "marble")                        # white building
    box(0.95, 1.35, 5.05, 4.65, 2.1, 2.25, "lead")
    for k in range(5):                                                  # arched windows, visible faces
        box(1.3 + 0.75 * k, 4.6, 1.6 + 0.75 * k, 4.62, 0.9, 1.7, "dark")
    for k in range(4):
        box(5.0, 1.7 + 0.75 * k, 5.02, 2.0 + 0.75 * k, 0.9, 1.7, "dark")
    box(5.0, 2.3, 6.3, 3.7, 0.45, 5.4, "marble")                        # tower
    for z in (2.6, 3.9):
        box(5.6, 3.7, 5.75, 3.72, z, z + 0.7, "dark")
        box(6.3, 2.95, 6.32, 3.1, z, z + 0.7, "dark")
    box(4.95, 2.25, 6.35, 3.75, 5.4, 5.55, "stone")
    cyl(5.65, 3.0, 5.55, 0.9, 0.62, 0.62, "marble", 16)                 # lantern
    for k in range(8):
        a = 2 * math.pi * k / 8
        box(5.65 + math.cos(a) * 0.6 - 0.07, 3.0 + math.sin(a) * 0.6 - 0.07,
            5.65 + math.cos(a) * 0.6 + 0.07, 3.0 + math.sin(a) * 0.6 + 0.07, 5.75, 6.3, "dark")
    dome(5.65, 3.0, 6.45, 0.62, "lead", 1.0)
    cyl(5.65, 3.0, 7.0, 1.6, 0.12, 0.0, "lead", 12)                     # spire
    cyl(1.4, 1.8, 2.25, 2.2, 0.03, 0.03, "steel", 8)                    # flag pole + flag
    box(1.42, 1.78, 2.4, 1.82, 3.75, 4.4, "red")
    return 7, 6


def camlica():
    """Buyuk Camlica Camii: large central dome, four semi-domes, cascade of small domes (imperial roof)."""
    return imperial(24, 5.2, "NSEW", 1.3, "marble")


def hisar_tower(n=7, levels=4.0, merlons=20):
    """Rumeli Hisari tower: hollow rubble-stone cylinder, open top with a crenellated parapet, slit windows."""
    import bmesh
    c = n / 2
    R = n / 2 - 0.3
    H = levels * STOREY
    st = mat("hisar", (0.66, 0.62, 0.55), 0, 0.95)
    M["hisar"] = st
    inner = mat("hisar_in", (0.50, 0.47, 0.42), 0, 0.95)
    M["hisar_in"] = inner
    cyl(c, c, 0, H, R, R * 0.96, "hisar", 48)
    cyl(c, c, H - 0.2, 0.22, R * 0.78, R * 0.78, "hisar_in", 48)   # dark open interior seen from above
    for k in range(merlons):                                       # crenellations
        a = 2 * math.pi * (k + 0.5) / merlons
        px, py = c + math.cos(a) * R * 0.9, c + math.sin(a) * R * 0.9
        box(px - 0.22, py - 0.22, px + 0.22, py + 0.22, H, H + 0.45, "hisar")
    for f in (0.3, 0.55, 0.8):                                     # arrow slits
        for k in range(8):
            a = 2 * math.pi * k / 8 + f
            px, py = c + math.cos(a) * R * 0.97, c + math.sin(a) * R * 0.97
            box(px - 0.06, py - 0.06, px + 0.06, py + 0.06, H * f, H * f + 0.5, "dark")
    return n, n


def kafe():
    """Cafe set on the pavement: small square wooden table, two chairs (Besiktas carsi, Karakoy...)."""
    M["kwood"] = mat("kwood", (0.45, 0.28, 0.14), 0, 0.6)
    box(0.36, 0.36, 0.64, 0.64, 0.70, 0.74, "kwood")
    box(0.48, 0.48, 0.52, 0.52, 0.0, 0.70, "dark")
    box(0.42, 0.42, 0.58, 0.58, 0.0, 0.02, "dark")
    for (y0, y1, by0, by1) in ((0.12, 0.30, 0.10, 0.13), (0.70, 0.88, 0.87, 0.90)):
        box(0.40, y0, 0.60, y1, 0.42, 0.45, "kwood")
        box(0.40, by0, 0.60, by1, 0.45, 0.85, "kwood")
        for x in (0.41, 0.57):
            for y in (y0 + 0.01, y1 - 0.03):
                box(x, y, x + 0.02, y + 0.02, 0.0, 0.42, "kwood")
    return 1, 1


def balkon(edge):
    """Istanbul apartment balcony on the street face: concrete slab, steel railing with vertical bars.
    edge 'n': hangs on the tile's north edge (south face of the building), 'w': on its west edge."""
    M["bconc"] = mat("bconc", (0.80, 0.79, 0.76), 0, 0.8)
    M["bsteel"] = mat("bsteel", (0.18, 0.19, 0.20), 0.6, 0.4)
    D, R = 0.42, 0.95

    def B(a0, d0, a1, d1, z0, z1, m):            # a: along the wall, d: out from the wall
        return box(a0, d0, a1, d1, z0, z1, m) if edge == "n" else box(d0, a0, d1, a1, z0, z1, m)
    B(0.04, 0.0, 0.96, D, 0.0, 0.12, "bconc")
    B(0.04, D - 0.03, 0.96, D, 0.12 + R - 0.05, 0.12 + R, "bsteel")
    for a0, a1 in ((0.04, 0.07), (0.93, 0.96)):
        B(a0, 0.0, a1, D, 0.12 + R - 0.05, 0.12 + R, "bsteel")
    for k in range(13):
        a = 0.06 + k * 0.07
        B(a, D - 0.025, a + 0.015, D - 0.01, 0.12, 0.12 + R, "bsteel")
    for a in (0.05, 0.94):
        for k in range(5):
            d = 0.04 + k * 0.08
            B(a, d, a + 0.015, d + 0.015, 0.12, 0.12 + R, "bsteel")
    return 1, 1


def boga():
    """Kadikoy Bogasi (from tools/blender_bull.py): bronze bull on a stone plinth, 2 x 1 tiles."""
    import bpy as _b
    bronze = mat('bronze_b', (0.22, 0.12, 0.05), 0.8, 0.5)
    stone = mat('stone_b', (0.55, 0.53, 0.50), 0.0, 0.8)
    dark = mat('dark_b', (0.30, 0.29, 0.28), 0.0, 0.8)
    before = set(o.name for o in sc.objects)
    # plinth: stepped stone base
    PH = 0.55
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.06))
    o = bpy.context.object
    o.scale = (1.15, 0.62, 0.12)
    o.data.materials.append(dark)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.12 + (PH - 0.12) / 2))
    o = bpy.context.object
    o.scale = (1.0, 0.5, PH - 0.12)
    o.data.materials.append(stone)

    # bull: primitives fused by a voxel remesh + smoothing; head towards +X, lowered, ready to charge
    parts = []

    def blob(x, y, z, sx, sy, sz, rot=(0, 0, 0)):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, location=(x, y, z + PH),
                                             rotation=rot)
        o = bpy.context.object
        o.scale = (sx, sy, sz)
        parts.append(o)

    def limb(p0, p1, r0, r1):
        """tapered limb between two points (cone + end spheres)"""
        import mathutils
        a, b = mathutils.Vector(p0), mathutils.Vector(p1)
        d = b - a
        bpy.ops.mesh.primitive_cone_add(vertices=16, radius1=r0, radius2=r1, depth=d.length,
                                        location=(a + d / 2) + mathutils.Vector((0, 0, PH)))
        o = bpy.context.object
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = d.to_track_quat("Z", "Y")
        parts.append(o)
        blob(*p0, r0, r0, r0)
        blob(*p1, r1 * 1.15, r1 * 1.15, r1 * 0.9)

    blob(0.00, 0, 0.62, 0.58, 0.26, 0.27)            # barrel
    blob(0.20, 0, 0.72, 0.36, 0.27, 0.29)            # shoulder hump
    blob(0.34, 0, 0.56, 0.22, 0.23, 0.24)            # chest / dewlap
    blob(-0.34, 0, 0.64, 0.28, 0.25, 0.26)           # hindquarters
    limb((0.40, 0, 0.66), (0.62, 0, 0.50), 0.17, 0.13)   # neck going down
    blob(0.70, 0, 0.42, 0.19, 0.14, 0.14, (0, math.radians(35), 0))   # head, lowered
    blob(0.82, 0, 0.32, 0.08, 0.09, 0.08)            # muzzle
    for sy in (-1, 1):
        fwd = sy > 0
        limb((0.33, 0.12 * sy, 0.48), (0.46 if fwd else 0.30, 0.13 * sy, 0.25), 0.085, 0.06)
        limb((0.46 if fwd else 0.30, 0.13 * sy, 0.25), (0.50 if fwd else 0.31, 0.13 * sy, 0.03), 0.055, 0.05)
        limb((-0.38, 0.12 * sy, 0.55), (-0.30 if fwd else -0.36, 0.13 * sy, 0.27), 0.12, 0.06)
        limb((-0.30 if fwd else -0.36, 0.13 * sy, 0.27), (-0.40 if fwd else -0.44, 0.13 * sy, 0.03), 0.055, 0.05)
    limb((-0.56, 0, 0.74), (-0.72, 0, 0.88), 0.04, 0.03)        # tail whipping up
    limb((-0.72, 0, 0.88), (-0.80, 0, 0.70), 0.03, 0.04)
    bpy.ops.object.select_all(action="DESELECT")
    for o in parts:
        o.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    ob = bpy.context.object
    ob.name = "bull"
    m = ob.modifiers.new("remesh", "REMESH")
    m.mode = "VOXEL"
    m.voxel_size = 0.018
    m2 = ob.modifiers.new("smooth", "LAPLACIANSMOOTH")
    m2.iterations = 10
    m2.lambda_factor = 0.8
    bpy.ops.object.modifier_apply(modifier="remesh")
    bpy.ops.object.modifier_apply(modifier="smooth")
    bpy.ops.object.shade_smooth()
    ob.data.materials.clear()
    ob.data.materials.append(bronze)

    # horns: bevelled curves sweeping forward and up
    for sy in (-1, 1):
        cu = bpy.data.curves.new(f"horn{sy}", "CURVE")
        cu.dimensions = "3D"
        cu.bevel_depth = 0.035
        cu.bevel_resolution = 3
        sp = cu.splines.new("BEZIER")
        sp.bezier_points.add(2)
        pts = [(0.70, 0.10 * sy, 0.53), (0.74, 0.24 * sy, 0.60), (0.88, 0.25 * sy, 0.70)]
        for bp, p in zip(sp.bezier_points, pts):
            bp.co = p
            bp.handle_left_type = bp.handle_right_type = "AUTO"
        sp.bezier_points[-1].radius = 0.35
        h = bpy.data.objects.new(f"horn{sy}", cu)
        h.location = (0, 0, PH)
        h.data.materials.append(bronze)
        sc.collection.objects.link(h)
    for o in sc.objects:
        if o.name not in before:
            o.location.x += 1.0
            o.location.y -= 0.5
    return 2, 1


# ---------------------------------------------------------------- street life v2 (Kadikoy ara sokaklar)
def _edge(edge):
    """box builder in wall coordinates: a along the wall, d out from it (edge 'n' = tile's north edge)."""
    def B(a0, d0, a1, d1, z0, z1, m):
        return box(a0, d0, a1, d1, z0, z1, m) if edge == "n" else box(d0, a0, d1, a1, z0, z1, m)
    return B


def cumba(edge, colour):
    """Old Istanbul bay window (cumba): a closed box hanging out of the upper floor, windows on three sides."""
    M["cwall"] = mat("cwall", colour, 0, 0.7)
    M["cglass"] = mat("cglass", (0.16, 0.20, 0.24), 0.2, 0.15)
    M["cframe"] = mat("cframe", (0.93, 0.92, 0.88), 0, 0.5)
    B = _edge(edge)
    D = 0.55
    B(0.02, 0.0, 0.98, D, 0.05, 0.30, "cwall")           # sill band / underside
    B(0.02, 0.0, 0.98, D, 2.05, 2.30, "cwall")           # cornice
    B(0.02, 0.0, 0.98, D, 2.30, 2.36, "cframe")
    B(0.02, D - 0.04, 0.98, D, 0.30, 2.05, "cframe")     # front frame
    for a0, a1 in ((0.08, 0.46), (0.54, 0.92)):
        B(a0, D - 0.05, a1, D + 0.005, 0.55, 1.85, "cglass")
    for a0 in (0.02, 0.94):                               # sides
        B(a0, 0.0, a0 + 0.04, D, 0.30, 2.05, "cframe")
        B(a0 - 0.005, 0.10, a0 + 0.045, D - 0.10, 0.60, 1.80, "cglass")
    B(0.02, 0.0, 0.98, D, 0.0, 0.05, "cwall")
    return 1, 1


def tente(edge, c1, c2):
    """Striped fabric window awning over an upper-floor window, sloping out from the wall."""
    import bmesh
    M["t1"] = mat("t1", c1, 0, 0.8)
    M["t2"] = mat("t2", c2, 0, 0.8)
    D, z_top, z_bot = 0.55, 2.05, 1.55
    n = 8
    for k in range(n):
        a0, a1 = 0.08 + 0.84 * k / n, 0.08 + 0.84 * (k + 1) / n
        if edge == "n":
            v = [(a0, 0.0, z_top), (a1, 0.0, z_top), (a1, -D, z_bot), (a0, -D, z_bot)]
        else:
            v = [(0.0, -a0, z_top), (0.0, -a1, z_top), (D, -a1, z_bot), (D, -a0, z_bot)]
        me = bpy.data.meshes.new(f"tente{k}")
        bm = bmesh.new()
        vs = [bm.verts.new(p) for p in v]
        bm.faces.new(vs)
        bm.to_mesh(me)
        bm.free()
        o = bpy.data.objects.new(f"tente{k}", me)
        sc.collection.objects.link(o)
        o.modifiers.new("s", "SOLIDIFY").thickness = 0.02
        add(o, "t1" if k % 2 == 0 else "t2")
    B = _edge(edge)
    B(0.08, D - 0.02, 0.92, D, z_bot - 0.12, z_bot, "t1")  # valance
    return 1, 1


def klima(edge):
    """Split AC outdoor unit on a bracket, half way up a storey."""
    M["kl"] = mat("kl", (0.90, 0.90, 0.88), 0, 0.5)
    M["klg"] = mat("klg", (0.25, 0.26, 0.27), 0.3, 0.6)
    B = _edge(edge)
    B(0.25, 0.02, 0.75, 0.30, 1.10, 1.48, "kl")
    B(0.32, 0.30, 0.68, 0.305, 1.16, 1.42, "klg")
    B(0.27, 0.0, 0.30, 0.30, 1.04, 1.10, "klg")
    B(0.70, 0.0, 0.73, 0.30, 1.04, 1.10, "klg")
    return 1, 1


def depo():
    """Rooftop water tank on a steel stand (su deposu) with a satellite dish beside it."""
    M["dep"] = mat("dep", (0.86, 0.86, 0.84), 0, 0.5)
    M["dst"] = mat("dst", (0.30, 0.30, 0.30), 0.5, 0.5)
    for x in (0.22, 0.62):
        for y in (0.30, 0.70):
            box(x, y, x + 0.04, y + 0.04, 0.0, 0.35, "dst")
    cyl(0.44, 0.52, 0.35, 0.55, 0.26, 0.26, "dep", 24)
    cyl(0.44, 0.52, 0.90, 0.04, 0.27, 0.27, "dst", 24)
    box(0.80, 0.80, 0.83, 0.83, 0.0, 0.55, "dst")
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.18, location=(0.84, -0.84, 0.60))
    o = bpy.context.object
    o.scale = (1.0, 0.35, 1.0)
    o.rotation_euler = (0, math.radians(-25), math.radians(45))
    add(o, "dep")
    return 1, 1


def tezgah(along):
    """Pazar tezgahi: trestle table under a striped canopy, crates of tomatoes, oranges, greens, aubergines."""
    M["tw"] = mat("tw", (0.55, 0.38, 0.20), 0, 0.7)
    M["tc1"] = mat("tc1", (0.85, 0.15, 0.12), 0, 0.8)
    M["tc2"] = mat("tc2", (0.95, 0.95, 0.92), 0, 0.8)
    prod = [("tom", (0.80, 0.08, 0.06)), ("por", (0.95, 0.50, 0.05)), ("yes", (0.20, 0.55, 0.15)),
            ("pat", (0.30, 0.10, 0.35)), ("lim", (0.95, 0.85, 0.15)), ("pat2", (0.72, 0.58, 0.35))]
    for k, c in prod:
        M[k] = mat(k, c, 0, 0.6)
    L = 2.0

    def B(a0, b0, a1, b1, z0, z1, m):
        return box(a0, b0, a1, b1, z0, z1, m) if along == "x" else box(b0, a0, b1, a1, z0, z1, m)
    B(0.10, 0.20, L - 0.10, 0.80, 0.70, 0.75, "tw")
    for a in (0.14, L - 0.18):
        for b in (0.24, 0.72):
            B(a, b, a + 0.04, b + 0.04, 0.0, 0.70, "tw")
            B(a, b, a + 0.04, b + 0.04, 0.75, 1.95, "tw")
    for k in range(8):                                       # striped canopy
        a0 = 0.05 + (L - 0.10) * k / 8
        B(a0, 0.10, a0 + (L - 0.10) / 8, 0.90, 1.95, 2.0, "tc1" if k % 2 == 0 else "tc2")
    for i in range(6):                                       # crates heaped with produce
        a0 = 0.16 + i * 0.29
        B(a0, 0.28, a0 + 0.26, 0.72, 0.75, 0.86, "tw")
        k = prod[i][0]
        for j in range(5):
            for jj in range(3):
                bpy.ops.mesh.primitive_uv_sphere_add(segments=10, ring_count=6, radius=0.045,
                                                     location=((a0 + 0.05 + j * 0.04) if along == "x" else (0.34 + jj * 0.15),
                                                               -((0.34 + jj * 0.15) if along == "x" else (a0 + 0.05 + j * 0.04)),
                                                               0.90))
                add(bpy.context.object, k)
    return (2, 1) if along == "x" else (1, 2)


CUMBA_COLOURS = {"krem": (0.86, 0.80, 0.66), "kahve": (0.42, 0.30, 0.20), "beyaz": (0.90, 0.89, 0.86),
                 "yesil": (0.40, 0.50, 0.40)}
TENTE_COLOURS = {"kirmizi": ((0.72, 0.12, 0.10), (0.94, 0.92, 0.88)), "yesil": ((0.15, 0.42, 0.25), (0.94, 0.92, 0.88)),
                 "mavi": ((0.15, 0.30, 0.60), (0.94, 0.92, 0.88)), "bej": ((0.78, 0.66, 0.45), (0.92, 0.88, 0.78))}


TOPS = [((0.95, 0.45, 0.10), (0.95, 0.85, 0.20)), ((0.15, 0.30, 0.75), (0.95, 0.95, 0.95)),
        ((0.15, 0.60, 0.30), (0.95, 0.80, 0.15)), ((0.95, 0.80, 0.15), (0.85, 0.20, 0.20)),
        ((0.60, 0.30, 0.65), (0.30, 0.75, 0.85)), ((0.85, 0.20, 0.20), (0.20, 0.35, 0.80))]


def top(k):
    """Bahariye's painted concrete bollard ball: one colour with patches of a second."""
    import random
    a, b = TOPS[k]
    M[f"top_a{k}"] = mat(f"top_a{k}", a, 0, 0.55)
    M[f"top_b{k}"] = mat(f"top_b{k}", b, 0, 0.55)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.21, location=(0.5, -0.5, 0.21))
    bpy.ops.object.shade_smooth()
    add(bpy.context.object, f"top_a{k}")
    rnd = random.Random(k)
    for _ in range(5):
        th, ph = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.2, 1.4)
        x, y, z = math.cos(th) * math.sin(ph), math.sin(th) * math.sin(ph), math.cos(ph)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.075,
                                             location=(0.5 + 0.17 * x, -0.5 + 0.17 * y, 0.21 + 0.17 * z))
        bpy.ops.object.shade_smooth()
        add(bpy.context.object, f"top_b{k}")
    return 1, 1


MODELS = {"galata": galata, "hisar_big": lambda: hisar_tower(8, 4.2, 22),
          "hisar_small": lambda: hisar_tower(3, 2.6, 8), "kiz_kulesi": kiz_kulesi, "camlica_roof": camlica, "cumhuriyet": cumhuriyet, "tram_x": lambda: tram("x"), "tram_y": lambda: tram("y")}
for _d in DISTRICTS:
    MODELS[f"bench_x_{_d}"] = (lambda d: lambda: bench(d, "x"))(_d)
    MODELS[f"bench_y_{_d}"] = (lambda d: lambda: bench(d, "y"))(_d)
    MODELS[f"bin_{_d}"] = (lambda d: lambda: bin_d(d))(_d)
MODELS.update({"durak_x": lambda: durak("x"), "durak_y": lambda: durak("y"), "taksi": taksi, "ibb_bin": ibb_bin,
          "cesme": cesme, "simit": simit, "kedi_evi": kedi_evi, "trafik": trafik})
MODELS.update({"mosque_dome": mosque_dome, "mosque_dome_big": lambda: mosque_dome(8, r=3.4, drum=1.1),
          "palace_dome": lambda: mosque_dome(12, r=4.6, drum=1.6),
          "minaret": minaret, "minaret_tall": lambda: minaret(9), "clock_tower": clock_tower,
          "cone_roof": cone_roof, "barbaros": barbaros, "eagle": eagle,
          "ayasofya_roof": lambda: imperial(24, 5.0, "EW", 1.6, "ochre", corner=False, turrets=False, buttress=True),
          "sultanahmet_roof": lambda: imperial(22, 3.9, "NSEW", 1.1, "grey"),
          "suleymaniye_roof": lambda: imperial(20, 4.2, "NS", 1.4, "grey", corner=True),
          "yenicami_roof": lambda: imperial(14, 2.8, "NSEW", 0.9, "grey"),
          "beyazit_roof": lambda: imperial(14, 3.0, "EW", 0.9, "grey", corner=True, turrets=False),
          "minaret_3": lambda: minaret(10, (0.45, 0.62, 0.79)), "obelisk": obelisk, "german_fountain": german_fountain})
MODELS["kafe"] = kafe
MODELS["boga"] = boga
for _e in ("n", "w"):
    MODELS[f"klima_{_e}"] = (lambda e: lambda: klima(e))(_e)
    for _c, _rgb in CUMBA_COLOURS.items():
        MODELS[f"cumba_{_e}_{_c}"] = (lambda e, c: lambda: cumba(e, c))(_e, _rgb)
    for _c, (_a, _b) in TENTE_COLOURS.items():
        MODELS[f"tente_{_e}_{_c}"] = (lambda e, a, b: lambda: tente(e, a, b))(_e, _a, _b)
MODELS["depo"] = depo
MODELS["tezgah_x"] = lambda: tezgah("x")
MODELS["tezgah_y"] = lambda: tezgah("y")
MODELS["balkon_n"] = lambda: balkon("n")
MODELS["balkon_w"] = lambda: balkon("w")
MODELS.update({f"top_{k}": (lambda k: lambda: top(k))(k) for k in range(6)})
_base, _, _k = MODEL.partition("_x")          # "cone_roof_x3": the 1:3 model three times bigger (1:1 maps)
if _k.isdigit() and _base in MODELS:
    NX, NY = MODELS[_base]()
    _k = int(_k)
    for _o in list(sc.objects):
        _o.location = _o.location * _k
        _o.scale = _o.scale * _k
    NX, NY = NX * _k, NY * _k
else:
    NX, NY = MODELS[MODEL]()

# ---------------------------------------------------------------- camera / light
for _o in [o for o in sc.objects if o.type in ("FONT", "CURVE")]:      # text / curves -> meshes for the passes
    bpy.ops.object.select_all(action="DESELECT")
    _o.select_set(True)
    bpy.context.view_layer.objects.active = _o
    bpy.ops.object.convert(target="MESH")
objs = [o for o in sc.objects if o.type == "MESH"]


def export_obj(path):
    """Viewpoint model pack mesh (OUT.obj + OUT.mtl + OUT_pal.png): Z up, +X east, +Y south, 1 unit = 1 tile,
    origin at the model's NW footprint corner on its floor (the pack writer shifts it onto the bound tile).
    Every material's colour is one cell of a small palette texture, so the whole model is a single texture."""
    import os
    NL = chr(10)
    total = sum(len(o.data.polygons) for o in objs)
    budget = 4000                                        # triangles per model: light enough for Viewpoint
    for o in objs:
        n = len(o.data.polygons)
        if total > budget and n > 200:
            m = o.modifiers.new("dec", "DECIMATE")
            m.ratio = max(0.02, min(1.0, budget / total))
    dg = bpy.context.evaluated_depsgraph_get()
    mats, verts, faces = {}, [], []
    for o in objs:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        mw = ev.matrix_world
        base = len(verts)
        for v in me.vertices:
            w = mw @ v.co
            verts.append((w.x, -w.y, w.z))
        for t in me.loop_triangles:
            m = me.materials[t.material_index] if len(me.materials) else None
            key = m.name if m else "none"
            if key not in mats:
                col = (0.7, 0.7, 0.7, 1.0)
                if m is not None and m.use_nodes and "Principled BSDF" in m.node_tree.nodes:
                    col = tuple(m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value)
                mats[key] = (len(mats), col)
            faces.append((base + t.vertices[0], base + t.vertices[1], base + t.vertices[2], mats[key][0]))
        ev.to_mesh_clear()
    G = 16
    S = G * 4
    img = bpy.data.images.new("pal", S, S, alpha=False)
    px = [0.0] * (S * S * 4)
    for key, (k, col) in mats.items():
        cx, cy = k % G, k // G
        c = [max(0.0, min(1.0, col[i])) ** (1 / 2.2) for i in range(3)] + [1.0]
        for yy in range(cy * 4, cy * 4 + 4):
            for xx in range(cx * 4, cx * 4 + 4):
                i = ((S - 1 - yy) * S + xx) * 4            # Blender images are stored bottom row first
                px[i:i + 4] = c
    img.pixels = px
    img.filepath_raw = path + "_pal.png"
    img.file_format = "PNG"
    img.save()
    name = os.path.basename(path)
    with open(path + ".mtl", "w") as f:
        f.write("newmtl " + name + NL + "Kd 1 1 1" + NL + "Ka .25 .25 .25" + NL + "Ks 0 0 0" + NL + "d 1" + NL
                + "illum 1" + NL + "map_Kd " + name + "_pal.png" + NL)
    with open(path + ".obj", "w") as f:
        f.write("# " + name + ": Istanbul_1to3, own Blender model (tools/blender_obj.py). "
                "Z up, +X east, +Y south, 1 unit = 1 tile" + NL)
        f.write("mtllib " + name + ".mtl" + NL + "o " + name + NL + "usemtl " + name + NL)
        for x, y, z in verts:
            f.write("v %.5f %.5f %.5f%s" % (x, y, z, NL))
        for k in range(len(mats)):
            cx, cy = k % G, k // G
            f.write("vt %.5f %.5f%s" % ((cx * 4 + 2) / S, 1 - (cy * 4 + 2) / S, NL))
        for a, b, c, k in faces:                         # y mirrored (south positive): flip the winding
            f.write("f %d/%d %d/%d %d/%d%s" % (a + 1, k + 1, c + 1, k + 1, b + 1, k + 1, NL))
    print("OBJ", path, len(verts), "verts", len(faces), "faces", len(mats), "materials")


if "--obj" in argv:
    export_obj(OUT)
    raise SystemExit(0)
pts = [o.matrix_world @ mathutils.Vector(c) for o in objs for c in o.bound_box]
cam = bpy.data.cameras.new("cam")
cam.type = "ORTHO"
co = bpy.data.objects.new("cam", cam)
sc.collection.objects.link(co)
el, az = math.radians(30), math.radians(-45)
co.rotation_euler = (math.radians(90) - el, 0, math.radians(45))
sc.camera = co
sc.collection.objects.link(bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN")))
sun = sc.objects["sun"]
sun.data.energy = 3.2
sun.data.angle = math.radians(20)
sun.rotation_euler = (math.radians(50), 0, math.radians(-10))
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[1].default_value = 0.9
sc.world = world

# frame the bounding box: project its corners onto the camera plane
fwd = mathutils.Vector((-math.cos(el) * math.cos(az), -math.cos(el) * math.sin(az), -math.sin(el)))
right = mathutils.Vector((math.cos(az + math.pi / 2), math.sin(az + math.pi / 2), 0)).normalized()
right = -right if right.x < 0 else right
right = mathutils.Vector((1, 1, 0)).normalized()                      # screen right = +X +Y (tile +x, -y)
up = right.cross(fwd).normalized() * -1
up = up if up.z > 0 else -up
cen = sum(pts, mathutils.Vector()) / len(pts)
us = [(p - cen).dot(right) for p in pts]
vs = [(p - cen).dot(up) for p in pts]
w = (max(us) - min(us)) + 0.6
h = (max(vs) - min(vs)) + 0.6
cmid = cen + right * ((max(us) + min(us)) / 2) + up * ((max(vs) + min(vs)) / 2)
co.location = cmid - fwd * 50
W_px, H_px = int(math.ceil(w * PX_PER_UNIT)) * SS, int(math.ceil(h * PX_PER_UNIT)) * SS
cam.ortho_scale = max(W_px, H_px) / SS / PX_PER_UNIT
r = sc.render
r.resolution_x, r.resolution_y = W_px, H_px
r.engine = "CYCLES"
sc.cycles.samples = 64
sc.cycles.device = "CPU"
r.film_transparent = True
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGBA"
r.filepath = OUT + "_rgba.png"
bpy.ops.render.render(write_still=True)

# position pass: emission = world position (tile coords), no filtering
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
pm = bpy.data.materials.new("pos")
pm.use_nodes = True
nt = pm.node_tree
for n in list(nt.nodes):
    nt.nodes.remove(n)
geo = nt.nodes.new("ShaderNodeNewGeometry")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
comb = nt.nodes.new("ShaderNodeCombineXYZ")
neg = nt.nodes.new("ShaderNodeMath")
neg.operation = "MULTIPLY"
neg.inputs[1].default_value = -1.0
em = nt.nodes.new("ShaderNodeEmission")
out = nt.nodes.new("ShaderNodeOutputMaterial")
nt.links.new(geo.outputs["Position"], sep.inputs[0])
nt.links.new(sep.outputs["X"], comb.inputs["X"])
nt.links.new(sep.outputs["Y"], neg.inputs[0])
nt.links.new(neg.outputs[0], comb.inputs["Y"])
nt.links.new(sep.outputs["Z"], comb.inputs["Z"])
nt.links.new(comb.outputs[0], em.inputs["Color"])
nt.links.new(em.outputs[0], out.inputs["Surface"])
for o in objs:
    o.data.materials.clear()
    o.data.materials.append(pm)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.0
sun.data.energy = 0
sc.view_settings.view_transform = "Standard"
sc.cycles.samples = 1
sc.cycles.filter_width = 0.01
sc.cycles.use_denoising = False
r.image_settings.file_format = "OPEN_EXR"
r.image_settings.color_depth = "32"
r.filepath = OUT + "_pos.exr"
bpy.ops.render.render(write_still=True)

import numpy as np  # noqa: E402
img = bpy.data.images.load(OUT + "_pos.exr")
arr = np.array(img.pixels[:], dtype=np.float32).reshape(H_px, W_px, 4)[::-1]
np.save(OUT + "_pos.npy", arr)
o0 = world_to_camera_view(sc, co, mathutils.Vector((0, 0, 0)))
json.dump({"nx": NX, "ny": NY, "W": W_px, "H": H_px, "ss": SS, "storey": STOREY,
           "origin_px": [o0.x * W_px, (1 - o0.y) * H_px]}, open(OUT + ".json", "w"))
print("done", MODEL, W_px, H_px)
