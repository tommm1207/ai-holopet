"""Headless Blender 5.3 Cycles Photorealistic Studio Renderer for AI HoloCore V4."""

from __future__ import annotations

import math
import os
import shutil
import tempfile
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

_HERE = Path(__file__).resolve().parent


def _scratch_root() -> Path:
    """Folder for throw-away STL / texture files.

    $HOLOPET_HW_SCRATCH if set; otherwise the folder earlier runs used on the original workstation (so the
    textures cached there are still found); otherwise a folder under the system temp directory.
    """
    env = os.environ.get("HOLOPET_HW_SCRATCH")
    if env:
        return Path(env)
    legacy = Path.home() / ".gemini" / "antigravity" / "brain" / "4a868450-b554-45e2-8ef4-ec58c01899db" / "scratch"
    if legacy.is_dir():
        return legacy
    return Path(tempfile.gettempdir()) / "holopet_hw"


# build_holocore_cad.py writes the STL parts into <scratch>/blender_parts; the tex_*.png textures are read
# from <scratch> itself.
SCRATCH_DIR = _scratch_root()
PARTS_DIR = SCRATCH_DIR / "blender_parts"
RENDER_OUT_DIR = _HERE / "exports" / "renders"
# Optional second copy of every render: $HOLOPET_RENDER_COPY_DIR, or the folder above the original
# workstation's scratch folder when that is the one in use. None = keep the renders in RENDER_OUT_DIR only.
_copy_dir = os.environ.get("HOLOPET_RENDER_COPY_DIR")
ARTIFACT_DIR = (
    Path(_copy_dir) if _copy_dir
    else (SCRATCH_DIR.parent if not os.environ.get("HOLOPET_HW_SCRATCH") and ".gemini" in SCRATCH_DIR.parts else None)
)

SCALE = 0.01  # 1 CAD mm = 1 cm in Blender (hero ~1.2m tall for realistic DoF & shadows)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_bsdf(bsdf, **kwargs) -> None:
    aliases = {
        "Coat Weight": ["Coat Weight", "Clearcoat"],
        "Coat Roughness": ["Coat Roughness", "Clearcoat Roughness"],
        "Transmission Weight": ["Transmission Weight", "Transmission"],
        "Emission Color": ["Emission Color", "Emission"],
        "Emission Strength": ["Emission Strength"],
    }
    for k, val in kwargs.items():
        if k in bsdf.inputs:
            bsdf.inputs[k].default_value = val
        else:
            for alt in aliases.get(k, []):
                if alt in bsdf.inputs:
                    bsdf.inputs[alt].default_value = val
                    break


def make_pbr_mat(
    name: str,
    color=(0.8, 0.8, 0.8, 1.0),
    metallic=0.0,
    roughness=0.35,
    coat=0.0,
    transmission=0.0,
    ior=1.45,
    emission=None,
    emission_strength=0.0,
    noise_bump=0.0,
    noise_scale=180.0,
):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    set_bsdf(
        bsdf,
        **{
            "Base Color": color,
            "Metallic": metallic,
            "Roughness": roughness,
            "Coat Weight": coat,
            "Coat Roughness": 0.08,
            "Transmission Weight": transmission,
            "IOR": ior,
            "Emission Color": emission if emission else (0.0, 0.0, 0.0, 1.0),
            "Emission Strength": emission_strength,
        },
    )
    if noise_bump > 0.0:
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = noise_scale
        tex.inputs["Detail"].default_value = 6.0
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = noise_bump
        bump.inputs["Distance"].default_value = 0.002
        nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def make_glass_mat(name: str, color=(0.93, 0.98, 1.0, 1.0), roughness=0.015, ior=1.52):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    glass = nt.nodes.new("ShaderNodeBsdfGlass")
    glass.inputs["Color"].default_value = color
    glass.inputs["Roughness"].default_value = roughness
    glass.inputs["IOR"].default_value = ior
    nt.links.new(glass.outputs["BSDF"], out.inputs["Surface"])
    return mat


