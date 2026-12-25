"""Live KiCad 10 + FreeRouting 2.6.0 orchestrator with real-time Web Studio status updates."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pcbnew

PCB_DIR = Path(__file__).resolve().parent
if str(PCB_DIR) not in sys.path:
    sys.path.insert(0, str(PCB_DIR))
import hw_paths  # noqa: E402

SCH_PATH = PCB_DIR / "ai_holopet.kicad_sch"
ERC_PATH = PCB_DIR / "erc_report.json"
BOM_PATH = PCB_DIR / "bom.csv"
PCB_PATH = PCB_DIR / "ai_holopet.kicad_pcb"
DSN_PATH = PCB_DIR / "ai_holopet.dsn"
SES_PATH = PCB_DIR / "ai_holopet.ses"
DRC_PATH = PCB_DIR / "drc_report.json"
STEP_PATH = PCB_DIR / "ai_holopet.step"
BARE_STEP_PATH = PCB_DIR / "ai_holopet_bare_pcb.step"
BARE_PNG_PATH = PCB_DIR / "ai_holopet_bare_top.png"
SCRATCH_BARE_PCB = hw_paths.scratch_dir("pcb_main") / "bare_2l.kicad_pcb"
FAB_DIR = PCB_DIR / "fab"
GERBER_DIR = FAB_DIR / "gerbers"
POS_CSV = FAB_DIR / "positions.csv"
STATUS_PATH = PCB_DIR / "live_status.json"

KICAD_CLI = hw_paths.KICAD_CLI
FREEROUTING = hw_paths.FREEROUTING

import build_pro_pcb  # noqa: E402
import build_schematic  # noqa: E402


class LiveReporter:
    """Persist atomic stage updates and rolling logs for Web Studio polling."""

    def __init__(self) -> None:
        self.logs: list[str] = []
        self.drc: dict = {}
        self.erc: dict = {}
        self.state = "running"

    def write(
        self,
        progress: int,
        stage: str,
        msg: str | None = None,
        state: str | None = None,
        drc: dict | None = None,
        erc: dict | None = None,
    ) -> None:
        if state is not None:
            self.state = state
        if drc is not None:
            self.drc = drc
        if erc is not None:
            self.erc = erc
        if msg:
            ts = time.strftime("%H:%M:%S")
            self.logs.append(f"[{ts}] {msg}")
            self.logs = self.logs[-30:]
            print(f"[{ts}] ({progress}%) {stage} | {msg}", flush=True)
        payload = {
            "state": self.state,
            "progress": progress,
            "stage": stage,
            "logs": self.logs,
            "updated_at": round(time.time(), 3),
            "drc": self.drc,
            "erc": self.erc,
        }
        tmp = PCB_DIR / "live_status.json.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, STATUS_PATH)


def export_svg(layers: str, out_name: str) -> None:
    out_file = PCB_DIR / out_name
    subprocess.run(
        [
            KICAD_CLI, "pcb", "export", "svg",
            "--mode-single",
            "--fit-page-to-board",
            "--exclude-drawing-sheet",
            "--layers", layers,
            "-o", str(out_file),
            str(PCB_PATH),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def export_layer_svgs() -> None:
    export_svg("F.Cu,B.Cu,F.Silkscreen,Edge.Cuts", "ai_holopet_2d.svg")
    export_svg("F.Cu,F.Silkscreen,Edge.Cuts", "ai_holopet_fcu.svg")
    export_svg("B.Cu,F.Silkscreen,Edge.Cuts", "ai_holopet_bcu.svg")


def run_freerouting(reporter: LiveReporter) -> None:
    cmd = [
        FREEROUTING,
        "-de", str(DSN_PATH),
        "-do", str(SES_PATH),
        "--router.autorouter.max_passes=40",
        "--router.optimizer.enabled=true",
        "--router.optimizer.max_passes=8",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    assert proc.stdout is not None
    for line in proc.stdout:
        clean = line.strip()
        if any(k in clean for k in ("Fanout stage", "Auto-routing pass", "Auto-routing stage", "Optimization", "final score", "Job '")):
            reporter.write(40, "Giai đoạn 2/5: FreeRouting AI đang đi dây & tối ưu góc 45°...", clean)
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"FreeRouting failed with exit code {rc}")


def export_schematic_artifacts(reporter: LiveReporter) -> dict:
    """Build schematic, run ERC, and export Schematic SVG + JLCPCB BOM CSV."""
    build_schematic.main()
    subprocess.run(
        [KICAD_CLI, "sch", "export", "svg", "-o", str(PCB_DIR), str(SCH_PATH)],
        check=True,
        capture_output=True,
        text=True,
    )
    gen_svg = PCB_DIR / "ai_holopet.svg"
    target_svg = PCB_DIR / "ai_holopet_sch.svg"
    if gen_svg.exists():
        os.replace(gen_svg, target_svg)

    subprocess.run(
        [KICAD_CLI, "sch", "erc", "--format", "json", "--severity-all", "-o", str(ERC_PATH), str(SCH_PATH)],
        capture_output=True,
        text=True,
    )
    erc_json = json.loads(ERC_PATH.read_text(encoding="utf-8"))
    erc_viol = sum(len(s.get("violations", [])) for s in erc_json.get("sheets", []))

    subprocess.run(
        [
            KICAD_CLI, "sch", "export", "bom",
            "--fields", "Reference,Value,Footprint,LCSC,${QUANTITY}",
            "--group-by", "Value,Footprint,LCSC",
            "-o", str(BOM_PATH),
            str(SCH_PATH),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    reporter.write(
        8,
        f"Giai đoạn 0/5: Schematic + ERC xong ({erc_viol} lỗi) & xuất BOM LCSC",
        f"KiCad ERC Violations={erc_viol} | Exported {BOM_PATH.name} & ai_holopet_sch.svg",
        erc={"violation_count": erc_viol},
    )
    return {"violation_count": erc_viol}


def add_pro_gnd_vias(board: pcbnew.BOARD) -> int:
    """Add post-routing F.Cu GND shield pour and dense perimeter Faraday + 5mm grid GND stitching vias."""
    gnd_net = board.FindNet("GND")
    if gnd_net is None:
        return 0
    gnd_code = gnd_net.GetNetCode()

    # Add post-routing F.Cu GND shield pour (ZONE_CONNECTION_FULL eliminates starved_thermal on SMD pads)
    has_fcu = any(z.GetLayer() == pcbnew.F_Cu and z.GetNetname() == "GND" for z in board.Zones())
    if not has_fcu:
        plane_pts = build_pro_pcb.chamfered_zone_poly(
            build_pro_pcb.PENT_CX,
            build_pro_pcb.PENT_CY,
            build_pro_pcb.PENT_R,
            build_pro_pcb.BEVEL_APOTHEM,
            keepout_y=28.2,
            edge_inset=0.70,
        )
        zf = pcbnew.ZONE(board)
        zf.SetLayer(pcbnew.F_Cu)
        zf.SetNet(gnd_net)
        zf.SetLocalClearance(pcbnew.FromMM(0.24))
        zf.SetMinThickness(pcbnew.FromMM(0.20))
        zf.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        zf.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        poly = zf.Outline()
        poly.NewOutline()
        for px, py in plane_pts:
            poly.Append(pcbnew.FromMM(round(px, 3)), pcbnew.FromMM(round(py, 3)))
        board.Add(zf)

    vias: list[tuple[float, float]] = []
    segs: list[tuple[float, float, float, float, float]] = []
    pads: list[tuple[float, float, float]] = []

    for tr in board.GetTracks():
        if tr.Type() == pcbnew.PCB_VIA_T:
            p = tr.GetPosition()
            vias.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)))
        else:
            s, e = tr.GetStart(), tr.GetEnd()
            segs.append((
                pcbnew.ToMM(s.x), pcbnew.ToMM(s.y),
                pcbnew.ToMM(e.x), pcbnew.ToMM(e.y),
                pcbnew.ToMM(tr.GetWidth()) * 0.5,
            ))

    for fp in board.GetFootprints():
        # Protect U1 RF module & thermal pad 41 (which already has 3x3 built-in PTH vias)
        if fp.GetReference() == "U1":
            pads.append((pcbnew.ToMM(fp.GetPosition().x), pcbnew.ToMM(fp.GetPosition().y), 12.0))
        for pad in fp.Pads():
            px, py = pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)
            sz = max(pcbnew.ToMM(pad.GetSize().x), pcbnew.ToMM(pad.GetSize().y)) * 0.5
            pads.append((px, py, sz + 0.95))

    def seg_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        if l2 < 1e-6:
            return math.hypot(px - x1, py - y1)
        t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
        return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

    candidates: list[tuple[float, float]] = []
    # Perimeter Faraday GND via fence along all 10 chamfered edges (~6mm pitch, 2.35mm inward margin)
    fence_verts = build_pro_pcb.truncated_pentagon_vertices(
        build_pro_pcb.PENT_CX, build_pro_pcb.PENT_CY, build_pro_pcb.PENT_R, build_pro_pcb.BEVEL_APOTHEM, inset=2.35
    )
    nf = len(fence_verts)
    for i in range(nf):
        x1, y1 = fence_verts[i]
        x2, y2 = fence_verts[(i + 1) % nf]
        edge_len = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(round(edge_len / 6.0)))
        for s_i in range(steps):
            t = s_i / steps
            candidates.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
    for x in range(18, 84, 5):
        for y in range(30, 82, 5):
            candidates.append((float(x), float(y)))

    added = 0
    for vx, vy in candidates:
        if vy < 29.0:
            continue
        if build_pro_pcb.point_in_pentagon_margin(vx, vy, build_pro_pcb.PENT_CX, build_pro_pcb.PENT_CY, build_pro_pcb.PENT_R) < 2.2:
            continue
        if any(math.hypot(vx - ox, vy - oy) < 1.35 for ox, oy in vias):
            continue
        if any(math.hypot(vx - px, vy - py) < pr for px, py, pr in pads):
            continue
        if any(seg_dist(vx, vy, x1, y1, x2, y2) < hw + 0.85 for x1, y1, x2, y2, hw in segs):
            continue
        via = pcbnew.PCB_VIA(board)
        via.SetViaType(pcbnew.VIATYPE_THROUGH)
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        via.SetWidth(pcbnew.FromMM(0.60))
        via.SetDrill(pcbnew.FromMM(0.30))
        via.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(round(vx, 3)), pcbnew.FromMM(round(vy, 3))))
        board.Add(via)
        via.SetNetCode(gnd_code)
        vias.append((vx, vy))
        added += 1

    return added


def _seg_dist_pt(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-9:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _segs_min_dist(ax1: float, ay1: float, ax2: float, ay2: float, bx1: float, by1: float, bx2: float, by2: float) -> float:
    # Approximate segment-segment distance cleanly by checking endpoints + dense samples & intersections
    def ccw(p1x: float, p1y: float, p2x: float, p2y: float, p3x: float, p3y: float) -> float:
        return (p3y - p1y) * (p2x - p1x) - (p2y - p1y) * (p3x - p1x)
    if (ccw(ax1, ay1, bx1, by1, bx2, by2) * ccw(ax2, ay2, bx1, by1, bx2, by2) < 0 and
            ccw(ax1, ay1, ax2, ay2, bx1, by1) * ccw(ax1, ay1, ax2, ay2, bx2, by2) < 0):
        return 0.0
    d = min(
        _seg_dist_pt(ax1, ay1, bx1, by1, bx2, by2),
        _seg_dist_pt(ax2, ay2, bx1, by1, bx2, by2),
        _seg_dist_pt(bx1, by1, ax1, ay1, ax2, ay2),
        _seg_dist_pt(bx2, by2, ax1, ay1, ax2, ay2),
    )
    for k in range(1, 5):
        t = k / 5.0
        d = min(
            d,
            _seg_dist_pt(ax1 + t * (ax2 - ax1), ay1 + t * (ay2 - ay1), bx1, by1, bx2, by2),
            _seg_dist_pt(bx1 + t * (bx2 - bx1), by1 + t * (by2 - by1), ax1, ay1, ax2, ay2),
        )
    return d


def auto_tune_usb_skew(board: pcbnew.BOARD, min_y: float = 28.5) -> None:
    """Automatically insert verified obstacle-free 45-degree serpentine bumps if USB_D+/USB_D- skew > 4.0mm."""
    def usb_lengths() -> tuple[float, float]:
        dp, dn = 0.0, 0.0
        for t in board.GetTracks():
            if t.Type() == pcbnew.PCB_TRACE_T:
                nn = t.GetNetname()
                if nn == "USB_D+":
                    dp += pcbnew.ToMM(t.GetLength())
                elif nn == "USB_D-":
                    dn += pcbnew.ToMM(t.GetLength())
        return dp, dn

    len_dp, len_dn = usb_lengths()
    if abs(len_dp - len_dn) <= 4.0:
        print(f"[Stage 2.5] USB diff skew OK: USB_D+={len_dp:.2f}mm, USB_D-={len_dn:.2f}mm, skew={len_dp - len_dn:+.2f}mm", flush=True)
        return

    shorter_net = "USB_D+" if len_dp < len_dn else "USB_D-"
    needed = abs(len_dp - len_dn) - 1.5

    pads: list[tuple[float, float, float, object]] = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            pos = p.GetPosition()
            sz = max(pcbnew.ToMM(p.GetSize().x), pcbnew.ToMM(p.GetSize().y)) * 0.5
            pads.append((pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y), sz, p.GetLayerSet()))

    vias: list[tuple[float, float]] = []
    other_segs: list[tuple[int, str, float, float, float, float, float]] = []
    cand_tracks: list = []
    for tr in board.GetTracks():
        if tr.Type() == pcbnew.PCB_VIA_T:
            p = tr.GetPosition()
            vias.append((pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)))
        elif tr.Type() == pcbnew.PCB_TRACE_T:
            s, e = tr.GetStart(), tr.GetEnd()
            x1, y1, x2, y2 = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
            other_segs.append((tr.GetLayer(), tr.GetNetname(), x1, y1, x2, y2, pcbnew.ToMM(tr.GetWidth()) * 0.5))
            if tr.GetNetname() == shorter_net and math.hypot(x2 - x1, y2 - y1) >= 2.5:
                cand_tracks.append(tr)

    cand_tracks.sort(key=lambda tr: -pcbnew.ToMM(tr.GetLength()))

    def path_clear(layer: int, net_name: str, hw: float, pts: list[tuple[float, float]], orig_seg: tuple[float, float, float, float]) -> bool:
        for px, py in pts:
            if py < min_y:
                return False
            if build_pro_pcb.point_in_pentagon_margin(px, py, build_pro_pcb.PENT_CX, build_pro_pcb.PENT_CY, build_pro_pcb.PENT_R) < 1.0:
                return False
        for a, b in zip(pts[1:-2], pts[2:-1]):
            ax1, ay1 = a
            ax2, ay2 = b
            for px, py, pr, pls in pads:
                if not pls.Contains(layer):
                    continue
                if _seg_dist_pt(px, py, ax1, ay1, ax2, ay2) < pr + hw + 0.30:
                    return False
            for vx, vy in vias:
                if math.hypot(vx - pts[0][0], vy - pts[0][1]) < 0.05 or math.hypot(vx - pts[-1][0], vy - pts[-1][1]) < 0.05:
                    continue
                if _seg_dist_pt(vx, vy, ax1, ay1, ax2, ay2) < 0.30 + hw + 0.35:
                    return False
            for ol, onet, bx1, by1, bx2, by2, ohw in other_segs:
                if ol != layer:
                    continue
                if (bx1, by1, bx2, by2) == orig_seg:
                    continue
                # Allow touching only exact shared start/end endpoint of the same net
                if onet == net_name and (
                    math.hypot(bx1 - pts[0][0], by1 - pts[0][1]) < 0.05 or
                    math.hypot(bx2 - pts[0][0], by2 - pts[0][1]) < 0.05 or
                    math.hypot(bx1 - pts[-1][0], by1 - pts[-1][1]) < 0.05 or
                    math.hypot(bx2 - pts[-1][0], by2 - pts[-1][1]) < 0.05
                ):
                    continue
                if _segs_min_dist(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2) < hw + ohw + 0.26:
                    return False
        return True

    for tr in cand_tracks:
        if abs(len_dp - len_dn) <= 4.0:
            break
        s, e = tr.GetStart(), tr.GetEnd()
        x1, y1, x2, y2 = pcbnew.ToMM(s.x), pcbnew.ToMM(s.y), pcbnew.ToMM(e.x), pcbnew.ToMM(e.y)
        seg_len = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / seg_len, (y2 - y1) / seg_len
        px, py = -uy, ux
        hw = pcbnew.ToMM(tr.GetWidth()) * 0.5
        layer = tr.GetLayer()
        chosen_pts = None

        chamfer = 0.40
        flat_w = 0.65
        bump_w = 2.0 * chamfer + flat_w
        step_span = bump_w + 0.55
        for bumps in (4, 3, 2, 1):
            for h in (3.5, 3.0, 2.5, 2.0, 1.6, 1.2, 0.9):
                if h <= chamfer + 0.2 or seg_len < bumps * step_span + 0.8:
                    continue
                extra = bumps * (2.0 * (h - chamfer) + 2.0 * chamfer * (math.sqrt(2.0) - 1.0))
                if extra > needed + 3.0:
                    continue
                for sign in (1.0, -1.0):
                    pts = [(x1, y1)]
                    margin0 = (seg_len - bumps * step_span) * 0.5
                    for bi in range(bumps):
                        base = margin0 + bi * step_span
                        p0 = (x1 + base * ux, y1 + base * uy)
                        p1 = (x1 + (base + chamfer) * ux + sign * chamfer * px, y1 + (base + chamfer) * uy + sign * chamfer * py)
                        p2 = (x1 + (base + chamfer) * ux + sign * h * px, y1 + (base + chamfer) * uy + sign * h * py)
                        p3 = (x1 + (base + chamfer + flat_w) * ux + sign * h * px, y1 + (base + chamfer + flat_w) * uy + sign * h * py)
                        p4 = (x1 + (base + chamfer + flat_w) * ux + sign * chamfer * px, y1 + (base + chamfer + flat_w) * uy + sign * chamfer * py)
                        p5 = (x1 + (base + bump_w) * ux, y1 + (base + bump_w) * uy)
                        pts.extend([p0, p1, p2, p3, p4, p5])
                    pts.append((x2, y2))
                    if path_clear(layer, shorter_net, hw, pts, (x1, y1, x2, y2)):
                        chosen_pts = pts
                        break
                if chosen_pts is not None:
                    break
            if chosen_pts is not None:
                break

        if chosen_pts is not None:
            width = tr.GetWidth()
            net = tr.GetNet()
            board.Remove(tr)
            other_segs = [s for s in other_segs if not (s[0] == layer and s[2:6] == (x1, y1, x2, y2))]
            for a, b in zip(chosen_pts[:-1], chosen_pts[1:]):
                nt = pcbnew.PCB_TRACK(board)
                nt.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(round(a[0], 4)), pcbnew.FromMM(round(a[1], 4))))
                nt.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(round(b[0], 4)), pcbnew.FromMM(round(b[1], 4))))
                nt.SetWidth(width)
                nt.SetLayer(layer)
                nt.SetNet(net)
                board.Add(nt)
                other_segs.append((layer, shorter_net, a[0], a[1], b[0], b[1], hw))
            len_dp, len_dn = usb_lengths()
            needed = max(0.0, abs(len_dp - len_dn) - 1.5)

    print(f"[Stage 2.5] Auto-tuned USB lengths: USB_D+={len_dp:.2f}mm, USB_D-={len_dn:.2f}mm, skew={len_dp - len_dn:+.2f}mm", flush=True)


def export_bare_pcb() -> None:
    """Export bare 2-layer PCB STEP and top-down render using a scratch copy without 3D models."""
    SCRATCH_BARE_PCB.parent.mkdir(parents=True, exist_ok=True)
    board = pcbnew.LoadBoard(str(PCB_PATH))
    for fp in board.GetFootprints():
        fp.Models().clear()
    board.Save(str(SCRATCH_BARE_PCB))
    subprocess.run(
        [KICAD_CLI, "pcb", "export", "step", "-o", str(BARE_STEP_PATH), str(SCRATCH_BARE_PCB)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            KICAD_CLI, "pcb", "render",
            "--side", "top", "--rotate", "0,0,0",
            "--width", "1200", "--height", "800",
            "-o", str(BARE_PNG_PATH), str(SCRATCH_BARE_PCB),
        ],
        check=True,
        capture_output=True,
    )


def main() -> None:
    reporter = LiveReporter()
    n_holes = sum(1 for spec in build_schematic.PARTS_SPEC if spec[0].startswith("H"))
    n_parts = len(build_schematic.PARTS_SPEC) - n_holes
    try:
        # Stage 0: Schematic + ERC + BOM
        reporter.write(4, f"Giai đoạn 0/5: Đang tạo Schematic EMI ({n_parts} LK + {n_holes} lỗ) & kiểm tra ERC...", "Dựng ai_holopet.kicad_sch + BOM LCSC")
        erc_summary = export_schematic_artifacts(reporter)

        # Stage 1: Placement + Rules + DSN
        reporter.write(12, f"Giai đoạn 1/5: Đang xếp {n_parts + n_holes} footprints ({n_parts} LK + {n_holes} lỗ M3) & tạo DSN...", f"Bắt đầu dựng PCB 2-Layer Pentagon ({n_parts} LK + Faraday Fence + EMI Rules)")
        build_pro_pcb.main()
        export_layer_svgs()
        reporter.write(20, f"Giai đoạn 1/5: Đã đặt xong {n_parts + n_holes} footprints — chuẩn bị đi dây 2 lớp", "Đã xuất SVG bố cục ban đầu để xem trực tiếp")

        # Stage 2: FreeRouting + Optimizer + SES Import + USB Skew Tune
        if os.environ.get("REUSE_SES") != "1" or not SES_PATH.exists():
            reporter.write(30, "Giai đoạn 2/5: AI đang đi dây 2 lớp tự động (Optimizer ON)...", "Chạy FreeRouting 2.6.0...")
            run_freerouting(reporter)
        board = pcbnew.LoadBoard(str(PCB_PATH))
        ok_ses = pcbnew.ImportSpecctraSES(board, str(SES_PATH))
        auto_tune_usb_skew(board)
        board.Save(str(PCB_PATH))
        export_layer_svgs()
        reporter.write(
            55,
            "Giai đoạn 2/5: Đã đi dây xong F.Cu & B.Cu + cân pha USB",
            f"ImportSpecctraSES={ok_ses} | Tracks/Vias: {len(board.GetTracks())}",
        )

        # Stage 3: Perimeter Faraday GND Via Fence + 2-Layer Solid GND Plane & Shield + NetClass sync
        reporter.write(65, "Giai đoạn 3/5: Đang rải hàng rào Via GND & đổ đồng 2 lớp (F.Cu Shield + B.Cu GND)...", "Thêm 3x3 thermal via ESP32 + Faraday via fence + ZONE_FILLER")
        board = pcbnew.LoadBoard(str(PCB_PATH))
        added_vias = add_pro_gnd_vias(board)
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        board.Save(str(PCB_PATH))
        build_pro_pcb.sync_kicad_pro()
        export_layer_svgs()
        reporter.write(75, f"Giai đoạn 3/5: Đã đổ đồng 2 lớp + {added_vias} Via GND", "Đã cập nhật 2 lớp SVG & NetClasses")

        # Stage 4: Official KiCad 10 DRC WITH schematic_parity enabled!
        reporter.write(82, "Giai đoạn 4/5: Đang chạy KiCad 10 DRC (kèm Schematic Parity)...", "Chạy kicad-cli pcb drc --severity-all --schematic-parity")
        drc_res = subprocess.run(
            [
                KICAD_CLI, "pcb", "drc",
                "--format", "json", "--severity-all", "--schematic-parity",
                "--output", str(DRC_PATH), str(PCB_PATH),
            ],
            capture_output=True,
            text=True,
        )
        drc_json = json.loads(DRC_PATH.read_text(encoding="utf-8"))
        viol_count = len(drc_json.get("violations", []))
        unconn_count = len(drc_json.get("unconnected_items", []))
        parity_count = len(drc_json.get("schematic_parity", []))
        drc_summary = {
            "violation_count": viol_count,
            "unconnected_count": unconn_count,
            "schematic_parity_count": parity_count,
        }
        reporter.write(
            90,
            f"Giai đoạn 4/5: ERC={erc_summary['violation_count']} | DRC={viol_count}, Unconn={unconn_count}, Parity={parity_count}",
            f"KiCad DRC rc={drc_res.returncode} | Violations={viol_count}, Unconnected={unconn_count}, Parity={parity_count}",
            drc=drc_summary,
        )

        # Stage 5: Gerber, Drill, POS, STEP, 3D Raytrace PNGs
        reporter.write(92, "Giai đoạn 5/5: Đang xuất Gerber JLCPCB (2 lớp), 3D STEP & Render 3D...", "Xuất file sản xuất & ảnh 3D KiCad 10")
        if GERBER_DIR.exists():
            shutil.rmtree(GERBER_DIR)
        GERBER_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run([KICAD_CLI, "pcb", "export", "gerbers", "-o", str(GERBER_DIR), str(PCB_PATH)], check=True, capture_output=True)
        subprocess.run([KICAD_CLI, "pcb", "export", "drill", "-o", str(GERBER_DIR), str(PCB_PATH)], check=True, capture_output=True)
        gerber_zip = FAB_DIR / "gerbers.zip"
        with zipfile.ZipFile(gerber_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for gf in sorted(GERBER_DIR.iterdir()):
                if gf.is_file():
                    zf.write(gf, gf.name)
        subprocess.run([KICAD_CLI, "pcb", "export", "pos", "--format", "csv", "--units", "mm", "-o", str(POS_CSV), str(PCB_PATH)], check=True, capture_output=True)
        subprocess.run([KICAD_CLI, "pcb", "export", "step", "--subst-models", "-o", str(STEP_PATH), str(PCB_PATH)], check=True, capture_output=True)
        export_bare_pcb()

        for side, rot, out_name in [
            ("top", "-35,0,35", "ai_holopet_3d_iso.png"),
            ("top", "0,0,0", "ai_holopet_3d_top.png"),
            ("bottom", "0,0,0", "ai_holopet_3d_bottom.png"),
        ]:
            subprocess.run(
                [
                    KICAD_CLI, "pcb", "render",
                    "--side", side, "--rotate", rot,
                    "--width", "1200", "--height", "800",
                    "-o", str(PCB_DIR / out_name), str(PCB_PATH),
                ],
                check=True,
                capture_output=True,
            )

        counts = (
            f"ERC: {erc_summary['violation_count']} | DRC: {viol_count} | "
            f"Chưa nối: {unconn_count} | Parity: {parity_count}"
        )
        clean = erc_summary["violation_count"] == 0 and viol_count == 0 and unconn_count == 0 and parity_count == 0
        if clean:
            reporter.write(
                100,
                f"Hoàn tất Schematic + PCB 2-Layer Pentagon! {counts}",
                f"Đã xuất Schematic ({n_parts} LK + {n_holes} lỗ M3), BOM, Gerber ({GERBER_DIR}), STEP ({STEP_PATH.name}), SVGs & 3D PNGs!",
                state="done",
                drc=drc_summary,
                erc=erc_summary,
            )
        else:
            # Files are still exported so the result can be inspected, but a board with open ERC/DRC
            # items must not be reported as finished: say so and return a failing exit code.
            reporter.write(
                100,
                f"CHƯA ĐẠT — còn lỗi kiểm tra: {counts}",
                f"Đã xuất file để xem, nhưng KHÔNG nên đặt mạch: {counts} (xem {ERC_PATH.name} / {DRC_PATH.name})",
                state="error",
                drc=drc_summary,
                erc=erc_summary,
            )
            raise SystemExit(2)
    except Exception as exc:
        reporter.write(100, f"Lỗi Pipeline: {exc}", f"ERROR: {exc}", state="error")
        raise


if __name__ == "__main__":
    main()
