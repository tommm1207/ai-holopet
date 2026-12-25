"""Build AI HoloCore Flat-Bottom Upright Pentagon 2-Layer KiCad 10 PCB (62 BOM parts + 3 M3 holes)."""

from __future__ import annotations

import json
import math
import os
import re
import sys
from pathlib import Path

import pcbnew

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import hw_paths  # noqa: E402

FP_ROOT = hw_paths.FP_ROOT
PCB_PATH = str(_HERE / "ai_holopet.kicad_pcb")
PRO_PATH = str(_HERE / "ai_holopet.kicad_pro")
DSN_PATH = str(_HERE / "ai_holopet.dsn")
DRU_PATH = str(_HERE / "ai_holopet.kicad_dru")

# Flat-Bottom Upright Chamfered Regular Pentagon centered at (50.0, 50.0):
# Original circumradius 41.0mm (inradius 33.17mm), trimmed at all 5 vertices by BEVEL_APOTHEM=36.6mm (~4.4mm bevel) + 1.8mm fillets.
PENT_CX = 50.0
PENT_CY = 50.0
PENT_R = 41.0
BEVEL_APOTHEM = 36.6
PENT_CORNER_R = 1.8

NET_NAMES = [
    "GND", "+3V3", "+5V", "+5V_USB", "VSYS", "VSYS_PRE", "VBAT", "BATT_RAW", "BAT_SENSE", "MIC_VDD", "MIC_SW",
    "EN", "BOOT_BTN", "LED_A", "LED_K",
    "BAT_PROG", "CHRG_LED_A", "CHRG_LED_K", "STDBY_LED_A", "STDBY_LED_K",
    "USB_D-", "USB_D+", "CC1", "CC2",
    "TFT_SCLK", "TFT_SCLK_MCU", "TFT_MOSI", "TFT_RST", "TFT_DC", "TFT_CS", "TFT_BLK",
    "HALL_SENSE", "TOUCH_PAD", "I2C_SDA", "I2C_SCL",
    "SD_CS", "SD_MOSI", "SD_CLK", "SD_CLK_MCU", "SD_MISO",
    "AUX_IO4", "AUX_IO8", "AUX_IO13", "AUX_IO47", "UART_TX0", "UART_RX0",
    "HALO_D1", "HALO_D2", "HALO_D3",
    "MIC_SCK", "MIC_WS", "MIC_SD",
    "SPK_BCLK", "SPK_LRC", "SPK_DIN",
    "SPK_P", "SPK_N",
]

POWER_NETS = ("GND", "+3V3", "+5V", "+5V_USB", "VSYS", "VSYS_PRE", "VBAT", "BATT_RAW", "SPK_P", "SPK_N")
USB_DIFF_NETS = ("USB_D+", "USB_D-", "CC1", "CC2")
SPI_HS_NETS = ("TFT_SCLK", "TFT_SCLK_MCU", "TFT_MOSI", "TFT_CS", "TFT_DC", "SD_CLK", "SD_CLK_MCU", "SD_MOSI", "SD_MISO", "SD_CS")
I2S_AUDIO_NETS = ("MIC_SCK", "MIC_WS", "MIC_SD", "SPK_BCLK", "SPK_LRC", "SPK_DIN")

LCSC_MAP = {
    "U1": "C2913202", "J1": "C131342", "U3": "C51118", "U4": "C7519",
    "FB1": "C76815", "FB2": "C76815",
    "C1": "C19702", "C2": "C19702", "C3": "C14663", "C4": "C14663", "C5": "C15849",
    "R1": "C23186", "R2": "C23186", "R3": "C25804", "R4": "C25804", "R5": "C21190",
    "D1": "C72043", "SW1": "C318884", "SW2": "C318884", "SW3": "C54948",
    "J2": "C492407", "J3": "C492405", "J4": "C492407", "J5": "C492402", "J6": "C131337",
    "H1": "M3_HOLE", "H2": "M3_HOLE", "H3": "M3_HOLE",
    "J7": "C131342", "C6": "C14663", "J8": "C492403", "J9": "C492401", "J11": "C492407",
    "J12": "C131337",
    "U2": "C16581", "R6": "C22940", "D4": "C2286", "R7": "C21190",
    "D5": "C72043", "R8": "C21190", "J10": "C131337", "C7": "C19702",
    "D2": "C8598", "Q1": "C15127", "R11": "C25804",
    "Q2": "C15127", "R12": "C25803", "R13": "C25803", "C16": "C14663",
    "C8": "C14663", "C9": "C14663", "C10": "C19702", "C11": "C14663",
    "C12": "C19702", "C13": "C14663", "C14": "C19702", "C15": "C19702",
    "R9": "C23140", "R10": "C23140", "R14": "C23162", "R15": "C23162",
    "LED1": "C7423117", "LED2": "C7423117", "LED3": "C7423117", "LED4": "C7423117",
}

UNCONNECTED_NETS = {
    "U1": {
        "16": "unconnected-(U1-IO46-Pad16)",
        "26": "unconnected-(U1-IO45-Pad26)",
        "28": "unconnected-(U1-IO35-Pad28)",
        "29": "unconnected-(U1-IO36-Pad29)",
        "30": "unconnected-(U1-IO37-Pad30)",
    },
    "U3": {
        "4": "unconnected-(U3-NC-Pad4)",
    },
    "LED4": {
        "1": "unconnected-(LED4-DOUT-Pad1)",
    },
}