def make_beamsplitter_mat(name: str):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.36
    glass = nt.nodes.new("ShaderNodeBsdfGlass")
    glass.inputs["Color"].default_value = (0.75, 0.95, 1.0, 1.0)
    glass.inputs["Roughness"].default_value = 0.015
    glass.inputs["IOR"].default_value = 1.52
    gloss = nt.nodes.new("ShaderNodeBsdfGlossy")
    gloss.inputs["Color"].default_value = (0.45, 0.92, 1.0, 1.0)
    gloss.inputs["Roughness"].default_value = 0.02
    nt.links.new(glass.outputs["BSDF"], mix.inputs[1])
    nt.links.new(gloss.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return mat


def make_emissive_tex_mat(name: str, img_path: Path, strength: float = 3.5, roughness: float = 0.15):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    img_node = nt.nodes.new("ShaderNodeTexImage")
    img_node.image = bpy.data.images.load(str(img_path))
    img_node.extension = "CLIP"
    set_bsdf(
        bsdf,
        **{
            "Base Color": (0.02, 0.03, 0.04, 1.0),
            "Roughness": roughness,
            "Coat Weight": 0.65,
            "Emission Strength": strength,
        },
    )
    nt.links.new(img_node.outputs["Color"], bsdf.inputs["Base Color"])
    em_key = "Emission Color" if "Emission Color" in bsdf.inputs else "Emission"
    nt.links.new(img_node.outputs["Color"], bsdf.inputs[em_key])
    return mat


def import_stl_part(name: str, filepath: Path, mat, smooth_angle_deg: float | None = 36.0) -> bpy.types.Object:
    if hasattr(bpy.ops.wm, "stl_import"):
        bpy.ops.wm.stl_import(filepath=str(filepath), global_scale=SCALE)
    else:
        bpy.ops.import_mesh.stl(filepath=str(filepath), global_scale=SCALE)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    if smooth_angle_deg is not None and len(obj.data.polygons) > 0:
        # Smooth shading only across angles below threshold (clean industrial CAD look)
        for p in obj.data.polygons:
            p.use_smooth = True
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.split_angle = math.radians(smooth_angle_deg)
        mod.use_edge_angle = True
    return obj


def project_top_uv(obj: bpy.types.Object, xmin_m: float, xmax_m: float, ymin_m: float, ymax_m: float) -> None:
    mesh = obj.data
    if not mesh.uv_layers:
        mesh.uv_layers.new(name="UVMap")
    uv_layer = mesh.uv_layers.active.data
    dx = max(1e-6, xmax_m - xmin_m)
    dy = max(1e-6, ymax_m - ymin_m)
    for poly in mesh.polygons:
        for loop_idx in poly.loop_indices:
            v = mesh.vertices[mesh.loops[loop_idx].vertex_index].co
            uv_layer[loop_idx].uv = ((v.x - xmin_m) / dx, (v.y - ymin_m) / dy)


def setup_studio_environment() -> None:
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 56
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = True
    if hasattr(scene.cycles, "denoiser"):
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 8
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 6

    scene.render.resolution_x = 1280
    scene.render.resolution_y = 854
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    # AgX / Filmic color management
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    scene.view_settings.exposure = -0.15

    # Deep neutral studio world
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.018, 0.022, 0.030, 1.0)
        bg.inputs["Strength"].default_value = 0.48

    # Studio Cyclorama Pedestal Floor at Z=0
    bpy.ops.mesh.primitive_plane_add(size=10.0, location=(0.0, 0.0, -0.001))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    floor_mat = make_pbr_mat("StudioFloorMat", color=(0.020, 0.024, 0.032, 1.0), metallic=0.05, roughness=0.45, noise_bump=0.006, noise_scale=70.0)
    floor.data.materials.append(floor_mat)

    # 3-Point Studio Softbox Lighting (balanced to preserve velvety ceramic shading)
    def add_area(name, loc, target, size_x, size_y, energy, color):
        bpy.ops.object.light_add(type="AREA", location=loc)
        lt = bpy.context.active_object
        lt.name = name
        lt.data.shape = "RECTANGLE"
        lt.data.size = size_x
        lt.data.size_y = size_y
        lt.data.energy = energy
        lt.data.color = color
        direction = Vector(target) - Vector(loc)
        lt.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lt

    add_area("OverheadSoftbox", (0.2, 0.4, 2.3), (0.0, 0.0, 0.45), 2.4, 2.4, 125.0, (1.0, 0.99, 0.97))
    add_area("KeySoftbox", (1.65, 1.45, 1.15), (0.0, 0.0, 0.48), 1.4, 1.6, 95.0, (1.0, 0.95, 0.89))
    add_area("RimStripCool", (-1.75, -0.55, 1.05), (0.0, 0.0, 0.50), 0.65, 2.1, 120.0, (0.76, 0.91, 1.0))
    add_area("RearFillWarm", (0.45, -1.85, 1.20), (0.0, 0.0, 0.42), 1.3, 1.1, 88.0, (1.0, 0.95, 0.90))


