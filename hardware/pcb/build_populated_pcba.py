"""Build Full Module-Mounted PCBA 3D STEP & High-Res Render (2-layer main board + all plug-in modules)."""

from __future__ import annotations

import os
import struct
import tempfile
from pathlib import Path

import numpy as np
import cadquery as cq
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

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


PCB_STEP = str(_HERE / "ai_holopet.step")
OUT_STEP = str(_HERE / "ai_holopet_pcba_full.STEP")
OUT_PNG = str(_HERE / "ai_holopet_pcba_full.png")
TMP_STL_DIR = str(_scratch_root() / "pcba_2l_stl")


def build_and_export() -> None:
    os.makedirs(TMP_STL_DIR, exist_ok=True)
    pcb_base = cq.importers.importStep(PCB_STEP)

    # All coordinates in KiCad STEP frame: (kx, -ky, kz) where PCB sits at kz in [0, 1.6]
    # 1. MAX98357A I2S Amp Breakout mounted on J4 (x=54.5..72.3, y=48.8)
    amp_pcb = cq.Workplane("XY").workplane(offset=9.2).center(63.4, -46.0).rect(19.0, 17.5).extrude(1.6)
    amp_ic = cq.Workplane("XY").workplane(offset=10.8).center(63.4, -46.0).rect(4.2, 4.2).extrude(0.9)
    amp_term = cq.Workplane("XY").workplane(offset=10.8).center(63.4, -39.5).rect(8.5, 6.2).extrude(6.5)

    # 2. INMP441 MEMS Mic Breakout mounted on J3 (x=54.5..67.2, y=53.6)
    mic_pcb = cq.Workplane("XY").workplane(offset=9.2).center(60.85, -53.6).circle(7.2).extrude(1.6)
    mic_can = cq.Workplane("XY").workplane(offset=10.8).center(60.85, -53.6).rect(4.7, 3.8).extrude(1.2)
    mic_ring = cq.Workplane("XY").workplane(offset=10.82).center(60.85, -53.6).circle(2.2).extrude(0.3)

    # 3. Hall sensor (3.3 V type) plugged into J5 (x=63.6..68.7, y=58.4)
    hall_leads = cq.Workplane("XY").workplane(offset=1.6).center(63.6, -58.4).rect(0.6, 0.6).extrude(9.5)
    for dx in (2.54, 5.08):
        hall_leads = hall_leads.union(
            cq.Workplane("XY").workplane(offset=1.6).center(63.6 + dx, -58.4).rect(0.6, 0.6).extrude(9.5)
        )
    hall_head = cq.Workplane("XY").workplane(offset=11.0).center(66.14, -58.4).rect(4.2, 3.0).extrude(4.2)

    # 4. Screen #2: 0.96" SSD1306 I2C OLED Display mounted on J8 (x=52.2..59.8, y=58.4)
    oled_pcb = cq.Workplane("XY").workplane(offset=13.5).center(56.0, -59.5).rect(27.0, 27.0).extrude(1.6)
    oled_glass = cq.Workplane("XY").workplane(offset=15.1).center(56.0, -59.5).rect(24.5, 14.5).extrude(1.4)
    oled_hud = cq.Workplane("XY").workplane(offset=16.52).center(56.0, -59.5).rect(21.0, 10.5).extrude(0.25)

    # 5. Screen #1: 1.3" IPS ST7789 SPI Display + 30mm Hologram Prism mounted above J2 (x=38.5..56.3, y=64.5)
    ips_pcb = cq.Workplane("XY").workplane(offset=21.0).center(47.4, -64.5).rect(28.0, 36.0).extrude(1.6)
    ips_glass = cq.Workplane("XY").workplane(offset=22.6).center(47.4, -63.0).rect(26.0, 26.0).extrude(1.8)
    holo_prism = cq.Workplane("XY").workplane(offset=24.5).center(47.4, -63.0).rect(30.0, 30.0).extrude(30.0)

    # 6. 28mm 4-Ohm 3W Dynamic Speaker connected to J6 (x=78.5, y=49.2)
    spk_body = cq.Workplane("XY").workplane(offset=0.5).center(88.0, -49.2).circle(14.0).extrude(5.5)
    spk_coil = cq.Workplane("XY").workplane(offset=6.0).center(88.0, -49.2).circle(6.5).extrude(1.8)

    # 7. 3.7V 1000mAh LiPo Battery suspended cleanly below PCB connected to J10
    lipo_cell = cq.Workplane("XY").workplane(offset=-11.5).center(48.0, -56.0).rect(40.0, 32.0).extrude(7.0)
    lipo_tape = cq.Workplane("XY").workplane(offset=-11.6).center(32.0, -56.0).rect(7.5, 32.4).extrude(7.3)

    parts = [
        ("pentagon_pcb_2l_61fps", pcb_base, (0.12, 0.32, 0.21, 1.0)),
        ("mod_max98357a_pcb", amp_pcb, (0.43, 0.16, 0.85, 1.0)),
        ("mod_max98357a_ic", amp_ic, (0.10, 0.12, 0.16, 1.0)),
        ("mod_max98357a_term", amp_term, (0.15, 0.39, 0.92, 1.0)),
        ("mod_inmp441_pcb", mic_pcb, (0.10, 0.12, 0.16, 1.0)),
        ("mod_inmp441_can", mic_can, (0.78, 0.80, 0.84, 1.0)),
        ("mod_inmp441_port", mic_ring, (0.92, 0.70, 0.03, 1.0)),
        ("mod_hall_leads", hall_leads, (0.76, 0.79, 0.84, 1.0)),
        ("mod_hall_a3144", hall_head, (0.12, 0.14, 0.18, 1.0)),
        ("mod_oled_i2c_pcb", oled_pcb, (0.11, 0.30, 0.85, 1.0)),
        ("mod_oled_i2c_glass", oled_glass, (0.04, 0.06, 0.10, 1.0)),
        ("mod_oled_i2c_hud", oled_hud, (0.02, 0.71, 0.83, 1.0)),
        ("mod_ips_spi_pcb", ips_pcb, (0.08, 0.10, 0.14, 1.0)),
        ("mod_ips_spi_glass", ips_glass, (0.04, 0.06, 0.10, 1.0)),
        ("mod_holo_prism_30mm", holo_prism, (0.35, 0.82, 0.98, 0.35)),
        ("mod_speaker_28mm", spk_body, (0.12, 0.14, 0.18, 1.0)),
        ("mod_speaker_coil", spk_coil, (0.85, 0.47, 0.06, 1.0)),
        ("mod_lipo_1000mah", lipo_cell, (0.76, 0.79, 0.84, 1.0)),
        ("mod_lipo_kapton", lipo_tape, (0.96, 0.62, 0.04, 1.0)),
    ]

    assy = cq.Assembly(name="AI_HoloCore_Full_Populated_PCBA")
    for name, shp, rgba in parts:
        assy.add(shp, name=name, color=cq.Color(*rgba))
    assy.save(OUT_STEP, "STEP")
    print(f"Exported Full Populated PCBA STEP -> {OUT_STEP} ({os.path.getsize(OUT_STEP):,} bytes)")

    # Render crisp 2-angle PNG (Top-ISO & Side Profile) from STL triangles
    def load_stl(p: str):
        with open(p, "rb") as f:
            f.seek(80)
            n = struct.unpack("<I", f.read(4))[0]
            dt = np.dtype([("norm","<3f4"),("v0","<3f4"),("v1","<3f4"),("v2","<3f4"),("attr","<u2")])
            arr = np.fromfile(f, dtype=dt, count=n)
        return arr["norm"], np.stack([arr["v0"], arr["v1"], arr["v2"]], axis=1)

    all_t, all_n, all_rgba = [], [], []
    lv = np.array([0.35, 0.45, 0.82]); lv /= np.linalg.norm(lv)
    for name, shp, (r, g, b, a) in parts:
        stl_p = os.path.join(TMP_STL_DIR, f"{name}.stl")
        cq.exporters.export(shp, stl_p)
        nn, tt = load_stl(stl_p)
        dot = np.clip(np.abs(nn @ lv) * 0.65 + 0.35, 0.30, 1.0)
        cols = np.column_stack([r * dot, g * dot, b * dot, np.full(len(dot), a)])
        all_t.append(tt)
        all_rgba.append(np.clip(cols, 0.0, 1.0))

    merged_t = np.concatenate(all_t, axis=0)
    merged_c = np.concatenate(all_rgba, axis=0)

    fig = plt.figure(figsize=(15, 7.5), facecolor="#0b1120")
    configs = [
        ("1. PCBA 2 lớp gắn đủ linh kiện + toàn bộ module", 34, -56, True),
        ("2. Mặt Bên (Pin LiPo Dưới + Màn OLED J8 + Màn IPS & Lăng Kính Trên)", 14, -18, False),
    ]
    for idx, (title, elev, azim, show_labels) in enumerate(configs, 1):
        ax = fig.add_subplot(1, 2, idx, projection="3d", facecolor="#0b1120")
        ax.add_collection3d(Poly3DCollection(merged_t, facecolors=merged_c, linewidths=0.02, edgecolors="#0f172a"))
        if show_labels:
            notes = [
                (50.0, -25.0, 5.0, "ESP32-S3 (U1)"),
                (35.5, -75.0, 4.0, "MicroSD (J7)"),
                (50.0, -79.0, 4.5, "USB-C (J1)"),
                (29.8, -50.5, 4.0, "TP4056 (U2)"),
                (63.4, -42.0, 18.0, "AMP MAX98357A (J4)"),
                (60.8, -53.6, 13.5, "MIC INMP441 (J3)"),
                (88.0, -49.2, 9.5, "Speaker 28mm (J6)"),
                (56.0, -59.5, 19.0, "OLED 0.96\" (J8 I2C)"),
                (47.4, -63.0, 56.5, "IPS 2.0\" + Prism (J2)"),
                (48.0, -56.0, -13.0, "LiPo 3.7V (J10)"),
            ]
            for lx, ly, lz, lbl in notes:
                ax.text(lx, ly, lz, lbl, color="#f8fafc", fontsize=7.5, fontweight="bold", ha="center")
        ax.set_xlim(5, 102)
        ax.set_ylim(-90, -5)
        ax.set_zlim(-16, 62)
        ax.set_box_aspect((1.1, 1.0, 0.85))
        ax.view_init(elev=elev, azim=azim)
        ax.set_axis_off()
        ax.set_title(title, color="#e2e8f0", fontsize=11, pad=6)

    plt.tight_layout()
    plt.savefig(OUT_PNG, dpi=150, facecolor="#0b1120")
    print(f"Rendered Full Populated PCBA PNG -> {OUT_PNG}")


if __name__ == "__main__":
    build_and_export()