def pentagon_vertices(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    """Return 5 CW vertices with top apex at -90 deg and flat horizontal bottom edge at y = cy + r*cos(36)."""
    angles_deg = [-90.0, -18.0, 54.0, 126.0, -162.0]
    return [
        (cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
        for a in angles_deg
    ]


def truncated_pentagon_vertices(
    cx: float = PENT_CX,
    cy: float = PENT_CY,
    r: float = PENT_R,
    bevel_apothem: float = BEVEL_APOTHEM,
    inset: float = 0.0,
) -> list[tuple[float, float]]:
    """Return 10 CW vertices of flat-bottom pentagon trimmed at all 5 vertices by bevel_apothem."""
    inradius = r * math.cos(math.radians(36.0)) - inset
    bev = bevel_apothem - inset
    planes: list[tuple[float, float, float]] = []
    for ang_edge, ang_corner in [(-126.0, -90.0), (-54.0, -18.0), (18.0, 54.0), (90.0, 126.0), (162.0, -162.0)]:
        planes.append((math.cos(math.radians(ang_edge)), math.sin(math.radians(ang_edge)), inradius))
        planes.append((math.cos(math.radians(ang_corner)), math.sin(math.radians(ang_corner)), bev))

    pts: list[tuple[float, float]] = []
    for i in range(len(planes)):
        a1, b1, c1 = planes[i]
        a2, b2, c2 = planes[(i + 1) % len(planes)]
        det = a1 * b2 - a2 * b1
        if abs(det) < 1e-9:
            continue
        pts.append((cx + (c1 * b2 - c2 * b1) / det, cy + (a1 * c2 - a2 * c1) / det))
    return pts


def chamfered_zone_poly(
    cx: float = PENT_CX,
    cy: float = PENT_CY,
    r: float = PENT_R,
    bevel_apothem: float = BEVEL_APOTHEM,
    keepout_y: float = 28.2,
    edge_inset: float = 0.70,
) -> list[tuple[float, float]]:
    """Return clipped CW copper zone polygon staying clear of top U1 antenna keepout (y < keepout_y)."""
    inradius = r * math.cos(math.radians(36.0))
    dy_top = keepout_y - cy
    x_right = (inradius - dy_top * math.sin(math.radians(-54.0))) / math.cos(math.radians(-54.0))
    x_left = (inradius - dy_top * math.sin(math.radians(-126.0))) / math.cos(math.radians(-126.0))
    verts = truncated_pentagon_vertices(cx, cy, r, bevel_apothem, inset=edge_inset)
    lower = [(px, py) for px, py in verts if py > keepout_y]
    return [(cx + x_right - edge_inset, keepout_y)] + lower + [(cx + x_left + edge_inset, keepout_y)]


def add_pentagon_outline(board: pcbnew.BOARD, cx: float, cy: float, r: float, corner_r: float) -> None:
    """Create a closed Chamfered Pentagon (10-edge) Edge.Cuts outline with smooth 1.8mm corner fillets."""
    def pt(x: float, y: float) -> pcbnew.VECTOR2I:
        return pcbnew.VECTOR2I(pcbnew.FromMM(round(x, 4)), pcbnew.FromMM(round(y, 4)))

    verts = truncated_pentagon_vertices(cx, cy, r, BEVEL_APOTHEM)
    n = len(verts)
    p_in: list[tuple[float, float]] = []
    p_out: list[tuple[float, float]] = []
    mids: list[tuple[float, float]] = []

    for i in range(n):
        vx, vy = verts[i]
        px, py = verts[(i - 1) % n]
        nx, ny = verts[(i + 1) % n]

        u_in = (px - vx, py - vy)
        l_in = math.hypot(*u_in)
        u_out = (nx - vx, ny - vy)
        l_out = math.hypot(*u_out)
        ax, ay = u_in[0] / l_in, u_in[1] / l_in
        bx, by = u_out[0] / l_out, u_out[1] / l_out

        theta = math.acos(max(-0.9999, min(0.9999, ax * bx + ay * by)))
        half = theta * 0.5
        trim = min(corner_r / math.tan(half), min(l_in, l_out) * 0.42)
        eff_r = trim * math.tan(half)
        center_off = eff_r / math.sin(half)

        bis_x, bis_y = ax + bx, ay + by
        bl = math.hypot(bis_x, bis_y) or 1.0
        ux, uy = bis_x / bl, bis_y / bl

        p_in.append((vx + trim * ax, vy + trim * ay))
        p_out.append((vx + trim * bx, vy + trim * by))
        ox, oy = vx + center_off * ux, vy + center_off * uy
        mids.append((ox - eff_r * ux, oy - eff_r * uy))

    for i in range(n):
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetStart(pt(*p_out[i]))
        seg.SetEnd(pt(*p_in[(i + 1) % n]))
        seg.SetWidth(pcbnew.FromMM(0.1))
        board.Add(seg)

        arc = pcbnew.PCB_SHAPE(board)
        arc.SetShape(pcbnew.SHAPE_T_ARC)
        arc.SetLayer(pcbnew.Edge_Cuts)
        arc.SetArcGeometry(pt(*p_in[i]), pt(*mids[i]), pt(*p_out[i]))
        arc.SetWidth(pcbnew.FromMM(0.1))
        board.Add(arc)


def point_in_pentagon_margin(x: float, y: float, cx: float, cy: float, r: float) -> float:
    """Return minimum inward perpendicular distance (mm) from all 10 chamfered pentagon edges."""
    inradius = r * math.cos(math.radians(36.0))
    min_dist = 1e9
    for ang_deg, apothem in [
        (-126.0, inradius), (-54.0, inradius), (18.0, inradius), (90.0, inradius), (162.0, inradius),
        (-90.0, BEVEL_APOTHEM), (-18.0, BEVEL_APOTHEM), (54.0, BEVEL_APOTHEM), (126.0, BEVEL_APOTHEM), (-162.0, BEVEL_APOTHEM),
    ]:
        nx = math.cos(math.radians(ang_deg))
        ny = math.sin(math.radians(ang_deg))
        dist = apothem - ((x - cx) * nx + (y - cy) * ny)
        min_dist = min(min_dist, dist)
    return min_dist


def verify_board_geometry(board: pcbnew.BOARD) -> None:
    """Fail early if any copper pad sits too close to pentagon Edge.Cuts or courtyards overlap."""
    bad_pads: list[str] = []
    bboxes: list[tuple[str, float, float, float, float]] = []
    courtyards: dict[str, pcbnew.SHAPE_POLY_SET] = {}

    for fp in board.GetFootprints():
        ref = fp.GetReference()
        courtyards[ref] = pcbnew.SHAPE_POLY_SET(fp.GetCourtyard(pcbnew.F_Cu))
        cb = fp.GetCourtyard(pcbnew.F_Cu).BBox()
        bboxes.append((
            ref,
            pcbnew.ToMM(cb.GetLeft()),
            pcbnew.ToMM(cb.GetTop()),
            pcbnew.ToMM(cb.GetRight()),
            pcbnew.ToMM(cb.GetBottom()),
        ))
        for pad in fp.Pads():
            px = pcbnew.ToMM(pad.GetPosition().x)
            py = pcbnew.ToMM(pad.GetPosition().y)
            pr = max(pcbnew.ToMM(pad.GetSize().x), pcbnew.ToMM(pad.GetSize().y)) * 0.5
            margin = point_in_pentagon_margin(px, py, PENT_CX, PENT_CY, PENT_R) - pr
            if margin < 0.35:
                bad_pads.append(f"{ref}.{pad.GetNumber()} margin={margin:.2f}mm @({px:.1f},{py:.1f})")

    overlaps: list[str] = []
    for i in range(len(bboxes)):
        r1, x1a, y1a, x1b, y1b = bboxes[i]
        for j in range(i + 1, len(bboxes)):
            r2, x2a, y2a, x2b, y2b = bboxes[j]
            if min(x1b, x2b) > max(x1a, x2a) + 0.05 and min(y1b, y2b) > max(y1a, y2a) + 0.05:
                # Bounding boxes overlap; confirm on the real outlines. U1's courtyard is T-shaped (antenna
                # keep-out on top, module body below), so its bounding box alone would forbid placing the
                # +3V3 decoupling capacitors beside pins 1-2 where they belong.
                inter = pcbnew.SHAPE_POLY_SET(courtyards[r1])
                inter.BooleanIntersection(courtyards[r2])
                if inter.OutlineCount() > 0 and inter.Area() > 0.01e12:  # > 0.01 mm^2 (areas are in nm^2)
                    overlaps.append(f"{r1}<->{r2}")

    if bad_pads or overlaps:
        raise RuntimeError(
            f"Pentagon floorplan check failed! bad_pads={bad_pads}, overlaps={overlaps}"
        )


def configure_rules(board: pcbnew.BOARD, nets: dict[str, pcbnew.NETINFO_ITEM]) -> None:
    """Apply International IPC-2221 / USB 2.0 FS / SPI / I2S 2-layer EMI-optimized design rules & 5 NetClasses."""
    ds = board.GetDesignSettings()
    ds.m_TrackMinWidth = pcbnew.FromMM(0.15)
    ds.m_ViasMinSize = pcbnew.FromMM(0.50)
    ds.m_MinThroughDrill = pcbnew.FromMM(0.20)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.30)
    ds.m_HoleClearance = pcbnew.FromMM(0.25)
    ds.m_HoleToHoleMin = pcbnew.FromMM(0.25)
    ds.m_SolderMaskMinWidth = pcbnew.FromMM(0.0)
    ds.m_SilkClearance = pcbnew.FromMM(0.15)

    try:
        ns = ds.m_NetSettings
        d_nc = ns.GetDefaultNetclass()
        d_nc.SetTrackWidth(pcbnew.FromMM(0.22))
        d_nc.SetClearance(pcbnew.FromMM(0.18))
        d_nc.SetViaDiameter(pcbnew.FromMM(0.60))
        d_nc.SetViaDrill(pcbnew.FromMM(0.30))

        def register_nc(
            name: str,
            track: float,
            clr: float,
            via_d: float,
            drill: float,
            net_tuple: tuple[str, ...],
            diff_w: float | None = None,
            diff_g: float | None = None,
            diff_vg: float | None = None,
        ) -> None:
            nc = pcbnew.NETCLASS(name)
            nc.SetTrackWidth(pcbnew.FromMM(track))
            nc.SetClearance(pcbnew.FromMM(clr))
            nc.SetViaDiameter(pcbnew.FromMM(via_d))
            nc.SetViaDrill(pcbnew.FromMM(drill))
            if diff_w is not None and hasattr(nc, "SetDiffPairWidth"):
                nc.SetDiffPairWidth(pcbnew.FromMM(diff_w))
            if diff_g is not None and hasattr(nc, "SetDiffPairGap"):
                nc.SetDiffPairGap(pcbnew.FromMM(diff_g))
            if diff_vg is not None and hasattr(nc, "SetDiffPairViaGap"):
                nc.SetDiffPairViaGap(pcbnew.FromMM(diff_vg))
            ns.SetNetclass(name, nc)
            for n in net_tuple:
                if n in nets:
                    nets[n].SetNetClass(nc)

        register_nc("Power", 0.50, 0.18, 0.60, 0.30, POWER_NETS)
        register_nc("USB_Diff90", 0.25, 0.16, 0.60, 0.30, USB_DIFF_NETS, diff_w=0.25, diff_g=0.16, diff_vg=0.25)
        register_nc("SPI_HS", 0.22, 0.18, 0.60, 0.30, SPI_HS_NETS)
        register_nc("I2S_Audio", 0.22, 0.22, 0.60, 0.30, I2S_AUDIO_NETS)
    except Exception as exc:
        print("Netclass note:", exc)


def sync_kicad_pro() -> None:
    """Keep .kicad_pro NetClasses, diff-pair presets, and IPC-2221 / JLCPCB constraints in sync."""
    if not os.path.exists(PRO_PATH):
        return
    with open(PRO_PATH, encoding="utf-8") as f:
        data = json.load(f)

    def make_nc(
        name: str,
        prio: int,
        track: float,
        clr: float,
        via_d: float,
        drill: float,
        diff_w: float = 0.22,
        diff_g: float = 0.18,
        diff_vg: float = 0.25,
    ) -> dict:
        return {
            "bus_width": 12,
            "clearance": clr,
            "diff_pair_gap": diff_g,
            "diff_pair_via_gap": diff_vg,
            "diff_pair_width": diff_w,
            "line_style": 0,
            "microvia_diameter": 0.3,
            "microvia_drill": 0.1,
            "name": name,
            "pcb_color": "rgba(0, 0, 0, 0.000)",
            "priority": prio,
            "schematic_color": "rgba(0, 0, 0, 0.000)",
            "track_width": track,
            "tuning_profile": "",
            "via_diameter": via_d,
            "via_drill": drill,
            "wire_width": 6,
        }

    ns = data.setdefault("net_settings", {})
    ns["classes"] = [
        make_nc("Default", 2147483647, 0.22, 0.18, 0.60, 0.30),
        make_nc("Power", 1, 0.50, 0.18, 0.60, 0.30),
        make_nc("USB_Diff90", 2, 0.25, 0.16, 0.60, 0.30, 0.25, 0.16, 0.25),
        make_nc("SPI_HS", 3, 0.22, 0.18, 0.60, 0.30),
        make_nc("I2S_Audio", 4, 0.22, 0.22, 0.60, 0.30),
    ]
    assignments = {}
    for n in POWER_NETS:
        assignments[n] = ["Power"]
    for n in USB_DIFF_NETS:
        assignments[n] = ["USB_Diff90"]
    for n in SPI_HS_NETS:
        assignments[n] = ["SPI_HS"]
    for n in I2S_AUDIO_NETS:
        assignments[n] = ["I2S_Audio"]
    ns["netclass_assignments"] = assignments
    # KiCad rebuilds "netclass_assignments" from schematic directives and empties it on the next GUI
    # save. "netclass_patterns" is the user-owned table (Board Setup > Net Classes) and survives, so
    # write the same mapping there too; otherwise DRC falls back to the Default class after a save.
    ns["netclass_patterns"] = [
        {"netclass": classes[0], "pattern": net} for net, classes in assignments.items()
    ]

    ds = data.setdefault("board", {}).setdefault("design_settings", {})
    ds["diff_pair_dimensions"] = [
        {"gap": 0.0, "via_gap": 0.0, "width": 0.0},
        {"gap": 0.16, "via_gap": 0.25, "width": 0.25},
    ]
    ds["track_widths"] = [0.0, 0.18, 0.22, 0.25, 0.50, 0.60]
    ds["via_dimensions"] = [
        {"diameter": 0.0, "drill": 0.0},
        {"diameter": 0.60, "drill": 0.30},
    ]
    rules = ds.setdefault("rules", {})
    rules["min_through_hole_diameter"] = 0.20
    rules["min_track_width"] = 0.15
    rules["min_copper_edge_clearance"] = 0.30
    rules["min_clearance"] = 0.15

    with open(PRO_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def write_kicad_dru() -> None:
    """Write KiCad 10 custom Design Rules for 2-layer 1.6mm FR4 1oz (ai_holopet.kicad_dru)."""
    dru = """(version 1)

# ==============================================================================
# AI HoloCore (2-Layer) — International PCB Design & EMI Rules
# Standards: USB 2.0 FS, IPC-2221 / IPC-2152, JLCPCB Standard 2-Layer 1.6mm FR4 1oz
# ==============================================================================

(rule "USB2_2L_DiffPair"
\t(condition "A.inDiffPair('USB_D*') && A.Type == 'Track'")
\t(constraint track_width (min 0.18mm) (opt 0.25mm) (max 0.35mm))
\t(constraint diff_pair_gap (min 0.14mm) (opt 0.16mm))
\t(constraint length (max 75mm))
\t(constraint skew (max 5.0mm))
)

(rule "SPI_HS_40MHz"
\t(condition "A.NetClass == 'SPI_HS' && A.Type == 'Track'")
\t(constraint track_width (min 0.15mm) (opt 0.22mm))
\t(constraint length (max 95mm))
)

(rule "SPI_HS_EMI_Clearance"
\t(condition "A.NetClass == 'SPI_HS' && A.Type == 'Track' && B.Type == 'Track'")
\t(constraint clearance (min 0.18mm))
)

(rule "I2S_Audio_Isolation"
\t(condition "A.NetClass == 'I2S_Audio' && A.Type == 'Track' && B.Type == 'Track'")
\t(constraint clearance (min 0.22mm))
)

(rule "IPC2221_Power_Width"
\t(condition "A.NetClass == 'Power' && A.Type == 'Track'")
\t(constraint track_width (min 0.25mm) (opt 0.50mm))
)

(rule "IPC2221_JLCPCB_2L_Track"
\t(condition "A.Type == 'Track'")
\t(constraint track_width (min 0.15mm))
)

(rule "IPC2221_JLCPCB_2L_Fab"
\t(constraint hole_clearance (min 0.25mm))
\t(constraint edge_clearance (min 0.30mm))
\t(constraint annular_width (min 0.125mm))
)
"""
    with open(DRU_PATH, "w", encoding="utf-8") as f:
        f.write(dru)


def patch_dsn_netclasses(dsn_path: str) -> None:
    """Split KiCad-exported 2-layer DSN class into Default, Power, USB_Diff90, SPI_HS, and I2S_Audio."""
    with open(dsn_path, encoding="utf-8") as f:
        text = f.read()

    via_match = re.search(r'\(use_via\s+("?Via\[[^"\s)]+\][^"\s)]*"?)\)', text)
    if not via_match:
        raise RuntimeError("Failed to find 2-layer use_via identifier in exported DSN")
    via_id = via_match.group(1)

    text, n_struct = re.subn(
        r"\(rule\s*\(width\s+\d+\)\s*\(clearance\s+\d+\)\s*(\(clearance\s+\d+\s+\(type smd_smd\)\))?\s*\)",
        "(rule\n      (width 180)\n      (clearance 180)\n      (clearance 75 (type smd_smd))\n    )",
        text,
        count=1,
    )
    if n_struct != 1:
        raise RuntimeError("Failed to patch DSN structure rule")

    def fmt_dsn_net(n: str) -> str:
        return f'"{n}"' if any(c in n for c in "+-") else n

    special = set(POWER_NETS) | set(USB_DIFF_NETS) | set(SPI_HS_NETS) | set(I2S_AUDIO_NETS)
    default_sigs = " ".join(fmt_dsn_net(n) for n in NET_NAMES if n not in special)
    power_list = " ".join(fmt_dsn_net(n) for n in POWER_NETS)
    usb_list = " ".join(fmt_dsn_net(n) for n in USB_DIFF_NETS)
    spi_list = " ".join(fmt_dsn_net(n) for n in SPI_HS_NETS)
    i2s_list = " ".join(fmt_dsn_net(n) for n in I2S_AUDIO_NETS)

    classes_block = (
        f'    (class kicad_default {default_sigs}\n'
        f'      (circuit\n        (use_via {via_id})\n      )\n'
        '      (rule\n        (width 220)\n        (clearance 190)\n      )\n'
        '    )\n'
        f'    (class Power {power_list}\n'
        f'      (circuit\n        (use_via {via_id})\n      )\n'
        '      (rule\n        (width 500)\n        (clearance 180)\n      )\n'
        '    )\n'
        f'    (class USB_Diff90 {usb_list}\n'
        f'      (circuit\n        (use_via {via_id})\n      )\n'
        '      (rule\n        (width 250)\n        (clearance 160)\n      )\n'
        '    )\n'
        f'    (class SPI_HS {spi_list}\n'
        f'      (circuit\n        (use_via {via_id})\n      )\n'
        '      (rule\n        (width 220)\n        (clearance 200)\n      )\n'
        '    )\n'
        f'    (class I2S_Audio {i2s_list}\n'
        f'      (circuit\n        (use_via {via_id})\n      )\n'
        '      (rule\n        (width 220)\n        (clearance 230)\n      )\n'
        '    )'
    )
    text, n_cls = re.subn(
        r"\s*\(class kicad_default[\s\S]*?\(rule[\s\S]*?\)\s*\)",
        "\n" + classes_block,
        text,
        count=1,
    )
    if n_cls != 1:
        raise RuntimeError("Failed to split DSN kicad_default class")

    with open(dsn_path, "w", encoding="utf-8") as f:
        f.write(text)


# ---------------------------------------------------------------------------------------------------
# Pre-routed +3V3 feed: LDO output (U3 pin 5) -> the MCU's decoupling capacitors -> U1 pin 2, ~29 mm.
# Left to itself the autorouter daisy-chains the MCU supply through the TFT / SD connector pins (>100 mm).
# The long run is on B.Cu beside the module, where the left-hand pins fan out on F.Cu above it; the short
# run below the module is on F.Cu, so the B.Cu traffic leaving the bottom pins is not blocked.
# ---------------------------------------------------------------------------------------------------
PREROUTED_NET = "+3V3"
PREROUTED_TRACKS: list[tuple[str, list[tuple[float, float]]]] = [
    ("F.Cu", [(46.1375, 49.85), (46.1375, 48.5775), (43.90, 46.34), (39.90, 46.34)]),
    ("B.Cu", [(39.90, 46.34), (39.90, 28.675)]),
    ("F.Cu", [(37.20, 28.675), (38.90, 28.675), (39.90, 28.675), (40.20, 28.675), (40.365, 28.51), (41.25, 28.51)]),
]
PREROUTED_VIAS: list[tuple[float, float]] = [(39.90, 46.34), (39.90, 28.675)]
# Pads reached only through the feed. They are taken out of the net handed to the autorouter, which
# therefore joins the rest of +3V3 at U3 pin 5 / C2 and treats these pads as plain obstacles.
PREROUTED_HIDDEN_PINS = ("U1-2", "C13-1", "C14-1")
# The feed starts on the centre of U3 pin 5. The keepout handed to the router starts this far along the
# first segment, so that pad stays reachable from its other three sides.
PREROUTED_OPEN_START_MM = 0.55
PREROUTED_TRACK_W_MM = 0.50
PREROUTED_KEEPOUT_MARGIN_MM = 0.25   # >= the largest track clearance of any net class (I2S: 0.23 mm)


def add_prerouted_feed(board: pcbnew.BOARD, nets: dict) -> None:
    net = nets[PREROUTED_NET]
    for layer_name, pts in PREROUTED_TRACKS:
        add_locked_track(board, net, board.GetLayerID(layer_name), pts, PREROUTED_TRACK_W_MM)
    for vx, vy in PREROUTED_VIAS:
        add_locked_via(board, net, vx, vy)


def patch_dsn_prerouted(dsn_path: str) -> None:
    """Tell the autorouter about the locked feed in a form it honours.

    KiCad exports locked tracks as fixed (wiring), but FreeRouting 2.6 drops that section and routes
    straight across it. Keepouts it does respect, so each locked segment / via becomes a keepout on its
    layer, and the pads the feed already connects are removed from the net. ImportSpecctraSES keeps the
    locked tracks, so the board ends up with the feed plus the router's wiring around it.
    """
    with open(dsn_path, encoding="utf-8") as f:
        text = f.read()

    text, n_wiring = re.subn(r"\(wiring[\s\S]*?\n  \)", "(wiring\n  )", text, count=1)
    if n_wiring != 1:
        raise RuntimeError("Failed to find the DSN wiring section")

    net_re = re.compile(r'(\(net "?' + re.escape(PREROUTED_NET) + r'"?\s+\(pins\s)([^)]*)(\))')
    m = net_re.search(text)
    if not m:
        raise RuntimeError(f"Failed to find net {PREROUTED_NET} in the DSN")
    pins = m.group(2).split()
    missing = [h for h in PREROUTED_HIDDEN_PINS if h not in pins]
    if missing:
        raise RuntimeError(f"Pre-routed pins not in DSN net {PREROUTED_NET}: {missing}")
    kept = [pin for pin in pins if pin not in PREROUTED_HIDDEN_PINS]
    text = text[: m.start(2)] + " ".join(kept) + text[m.end(2):]

    def um(v: float) -> str:
        return str(int(round(v * 1000.0)))

    def poly(layer: str, corners: list[tuple[float, float]]) -> str:
        ring = corners + [corners[0]]
        coords = "  ".join(f"{um(x)} {um(-y)}" for x, y in ring)   # DSN y axis points up
        return f'    (keepout "" (polygon {layer} 0  {coords}))'

    half = PREROUTED_TRACK_W_MM / 2.0 + PREROUTED_KEEPOUT_MARGIN_MM
    keepouts: list[str] = []
    for ti, (layer_name, pts) in enumerate(PREROUTED_TRACKS):
        for si, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:])):
            length = math.hypot(x2 - x1, y2 - y1)
            ux, uy = (x2 - x1) / length, (y2 - y1) / length
            back = half
            if ti == 0 and si == 0:
                x1, y1 = x1 + ux * PREROUTED_OPEN_START_MM, y1 + uy * PREROUTED_OPEN_START_MM
                back = 0.0
            ax, ay = x1 - ux * back, y1 - uy * back
            bx, by = x2 + ux * half, y2 + uy * half
            nx, ny = -uy * half, ux * half
            keepouts.append(poly(layer_name, [(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)]))
    via_half = 0.30 + PREROUTED_KEEPOUT_MARGIN_MM
    for vx, vy in PREROUTED_VIAS:
        box = [(vx - via_half, vy - via_half), (vx + via_half, vy - via_half), (vx + via_half, vy + via_half), (vx - via_half, vy + via_half)]
        for layer_name in ("F.Cu", "B.Cu"):
            keepouts.append(poly(layer_name, box))

    text, n_via = re.subn(r'(\n    \(via "?Via\[)', "\n" + "\n".join(keepouts) + r"\1", text, count=1)
    if n_via != 1:
        raise RuntimeError("Failed to insert pre-routed keepouts into the DSN structure")

    with open(dsn_path, "w", encoding="utf-8") as f:
        f.write(text)