def add_oled_active_panel(mat_oled_hud) -> bpy.types.Object:
    """Create thin recessed OLED active display plane flush on front +90 deg 26.6 deg visor face."""
    s = 2.0 / math.sqrt(5.0)
    c = 1.0 / math.sqrt(5.0)
    r_in = 45.01 * SCALE
    n = Vector((0.0, s, c))
    origin = Vector((0.0, r_in * s, 45.0 * SCALE + r_in * c))
    x_dir = Vector((-1.0, 0.0, 0.0))
    y_dir = n.cross(x_dir)

    hw = 11.2 * SCALE
    hh = 6.2 * SCALE
    mesh = bpy.data.meshes.new("OledActiveScreen")
    verts = [
        origin + x_dir * hw - y_dir * hh,
        origin - x_dir * hw - y_dir * hh,
        origin - x_dir * hw + y_dir * hh,
        origin + x_dir * hw + y_dir * hh,
    ]
    mesh.from_pydata([v[:] for v in verts], [], [(0, 1, 2, 3)])
    mesh.uv_layers.new(name="UVMap")
    # Flip U horizontally so text reads left-to-right when viewed from +Y
    uvs = [(1.0, 0.0), (0.0, 0.0), (0.0, 1.0), (1.0, 1.0)]
    for li, uv in enumerate(uvs):
        mesh.uv_layers.active.data[li].uv = uv
    obj = bpy.data.objects.new("OledActivePanel", mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat_oled_hud)
    return obj


def make_camera(name: str, loc, target, lens_mm: float = 50.0, dof_fstop: float | None = None) -> bpy.types.Object:
    bpy.ops.object.camera_add(location=loc)
    cam = bpy.context.active_object
    cam.name = name
    cam.data.lens = lens_mm
    cam.data.clip_start = 0.01
    cam.data.clip_end = 50.0
    direction = Vector(target) - Vector(loc)
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    if dof_fstop is not None:
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = direction.length
        cam.data.dof.aperture_fstop = dof_fstop
    return cam


