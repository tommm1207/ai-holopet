"""Build & verify KiCad 10 USB-C Wing Daughterboard (tommm_usbc_wing) with 0 ERC / 0 DRC."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

import pcbnew

PCB_DIR = Path(__file__).resolve().parent
MAIN_PCB_SCRIPTS = PCB_DIR.parent / "pcb"
sys.path.insert(0, str(MAIN_PCB_SCRIPTS))

import build_schematic as main_sch  # noqa: E402
import hw_paths  # noqa: E402
from dsn_netclass import split_dsn_netclasses  # noqa: E402

KICAD_CLI = hw_paths.KICAD_CLI
FREEROUTING = hw_paths.FREEROUTING
FP_ROOT = hw_paths.FP_ROOT

SCH_PATH = PCB_DIR / "tommm_usbc_wing.kicad_sch"
PCB_PATH = PCB_DIR / "tommm_usbc_wing.kicad_pcb"
PRO_PATH = PCB_DIR / "tommm_usbc_wing.kicad_pro"
DSN_PATH = PCB_DIR / "tommm_usbc_wing.dsn"
SES_PATH = PCB_DIR / "tommm_usbc_wing.ses"
ERC_PATH = PCB_DIR / "tommm_usbc_wing_erc.json"
DRC_PATH = PCB_DIR / "tommm_usbc_wing_drc.json"
BOM_PATH = PCB_DIR / "tommm_usbc_wing_bom.csv"
POS_PATH = PCB_DIR / "tommm_usbc_wing_pos.csv"
SCH_SVG_DIR = PCB_DIR / "sch_svg"
GERBER_DIR = PCB_DIR / "fab" / "gerbers"
STEP_PATH = PCB_DIR / "tommm_usbc_wing.step"
BARE_STEP_PATH = PCB_DIR / "tommm_usbc_wing_bare.step"
SCRATCH_BARE_PCB = hw_paths.scratch_dir("pcb_usbc_wing") / "_usbc_wing_bare.kicad_pcb"

SHEET_UUID = "9b2a4d11-7e5c-4c88-9e2b-7c4d8f210101"

# Board dimensions: 18.0 x 20.0 mm -> X=[91..109], Y=[89..109]
# Note: 1.2 mm side strips at X=[91.0..92.2] and X=[107.8..109.0] stay clear of copper/parts for CAD guide rails.
BX0, BY0 = 91.0, 89.0
BW, BH = 18.0, 20.0
BX1, BY1 = BX0 + BW, BY0 + BH
CORNER_R = 0.8

PARTS_SPEC = [
    ("J1", "Connector:USB_C_Receptacle_USB2.0_16P", "TYPE-C-31-M-12", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12", "C165948", 139.70, 88.90, 0),
    ("C1", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 101.60, 129.54, 0),
    ("J2", "Connector_Generic:Conn_01x06", "MAIN_USBC_6P", "Connector_JST:JST_PH_B6B-PH-K_1x06_P2.00mm_Vertical", "C131342", 190.50, 88.90, 0),
]

PIN_NETS = {
    "J1": {
        "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND",
        "A4": "+5V_USB", "A9": "+5V_USB", "B4": "+5V_USB", "B9": "+5V_USB",
        "A5": "CC1", "B5": "CC2",
        "A6": "USB_D+", "B6": "USB_D+",
        "A7": "USB_D-", "B7": "USB_D-",
    },
    "C1": {"1": "+5V_USB", "2": "GND"},
    "J2": {"1": "+5V_USB", "2": "GND", "3": "USB_D+", "4": "USB_D-", "5": "CC1", "6": "CC2"},
}

PCB_PLACEMENTS = {
    "J1": ("Connector_USB.pretty", "USB_C_Receptacle_HRO_TYPE-C-31-M-12", 100.0, 104.8, 0.0, "F.Cu", (0.0, 0.0), True),
    "C1": ("Capacitor_SMD.pretty", "C_0603_1608Metric", 100.0, 97.4, 0.0, "F.Cu", (-3.0, 0.0), True),
    "J2": ("Connector_JST.pretty", "JST_PH_B6B-PH-K_1x06_P2.00mm_Vertical", 95.0, 92.2, 0.0, "F.Cu", (-1.5, 4.1), True),
}

MODEL_3D_OVERRIDES = {
    "J1": (
        "${KICAD10_3DMODEL_DIR}/Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step",
        (0.0, 0.0, 0.0),
        (0.0, 0.0, 0.0),
    ),
}


def uid() -> str:
    return str(uuid.uuid4())


def generate_schematic() -> int:
    lib_ids = sorted({spec[1] for spec in PARTS_SPEC} | {"power:GND", "power:PWR_FLAG"})
    lib_blocks: list[str] = []
    lib_pins: dict[str, dict[str, tuple[float, float, float]]] = {}
    lib_bboxes: dict[str, tuple[float, float, float, float]] = {}
    for lid in lib_ids:
        blk, pmap, sbox = main_sch.build_lib_symbol(lid)
        lib_blocks.append("\t\t" + blk.replace("\n", "\n\t"))
        lib_pins[lid] = pmap
        lib_bboxes[lid] = sbox

    lines: list[str] = [
        "(kicad_sch",
        "\t(version 20250114)",
        '\t(generator "build_usbc_wing_pcb")',
        '\t(generator_version "10.0")',
        f'\t(uuid "{SHEET_UUID}")',
        '\t(paper "A4")',
        "\t(lib_symbols",
        *lib_blocks,
        "\t)",
        '\t(text "Tommm — USB-C Wing Daughterboard (306 deg Rear-Right • 6-Pin JST-PH)" (exclude_from_sim no) (at 24 22.86 0)\n'
        '\t\t(effects (font (size 2.54 2.54) (bold yes)) (justify left bottom))\n'
        f'\t\t(uuid "{uid()}")\n\t)',
    ]

    pwr_counter = 1
    placed_nc: set[tuple[float, float]] = set()

    def add_power(pwr_lib: str, val: str, x: float, y: float) -> None:
        nonlocal pwr_counter
        ref = f"#PWR{pwr_counter:04d}"
        pwr_counter += 1
        vy = round(y + 3.81, 4) if val == "GND" else round(y - 3.81, 4)
        lines.append(
            f'\t(symbol (lib_id "{pwr_lib}") (at {x} {y} 0) (unit 1)\n'
            f'\t\t(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (fields_autoplaced yes)\n'
            f'\t\t(uuid "{uid()}")\n'
            f'\t\t(property "Reference" "{ref}" (at {x} {round(y + 2.54, 4)} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "Value" "{val}" (at {x} {vy} 0) (effects (font (size 1.27 1.27))))\n'
            f'\t\t(property "Footprint" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "Datasheet" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(pin "1" (uuid "{uid()}"))\n'
            f'\t\t(instances (project "tommm_usbc_wing" (path "/{SHEET_UUID}" (reference "{ref}") (unit 1))))\n'
            f'\t)'
        )

    def add_wire(x1: float, y1: float, x2: float, y2: float) -> None:
        lines.append(f'\t(wire (pts (xy {x1} {y1}) (xy {x2} {y2}))\n\t\t(stroke (width 0) (type default))\n\t\t(uuid "{uid()}")\n\t)')

    def add_global_label(name: str, x: float, y: float, ang: float, just: str) -> None:
        lines.append(
            f'\t(global_label "{name}" (shape bidirectional) (at {x} {y} {ang}) (fields_autoplaced yes)\n'
            f'\t\t(effects (font (size 1.27 1.27)) (justify {just}))\n'
            f'\t\t(uuid "{uid()}")\n'
            f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t)'
        )

    def add_nc(x: float, y: float) -> None:
        key = (round(x, 2), round(y, 2))
        if key not in placed_nc:
            placed_nc.add(key)
            lines.append(f'\t(no_connect (at {x} {y}) (uuid "{uid()}"))')

    # PWR_FLAG for GND & +5V_USB
    add_power("power:PWR_FLAG", "PWR_FLAG", 45.72, 129.54)
    add_wire(45.72, 129.54, 45.72, 137.16)
    add_power("power:GND", "GND", 45.72, 137.16)

    add_power("power:PWR_FLAG", "PWR_FLAG", 63.50, 129.54)
    add_wire(63.50, 129.54, 71.12, 129.54)
    add_global_label("+5V_USB", 71.12, 129.54, 0, "left")

    for ref, lid, val, fp, lcsc, sx, sy, rot in PARTS_SPEC:
        pmap = lib_pins[lid]
        sbox = lib_bboxes[lid]
        min_x, min_y, max_x, max_y = sbox
        rx, ry = round(sx, 4), round(sy + min_y - 3.81, 4)
        vx, vy = round(sx, 4), round(sy + max_y + 3.81, 4)
        pin_uuids = "\n".join(
            f'\t\t(pin "{pnum}" (uuid "{uid()}"))'
            for pnum in sorted(pmap.keys(), key=lambda s: (not s.isdigit(), int(s) if s.isdigit() else s))
        )
        lines.append(
            f'\t(symbol (lib_id "{lid}") (at {sx} {sy} {rot}) (unit 1)\n'
            f'\t\t(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (fields_autoplaced yes)\n'
            f'\t\t(uuid "{uid()}")\n'
            f'\t\t(property "Reference" "{ref}" (at {rx} {ry} 0) (effects (font (size 1.27 1.27))))\n'
            f'\t\t(property "Value" "{val}" (at {vx} {vy} 0) (effects (font (size 1.27 1.27))))\n'
            f'\t\t(property "Footprint" "{fp}" (at {sx} {sy} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "Datasheet" "~" (at {sx} {sy} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "LCSC" "{lcsc}" (at {sx} {sy} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'{pin_uuids}\n'
            f'\t\t(instances (project "tommm_usbc_wing" (path "/{SHEET_UUID}" (reference "{ref}") (unit 1))))\n'
            f'\t)'
        )

        net_map = PIN_NETS[ref]
        seen_coords: set[tuple[float, float]] = set()
        for pnum, (px, py, pang) in pmap.items():
            x0, y0, out_ang = main_sch.sch_pin_pos(sx, sy, rot, px, py, pang)
            ckey = (round(x0, 2), round(y0, 2))
            if ckey in seen_coords:
                continue
            seen_coords.add(ckey)

            net = net_map.get(pnum)
            if not net:
                add_nc(x0, y0)
                continue

            if abs(out_ang - 0) < 1:
                x1 = round(x0 - 5.08, 4)
                add_wire(x0, y0, x1, y0)
                add_global_label(net, x1, y0, 180, "right")
            elif abs(out_ang - 180) < 1:
                x1 = round(x0 + 5.08, 4)
                add_wire(x0, y0, x1, y0)
                add_global_label(net, x1, y0, 0, "left")
            elif abs(out_ang - 90) < 1:
                if net == "GND":
                    yp = round(y0 + 3.81, 4)
                    add_wire(x0, y0, x0, yp)
                    add_power("power:GND", "GND", x0, yp)
                else:
                    yb = round(y0 + 2.54, 4)
                    xb = round(x0 + 3.81, 4)
                    add_wire(x0, y0, x0, yb)
                    add_wire(x0, yb, xb, yb)
                    add_global_label(net, xb, yb, 0, "left")
            else:
                yb = round(y0 - 2.54, 4)
                xb = round(x0 + 2.54, 4)
                add_wire(x0, y0, x0, yb)
                add_wire(x0, yb, xb, yb)
                add_global_label(net, xb, yb, 0, "left")

    lines.extend(["\t(sheet_instances", '\t\t(path "/"', '\t\t\t(page "1")', "\t\t)", "\t)", ")"])
    SCH_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    erc_res = subprocess.run(
        [KICAD_CLI, "sch", "erc", "--format", "json", "--severity-all", "--output", str(ERC_PATH), str(SCH_PATH)],
        capture_output=True, text=True,
    )
    erc_data = json.loads(ERC_PATH.read_text(encoding="utf-8"))
    erc_viol = sum(len(s.get("violations", [])) for s in erc_data.get("sheets", []))
    # Same columns as the main board's bom.csv, so every board carries its own LCSC part codes.
    subprocess.run(
        [
            KICAD_CLI, "sch", "export", "bom",
            "--fields", "Reference,Value,Footprint,LCSC,${QUANTITY}",
            "--group-by", "Value,Footprint,LCSC",
            "--output", str(BOM_PATH), str(SCH_PATH),
        ],
        check=True, capture_output=True,
    )
    SCH_SVG_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run([KICAD_CLI, "sch", "export", "svg", "--output", str(SCH_SVG_DIR), str(SCH_PATH)], check=True, capture_output=True)
    print(f"[USB-C Wing Stage 0] Schematic ERC rc={erc_res.returncode} | Violations={erc_viol}", flush=True)
    if erc_viol != 0:
        raise RuntimeError(f"ERC failed with {erc_viol} violations!")
    return erc_viol


def build_rounded_rect_outline(board: pcbnew.BOARD) -> None:
    """Create 18x18 mm rounded-corner Edge.Cuts outline."""
    pts = [
        ((BX0 + CORNER_R, BY0), (BX1 - CORNER_R, BY0)),
        ((BX1, BY0 + CORNER_R), (BX1, BY1 - CORNER_R)),
        ((BX1 - CORNER_R, BY1), (BX0 + CORNER_R, BY1)),
        ((BX0, BY1 - CORNER_R), (BX0, BY0 + CORNER_R)),
    ]
    for (x1, y1), (x2, y2) in pts:
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(pcbnew.FromMM(0.1))
        seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
        seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
        board.Add(seg)

    arcs = [
        ((BX1 - CORNER_R, BY0), (BX1, BY0 + CORNER_R), (BX1 - CORNER_R, BY0 + CORNER_R)),
        ((BX1, BY1 - CORNER_R), (BX1 - CORNER_R, BY1), (BX1 - CORNER_R, BY1 - CORNER_R)),
        ((BX0 + CORNER_R, BY1), (BX0, BY1 - CORNER_R), (BX0 + CORNER_R, BY1 - CORNER_R)),
        ((BX0, BY0 + CORNER_R), (BX0 + CORNER_R, BY0), (BX0 + CORNER_R, BY0 + CORNER_R)),
    ]
    for (sx, sy), (ex, ey), (cx, cy) in arcs:
        arc = pcbnew.PCB_SHAPE(board)
        arc.SetShape(pcbnew.SHAPE_T_ARC)
        arc.SetLayer(pcbnew.Edge_Cuts)
        arc.SetWidth(pcbnew.FromMM(0.1))
        mx = cx + (sx - cx + ex - cx) * (math.sqrt(2.0) / 2.0)
        my = cy + (sy - cy + ey - cy) * (math.sqrt(2.0) / 2.0)
        arc.SetArcGeometry(
            pcbnew.VECTOR2I(pcbnew.FromMM(sx), pcbnew.FromMM(sy)),
            pcbnew.VECTOR2I(pcbnew.FromMM(round(mx, 4)), pcbnew.FromMM(round(my, 4))),
            pcbnew.VECTOR2I(pcbnew.FromMM(ex), pcbnew.FromMM(ey)),
        )
        board.Add(arc)


# Net classes: written to the .kicad_pro for DRC / the editor, and to the DSN for the autorouter.
NETCLASS_NETS = {
    "Power_5V": ["+5V_USB", "GND"],
    "USB_Diff": ["USB_D+", "USB_D-"],
}
# class -> (track width um, clearance um) used for routing; VBUS carries the full charge + system current.
DSN_CLASS_RULES = {"Power_5V": (500, 200), "USB_Diff": (250, 200)}


def sync_kicad_pro() -> None:
    assignments = {net: [cls] for cls, nets in NETCLASS_NETS.items() for net in nets}
    pro_data = {
        "board": {"3dviewsettings": {}, "design_settings": {"rules": {"solder_mask_min_width": 0.0}}},
        "meta": {"filename": "tommm_usbc_wing.kicad_pro", "version": 3},
        "net_settings": {
            "classes": [
                {"name": "Default", "clearance": 0.15, "track_width": 0.25, "via_diameter": 0.60, "via_drill": 0.30},
                {"name": "Power_5V", "clearance": 0.15, "track_width": 0.50, "via_diameter": 0.65, "via_drill": 0.30},
                {"name": "USB_Diff", "clearance": 0.15, "track_width": 0.25, "diff_pair_width": 0.25, "diff_pair_gap": 0.16, "via_diameter": 0.60, "via_drill": 0.30},
            ],
            "netclass_assignments": assignments,
            # KiCad empties "netclass_assignments" on the next GUI save; the pattern table survives.
            "netclass_patterns": [{"netclass": classes[0], "pattern": net} for net, classes in assignments.items()],
        },
        "sheets": [[SHEET_UUID, "Root"]],
    }
    PRO_PATH.write_text(json.dumps(pro_data, indent=2) + "\n", encoding="utf-8")


def create_and_route_pcb() -> None:
    board = pcbnew.CreateEmptyBoard()
    board.SetCopperLayerCount(2)
    lset = board.GetEnabledLayers()
    board.SetEnabledLayers(lset)

    ds = board.GetDesignSettings()
    ds.m_TrackMinWidth = pcbnew.FromMM(0.15)
    ds.m_MinClearance = pcbnew.FromMM(0.15)
    ds.m_ViasMinSize = pcbnew.FromMM(0.50)
    ds.m_ViasMinDrill = pcbnew.FromMM(0.30)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.50)
    ds.m_SilkClearance = pcbnew.FromMM(0.15)

    build_rounded_rect_outline(board)

    # Create nets (including KiCad parity unconnected-* nets for NC pins A8/B8)
    pcb_extra_nets = {
        ("J1", "A8"): "unconnected-(J1-SBU1-PadA8)",
        ("J1", "B8"): "unconnected-(J1-SBU2-PadB8)",
    }
    all_nets = sorted({n for nm in PIN_NETS.values() for n in nm.values()} | set(pcb_extra_nets.values()))
    net_objs: dict[str, pcbnew.NETINFO_ITEM] = {}
    for nname in all_nets:
        ni = pcbnew.NETINFO_ITEM(board, nname)
        board.Add(ni)
        net_objs[nname] = ni
    board.BuildListOfNets()

    # Load & place footprints
    for ref, (lib, fpname, px, py, rot, layer_str, ref_off, hide_val) in PCB_PLACEMENTS.items():
        fp = pcbnew.FootprintLoad(os.path.join(FP_ROOT, lib), fpname)
        fp.SetFPID(pcbnew.LIB_ID(lib.removesuffix(".pretty"), fpname))
        fp.SetReference(ref)
        spec_row = next(s for s in PARTS_SPEC if s[0] == ref)
        fp.SetValue(spec_row[2])
        lcsc_field = pcbnew.PCB_FIELD(fp, pcbnew.FIELD_T_USER, "LCSC")
        lcsc_field.SetText(spec_row[4])
        lcsc_field.SetVisible(False)
        fp.Add(lcsc_field)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(px), pcbnew.FromMM(py)))
        if rot:
            fp.SetOrientationDegrees(rot)
        fp.Reference().SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(px + ref_off[0]), pcbnew.FromMM(py + ref_off[1])))
        fp.Reference().SetTextThickness(pcbnew.FromMM(0.15))
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.8), pcbnew.FromMM(0.8)))
        fp.Value().SetVisible(not hide_val)

        if ref in MODEL_3D_OVERRIDES:
            mpath, moff, mrot = MODEL_3D_OVERRIDES[ref]
            fp.Models().clear()
            m3d = pcbnew.FP_3DMODEL()
            m3d.m_Filename = mpath
            m3d.m_Offset = pcbnew.VECTOR3D(*moff)
            m3d.m_Rotation = pcbnew.VECTOR3D(*mrot)
            m3d.m_Scale = pcbnew.VECTOR3D(1.0, 1.0, 1.0)
            fp.Models().push_back(m3d)

        board.Add(fp)
        nmap = PIN_NETS[ref]
        for pad in fp.Pads():
            pnum = pad.GetNumber()
            if pnum in nmap:
                pad.SetNet(net_objs[nmap[pnum]])
            elif (ref, pnum) in pcb_extra_nets:
                pad.SetNet(net_objs[pcb_extra_nets[(ref, pnum)]])

    # Clean silkscreen branding on B.SilkS (min height >= 0.80mm, clear of J2 TH pins at Y~92.2 & J1 SH pads at Y>=101.67)
    for text_str, tx, ty, sz in [
        ("Tommm USB-C", 100.0, 98.8, (0.95, 0.95)),
        ("5V G D+ D- C1 C2", 100.0, 96.4, (0.85, 0.85)),
    ]:
        t = pcbnew.PCB_TEXT(board)
        t.SetText(text_str)
        t.SetLayer(pcbnew.B_SilkS)
        t.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(tx), pcbnew.FromMM(ty)))
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(sz[0]), pcbnew.FromMM(sz[1])))
        t.SetTextThickness(pcbnew.FromMM(0.15))
        t.SetMirrored(True)
        board.Add(t)

    # F.Cu & B.Cu GND zones inset by 1.35mm on left/right for insulated slide-in guide rail edges
    for layer_id in (pcbnew.B_Cu, pcbnew.F_Cu):
        zone = pcbnew.ZONE(board)
        zone.SetLayer(layer_id)
        zone.SetNet(net_objs["GND"])
        zone.SetIsFilled(False)
        zone.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        zone.SetMinThickness(pcbnew.FromMM(0.20))
        zone.SetLocalClearance(pcbnew.FromMM(0.20))
        zone.SetThermalReliefGap(pcbnew.FromMM(0.30))
        zone.SetThermalReliefSpokeWidth(pcbnew.FromMM(0.30))
        poly = zone.Outline()
        poly.NewOutline()
        for cx, cy in [(BX0 + 1.35, BY0 + 0.55), (BX1 - 1.35, BY0 + 0.55), (BX1 - 1.35, BY1 - 0.55), (BX0 + 1.35, BY1 - 0.55)]:
            poly.Append(pcbnew.FromMM(cx), pcbnew.FromMM(cy))
        board.Add(zone)

    board.Save(str(PCB_PATH))
    sync_kicad_pro()

    pcbnew.ExportSpecctraDSN(board, str(DSN_PATH))
    dsn_txt = DSN_PATH.read_text(encoding="utf-8")
    dsn_txt = split_dsn_netclasses(
        dsn_txt, {cls: (NETCLASS_NETS[cls], width, clearance) for cls, (width, clearance) in DSN_CLASS_RULES.items()}
    )
    DSN_PATH.write_text(dsn_txt, encoding="utf-8")

    subprocess.run(
        [FREEROUTING, "-de", str(DSN_PATH), "-do", str(SES_PATH), "--router.autorouter.max_passes=25", "--router.optimizer.enabled=true"],
        check=True, capture_output=True, text=True,
    )

    board = pcbnew.LoadBoard(str(PCB_PATH))
    ok = pcbnew.ImportSpecctraSES(board, str(SES_PATH))

    # Add 4 GND stitching vias away from pads & tracks
    gnd_code = board.GetNetcodeFromNetname("GND")
    pads = [(pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y), max(pcbnew.ToMM(p.GetSize().x), pcbnew.ToMM(p.GetSize().y)) * 0.5) for fp in board.GetFootprints() for p in fp.Pads()]
    segs = [(pcbnew.ToMM(tr.GetStart().x), pcbnew.ToMM(tr.GetStart().y), pcbnew.ToMM(tr.GetEnd().x), pcbnew.ToMM(tr.GetEnd().y), pcbnew.ToMM(tr.GetWidth()) * 0.5) for tr in board.GetTracks() if tr.Type() == pcbnew.PCB_TRACE_T]
    vias = [(pcbnew.ToMM(tr.GetPosition().x), pcbnew.ToMM(tr.GetPosition().y)) for tr in board.GetTracks() if tr.Type() == pcbnew.PCB_VIA_T]

    def pt_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        if l2 < 1e-9:
            return math.hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    for vx, vy in [(93.2, 107.2), (106.8, 107.2), (93.2, 98.2), (106.8, 98.2)]:
        if any(math.hypot(vx - ox, vy - oy) < 1.2 for ox, oy in vias):
            continue
        if any(math.hypot(vx - px, vy - py) < pr + 0.7 for px, py, pr in pads):
            continue
        if any(pt_seg(vx, vy, x1, y1, x2, y2) < hw + 0.7 for x1, y1, x2, y2, hw in segs):
            continue
        via = pcbnew.PCB_VIA(board)
        via.SetViaType(pcbnew.VIATYPE_THROUGH)
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetWidth(pcbnew.FromMM(0.60))
        via.SetDrill(pcbnew.FromMM(0.30))
        via.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(vx), pcbnew.FromMM(vy)))
        board.Add(via)
        via.SetNetCode(gnd_code)
        vias.append((vx, vy))

    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(str(PCB_PATH))
    sync_kicad_pro()
    print(f"[USB-C Wing Stage 2] ImportSpecctraSES={ok} | Tracks/Vias={len(board.GetTracks())}", flush=True)


def drc_and_export(erc_viol: int) -> None:
    def run_drc():
        res = subprocess.run(
            [KICAD_CLI, "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity", "--output", str(DRC_PATH), str(PCB_PATH)],
            capture_output=True, text=True,
        )
        return res, json.loads(DRC_PATH.read_text(encoding="utf-8"))

    drc_res, drc_json = run_drc()
    # Prune any isolated stitching via if flagged via_dangling
    dangling = [v for v in drc_json.get("violations", []) if v.get("type") == "via_dangling"]
    if dangling and len(dangling) == len(drc_json.get("violations", [])):
        bad_pts = [(it["pos"]["x"], it["pos"]["y"]) for v in dangling for it in v.get("items", []) if "pos" in it]
        board = pcbnew.LoadBoard(str(PCB_PATH))
        for tr in list(board.GetTracks()):
            if tr.Type() == pcbnew.PCB_VIA_T:
                vx, vy = pcbnew.ToMM(tr.GetPosition().x), pcbnew.ToMM(tr.GetPosition().y)
                if any(math.hypot(vx - bx, vy - by) < 0.05 for bx, by in bad_pts):
                    board.Remove(tr)
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        board.Save(str(PCB_PATH))
        drc_res, drc_json = run_drc()

    viol = len(drc_json.get("violations", []))
    unconn = len(drc_json.get("unconnected_items", []))
    parity = len(drc_json.get("schematic_parity", []))
    print(f"[USB-C Wing Stage 3] ERC={erc_viol} | DRC Violations={viol} | Unconnected={unconn} | Parity={parity}", flush=True)
    if viol != 0 or unconn != 0 or parity != 0:
        for v in drc_json.get("violations", [])[:10]:
            print("  DRC VIOL:", v.get("type"), v.get("description"))
        for u in drc_json.get("unconnected_items", [])[:10]:
            print("  UNCONN:", u.get("description"))
        for p in drc_json.get("schematic_parity", [])[:10]:
            print("  PARITY:", p.get("description"))
        raise RuntimeError("USB-C Wing DRC/Parity check failed!")

    if GERBER_DIR.exists():
        shutil.rmtree(GERBER_DIR)
    GERBER_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run([KICAD_CLI, "pcb", "export", "gerbers", "-o", str(GERBER_DIR), str(PCB_PATH)], check=True, capture_output=True)
    subprocess.run([KICAD_CLI, "pcb", "export", "drill", "-o", str(GERBER_DIR), str(PCB_PATH)], check=True, capture_output=True)
    # Same ready-to-upload archive as the main board and the MicroSD wing.
    gerber_zip = PCB_DIR / "fab" / "gerbers.zip"
    with zipfile.ZipFile(gerber_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for gf in sorted(GERBER_DIR.iterdir()):
            if gf.is_file():
                zf.write(gf, gf.name)
    subprocess.run([KICAD_CLI, "pcb", "export", "pos", "--format", "csv", "--units", "mm", "-o", str(POS_PATH), str(PCB_PATH)], check=True, capture_output=True)
    subprocess.run([KICAD_CLI, "pcb", "export", "step", "--subst-models", "-o", str(STEP_PATH), str(PCB_PATH)], check=True, capture_output=True)

    SCRATCH_BARE_PCB.parent.mkdir(parents=True, exist_ok=True)
    b_bare = pcbnew.LoadBoard(str(PCB_PATH))
    for fp in b_bare.GetFootprints():
        fp.Models().clear()
    b_bare.Save(str(SCRATCH_BARE_PCB))
    subprocess.run([KICAD_CLI, "pcb", "export", "step", "-o", str(BARE_STEP_PATH), str(SCRATCH_BARE_PCB)], check=True, capture_output=True)

    for side, rot, out_name in [
        ("top", "-35,0,35", "tommm_usbc_wing_3d_iso.png"),
        ("top", "0,0,0", "tommm_usbc_wing_3d_top.png"),
        ("bottom", "0,0,0", "tommm_usbc_wing_3d_bottom.png"),
    ]:
        subprocess.run(
            [KICAD_CLI, "pcb", "render", "--side", side, "--rotate", rot, "--width", "1200", "--height", "900", "-o", str(PCB_DIR / out_name), str(PCB_PATH)],
            check=True, capture_output=True,
        )
    print(f"[USB-C Wing Stage 4] Exported Gerbers, Drill, BOM, POS, STEP ({STEP_PATH.stat().st_size} B) & 3D PNGs!", flush=True)


def main() -> None:
    PCB_DIR.mkdir(parents=True, exist_ok=True)
    erc_viol = generate_schematic()
    create_and_route_pcb()
    drc_and_export(erc_viol)


if __name__ == "__main__":
    main()