MODEL_3D_OVERRIDES: dict[str, tuple[str, tuple[float, float, float], tuple[float, float, float]]] = {
    "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm": (
        "${KICAD10_3DMODEL_DIR}/Package_SO.3dshapes/SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.81mm.step",
        (0.0, 0.0, 0.0),
        (0.0, 0.0, 0.0),
    ),
}


def load_fp(
    board: pcbnew.BOARD,
    lib: str,
    name: str,
    ref: str,
    val: str,
    x_mm: float,
    y_mm: float,
    rot_deg: float = 0.0,
    hide_val: bool = True,
    ref_offset: tuple[float, float] | None = None,
) -> pcbnew.FOOTPRINT:
    fp = pcbnew.FootprintLoad(os.path.join(FP_ROOT, lib), name)
    if fp is None:
        raise RuntimeError(f"Failed to load footprint: {lib}/{name}")
    lib_nick = lib[:-7] if lib.endswith(".pretty") else lib
    fp.SetFPID(pcbnew.LIB_ID(lib_nick, name))
    fp.SetReference(ref)
    fp.SetValue(val)
    fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm)))
    if rot_deg != 0.0:
        fp.SetOrientationDegrees(rot_deg)
    if hide_val:
        fp.Value().SetVisible(False)
    if ref_offset is not None:
        fp.Reference().SetPosition(
            pcbnew.VECTOR2I(pcbnew.FromMM(x_mm + ref_offset[0]), pcbnew.FromMM(y_mm + ref_offset[1]))
        )
    fp.Reference().SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.85), pcbnew.FromMM(0.85)))
    fp.Reference().SetTextThickness(pcbnew.FromMM(0.15))
    fp.Reference().SetTextAngleDegrees(0.0)
    if name in MODEL_3D_OVERRIDES:
        m_file, (ox, oy, oz), (rx, ry, rz) = MODEL_3D_OVERRIDES[name]
        models = fp.Models()
        m = models[0] if len(models) > 0 else pcbnew.FP_3DMODEL()
        m.m_Filename = m_file
        m.m_Offset = pcbnew.VECTOR3D(ox, oy, oz)
        m.m_Rotation = pcbnew.VECTOR3D(rx, ry, rz)
        if len(models) == 0:
            models.push_back(m)
    if ref in LCSC_MAP:
        fp.SetField("LCSC", LCSC_MAP[ref])
        for fld in fp.GetFields():
            if fld.GetName() == "LCSC":
                fld.SetVisible(False)
    board.Add(fp)
    return fp


