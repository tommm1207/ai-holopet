"""3D assembly for looking at: the main board with a model of every module laid out around it. KiCad only.

    "%LOCALAPPDATA%\\Programs\\KiCad\\10.0\\bin\\python.exe" hardware\\pcb\\build_module_assembly.py

Writes ai_holopet_modules.STEP (with the board), ai_holopet_modules_no_board.STEP (parts only, the "hologram" look), a
picture of each, and one STEP per module in modules_3d/. The KiCad boards are only read: all work is done on copies.

In the device the modules are wired to J1..J10 and sit in the enclosure (hardware/cad); here they lie flat beside the
board. Module outlines follow the sizes in the shopping list; what is on them is typical, not measured.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pcbnew
from pcbnew import FromMM, VECTOR2I

from hw_paths import FP_ROOT, HARDWARE_DIR, KICAD_CLI, KICAD_ROOT, PCB_DIR

LIB_3D = KICAD_ROOT / "share" / "kicad" / "3dmodels"
OUT_DIR = PCB_DIR / "modules_3d"
C = 100.0  # every module is drawn around (100, 100) and exported with that point as its origin
Color = tuple[float, float, float]
BLACK, SILVER, GOLD = (0.05, 0.05, 0.06), (0.76, 0.78, 0.81), (0.85, 0.65, 0.20)


# ---------------------------------------------------------------------------
# Plain solids (glass, cell, speaker): a small STEP writer for prisms and cylinders
# ---------------------------------------------------------------------------
class Solids:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.items: list[tuple[int, Color]] = []

    def _e(self, text: str) -> int:
        self.lines.append(text)
        return len(self.lines)

    def _pt(self, p: tuple[float, ...]) -> int:
        return self._e("CARTESIAN_POINT('',(%.6f,%.6f,%.6f))" % p)

    def _dir(self, d: tuple[float, ...]) -> int:
        return self._e("DIRECTION('',(%.9f,%.9f,%.9f))" % d)

    def _axis(self, p: tuple[float, ...], z: tuple[float, ...], x: tuple[float, ...]) -> int:
        return self._e(f"AXIS2_PLACEMENT_3D('',#{self._pt(p)},#{self._dir(z)},#{self._dir(x)})")

    def _plane(self, p: tuple[float, ...], normal: tuple[float, ...], x: tuple[float, ...] = (1.0, 0.0, 0.0)) -> int:
        return self._e(f"PLANE('',#{self._axis(p, normal, x)})")

    def _vertex(self, p: tuple[float, ...]) -> tuple[int, tuple[float, ...]]:
        return self._e(f"VERTEX_POINT('',#{self._pt(p)})"), p

    def _line(self, a: tuple[int, tuple[float, ...]], b: tuple[int, tuple[float, ...]]) -> int:
        d = [q - p for p, q in zip(a[1], b[1])]
        n = math.sqrt(sum(v * v for v in d))
        direction = self._dir(tuple(v / n for v in d))
        vec = self._e(f"VECTOR('',#{direction},1.)")
        line = self._e(f"LINE('',#{self._pt(a[1])},#{vec})")
        return self._e(f"EDGE_CURVE('',#{a[0]},#{b[0]},#{line},.T.)")

    def _face(self, surface: int, loop: list[tuple[int, bool]]) -> int:
        edges = [self._e(f"ORIENTED_EDGE('',*,*,#{e},{'.T.' if forward else '.F.'})") for e, forward in loop]
        ring = self._e(f"EDGE_LOOP('',({self._refs(edges)}))")
        bound = self._e(f"FACE_OUTER_BOUND('',#{ring},.T.)")
        return self._e(f"ADVANCED_FACE('',(#{bound}),#{surface},.T.)")

    @staticmethod
    def _refs(ids: list[int]) -> str:
        return ",".join(f"#{i}" for i in ids)

    def _solid(self, name: str, faces: list[int], color: Color) -> None:
        shell = self._e(f"CLOSED_SHELL('',({self._refs(faces)}))")
        self.items.append((self._e(f"MANIFOLD_SOLID_BREP('{name}',#{shell})"), color))

    def prism(self, name: str, pts: list[tuple[float, float]], z0: float, z1: float, color: Color) -> Solids:
        """`pts` counter-clockwise, seen from above."""
        n = len(pts)
        low, high = [self._vertex((*p, z0)) for p in pts], [self._vertex((*p, z1)) for p in pts]
        bottom = [self._line(low[i], low[(i + 1) % n]) for i in range(n)]
        top = [self._line(high[i], high[(i + 1) % n]) for i in range(n)]
        up = [self._line(low[i], high[i]) for i in range(n)]
        faces = []
        for i in range(n):
            j = (i + 1) % n
            dx, dy = pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]
            length = math.hypot(dx, dy)
            plane = self._plane((*pts[i], z0), (dy / length, -dx / length, 0.0), (dx / length, dy / length, 0.0))
            faces.append(self._face(plane, [(bottom[i], True), (up[j], True), (top[i], False), (up[i], False)]))
        plane = self._plane((*pts[0], z0), (0.0, 0.0, -1.0))
        faces.append(self._face(plane, [(e, False) for e in reversed(bottom)]))
        plane = self._plane((*pts[0], z1), (0.0, 0.0, 1.0))
        faces.append(self._face(plane, [(e, True) for e in top]))
        self._solid(name, faces, color)
        return self

    def box(self, name: str, x: float, y: float, w: float, h: float, z0: float, z1: float, color: Color, cut: float = 0.0) -> Solids:
        """Centre (x, y); `cut` bevels the four upright corners."""
        a, b = w / 2, h / 2
        if cut:
            pts = [(a - cut, -b), (a, -b + cut), (a, b - cut), (a - cut, b), (-a + cut, b), (-a, b - cut), (-a, -b + cut), (-a + cut, -b)]
        else:
            pts = [(a, -b), (a, b), (-a, b), (-a, -b)]
        return self.prism(name, [(x + px, y + py) for px, py in pts], z0, z1, color)

    def disc(self, name: str, x: float, y: float, r: float, z0: float, z1: float, color: Color) -> Solids:
        low, high = self._vertex((x + r, y, z0)), self._vertex((x + r, y, z1))
        up, ref = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)
        rings = []
        for v, z in ((low, z0), (high, z1)):
            circle = self._e(f"CIRCLE('',#{self._axis((x, y, z), up, ref)},{r:.6f})")
            rings.append(self._e(f"EDGE_CURVE('',#{v[0]},#{v[0]},#{circle},.T.)"))
        seam = self._line(low, high)
        side = self._e(f"CYLINDRICAL_SURFACE('',#{self._axis((x, y, z0), up, ref)},{r:.6f})")
        faces = [self._face(side, [(rings[0], True), (seam, True), (rings[1], False), (seam, False)])]
        faces.append(self._face(self._plane((x, y, z0), (0.0, 0.0, -1.0)), [(rings[0], False)]))
        faces.append(self._face(self._plane((x, y, z1), up), [(rings[1], True)]))
        self._solid(name, faces, color)
        return self

    def save(self, path: Path) -> Path:
        name, e = path.stem, self._e
        mm = e("(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))")
        rad = e("(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))")
        sr = e("(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT())")
        tol = e(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-05),#{mm},'distance_accuracy_value','')")
        ctx = e(f"(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{tol})) "
                f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{mm},#{rad},#{sr})) REPRESENTATION_CONTEXT('',''))")
        styled = []
        for solid, rgb in self.items:
            col = e("COLOUR_RGB('',%.4f,%.4f,%.4f)" % rgb)
            col = e(f"FILL_AREA_STYLE_COLOUR('',#{col})")
            col = e(f"FILL_AREA_STYLE('',(#{col}))")
            col = e(f"SURFACE_STYLE_FILL_AREA(#{col})")
            col = e(f"SURFACE_SIDE_STYLE('',(#{col}))")
            col = e(f"SURFACE_STYLE_USAGE(.BOTH.,#{col})")
            col = e(f"PRESENTATION_STYLE_ASSIGNMENT((#{col}))")
            styled.append(e(f"STYLED_ITEM('color',(#{col}),#{solid})"))
        e(f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({self._refs(styled)}),#{ctx})")
        origin = self._axis((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        rep = e(f"ADVANCED_BREP_SHAPE_REPRESENTATION('',({self._refs([origin] + [s for s, _c in self.items])}),#{ctx})")
        app = e("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
        e(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{app})")
        prod_ctx = e(f"PRODUCT_CONTEXT('',#{app},'mechanical')")
        prod = e(f"PRODUCT('{name}','{name}','',(#{prod_ctx}))")
        e(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,(#{prod}))")
        form = e(f"PRODUCT_DEFINITION_FORMATION('','',#{prod})")
        def_ctx = e(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{app},'design')")
        definition = e(f"PRODUCT_DEFINITION('design','',#{form},#{def_ctx})")
        shape = e(f"PRODUCT_DEFINITION_SHAPE('','',#{definition})")
        e(f"SHAPE_DEFINITION_REPRESENTATION(#{shape},#{rep})")
        body = "\n".join(f"#{i}={line};" for i, line in enumerate(self.lines, 1))
        path.write_text(
            "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('module solids'),'2;1');\n"
            f"FILE_NAME('{name}','2026-01-01T00:00:00',(''),(''),'build_module_assembly','','');\n"
            "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n"
            f"{body}\nENDSEC;\nEND-ISO-10303-21;\n", encoding="ascii")
        return path


# ---------------------------------------------------------------------------
# Module boards: drawn with pcbnew, so pads, print and parts come from the KiCad libraries
# ---------------------------------------------------------------------------
def _at(x: float, y: float) -> VECTOR2I:
    return VECTOR2I(FromMM(C + x), FromMM(C + y))


def add_model(fp: pcbnew.FOOTPRINT, path: Path, z: float = 0.0, turn: float = 0.0) -> None:
    model = pcbnew.FP_3DMODEL()
    model.m_Filename = str(path).replace("\\", "/")
    model.m_Offset = pcbnew.VECTOR3D(0.0, 0.0, z)
    model.m_Rotation = pcbnew.VECTOR3D(0.0, 0.0, turn)
    fp.Add3DModel(model)


class ModuleBoard:
    """x to the right, y down (as in KiCad), origin in the middle of the module."""

    def __init__(self, name: str, mask: str, work: Path) -> None:
        self.name, self.mask, self.path = name, mask, work / f"{name}.kicad_pcb"
        self.board = pcbnew.NewBoard(str(self.path))
        self.count = 0

    def outline(self, w: float, h: float, radius: float = 1.0) -> None:
        shape = pcbnew.PCB_SHAPE(self.board, pcbnew.SHAPE_T_RECT)
        shape.SetStart(_at(-w / 2, -h / 2))
        shape.SetEnd(_at(w / 2, h / 2))
        shape.SetCornerRadius(FromMM(radius))
        self._edge(shape)

    def circle(self, x: float, y: float, r: float) -> None:
        shape = pcbnew.PCB_SHAPE(self.board, pcbnew.SHAPE_T_CIRCLE)
        shape.SetCenter(_at(x, y))
        shape.SetEnd(_at(x + r, y))
        self._edge(shape)

    def _edge(self, shape: pcbnew.PCB_SHAPE) -> None:
        shape.SetLayer(pcbnew.Edge_Cuts)
        shape.SetWidth(FromMM(0.05))
        self.board.Add(shape)

    def part(self, lib: str, name: str, x: float, y: float, turn: float = 0.0) -> None:
        fp = pcbnew.FootprintLoad(str(Path(FP_ROOT) / f"{lib}.pretty"), name)
        if fp is None:
            raise RuntimeError(f"KiCad footprint not found: {lib}:{name}")
        self.count += 1
        fp.SetReference(f"X{self.count}")
        fp.SetPosition(_at(x, y))
        fp.SetOrientationDegrees(turn)
        for item in list(fp.GraphicalItems()):
            if item.GetLayer() == pcbnew.F_SilkS:
                item.SetLayer(pcbnew.User_9)  # keep the library print off the small boards
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)
        self.board.Add(fp)

    def pins(self, count: int, x: float, y: float, turn: float) -> None:
        """A 2.54 mm pin header centred on (x, y): turn 90 = along x (pin 1 left), 0 = along y (pin 1 on top)."""
        half = (count - 1) * 1.27
        self.part("Connector_PinHeader_2.54mm", f"PinHeader_1x{count:02d}_P2.54mm_Vertical",
                  x - half if turn else x, y if turn else y - half, turn)

    def text(self, text: str, x: float, y: float, size: float = 0.8, turn: float = 0.0) -> None:
        item = pcbnew.PCB_TEXT(self.board)
        item.SetText(text)
        item.SetPosition(_at(x, y))
        item.SetLayer(pcbnew.F_SilkS)
        item.SetTextSize(VECTOR2I(FromMM(size), FromMM(size)))
        item.SetTextThickness(FromMM(size * 0.16))
        item.SetTextAngleDegrees(turn)
        self.board.Add(item)

    def solids(self, solids: Solids, work: Path) -> None:
        fp = pcbnew.FOOTPRINT(self.board)
        fp.SetReference("BODY")
        fp.Reference().SetVisible(False)
        fp.SetPosition(_at(0, 0))
        add_model(fp, solids.save(work / f"{self.name}_body.step"))
        self.board.Add(fp)

    def save(self) -> Path:
        pcbnew.SaveBoard(str(self.path), self.board)
        # pcbnew does not expose the stackup to Python: write it into the file. It gives the board its colour.
        stack = (f'(stackup (layer "F.SilkS" (type "Top Silk Screen") (color "White")) (layer "F.Mask" (type "Top Solder Mask") (color "{self.mask}") (thickness 0.01))'
                 ' (layer "F.Cu" (type "copper") (thickness 0.035))'
                 f' (layer "dielectric 1" (type "core") (color "{self.mask}") (thickness 1.51) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))'
                 f' (layer "B.Cu" (type "copper") (thickness 0.035)) (layer "B.Mask" (type "Bottom Solder Mask") (color "{self.mask}") (thickness 0.01)))')
        text, hits = re.subn(r"\(setup\b", lambda m: m.group() + " " + stack, self.path.read_text(encoding="utf-8"), count=1)
        if hits != 1:
            raise RuntimeError(f"{self.path}: no (setup) section")
        self.path.write_text(text, encoding="utf-8")
        return self.path


def run_cli(*args: str) -> str:
    res = subprocess.run([KICAD_CLI, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    log = res.stdout + res.stderr
    if res.returncode != 0 or re.search(r"could not (?:add|find|load)|cannot (?:add|find|load)|not found|failed", log, re.IGNORECASE):
        raise RuntimeError(f"kicad-cli {' '.join(args[:3])}: {log[-1500:]}")
    return log


def export_step(board: Path, out: Path, *options: str) -> Path:
    # kicad-cli first writes a file with a fixed name into the output folder: exports that run side by side need a
    # folder each, or they mix up their files.
    with tempfile.TemporaryDirectory(prefix="holopet_step_") as folder:
        result = Path(folder) / out.name
        run_cli("pcb", "export", "step", "--force", "--subst-models", *options, "--output", str(result), str(board))
        shutil.move(str(result), str(out))
    return out


# ---------------------------------------------------------------------------
# The modules
# ---------------------------------------------------------------------------
def build_modules(work: Path) -> dict[str, Path]:
    R, CAP = ("Resistor_SMD", "R_0603_1608Metric"), ("Capacitor_SMD", "C_0603_1608Metric")
    out: dict[str, Path] = {}
    boards: dict[str, tuple[Path, str]] = {}  # name -> (board file, its origin)

    amp = ModuleBoard("MAX98357A", "#4B1F7A", work)
    amp.outline(17.5, 18.5)
    amp.pins(7, 0, 7.6, 90)
    for i, label in enumerate(("LRC", "BCK", "DIN", "GAIN", "SD", "GND", "VIN")):
        amp.text(label, (i - 3) * 2.54, 4.6, 0.75, 90)
    amp.part("Package_DFN_QFN", "QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm", 0, 0.6)
    amp.part("TerminalBlock_Phoenix", "TerminalBlock_Phoenix_PT-1,5-2-3.5-H_1x02_P3.50mm_Horizontal", 1.75, -5.4, 180)
    for (lib, name), x, y in ((CAP, -5, 0.4), (CAP, -5, 2.2), (R, 5, 0.4), (R, 5, 2.2)):
        amp.part(lib, name, x, y)
    boards["MAX98357A"] = (amp.save(), f"{C}x{C}mm")

    mic = ModuleBoard("INMP441", "#101820", work)
    mic.circle(0, 0, 7.0)
    mic.pins(3, 0, -4.9, 90)
    mic.pins(3, 0, 4.9, 90)
    mic.part("Sensor_Audio", "ST_HLGA-6_3.76x4.72mm_P1.65mm", 0, 0, 90)
    mic.part("Capacitor_SMD", "C_0402_1005Metric", 4.6, 0, 90)
    mic.part("Resistor_SMD", "R_0402_1005Metric", -4.6, 0, 90)
    boards["INMP441"] = (mic.save(), f"{C}x{C}mm")

    oled = ModuleBoard("OLED_0.96", "#123A8C", work)
    oled.outline(27.0, 27.0)
    for x in (-11.5, 11.5):
        for y in (-11.5, 11.5):
            oled.circle(x, y, 1.1)
    oled.pins(4, 0, -11.8, 90)
    for i, label in enumerate(("GND", "VCC", "SCL", "SDA")):
        oled.text(label, (i - 1.5) * 2.54, -9.6, 0.7)
    glass = Solids().box("glass", 0, 0.4, 26.4, 17.6, 1.6, 3.0, (0.07, 0.08, 0.10))
    glass.box("active_area", 0, 1.4, 21.7, 10.9, 3.0, 3.04, (0.02, 0.30, 0.42)).box("flex", 0, -11.0, 12.0, 3.0, 1.6, 1.8, (0.60, 0.36, 0.08))
    oled.solids(glass, work)
    boards["OLED_0.96"] = (oled.save(), f"{C}x{C}mm")

    ips = ModuleBoard("IPS_2.0_ST7789", "#101820", work)
    ips.outline(47.8, 34.6)
    ips.pins(8, -22.0, 0, 0)
    for y in (-14.8, 14.8):
        ips.circle(-21.6, y, 1.1)
    lcd = Solids().box("frame", 2.0, 0, 42.8, 33.2, 1.6, 3.4, (0.80, 0.82, 0.84), 0.6)
    lcd.box("glass", 2.0, 0, 42.2, 32.4, 3.4, 3.9, (0.03, 0.03, 0.04)).box("active_area", 2.4, 0, 40.8, 30.6, 3.9, 3.94, (0.04, 0.12, 0.22))
    ips.solids(lcd, work)
    boards["IPS_2.0_ST7789"] = (ips.save(), f"{C}x{C}mm")

    speaker = Solids().disc("magnet", 0, 0, 8.5, 0.0, 2.6, SILVER).disc("basket", 0, 0, 14.0, 2.6, 4.2, BLACK)
    speaker.disc("surround", 0, 0, 12.8, 4.2, 4.9, (0.16, 0.16, 0.18)).disc("cone", 0, 0, 10.2, 4.9, 5.2, (0.30, 0.30, 0.33))
    speaker.disc("cap", 0, 0, 5.0, 5.2, 6.0, (0.55, 0.56, 0.60))
    out["LOA_28mm"] = speaker.save(OUT_DIR / "LOA_28mm.step")

    cell = Solids().box("cell", 0, 0, 30.0, 40.0, 0.0, 10.0, SILVER, 1.2).box("tape", 0, -18.2, 30.3, 4.4, -0.1, 10.1, GOLD, 1.2)
    cell.box("label", 0, 2.0, 22.0, 24.0, 10.0, 10.04, (0.16, 0.34, 0.60))
    out["PIN_LIPO_103040"] = cell.save(OUT_DIR / "PIN_LIPO_103040.step")

    for key, folder, stem in (("BO_THE_NHO", "pcb_sd_wing", "tommm_sd_wing"), ("BO_USB_C", "pcb_usbc_wing", "tommm_usbc_wing")):
        copy = work / f"{key}.kicad_pcb"
        shutil.copyfile(HARDWARE_DIR / folder / f"{stem}.kicad_pcb", copy)
        boards[key] = (copy, f"{C}x99mm")  # the middle of both wing boards
    with ThreadPoolExecutor() as pool:
        done = pool.map(lambda job: export_step(job[1][0], OUT_DIR / f"{job[0]}.step", "--user-origin", job[1][1], "--include-pads",
                                                "--include-silkscreen"), boards.items())
        out.update(zip(boards, done))

    # The KiCad library has the footprint of the halo LEDs (SK6812MINI 3535) but no 3D model for it.
    led = Solids().box("led_body", 0, 0, 3.5, 3.5, 0.0, 1.9, (0.93, 0.93, 0.90), 0.3).disc("led_lens", 0, 0, 1.45, 1.9, 1.93, (0.98, 0.86, 0.35))
    out["SK6812MINI"] = led.save(OUT_DIR / "SK6812MINI.step")

    out["CAM_BIEN_TU_TO92"] = LIB_3D / "Package_TO_SOT_THT.3dshapes" / "TO-92_Inline.step"
    return out


# name -> (x, y of its middle in the main board's KiCad coordinates, turn in degrees, height, connector it is wired to)
PLACES: dict[str, tuple[float, float, float, float, str]] = {
    "PIN_LIPO_103040": (-6.0, 27.0, 0.0, 0.0, "J10"),
    "BO_THE_NHO": (2.0, 68.0, 0.0, 0.0, "J7"),
    "BO_USB_C": (22.0, 101.0, 0.0, 0.0, "J1"),
    "IPS_2.0_ST7789": (59.0, 106.0, 0.0, 0.0, "J2"),
    "OLED_0.96": (101.0, 105.0, 0.0, 0.0, "J8"),
    "INMP441": (98.0, 81.0, 0.0, 0.0, "J3"),
    "CAM_BIEN_TU_TO92": (83.0, 82.0, 0.0, 4.0, "J5"),
    "LOA_28mm": (106.0, 57.0, 0.0, 0.0, "J6"),
    "MAX98357A": (100.0, 28.0, 0.0, 0.0, "J4"),
}


def build_assembly(modules: dict[str, Path], work: Path) -> None:
    source = PCB_DIR / "ai_holopet.kicad_pcb"
    copy = work / "ai_holopet_modules.kicad_pcb"
    shutil.copyfile(source, copy)
    board = pcbnew.LoadBoard(str(copy))
    for ref in ("LED1", "LED2", "LED3", "LED4"):
        led = board.FindFootprintByReference(ref)
        led.Models().clear()
        add_model(led, modules["SK6812MINI"])
    for name, (x, y, turn, z, _wired_to) in PLACES.items():
        fp = pcbnew.FOOTPRINT(board)
        fp.SetReference(name)
        fp.SetPosition(VECTOR2I(FromMM(x), FromMM(y)))
        fp.SetOrientationDegrees(turn)
        add_model(fp, modules[name], z - 1.6)  # footprint models start on top of the 1.6 mm board; modules lie level with it
        board.Add(fp)
    pcbnew.SaveBoard(str(copy), board)
    jobs = {"ai_holopet_modules": [], "ai_holopet_modules_no_board": ["--no-board-body"]}
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda job: export_step(copy, PCB_DIR / f"{job[0]}.STEP", *job[1]), jobs.items()))


def render(work: Path) -> None:
    """Pictures of the finished STEP files: each one is loaded as the only model of an otherwise empty board."""
    jobs = []
    for stem in ("ai_holopet_modules", "ai_holopet_modules_no_board"):
        path = work / f"view_{stem}.kicad_pcb"
        board = pcbnew.NewBoard(str(path))
        for sx, sy in ((-60, -45), (60, 45)):  # the camera frames the board: two specks span the area to show
            shape = pcbnew.PCB_SHAPE(board, pcbnew.SHAPE_T_RECT)
            shape.SetStart(_at(sx - 0.05, sy - 0.05))
            shape.SetEnd(_at(sx + 0.05, sy + 0.05))
            shape.SetLayer(pcbnew.Edge_Cuts)
            board.Add(shape)
        fp = pcbnew.FOOTPRINT(board)
        fp.SetReference("V")
        fp.Reference().SetVisible(False)
        fp.SetPosition(_at(0, 0))
        model = pcbnew.FP_3DMODEL()
        model.m_Filename = str(PCB_DIR / f"{stem}.STEP").replace("\\", "/")
        model.m_Offset = pcbnew.VECTOR3D(-53.0, 60.0, -1.6)
        fp.Add3DModel(model)
        board.Add(fp)
        pcbnew.SaveBoard(str(path), board)
        jobs.append(["pcb", "render", "--quality", "high", "--background", "opaque", "--perspective", "--width", "2000", "--height", "1700",
                     "--rotate", "-35,0,20", "--zoom", "0.8", "--output", str(PCB_DIR / f"{stem}.png"), str(path)])
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda job: run_cli(*job), jobs))


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="holopet_modules_") as tmp:
        work = Path(tmp)
        modules = build_modules(work)
        build_assembly(modules, work)
        render(work)
    for name, place in PLACES.items():
        print(f"{name:18s} {place[4]}")


if __name__ == "__main__":
    main()
