"""Build AI HoloCore 'Dual-Screen Aero-Core' 12-Face Industrial CAD + Full ECAD-MCAD Assembly.

Printed parts written to exports/: base, shell, halo ring, battery cover, mid-chassis, accents, prism cap.

Stack at the waist: base (z = 0..23) -> translucent halo belt (23..26.4) -> shell (26.4..90).
  * Halo belt: translucent band 3.4 mm high in the outer 1.7 mm of the wall. Its inner face is open to the cavity
    above the base lip, and four tabs reach in over the SK6812 LEDs so their light has a path to the outside.
  * Battery cover: plate over the LiPo tray, trapped under the board by three collars around the M3 bosses. It
    holds the cell down and keeps it away from the through-hole pin tails. The leads leave through a notch.
  * No extra openings on the visible faces: base and shell stay closed apart from the ports, speaker and mic
    holes they already had. Rear vent slots (HOLOPET_REAR_VENTS=1) are optional and off by default.
  * Mic mute: a slide switch (SS12D00 family) sits in a pocket inside the base; its lever points down into a
    recess UNDER the base, so nothing shows from the sides and the device still stands flat.
    HOLOPET_MIC_SWITCH=0 builds a base without it. The on-board SW3 is an internal service switch.
  * M3 stack: board underside at z = 20.6 so that real 10 mm male-female standoffs end at the mid-chassis feet.
  * Shell screws: three hidden M2.5 x 12 from below, through base and belt, 6 mm into the shell pillars.

  * Fitting the shell: the shell carries speaker, OLED, mic, hall sensor and power button and is lowered straight
    down over everything else. The USB-C / MicroSD wing boards therefore sit in cradles on the mid-chassis (not
    in the shell), the speaker cup is trimmed where the IPS frame passes it, and the IPS frame is notched where
    the power switch and the speaker pass it.

  * USB-C port: the wall is 3 mm thick and the receptacle sits behind it, so the port has a recess the size of
    a plug's overmould (13.9 x 8.1 mm at the surface, 2 mm deep). The wing board reaches 0.5 mm into a pocket
    in the wall; the receptacle mouth is then 1.0 mm behind the recess floor.
  * Mic: pin-hole centred under the OLED visor; the round INMP441 board sits behind the OLED board plane on a
    sound tube (6.4 mm from the outer surface to the board, 0.5 mm foam ring at the board).

The checks at the end cover the assembled position, plus the lowering of the battery cover, the halo belt and
the shell (with everything mounted in it) over the rest of the assembly.
"""

from __future__ import annotations

import math
import os
import re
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
_HARDWARE = _HERE.parent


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


EXPORT_DIR = str(_HERE / "exports")
PCB_STEP = str(_HARDWARE / "pcb" / "ai_holopet.step")
PCB_FILE = str(_HARDWARE / "pcb" / "ai_holopet.kicad_pcb")
USBC_WING_STEP = str(_HARDWARE / "pcb_usbc_wing" / "tommm_usbc_wing.step")
SD_WING_STEP = str(_HARDWARE / "pcb_sd_wing" / "tommm_sd_wing.step")
TMP_STL_DIR = str(_scratch_root() / "cad_stl")

# Matches Flat-Bottom Upright Regular Pentagon PCB (build_pro_pcb.py):
# PENT_CX=50.0, PENT_CY=50.0 -> KiCad PCB (kx, ky) maps to CAD (kx - 50.0, 50.0 - ky, PCB_MOUNT_Z).
PENT_CX = 50.0
PENT_CY = 50.0
R_IN_OUTER = 45.0
WALL = 3.0
R_IN_CAVITY = R_IN_OUTER - WALL  # 42.0 mm -> concentric offset (+WALL in Z) yields 3.0mm closed floor
SPLIT_Z = 23.0                   # top of the base

# M3 stack. The mid-chassis feet sit at CHASSIS_Z on male-female brass standoffs whose 10 mm body stands ON the
# board, so the board's underside (= top of the printed bosses) is CHASSIS_Z - 10.0 - 1.6 = 20.6 mm.
PCB_T = 1.6
M3_STANDOFF_LEN = 10.0
CHASSIS_Z = 32.2
PCB_MOUNT_Z = CHASSIS_Z - M3_STANDOFF_LEN - PCB_T
M3_STUD_LEN = 6.0   # male stud of the standoff: through the 1.6 mm board, 4.4 mm into the printed boss
M3_PILOT_D = 2.7    # the stud cuts its own thread in this pilot hole (tapped M3 would need 2.5 mm)

# Translucent halo belt between base and shell (replaces the old 0.7 mm cosmetic ring that had opaque wall
# behind it). LIP_DR is the radial step of the base lip that centres the belt.
HALO_BELT_H = 3.4
SHELL_Z0 = SPLIT_Z + HALO_BELT_H   # 26.4: flat bottom rim of the shell
LIP_DR = 1.80
LIP_TOP_Z = SPLIT_Z + 1.2          # 24.2: above this the belt's inner face is open to the cavity
HALO_TAB_Z0 = LIP_TOP_Z + 0.2      # 24.4: underside of the light tabs
HALO_TAB_REACH = 2.0               # how far a tab reaches past the LED centre (= tab thickness -> 45 deg end)

# Battery cover plate: rests on the tray ribs 1 mm above the cell (room for a foam strip / cell swelling).
BATT_COVER_Z0 = 14.5
BATT_COVER_T = 1.6

# Three hidden bottom-up M2.5 screws clamp base + halo belt + shell. With the 3.4 mm belt in the stack they are
# M2.5 x 12 (an M2.5 x 10 would only reach 4.1 mm into the shell pillars).
M25_SEAT_Z = 20.5      # ceiling of the counterbore in the base = underside of the screw head
M25_SCREW_LEN = 12.0

# Exact M3 mounting holes H1..H3 from build_pro_pcb.py mapped to CAD XY: (kx - PENT_CX, PENT_CY - ky)
STANDOFF_XY = [
    (19.0 - PENT_CX, PENT_CY - 42.5),  # H1: (-31.0, +7.5)
    (60.5 - PENT_CX, PENT_CY - 76.8),  # H2: (+10.5, -26.8)
    (81.0 - PENT_CX, PENT_CY - 42.5),  # H3: (+31.0, +7.5)
]
# Lower facet nearest to each standoff: the battery-cover collar is left open on that side near the plate.
STANDOFF_WALL_DEG = [198.0, 270.0, 342.0]

# SK6812MINI halo LEDs on the board top (CAD XY) -> lower facet the light tab runs to, and the tab's window
# along that facet (mm from the facet centre line, CCW positive). The windows keep clear of the corner dowel
# pins, the H1/H3 standoffs and the J7 / J11 connector bodies.
HALO_LEDS = [
    ("LED1", (-29.5, 15.2), 126.0, (8.8, 16.8)),
    ("LED2", (-19.5, -26.4), 198.0, (17.1, 23.4)),     # 0.6 mm from the J7 housing, 0.6 mm from the corner pin
    ("LED3", (22.2, -24.2), 342.0, (-21.0, -13.75)),   # 0.6 mm from the J11 header end, 1.1 mm from J9
    ("LED4", (28.5, 14.0), 54.0, (-16.8, -8.8)),
]
# The board STEP carries no 3D model for the LEDs, so they are modelled here for the clearance checks.
# Worst-case body: most SK6812MINI datasheets give 3.5 x 3.7 x 1.1 mm, one gives 1.9 mm height.
LED_BODY = (3.7, 3.7, 1.9)

# The visible faces get NO extra openings: the rear shows only the two wing ports.
#   HOLOPET_REAR_VENTS=1  optional: 7 intake slots low on the rear of the base + 5 exhaust slots above each
#                         wing port. Costs splash resistance and changes the look, so it is off by default.
#   HOLOPET_MIC_SWITCH=0  leaves out the mic-mute slide switch under the base (on by default).
_ON = ("1", "true", "TRUE", "yes")
_OFF = ("0", "false", "FALSE", "no")
MIC_SWITCH = os.environ.get("HOLOPET_MIC_SWITCH", "1") not in _OFF
REAR_VENTS = os.environ.get("HOLOPET_REAR_VENTS", "") in _ON

# Mic-mute slide switch (SS12D00 family: body about 8.6 x 4.4 x 3.7 mm, lever 2.0 x 1.6 x 4 mm, 3 pins at
# 2.5 mm). It sits on a pedestal behind the battery tray with the lever pointing DOWN through the floor.
MIC_SW_XY = (-4.0, -22.2)
MIC_SW_BODY = (8.6, 4.4, 3.7)
MIC_SW_LEVER = (2.0, 1.6, 4.0)
MIC_SW_SEAT_Z = 4.6      # lever-side face of the body -> lever tip at z = 0.6, i.e. 0.6 mm above the table
MIC_SW_RECESS_D = 1.3    # depth of the finger recess under the base

# 2.0" IPS module (board 47.8 x 34.6) and the frame of the mid-chassis that carries it
IPS_PCB = (47.8, 34.6)
IPS_DECK = (49.8, 36.6)
IPS_DECK_Z0 = 77.2
IPS_TOP_Z = 82.4
# Latching 8 x 8 mm power switch behind the +18 deg keycap: its body starts this far inside the inner wall and is
# 8 mm deep. (At 2.6 mm its inner corner grazed the edge of the IPS board while the shell was lowered.)
PWR_SW_BODY_D0 = 1.8
PWR_SW_BODY_LEN = 8.0
# Gap left around a part that another part passes while the shell is lowered
PASS_GAP = 0.6
# Wing boards: distance of the board's outer end from the inner wall. Negative = the end reaches into a pocket
# in the wall. The USB-C board cannot go further out than this: its end has to pass the corner socket at the
# shell's bottom rim while the shell is lowered.
USBC_WING_DEPTH = -0.50
SD_WING_DEPTH = 0.85
USBC_WING_Y0 = -7.16         # underside of the USB-C wing board in the 306 deg facet's own coordinates
USBC_AXIS_Z = 3.35           # plug axis above that underside (measured on the wing board's STEP model)
USBC_PORT_Y = USBC_WING_Y0 + USBC_AXIS_Z
USBC_RECESS = (13.9, 8.1, 3.4)   # mouth of the plug recess on the outer surface: width, height, corner radius
USBC_RECESS_D = 2.0          # depth of the recess; its floor is where the plug's overmould stops
USBC_RECESS_TAPER = 10.0     # the recess narrows to 13.2 x 7.4 mm at its floor (largest overmould: 12.35 x 6.5)
USBC_HOLE = (9.6, 3.4, 1.0)  # opening for the plug's metal shell (8.34 x 2.56) in the recess floor
# Mic: pin-hole centred under the OLED visor. A 14 mm round INMP441 board does not fit beside the 27 mm OLED
# board on this facet, so it sits behind the OLED board plane on a short sound tube.
MIC_XY = (0.0, -17.0)
MIC_DEPTH = 3.4              # front of the INMP441 board behind the inner wall
MIC_GASKET = 0.5             # foam ring between the end of the sound tube and the board
# The wing-board cradles of the mid-chassis start this far in from the board's outer end, so that the bottom
# rim of the shell (its narrowest opening) passes them.
WING_CRADLE_Y0 = 4.0

LOWER_FACET_ANGLES_DEG = [270.0, 342.0, 54.0, 126.0, 198.0]  # 270 deg = -Y rear USB-C + MicroSD facet
CORNER_ANGLES_DEG = [234.0, 306.0, 18.0, 90.0, 162.0]        # 5 pentagonal horizontal corners
SNAP_FACET_ANGLES_DEG = [342.0, 54.0, 198.0]                 # 3 snap-fit latches (clear of -Y ports & corners)


def check_board_positions() -> None:
    """Stop if the LED / standoff coordinates used here no longer match the KiCad board."""
    if not os.path.isfile(PCB_FILE):
        print(f"[BoardCheck] {PCB_FILE} not found -> LED / standoff positions NOT cross-checked")
        return
    text = Path(PCB_FILE).read_text(encoding="utf-8", errors="replace")
    found: dict[str, tuple[float, float]] = {}
    for chunk in text.split('(footprint "')[1:]:
        m_ref = re.search(r'\(property "Reference" "([^"]+)"', chunk)
        m_at = re.search(r"\(at (-?[0-9.]+) (-?[0-9.]+)", chunk)
        if m_ref and m_at:
            found[m_ref.group(1)] = (float(m_at.group(1)) - PENT_CX, PENT_CY - float(m_at.group(2)))
    expected = {name: xy for name, xy, _deg, _win in HALO_LEDS}
    expected.update({f"H{i + 1}": xy for i, xy in enumerate(STANDOFF_XY)})
    for ref, (ex, ey) in expected.items():
        if ref not in found:
            raise RuntimeError(f"{ref} is not on the board any more - update HALO_LEDS / STANDOFF_XY")
        fx, fy = found[ref]
        if abs(fx - ex) > 0.05 or abs(fy - ey) > 0.05:
            raise RuntimeError(
                f"{ref} moved on the board: enclosure expects ({ex:.2f}, {ey:.2f}), board has ({fx:.2f}, {fy:.2f})"
            )
    print(f"[BoardCheck] {len(expected)} LED / standoff positions match {os.path.basename(PCB_FILE)}")


def halo_light_tab(
    led_xy: tuple[float, float],
    facet_deg: float,
    t_window: tuple[float, float],
    a_end: float,
    z0: float,
    z1: float,
) -> cq.Workplane:
    """Light tab of the halo belt: from the wall of lower facet `facet_deg` inward to above one LED.

    Drawn in the vertical plane through the facet normal (x = distance from the axis along that normal, y = z)
    and extruded sideways over `t_window`. The inner end is cut at 45 degrees so that light entering the flat
    underside above the LED is turned towards the belt.
    """
    rad = math.radians(facet_deg)
    nx, ny = math.cos(rad), math.sin(rad)
    tx, ty = -ny, nx
    a_led = led_xy[0] * nx + led_xy[1] * ny
    t_mid = 0.5 * (t_window[0] + t_window[1])
    plane = cq.Plane(origin=(t_mid * tx, t_mid * ty, 0.0), xDir=(nx, ny, 0.0), normal=(ny, -nx, 0.0))
    a0 = a_led - HALO_TAB_REACH
    pts = [(a0, z0), (a_end, z0), (a_end, z1), (a0 + (z1 - z0), z1)]
    return cq.Workplane(plane).polyline(pts).close().extrude(0.5 * (t_window[1] - t_window[0]), both=True)


def build_dodecahedron_solid(r_in: float) -> cq.Workplane:
    """Construct exact Regular Dodecahedron resting flat on z=0 with center (0, 0, r_in) and -Y lower flat facet."""
    solid = cq.Workplane("XY").transformed(offset=(0.0, 0.0, r_in)).box(240.0, 240.0, 2.0 * r_in)

    s = 2.0 / math.sqrt(5.0)
    c = 1.0 / math.sqrt(5.0)

    normals: list[tuple[float, float, float]] = []
    for deg in LOWER_FACET_ANGLES_DEG:
        rad = math.radians(deg)
        normals.append((s * math.cos(rad), s * math.sin(rad), -c))
        rad_up = math.radians(deg + 36.0)
        normals.append((s * math.cos(rad_up), s * math.sin(rad_up), c))

    for nx, ny, nz in normals:
        plane = cq.Plane(
            origin=(r_in * nx, r_in * ny, r_in + r_in * nz),
            normal=(nx, ny, nz),
        )
        halfspace = cq.Workplane(plane).rect(260.0, 260.0).extrude(130.0)
        solid = solid.cut(halfspace)
    return solid


def radial_plane(angle_deg: float, radius_mm: float, z_mm: float = 0.0) -> cq.Plane:
    """Plane at cylindrical (radius_mm, angle_deg, z_mm) with local X=tangent CCW, Y=+Z, normal=outward radial."""
    rad = math.radians(angle_deg)
    nx, ny = math.cos(rad), math.sin(rad)
    return cq.Plane(
        origin=(radius_mm * nx, radius_mm * ny, z_mm),
        xDir=(-ny, nx, 0.0),
        normal=(nx, ny, 0.0),
    )


