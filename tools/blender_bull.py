"""
blender_bull.py - Kadikoy Bogasi (bronze charging bull on a stone plinth) rendered as a Project Zomboid tile.

    blender -b -P tools/blender_bull.py -- OUT.png [--test]

Camera: PZ 2:1 dimetric (orthographic, 30 deg elevation, viewed from the south-east), 128x256 frame
(rendered 4x and downscaled by the caller), tile centre (world origin) at pixel (64, 224) of the frame.
World axes: tile +x (east) = Blender +X, tile +y (south) = Blender -Y.
--test renders a 1x1x1 cube outline instead, to check the projection against a floor tile.
"""
import math
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0] if argv else "bull.png"
TEST = "--test" in argv
LIGHTHOUSE = "--lighthouse" in argv
SS = 4

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def mat(name, rgb, metal=0.0, rough=0.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    return m


bronze = mat("bronze", (0.22, 0.12, 0.05), 0.8, 0.5)
stone = mat("stone", (0.55, 0.53, 0.50), 0.0, 0.8)
dark = mat("dark", (0.30, 0.29, 0.28), 0.0, 0.8)

if TEST:
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
    bpy.context.object.data.materials.append(stone)
elif LIGHTHOUSE:
    # Haydarpasa breakwater light: concrete base, slim white tower, gallery, green lantern, dark cap
    white = mat("white", (0.92, 0.92, 0.9), 0.0, 0.5)
    green = mat("green", (0.05, 0.55, 0.2), 0.1, 0.3)
    capm = mat("cap", (0.12, 0.13, 0.15), 0.4, 0.4)
    def cyl(r1, r2, z0, h, m, v=24):
        bpy.ops.mesh.primitive_cone_add(vertices=v, radius1=r1, radius2=r2, depth=h, location=(0, 0, z0 + h / 2))
        bpy.context.object.data.materials.append(m)
        bpy.ops.object.shade_smooth()
    cyl(0.42, 0.42, 0, 0.18, dark, 8)
    cyl(0.22, 0.16, 0.18, 1.55, white)
    cyl(0.26, 0.26, 1.73, 0.05, capm)
    cyl(0.13, 0.13, 1.78, 0.22, green)
    cyl(0.17, 0.02, 2.00, 0.16, capm)
else:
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

# camera: orthographic 2:1 dimetric
cam = bpy.data.cameras.new("cam")
cam.type = "ORTHO"
cam.ortho_scale = 2 * math.sqrt(2)          # frame height 256 px <-> 2.83 units (128 px = 1.414 units)
cam.shift_y = 96 / 256                      # world origin at pixel row 224 of the 256-high frame
co = bpy.data.objects.new("cam", cam)
sc.collection.objects.link(co)
el, az = math.radians(30), math.radians(-45)
d = 20
co.location = (d * math.cos(el) * math.cos(az), d * math.cos(el) * math.sin(az), d * math.sin(el))
co.rotation_euler = (math.radians(90) - el, 0, math.radians(45))
sc.camera = co

# light: soft sun from the upper left (screen) like the game's tiles, plus sky fill
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 3.2
sun.data.angle = math.radians(20)
sun.rotation_euler = (math.radians(50), 0, math.radians(-10))
sc.collection.objects.link(sun)
world = bpy.data.worlds.new("w")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[1].default_value = 0.9
sc.world = world

r = sc.render
r.engine = "CYCLES"
sc.cycles.samples = 96
sc.cycles.device = "CPU"
r.film_transparent = True
r.resolution_x, r.resolution_y = 128 * SS, 256 * SS
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGBA"
r.filepath = OUT
bpy.ops.render.render(write_still=True)
print("rendered", OUT)
