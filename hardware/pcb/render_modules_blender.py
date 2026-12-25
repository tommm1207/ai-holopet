"""Photographs the module assembly in Blender (Cycles). The shapes come from the CAD files, not from here.

    1. KiCad's python:  build_module_assembly.py assembly.glb
    2. blender -b --factory-startup --python render_modules_blender.py -- assembly.glb OUT_DIR [still|no_board|sway] [width] [samples]

Blender is only the camera, the light and the surface finish. Added here because no CAD model has them: the printed
markings, the picture on the two screens, the battery and speaker wires with their plugs, and the smooth shape of the
LiPo pouch and speaker cone. `sway` writes numbered frames for a video that swings left and right and loops.
"""

import math
import os
import re
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ARGS = sys.argv[sys.argv.index("--") + 1:]
GLB, OUT = Path(ARGS[0]), Path(ARGS[1])
MODE = ARGS[2] if len(ARGS) > 2 else "still"
WIDTH = int(ARGS[3]) if len(ARGS) > 3 else 1920
SAMPLES = int(ARGS[4]) if len(ARGS) > 4 else 96
MM = 0.001
FLOOR = -1.95
CENTRE = (4.0, -4.0)
ORIGIN = (50.0, 64.0)  # KiCad position of the scene origin, see build_module_assembly.py
SWAY_FRAMES, SWAY_DEGREES = 144, 32.0
LIT_FOR = -14.0  # camera angle the lamps are placed for

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(GLB))
bpy.context.view_layer.update()
scene = bpy.context.scene