def facet_plane(deg: float, is_upper: bool, r_in: float = R_IN_OUTER) -> cq.Plane:
    """Plane flush on an angled pentagonal dodecahedron face with local X horizontal CCW and local Y upward."""
    s = 2.0 / math.sqrt(5.0)
    c = 1.0 / math.sqrt(5.0)
    rad = math.radians(deg)
    nx, ny = s * math.cos(rad), s * math.sin(rad)
    nz = c if is_upper else -c
    return cq.Plane(
        origin=(r_in * nx, r_in * ny, R_IN_OUTER + r_in * nz),
        xDir=(-math.sin(rad), math.cos(rad), 0.0),
        normal=(nx, ny, nz),
    )


def wing_mount_plane(deg: float, y_local_z0: float, depth_offset: float) -> cq.Plane:
    """Perpendicular daughterboard mount plane inside upper rear wing facet (X=width, Y=inward, Z=board normal)."""
    fp = facet_plane(deg, True, R_IN_CAVITY)
    return cq.Plane(
        origin=fp.toWorldCoords((0.0, y_local_z0, -depth_offset)),
        xDir=fp.xDir,
        normal=fp.yDir,
    )


def pentagon_pts(apothem: float) -> list[tuple[float, float]]:
    """5 vertices of the top dodecahedron facet (normals at 18, 90, 162, 234, 306 deg)."""
    r_circ = apothem / math.cos(math.radians(36.0))
    return [
        (r_circ * math.cos(math.radians(a)), r_circ * math.sin(math.radians(a)))
        for a in (54.0, 126.0, 198.0, 270.0, 342.0)
    ]


def pentagon_extrude(apothem: float, z0: float, height: float) -> cq.Workplane:
    """Extrude a regular pentagon matching the top dodecahedron facet along +Z."""
    pts = pentagon_pts(apothem)
    return cq.Workplane("XY").workplane(offset=z0).polyline(pts).close().extrude(height)


def lower_facet_apothem(r_in: float, z0: float, z: float) -> float:
    """Horizontal apothem at height z of the five lower facets of build_dodecahedron_solid(r_in).translate(z0)."""
    s = 2.0 / math.sqrt(5.0)
    c = 1.0 / math.sqrt(5.0)
    return (r_in + c * (z - r_in - z0)) / s


def lower_pentagon_extrude(apothem: float, z0: float, height: float) -> cq.Workplane:
    """Extrude along +Z a regular pentagon whose sides face the lower facets (corners at CORNER_ANGLES_DEG)."""
    r_circ = apothem / math.cos(math.radians(36.0))
    pts = [(r_circ * math.cos(math.radians(a)), r_circ * math.sin(math.radians(a))) for a in sorted(CORNER_ANGLES_DEG)]
    return cq.Workplane("XY").workplane(offset=z0).polyline(pts).close().extrude(height)


def rounded_rect_extrude(plane: cq.Plane, w: float, h: float, radius: float, depth: float) -> cq.Workplane:
    """Extrude a clean rounded rectangle along plane.normal (positive=outward, negative=inward)."""
    wp = cq.Workplane(plane)
    try:
        return wp.sketch().rect(w, h).vertices().fillet(radius).finalize().extrude(depth)
    except Exception:
        return wp.rect(w, h).extrude(depth)


def slot_cut(
    plane: cq.Plane,
    cx: float,
    cy: float,
    w: float,
    h: float,
    depth: float,
    angle_deg: float = 0.0,
) -> cq.Workplane:
    """Build a rectangular mechanical groove at (cx, cy) rotated by angle_deg around plane normal."""
    return (
        cq.Workplane(plane)
        .transformed(offset=(cx, cy, 0.0), rotate=(0.0, 0.0, angle_deg))
        .rect(w, h)
        .extrude(-depth)
    )


def line_groove_cut(
    plane: cq.Plane,
    p0: tuple[float, float],
    p1: tuple[float, float],
    width: float = 0.50,
    depth: float = 0.50,
) -> cq.Workplane:
    """Cut a crisp linear hairline groove connecting 2D facet points p0 -> p1."""
    x0, y0 = p0
    x1, y1 = p1
    mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    length = math.hypot(x1 - x0, y1 - y0)
    angle_deg = math.degrees(math.atan2(y1 - y0, x1 - x0))
    return slot_cut(plane, mx, my, length, width, depth, angle_deg)


def _bbox_overlap(a, b, eps: float = 0.01) -> bool:
    return (
        a.xmax > b.xmin + eps and b.xmax > a.xmin + eps
        and a.ymax > b.ymin + eps and b.ymax > a.ymin + eps
        and a.zmax > b.zmin + eps and b.zmax > a.zmin + eps
    )


def verify_ecad_mcad_fit(
    base: cq.Workplane,
    shell: cq.Workplane,
    lipo: cq.Workplane,
    pcb_wp: cq.Workplane,
    label: str,
) -> dict[str, float]:
    """Verify 0 solid collision against base/shell/LiPo and print ECAD-MCAD clearances."""
    base_s, shell_s, lipo_s = base.val(), shell.val(), lipo.val()
    bb_base, bb_shell, bb_lipo = base_s.BoundingBox(), shell_s.BoundingBox(), lipo_s.BoundingBox()

    vols = {"base": 0.0, "shell": 0.0, "lipo": 0.0}
    for sol in pcb_wp.solids().vals():
        sb = sol.BoundingBox()
        for key, target_s, target_bb in (
            ("base", base_s, bb_base),
            ("shell", shell_s, bb_shell),
            ("lipo", lipo_s, bb_lipo),
        ):
            if _bbox_overlap(sb, target_bb):
                inter = sol.intersect(target_s)
                vols[key] += sum(x.Volume() for x in inter.Solids())

    pb = pcb_wp.val().BoundingBox()
    lipo_gap = pb.zmin - bb_lipo.zmax
    print(
        f"[{label}] PCB BBox: X=[{pb.xmin:.2f},{pb.xmax:.2f}] Y=[{pb.ymin:.2f},{pb.ymax:.2f}] Z=[{pb.zmin:.2f},{pb.zmax:.2f}] | "
        f"LiPo->PCB clearance={lipo_gap:.2f}mm | H1..H3={STANDOFF_XY} | USB_C=306deg_wing, MicroSD=234deg_wing"
    )
    print(
        f"[{label}] 3D Collision Volumes (mm^3): base={vols['base']:.4f}, shell={vols['shell']:.4f}, lipo={vols['lipo']:.4f}"
    )
    assert vols["base"] < 0.01, f"{label}: PCB intersects base ({vols['base']:.4f} mm^3)"
    assert vols["shell"] < 0.01, f"{label}: PCB intersects shell ({vols['shell']:.4f} mm^3)"
    assert vols["lipo"] < 0.01, f"{label}: PCB intersects LiPo ({vols['lipo']:.4f} mm^3)"
    return vols


def bbox_intersect_vol(a: cq.Workplane, b: cq.Workplane) -> float:
    """Fast per-solid B-Rep intersection volume using AABB prefiltering."""
    b_sols = [(s, s.BoundingBox()) for s in b.solids().vals()]
    total = 0.0
    for sa in a.solids().vals():
        abb = sa.BoundingBox()
        for sb, sbb in b_sols:
            if _bbox_overlap(abb, sbb):
                inter = sa.intersect(sb)
                total += sum(x.Volume() for x in inter.Solids())
    return total