def assign_pads(fp: pcbnew.FOOTPRINT, nets: dict[str, pcbnew.NETINFO_ITEM], mapping: dict[str, str]) -> dict[str, list[pcbnew.PAD]]:
    by_num: dict[str, list[pcbnew.PAD]] = {}
    for pad in fp.Pads():
        num = pad.GetNumber()
        by_num.setdefault(num, []).append(pad)
        if num in mapping:
            pad.SetNet(nets[mapping[num]])
    return by_num


def add_locked_track(
    board: pcbnew.BOARD,
    net: pcbnew.NETINFO_ITEM,
    layer: int,
    pts: list[tuple[float, float]],
    width_mm: float = 0.50,
) -> None:
    """Add a pre-routed, locked polyline. ImportSpecctraSES keeps locked tracks when it loads the routed
    session; patch_dsn_prerouted() is what makes the autorouter leave room for them."""
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        seg = pcbnew.PCB_TRACK(board)
        seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
        seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
        seg.SetWidth(pcbnew.FromMM(width_mm))
        seg.SetLayer(layer)
        seg.SetNet(net)
        seg.SetLocked(True)
        board.Add(seg)


def add_locked_via(board: pcbnew.BOARD, net: pcbnew.NETINFO_ITEM, x_mm: float, y_mm: float) -> None:
    via = pcbnew.PCB_VIA(board)
    via.SetViaType(pcbnew.VIATYPE_THROUGH)
    via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    via.SetWidth(pcbnew.FromMM(0.60))
    via.SetDrill(pcbnew.FromMM(0.30))
    via.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm)))
    via.SetNet(net)
    via.SetLocked(True)
    board.Add(via)