def main() -> None:
    RENDER_OUT_DIR.mkdir(parents=True, exist_ok=True)
    clear_scene()
    setup_studio_environment()

    # Materials
    mats = {
        "shell": make_pbr_mat("CeramicAero", (0.88, 0.90, 0.93, 1.0), metallic=0.04, roughness=0.22, coat=0.45, noise_bump=0.015, noise_scale=220.0),
        "cut_face": make_pbr_mat("CutSectionMat", (0.58, 0.62, 0.68, 1.0), metallic=0.15, roughness=0.45),
        "base": make_pbr_mat("GunmetalAlu", (0.08, 0.10, 0.13, 1.0), metallic=0.88, roughness=0.28, noise_bump=0.01, noise_scale=300.0),
        "wings": make_pbr_mat("DarkAnodizedWing", (0.07, 0.08, 0.11, 1.0), metallic=0.86, roughness=0.26),
        "halo": make_pbr_mat("HaloDiffuser", (0.10, 0.84, 1.0, 1.0), roughness=0.25, transmission=0.35, emission=(0.10, 0.84, 1.0, 1.0), emission_strength=3.6),
        "crown_cyan": make_pbr_mat("CrownCyan", (0.08, 0.82, 0.98, 1.0), roughness=0.20, emission=(0.08, 0.82, 0.98, 1.0), emission_strength=3.2),
        "visor_trim": make_pbr_mat("SunsetOrange", (0.94, 0.34, 0.05, 1.0), metallic=0.82, roughness=0.24),
        "visor_glass": make_pbr_mat("ObsidianGlass", (0.012, 0.015, 0.022, 1.0), metallic=0.10, roughness=0.04, coat=0.95),
        "prism": make_glass_mat("OpticalCrystal", (0.94, 0.98, 1.0, 1.0), roughness=0.012, ior=1.52),
        "beamsplitter": make_beamsplitter_mat("BeamSplitter45"),
        "mid_chassis": make_pbr_mat("MJF_CarbonNylon", (0.07, 0.075, 0.085, 1.0), roughness=0.52, noise_bump=0.035, noise_scale=320.0),
        "brass_hw": make_pbr_mat("BrassM3", (0.90, 0.66, 0.18, 1.0), metallic=0.96, roughness=0.20),
        "lipo": make_pbr_mat("LiPoPouch", (0.72, 0.75, 0.80, 1.0), metallic=0.85, roughness=0.35),
        "lipo_kapton": make_pbr_mat("KaptonAmber", (0.85, 0.42, 0.02, 1.0), roughness=0.14, coat=0.5, transmission=0.35),
        "battery_cover": make_pbr_mat("BatteryCoverPETG", (0.05, 0.055, 0.06, 1.0), roughness=0.55),
        "pcb_board": make_emissive_tex_mat("KiCadPCB_Top", SCRATCH_DIR / "tex_pcb_top.png", strength=0.06, roughness=0.38),
        "pcb_metal": make_pbr_mat("BrushedNickel", (0.78, 0.81, 0.85, 1.0), metallic=0.95, roughness=0.22),
        "pcb_gold": make_pbr_mat("ENIG_Gold", (0.95, 0.72, 0.18, 1.0), metallic=0.98, roughness=0.16),
        "pcb_ic_black": make_pbr_mat("EpoxyBlack", (0.025, 0.028, 0.032, 1.0), roughness=0.38),
        "pcb_caps": make_pbr_mat("MLCC_Tan", (0.68, 0.46, 0.24, 1.0), roughness=0.32),
        "pcb_jst": make_pbr_mat("JST_Cream", (0.90, 0.87, 0.79, 1.0), roughness=0.45),
        "pcb_leds_cyan": make_pbr_mat("LED_Cyan", (0.10, 0.96, 1.0, 1.0), roughness=0.15, emission=(0.10, 0.96, 1.0, 1.0), emission_strength=6.5),
        "pcb_led_red": make_pbr_mat("LED_Red", (1.0, 0.18, 0.12, 1.0), roughness=0.15, emission=(1.0, 0.18, 0.12, 1.0), emission_strength=5.5),
        "mod_ips_pcb": make_pbr_mat("IPS_Green", (0.03, 0.24, 0.12, 1.0), roughness=0.35),
        "mod_ips_screen": make_emissive_tex_mat("IPS_Active", SCRATCH_DIR / "tex_ips_core.png", strength=4.2, roughness=0.12),
        "mod_oled_pcb": make_pbr_mat("OLED_Blue", (0.03, 0.16, 0.52, 1.0), roughness=0.34),
        "mod_speaker": make_pbr_mat("SpeakerCone", (0.04, 0.045, 0.052, 1.0), roughness=0.65),
        "mod_speaker_coil": make_pbr_mat("SpeakerCopper", (0.85, 0.42, 0.16, 1.0), metallic=0.94, roughness=0.22),
        "mod_amp_pcb": make_pbr_mat("AmpPurple", (0.24, 0.06, 0.42, 1.0), roughness=0.34),
        "mod_amp_term": make_pbr_mat("AmpTermGreen", (0.04, 0.42, 0.15, 1.0), roughness=0.45),
        "mod_mic_pcb": make_pbr_mat("MicBlue", (0.03, 0.18, 0.56, 1.0), roughness=0.34),
        "mod_mic_can": make_pbr_mat("MicSilver", (0.80, 0.82, 0.86, 1.0), metallic=0.95, roughness=0.20),
        "mod_hall": make_pbr_mat("HallBlack", (0.03, 0.035, 0.04, 1.0), roughness=0.36),
        "mod_mic_switch": make_pbr_mat("MicSwitchSteel", (0.78, 0.80, 0.84, 1.0), metallic=0.92, roughness=0.28),
        "mod_usbc_pcb": make_pbr_mat("UsbcPcbDark", (0.04, 0.05, 0.07, 1.0), roughness=0.36),
        "mod_usbc_port": make_pbr_mat("UsbcReceptacle", (0.82, 0.84, 0.88, 1.0), metallic=0.96, roughness=0.18),
        "mod_usbc_tongue": make_pbr_mat("UsbcTongueBlack", (0.02, 0.025, 0.03, 1.0), roughness=0.35),
        "mod_usbc_jst": make_pbr_mat("UsbcJstCream", (0.92, 0.89, 0.82, 1.0), roughness=0.45),
        "mod_sd_pcb": make_pbr_mat("SdPcbBlue", (0.03, 0.18, 0.56, 1.0), roughness=0.34),
        "mod_sd_cage": make_pbr_mat("SdSteelCage", (0.78, 0.81, 0.85, 1.0), metallic=0.95, roughness=0.22),
        "mod_sd_card": make_pbr_mat("SdCardBlack", (0.025, 0.03, 0.038, 1.0), roughness=0.32),
        "mod_sd_jst": make_pbr_mat("SdJstCream", (0.92, 0.89, 0.82, 1.0), roughness=0.45),
        "wires_red": make_pbr_mat("WireRedPVC", (0.78, 0.06, 0.06, 1.0), roughness=0.45),
        "wires_black": make_pbr_mat("WireBlackPVC", (0.03, 0.032, 0.038, 1.0), roughness=0.48),
        "wires_signal": make_pbr_mat("WireDataPVC", (0.06, 0.58, 0.78, 1.0), roughness=0.42),
    }
    oled_hud_mat = make_emissive_tex_mat("OLED_HUD_Live", SCRATCH_DIR / "tex_oled_hud.png", strength=3.4, roughness=0.06)

    objs: dict[str, bpy.types.Object] = {}
    for name, mat in mats.items():
        if name == "cut_face":
            continue
        stl_path = PARTS_DIR / f"{name}.stl"
        if not stl_path.exists():
            print(f"[WARN] Missing STL: {stl_path}")
            continue
        smooth_deg = 15.0 if name in ("shell", "prism", "beamsplitter", "lipo", "mod_ips_screen") else 38.0
        objs[name] = import_stl_part(name, stl_path, mat, smooth_angle_deg=smooth_deg)

    # Project crisp real KiCad bare_top artwork onto pcb_board
    if "pcb_board" in objs:
        project_top_uv(objs["pcb_board"], -38.04 * SCALE, 38.04 * SCALE, -32.36 * SCALE, 40.00 * SCALE)
    if "mod_ips_screen" in objs:
        project_top_uv(objs["mod_ips_screen"], -11.8 * SCALE, 11.8 * SCALE, -11.8 * SCALE, 11.8 * SCALE)
    objs["oled_panel"] = add_oled_active_panel(oled_hud_mat)

    def render_to(filename: str, cam_obj: bpy.types.Object, samples: int = 56) -> None:
        bpy.context.scene.camera = cam_obj
        bpy.context.scene.cycles.samples = samples
        out_p = RENDER_OUT_DIR / filename
        bpy.context.scene.render.filepath = str(out_p)
        bpy.ops.render.render(write_still=True)
        if ARTIFACT_DIR is not None and ARTIFACT_DIR.is_dir():
            shutil.copy2(out_p, ARTIFACT_DIR / filename)
        print(f"Rendered -> {out_p} ({out_p.stat().st_size:,} bytes)")

    # 1. HERO SHOT (Front OLED Tommm HUD on left + Crisscross Speaker on RIGHT + Origami Crystal Web + Crystal Prism)
    cam_hero = make_camera("CamHero", (-1.68, 2.08, 1.15), (0.0, 0.02, 0.56), lens_mm=45.0, dof_fstop=6.3)
    render_to("holocore_photo_hero.png", cam_hero, samples=48)

    # 1b. REAR CRYSTAL-WEB & DETAILED PORT SHOT (Full prism + detailed hollow USB-C 306deg + MicroSD 234deg + Sealed 360 Halo)
    cam_rear = make_camera("CamRear", (1.72, -1.85, 1.24), (0.0, 0.0, 0.56), lens_mm=44.0, dof_fstop=6.3)
    render_to("holocore_photo_rear.png", cam_rear, samples=48)

    # 1c. UNDERSIDE "Tommm" ENGRAVING SHOT (Hide StudioFloor + add soft BottomFill)
    studio_floor = bpy.data.objects.get("StudioFloor")
    if studio_floor:
        studio_floor.hide_render = True
    bpy.ops.object.light_add(type="AREA", location=(0.40, 0.50, -1.60))
    bot_fill = bpy.context.active_object
    bot_fill.name = "BottomFill"
    bot_fill.data.shape = "RECTANGLE"
    bot_fill.data.size = 1.6
    bot_fill.data.size_y = 1.6
    bot_fill.data.energy = 85.0
    bot_fill.data.color = (0.95, 0.98, 1.0)
    bot_fill.rotation_euler = (Vector((0.0, 0.0, 0.0)) - Vector((0.40, 0.50, -1.60))).to_track_quat("-Z", "Y").to_euler()
    cam_bottom = make_camera("CamBottom", (0.0, 0.55, -1.85), (0.0, 0.0, 0.02), lens_mm=56.0, dof_fstop=8.0)
    render_to("holocore_photo_bottom.png", cam_bottom, samples=44)
    bot_fill.hide_render = True
    if studio_floor:
        studio_floor.hide_render = False

    # 2. MACRO PCB 52-PART SHOT (shell & prism temporarily hidden, focused directly on 52-part PCB, brass standoffs, mid-chassis feet, LiPo)
    shell_group = (
        "shell", "wings", "visor_trim", "visor_glass", "oled_panel", "crown_cyan", "halo", "prism", "beamsplitter",
        "mod_ips_pcb", "mod_ips_screen", "mod_oled_pcb", "mod_speaker", "mod_speaker_coil",
        "mod_mic_pcb", "mod_mic_can", "mod_hall", "mod_mic_switch",
        "mod_usbc_pcb", "mod_usbc_port", "mod_usbc_tongue", "mod_usbc_jst",
        "mod_sd_pcb", "mod_sd_cage", "mod_sd_card", "mod_sd_jst",
    )
    for k in shell_group:
        if k in objs:
            objs[k].hide_render = True
    cam_macro = make_camera("CamMacroPCB", (0.82, 0.78, 0.78), (0.0, -0.02, 0.24), lens_mm=60.0, dof_fstop=4.5)
    render_to("holocore_photo_macro_pcb.png", cam_macro, samples=56)
    for k in shell_group:
        if k in objs:
            objs[k].hide_render = False

    # 3. EXPLODED ASSEMBLY SHOT (7 physical tiers: entire Gunmetal Base up to 30mm Crystal Prism cleanly framed)
    z_offsets = {
        "base": -0.15,
        "lipo": -0.02, "lipo_kapton": -0.02,
        "battery_cover": 0.06,
        "pcb_board": 0.14, "pcb_metal": 0.14, "pcb_gold": 0.14, "pcb_ic_black": 0.14, "pcb_caps": 0.14, "pcb_jst": 0.14, "pcb_leds_cyan": 0.14, "pcb_led_red": 0.14,
        "brass_hw": 0.18,
        "mid_chassis": 0.34, "mod_amp_pcb": 0.34, "mod_amp_term": 0.34,
        "wires_red": 0.24, "wires_black": 0.24, "wires_signal": 0.24,
        "halo": 0.45,
        "shell": 0.62, "wings": 0.62, "visor_trim": 0.62, "visor_glass": 0.62, "oled_panel": 0.62, "crown_cyan": 0.62,
        "mod_oled_pcb": 0.62, "mod_speaker": 0.62, "mod_speaker_coil": 0.62, "mod_mic_pcb": 0.62, "mod_mic_can": 0.62, "mod_hall": 0.62,
        "mod_mic_switch": 0.62,
        "mod_usbc_pcb": 0.62, "mod_usbc_port": 0.62, "mod_usbc_tongue": 0.62, "mod_usbc_jst": 0.62,
        "mod_sd_pcb": 0.62, "mod_sd_cage": 0.62, "mod_sd_card": 0.62, "mod_sd_jst": 0.62,
        "mod_ips_pcb": 0.80, "mod_ips_screen": 0.80,
        "prism": 0.96, "beamsplitter": 0.96,
    }
    orig_z = {k: o.location.z for k, o in objs.items()}
    for k, dz in z_offsets.items():
        if k in objs:
            objs[k].location.z = orig_z[k] + dz
    cam_exp = make_camera("CamExploded", (2.55, 2.95, 1.65), (0.0, 0.0, 0.92), lens_mm=36.0, dof_fstop=8.0)
    render_to("holocore_photo_exploded.png", cam_exp, samples=44)
    for k, oz in orig_z.items():
        objs[k].location.z = oz

    # 4. REAL CAD BOOLEAN CUTAWAY SHOT (slices ONLY +X side cleanly away from Front OLED Visor & INMP441 boss!)
    bm = bmesh.new()
    ang = math.radians(-28.0)
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        # Local X in [0.16, 1.40], Y in [-1.2, 1.2], Z in [-0.1, 0.892] -> clears OLED (+16.5mm) & cuts cleanly open into the chamber
        lx = (v.co.x + 0.5) * 1.25 + 0.16
        ly = v.co.y * 2.2
        lz = (v.co.z + 0.5) * 0.992 - 0.10
        rx = lx * math.cos(ang) - ly * math.sin(ang)
        ry = lx * math.sin(ang) + ly * math.cos(ang)
        v.co = Vector((rx, ry, lz))
    cut_mesh = bpy.data.meshes.new("CutawayBoxMesh")
    bm.to_mesh(cut_mesh)
    bm.free()
    cutter = bpy.data.objects.new("CutawayCutter", cut_mesh)
    bpy.context.collection.objects.link(cutter)
    cutter.hide_render = True
    cutter.display_type = "WIRE"

    cut_targets = ("shell", "base", "wings", "halo", "mod_speaker", "mod_speaker_coil")
    added_mods = []
    for k in cut_targets:
        if k in objs:
            objs[k].data.materials.append(mats["cut_face"])
            m = objs[k].modifiers.new(name="CutBool", type="BOOLEAN")
            m.operation = "DIFFERENCE"
            m.solver = "EXACT"
            m.object = cutter
            added_mods.append((objs[k], m))

    cam_cut = make_camera("CamCutaway", (1.72, 1.98, 1.12), (0.0, 0.0, 0.55), lens_mm=45.0, dof_fstop=6.3)
    render_to("holocore_photo_cutaway.png", cam_cut, samples=52)

    for obj, mod in added_mods:
        obj.modifiers.remove(mod)


if __name__ == "__main__":
    main()