def _convex_hull_2d(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Convex hull (monotone chain), counter-clockwise, without the repeated end point."""
    pts = sorted(set((round(x, 4), round(y, 4)) for x, y in pts))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 1e-9:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 1e-9:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def vertical_shadow(part: cq.Workplane, margin: float, z0: float, z1: float, samples: int = 48) -> cq.Workplane:
    """Vertical prism z0..z1 over the plan-view outline (convex hull) of `part`, grown sideways by `margin`.

    A part that rides in the shell sweeps this column when the shell is lowered, so whatever stays on the
    chassis is cut back to it (and the other way round for the column under a chassis part).
    """
    pts: list[tuple[float, float]] = []
    for edge in part.edges().vals():
        for i in range(samples + 1):
            pos = edge.positionAt(i / samples)
            pts.append((pos.x, pos.y))
    hull = _convex_hull_2d(pts)
    return cq.Workplane("XY").workplane(offset=z0).polyline(hull).close().offset2D(margin).extrude(z1 - z0)


def lowering_overlap(
    riders: list[tuple[str, cq.Workplane]],
    fixed: list[tuple[str, cq.Workplane]],
    lifts: list[float],
    shift: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, str]:
    """Worst overlap (mm^3) of the `riders` with the `fixed` parts over all `lifts`, and where it happens.

    The riders are raised by each lift (and moved sideways by `shift`); every solid pair whose boxes touch is
    intersected. 0 over a fine list of lifts = the riders can be lowered straight down onto the fixed parts.
    """
    rs = [(n, sol, sol.BoundingBox()) for n, wp in riders for sol in wp.solids().vals()]
    fs = [(n, sol, sol.BoundingBox()) for n, wp in fixed for sol in wp.solids().vals()]
    worst, where = 0.0, "-"
    for lift in lifts:
        moved: dict[int, cq.Shape] = {}
        for ri, (rn, rsol, rbb) in enumerate(rs):
            for fn, fsol, fbb in fs:
                if (
                    rbb.xmax + shift[0] < fbb.xmin or fbb.xmax < rbb.xmin + shift[0]
                    or rbb.ymax + shift[1] < fbb.ymin or fbb.ymax < rbb.ymin + shift[1]
                    or rbb.zmax + lift < fbb.zmin or fbb.zmax < rbb.zmin + lift
                ):
                    continue
                if ri not in moved:
                    moved[ri] = rsol.translate(cq.Vector(shift[0], shift[1], lift))
                vol = sum(x.Volume() for x in moved[ri].intersect(fsol).Solids())
                if vol > worst:
                    worst, where = vol, f"{rn} on {fn} at lift {lift:g} mm"
    return worst, where


_STL_TRI_DT = np.dtype([("norm", "<3f4"), ("v0", "<3f4"), ("v1", "<3f4"), ("v2", "<3f4"), ("attr", "<u2")])
_PREVIEW_LIGHT = np.array([0.35, 0.45, 0.82]) / np.linalg.norm([0.35, 0.45, 0.82])
PartPaint = tuple[str, cq.Workplane, tuple[float, float, float, float]]


def _mesh_collection(items: list[PartPaint]) -> tuple[np.ndarray, np.ndarray]:
    """Tessellate parts through throw-away STL files -> (triangles, flat-shaded RGBA colours)."""
    os.makedirs(TMP_STL_DIR, exist_ok=True)
    all_t, all_c = [], []
    for name, wp, (r, g, b, a) in items:
        stl_p = os.path.join(TMP_STL_DIR, f"{name}.stl")
        cq.exporters.export(wp, stl_p)
        with open(stl_p, "rb") as f:
            f.seek(80)
            n = struct.unpack("<I", f.read(4))[0]
            arr = np.fromfile(f, dtype=_STL_TRI_DT, count=n)
        dot = np.clip(np.abs(arr["norm"] @ _PREVIEW_LIGHT) * 0.65 + 0.35, 0.30, 1.0)
        cols = np.column_stack([r * dot, g * dot, b * dot, np.full(len(dot), a)])
        all_t.append(np.stack([arr["v0"], arr["v1"], arr["v2"]], axis=1))
        all_c.append(np.clip(cols, 0.0, 1.0))
    return np.concatenate(all_t, axis=0), np.concatenate(all_c, axis=0)


def render_enclosure_views(
    rear_items: list[PartPaint], stack_items: list[PartPaint], bottom_items: list[PartPaint], out_png: str
) -> None:
    """Render the rear face, the exploded stack and the underside."""
    fig = plt.figure(figsize=(21, 8.0), facecolor="#0b1120")
    rear_title = "3. Mặt sau: cổng USB-C + MicroSD" + (
        " • khe gió" if REAR_VENTS else " • vỏ kín, không khoét thêm lỗ"
    )
    bottom_title = "5. Mặt đáy (nhìn từ dưới lên): " + (
        "công tắc tắt mic nằm chìm trong hốc" if MIC_SWITCH else "kín"
    )
    panels = [
        (rear_title, rear_items, 9, -90, (-5.0, 134.0)),
        ("4. Các tầng: đế + pin → nắp pin → bo mạch → đai halo → khung giữa → vỏ", stack_items, 15, -64, (-5.0, 205.0)),
        (bottom_title, bottom_items, -52, -90, (-5.0, 134.0)),
    ]
    for idx, (title, items, elev, azim, zlim) in enumerate(panels, 1):
        tris, cols = _mesh_collection(items)
        ax = fig.add_subplot(1, 3, idx, projection="3d", facecolor="#0b1120")
        ax.add_collection3d(Poly3DCollection(tris, facecolors=cols, linewidths=0.015, edgecolors="#0f172a"))
        ax.set_xlim(-55, 55)
        ax.set_ylim(-55, 55)
        ax.set_zlim(*zlim)
        ax.set_box_aspect((1.0, 1.0, (zlim[1] - zlim[0]) / 111.0))
        ax.view_init(elev=elev, azim=azim)
        ax.set_axis_off()
        ax.set_title(title, color="#e2e8f0", fontsize=11, pad=6)

    plt.tight_layout()
    plt.savefig(out_png, dpi=150, facecolor="#0b1120")
    plt.close(fig)
    print(f"Rendered Enclosure Views -> {out_png} ({os.path.getsize(out_png):,} bytes)")


def render_cad_preview(
    base: cq.Workplane,
    halo_ring: cq.Workplane,
    shell: cq.Workplane,
    accent_parts: list[tuple[str, cq.Workplane, tuple[float, float, float, float]]],
    visor_obsidian_glass: cq.Workplane,
    top_prism: cq.Workplane,
    lipo: cq.Workplane,
    pcb_shape: cq.Workplane,
    out_png: str,
    extra_ext: list[tuple[str, cq.Workplane, tuple[float, float, float, float]]] | None = None,
    extra_fit: list[tuple[str, cq.Workplane, tuple[float, float, float, float]]] | None = None,
) -> None:
    """Render 2-panel CAD preview PNG (exterior Aero-Core + internal PCB / LiPo / halo belt fit-check)."""
    ext_items: list[tuple[str, cq.Workplane, tuple[float, float, float, float]]] = [
        ("ext_base", base, (0.10, 0.13, 0.19, 1.0)),
        ("ext_halo", halo_ring, (0.22, 0.74, 0.97, 0.85)),
        ("ext_shell", shell, (0.93, 0.95, 0.97, 1.0)),
        *[(f"ext_{n}", wp, rgba) for n, wp, rgba in accent_parts],
        ("ext_visor", visor_obsidian_glass, (0.03, 0.05, 0.09, 0.95)),
        ("ext_prism", top_prism, (0.22, 0.82, 0.98, 0.35)),
    ]
    fit_items: list[tuple[str, cq.Workplane, tuple[float, float, float, float]]] = [
        ("fit_base", base, (0.10, 0.13, 0.19, 0.92)),
        ("fit_lipo", lipo, (0.78, 0.81, 0.86, 1.0)),
        ("fit_pcb", pcb_shape, (0.10, 0.42, 0.24, 1.0)),
        ("fit_shell", shell, (0.85, 0.90, 0.95, 0.14)),
        ("fit_visor", visor_obsidian_glass, (0.04, 0.08, 0.14, 0.35)),
        ("fit_prism", top_prism, (0.22, 0.82, 0.98, 0.28)),
    ]
    ext_items.extend(extra_ext or [])
    fit_items.extend(extra_fit or [])

    ext_t, ext_c = _mesh_collection(ext_items)
    fit_t, fit_c = _mesh_collection(fit_items)

    fig = plt.figure(figsize=(15, 7.2), facecolor="#0b1120")
    panels = [
        ("1. Vỏ Aero-Core (Lăng Trụ Ngũ Giác Pha Lê + Visor OLED + 19 Lỗ Loa)", ext_t, ext_c, 22, 122),
        ("2. Kiểm Tra Khớp Cơ Khí (bo mạch + mô-đun bên trong • giá bo cánh trên khung giữa)", fit_t, fit_c, 26, -38),
    ]
    for idx, (title, tris, cols, elev, azim) in enumerate(panels, 1):
        ax = fig.add_subplot(1, 2, idx, projection="3d", facecolor="#0b1120")
        ax.add_collection3d(Poly3DCollection(tris, facecolors=cols, linewidths=0.015, edgecolors="#0f172a"))
        ax.set_xlim(-55, 55)
        ax.set_ylim(-55, 55)
        ax.set_zlim(-5, 134)
        ax.set_box_aspect((1.0, 1.0, 1.25))
        ax.view_init(elev=elev, azim=azim)
        ax.set_axis_off()
        ax.set_title(title, color="#e2e8f0", fontsize=11, pad=6)

    plt.tight_layout()
    plt.savefig(out_png, dpi=150, facecolor="#0b1120")
    plt.close(fig)
    print(f"Rendered CAD Preview -> {out_png} ({os.path.getsize(out_png):,} bytes)")


def main() -> None:
    os.makedirs(EXPORT_DIR, exist_ok=True)
    check_board_positions()

    outer = build_dodecahedron_solid(R_IN_OUTER)
    try:
        outer = outer.edges().chamfer(2.1)
    except Exception:
        outer = outer.edges().chamfer(1.2)

    # Concentric cavity guarantees uniform 3.0mm closed bottom floor (z=0..3.0mm)
    cavity = build_dodecahedron_solid(R_IN_CAVITY).translate((0.0, 0.0, WALL))
    hollow = outer.cut(cavity)
    # Cavity shrunk by 0.4 mm: loose inserts (battery cover) are trimmed to it so they never rub the walls
    cavity_inset = build_dodecahedron_solid(R_IN_CAVITY - 0.4).translate((0.0, 0.0, WALL + 0.4))

    # =========================================================================
    # 1. CLOSED PROTECTIVE LOWER BASE (0 <= z <= SPLIT_Z=23.0mm, Gunmetal Finish)
    # =========================================================================
    base_clip = cq.Workplane("XY").box(220.0, 220.0, SPLIT_Z, centered=(True, True, False))
    base = hollow.intersect(base_clip)

    # 3x Blind Top-Down M3 PCB Standoff bosses (smooth closed outer floor). The male stud of each brass standoff
    # goes through the board and cuts its own thread in the pilot hole; the cone is a lead-in for the stud.
    standoff_bosses = None
    for sx, sy in STANDOFF_XY:
        boss = (
            cq.Workplane("XY")
            .workplane(offset=WALL - 0.5)
            .center(sx, sy)
            .circle(3.7)
            .extrude(PCB_MOUNT_Z - (WALL - 0.5))
            .intersect(outer)
        )
        bore = (
            cq.Workplane("XY")
            .workplane(offset=7.0)
            .center(sx, sy)
            .circle(M3_PILOT_D / 2.0)
            .extrude(PCB_MOUNT_Z - 6.5)
        )
        lead_in = cq.Solid.makeCone(
            M3_PILOT_D / 2.0, M3_PILOT_D / 2.0 + 0.5, 0.5, cq.Vector(sx, sy, PCB_MOUNT_Z - 0.5), cq.Vector(0, 0, 1)
        )
        base = base.union(boss).cut(bore).cut(lead_in)
        standoff_bosses = boss if standoff_bosses is None else standoff_bosses.union(boss)

    # LiPo 3.7V battery tray (44x35mm clear -> fits 603040/803040/103040 up to 1200-1300mAh). The ribs rise to
    # BATT_COVER_Z0 and carry the battery cover; the left rib keeps a window for the leads going up to J10.
    tray_z0 = WALL - 0.3
    for rx, ry, rw, rd in [
        (-23.0, 0.0, 2.0, 22.0),
        (23.0, 0.0, 2.0, 22.0),
        (0.0, -18.5, 26.0, 2.0),
        (0.0, 18.5, 26.0, 2.0),
    ]:
        rib = cq.Workplane("XY").workplane(offset=tray_z0).center(rx, ry).rect(rw, rd).extrude(BATT_COVER_Z0 - tray_z0)
        base = base.union(rib.intersect(cavity))
    lead_window = (
        cq.Workplane("XY")
        .workplane(offset=tray_z0 + 7.2)
        .center(-23.0, -1.5)
        .rect(3.0, 10.0)
        .extrude(BATT_COVER_Z0 - (tray_z0 + 7.2) + 0.1)
    )
    base = base.cut(lead_window)

    # Lip that centres the halo belt (1.1 mm thick, 1.2 mm above the base top). Its faces are vertical: the belt
    # is lowered over it, and a lip that leaned out with the wall would be wider at its top than the belt's
    # bottom opening. It is kept low on purpose: above LIP_TOP_Z the inner face of the translucent belt is open
    # to the cavity all the way round.
    lip_ap_out = lower_facet_apothem(R_IN_CAVITY + LIP_DR, WALL, SPLIT_Z)
    lip_ap_in = lower_facet_apothem(R_IN_CAVITY, WALL, SPLIT_Z)
    lip = lower_pentagon_extrude(lip_ap_out, SPLIT_Z - 0.3, LIP_TOP_Z - SPLIT_Z + 0.3).cut(
        lower_pentagon_extrude(lip_ap_in, SPLIT_Z - 0.5, LIP_TOP_Z - SPLIT_Z + 1.0)
    )
    base = base.union(lip)

    # 5x Corner Alignment Dowel Pins (chamfered tips). They pass the halo belt and locate the shell above it.
    r_pin = 43.6
    pin_r = 1.6
    pin_top_z = SHELL_Z0 + 5.0
    for deg in CORNER_ANGLES_DEG:
        rad = math.radians(deg)
        px, py = r_pin * math.cos(rad), r_pin * math.sin(rad)
        gusset = (
            cq.Workplane("XY")
            .workplane(offset=17.0)
            .center(px, py)
            .circle(2.5)
            .extrude(SPLIT_Z - 17.0)
            .intersect(outer)
        )
        pin_cyl = (
            cq.Workplane("XY")
            .workplane(offset=SPLIT_Z - 0.5)
            .center(px, py)
            .circle(pin_r)
            .extrude(pin_top_z - (SPLIT_Z - 0.5))
        )
        pin_tip = cq.Solid.makeCone(pin_r, 0.9, 1.0, cq.Vector(px, py, pin_top_z), cq.Vector(0, 0, 1))
        base = base.union(gusset).union(pin_cyl).union(pin_tip)

    # 3x Hidden Bottom-Up Vertical M2.5 Screw Bosses & Counterbore Wells (r=37.0mm under base bevel; ZERO visible side holes!)
    r_sc = 37.0
    for deg in SNAP_FACET_ANGLES_DEG:
        rad = math.radians(deg)
        sx, sy = r_sc * math.cos(rad), r_sc * math.sin(rad)
        sc_boss = (
            cq.Workplane("XY")
            .workplane(offset=16.5)
            .center(sx, sy)
            .circle(2.9)
            .extrude(SPLIT_Z - 16.5)
            .intersect(outer)
        )
        sc_cbore = (
            cq.Workplane("XY")
            .workplane(offset=13.5)
            .center(sx, sy)
            .circle(2.55)
            .extrude(M25_SEAT_Z - 13.5)
        )
        sc_thru = (
            cq.Workplane("XY")
            .workplane(offset=20.4)
            .center(sx, sy)
            .circle(1.40)
            .extrude(5.8)
        )
        base = base.union(sc_boss).cut(sc_cbore).cut(sc_thru)

    # Bottom underside engraved "Tommm" brand mark + sleek underline bar (z=0.0..0.45mm into 3.0mm closed floor)
    bottom_txt_pl = cq.Plane(origin=(0.0, 0.0, -0.05), xDir=(-1.0, 0.0, 0.0), normal=(0.0, 0.0, -1.0))
    try:
        bot_txt = (
            cq.Workplane(bottom_txt_pl)
            .center(0.0, 1.5)
            .text("Tommm", fontsize=8.8, distance=-0.50, halign="center", valign="center")
        )
        cand_base = base.cut(bot_txt)
        if cand_base.val().isValid():
            base = cand_base
    except Exception:
        pass
    base = base.cut(slot_cut(bottom_txt_pl, 0.0, -5.6, 22.0, 0.60, 0.45))

    # Mic-mute slide switch, hidden under the base. Inside: a pedestal with a pocket for the body, behind the
    # battery tray (it merges with the rear tray rib and the rear wall). Through the floor: a slot for the lever.
    # Underside: a recess to reach the lever, and the marks "|" (mic on) / "o" (mic off). The lever tip stays
    # 0.6 mm above the table, so the device still stands flat.
    if MIC_SWITCH:
        msx, msy = MIC_SW_XY
        ms_l, ms_w, _ms_h = MIC_SW_BODY
        ped_y0, ped_y1 = -30.0, -19.3
        mic_sw_pedestal = (
            cq.Workplane("XY")
            .workplane(offset=WALL - 0.3)
            .center(msx, (ped_y0 + ped_y1) * 0.5)
            .rect(ms_l + 0.3 + 4.0, ped_y1 - ped_y0)
            .extrude(MIC_SW_SEAT_Z + 2.8 - (WALL - 0.3))
            .intersect(cavity)
        )
        mic_sw_pocket = (
            cq.Workplane("XY").workplane(offset=MIC_SW_SEAT_Z).center(msx, msy).rect(ms_l + 0.3, ms_w + 0.3).extrude(6.0)
        )
        mic_sw_slot = (
            cq.Workplane("XY").workplane(offset=-0.1).center(msx, msy).rect(5.0, 2.2).extrude(MIC_SW_SEAT_Z + 0.2)
        )
        mic_sw_recess = (
            cq.Workplane("XY")
            .workplane(offset=-0.1)
            .center(msx, msy)
            .sketch()
            .rect(14.0, 6.0)
            .vertices()
            .fillet(1.5)
            .finalize()
            .extrude(MIC_SW_RECESS_D + 0.1)
        )
        mic_mark_on = slot_cut(bottom_txt_pl, -(msx + 9.2), msy, 0.7, 3.0, 0.5)
        mic_mark_off = cq.Workplane(bottom_txt_pl).center(-(msx - 9.2), msy).circle(1.5).circle(0.9).extrude(-0.5)
        base = (
            base.union(mic_sw_pedestal)
            .cut(mic_sw_pocket)
            .cut(mic_sw_slot)
            .cut(mic_sw_recess)
            .cut(mic_mark_on)
            .cut(mic_mark_off)
        )

    # Optional rear air intake (HOLOPET_REAR_VENTS=1): 7 slots low on the rear (270 deg) facet; inside they open
    # between the battery cover and the board. Off by default, so the base stays closed.
    if REAR_VENTS:
        s_f = 2.0 / math.sqrt(5.0)
        c_f = 1.0 / math.sqrt(5.0)
        lower_facet_mid_z = R_IN_OUTER * (1.0 - c_f)   # z of a lower facet's centre on the outer surface
        vent_in_pl = facet_plane(270.0, False, R_IN_OUTER + 0.3)
        vent_in_y = (17.3 - lower_facet_mid_z) / s_f
        intake_cuts = None
        for vx in (-15.0, -10.0, -5.0, 0.0, 5.0, 10.0, 15.0):
            v_cut = slot_cut(vent_in_pl, vx, vent_in_y, 1.8, 5.0, WALL + 1.6)
            intake_cuts = v_cut if intake_cuts is None else intake_cuts.union(v_cut)
        assert bbox_intersect_vol(intake_cuts, standoff_bosses) < 1e-6, "intake vents cut into a PCB boss"
        base = base.cut(intake_cuts)

    # =========================================================================
    # 2. UPPER CERAMIC AERO-CORE SHELL (SHELL_Z0=26.4mm <= z <= 90.0mm, flat bottom rim on the halo belt)
    # =========================================================================
    shell_clip = (
        cq.Workplane("XY")
        .workplane(offset=SHELL_Z0)
        .box(220.0, 220.0, 2.0 * R_IN_OUTER + 5.0, centered=(True, True, False))
    )
    shell = hollow.intersect(shell_clip)

    # 5x Matching Corner Receiver Sockets. The wall leans away from a vertical socket, so a rib ties each one
    # to its corner over the full height.
    for deg in CORNER_ANGLES_DEG:
        rad = math.radians(deg)
        px, py = r_pin * math.cos(rad), r_pin * math.sin(rad)
        recv_boss = (
            cq.Workplane("XY")
            .workplane(offset=SHELL_Z0)
            .center(px, py)
            .circle(3.1)
            .extrude(8.2)
            .intersect(outer)
        )
        recv_rib = (
            cq.Workplane("XY")
            .workplane(offset=SHELL_Z0)
            .center((r_pin + 5.0) * math.cos(rad), (r_pin + 5.0) * math.sin(rad))
            .transformed(rotate=cq.Vector(0, 0, deg))
            .rect(10.0, 3.0)
            .extrude(8.2)
            .intersect(outer)
        )
        recv_bore = (
            cq.Workplane("XY")
            .workplane(offset=SHELL_Z0 - 0.2)
            .center(px, py)
            .circle(pin_r + 0.22)
            .extrude(6.8)
        )
        shell = shell.union(recv_boss).union(recv_rib).cut(recv_bore)

    # 3x Internal Vertical M2.5 Screw Boss Pillars on Shell (from the rim up to Z=34.6; ZERO external side holes).
    # The halo belt adds 3.4 mm to the stack, so the screws are M2.5 x 12: seat at Z=20.5, tip at Z=32.5,
    # 6.1 mm of thread in the pillar. The pilot runs 0.8 mm past the tip.
    for deg in SNAP_FACET_ANGLES_DEG:
        rad = math.radians(deg)
        sx, sy = r_sc * math.cos(rad), r_sc * math.sin(rad)
        sh_boss = (
            cq.Workplane("XY")
            .workplane(offset=SHELL_Z0)
            .center(sx, sy)
            .circle(2.95)
            .extrude(M25_SEAT_Z + M25_SCREW_LEN + 2.1 - SHELL_Z0)
            .intersect(outer)
        )
        sh_pilot = (
            cq.Workplane("XY")
            .workplane(offset=SHELL_Z0 - 0.2)
            .center(sx, sy)
            .circle(1.15)
            .extrude(M25_SEAT_Z + M25_SCREW_LEN + 0.8 - SHELL_Z0 + 0.2)
        )
        shell = shell.union(sh_boss).cut(sh_pilot)

    # SCREEN #1: Top (+Z) 2.0" IPS Widescreen + Fresnel Ledge + Matched Pentagonal Cyber-Crown Collar (0 overhang)
    top_z = 2.0 * R_IN_OUTER
    top_win_cut = pentagon_extrude(22.0, top_z - WALL - 6.0, WALL + 16.0)
    fresnel_pocket = pentagon_extrude(23.6, top_z - 1.4, 9.4)
    crown_outer = (
        pentagon_extrude(27.2, top_z - 1.2, 5.2)
        .edges(">Z")
        .chamfer(0.85)
        .cut(pentagon_extrude(24.2, top_z + 0.5, 6.0))
    )
    crown_ring_groove = pentagon_extrude(26.0, top_z + 3.25, 1.0).cut(pentagon_extrude(24.7, top_z + 3.15, 1.2))
    shell = shell.union(crown_outer).cut(top_win_cut).cut(fresnel_pocket).cut(crown_ring_groove)

    # SCREEN #2: Front (+90 deg, +Y, 26.6 deg tilt) Obsidian Edge-to-Edge OLED Visor HUD + Stealth Mic Pin-Dot
    scr_plane_out = facet_plane(90.0, True, R_IN_OUTER + 0.05)
    oled_active_cut = (
        cq.Workplane(scr_plane_out)
        .center(0.0, 0.0)
        .rect(22.8, 13.0)
        .extrude(-WALL - 4.0)
    )
    visor_pocket = rounded_rect_extrude(scr_plane_out, 36.2, 23.2, 5.2, -0.90)
    oled_cradle = (
        cq.Workplane(facet_plane(90.0, True, R_IN_CAVITY))
        .rect(33.0, 32.0)
        .extrude(-2.8)
        .cut(
            cq.Workplane(facet_plane(90.0, True, R_IN_CAVITY + 0.4))
            .rect(28.0, 28.0)
            .extrude(-4.0)
        )
    )
    # Mic pin-dot centred under the visor. Behind it: a sound tube through to the INMP441 board, which sits
    # MIC_DEPTH behind the wall (behind the OLED board plane), and a C-shaped wall that holds the round board.
    # The C is open towards the OLED so that it stays out of the OLED pocket; the wires leave there.
    stealth_mic = (
        cq.Workplane(facet_plane(90.0, True, R_IN_OUTER + 0.4))
        .center(*MIC_XY)
        .circle(0.55)
        .extrude(-8.0)
    )
    mic_bore = (
        cq.Workplane(facet_plane(90.0, True, R_IN_CAVITY + 1.5))
        .center(*MIC_XY)
        .circle(0.9)
        .extrude(-(1.5 + MIC_DEPTH))
    )
    mic_tube = (
        cq.Workplane(facet_plane(90.0, True, R_IN_CAVITY + 0.4))
        .center(*MIC_XY)
        .circle(2.6)
        .extrude(-(0.4 + MIC_DEPTH - MIC_GASKET))
    )
    mic_ring = (
        cq.Workplane(facet_plane(90.0, True, R_IN_CAVITY + 0.4))
        .center(*MIC_XY)
        .circle(8.75)
        .circle(7.25)
        .extrude(-(0.4 + MIC_DEPTH + 1.6))
    )
    mic_ring_keep = (
        cq.Workplane(facet_plane(90.0, True, R_IN_CAVITY + 0.4))
        .center(0.0, -14.2 - 12.0)
        .rect(40.0, 24.0)
        .extrude(-12.0)
    )
    mic_cradle = mic_tube.union(mic_ring.intersect(mic_ring_keep)).intersect(cavity)

    # Molded Hall A3144 sensor pocket on +18 deg upper-left inner wall (Viewer's LEFT)
    hall_pocket = (
        cq.Workplane(facet_plane(18.0, True, R_IN_CAVITY + 0.3))
        .center(0.0, 9.5)
        .rect(7.6, 6.2)
        .extrude(-4.2)
        .cut(
            cq.Workplane(facet_plane(18.0, True, R_IN_CAVITY + 0.5))
            .center(0.0, 9.5)
            .rect(4.6, 3.6)
            .extrude(-5.0)
        )
        .intersect(cavity)
    )

    shell = (
        shell.union(oled_cradle)
        .union(mic_cradle)
        .union(hall_pocket)
        .cut(oled_active_cut)
        .cut(visor_pocket)
        .cut(stealth_mic)
        .cut(mic_bore)
    )

    # Acoustic Upgrades: B&O-Style 19-Hole Radial Micro-Dot Speaker Matrix + Sealed Internal Acoustic Cup on +162 deg (Viewer's RIGHT)
    spk_plane_cut = facet_plane(162.0, True, R_IN_OUTER + 0.6)
    dot_coords: list[tuple[float, float]] = [(0.0, 0.0)]
    ring1_coords: list[tuple[float, float]] = []
    for k in range(6):
        a = math.radians(k * 60.0)
        pt = (4.4 * math.cos(a), 4.4 * math.sin(a))
        ring1_coords.append(pt)
        dot_coords.append(pt)
    ring2_coords: list[tuple[float, float]] = []
    for k in range(12):
        a = math.radians(k * 30.0)
        pt = (8.6 * math.cos(a), 8.6 * math.sin(a))
        ring2_coords.append(pt)
        dot_coords.append(pt)
    for dx, dy in dot_coords:
        shell = shell.cut(cq.Workplane(spk_plane_cut).center(dx, dy).circle(0.82).extrude(-8.0))

    spk_cup_outer = (
        cq.Workplane(facet_plane(162.0, True, R_IN_CAVITY + 0.4))
        .circle(16.2)
        .extrude(-5.4)
    )
    spk_cup_bore = (
        cq.Workplane(facet_plane(162.0, True, R_IN_CAVITY + 0.6))
        .circle(14.3)
        .extrude(-6.2)
    )
    # The IPS frame of the mid-chassis passes the top of the cup when the shell is lowered: the cup is cut back
    # to the column under the frame (the speaker itself, 28 mm, clears it).
    ips_pass_column = (
        cq.Workplane("XY")
        .workplane(offset=SHELL_Z0)
        .rect(IPS_DECK[0] + 2.0 * PASS_GAP, IPS_DECK[1] + 2.0 * PASS_GAP)
        .extrude(IPS_TOP_Z + 1.0 - SHELL_Z0)
    )
    speaker_acoustic_cup = spk_cup_outer.cut(spk_cup_bore).intersect(cavity).cut(ips_pass_column)
    shell = shell.union(speaker_acoustic_cup)

    # USB-C (306 deg rear-right) & MicroSD (234 deg rear-left) wing boards. They sit in cradles on the
    # mid-chassis (section 4a), because the shell has to be lowered straight down over them: a board held in
    # the shell would have to pass through the IPS frame. The shell only gets the port openings below, plus a
    # relief at its bottom rim: the rim is the narrowest opening of the shell, and the outer end of each board
    # passes it (and the corner socket there) at about 30 mm of lift.
    usbc_wing_pl = wing_mount_plane(306.0, USBC_WING_Y0, USBC_WING_DEPTH)
    sd_wing_pl = wing_mount_plane(234.0, -6.35, SD_WING_DEPTH)

    def wing_pass_relief(w_pl: cq.Plane) -> cq.Workplane:
        outward = cq.Vector(-w_pl.yDir.x, -w_pl.yDir.y, 0.0).normalized()
        pts = []
        for wx, wy, push in ((-9.5, 0.0, PASS_GAP), (9.5, 0.0, PASS_GAP), (9.5, 12.0, 0.0), (-9.5, 12.0, 0.0)):
            pw = w_pl.toWorldCoords((wx, wy, 0.0)) + outward * push
            pts.append((pw.x, pw.y))
        return cq.Workplane("XY").workplane(offset=SHELL_Z0 - 0.5).polyline(pts).close().extrude(10.0)

    shell = shell.cut(wing_pass_relief(usbc_wing_pl)).cut(wing_pass_relief(sd_wing_pl))

    # The end of the USB-C board reaches 0.5 mm into the wall, so that the receptacle ends up close behind
    # the floor of the plug recess. The shell comes down over the board, and the wall moves away from the
    # board by 0.45 mm for every mm the shell is raised: the pocket therefore continues downwards.
    usbc_end_room = (
        cq.Workplane(usbc_wing_pl)
        .workplane(offset=-0.20)
        .center(0.0, 0.70)
        .rect(18.50, 1.60)
        .extrude(1.83)
    )
    usbc_end_pocket = usbc_end_room
    for k in range(1, 11):
        usbc_end_pocket = usbc_end_pocket.union(usbc_end_room.translate((0.0, 0.0, -0.25 * k)))
    shell = shell.cut(usbc_end_pocket)

    # Sculpted Architectural Wing-Blade Pockets: +18 deg functional latching power push-button bezel + rear ports (+306 USB-C, +234 MicroSD)
    blade_specs = [
        (18.0,  0.0,  0.0,  18.4, 4.0, 1.1),  # Viewer's LEFT: Functional Orange Push-Button Bezel
        (306.0, 0.0, USBC_PORT_Y, 17.1, 11.3, 5.0),  # Rear-right: frame around the USB-C plug recess
        (234.0, 0.0, -4.0,  16.0, 3.8, 1.2),  # Rear-left: detailed MicroSD functional wing slot
    ]
    for bdeg, bx, by, bw, bh, br in blade_specs:
        bp_cut = facet_plane(bdeg, True, R_IN_OUTER + 0.05)
        pocket_d = -1.25 if int(bdeg) == 18 else -0.65
        shell = shell.cut(
            cq.Workplane(bp_cut).center(bx, by).sketch().rect(bw, bh).vertices().fillet(br).finalize().extrude(pocket_d)
        )

    # +18 deg Power Push-Button plunger guide through-opening + molded 8x8mm inner switch cradle (clear of Hall pocket at y=9.5)
    pwr_plunger_cut = (
        cq.Workplane(facet_plane(18.0, True, R_IN_OUTER + 0.05))
        .center(0.0, 0.0)
        .sketch()
        .rect(5.4, 3.0)
        .vertices()
        .fillet(0.8)
        .finalize()
        .extrude(-6.5)
    )
    pwr_sw_housing = (
        cq.Workplane(facet_plane(18.0, True, R_IN_CAVITY + 0.3))
        .center(0.0, 0.0)
        .rect(11.4, 11.4)
        .extrude(-7.5)
        .cut(
            cq.Workplane(facet_plane(18.0, True, R_IN_CAVITY + 0.6))
            .center(0.0, 0.0)
            .rect(8.4, 8.4)
            .extrude(-8.5)
        )
        .intersect(cavity)
    )
    shell = shell.union(pwr_sw_housing).cut(pwr_plunger_cut)

    # Functional through-openings inside rear wing-slots (306 deg USB-C pill + 234 deg MicroSD card slot + eject notch)
    # USB-C: a recess the size of a plug's overmould, so that the plug reaches the receptacle behind the
    # 3 mm wall, and in its floor the opening for the plug's metal shell.
    usbc_recess_cut = (
        cq.Workplane(facet_plane(306.0, True, R_IN_OUTER + 0.05))
        .center(0.0, USBC_PORT_Y)
        .sketch()
        .rect(USBC_RECESS[0], USBC_RECESS[1])
        .vertices()
        .fillet(USBC_RECESS[2])
        .finalize()
        .extrude(-(USBC_RECESS_D + 0.05), taper=USBC_RECESS_TAPER)
    )
    usbc_thru_cut = (
        cq.Workplane(facet_plane(306.0, True, R_IN_OUTER + 0.4))
        .center(0.0, USBC_PORT_Y + 0.11)
        .sketch()
        .rect(USBC_HOLE[0], USBC_HOLE[1])
        .vertices()
        .fillet(USBC_HOLE[2])
        .finalize()
        .extrude(-WALL - 4.0)
    )
    sd_thru_cut = (
        cq.Workplane(facet_plane(234.0, True, R_IN_OUTER + 0.4))
        .center(0.0, -4.0)
        .sketch()
        .rect(12.4, 1.8)
        .vertices()
        .fillet(0.5)
        .finalize()
        .extrude(-WALL - 4.0)
    )
    sd_eject_notch = (
        cq.Workplane(facet_plane(234.0, True, R_IN_OUTER + 0.10))
        .center(0.0, -5.0)
        .circle(1.25)
        .extrude(-0.65)
    )
    shell = shell.cut(usbc_recess_cut).cut(usbc_thru_cut).cut(sd_thru_cut).cut(sd_eject_notch)

    # Minimalist Origami Crystal-Web Hairline Pattern (0.40 mm deep, matching Image 1) + Crisscross Speaker Lattice
    CW_DEPTH = 0.50   # Cut from R_IN_OUTER + 0.10 -> exact 0.40 mm crisp hairline recess
    CW_WIDTH = 0.48
    R_END = 30.0
    V_TL = (R_END * math.cos(math.radians(126.0)), R_END * math.sin(math.radians(126.0)))
    V_TR = (R_END * math.cos(math.radians(54.0)),  R_END * math.sin(math.radians(54.0)))
    V_R  = (R_END * math.cos(math.radians(-18.0)), R_END * math.sin(math.radians(-18.0)))
    V_BOT = (0.0, -R_END)
    V_L  = (R_END * math.cos(math.radians(198.0)), R_END * math.sin(math.radians(198.0)))

    # 1) Speaker Face (+162.0 deg upper, Viewer's RIGHT): Origami halo + 5 twin-tangent rays + Crisscross Geodesic Lattice
    spk_cw_pl = facet_plane(162.0, True, R_IN_OUTER + 0.10)
    spk_ring = (
        cq.Workplane(spk_cw_pl).circle(10.25).extrude(-CW_DEPTH)
        .cut(cq.Workplane(spk_cw_pl).circle(9.75).extrude(-CW_DEPTH * 1.4))
    )
    shell = shell.cut(spk_ring)
    for va_deg in (126.0, 54.0, -18.0, -90.0, 198.0):
        vp = (R_END * math.cos(math.radians(va_deg)), R_END * math.sin(math.radians(va_deg)))
        for delta in (-24.0, 24.0):
            ca_rad = math.radians(va_deg + delta)
            cp = (10.0 * math.cos(ca_rad), 10.0 * math.sin(ca_rad))
            shell = shell.cut(line_groove_cut(spk_cw_pl, cp, vp, width=CW_WIDTH, depth=CW_DEPTH))

    # Crisscross Geodesic Lattice across the 19 speaker holes (0.35 mm deep, 0.36 mm wide)
    LAT_W, LAT_D = 0.36, 0.45
    for ang_deg in (0.0, 60.0, 120.0):
        arad = math.radians(ang_deg)
        p0 = (-10.0 * math.cos(arad), -10.0 * math.sin(arad))
        p1 = (10.0 * math.cos(arad), 10.0 * math.sin(arad))
        shell = shell.cut(line_groove_cut(spk_cw_pl, p0, p1, width=LAT_W, depth=LAT_D))
    for k in range(6):
        shell = shell.cut(line_groove_cut(spk_cw_pl, ring1_coords[k], ring1_coords[(k + 1) % 6], width=LAT_W, depth=LAT_D))
        shell = shell.cut(line_groove_cut(spk_cw_pl, ring1_coords[k], ring2_coords[(2 * k - 1) % 12], width=LAT_W, depth=LAT_D))
        shell = shell.cut(line_groove_cut(spk_cw_pl, ring1_coords[k], ring2_coords[(2 * k + 1) % 12], width=LAT_W, depth=LAT_D))
    for j in range(12):
        shell = shell.cut(line_groove_cut(spk_cw_pl, ring2_coords[j], ring2_coords[(j + 1) % 12], width=LAT_W, depth=LAT_D))

    # 2) 3 Wing-Slot Faces (18, 306, 234 deg): Clean corner-to-vertex origami web rays
    for bdeg, bx, by, bw, bh, _ in blade_specs:
        fp = facet_plane(bdeg, True, R_IN_OUTER + 0.10)
        hx, hy = bw * 0.5 - 0.3, bh * 0.5 - 0.3
        c_tl = (bx - hx, by + hy)
        c_tr = (bx + hx, by + hy)
        c_bl = (bx - hx, by - hy)
        c_br = (bx + hx, by - hy)
        for p0, p1 in (
            (c_tl, V_TL), (c_tl, V_L),
            (c_tr, V_TR), (c_tr, V_R),
            (c_bl, V_L),  (c_bl, V_BOT),
            (c_br, V_R),  (c_br, V_BOT),
        ):
            shell = shell.cut(line_groove_cut(fp, p0, p1, width=CW_WIDTH, depth=CW_DEPTH))

    # 3) Front OLED Visor Face (+90.0 deg): Subtle matching crystal rays from visor corners (clear of bezel & mic)
    front_cw_pl = facet_plane(90.0, True, R_IN_OUTER + 0.10)
    v_tl, v_tr, v_bl, v_br = (-15.8, 9.5), (15.8, 9.5), (-15.8, -9.5), (15.8, -9.5)
    for p0, p1 in (
        (v_tl, V_TL), (v_tl, V_L),
        (v_tr, V_TR), (v_tr, V_R),
        (v_bl, V_L),  (v_bl, V_BOT),
        (v_br, V_R),  (v_br, V_BOT),
    ):
        shell = shell.cut(line_groove_cut(front_cw_pl, p0, p1, width=CW_WIDTH, depth=CW_DEPTH))

    # Optional rear air exhaust (HOLOPET_REAR_VENTS=1): 5 slots above each rear wing port (234 / 306 deg upper
    # facets), between the two upward crystal rays and below the IPS deck corner. Off by default.
    if REAR_VENTS:
        exhaust_cuts = None
        for vdeg in (234.0, 306.0):
            vent_out_pl = facet_plane(vdeg, True, R_IN_OUTER + 0.3)
            for vx in (-6.0, -3.0, 0.0, 3.0, 6.0):
                v_cut = slot_cut(vent_out_pl, vx, 8.0, 1.6, 7.0, WALL + 1.6)
                exhaust_cuts = v_cut if exhaust_cuts is None else exhaust_cuts.union(v_cut)
        shell = shell.cut(exhaust_cuts)

    # =========================================================================
    # 3. HALO LIGHT BELT + BATTERY COVER + ARCHITECTURAL ACCENTS + DUAL DISPLAY GLASS
    # =========================================================================
    # 3a. Translucent halo belt (print in clear / natural PETG): the outer 1.7 mm of the wall between base and
    #     shell, z = SPLIT_Z..SHELL_Z0. It is centred by the base lip, clamped by the three M2.5 screws, and lit
    #     from inside through the open slit above the lip plus four tabs that reach over the SK6812 LEDs.
    belt_out = build_dodecahedron_solid(R_IN_OUTER - 0.10).translate((0.0, 0.0, 0.10)).intersect(outer)
    belt_in = build_dodecahedron_solid(R_IN_CAVITY + LIP_DR + 0.45).translate((0.0, 0.0, WALL))
    belt_clip = (
        cq.Workplane("XY")
        .workplane(offset=SPLIT_Z)
        .box(220.0, 220.0, HALO_BELT_H, centered=(True, True, False))
    )
    belt_envelope = belt_out.intersect(belt_clip)
    halo_ring = belt_envelope.cut(belt_in)
    for name_led, led_xy, led_facet_deg, led_window in HALO_LEDS:
        tab = halo_light_tab(led_xy, led_facet_deg, led_window, 41.5, HALO_TAB_Z0, SHELL_Z0)
        halo_ring = halo_ring.union(tab.intersect(belt_envelope))
    for deg in SNAP_FACET_ANGLES_DEG:   # clearance notches for the three M2.5 screws
        rad = math.radians(deg)
        halo_ring = halo_ring.cut(
            cq.Workplane("XY")
            .workplane(offset=SPLIT_Z - 0.1)
            .center(r_sc * math.cos(rad), r_sc * math.sin(rad))
            .circle(1.6)
            .extrude(HALO_BELT_H + 0.2)
        )

    # 3a'. Battery cover: plate on the tray ribs + three collars around the PCB bosses. The board, screwed down
    #      on the bosses, traps the collars, so the cover cannot lift and the cell stays under the plate.
    cover_top_z = PCB_MOUNT_Z - 0.15
    collar_r_in, collar_r_out = 3.7 + 0.25, 5.0
    battery_cover = (
        cq.Workplane("XY")
        .workplane(offset=BATT_COVER_Z0)
        .sketch()
        .rect(51.0, 41.0)
        .vertices()
        .fillet(4.0)
        .finalize()
        .extrude(BATT_COVER_T)
    )
    cover_holes = None
    cover_reliefs = None
    for (sx, sy), wall_deg in zip(STANDOFF_XY, STANDOFF_WALL_DEG):
        # nearest point of the plate outline, pulled 2 mm inside so the arm overlaps the plate
        ex = max(-23.5, min(23.5, sx))
        ey = max(-18.5, min(18.5, sy))
        arm_len = math.hypot(ex - sx, ey - sy)
        arm = (
            cq.Workplane("XY")
            .workplane(offset=BATT_COVER_Z0)
            .center((sx + ex) * 0.5, (sy + ey) * 0.5)
            .transformed(rotate=cq.Vector(0, 0, math.degrees(math.atan2(ey - sy, ex - sx))))
            .rect(arm_len, 7.0)
            .extrude(BATT_COVER_T)
        )
        collar = (
            cq.Workplane("XY")
            .workplane(offset=BATT_COVER_Z0)
            .center(sx, sy)
            .circle(collar_r_out)
            .extrude(cover_top_z - BATT_COVER_Z0)
        )
        hole = (
            cq.Workplane("XY")
            .workplane(offset=BATT_COVER_Z0 - 0.1)
            .center(sx, sy)
            .circle(collar_r_in)
            .extrude(cover_top_z - BATT_COVER_Z0 + 0.2)
        )
        # Low down the boss stands close to the leaning wall. The wall-side half of the collar therefore starts
        # on a 45 deg ramp that rises toward the wall: it clears the wall and prints plate-down without supports.
        wrad = math.radians(wall_deg)
        ramp_pl = cq.Plane(
            origin=(sx, sy, 0.0),
            xDir=(math.cos(wrad), math.sin(wrad), 0.0),
            normal=(math.sin(wrad), -math.cos(wrad), 0.0),
        )   # local x = toward the wall, local y = world +Z
        relief = (
            cq.Workplane(ramp_pl)
            .polyline([
                (0.0, BATT_COVER_Z0 - 0.1), (12.0, BATT_COVER_Z0 - 0.1), (12.0, BATT_COVER_Z0 + 12.0), (0.0, BATT_COVER_Z0),
            ])
            .close()
            .extrude(7.0, both=True)
        )
        battery_cover = battery_cover.union(arm).union(collar)
        cover_holes = hole if cover_holes is None else cover_holes.union(hole)
        cover_reliefs = relief if cover_reliefs is None else cover_reliefs.union(relief)
    cover_lead_notch = (
        cq.Workplane("XY")
        .workplane(offset=BATT_COVER_Z0 - 0.1)
        .center(-23.75, -1.5)
        .rect(5.5, 10.0)
        .extrude(BATT_COVER_T + 0.2)
    )
    battery_cover = (
        battery_cover.cut(cover_holes).cut(cover_reliefs).cut(cover_lead_notch).intersect(cavity_inset)
    )

    # 3b. Accent Trim Pieces (Top Pentagonal Cyber-Crown Cyan Ring + Front Visor Sunset-Orange Hairline + Wing Blades)
    crown_accent = pentagon_extrude(25.85, top_z + 3.30, 0.68).cut(pentagon_extrude(24.85, top_z + 3.20, 0.88))
    visor_base = facet_plane(90.0, True, R_IN_OUTER - 0.82)
    visor_orange_hairline = (
        rounded_rect_extrude(visor_base, 35.6, 22.6, 4.9, 0.85)
        .cut(rounded_rect_extrude(facet_plane(90.0, True, R_IN_OUTER - 0.90), 33.4, 20.4, 4.0, 1.1))
    )
    visor_obsidian_glass = rounded_rect_extrude(visor_base, 33.0, 20.0, 3.8, 0.82)

    accent_parts: list[tuple[str, cq.Workplane, tuple[float, float, float, float]]] = [
        ("accent_top_crown_cyan", crown_accent, (0.02, 0.71, 0.83, 1.0)),
        ("accent_visor_orange_trim", visor_orange_hairline, (0.98, 0.45, 0.09, 1.0)),
    ]
    accent_solids: list[cq.Shape] = [crown_accent.val(), visor_orange_hairline.val()]

    pwr_btn_keycap = None
    for idx_b, (bdeg, bx, by, bw, bh, br) in enumerate(blade_specs):
        if idx_b == 0:
            kp_pl = facet_plane(bdeg, True, R_IN_OUTER - 1.05)
            keycap_bar = (
                cq.Workplane(kp_pl)
                .center(bx, by)
                .sketch()
                .rect(17.6, 3.4)
                .vertices()
                .fillet(0.9)
                .finalize()
                .extrude(1.60)
            )
            keycap_stem = (
                cq.Workplane(kp_pl)
                .center(bx, by)
                .sketch()
                .rect(4.6, 2.4)
                .vertices()
                .fillet(0.5)
                .finalize()
                .extrude(-2.05)
            )
            blade = keycap_bar.union(keycap_stem)
            pwr_btn_keycap = blade
            accent_parts.append(("pwr_btn_keycap_orange", blade, (0.98, 0.45, 0.09, 1.0)))
            accent_solids.append(blade.val())
            continue
        bp_fill = facet_plane(bdeg, True, R_IN_OUTER - 0.58)
        blade = (
            cq.Workplane(bp_fill)
            .center(bx, by)
            .sketch()
            .rect(bw - 0.5, bh - 0.5)
            .vertices()
            .fillet(max(0.4, br - 0.2))
            .finalize()
            .extrude(0.62)
        )
        if int(bdeg) == 306:
            blade = blade.cut(usbc_recess_cut).cut(usbc_thru_cut)
        elif int(bdeg) == 234:
            blade = blade.cut(sd_thru_cut).cut(sd_eject_notch)
        col = (0.12, 0.16, 0.24, 1.0)
        accent_parts.append((f"accent_wing_{int(bdeg)}", blade, col))
        accent_solids.append(blade.val())

    # Validate solid manifold integrity & solid bottom floor
    base_solid = base.val()
    shell_solid = shell.val()
    if not base_solid.isValid():
        raise RuntimeError("holocore_base solid invalid!")
    if not shell_solid.isValid():
        raise RuntimeError("holocore_shell solid invalid!")
    if not base_solid.isInside(cq.Vector(0.0, 0.0, 1.5), 1e-3):
        raise RuntimeError("holocore_base bottom floor check failed: (0,0,1.5) is not inside base!")
    # Every printed part must come out as ONE valid body (a stray sliver or a detached tab would print loose)
    for pname, pwp in [("base", base), ("shell", shell), ("halo_ring", halo_ring), ("battery_cover", battery_cover)]:
        n_solids = len(pwp.solids().vals())
        if n_solids != 1 or not pwp.val().isValid():
            raise RuntimeError(f"holocore_{pname}: {n_solids} bodies / valid={pwp.val().isValid()} (expected 1 valid body)")
    hb = halo_ring.val().BoundingBox()
    print(
        f"[HaloBelt] z={hb.zmin:.2f}..{hb.zmax:.2f} mm, volume={halo_ring.val().Volume():.0f} mm^3, "
        f"open inner slit z={LIP_TOP_Z:.1f}..{SHELL_Z0:.1f}, {len(HALO_LEDS)} light tabs z={HALO_TAB_Z0:.1f}..{SHELL_Z0:.1f}",
        flush=True,
    )

    # Export independent MCAD parts
    shell_step = os.path.join(EXPORT_DIR, "holocore_shell.STEP")
    shell_stl = os.path.join(EXPORT_DIR, "holocore_shell.STL")
    base_step = os.path.join(EXPORT_DIR, "holocore_base.STEP")
    base_stl = os.path.join(EXPORT_DIR, "holocore_base.STL")
    halo_step = os.path.join(EXPORT_DIR, "holocore_halo_ring.STEP")
    halo_stl = os.path.join(EXPORT_DIR, "holocore_halo_ring.STL")
    cover_step = os.path.join(EXPORT_DIR, "holocore_battery_cover.STEP")
    cover_stl = os.path.join(EXPORT_DIR, "holocore_battery_cover.STL")
    acc_step = os.path.join(EXPORT_DIR, "holocore_accents.STEP")
    acc_stl = os.path.join(EXPORT_DIR, "holocore_accents.STL")

    acc_comp = cq.Compound.makeCompound(accent_solids)
    cq.exporters.export(shell, shell_step)
    cq.exporters.export(shell, shell_stl)
    cq.exporters.export(base, base_step)
    cq.exporters.export(base, base_stl)
    cq.exporters.export(halo_ring, halo_step)
    cq.exporters.export(halo_ring, halo_stl)
    cq.exporters.export(battery_cover, cover_step)
    cq.exporters.export(battery_cover, cover_stl)
    cq.exporters.export(acc_comp, acc_step)
    cq.exporters.export(acc_comp, acc_stl)

    # =========================================================================
    # 4. ZERO-FLOATING INTERNAL MID-CHASSIS, MOUNTED MODULES & GUIDED CABLES
    # =========================================================================
    def _sweep_cable(pts: list[tuple[float, float, float]], radius: float = 0.55) -> cq.Workplane:
        wire = cq.Workplane("XY").spline(pts)
        p0 = cq.Vector(*pts[0])
        d0 = (cq.Vector(*pts[1]) - p0).normalized()
        plane = cq.Plane(origin=p0, normal=d0)
        return cq.Workplane(plane).circle(radius).sweep(wire)

    # 4a. Bolt-on Carbon-Nylon Internal Mid-Chassis (Z=32.2..83.2mm) bolted to M3 spacers on H1..H3
    chassis_z = CHASSIS_Z
    foot_pts = [
        STANDOFF_XY[0], STANDOFF_XY[1], STANDOFF_XY[2],
    ]
    mid_chassis = None
    for fx, fy in foot_pts:
        boss = (
            cq.Workplane("XY")
            .workplane(offset=chassis_z)
            .center(fx, fy)
            .circle(3.8)
            .extrude(3.0)
            .cut(cq.Workplane("XY").workplane(offset=chassis_z - 0.5).center(fx, fy).circle(1.6).extrude(4.5))
        )
        mid_chassis = boss if mid_chassis is None else mid_chassis.union(boss)

    # Perimeter ribs connecting H1 -> H2 -> H3 + MAX98357A horizontal bolted deck (Z=32.5..34.8)
    rib_segments = [
        (STANDOFF_XY[0], (-21.0, -14.0)),
        ((-21.0, -14.0), STANDOFF_XY[1]),
        (STANDOFF_XY[1], (20.5, -13.0)),
        ((20.5, -13.0), STANDOFF_XY[2]),
        (STANDOFF_XY[2], (0.0, 26.0)),
        ((0.0, 26.0), STANDOFF_XY[0]),
    ]
    for (x0, y0), (x1, y1) in rib_segments:
        mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        length = math.hypot(x1 - x0, y1 - y0) + 2.0
        ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
        rib = (
            cq.Workplane("XY")
            .workplane(offset=chassis_z)
            .center(mx, my)
            .transformed(rotate=cq.Vector(0, 0, ang))
            .rect(length, 3.8)
            .extrude(2.6)
        )
        mid_chassis = mid_chassis.union(rib)

    # Bolted shelf for MAX98357A I2S Amp (Z=32.2..35.0 -> Amp PCB Z=35.0..36.6) with 2x M2 pilot holes. Centre
    # (8.5, -12.0): at the earlier (11.5, -16.5) the amp board lay 2.4 mm into the M3 cap screw of the H2 foot,
    # and it has to stay clear of the USB-C cradle strut on its right.
    amp_cx, amp_cy, amp_z = 8.5, -12.0, 35.0
    amp_shelf = (
        cq.Workplane("XY")
        .workplane(offset=chassis_z)
        .center(amp_cx, amp_cy)
        .transformed(rotate=cq.Vector(0, 0, 18.0))
        .rect(19.5, 20.0)
        .extrude(2.8)
    )
    for ax, ay in ((6.5, 7.0), (-6.5, -7.0)):
        amp_hole = (
            cq.Workplane("XY")
            .workplane(offset=chassis_z - 0.3)
            .center(amp_cx, amp_cy)
            .transformed(rotate=cq.Vector(0, 0, 18.0))
            .center(ax, ay)
            .circle(0.85)
            .extrude(3.5)
        )
        amp_shelf = amp_shelf.cut(amp_hole)
    mid_chassis = mid_chassis.union(amp_shelf)

    # 3 Swept Arch Columns rising from H1/H2/H3 feet up to Top 2.0" IPS Cradle Deck (Z=77.2..80.8)
    col_paths = [
        [(-31.0, 7.5, 33.8), (-26.5, 6.0, 56.0), (-22.0, 3.0, 77.3)],
        [(10.5, -26.8, 33.8), (1.5, -26.5, 40.5), (0.5, -21.5, 56.0), (1.0, -16.0, 77.3)],
        [(31.0, 7.5, 33.8), (27.0, -5.5, 56.0), (22.0, 1.5, 77.3)],
    ]
    for c_pts in col_paths:
        arm = _sweep_cable(c_pts, radius=1.9)
        mid_chassis = mid_chassis.union(arm)
        # Integrated Cable-Routing C-Clips along columns
        mx, my, mz = c_pts[len(c_pts) // 2]
        clip = (
            cq.Workplane("XY")
            .workplane(offset=mz - 2.0)
            .center(mx, my)
            .rect(5.6, 5.6)
            .extrude(4.0)
            .cut(cq.Workplane("XY").workplane(offset=mz - 2.5).center(mx, my).circle(1.4).extrude(5.0))
        )
        mid_chassis = mid_chassis.union(clip)

    # Modules that ride in the shell. They are defined here because the IPS frame is notched where they pass it.
    # 28mm 3W 4-Ohm Speaker seated inside speaker_acoustic_cup behind +162 deg grille (Viewer's RIGHT)
    spk_p = facet_plane(162.0, True, R_IN_CAVITY - 0.1)
    mod_speaker_28 = cq.Workplane(spk_p).circle(14.0).extrude(-3.8)
    mod_speaker_coil = cq.Workplane(facet_plane(162.0, True, R_IN_CAVITY - 3.9)).circle(6.5).extrude(-2.4)
    # 8x8mm Self-Locking Latching Power Push-Button Switch behind +18 deg Orange Keycap
    pwr_btn_pl = facet_plane(18.0, True, R_IN_CAVITY)
    mod_pwr_switch = (
        cq.Workplane(pwr_btn_pl)
        .workplane(offset=-PWR_SW_BODY_D0)
        .center(0.0, 0.0)
        .rect(8.0, 8.0)
        .extrude(-PWR_SW_BODY_LEN)
        .union(
            cq.Workplane(pwr_btn_pl).workplane(offset=-0.25).center(0.0, 0.0).rect(3.2, 3.2).extrude(-(PWR_SW_BODY_D0 - 0.25))
        )
    )

    # Top 2.0" IPS Landscape Mounting Frame (Z=77.2..80.8, outer 49.8x36.6, recessed PCB cradle 48.2x35.0, light
    # aperture 41.4x31.2) + 4x M2 corner pilot holes. Notched where the power switch (with its housing) and the
    # speaker pass it while the shell is lowered.
    deck_h = 3.6
    ips_deck = (
        cq.Workplane("XY")
        .workplane(offset=IPS_DECK_Z0)
        .rect(*IPS_DECK)
        .extrude(deck_h)
        .cut(cq.Workplane("XY").workplane(offset=79.2).rect(48.2, 35.0).extrude(2.5))
        .cut(cq.Workplane("XY").workplane(offset=76.5).rect(41.4, 31.2).extrude(5.5))
    )
    for hx in (-22.0, 22.0):
        for hy in (-15.5, 15.5):
            ips_deck = ips_deck.cut(
                cq.Workplane("XY").workplane(offset=77.0).center(hx, hy).circle(0.85).extrude(3.0)
            )
    for rider in (pwr_sw_housing, mod_pwr_switch, mod_speaker_28):
        ips_deck = ips_deck.cut(vertical_shadow(rider, PASS_GAP, IPS_DECK_Z0 - 0.5, IPS_DECK_Z0 + deck_h + 0.5))

    # Wing-board cradles (USB-C / MicroSD) on the mid-chassis. Each is a U-channel: two side bars with a groove
    # for the long board edges, a stop wall behind the inner end that takes the push of a plug, and a bridge
    # under the inner end. The board is slid in from its outer end before the shell goes on; afterwards the
    # shell wall, 0.25 / 0.85 mm in front of the board, keeps it from sliding back out. A swept strut from the
    # low frame and a brace to the rear column carry each cradle.
    col_rear = cq.Edge.makeSpline([cq.Vector(*pt) for pt in col_paths[1]])
    col_rear_pts = [col_rear.positionAt(i / 240.0) for i in range(241)]

    def build_wing_cradle(
        w_pl: cq.Plane, pcb_len: float, base_pt: tuple[float, float, float], mid_pt: tuple[float, float, float],
        brace_side: float,
    ) -> cq.Workplane:
        y0, y1 = WING_CRADLE_Y0, pcb_len + 2.0
        cradle = None
        for sx in (-9.28, 9.28):
            bar = (
                cq.Workplane(w_pl)
                .workplane(offset=-2.15)
                .center(sx, (y0 + y1) * 0.5)
                .rect(2.15, y1 - y0)
                .extrude(4.90)
            )
            cradle = bar if cradle is None else cradle.union(bar)
        stop_wall = (
            cq.Workplane(w_pl)
            .workplane(offset=-2.15)
            .center(0.0, pcb_len + 1.125)
            .rect(20.70, 1.75)
            .extrude(4.90)
        )
        bridge = (
            cq.Workplane(w_pl)
            .workplane(offset=-3.65)
            .center(0.0, pcb_len - 1.6)
            .rect(20.70, 7.2)
            .extrude(1.50)
        )
        board_slot = (
            cq.Workplane(w_pl)
            .workplane(offset=-0.17)
            .center(0.0, (y0 - 0.5 + pcb_len + 0.25) * 0.5)
            .rect(18.30, pcb_len + 0.25 - (y0 - 0.5))
            .extrude(1.85)
        )
        anchor = w_pl.toWorldCoords((0.0, pcb_len - 1.6, -2.9))
        strut = _sweep_cable([base_pt, mid_pt, (anchor.x, anchor.y, anchor.z)], radius=1.6)
        b_from = w_pl.toWorldCoords((brace_side * 8.8, pcb_len + 1.1, 0.3))
        b_to = min(col_rear_pts, key=lambda q: (q - b_from).Length)
        b_vec = b_to - b_from
        brace = cq.Workplane(obj=cq.Solid.makeCylinder(1.5, b_vec.Length, b_from, b_vec.normalized()))
        # Room of the board's parts between the bars (JST on top, its pin tails below): the strut and the
        # brace are cut back to it together with everything else.
        parts_room = (
            cq.Workplane(w_pl)
            .workplane(offset=-2.15)
            .center(0.0, (y0 - 0.5 + pcb_len + 0.25) * 0.5)
            .rect(16.40, pcb_len + 0.25 - (y0 - 0.5))
            .extrude(10.4)
        )
        return cradle.union(stop_wall).union(bridge).union(strut).union(brace).cut(board_slot).cut(parts_room)

    wing_cradle_usbc = build_wing_cradle(usbc_wing_pl, 20.0, (20.5, -13.0, 33.8), (21.0, -16.5, 42.0), -1.0)
    wing_cradle_sd = build_wing_cradle(sd_wing_pl, 26.0, (-21.0, -14.0, 33.8), (-16.0, -14.5, 41.0), 1.0)

    # Rigid Backing Support Pad & Swept Strut on mid_chassis behind +18 deg 8x8mm Latching Power Push-Button
    pwr_back = PWR_SW_BODY_D0 + PWR_SW_BODY_LEN + 0.3   # the pad stands 0.3 mm behind the switch body
    pwr_btn_pad = (
        cq.Workplane(pwr_btn_pl)
        .workplane(offset=-pwr_back)
        .center(0.0, 0.0)
        .rect(10.5, 10.5)
        .extrude(-2.4)
        .cut(cq.Workplane(pwr_btn_pl).workplane(offset=-(pwr_back - 0.2)).center(0.0, -4.0).rect(4.2, 5.0).extrude(-2.8))
    )
    pwr_anchor = pwr_btn_pl.toWorldCoords((0.0, 0.0, -(pwr_back + 2.0)))
    pwr_btn_strut = _sweep_cable(
        [(27.0, -5.5, 56.0), (26.0, 1.0, 57.2), (pwr_anchor.x, pwr_anchor.y, pwr_anchor.z)],
        radius=1.7,
    )
    mid_chassis = (
        mid_chassis.union(ips_deck)
        .union(wing_cradle_usbc)
        .union(wing_cradle_sd)
        .union(pwr_btn_pad)
        .union(pwr_btn_strut)
        .intersect(cavity)
    )
    n_mid = len(mid_chassis.solids().vals())
    if n_mid != 1 or not mid_chassis.val().isValid():
        raise RuntimeError(f"holocore_mid_chassis: {n_mid} bodies / valid={mid_chassis.val().isValid()} (expected 1 valid body)")

    # 4b. Brass M3 male-female hex standoffs: 10 mm body on the board (Z=22.2..32.2mm), male stud through the board
    #     into the printed boss, + Top M3 Cap Screws (Z=35.2..37.0mm). Hex 5.0 mm across flats (5.77 across corners).
    brass_hw = None
    brass_standoffs = None   # standoffs alone (no cap screws) for the exploded view
    for fx, fy in STANDOFF_XY:
        spacer = (
            cq.Workplane("XY")
            .workplane(offset=PCB_MOUNT_Z + PCB_T)
            .center(fx, fy)
            .polygon(6, 5.77)
            .extrude(M3_STANDOFF_LEN)
        )
        stud = (
            cq.Workplane("XY")
            .workplane(offset=PCB_MOUNT_Z + PCB_T - M3_STUD_LEN)
            .center(fx, fy)
            .circle(1.3)
            .extrude(M3_STUD_LEN)
        )
        screw = (
            cq.Workplane("XY")
            .workplane(offset=chassis_z + 3.0)
            .center(fx, fy)
            .circle(2.6)
            .extrude(1.8)
        )
        part_hw = spacer.union(stud).union(screw)
        brass_hw = part_hw if brass_hw is None else brass_hw.union(part_hw)
        brass_standoffs = spacer.union(stud) if brass_standoffs is None else brass_standoffs.union(spacer).union(stud)

    # Screen #1: 2.0" IPS ST7789 (320x240 Landscape) bolted onto ips_deck (Z=79.4..82.4) + Pentagonal Fresnel + 45-deg Beamsplitter
    mod_ips_pcb = cq.Workplane("XY").workplane(offset=79.4).rect(47.8, 34.6).extrude(1.6)
    mod_ips_screen = cq.Workplane("XY").workplane(offset=81.0).rect(40.8, 30.6).extrude(1.4)
    fresnel_lens = pentagon_extrude(23.3, top_z - 1.3, 0.80)
    s45 = 1.0 / math.sqrt(2.0)
    bs_plane = cq.Plane(origin=(0.0, -0.5, top_z + 18.2), xDir=(1.0, 0.0, 0.0), normal=(0.0, -s45, s45))
    beamsplitter_45 = cq.Workplane(bs_plane).rect(31.0, 40.0).extrude(1.50)

    # Screen #2: 0.96" OLED I2C seated inside oled_cradle behind front +90 deg Visor
    oled_p = facet_plane(90.0, True, R_IN_CAVITY - 0.2)
    mod_oled_pcb = cq.Workplane(oled_p).rect(27.0, 27.0).extrude(-1.6)

    # MAX98357A bolted flat on mid_chassis amp_shelf (Z=35.0..43.0)
    mod_amp_pcb = (
        cq.Workplane("XY")
        .workplane(offset=amp_z)
        .center(amp_cx, amp_cy)
        .transformed(rotate=cq.Vector(0, 0, 18.0))
        .rect(17.5, 18.5)
        .extrude(1.6)
    )
    mod_amp_term = (
        cq.Workplane("XY")
        .workplane(offset=amp_z + 1.6)
        .center(amp_cx + 1.5, amp_cy + 5.0)
        .transformed(rotate=cq.Vector(0, 0, 18.0))
        .rect(8.0, 6.0)
        .extrude(5.8)
    )

    # INMP441 MEMS Mic seated inside mic_grommet_boss behind stealth_mic pinhole
    mic_p = facet_plane(90.0, True, R_IN_CAVITY - MIC_DEPTH)
    mod_inmp441_pcb = cq.Workplane(mic_p).center(*MIC_XY).circle(7.0).extrude(-1.4)
    mod_inmp441_can = (
        cq.Workplane(facet_plane(90.0, True, R_IN_CAVITY - MIC_DEPTH - 1.4)).center(*MIC_XY).circle(2.4).extrude(-1.1)
    )

    # Hall A3144 seated inside hall_pocket on +18 deg inner wall (Viewer's LEFT)
    mod_hall_a3144 = (
        cq.Workplane(facet_plane(18.0, True, R_IN_CAVITY - 0.2))
        .center(0.0, 9.5)
        .rect(4.2, 3.2)
        .extrude(-3.6)
    )

    # 3x Hidden Bottom-Up Vertical M2.5 Screws
    shell_m25_screws = None
    for deg in SNAP_FACET_ANGLES_DEG:
        rad = math.radians(deg)
        sx, sy = r_sc * math.cos(rad), r_sc * math.sin(rad)
        m25_head = (
            cq.Workplane("XY")
            .workplane(offset=M25_SEAT_Z - 1.6)
            .center(sx, sy)
            .circle(2.25)
            .extrude(1.45)
        )
        m25_shank = (
            cq.Workplane("XY")
            .workplane(offset=M25_SEAT_Z - 0.15)
            .center(sx, sy)
            .circle(1.08)
            .extrude(M25_SCREW_LEN + 0.15)
        )
        sc_part = m25_head.union(m25_shank)
        shell_m25_screws = sc_part if shell_m25_screws is None else shell_m25_screws.union(sc_part)
    p_sw_in = pwr_btn_pl.toWorldCoords((-1.4, -3.5, -(PWR_SW_BODY_D0 + PWR_SW_BODY_LEN - 0.1)))
    p_sw_out = pwr_btn_pl.toWorldCoords((1.4, -3.5, -(PWR_SW_BODY_D0 + PWR_SW_BODY_LEN - 0.1)))

    # SS12D00-type slide switch in its pocket under the board: lever down through the floor (shown at
    # "mic on"), pins up. Three thin wires (to J3 pin 5, to the mic's SD pin, to GND) climb behind the battery
    # cover, pass the 1.5 mm gap between the rear edge of the board and the wall, rise behind the J1 connector
    # and the rear rib of the mid-chassis, and join the mic harness there.
    mod_mic_switch = None
    mic_sw_wires = None
    if MIC_SWITCH:
        msx, msy = MIC_SW_XY
        ms_l, ms_w, ms_h = MIC_SW_BODY
        lv_l, lv_w, lv_h = MIC_SW_LEVER
        mod_mic_switch = (
            cq.Workplane("XY").workplane(offset=MIC_SW_SEAT_Z).center(msx, msy).rect(ms_l, ms_w).extrude(ms_h)
            .union(
                cq.Workplane("XY").workplane(offset=MIC_SW_SEAT_Z - lv_h).center(msx + 1.0, msy).rect(lv_l, lv_w).extrude(lv_h)
            )
        )
        pin_z0 = MIC_SW_SEAT_Z + ms_h
        for pin_dx, wx in ((-2.5, msx - 1.1), (0.0, msx), (2.5, msx + 1.1)):
            mod_mic_switch = mod_mic_switch.union(
                cq.Workplane("XY").workplane(offset=pin_z0).center(msx + pin_dx, msy).rect(0.6, 0.4).extrude(3.0)
            )
            for run in (
                [(msx + pin_dx, msy, pin_z0 + 2.7), (wx, -26.0, 14.5), (wx, -31.2, 17.4), (wx, -33.35, 19.5)],
                [(wx, -33.35, 19.5), (wx, -33.90, 20.6), (wx, -34.62, 22.1), (wx, -34.95, 23.3)],
                [(wx, -34.95, 23.3), (wx, -34.4, 26.8), (wx + 0.8, -31.5, 31.0), (wx + 1.6, -29.6, 36.0)],
            ):
                piece = _sweep_cable(run, 0.42)
                mic_sw_wires = piece if mic_sw_wires is None else mic_sw_wires.union(piece)

    # SK6812MINI halo LEDs (missing from the board STEP) as worst-case bodies on the board top
    led_models = None
    for _led_name, (lx, ly), _led_deg, _led_win in HALO_LEDS:
        led_body = (
            cq.Workplane("XY")
            .workplane(offset=PCB_MOUNT_Z + PCB_T)
            .center(lx, ly)
            .rect(LED_BODY[0], LED_BODY[1])
            .extrude(LED_BODY[2])
        )
        led_models = led_body if led_models is None else led_models.union(led_body)

    # Real KiCad 10 USB-C (306 deg) & MicroSD (234 deg) daughterboard STEP models seated in the mid-chassis cradles
    usbc_raw = cq.importers.importStep(USBC_WING_STEP).translate((-100.0, 109.0, 0.0))
    pcb_usbc_wing_wp = cq.Workplane(obj=usbc_raw.val().located(cq.Location(usbc_wing_pl)))

    sd_raw = cq.importers.importStep(SD_WING_STEP).translate((-100.0, 112.0, 0.0))
    pcb_sd_wing_wp = cq.Workplane(obj=sd_raw.val().located(cq.Location(sd_wing_pl)))

    spk_coil_pl = facet_plane(162.0, True, R_IN_CAVITY - 5.8)
    p_spk_r = spk_coil_pl.origin + spk_coil_pl.xDir * 1.5
    p_spk_b = spk_coil_pl.origin - spk_coil_pl.xDir * 1.5

    p_usbc_r = usbc_wing_pl.toWorldCoords((-5.0, 16.8, 7.6))
    p_usbc_b = usbc_wing_pl.toWorldCoords((-3.0, 16.8, 7.6))
    p_usbc_d = usbc_wing_pl.toWorldCoords((1.0, 16.8, 7.6))

    p_sd_r = sd_wing_pl.toWorldCoords((-5.0, 22.2, 7.6))
    p_sd_b = sd_wing_pl.toWorldCoords((-3.0, 22.2, 7.6))
    p_sd_d = sd_wing_pl.toWorldCoords((1.0, 22.2, 7.6))

    # 4d. Guided 3D Cable Harnesses routed through mid_chassis columns & clips (zero floating!)
    # Battery leads (LiPo -> J10). The cell sits under the battery cover and J10 is a top-entry connector, so the
    # leads leave the tray through the rib window + cover notch, run across the top of the cover (under the
    # board), climb through the open board corner next to H1 and plug into J10 from above. This path is part of
    # the collision checks below, so the cover / board / belt are proven to leave it open.
    def _batt_lead(runs: list[list[tuple[float, float, float]]]) -> cq.Workplane:
        lead = None
        for run in runs:
            piece = _sweep_cable(run, 0.55)
            lead = piece if lead is None else lead.union(piece)
        return lead

    batt_lead_red = _batt_lead([
        [(-21.2, -4.0, 10.6), (-23.9, -3.4, 13.6), (-24.3, -2.0, 17.6)],
        [(-24.3, -2.0, 17.6), (-24.6, 9.5, 18.6), (-29.8, 15.4, 18.9), (-36.14, 11.74, 20.0)],
        [(-36.14, 11.74, 20.0), (-36.14, 11.74, 22.3), (-36.14, 11.74, 24.6)],
        [(-36.14, 11.74, 24.6), (-36.4, 4.0, 29.4), (-31.8, -0.6, 30.3), (-28.8, -1.0, 28.8)],
    ])
    batt_lead_black = _batt_lead([
        [(-21.2, 1.0, 10.6), (-23.9, 0.4, 13.6), (-24.3, -0.4, 17.6)],
        [(-24.3, -0.4, 17.6), (-23.2, 10.0, 18.6), (-29.2, 16.8, 18.9), (-37.66, 12.24, 20.0)],
        [(-37.66, 12.24, 20.0), (-37.66, 12.24, 22.3), (-37.66, 12.24, 24.6)],
        [(-37.66, 12.24, 24.6), (-37.7, 5.4, 29.4), (-33.2, 0.9, 30.3), (-30.2, -1.0, 28.8)],
    ])

    # Power Red (+5V/+3V3/VBAT): LiPo -> J10, J2 -> IPS, J8 -> OLED, Amp -> Speaker (162deg), USB-C JST -> J1, SD JST -> J7
    wires_red = (
        batt_lead_red
        .union(_sweep_cable([(-11.5, -18.5, 25.5), (-26.5, 6.0, 56.0), (-20.0, 2.5, 80.5)], 0.50))
        .union(_sweep_cable([(amp_cx + 2.5, amp_cy + 5.0, 41.5), (-16.0, -4.5, 47.0), (-26.5, 6.0, 56.0), (p_spk_r.x, p_spk_r.y, p_spk_r.z)], 0.52))
        .union(_sweep_cable([(p_usbc_r.x, p_usbc_r.y, p_usbc_r.z), (9.0, -29.0, 44.0), (3.5, -29.0, 27.5)], 0.46))
        .union(_sweep_cable([(p_sd_r.x, p_sd_r.y, p_sd_r.z), (-20.0, -25.5, 44.0), (-19.5, -22.0, 27.5)], 0.44))
        .union(_sweep_cable([(p_sw_in.x, p_sw_in.y, p_sw_in.z), (24.5, -6.5, 52.0), (14.0, -24.5, 36.0), (-14.5, -29.0, 25.0)], 0.48))
        .union(_sweep_cable([(p_sw_out.x, p_sw_out.y, p_sw_out.z), (25.5, -7.5, 50.0), (15.0, -25.5, 35.0), (-12.5, -29.0, 25.0)], 0.48))
    )
    # Power Black (GND)
    wires_black = (
        batt_lead_black
        .union(_sweep_cable([(-11.5, -16.0, 25.5), (-25.0, 6.5, 56.0), (-18.5, 3.5, 80.5)], 0.50))
        .union(_sweep_cable([(amp_cx + 1.0, amp_cy + 4.0, 41.5), (-15.0, -6.0, 47.0), (-25.0, 6.5, 56.0), (p_spk_b.x, p_spk_b.y, p_spk_b.z)], 0.52))
        .union(_sweep_cable([(p_usbc_b.x, p_usbc_b.y, p_usbc_b.z), (7.5, -29.0, 44.0), (1.5, -29.0, 27.5)], 0.46))
        .union(_sweep_cable([(p_sd_b.x, p_sd_b.y, p_sd_b.z), (-18.5, -25.5, 44.0), (-17.5, -22.0, 27.5)], 0.44))
    )
    # Signal / SPI / I2C / I2S / USB Data Bundles clipped cleanly to frame
    wires_signal = (
        _sweep_cable([(-11.5, -11.5, 26.0), (-24.0, 5.5, 55.5), (-16.0, 0.0, 80.5)], 0.65)
        .union(_sweep_cable([(2.8, -8.4, 26.0), (11.0, -22.0, 52.0), (0.0, 32.0, 62.0)], 0.55))
        .union(_sweep_cable([(4.5, 1.2, 26.0), (9.0, -8.0, 31.0), (amp_cx - 1.0, amp_cy, 35.5)], 0.60))
        .union(_sweep_cable([(4.5, -3.6, 26.0), (11.0, -23.0, 48.0), (13.0, 28.0, 49.0)], 0.48))
        .union(_sweep_cable([(p_usbc_d.x, p_usbc_d.y, p_usbc_d.z), (5.5, -29.0, 44.0), (-1.5, -29.0, 27.5)], 0.48))
        .union(_sweep_cable([(p_sd_d.x, p_sd_d.y, p_sd_d.z), (-16.5, -25.5, 44.0), (-14.5, -22.0, 27.5)], 0.52))
    )
    if mic_sw_wires is not None:
        wires_signal = wires_signal.union(mic_sw_wires)

    # Top Screen #1: Hollow SLA Clear Resin Pentagonal Crystal Prism Cap (2mm optical walls + internal 45-deg mirror rails)
    prism_outer = pentagon_extrude(23.9, top_z + 0.7, 36.0)
    prism_cavity = pentagon_extrude(21.9, top_z + 0.5, 34.2)
    rail_left_front = cq.Workplane(bs_plane).workplane(offset=-1.80).center(-18.2, 0.0).rect(9.0, 26.0).extrude(1.55)
    rail_left_back = cq.Workplane(bs_plane).workplane(offset=1.75).center(-18.2, 0.0).rect(9.0, 26.0).extrude(1.55)
    rail_right_front = cq.Workplane(bs_plane).workplane(offset=-1.80).center(18.2, 0.0).rect(9.0, 26.0).extrude(1.55)
    rail_right_back = cq.Workplane(bs_plane).workplane(offset=1.75).center(18.2, 0.0).rect(9.0, 26.0).extrude(1.55)
    mirror_rails = (
        rail_left_front.union(rail_left_back)
        .union(rail_right_front)
        .union(rail_right_back)
        .intersect(prism_cavity)
    )
    top_prism = prism_outer.cut(prism_cavity).union(mirror_rails)
    lipo = (
        cq.Workplane("XY")
        .workplane(offset=WALL + 0.3)
        .rect(42.0, 32.0)
        .extrude(10.2)
    )
    lipo_kapton = (
        cq.Workplane("XY")
        .workplane(offset=WALL + 0.25)
        .center(-16.5, 0.0)
        .rect(8.5, 32.2)
        .extrude(10.35)
    )
    pcb_shape = cq.importers.importStep(PCB_STEP).translate((-PENT_CX, PENT_CY, PCB_MOUNT_Z))
    verify_ecad_mcad_fit(base, shell, lipo, pcb_shape, "MainPCB_2L_61fps")
    verify_ecad_mcad_fit(base, shell, lipo, mid_chassis, "MidChassis_vs_ShellBaseLipo")
    # Also ensure mid_chassis and rear wing boards do not intersect PCB or shell/base
    mc_pcb_vol = bbox_intersect_vol(mid_chassis, pcb_shape)
    print(f"[MidChassis_vs_PCB] 3D Collision Volume (mm^3) = {mc_pcb_vol:.4f}", flush=True)
    assert mc_pcb_vol < 0.01, f"mid_chassis intersects PCB ({mc_pcb_vol:.4f} mm^3)"
    verify_ecad_mcad_fit(base, shell, lipo, pcb_usbc_wing_wp, "USBC_Wing_PCB")
    verify_ecad_mcad_fit(base, shell, lipo, pcb_sd_wing_wp, "SD_Wing_PCB")
    for wname, wwp in [("USBC_Wing", pcb_usbc_wing_wp), ("SD_Wing", pcb_sd_wing_wp)]:
        for oname, oshape in [("MidChassis", mid_chassis), ("MainPCB", pcb_shape)]:
            wv = bbox_intersect_vol(wwp, oshape)
            print(f"[{wname}_vs_{oname}] 3D Collision Volume (mm^3) = {wv:.4f}", flush=True)
            assert wv < 0.01, f"{wname} intersects {oname} ({wv:.4f} mm^3)"
    ips_unit = mod_ips_pcb.union(mod_ips_screen)
    for iname, iwp in [("IPS_2in", ips_unit), ("Fresnel", fresnel_lens), ("Prism_Pentagon", top_prism), ("Beamsplitter", beamsplitter_45)]:
        targets = (
            [("Shell", shell), ("MidChassis", mid_chassis), ("OLED", mod_oled_pcb), ("Speaker", mod_speaker_28), ("USBC_Wing", pcb_usbc_wing_wp), ("SD_Wing", pcb_sd_wing_wp)]
            if iname == "IPS_2in"
            else ([("Shell", shell), ("Prism_Pentagon", top_prism)] if iname == "Beamsplitter" else [("Shell", shell)])
        )
        for oname, oshape in targets:
            iv = bbox_intersect_vol(iwp, oshape)
            print(f"[{iname}_vs_{oname}] 3D Collision Volume (mm^3) = {iv:.4f}", flush=True)
            assert iv < 0.01, f"{iname} intersects {oname} ({iv:.4f} mm^3)"
    verify_ecad_mcad_fit(base, shell, lipo, mod_pwr_switch, "PwrSwitch")
    for oname, oshape in [("MainPCB", pcb_shape), ("MidChassis", mid_chassis), ("Keycap", pwr_btn_keycap)]:
        pv = bbox_intersect_vol(mod_pwr_switch, oshape)
        print(f"[PwrSwitch_vs_{oname}] 3D Collision Volume (mm^3) = {pv:.4f}", flush=True)
        assert pv < 0.01, f"PwrSwitch intersects {oname} ({pv:.4f} mm^3)"
    k_sh = bbox_intersect_vol(pwr_btn_keycap, shell)
    print(f"[PwrBtnKeycap_vs_Shell] 3D Collision Volume (mm^3) = {k_sh:.4f}", flush=True)
    assert k_sh < 0.01, f"PwrBtnKeycap intersects Shell ({k_sh:.4f} mm^3)"
    verify_ecad_mcad_fit(base, shell, lipo, shell_m25_screws, "ShellM25Screws")
    for oname, oshape in [("MainPCB", pcb_shape), ("HaloRing", halo_ring)]:
        mv = bbox_intersect_vol(shell_m25_screws, oshape)
        print(f"[ShellM25Screws_vs_{oname}] 3D Collision Volume (mm^3) = {mv:.4f}", flush=True)
        assert mv < 0.01, f"ShellM25Screws intersects {oname} ({mv:.4f} mm^3)"

    # Enclosure additions: halo belt + light tabs, battery cover, mic switch, real standoff stack
    fit_checks = [
        ("HaloBelt", halo_ring, [("Base", base), ("Shell", shell), ("MainPCB", pcb_shape), ("HaloLEDs", led_models),
                                 ("BrassM3", brass_hw), ("MidChassis", mid_chassis)]),
        ("BatteryCover", battery_cover, [("Base", base), ("LiPo", lipo), ("LiPoKapton", lipo_kapton),
                                         ("MainPCB", pcb_shape), ("BrassM3", brass_hw)]),
        ("HaloLEDs", led_models, [("Base", base), ("Shell", shell), ("MainPCB", pcb_shape)]),
        ("BrassM3", brass_hw, [("Base", base), ("Shell", shell), ("MainPCB", pcb_shape)]),
        ("BatteryLeads", batt_lead_red.union(batt_lead_black),
         [("Base", base), ("BatteryCover", battery_cover), ("MainPCB", pcb_shape), ("HaloBelt", halo_ring),
          ("HaloLEDs", led_models), ("BrassM3", brass_hw), ("MidChassis", mid_chassis), ("Shell", shell)]),
    ]
    fit_checks.append(
        ("Amp", mod_amp_pcb.union(mod_amp_term), [("MidChassis", mid_chassis), ("BrassM3", brass_hw), ("MainPCB", pcb_shape),
                                                  ("USBC_Wing", pcb_usbc_wing_wp), ("SD_Wing", pcb_sd_wing_wp),
                                                  ("Shell", shell)])
    )
    if mod_mic_switch is not None:
        fit_checks.append(
            ("MicSwitch", mod_mic_switch, [("Base", base), ("LiPo", lipo), ("LiPoKapton", lipo_kapton),
                                           ("BatteryCover", battery_cover), ("MainPCB", pcb_shape),
                                           ("BrassM3", brass_hw)])
        )
        fit_checks.append(
            ("MicSwitchWires", mic_sw_wires, [("Base", base), ("LiPo", lipo), ("BatteryCover", battery_cover),
                                              ("MainPCB", pcb_shape), ("HaloBelt", halo_ring), ("BrassM3", brass_hw),
                                              ("MidChassis", mid_chassis), ("Shell", shell),
                                              ("BatteryLeads", batt_lead_red.union(batt_lead_black))])
        )
    fit_checks.append(
        ("Mic", mod_inmp441_pcb.union(mod_inmp441_can), [("OLED", mod_oled_pcb), ("Shell", shell),
                                                         ("MidChassis", mid_chassis), ("Speaker", mod_speaker_28)])
    )
    fit_checks.append(("OLED", mod_oled_pcb, [("Shell", shell), ("MidChassis", mid_chassis)]))
    for aname, awp, targets in fit_checks:
        for oname, oshape in targets:
            fv = bbox_intersect_vol(awp, oshape)
            print(f"[{aname}_vs_{oname}] 3D Collision Volume (mm^3) = {fv:.4f}", flush=True)
            assert fv < 0.01, f"{aname} intersects {oname} ({fv:.4f} mm^3)"

    # Assembly direction: the battery cover and the halo belt are lowered straight down onto the base / the
    # populated board, so nothing may catch them on the way (the belt goes on before the mid-chassis).
    for aname, awp, targets, lifts in [
        ("HaloBelt", halo_ring, [("Base", base), ("MainPCB", pcb_shape), ("HaloLEDs", led_models),
                                 ("BrassM3", brass_standoffs)], (0.6, 1.2, 2.4, 5.0, 10.0)),
        ("BatteryCover", battery_cover, [("Base", base), ("LiPo", lipo)], (1.0, 3.0, 6.0, 10.0)),
    ]:
        worst = 0.0
        for lift in lifts:
            raised = awp.translate((0.0, 0.0, lift))
            for oname, oshape in targets:
                lv = bbox_intersect_vol(raised, oshape)
                worst = max(worst, lv)
                assert lv < 0.01, f"{aname} catches on {oname} when lifted {lift} mm ({lv:.4f} mm^3)"
        print(f"[{aname}_lowering] worst overlap over lifts {lifts} mm = {worst:.4f} mm^3", flush=True)

    # The shell, with everything mounted in it, is lowered straight down over the rest (0.5 mm steps up to
    # 60 mm). Only two parts of the shell can catch: whatever stands in from the nominal wall, and the bottom
    # rim, which is the narrowest opening (the lower facets lean outward going up, the upper ones only move
    # away from the parts when the shell is raised).
    shell_riders = [
        ("ShellInside", shell.intersect(cavity)),
        ("ShellRim", shell.intersect(cq.Workplane("XY").workplane(offset=SHELL_Z0 - 1.0).rect(240.0, 240.0).extrude(11.2))),
        # the wall around the USB-C port: the end of the wing board sits in a pocket in it
        ("ShellPort", shell.intersect(
            cq.Workplane(usbc_wing_pl).workplane(offset=-9.0).center(0.0, -1.0).rect(30.0, 9.0).extrude(22.0))),
        ("Speaker", mod_speaker_28.union(mod_speaker_coil)),
        ("OLED", mod_oled_pcb),
        ("Mic", mod_inmp441_pcb.union(mod_inmp441_can)),
        ("Hall", mod_hall_a3144),
        ("PwrSwitch", mod_pwr_switch),
        ("Keycap", pwr_btn_keycap),
    ]
    shell_fixed = [
        ("MidChassis", mid_chassis), ("IPS_2in", ips_unit), ("Amp", mod_amp_pcb.union(mod_amp_term)),
        ("BrassM3", brass_hw), ("MainPCB", pcb_shape), ("HaloLEDs", led_models), ("Base", base),
        ("HaloBelt", halo_ring), ("BatteryCover", battery_cover), ("USBC_Wing", pcb_usbc_wing_wp),
        ("SD_Wing", pcb_sd_wing_wp),
    ]
    shell_lifts = [0.5 * k for k in range(1, 121)]
    sl_worst, sl_where = lowering_overlap(shell_riders, shell_fixed, shell_lifts)
    print(
        f"[Shell_lowering] worst overlap over {len(shell_lifts)} lifts (0.5..60 mm, 0.5 mm steps) = "
        f"{sl_worst:.4f} mm^3 ({sl_where})",
        flush=True,
    )
    assert sl_worst < 0.001, f"the shell catches while it is lowered: {sl_where} ({sl_worst:.4f} mm^3)"

    # Clearances worth reading in the log
    pcb_bb = pcb_shape.val().BoundingBox()
    led_top_z = PCB_MOUNT_Z + PCB_T + LED_BODY[2]
    print(
        f"[Clearance] LED top (worst case) {led_top_z:.2f} -> light tab underside {HALO_TAB_Z0:.2f}: "
        f"{HALO_TAB_Z0 - led_top_z:.2f} mm | battery top {WALL + 0.3 + 10.2:.2f} -> cover {BATT_COVER_Z0:.2f}: "
        f"{BATT_COVER_Z0 - (WALL + 0.3 + 10.2):.2f} mm | cover top {BATT_COVER_Z0 + BATT_COVER_T:.2f} -> lowest pin tail "
        f"{pcb_bb.zmin:.2f}: {pcb_bb.zmin - (BATT_COVER_Z0 + BATT_COVER_T):.2f} mm | standoff body "
        f"{PCB_MOUNT_Z + PCB_T:.2f}..{PCB_MOUNT_Z + PCB_T + M3_STANDOFF_LEN:.2f} = mid-chassis feet {chassis_z:.2f}",
        flush=True,
    )
    assert abs(PCB_MOUNT_Z + PCB_T + M3_STANDOFF_LEN - chassis_z) < 1e-6, "M3 standoff stack does not close"
    assert HALO_TAB_Z0 - led_top_z >= 0.25, "light tabs sit too close to the LEDs"
    assert pcb_bb.zmin - (BATT_COVER_Z0 + BATT_COVER_T) >= 1.5, "battery cover too close to the pin tails"

    # Export mid_chassis + SLA Clear Resin prism cap + 2mm Laser DXF (mirror 45-deg + 5 acrylic panels + lid)
    mid_step = os.path.join(EXPORT_DIR, "holocore_mid_chassis.STEP")
    mid_stl = os.path.join(EXPORT_DIR, "holocore_mid_chassis.STL")
    prism_step = os.path.join(EXPORT_DIR, "holocore_prism_cap.STEP")
    prism_stl = os.path.join(EXPORT_DIR, "holocore_prism_cap.STL")
    prism_dxf = os.path.join(EXPORT_DIR, "holocore_prism_laser_2mm.DXF")
    cq.exporters.export(mid_chassis, mid_step)
    cq.exporters.export(mid_chassis, mid_stl)
    cq.exporters.export(top_prism, prism_step)
    cq.exporters.export(top_prism, prism_stl)

    side_w = 2.0 * 23.9 * math.tan(math.radians(36.0))
    dxf_shapes = [cq.Workplane("XY").rect(31.0, 40.0).val()]
    for si in range(5):
        dxf_shapes.append(cq.Workplane("XY").center(50.0 + si * 40.0, 0.0).rect(side_w, 36.0).val())
    lid_pts = pentagon_pts(23.9)
    dxf_shapes.append(
        cq.Workplane("XY").center(265.0, 0.0).polyline([(px, py) for px, py in lid_pts]).close().val()
    )
    cq.exporters.export(cq.Workplane(obj=cq.Compound.makeCompound(dxf_shapes)), prism_dxf, exportType="DXF")

    # Also re-export shell (now including Origami Crystal Web + Crisscross Speaker)
    cq.exporters.export(shell, shell_step)
    cq.exporters.export(shell, shell_stl)

    blender_dir = str(_scratch_root() / "blender_parts")
    os.makedirs(blender_dir, exist_ok=True)
    blender_exports = {
        "shell": shell,
        "base": base,
        "halo": halo_ring,
        "crown_cyan": crown_accent,
        "visor_trim": visor_orange_hairline,
        "visor_glass": visor_obsidian_glass,
        "wings": cq.Compound.makeCompound([b.val() for n, b, _ in accent_parts if n.startswith("accent_wing") or n == "pwr_btn_keycap_orange"]),
        "prism": top_prism,
        "beamsplitter": beamsplitter_45,
        "fresnel_lens": fresnel_lens,
        "mid_chassis": mid_chassis,
        "brass_hw": brass_hw,
        "shell_m25_screws": shell_m25_screws,
        "mod_pwr_switch": mod_pwr_switch,
        "lipo": lipo,
        "lipo_kapton": lipo_kapton,
        "mod_ips_pcb": mod_ips_pcb,
        "mod_ips_screen": mod_ips_screen,
        "mod_oled_pcb": mod_oled_pcb,
        "mod_speaker": mod_speaker_28,
        "mod_speaker_coil": mod_speaker_coil,
        "mod_amp_pcb": mod_amp_pcb,
        "mod_amp_term": mod_amp_term,
        "mod_mic_pcb": mod_inmp441_pcb,
        "mod_mic_can": mod_inmp441_can,
        "mod_hall": mod_hall_a3144,
        "pcb_usbc_wing": pcb_usbc_wing_wp,
        "pcb_sd_wing": pcb_sd_wing_wp,
        "wires_red": wires_red,
        "wires_black": wires_black,
        "wires_signal": wires_signal,
        "battery_cover": battery_cover,
    }
    if mod_mic_switch is not None:
        blender_exports["mod_mic_switch"] = mod_mic_switch
    for bname, bwp in blender_exports.items():
        cq.exporters.export(bwp, os.path.join(blender_dir, f"{bname}.stl"), tolerance=0.04, angularTolerance=0.12)

    def build_assy(pcb_wp: cq.Workplane, pcb_node_name: str, assy_name: str) -> cq.Assembly:
        assy = cq.Assembly(name=assy_name)
        assy.add(base, name="holocore_base_gunmetal", color=cq.Color(0.10, 0.13, 0.19, 1.0))
        assy.add(halo_ring, name="holocore_halo_ring_cyan", color=cq.Color(0.22, 0.74, 0.97, 0.82))
        assy.add(shell, name="holocore_shell_ceramic", color=cq.Color(0.93, 0.95, 0.97, 1.0))
        for pname, pshape, (cr, cg, cb, ca) in accent_parts:
            assy.add(pshape, name=pname, color=cq.Color(cr, cg, cb, ca))
        assy.add(visor_obsidian_glass, name="screen2_front_oled_visor", color=cq.Color(0.03, 0.05, 0.09, 0.95))
        assy.add(top_prism, name="screen1_top_hologram_prism", color=cq.Color(0.22, 0.82, 0.98, 0.38))
        assy.add(beamsplitter_45, name="optical_beamsplitter_45deg", color=cq.Color(0.55, 0.90, 1.0, 0.35))
        assy.add(fresnel_lens, name="optical_fresnel_lens_1p3x", color=cq.Color(0.70, 0.94, 1.0, 0.28))
        assy.add(lipo, name="lipo_battery_3v7", color=cq.Color(0.75, 0.78, 0.82, 1.0))
        assy.add(lipo_kapton, name="lipo_kapton_amber", color=cq.Color(0.85, 0.52, 0.08, 1.0))
        assy.add(battery_cover, name="holocore_battery_cover", color=cq.Color(0.20, 0.22, 0.27, 1.0))
        assy.add(led_models, name="halo_leds_sk6812mini", color=cq.Color(0.95, 0.97, 1.0, 1.0))
        if mod_mic_switch is not None:
            assy.add(mod_mic_switch, name="mod_mic_mute_switch_ss12d00", color=cq.Color(0.12, 0.14, 0.16, 1.0))
        assy.add(pcb_wp, name=pcb_node_name)
        assy.add(brass_hw, name="brass_m3_spacers_screws", color=cq.Color(0.88, 0.70, 0.22, 1.0))
        assy.add(shell_m25_screws, name="shell_m25_screws", color=cq.Color(0.18, 0.20, 0.24, 1.0))
        assy.add(mod_pwr_switch, name="mod_pwr_switch_8x8_latch", color=cq.Color(0.12, 0.14, 0.16, 1.0))
        assy.add(mid_chassis, name="holocore_mid_chassis_mjf", color=cq.Color(0.16, 0.18, 0.22, 1.0))
        assy.add(mod_ips_pcb, name="mod_ips_13_pcb", color=cq.Color(0.06, 0.32, 0.18, 1.0))
        assy.add(mod_ips_screen, name="mod_ips_13_screen", color=cq.Color(0.12, 0.82, 0.98, 1.0))
        assy.add(mod_oled_pcb, name="mod_oled_096_pcb", color=cq.Color(0.08, 0.28, 0.75, 1.0))
        assy.add(mod_speaker_28, name="mod_speaker_28mm", color=cq.Color(0.12, 0.14, 0.18, 1.0))
        assy.add(mod_speaker_coil, name="mod_speaker_coil", color=cq.Color(0.84, 0.45, 0.18, 1.0))
        assy.add(mod_amp_pcb, name="mod_max98357a_pcb", color=cq.Color(0.45, 0.16, 0.68, 1.0))
        assy.add(mod_amp_term, name="mod_max98357a_term", color=cq.Color(0.10, 0.62, 0.26, 1.0))
        assy.add(mod_inmp441_pcb, name="mod_inmp441_pcb", color=cq.Color(0.08, 0.32, 0.78, 1.0))
        assy.add(mod_inmp441_can, name="mod_inmp441_can", color=cq.Color(0.80, 0.82, 0.86, 1.0))
        assy.add(mod_hall_a3144, name="mod_hall_a3144", color=cq.Color(0.08, 0.09, 0.12, 1.0))
        assy.add(pcb_usbc_wing_wp, name="pcb_usbc_wing_kicad")
        assy.add(pcb_sd_wing_wp, name="pcb_sd_wing_kicad")
        assy.add(wires_red, name="wires_power_red", color=cq.Color(0.85, 0.12, 0.12, 1.0))
        assy.add(wires_black, name="wires_gnd_black", color=cq.Color(0.10, 0.10, 0.12, 1.0))
        assy.add(wires_signal, name="wires_data_ribbon", color=cq.Color(0.08, 0.72, 0.90, 1.0))
        return assy

    assy_step = os.path.join(EXPORT_DIR, "holocore_assembly.STEP")
    build_assy(pcb_shape, "pentagon_pcb_2layer_61fps_emi", "AI_HoloCore_DualScreen_AeroCore_2L").save(assy_step, "STEP")

    preview_png = os.path.join(EXPORT_DIR, "holocore_cad_preview.png")
    extra_fit = [
        ("fit_halo", halo_ring, (0.22, 0.74, 0.97, 0.80)),
        ("fit_cover", battery_cover, (0.95, 0.62, 0.15, 0.90)),
        ("fit_leds", led_models, (1.0, 1.0, 1.0, 1.0)),
    ]
    extra_ext: list[tuple[str, cq.Workplane, tuple[float, float, float, float]]] = []
    if mod_mic_switch is not None:
        extra_fit.append(("fit_mic_switch", mod_mic_switch, (0.98, 0.45, 0.09, 1.0)))
    render_cad_preview(
        base, halo_ring, shell, accent_parts, visor_obsidian_glass, top_prism, lipo, pcb_shape, preview_png,
        extra_ext=extra_ext, extra_fit=extra_fit,
    )

    # Second picture: what changed on the outside (rear) and how the waist stack goes together
    views_png = os.path.join(EXPORT_DIR, "holocore_enclosure_views.png")

    def _lift(wp: cq.Workplane, dz: float) -> cq.Workplane:
        return wp.translate((0.0, 0.0, dz))

    rear_items: list[PartPaint] = [
        ("rear_base", base, (0.16, 0.19, 0.25, 1.0)),
        ("rear_halo", halo_ring, (0.22, 0.74, 0.97, 1.0)),
        ("rear_shell", shell, (0.93, 0.95, 0.97, 1.0)),
        *[(f"rear_{n}", wp, rgba) for n, wp, rgba in accent_parts],
        ("rear_prism", top_prism, (0.22, 0.82, 0.98, 0.35)),
    ]
    stack_items: list[PartPaint] = [
        ("stack_base", base, (0.16, 0.19, 0.25, 1.0)),
        ("stack_lipo", lipo, (0.78, 0.81, 0.86, 1.0)),
        ("stack_cover", _lift(battery_cover, 14.0), (0.95, 0.62, 0.15, 1.0)),
        ("stack_pcb", _lift(pcb_shape, 30.0), (0.10, 0.42, 0.24, 1.0)),
        ("stack_brass", _lift(brass_standoffs, 30.0), (0.85, 0.68, 0.25, 1.0)),
        ("stack_leds", _lift(led_models, 30.0), (1.0, 1.0, 1.0, 1.0)),
        ("stack_halo", _lift(halo_ring, 46.0), (0.22, 0.74, 0.97, 1.0)),
        ("stack_mid", _lift(mid_chassis, 60.0), (0.30, 0.34, 0.42, 1.0)),
        ("stack_ips", _lift(ips_unit, 60.0), (0.12, 0.82, 0.98, 1.0)),
        ("stack_usbc", _lift(pcb_usbc_wing_wp, 60.0), (0.10, 0.42, 0.24, 1.0)),
        ("stack_sd", _lift(pcb_sd_wing_wp, 60.0), (0.10, 0.42, 0.24, 1.0)),
        ("stack_shell", _lift(shell, 108.0), (0.93, 0.95, 0.97, 1.0)),
    ]
    bottom_items: list[PartPaint] = [
        ("bottom_base", base, (0.30, 0.34, 0.42, 1.0)),
        ("bottom_halo", halo_ring, (0.22, 0.74, 0.97, 1.0)),
        ("bottom_shell", shell, (0.93, 0.95, 0.97, 1.0)),
    ]
    if mod_mic_switch is not None:
        stack_items.append(("stack_mic_switch", mod_mic_switch, (0.98, 0.45, 0.09, 1.0)))
        bottom_items.append(("bottom_mic_switch", mod_mic_switch, (0.98, 0.45, 0.09, 1.0)))
    render_enclosure_views(rear_items, stack_items, bottom_items, views_png)

    for path in (shell_step, shell_stl, base_step, base_stl, halo_step, halo_stl, cover_step, cover_stl, acc_step, acc_stl, mid_step, mid_stl, prism_step, prism_stl, prism_dxf, assy_step, preview_png, views_png):
        sz = os.path.getsize(path)
        print(f"Exported {os.path.basename(path):30s} -> {sz:,} bytes")


if __name__ == "__main__":
    main()