def add_text(board: pcbnew.BOARD, text: str, x_mm: float, y_mm: float, size_mm: float = 0.85, angle_deg: float = 0.0) -> None:
    t = pcbnew.PCB_TEXT(board)
    t.SetText(text)
    t.SetLayer(pcbnew.F_SilkS)
    t.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x_mm), pcbnew.FromMM(y_mm)))
    t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size_mm), pcbnew.FromMM(size_mm)))
    t.SetTextThickness(pcbnew.FromMM(0.15))
    if angle_deg != 0.0:
        t.SetTextAngleDegrees(angle_deg)
    board.Add(t)


def main() -> None:
    board = pcbnew.NewBoard(PCB_PATH)
    board.SetCopperLayerCount(2)
    add_pentagon_outline(board, PENT_CX, PENT_CY, PENT_R, PENT_CORNER_R)

    nets = {}
    for name in NET_NAMES:
        n = pcbnew.NETINFO_ITEM(board, name)
        board.Add(n)
        nets[name] = n

    configure_rules(board, nets)

    # 1. 3x M3 Tripod Mounting Holes (wide stable triangle below/beside U1)
    for i, (hx, hy, off) in enumerate([
        (19.0, 42.5, (0.0, 4.4)),
        (60.5, 76.8, (0.0, 4.4)),
        (81.0, 42.5, (-4.8, 0.0)),
    ], 1):
        h = load_fp(board, "MountingHole.pretty", "MountingHole_3.2mm_M3_Pad_Via", f"H{i}", "M3", hx, hy, ref_offset=off)
        assign_pads(h, nets, {"1": "GND"})

    for nc_map in UNCONNECTED_NETS.values():
        for nc_net in nc_map.values():
            n = pcbnew.NETINFO_ITEM(board, nc_net)
            board.Add(n)
            nets[nc_net] = n

    # 2. Core MCU Island: U1 ESP32-S3-WROOM-1 upright at top apex (50.0, 32.5), rot=0 (antenna TOP into keepout y<27.5)
    u1 = load_fp(board, "RF_Module.pretty", "ESP32-S3-WROOM-1", "U1", "ESP32-S3-WROOM-1", 50.0, 32.5, 0.0, ref_offset=(0.0, -3.0))
    assign_pads(u1, nets, {
        "1": "GND", "2": "+3V3", "3": "EN",
        "4": "AUX_IO4", "5": "TOUCH_PAD", "6": "I2C_SDA", "7": "I2C_SCL",
        "8": "SD_CS", "9": "SD_MOSI", "10": "SD_CLK_MCU", "11": "SD_MISO", "12": "AUX_IO8",
        "13": "USB_D-", "14": "USB_D+", "15": "BAT_SENSE",
        "17": "TFT_SCLK_MCU", "18": "TFT_MOSI", "19": "TFT_RST", "20": "TFT_DC",
        "21": "AUX_IO13", "22": "TFT_CS", "23": "TFT_BLK", "24": "AUX_IO47",
        "25": "SPK_DIN", "27": "BOOT_BTN", "31": "SPK_BCLK", "32": "SPK_LRC",
        "33": "MIC_SD", "34": "MIC_WS", "35": "MIC_SCK",
        "36": "UART_RX0", "37": "UART_TX0",
        "38": "LED_K", "39": "HALL_SENSE",
        "40": "GND", "41": "GND",
        **UNCONNECTED_NETS["U1"],
    })

    # 3. Internal 6-Pin Wing-Port JST-PH Headers wired to Rear 306deg USB-C & 234deg MicroSD Breakouts (360deg sealed base)
    j1 = load_fp(board, "Connector_JST.pretty", "JST_PH_B6B-PH-K_1x06_P2.00mm_Vertical", "J1", "USBC_WING_6P", 43.8, 79.0, 0.0, ref_offset=(5.0, -3.2))
    assign_pads(j1, nets, {"1": "+5V_USB", "2": "GND", "3": "USB_D+", "4": "USB_D-", "5": "CC1", "6": "CC2"})

    j7 = load_fp(board, "Connector_JST.pretty", "JST_PH_B6B-PH-K_1x06_P2.00mm_Vertical", "J7", "SD_WING_6P", 29.8, 70.5, 0.0, ref_offset=(7.7, -3.2))
    assign_pads(j7, nets, {"1": "+3V3", "2": "GND", "3": "SD_CS", "4": "SD_MOSI", "5": "SD_CLK", "6": "SD_MISO"})
    c6 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C6", "100nF", 24.6, 68.2, 0.0, ref_offset=(0.0, 2.0))
    assign_pads(c6, nets, {"1": "+3V3", "2": "GND"})

    # 4. Left Wing: Power, USB-C CC, TP4056 LiPo Charger & 3.3V LDO Island
    j10 = load_fp(board, "Connector_JST.pretty", "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "J10", "BATT_LIPO_3V7", 20.5, 51.0, 0.0, ref_offset=(-1.5, 4.6))
    assign_pads(j10, nets, {"1": "BATT_RAW", "2": "GND"})

    # Reverse-polarity protection for the LiPo lead (JST-PH polarity is not standardised between vendors):
    # P-MOSFET in the positive line, drain to the connector, source to VBAT, gate to GND. A battery plugged
    # in backwards leaves Vgs = 0 and the body diode reverse-biased, so nothing behind Q2 sees -3.7 V.
    c7 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C7", "10uF", 22.0, 55.25, 180.0, ref_offset=(2.9, 0.0))
    assign_pads(c7, nets, {"1": "VBAT", "2": "GND"})
    q2 = load_fp(board, "Package_TO_SOT_SMD.pretty", "SOT-23", "Q2", "AO3401A", 21.3, 58.35, 180.0, ref_offset=(0.0, 2.5))
    assign_pads(q2, nets, {"1": "GND", "2": "VBAT", "3": "BATT_RAW"})
    r1 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R1", "5.1k", 46.8, 72.5, 0.0, ref_offset=(-3.0, 0.0))
    assign_pads(r1, nets, {"1": "CC1", "2": "GND"})
    r2 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R2", "5.1k", 53.2, 72.5, 0.0, ref_offset=(2.8, 0.0))
    assign_pads(r2, nets, {"1": "CC2", "2": "GND"})

    u2 = load_fp(board, "Package_SO.pretty", "SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm", "U2", "TP4056", 29.8, 50.5, 0.0, ref_offset=(0.0, -3.6))
    assign_pads(u2, nets, {
        "1": "GND", "2": "BAT_PROG", "3": "GND", "4": "+5V",
        "5": "VBAT", "6": "STDBY_LED_K", "7": "CHRG_LED_K", "8": "+5V", "9": "GND",
    })
    r6 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R6", "2.4k", 26.8, 56.8, 0.0, ref_offset=(-2.8, 0.0))
    assign_pads(r6, nets, {"1": "BAT_PROG", "2": "GND"})
    d4 = load_fp(board, "LED_SMD.pretty", "LED_0603_1608Metric", "D4", "CHRG_RED", 31.2, 55.8, 0.0, ref_offset=(0.0, -1.8))
    assign_pads(d4, nets, {"1": "CHRG_LED_K", "2": "CHRG_LED_A"})
    r7 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R7", "1k", 31.2, 58.6, 0.0, ref_offset=(0.0, 1.8))
    assign_pads(r7, nets, {"1": "+5V", "2": "CHRG_LED_A"})
    d5 = load_fp(board, "LED_SMD.pretty", "LED_0603_1608Metric", "D5", "FULL_GRN", 35.2, 55.8, 0.0, ref_offset=(0.0, -1.8))
    assign_pads(d5, nets, {"1": "STDBY_LED_K", "2": "STDBY_LED_A"})
    r8 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R8", "1k", 35.2, 58.6, 0.0, ref_offset=(2.8, 0.0))
    assign_pads(r8, nets, {"1": "+5V", "2": "STDBY_LED_A"})

    d2 = load_fp(board, "Diode_SMD.pretty", "D_SOD-123", "D2", "B5819W", 37.5, 48.2, 0.0, ref_offset=(0.0, -1.8))
    assign_pads(d2, nets, {"1": "VSYS_PRE", "2": "+5V"})
    c15 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C15", "10uF", 23.5, 46.9, 0.0, ref_offset=(0.0, -1.8))
    assign_pads(c15, nets, {"1": "+5V", "2": "GND"})
    q1 = load_fp(board, "Package_TO_SOT_SMD.pretty", "SOT-23", "Q1", "AO3401A", 37.5, 51.5, 0.0, ref_offset=(0.0, 2.8))
    assign_pads(q1, nets, {"1": "+5V", "2": "VSYS_PRE", "3": "VBAT"})
    r11 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R11", "10k", 41.2, 51.5, 0.0, ref_offset=(0.0, 1.8))
    assign_pads(r11, nets, {"1": "+5V", "2": "GND"})

    u3 = load_fp(board, "Package_TO_SOT_SMD.pretty", "SOT-23-5", "U3", "AP2112K-3.3", 45.0, 50.8, 0.0, ref_offset=(0.0, -3.2))
    assign_pads(u3, nets, {"1": "VSYS", "2": "GND", "3": "VSYS", **UNCONNECTED_NETS["U3"], "5": "+3V3"})

    j12 = load_fp(board, "Connector_JST.pretty", "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "J12", "PWR_SW_2P", 36.5, 79.0, 0.0, ref_offset=(1.0, -3.6))
    assign_pads(j12, nets, {"1": "VSYS_PRE", "2": "VSYS"})
    # LDO capacitors sit at the regulator: C1 (input) level with U3 pin 1, C2 (output) level with U3 pin 5.
    c1 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C1", "10uF", 41.85, 49.0, 90.0, ref_offset=(-0.25, -1.9))
    assign_pads(c1, nets, {"1": "VSYS", "2": "GND"})
    c2 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C2", "10uF", 48.65, 50.6, 270.0, ref_offset=(0.0, 2.3))
    assign_pads(c2, nets, {"1": "+3V3", "2": "GND"})

    for ref, val, px, py, roff, net_a, net_b in [
        ("C3", "100nF", 48.5, 57.0, (0.0, -1.7), "+3V3", "GND"),
        ("C4", "100nF", 40.5, 60.1, (0.0, 1.8), "+3V3", "GND"),
        ("R3", "10k", 44.5, 60.1, (0.0, 1.8), "+3V3", "EN"),
        ("C5", "1uF", 48.5, 60.1, (0.0, 1.8), "EN", "GND"),
    ]:
        lib = "Resistor_SMD.pretty" if ref.startswith("R") else "Capacitor_SMD.pretty"
        name = "R_0603_1608Metric" if ref.startswith("R") else "C_0603_1608Metric"
        part = load_fp(board, lib, name, ref, val, px, py, 0.0, ref_offset=roff)
        assign_pads(part, nets, {"1": net_a, "2": net_b})

    # 5. Center-Bottom & Right Wing: TFT Display, Audio (AMP/SPK/MIC), Sensors, Switches & Expansion
    j2 = load_fp(board, "Connector_PinHeader_2.54mm.pretty", "PinHeader_1x08_P2.54mm_Vertical", "J2", "TFT_2.0_ST7789", 38.5, 64.5, 90.0, ref_offset=(18.2, 2.7))
    assign_pads(j2, nets, {
        "1": "GND", "2": "+3V3", "3": "TFT_SCLK", "4": "TFT_MOSI",
        "5": "TFT_RST", "6": "TFT_DC", "7": "TFT_CS", "8": "TFT_BLK",
    })
    j4 = load_fp(board, "Connector_PinHeader_2.54mm.pretty", "PinHeader_1x08_P2.54mm_Vertical", "J4", "MAX98357A_AMP", 54.5, 48.8, 90.0, ref_offset=(13.0, -2.5))
    assign_pads(j4, nets, {
        "1": "VSYS", "2": "GND", "3": "SPK_DIN", "4": "SPK_BCLK",
        "5": "SPK_LRC", "6": "+3V3", "7": "SPK_P", "8": "SPK_N",
    })
    j6 = load_fp(board, "Connector_JST.pretty", "JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "J6", "SPEAKER_4R3W", 78.5, 49.2, 0.0, ref_offset=(-3.8, -2.5))
    assign_pads(j6, nets, {"1": "SPK_P", "2": "SPK_N"})

    j3 = load_fp(board, "Connector_PinHeader_2.54mm.pretty", "PinHeader_1x06_P2.54mm_Vertical", "J3", "INMP441_MIC", 54.5, 53.6, 90.0, ref_offset=(6.5, 2.3))
    assign_pads(j3, nets, {
        "1": "MIC_VDD", "2": "GND", "3": "MIC_SCK", "4": "MIC_WS", "5": "MIC_SD", "6": "GND",
    })

    j8 = load_fp(board, "Connector_PinHeader_2.54mm.pretty", "PinHeader_1x04_P2.54mm_Vertical", "J8", "I2C_EXP", 52.2, 58.4, 90.0, ref_offset=(-2.8, 0.0))
    assign_pads(j8, nets, {"1": "+3V3", "2": "GND", "3": "I2C_SDA", "4": "I2C_SCL"})
    r14 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R14", "4.7k", 54.0, 61.5, 0.0, ref_offset=(-2.9, 0.0))
    assign_pads(r14, nets, {"1": "+3V3", "2": "I2C_SDA"})
    r15 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R15", "4.7k", 58.2, 61.5, 0.0, ref_offset=(3.2, 0.0))
    assign_pads(r15, nets, {"1": "+3V3", "2": "I2C_SCL"})
    j5 = load_fp(board, "Connector_PinHeader_2.54mm.pretty", "PinHeader_1x03_P2.54mm_Vertical", "J5", "HALL_3V3", 63.6, 58.4, 90.0, ref_offset=(0.0, 2.5))
    assign_pads(j5, nets, {"1": "+3V3", "2": "GND", "3": "HALL_SENSE"})

    # 8-Pin Spare Expansion GPIO Header + Touch Header
    j11 = load_fp(board, "Connector_PinHeader_2.54mm.pretty", "PinHeader_1x08_P2.54mm_Vertical", "J11", "EXP_AUX_GPIO", 54.5, 69.4, 90.0, ref_offset=(5.5, 2.5))
    assign_pads(j11, nets, {
        "1": "+3V3", "2": "GND", "3": "AUX_IO4", "4": "AUX_IO8",
        "5": "AUX_IO13", "6": "AUX_IO47", "7": "UART_TX0", "8": "UART_RX0",
    })
    j9 = load_fp(board, "Connector_PinHeader_2.54mm.pretty", "PinHeader_1x02_P2.54mm_Vertical", "J9", "TOUCH_PAD", 66.5, 79.5, 180.0, ref_offset=(0.0, -5.2))
    assign_pads(j9, nets, {"1": "TOUCH_PAD", "2": "GND"})

    # 4x Addressable Perimeter RGB Halo LEDs. Footprint follows the OPSCO SK6812MINI datasheet (top view: DOUT top-left,
    # GND bottom-left, DIN bottom-right, VDD top-right). LCSC C7423117 (SK6812MINI-C) has that pad layout.
    # WS2812B-Mini (C527089) and SK6812MINI-HS (C2922787) use a different layout and do NOT fit this footprint.
    for lref, lx, ly, lroff, din_net, dout_net in [
        ("LED1", 20.5, 34.8, (4.8, 0.0), "AUX_IO4", "HALO_D1"),
        ("LED2", 30.5, 76.4, (0.0, 2.9), "HALO_D1", "HALO_D2"),
        ("LED3", 72.2, 74.2, (0.0, 3.0), "HALO_D2", "HALO_D3"),
        ("LED4", 78.5, 36.0, (-4.9, 0.0), "HALO_D3", UNCONNECTED_NETS["LED4"]["1"]),
    ]:
        lfp = load_fp(board, "LED_SMD.pretty", "LED_SK6812MINI_PLCC4_3.5x3.5mm_P1.75mm", lref, "SK6812MINI", lx, ly, 0.0, ref_offset=lroff)
        for gi in list(lfp.GraphicalItems()):
            if hasattr(gi, "GetShownText") and gi.GetLayer() == pcbnew.F_SilkS:
                gi.SetLayer(pcbnew.F_Fab)
        assign_pads(lfp, nets, {"1": dout_net, "2": "GND", "3": din_net, "4": "VSYS"})

    sw2 = load_fp(board, "Button_Switch_SMD.pretty", "SW_SPST_TL3342", "SW2", "RST", 27.0, 63.5, 0.0, ref_offset=(0.0, -3.8))
    assign_pads(sw2, nets, {"1": "EN", "2": "GND"})
    sw1 = load_fp(board, "Button_Switch_SMD.pretty", "SW_SPST_TL3342", "SW1", "BOOT", 65.5, 64.4, 0.0, ref_offset=(-5.6, 0.0))
    assign_pads(sw1, nets, {"1": "BOOT_BTN", "2": "GND"})
    # SW3 = 1-position 2.54 mm gull-wing SMD DIP switch (LCSC C54948, DSIC01LSGET: 8.75 mm between pad rows).
    # The J-lead footprint used before (6.73 mm rows) has no orderable part behind it.
    sw3 = load_fp(board, "Button_Switch_SMD.pretty", "SW_DIP_SPSTx01_Slide_6.7x4.1mm_W8.61mm_P2.54mm_LowProfile", "SW3", "MIC_EN_SLIDE", 76.5, 56.8, 0.0, ref_offset=(0.0, 3.6))
    assign_pads(sw3, nets, {"1": "+3V3", "2": "MIC_SW"})

    r4 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R4", "10k", 76.0, 62.6, 0.0, ref_offset=(2.6, 0.0))
    assign_pads(r4, nets, {"1": "+3V3", "2": "HALL_SENSE"})
    d1 = load_fp(board, "LED_SMD.pretty", "LED_0603_1608Metric", "D1", "STATUS_LED", 76.0, 64.8, 0.0, ref_offset=(2.6, 0.0))
    assign_pads(d1, nets, {"1": "LED_K", "2": "LED_A"})
    r5 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R5", "1k", 76.0, 67.0, 0.0, ref_offset=(0.0, 1.8))
    assign_pads(r5, nets, {"1": "+3V3", "2": "LED_A"})

    # 5B. EMI / ESD / Power-Integrity & SPI Damping Filtering (12 dedicated SMD parts)
    u4 = load_fp(board, "Package_TO_SOT_SMD.pretty", "SOT-23-6", "U4", "USBLC6-2SC6", 50.0, 69.5, 0.0, ref_offset=(0.0, -2.5))
    assign_pads(u4, nets, {"1": "USB_D+", "2": "GND", "3": "USB_D-", "4": "USB_D-", "5": "+5V_USB", "6": "USB_D+"})
    fb1 = load_fp(board, "Inductor_SMD.pretty", "L_0603_1608Metric", "FB1", "220R@100MHz_2.2A", 45.6, 67.6, 0.0, ref_offset=(-3.0, -0.3))
    assign_pads(fb1, nets, {"1": "+5V", "2": "+5V_USB"})
    c8 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C8", "100nF", 45.6, 70.0, 0.0, ref_offset=(2.0, 1.2))
    assign_pads(c8, nets, {"1": "+5V_USB", "2": "GND"})

    # ESP32-S3 supply decoupling right beside U1 pin 2 (+3V3) / pin 1 (GND): rot 90 puts pad 1 (+3V3) level
    # with pin 2 and pad 2 (GND) level with pin 1, about 1 mm from the module pads. Just below the antenna
    # keep-out (y < 25.75), same place the Espressif reference designs put them.
    c13 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C13", "100nF", 38.9, 27.9, 90.0, ref_offset=(-0.2, -2.4))
    assign_pads(c13, nets, {"1": "+3V3", "2": "GND"})
    c14 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C14", "10uF", 37.2, 27.9, 90.0, ref_offset=(-2.9, -0.6))
    assign_pads(c14, nets, {"1": "+3V3", "2": "GND"})

    # Battery / supply monitor: VSYS (after the power switch, so no drain when switched off) through a
    # 100k/100k divider to IO3 (ADC1_CH2, usable while Wi-Fi is on). 4.2 V -> 2.1 V, USB (~4.7 V) -> 2.35 V.
    # All three BAT_SENSE pads end up on the right-hand side (x = 37.575), facing U1 pin 15.
    for ref, val, lib, name, px, py, rot, net_a, net_b in [
        ("R12", "100k", "Resistor_SMD.pretty", "R_0603_1608Metric", 36.8, 41.4, 0.0, "VSYS", "BAT_SENSE"),
        ("R13", "100k", "Resistor_SMD.pretty", "R_0603_1608Metric", 36.8, 43.1, 180.0, "BAT_SENSE", "GND"),
        ("C16", "100nF", "Capacitor_SMD.pretty", "C_0603_1608Metric", 36.8, 44.8, 180.0, "BAT_SENSE", "GND"),
    ]:
        part = load_fp(board, lib, name, ref, val, px, py, rot, ref_offset=(-2.9, 0.0))
        assign_pads(part, nets, {"1": net_a, "2": net_b})

    c11 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C11", "100nF", 51.0, 48.2, 90.0, ref_offset=(0.0, 1.8))
    assign_pads(c11, nets, {"1": "VSYS", "2": "GND"})
    c12 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C12", "10uF", 51.0, 51.8, 90.0, ref_offset=(0.0, 2.2))
    assign_pads(c12, nets, {"1": "VSYS", "2": "GND"})

    fb2 = load_fp(board, "Inductor_SMD.pretty", "L_0603_1608Metric", "FB2", "220R@100MHz_2.2A", 70.6, 52.7, 90.0, ref_offset=(0.0, 2.5))
    assign_pads(fb2, nets, {"1": "MIC_SW", "2": "MIC_VDD"})
    c9 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C9", "100nF", 72.6, 61.5, 90.0, ref_offset=(-2.8, 0.0))
    assign_pads(c9, nets, {"1": "MIC_VDD", "2": "GND"})
    c10 = load_fp(board, "Capacitor_SMD.pretty", "C_0603_1608Metric", "C10", "10uF", 72.6, 65.2, 90.0, ref_offset=(-2.8, 0.0))
    assign_pads(c10, nets, {"1": "MIC_VDD", "2": "GND"})

    r9 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R9", "33R", 34.0, 62.0, 0.0, ref_offset=(0.0, -1.6))
    assign_pads(r9, nets, {"1": "TFT_SCLK_MCU", "2": "TFT_SCLK"})
    r10 = load_fp(board, "Resistor_SMD.pretty", "R_0603_1608Metric", "R10", "33R", 34.0, 65.0, 0.0, ref_offset=(0.0, -1.6))
    assign_pads(r10, nets, {"1": "SD_CLK_MCU", "2": "SD_CLK"})

    # 6. 2-Layer Solid Reference Ground Plane (B.Cu = GND; F.Cu Faraday shield added post-routing in Stage 3)
    # Clip plane below y = 28.2mm to keep top vertex U1 RF antenna keepout 100% copper-free and prevent corner islands.
    plane_pts = chamfered_zone_poly(PENT_CX, PENT_CY, PENT_R, BEVEL_APOTHEM, keepout_y=28.2, edge_inset=0.70)
    for layer, net_name in [
        (pcbnew.B_Cu, "GND"),
    ]:
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(nets[net_name])
        z.SetLocalClearance(pcbnew.FromMM(0.24))
        z.SetMinThickness(pcbnew.FromMM(0.15))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        poly = z.Outline()
        poly.NewOutline()
        for px, py in plane_pts:
            poly.Append(pcbnew.FromMM(round(px, 3)), pcbnew.FromMM(round(py, 3)))
        board.Add(z)

    # 7. Crystal-clear Silkscreen Labels in open spots (zero overlap / >=0.85mm)
    add_text(board, "Tommm 2L", 32.0, 29.0, 0.90)
    add_text(board, "USBC_EXT", 42.7, 74.2, 0.85)
    add_text(board, "SD_EXT", 30.8, 67.2, 0.85)
    add_text(board, "BATT", 26.8, 44.2, 0.85)
    add_text(board, "+", 17.6, 53.0, 1.0)  # J10 pin 1 = battery positive
    add_text(board, "SPK", 72.5, 45.2, 0.85)
    add_text(board, "TFT", 38.2, 62.1, 0.85)
    add_text(board, "AUX", 55.5, 75.0, 0.85)
    add_text(board, "TOUCH", 65.2, 72.2, 0.85)

    # 8. Pre-routed (locked) +3V3 feed from the LDO to the MCU (see PREROUTED_TRACKS).
    add_prerouted_feed(board, nets)

    verify_board_geometry(board)
    write_kicad_dru()
    board.Save(PCB_PATH)
    sync_kicad_pro()
    ok_dsn = pcbnew.ExportSpecctraDSN(board, DSN_PATH)
    if ok_dsn:
        patch_dsn_netclasses(DSN_PATH)
        patch_dsn_prerouted(DSN_PATH)
    print(f"Saved 2-Layer Pentagon PCB ({len(board.GetFootprints())} fps) | ExportSpecctraDSN={ok_dsn} -> {DSN_PATH}")


if __name__ == "__main__":
    main()