# ---------------------------------------------------------------------------
# Surfaces
# ---------------------------------------------------------------------------
def surface(name, color, rough=0.45, metal=0.0, coat=0.0, alpha=1.0, glow=0.0, bump=0.0, bump_scale=900.0):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Alpha"].default_value = alpha
    if glow:
        bsdf.inputs["Emission Color"].default_value = (*color, 1)
        bsdf.inputs["Emission Strength"].default_value = glow
    if bump:
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        where, noise, normal = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeTexNoise"), nodes.new("ShaderNodeBump")
        noise.inputs["Scale"].default_value = bump_scale
        normal.inputs["Strength"].default_value = bump
        normal.inputs["Distance"].default_value = 0.0001
        links.new(where.outputs["Object"], noise.inputs["Vector"])
        links.new(noise.outputs["Fac"], normal.inputs["Height"])
        links.new(normal.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


M = {
    "mask": surface("solder_mask", (0.006, 0.075, 0.030), 0.30, coat=0.4, alpha=0.74),
    "wing": surface("wing_mask", (0.008, 0.085, 0.036), 0.30, coat=0.4),
    "laminate": surface("laminate", (0.30, 0.27, 0.13), 0.7),
    "gold": surface("gold", (0.95, 0.68, 0.28), 0.26, 1.0),
    "copper": surface("copper", (0.90, 0.60, 0.30), 0.35, 1.0),
    "tin": surface("tin", (0.80, 0.80, 0.78), 0.30, 1.0),
    "steel": surface("steel", (0.62, 0.62, 0.61), 0.30, 1.0, bump=0.05),
    "lid": surface("esp32_lid", (0.72, 0.71, 0.69), 0.33, 1.0, bump=0.06, bump_scale=2500),
    "silk": surface("silkscreen", (0.85, 0.85, 0.82), 0.6),
    "black": surface("black_plastic", (0.012, 0.012, 0.013), 0.42),
    "epoxy": surface("chip_epoxy", (0.016, 0.016, 0.018), 0.55, bump=0.25, bump_scale=9000),
    "white": surface("white_nylon", (0.76, 0.74, 0.66), 0.42),
    "ceramic": surface("capacitor", (0.30, 0.17, 0.09), 0.38),
    "green": surface("terminal_green", (0.02, 0.25, 0.09), 0.38),
    "button": surface("button", (0.55, 0.20, 0.02), 0.45),
    "vendor_board": surface("vendor_board", (0.006, 0.014, 0.050), 0.32, coat=0.4),
    "black_board": surface("black_board", (0.010, 0.010, 0.011), 0.32, coat=0.4),
    "antenna": surface("antenna_under_mask", (0.070, 0.052, 0.030), 0.40, 0.3),
    "glass": surface("glass", (0.004, 0.004, 0.006), 0.05, coat=1.0),
    "bezel": surface("bezel", (0.008, 0.008, 0.009), 0.25),
    "frame": surface("backlight_frame", (0.75, 0.75, 0.74), 0.35),
    "flex": surface("flex", (0.42, 0.17, 0.04), 0.28, coat=0.3),
    "mic_can": surface("mic_can", (0.78, 0.74, 0.62), 0.28, 1.0),
    "led_on": surface("led_on", (0.02, 0.55, 1.0), 0.4, glow=2.2),
    "foil": surface("pouch_foil", (0.62, 0.64, 0.67), 0.34, 0.85, bump=0.30, bump_scale=160),
    "tape": surface("kapton", (0.60, 0.27, 0.02), 0.18, coat=0.7, alpha=0.93),
    "red": surface("wire_red", (0.50, 0.012, 0.010), 0.38),
    "wire_black": surface("wire_black", (0.012, 0.012, 0.012), 0.38),
    "cone": surface("paper_cone", (0.018, 0.018, 0.020), 0.75, bump=0.35, bump_scale=2500),
    "rubber": surface("surround", (0.010, 0.010, 0.011), 0.35),
    "cap": surface("dust_cap", (0.030, 0.030, 0.033), 0.30, coat=0.3),
    "ink": surface("label_ink", (0.02, 0.02, 0.025), 0.6),
    "engrave": surface("engraved", (0.03, 0.03, 0.03), 0.8),
    "laser": surface("laser_mark", (0.42, 0.42, 0.42), 0.7),
}


def near(color, *target, tolerance=0.035):
    return all(abs(a - b) <= tolerance for a, b in zip(color, target))


def finish(group, part, color, top, y):
    """Surface for one face set of the CAD model, from the colour and the part it belongs to."""
    r, g, b = color
    if group.startswith("=>"):  # the main board itself
        if near(color, 0.08, 0.20, 0.14):
            return "mask"
        return "silk" if near(color, 1, 1, 1) else "laminate" if near(color, 0.42, 0.45, 0.29) else "gold" if b < 0.05 else "tin"
    if group.startswith("BO_") and "_PCB" in part:
        return "wing"
    if group.startswith("BO_") and "silkscreen" in part:
        return "silk"
    if group.startswith("U1"):
        if r > g > b and r - b > 0.25:
            return "antenna" if y > 38.6 else "gold"
        if near(color, 0.38, 0.34, 0.30) or near(color, 0.59, 0.64, 0.85):
            return "lid"
        return "black_board"
    if group.startswith("LED"):
        return "led_on" if b < 0.3 else "white"
    if "TFT_2" in part:
        if near(color, 1, 1, 1):
            return "frame"
        return "flex" if r > 0.3 and b < 0.2 else "bezel"
    if "UG-2864" in part:
        return "glass" if top > 4.0 else "black"
    if group.startswith(("IPS", "OLED", "MAX", "MIC")):
        if part.startswith("Board"):
            return "black_board" if group.startswith("MIC") and not near(color, 1, 0.96, 0.78) else "gold" if r > 0.5 else "vendor_board"
        if "0805" in part and near(color, 0.78, 0.46, 0.0):
            return "ceramic"
        if "ICS" in part:
            return "mic_can" if r > 0.3 else "black"
    if near(color, 0.71, 0.50, 0.21):
        return "gold"
    if near(color, 0.65, 0.64, 0.57, tolerance=0.02):
        return "tin"
    if near(color, 0.78, 0.77, 0.63):
        return "white"
    if near(color, 0.12, 0.06, 0.04):
        return "ceramic"
    if near(color, 0.09, 0.42, 0.17):
        return "green"
    if near(color, 0.67, 0.32, 0.01):
        return "button"
    if group.startswith(("BO_", "SW1", "SW2")) and r > 0.18 and near(color, r, r, r):
        return "steel"
    if near(color, 1, 1, 1):
        return "tin"
    if max(color) < 0.10:
        return "epoxy"
    return None


def chain(obj):
    names = []
    while obj:
        names.append(obj.name)
        obj = obj.parent
    return names[::-1]


main_board, leftovers = [], {}
for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
    group = (chain(obj) + ["", ""])[1]
    corners = [obj.matrix_world @ Vector(c) / MM for c in obj.bound_box]
    if group.startswith(("LOA_", "PIN_")):  # drawn again below with smooth shapes
        obj.hide_render = True
        continue
    if group.startswith("=>"):
        main_board.append(obj)
    top, y = max(c.z for c in corners), min(c.y for c in corners)
    for slot in obj.material_slots:
        if not slot.material:
            continue
        color = tuple(slot.material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value[:3])
        name = finish(group, obj.data.name + " " + obj.name, color, top, y)
        if name is None:
            leftovers.setdefault((group, tuple(round(c, 2) for c in color)), 0)
            continue
        slot.link = "OBJECT"
        slot.material = M[name]
print("## kept their CAD colour:", sorted(leftovers))


# ---------------------------------------------------------------------------
# What the CAD models do not have
# ---------------------------------------------------------------------------
def link(name, data, mat):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    if mat:
        data.materials.append(M[mat] if isinstance(mat, str) else mat)
    return obj


FONTS = {k: bpy.data.fonts.load(f"C:/Windows/Fonts/{f}") for k, f in {"bold": "arialbd.ttf", "mono": "consolab.ttf"}.items()}


def write(text, x, y, z, height, mat="laser", turn=0.0, font="bold"):
    """Flat printed text centred on (x, y), capital letters `height` mm tall."""
    curve = bpy.data.curves.new("text", "FONT")
    curve.body, curve.font = text, FONTS[font]
    curve.size = height / 0.716 * MM
    curve.align_x, curve.align_y = "CENTER", "CENTER"
    obj = link("text", curve, mat)
    obj.location = (x * MM, y * MM, (z + 0.012) * MM)
    obj.rotation_euler.z = math.radians(turn)
    return obj


def box(name, x0, y0, z0, x1, y1, z1, mat, bevel=0.3):
    corners = [(x * MM, y * MM, z * MM) for z in (z0, z1) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(corners, [], faces)
    mesh.shade_smooth()
    obj = link(name, mesh, mat)
    if bevel:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width, mod.segments, mod.harden_normals = bevel * MM, 5, True
    return obj


def lathe(name, x, y, profile, mat, steps=96):
    """Turns a (radius, z) profile around the vertical axis at (x, y)."""
    verts = [((x + r * math.cos(a)) * MM, (y + r * math.sin(a)) * MM, z * MM)
             for r, z in profile for a in (2 * math.pi * k / steps for k in range(steps))]
    faces = [(i * steps + k, i * steps + (k + 1) % steps, (i + 1) * steps + (k + 1) % steps, (i + 1) * steps + k)
             for i in range(len(profile) - 1) for k in range(steps)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.shade_smooth()
    return link(name, mesh, mat)


def wire(points, mat, radius=0.65):
    curve = bpy.data.curves.new("wire", "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.resolution_u = "3D", radius * MM, 4, 20
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for point, place in zip(spline.bezier_points, points):
        point.co = Vector(place) * MM
        point.handle_left_type = point.handle_right_type = "AUTO"
    return link("wire", curve, mat)


def screen(name, image, x0, y0, x1, y1, z, strength):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(x * MM, y * MM, z * MM) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new()
    for loop, place in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[loop].uv = place
    mat = surface(name, (0.002, 0.002, 0.003), 0.06, coat=1.0)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    picture = nodes.new("ShaderNodeTexImage")
    picture.image = bpy.data.images.load(str(HERE / "modules_3d" / "screens" / image))
    links.new(picture.outputs["Color"], nodes["Principled BSDF"].inputs["Emission Color"])
    nodes["Principled BSDF"].inputs["Emission Strength"].default_value = strength
    return link(name, mesh, mat)


screen("ips_picture", "ips.png", -5.46, -57.30, 35.34, -26.70, 4.18, 1.6)
screen("oled_picture", "oled.png", 48.29, -44.18, 77.71, -29.48, 4.79, 1.3)

# Printed markings (part numbers from the bill of materials)
write("ESP32-S3-WROOM-1", 0.0, 32.2, 4.70, 1.15, "engrave")
write("N16R8", 0.0, 29.6, 4.70, 1.0, "engrave")
write("ESPRESSIF", 0.0, 34.9, 4.70, 1.15, "engrave")
write("TP4056", -20.2, 13.9, 3.10, 0.62)
write("AP2112", -5.0, 13.2, 3.06, 0.42, turn=90)
write("USBLC6", 0.0, -5.5, 3.06, 0.42, turn=90)
write("MAX\n98357A", 51.0, 37.1, 3.58, 0.42)
write("2.0 IPS  240x320", 39.8, -42.0, 1.72, 1.5, "silk", 90)
write("I2S MIC", 49.0, -8.4, 1.62, 0.95, "silk")


def resistor_code(value):
    found = re.fullmatch(r"([\d.]+)\s*([kKmMrR]?)(\d*).*", value)
    if not found:
        return None
    ohm = float(found[1] + ("." + found[3] if found[3] else "")) * {"k": 1e3, "m": 1e6}.get(found[2].lower(), 1)
    if ohm < 10:
        return "0" if ohm == 0 else str(ohm).replace(".", "R")
    zeros = int(math.floor(math.log10(ohm))) - 1
    return f"{round(ohm / 10 ** zeros)}{zeros}"


pcb = (HERE / "ai_holopet.kicad_pcb").read_text(encoding="utf-8")
for block in re.split(r"\n\t\(footprint ", pcb)[1:]:
    if not block.startswith('"Resistor_SMD'):
        continue
    x, y, *turn = map(float, re.search(r"\n\t\t\(at ([^)]*)\)", block)[1].split())
    code = resistor_code(re.search(r'"Value" "([^"]*)"', block)[1])
    if code:
        angle = turn[0] if turn else 0.0
        write(code, x - ORIGIN[0], ORIGIN[1] - y, 2.06, 0.42, "silk", (angle + 90) % 180 - 90)

# LiPo cell: x -71..-41, y 17..57
box("pouch", -70.8, 20.0, -1.7, -41.2, 56.6, 7.9, "foil", 2.6)
box("seal", -70.0, 17.6, 2.0, -42.0, 21.0, 2.5, "foil", 0.1)
box("protection", -68.0, 17.3, 2.5, -44.0, 20.2, 3.6, "wing", 0.1)
box("tape", -70.95, 19.7, -1.85, -41.05, 24.0, 8.02, "tape", 2.6)
write("Li-Po 3.7V", -56.0, 44.0, 7.90, 3.0, "ink")
write("103040   1200mAh", -56.0, 38.6, 7.90, 2.0, "ink")
write("+", -62.0, 27.0, 7.90, 2.4, "red")
write("-", -50.0, 27.0, 7.90, 2.4, "ink")

# Speaker: centre (57, 11), 28 mm
SX, SY = 57.0, 11.0
lathe("magnet", SX, SY, [(0, -1.8), (8.0, -1.8), (8.0, 0.6), (9.2, 0.7), (9.4, 1.4), (13.2, 1.7)], "steel")
lathe("basket", SX, SY, [(13.2, 1.7), (14.0, 1.8), (14.0, 3.2), (13.7, 3.4), (12.9, 3.4), (12.9, 2.9)], "steel")
lathe("surround", SX, SY, [(12.9, 2.9)] + [(12.9 - 2.6 * k / 14, 2.9 + 1.0 * math.sin(math.pi * k / 14)) for k in range(1, 15)], "rubber")
lathe("cone", SX, SY, [(10.3, 2.9), (9.6, 2.75), (8.0, 2.2), (6.2, 1.6), (5.4, 1.5)], "cone")
lathe("cap", SX, SY, [(5.5 * math.cos(a), 1.5 + 1.9 * math.sin(a)) for a in (math.pi / 2 * k / 16 for k in range(17))], "cap")
box("speaker_tab", SX - 4.5, SY - 15.6, -0.4, SX + 4.5, SY - 13.4, 0.4, "laminate", 0.1)
for side in (-2.6, 2.6):
    lathe("joint", SX + side, SY - 14.7, [(0.95, 0.4), (0.85, 0.8), (0.5, 1.1), (0.0, 1.2)], "tin", 24)


def plug(x, y):
    """JST PH crimp housing pushed into the board connector."""
    box("plug", x - 2.95, y - 1.7, 4.0, x + 2.95, y + 1.3, 9.6, "white", 0.25)


plug(-28.5, 12.6)
plug(29.5, 14.4)
for x, mat, bow in ((-29.5, "red", 0.0), (-27.5, "wire_black", 1.6)):
    start = -60.0 if mat == "red" else -52.0
    wire([(start, 18.6, 3.9), (start + 1.0, 14.6 - bow, 1.6), (-42.0, 12.6 - bow, -0.9 + bow / 3), (-35.5, 12.8 - bow, 6.5),
          (x - 1.5, 12.4, 13.6), (x, 12.4, 9.4)], mat)
for x, mat, bow in ((28.5, "red", 1.6), (30.5, "wire_black", 0.0)):
    end = SX - 2.6 if mat == "red" else SX + 2.6
    wire([(end, SY - 14.7, 0.9), (end - 2.5, SY - 15.6 - bow / 2, 0.6), (45.0, -3.6 - bow / 2, -1.2), (39.6, 4.0 - bow, 1.0),
          (35.5, 11.4 - bow, 8.6), (x + 1.8, 14.2, 13.4), (x, 14.2, 9.4)], mat)


# ---------------------------------------------------------------------------
# Studio
# ---------------------------------------------------------------------------
table = surface("table", (0.50, 0.50, 0.49), 0.55, bump=0.12, bump_scale=700)
size = 1.6
mesh = bpy.data.meshes.new("table")
mesh.from_pydata([(-size, -size, FLOOR * MM), (size, -size, FLOOR * MM), (size, size, FLOOR * MM), (-size, size, FLOOR * MM)], [], [(0, 1, 2, 3)])
link("table", mesh, table)

world = bpy.data.worlds.new("studio")
scene.world = world
if world.node_tree is None:
    world.use_nodes = True
background = world.node_tree.nodes.get("Background")
sky = world.node_tree.nodes.new("ShaderNodeTexEnvironment")
sky.image = bpy.data.images.load(str(Path(bpy.utils.system_resource("DATAFILES")) / "studiolights" / "world" / "studio.exr"))
where, around = world.node_tree.nodes.new("ShaderNodeTexCoord"), world.node_tree.nodes.new("ShaderNodeMapping")
world.node_tree.links.new(where.outputs["Generated"], around.inputs["Vector"])
world.node_tree.links.new(around.outputs["Vector"], sky.inputs["Vector"])
world.node_tree.links.new(sky.outputs["Color"], background.inputs["Color"])
background.inputs["Strength"].default_value = 0.55

centre = Vector((CENTRE[0] * MM, CENTRE[1] * MM, 0))


lamps = []


def lamp(place, watts, width, depth, color=(1, 1, 1)):
    data = bpy.data.lights.new("lamp", "AREA")
    data.shape, data.size, data.size_y, data.energy, data.color = "RECTANGLE", width, depth, watts, color
    lamps.append((link("lamp", data, None), Vector(place)))


lamp((-0.32, 0.30, 0.42), 5.0, 0.30, 0.22, (1.0, 0.97, 0.92))
lamp((0.45, 0.05, 0.30), 1.6, 0.25, 0.25, (0.90, 0.95, 1.0))

camera_data = bpy.data.cameras.new("camera")
camera_data.lens, camera_data.clip_start = 85, 0.01
camera_data.dof.use_dof = True
camera_data.dof.aperture_fstop = 20
camera = link("camera", camera_data, None)
scene.camera = camera


def aim(azimuth, elevation, distance):
    a, e = math.radians(azimuth), math.radians(elevation)
    offset = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * distance
    camera.location = centre + offset
    camera.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()
    camera_data.dof.focus_distance = distance
    # The light goes with the camera, as if the parts lay on a turntable; otherwise a lamp mirrors straight into the lens.
    turn = Matrix.Rotation(math.radians(azimuth - LIT_FOR), 3, "Z")
    for obj, place in lamps:
        obj.location = centre + turn @ place
        obj.rotation_euler = (-(turn @ place)).to_track_quat("-Z", "Y").to_euler()
    around.inputs["Rotation"].default_value[2] = -math.radians(azimuth - LIT_FOR)


scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = SAMPLES
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.03
scene.cycles.use_denoising = True
scene.cycles.max_bounces, scene.cycles.caustics_reflective, scene.cycles.caustics_refractive = 6, False, False
scene.render.use_persistent_data = True
scene.render.threads_mode, scene.render.threads = "FIXED", max(1, (os.cpu_count() or 4) - 2)  # leave the computer usable
scene.render.resolution_x, scene.render.resolution_y = WIDTH, WIDTH * 5 // 8
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = 0.35


def shoot(path):
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


OUT.mkdir(parents=True, exist_ok=True)
if MODE in ("still", "no_board"):
    if MODE == "no_board":
        for obj in main_board:
            obj.hide_render = True
    aim(LIT_FOR, 52, 0.445)
    shoot(OUT / f"{MODE}.png")
elif MODE == "sway":
    # sin() passes every angle twice, so only half of the frames need rendering
    for step in (0, SWAY_FRAMES // 2, *range(1, SWAY_FRAMES // 2)):  # both ends first: they show whether all fits
        path = OUT / f"half_{step:03d}.png"
        if path.exists():
            continue
        swing = math.sin(math.pi * (step / (SWAY_FRAMES / 2) - 0.5))
        aim(SWAY_DEGREES * swing, 50 - 6 * swing, 0.53)
        shoot(path)
