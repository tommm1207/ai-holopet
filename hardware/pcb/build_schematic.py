"""Generate full KiCad 10 Schematic (ai_holopet.kicad_sch) synchronized with the 2-layer PCB (62 parts + 3 M3 holes = 65 footprints)."""

from __future__ import annotations

import math
import os
import re
import sys
import uuid
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
import hw_paths  # noqa: E402

SYM_DIR = hw_paths.SYM_DIR
SCH_PATH = str(_HERE / "ai_holopet.kicad_sch")
SHEET_UUID = "cb870fe8-9807-4330-817b-b76fad3073d4"

# Footprints & LCSC part numbers matching build_pro_pcb.py 100%
PARTS_SPEC = [
    # --- ZONE 1: USB-C EXT HEADER, 3.3V AP2112K LDO & BOOT/RESET (x: 18..134, y: 26..136) ---
    ("J1", "Connector_Generic:Conn_01x06", "USBC_WING_6P", "Connector_JST:JST_PH_B6B-PH-K_1x06_P2.00mm_Vertical", "C131342", 43.18, 55.88, 0),
    ("U3", "Regulator_Linear:AP2112K-3.3", "AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5", "C51118", 104.14, 48.26, 0),
    ("C1", "Device:C", "10uF", "Capacitor_SMD:C_0603_1608Metric", "C19702", 81.28, 81.28, 0),
    ("C2", "Device:C", "10uF", "Capacitor_SMD:C_0603_1608Metric", "C19702", 96.52, 81.28, 0),
    ("C3", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 111.76, 81.28, 0),
    ("C4", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 124.46, 81.28, 0),
    ("R1", "Device:R", "5.1k", "Resistor_SMD:R_0603_1608Metric", "C23186", 38.10, 114.30, 0),
    ("R2", "Device:R", "5.1k", "Resistor_SMD:R_0603_1608Metric", "C23186", 63.50, 114.30, 0),
    ("R3", "Device:R", "10k", "Resistor_SMD:R_0603_1608Metric", "C25804", 91.44, 114.30, 0),
    ("C5", "Device:C", "1uF", "Capacitor_SMD:C_0603_1608Metric", "C15849", 111.76, 114.30, 0),
    ("FB1", "Device:FerriteBead", "220R@100MHz_2.2A", "Inductor_SMD:L_0603_1608Metric", "C76815", 30.48, 91.44, 0),
    ("C8", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 58.42, 91.44, 0),

    # --- ZONE 2: TP4056 LIPO CHARGER & VSYS POWER-PATH (x: 18..134, y: 140..244) ---
    ("U2", "Battery_Management:TP4056-42-ESOP8", "TP4056", "Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.41x3.3mm", "C16581", 58.42, 167.64, 0),
    ("R6", "Device:R", "2.4k", "Resistor_SMD:R_0603_1608Metric", "C22940", 91.44, 180.34, 0),
    ("C15", "Device:C", "10uF", "Capacitor_SMD:C_0603_1608Metric", "C19702", 60.96, 236.22, 0),
    ("J10", "Connector_Generic:Conn_01x02", "BATT_LIPO_3V7", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "C131337", 116.84, 149.86, 0),
    ("Q2", "Transistor_FET:AO3401A", "AO3401A", "Package_TO_SOT_SMD:SOT-23", "C15127", 106.68, 165.10, 0),
    ("C7", "Device:C", "10uF", "Capacitor_SMD:C_0603_1608Metric", "C19702", 116.84, 182.88, 0),
    ("D4", "Device:LED", "CHRG_RED", "LED_SMD:LED_0603_1608Metric", "C2286", 45.72, 200.66, 0),
    ("R7", "Device:R", "1k", "Resistor_SMD:R_0603_1608Metric", "C21190", 78.74, 200.66, 0),
    ("D5", "Device:LED", "FULL_GRN", "LED_SMD:LED_0603_1608Metric", "C72043", 45.72, 220.98, 0),
    ("R8", "Device:R", "1k", "Resistor_SMD:R_0603_1608Metric", "C21190", 78.74, 220.98, 0),
    ("D2", "Device:D_Schottky", "B5819W", "Diode_SMD:D_SOD-123", "C8598", 111.76, 200.66, 0),
    ("Q1", "Transistor_FET:AO3401A", "AO3401A", "Package_TO_SOT_SMD:SOT-23", "C15127", 111.76, 218.44, 0),
    ("R11", "Device:R", "10k", "Resistor_SMD:R_0603_1608Metric", "C25804", 25.40, 185.42, 0),
    ("J12", "Connector_Generic:Conn_01x02", "PWR_SW_2P", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "C131337", 114.30, 236.22, 0),

    # --- ZONE 3: MOUNTING HOLES & PWR FLAGS (x: 18..134, y: 248..284) ---
    ("H1", "Mechanical:MountingHole_Pad", "M3", "MountingHole:MountingHole_3.2mm_M3_Pad_Via", "M3_HOLE", 27.94, 266.70, 0),
    ("H2", "Mechanical:MountingHole_Pad", "M3", "MountingHole:MountingHole_3.2mm_M3_Pad_Via", "M3_HOLE", 43.18, 266.70, 0),
    ("H3", "Mechanical:MountingHole_Pad", "M3", "MountingHole:MountingHole_3.2mm_M3_Pad_Via", "M3_HOLE", 58.42, 266.70, 0),

    # --- ZONE 4: ESP32-S3 CORE & BUTTONS (x: 138..264, y: 26..162) ---
    ("U1", "RF_Module:ESP32-S3-WROOM-1", "ESP32-S3-WROOM-1", "RF_Module:ESP32-S3-WROOM-1", "C2913202", 200.66, 86.36, 0),
    ("SW2", "Switch:SW_Push", "RST", "Button_Switch_SMD:SW_SPST_TL3342", "C318884", 167.64, 149.86, 0),
    ("SW1", "Switch:SW_Push", "BOOT", "Button_Switch_SMD:SW_SPST_TL3342", "C318884", 228.60, 149.86, 0),
    ("R12", "Device:R", "100k", "Resistor_SMD:R_0603_1608Metric", "C25803", 152.40, 129.54, 0),
    ("R13", "Device:R", "100k", "Resistor_SMD:R_0603_1608Metric", "C25803", 177.80, 129.54, 0),
    ("C16", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 208.28, 129.54, 0),

    # --- ZONE 5: LED, HALL SENSOR & MICROSD SPI (x: 138..264, y: 166..286) ---
    ("R5", "Device:R", "1k", "Resistor_SMD:R_0603_1608Metric", "C21190", 147.32, 187.96, 0),
    ("D1", "Device:LED", "STATUS_LED", "LED_SMD:LED_0603_1608Metric", "C72043", 172.72, 187.96, 0),
    ("R4", "Device:R", "10k", "Resistor_SMD:R_0603_1608Metric", "C25804", 198.12, 187.96, 0),
    ("J5", "Connector_Generic:Conn_01x03", "HALL_3V3", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", "C492402", 243.84, 187.96, 0),
    ("U4", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", "C7519", 165.10, 205.74, 0),
    ("R10", "Device:R", "33R", "Resistor_SMD:R_0603_1608Metric", "C23140", 208.28, 205.74, 0),
    ("R9", "Device:R", "33R", "Resistor_SMD:R_0603_1608Metric", "C23140", 238.76, 205.74, 0),
    ("J7", "Connector_Generic:Conn_01x06", "SD_WING_6P", "Connector_JST:JST_PH_B6B-PH-K_1x06_P2.00mm_Vertical", "C131342", 175.26, 223.52, 0),
    ("C6", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 226.06, 223.52, 0),
    ("LED1", "LED:SK6812MINI", "SK6812MINI", "LED_SMD:LED_SK6812MINI_PLCC4_3.5x3.5mm_P1.75mm", "C7423117", 165.10, 251.46, 0),
    ("LED2", "LED:SK6812MINI", "SK6812MINI", "LED_SMD:LED_SK6812MINI_PLCC4_3.5x3.5mm_P1.75mm", "C7423117", 220.98, 251.46, 0),
    ("LED3", "LED:SK6812MINI", "SK6812MINI", "LED_SMD:LED_SK6812MINI_PLCC4_3.5x3.5mm_P1.75mm", "C7423117", 165.10, 274.32, 0),
    ("LED4", "LED:SK6812MINI", "SK6812MINI", "LED_SMD:LED_SK6812MINI_PLCC4_3.5x3.5mm_P1.75mm", "C7423117", 220.98, 274.32, 0),

    # --- ZONE 6A: DISPLAY & AUDIO SPI/I2S (x: 268..402, y: 26..158) ---
    ("J2", "Connector_Generic:Conn_01x08", "TFT_2.0_ST7789", "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical", "C492407", 307.34, 55.88, 0),
    ("J3", "Connector_Generic:Conn_01x06", "INMP441_MIC", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical", "C492405", 307.34, 99.06, 0),
    ("SW3", "Switch:SW_SPST", "MIC_EN_SLIDE", "Button_Switch_SMD:SW_DIP_SPSTx01_Slide_6.7x4.1mm_W8.61mm_P2.54mm_LowProfile", "C54948", 312.42, 134.62, 0),
    ("FB2", "Device:FerriteBead", "220R@100MHz_2.2A", "Inductor_SMD:L_0603_1608Metric", "C76815", 342.90, 134.62, 0),
    ("C9", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 368.30, 134.62, 0),
    ("C10", "Device:C", "10uF", "Capacitor_SMD:C_0603_1608Metric", "C19702", 386.08, 134.62, 0),
    ("J4", "Connector_Generic:Conn_01x08", "MAX98357A_AMP", "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical", "C492407", 370.84, 55.88, 0),
    ("J6", "Connector_Generic:Conn_01x02", "SPEAKER_4R3W", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical", "C131337", 370.84, 99.06, 0),

    # --- ZONE 6B: I2C, CAPACITIVE TOUCH & AUX GPIO EXPANSION (x: 268..402, y: 162..250, clear of A3 Title Block) ---
    ("J8", "Connector_Generic:Conn_01x04", "I2C_EXP", "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", "C492403", 302.26, 185.42, 0),
    ("R14", "Device:R", "4.7k", "Resistor_SMD:R_0603_1608Metric", "C23162", 335.28, 175.26, 0),
    ("R15", "Device:R", "4.7k", "Resistor_SMD:R_0603_1608Metric", "C23162", 335.28, 195.58, 0),
    ("J9", "Connector_Generic:Conn_01x02", "TOUCH_PAD", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical", "C492401", 299.72, 228.60, 0),
    ("J11", "Connector_Generic:Conn_01x08", "EXP_AUX_GPIO", "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical", "C492407", 375.92, 193.04, 0),
    ("C11", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 330.20, 231.14, 0),
    ("C12", "Device:C", "10uF", "Capacitor_SMD:C_0603_1608Metric", "C19702", 347.98, 231.14, 0),
    ("C13", "Device:C", "100nF", "Capacitor_SMD:C_0603_1608Metric", "C14663", 368.30, 231.14, 0),
    ("C14", "Device:C", "10uF", "Capacitor_SMD:C_0603_1608Metric", "C19702", 386.08, 231.14, 0),
]

# Pin net map: net names match build_pro_pcb.py 100% (using KiCad USB_D+/USB_D- diff pair naming)
PIN_NETS = {
    "U1": {
        "1": "GND", "2": "+3V3", "3": "EN",
        "4": "AUX_IO4", "5": "TOUCH_PAD", "6": "I2C_SDA", "7": "I2C_SCL",
        "8": "SD_CS", "9": "SD_MOSI", "10": "SD_CLK_MCU", "11": "SD_MISO", "12": "AUX_IO8",
        "13": "USB_D-", "14": "USB_D+", "15": "BAT_SENSE",
        "17": "TFT_SCLK_MCU", "18": "TFT_MOSI", "19": "TFT_RST", "20": "TFT_DC",
        "21": "AUX_IO13", "22": "TFT_CS", "23": "TFT_BLK", "24": "AUX_IO47",
        "25": "SPK_DIN", "27": "BOOT_BTN", "31": "SPK_BCLK", "32": "SPK_LRC",
        "33": "MIC_SD", "34": "MIC_WS", "35": "MIC_SCK",
        "36": "UART_RX0", "37": "UART_TX0",
        "38": "LED_K", "39": "HALL_SENSE", "40": "GND", "41": "GND",
    },
    "J1": {"1": "+5V_USB", "2": "GND", "3": "USB_D+", "4": "USB_D-", "5": "CC1", "6": "CC2"},
    "U3": {"1": "VSYS", "2": "GND", "3": "VSYS", "5": "+3V3"},
    "C1": {"1": "VSYS", "2": "GND"},
    "C2": {"1": "+3V3", "2": "GND"},
    "C3": {"1": "+3V3", "2": "GND"},
    "C4": {"1": "+3V3", "2": "GND"},
    "R1": {"1": "CC1", "2": "GND"},
    "R2": {"1": "CC2", "2": "GND"},
    "R3": {"1": "+3V3", "2": "EN"},
    "C5": {"1": "EN", "2": "GND"},
    "SW2": {"1": "EN", "2": "GND"},
    "SW1": {"1": "BOOT_BTN", "2": "GND"},
    "R5": {"1": "+3V3", "2": "LED_A"},
    "D1": {"1": "LED_K", "2": "LED_A"},
    "R4": {"1": "+3V3", "2": "HALL_SENSE"},
    "J5": {"1": "+3V3", "2": "GND", "3": "HALL_SENSE"},
    "J2": {"1": "GND", "2": "+3V3", "3": "TFT_SCLK", "4": "TFT_MOSI", "5": "TFT_RST", "6": "TFT_DC", "7": "TFT_CS", "8": "TFT_BLK"},
    "J3": {"1": "MIC_VDD", "2": "GND", "3": "MIC_SCK", "4": "MIC_WS", "5": "MIC_SD", "6": "GND"},
    "J4": {"1": "VSYS", "2": "GND", "3": "SPK_DIN", "4": "SPK_BCLK", "5": "SPK_LRC", "6": "+3V3", "7": "SPK_P", "8": "SPK_N"},
    "J6": {"1": "SPK_P", "2": "SPK_N"},
    "SW3": {"1": "+3V3", "2": "MIC_SW"},
    "H1": {"1": "GND"}, "H2": {"1": "GND"}, "H3": {"1": "GND"},
    "J7": {"1": "+3V3", "2": "GND", "3": "SD_CS", "4": "SD_MOSI", "5": "SD_CLK", "6": "SD_MISO"},
    "C6": {"1": "+3V3", "2": "GND"},
    "J8": {"1": "+3V3", "2": "GND", "3": "I2C_SDA", "4": "I2C_SCL"},
    "J9": {"1": "TOUCH_PAD", "2": "GND"},
    "J11": {"1": "+3V3", "2": "GND", "3": "AUX_IO4", "4": "AUX_IO8", "5": "AUX_IO13", "6": "AUX_IO47", "7": "UART_TX0", "8": "UART_RX0"},
    "U2": {"1": "GND", "2": "BAT_PROG", "3": "GND", "4": "+5V", "5": "VBAT", "6": "STDBY_LED_K", "7": "CHRG_LED_K", "8": "+5V", "9": "GND"},
    "R6": {"1": "BAT_PROG", "2": "GND"},
    "D4": {"1": "CHRG_LED_K", "2": "CHRG_LED_A"},
    "R7": {"1": "+5V", "2": "CHRG_LED_A"},
    "D5": {"1": "STDBY_LED_K", "2": "STDBY_LED_A"},
    "R8": {"1": "+5V", "2": "STDBY_LED_A"},
    "J10": {"1": "BATT_RAW", "2": "GND"},
    "Q2": {"1": "GND", "2": "VBAT", "3": "BATT_RAW"},
    "R12": {"1": "VSYS", "2": "BAT_SENSE"},
    "R13": {"1": "BAT_SENSE", "2": "GND"},
    "C16": {"1": "BAT_SENSE", "2": "GND"},
    "C7": {"1": "VBAT", "2": "GND"},
    "D2": {"1": "VSYS_PRE", "2": "+5V"},
    "Q1": {"1": "+5V", "2": "VSYS_PRE", "3": "VBAT"},
    "R11": {"1": "+5V", "2": "GND"},
    "J12": {"1": "VSYS_PRE", "2": "VSYS"},
    "LED1": {"1": "HALO_D1", "2": "GND", "3": "AUX_IO4", "4": "VSYS"},
    "LED2": {"1": "HALO_D2", "2": "GND", "3": "HALO_D1", "4": "VSYS"},
    "LED3": {"1": "HALO_D3", "2": "GND", "3": "HALO_D2", "4": "VSYS"},
    "LED4": {"2": "GND", "3": "HALO_D3", "4": "VSYS"},
    "C15": {"1": "+5V", "2": "GND"},
    "U4": {"1": "USB_D+", "2": "GND", "3": "USB_D-", "4": "USB_D-", "5": "+5V_USB", "6": "USB_D+"},
    "FB1": {"1": "+5V", "2": "+5V_USB"},
    "C8": {"1": "+5V_USB", "2": "GND"},
    "FB2": {"1": "MIC_SW", "2": "MIC_VDD"},
    "C9": {"1": "MIC_VDD", "2": "GND"},
    "C10": {"1": "MIC_VDD", "2": "GND"},
    "C11": {"1": "VSYS", "2": "GND"},
    "C12": {"1": "VSYS", "2": "GND"},
    "C13": {"1": "+3V3", "2": "GND"},
    "C14": {"1": "+3V3", "2": "GND"},
    "R9": {"1": "TFT_SCLK_MCU", "2": "TFT_SCLK"},
    "R10": {"1": "SD_CLK_MCU", "2": "SD_CLK"},
    "R14": {"1": "+3V3", "2": "I2C_SDA"},
    "R15": {"1": "+3V3", "2": "I2C_SCL"},
}


def uid() -> str:
    return str(uuid.uuid4())


def extract_symbol_block(lib_file: str, sym_name: str) -> str:
    txt = open(os.path.join(SYM_DIR, lib_file), encoding="utf-8").read()
    for needle in (f'(symbol "{sym_name}"\n', f'(symbol "{sym_name}"\r\n', f'(symbol "{sym_name}"'):
        idx = txt.find(needle)
        if idx >= 0:
            break
    else:
        raise RuntimeError(f"Symbol {sym_name} not found in {lib_file}")
    depth = 0
    for i in range(idx, len(txt)):
        if txt[i] == "(":
            depth += 1
        elif txt[i] == ")":
            depth -= 1
            if depth == 0:
                return txt[idx:i + 1]
    raise RuntimeError(f"Unclosed symbol {sym_name}")


def build_lib_symbol(lib_id: str) -> tuple[str, dict[str, tuple[float, float, float]], tuple[float, float, float, float]]:
    """Return (formatted lib_symbol block, {pin_num: (px, py, ang)}, symbol_bbox_sch(dx_min, dy_min, dx_max, dy_max))."""
    lib_name, sym_name = lib_id.split(":", 1)
    lib_file = f"{lib_name}.kicad_sym"
    block = extract_symbol_block(lib_file, sym_name)

    ext_m = re.search(r'\(extends "([^"]+)"\)', block)
    if ext_m:
        parent_name = ext_m.group(1)
        parent_block = extract_symbol_block(lib_file, parent_name)
        hdr_start = parent_block.find("\n") + 1
        hdr_end = parent_block.find('(property "')
        parent_hdr = parent_block[hdr_start:hdr_end] if hdr_end > hdr_start else ""
        sub_idx = parent_block.find(f'(symbol "{parent_name}_')
        end_idx = parent_block.rfind("(embedded_fonts")
        sub_units = parent_block[sub_idx:end_idx].replace(f'(symbol "{parent_name}_', f'(symbol "{sym_name}_')
        block = re.sub(r'\s*\(extends "[^"]+"\)', "\n" + parent_hdr.rstrip(), block, count=1)
        block = block.replace(f'(symbol "{sym_name}"', f'(symbol "{lib_id}"', 1)
        block = block.replace("(embedded_fonts", sub_units + "(embedded_fonts")
    else:
        block = block.replace(f'(symbol "{sym_name}"', f'(symbol "{lib_id}"', 1)

    pins: dict[str, tuple[float, float, float]] = {}
    for at_s, num in re.findall(
        r'\(pin\s+\w+\s+\w+\s+\(at\s+([^)]+)\)[\s\S]*?\(number\s+"([^"]+)"',
        block,
    ):
        px, py, ang = (float(v) for v in at_s.split())
        pins.setdefault(num, (px, py, ang))

    xs, ys = [0.0], [0.0]
    for m in re.finditer(r'\(rectangle\s+\(start\s+([^)]+)\)\s+\(end\s+([^)]+)\)', block):
        x1, y1 = (float(v) for v in m.group(1).split())
        x2, y2 = (float(v) for v in m.group(2).split())
        xs.extend([x1, x2])
        ys.extend([y1, y2])
    for m in re.finditer(r'\(pts\s+((?:\(xy\s+[^)]+\)\s*)+)\)', block):
        for xm in re.finditer(r'\(xy\s+([^)]+)\)', m.group(1)):
            x, y = (float(v) for v in xm.group(1).split())
            xs.append(x)
            ys.append(y)
    # In symbol coordinates +Y points up -> in schematic coordinates +Y = -y_sym
    sch_bbox = (min(xs), -max(ys), max(xs), -min(ys))
    return block, pins, sch_bbox


def sch_pin_pos(sx: float, sy: float, rot: float, px: float, py: float, p_ang: float) -> tuple[float, float, float]:
    """Convert symbol-space (px, py, p_ang) to schematic-space endpoint & outward label angle."""
    rad = math.radians(rot)
    rx = px * math.cos(rad) - py * math.sin(rad)
    ry = px * math.sin(rad) + py * math.cos(rad)
    return (round(sx + rx, 4), round(sy - ry, 4), (p_ang + rot) % 360.0)


def label_placement(ref: str, lid: str, sx: float, sy: float, bbox: tuple[float, float, float, float]) -> tuple[float, float, str, float, float, str]:
    """Compute clean non-overlapping (rx, ry, rjust, vx, vy, vjust) outside the symbol body."""
    dx_min, dy_min, dx_max, dy_max = bbox
    top = round(sy + dy_min, 4)
    bottom = round(sy + dy_max, 4)
    right = round(sx + dx_max, 4)

    if ref == "U1":
        # Top-left corner outside body, right-aligned before center +3V3 pin at x=sx
        return (round(sx - 2.54, 4), round(top - 4.445, 4), "right",
                round(sx - 2.54, 4), round(top - 1.905, 4), "right")
    if ref in ("U2", "U4"):
        # Top-right/top-left corner outside body so center pin stays clear
        if ref == "U4":
            return (round(sx - 2.54, 4), round(top - 4.445, 4), "right",
                    round(sx - 2.54, 4), round(top - 1.905, 4), "right")
        return (round(sx + 2.54, 4), round(top - 4.445, 4), "left",
                round(sx + 2.54, 4), round(top - 1.905, 4), "left")
    if ref in ("U3", "J10"):
        return (sx, round(top - 4.445, 4), "center",
                sx, round(top - 1.905, 4), "center")
    if lid.startswith("Connector_Generic:Conn_"):
        # Pins and wires extend LEFT; keep Ref & Value cleanly to the RIGHT of the header body
        return (round(right + 1.905, 4), round(sy - 1.27, 4), "left",
                round(right + 1.905, 4), round(sy + 1.27, 4), "left")
    if lid == "LED:SK6812MINI":
        # Ref & Value cleanly upper-left above horizontal DIN wire & left of vertical VSYS stem
        return (round(sx - 5.08, 4), round(top - 2.54, 4), "right",
                round(sx - 5.08, 4), round(top - 0.25, 4), "right")
    if lid in ("Device:D_Schottky", "Device:LED", "Switch:SW_Push", "Switch:SW_SPST"):
        # Horizontal 2-pin parts -> Ref cleanly ABOVE, Value cleanly BELOW
        return (sx, round(top - 1.905, 4), "center",
                sx, round(bottom + 1.905, 4), "center")
    if lid == "Mechanical:MountingHole_Pad":
        return (sx, round(sy - 7.62, 4), "center",
                sx, round(sy - 5.08, 4), "center")
    return (round(right + 1.905, 4), round(sy - 1.27, 4), "left",
            round(right + 1.905, 4), round(sy + 1.27, 4), "left")


def main() -> None:
    lib_ids = sorted({spec[1] for spec in PARTS_SPEC} | {"power:GND", "power:+3V3", "power:+5V", "power:PWR_FLAG"})
    lib_blocks: list[str] = []
    lib_pins: dict[str, dict[str, tuple[float, float, float]]] = {}
    lib_bboxes: dict[str, tuple[float, float, float, float]] = {}
    for lid in lib_ids:
        blk, pmap, sbox = build_lib_symbol(lid)
        lib_blocks.append("\t\t" + blk.replace("\n", "\n\t"))
        lib_pins[lid] = pmap
        lib_bboxes[lid] = sbox

    lines: list[str] = [
        "(kicad_sch",
        "\t(version 20250114)",
        '\t(generator "build_schematic")',
        '\t(generator_version "10.0")',
        f'\t(uuid "{SHEET_UUID}")',
        '\t(paper "A3")',
        "\t(lib_symbols",
        *lib_blocks,
        "\t)",
    ]

    # Title banner (top center-left of A3)
    lines.append(
        f'\t(text "AI HoloCore — ESP32-S3 Schematic ({sum(1 for s in PARTS_SPEC if not s[0].startswith("H"))} parts • 2-layer board • USB ESD protection)" (exclude_from_sim no) (at 18 22.86 0)\n'
        '\t\t(effects (font (size 2.54 2.54) (bold yes)) (justify left bottom))\n'
        f'\t\t(uuid "{uid()}")\n\t)'
    )

    # Clean dashed section boxes separating all 6 functional subsystems (clearing bottom-right A3 title block)
    sections = [
        ("1. USB-C, 3.3V LDO & EN/BOOT RC", 18.0, 26.0, 134.0, 136.0),
        ("2. TP4056 LIPO CHARGER & VSYS POWER-PATH", 18.0, 140.0, 134.0, 244.0),
        ("3. M3 MOUNTING HOLES & POWER FLAGS", 18.0, 248.0, 134.0, 284.0),
        ("4. ESP32-S3-WROOM-1 CORE & BUTTONS", 138.0, 26.0, 264.0, 162.0),
        ("5. LED, HALL SENSOR & MICROSD SPI", 138.0, 166.0, 264.0, 288.0),
        ("6A. DISPLAY (SPI) & AUDIO (I2S)", 268.0, 26.0, 402.0, 158.0),
        ("6B. I2C, TOUCH & EXPANSION GPIO", 268.0, 162.0, 402.0, 250.0),
    ]
    for title, x1, y1, x2, y2 in sections:
        lines.append(
            f'\t(polyline (pts (xy {x1} {y1}) (xy {x2} {y1}) (xy {x2} {y2}) (xy {x1} {y2}) (xy {x1} {y1}))\n'
            f'\t\t(stroke (width 0.2) (type dash) (color 80 120 170 0.7))\n'
            f'\t\t(uuid "{uid()}")\n\t)'
        )
        lines.append(
            f'\t(text "{title}" (exclude_from_sim no) (at {x1 + 2.54} {y1 + 4.5} 0)\n'
            f'\t\t(effects (font (size 1.6 1.6) (bold yes)) (justify left bottom))\n'
            f'\t\t(uuid "{uid()}")\n\t)'
        )

    pwr_counter = 1
    placed_coords_nc: set[tuple[float, float]] = set()

    def add_power(pwr_lib: str, val: str, x: float, y: float, rot: float = 0) -> None:
        nonlocal pwr_counter
        ref = f"#PWR{pwr_counter:04d}"
        pwr_counter += 1
        sym_u = uid()
        # Keep power labels strictly upright (rot=0): GND text below, +3V3/+5V/PWR_FLAG text above
        vy = round(y + 3.81, 4) if val == "GND" else round(y - 3.81, 4)
        lines.append(
            f'\t(symbol (lib_id "{pwr_lib}") (at {x} {y} {rot}) (unit 1)\n'
            f'\t\t(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (fields_autoplaced yes)\n'
            f'\t\t(uuid "{sym_u}")\n'
            f'\t\t(property "Reference" "{ref}" (at {x} {round(y + 2.54, 4)} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "Value" "{val}" (at {x} {vy} 0) (effects (font (size 1.27 1.27))))\n'
            f'\t\t(property "Footprint" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "Datasheet" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(pin "1" (uuid "{uid()}"))\n'
            f'\t\t(instances (project "ai_holopet" (path "/{SHEET_UUID}" (reference "{ref}") (unit 1))))\n'
            f'\t)'
        )

    def add_wire(x1: float, y1: float, x2: float, y2: float) -> None:
        lines.append(
            f'\t(wire (pts (xy {x1} {y1}) (xy {x2} {y2}))\n'
            f'\t\t(stroke (width 0) (type default))\n'
            f'\t\t(uuid "{uid()}")\n\t)'
        )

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
        if key in placed_coords_nc:
            return
        placed_coords_nc.add(key)
        lines.append(f'\t(no_connect (at {x} {y}) (uuid "{uid()}"))')

    # Clean, non-overlapping PWR_FLAG drivers for GND, +5V, and VSYS
    # 1) GND + PWR_FLAG vertically separated across a 7.62 mm stub (PWR_FLAG UP, GND DOWN)
    add_power("power:PWR_FLAG", "PWR_FLAG", 76.20, 261.62, 0)
    add_wire(76.20, 261.62, 76.20, 269.24)
    add_power("power:GND", "GND", 76.20, 269.24, 0)
    # 2) +5V + PWR_FLAG separated horizontally by 12.7 mm
    add_power("power:PWR_FLAG", "PWR_FLAG", 93.98, 269.24, 0)
    add_wire(93.98, 269.24, 106.68, 269.24)
    add_power("power:+5V", "+5V", 106.68, 269.24, 0)
    # 3) VSYS + VSYS_PRE + PWR_FLAG cleanly wired horizontally
    add_power("power:PWR_FLAG", "PWR_FLAG", 119.38, 269.24, 0)
    add_wire(119.38, 269.24, 124.46, 269.24)
    add_global_label("VSYS", 124.46, 269.24, 0, "left")
    add_power("power:PWR_FLAG", "PWR_FLAG", 119.38, 279.40, 0)
    add_wire(119.38, 279.40, 124.46, 279.40)
    add_global_label("VSYS_PRE", 124.46, 279.40, 0, "left")

    def add_junction(x: float, y: float) -> None:
        lines.append(f'\t(junction (at {x} {y}) (diameter 0) (color 0 0 0 0) (uuid "{uid()}"))')

    for ref, lid, val, fp, lcsc, sx, sy, rot in PARTS_SPEC:
        pmap = lib_pins[lid]
        sbox = lib_bboxes[lid]
        rx, ry, rjust, vx, vy, vjust = label_placement(ref, lid, sx, sy, sbox)
        rj = f" (justify {rjust})" if rjust in ("left", "right") else ""
        vj = f" (justify {vjust})" if vjust in ("left", "right") else ""
        in_bom = "no" if ref.startswith("H") else "yes"
        pin_uuids = "\n".join(
            f'\t\t(pin "{pnum}" (uuid "{uid()}"))'
            for pnum in sorted(pmap.keys(), key=lambda s: (not s.isdigit(), int(s) if s.isdigit() else s))
        )
        lines.append(
            f'\t(symbol (lib_id "{lid}") (at {sx} {sy} {rot}) (unit 1)\n'
            f'\t\t(exclude_from_sim no) (in_bom {in_bom}) (on_board yes) (dnp no) (fields_autoplaced yes)\n'
            f'\t\t(uuid "{uid()}")\n'
            f'\t\t(property "Reference" "{ref}" (at {rx} {ry} 0) (effects (font (size 1.27 1.27)){rj}))\n'
            f'\t\t(property "Value" "{val}" (at {vx} {vy} 0) (effects (font (size 1.27 1.27)){vj}))\n'
            f'\t\t(property "Footprint" "{fp}" (at {sx} {sy} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "Datasheet" "~" (at {sx} {sy} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'\t\t(property "LCSC" "{lcsc}" (at {sx} {sy} 0) (effects (font (size 1.27 1.27)) (hide yes)))\n'
            f'{pin_uuids}\n'
            f'\t\t(instances (project "ai_holopet" (path "/{SHEET_UUID}" (reference "{ref}") (unit 1))))\n'
            f'\t)'
        )

        net_map = PIN_NETS[ref]
        seen_coords: set[tuple[float, float]] = set()
        for pnum, (px, py, pang) in pmap.items():
            x0, y0, out_ang = sch_pin_pos(sx, sy, rot, px, py, pang)
            ckey = (round(x0, 2), round(y0, 2))
            if ckey in seen_coords:
                continue
            seen_coords.add(ckey)

            net = net_map.get(pnum)
            if not net:
                add_nc(x0, y0)
                continue

            # All labels strictly HORIZONTAL (0 or 180); power symbols strictly UPRIGHT (rot=0)
            if abs(out_ang - 0) < 1:  # Pin exits LEFT (-X)
                x1 = round(x0 - 5.08, 4)
                add_wire(x0, y0, x1, y0)
                add_global_label(net, x1, y0, 180, "right")
            elif abs(out_ang - 180) < 1:  # Pin exits RIGHT (+X)
                x1 = round(x0 + 5.08, 4)
                add_wire(x0, y0, x1, y0)
                add_global_label(net, x1, y0, 0, "left")
            elif abs(out_ang - 90) < 1:  # Pin exits DOWN (+Y)
                if ref == "U2" and pnum == "9":
                    # Merge EPAD (pin 9) cleanly into pin 3 GND trunk via 2.54 mm L-wire + junction
                    yp_mid = round(y0 + 2.54, 4)
                    xp3 = round(x0 + 2.54, 4)
                    add_wire(x0, y0, x0, yp_mid)
                    add_wire(x0, yp_mid, xp3, yp_mid)
                    add_junction(xp3, yp_mid)
                elif net == "GND":
                    yp = round(y0 + 3.81, 4)
                    add_wire(x0, y0, x0, yp)
                    add_power("power:GND", "GND", x0, yp, 0)
                else:
                    yb = round(y0 + 2.54, 4)
                    xb = round(x0 + 3.81, 4)
                    add_wire(x0, y0, x0, yb)
                    add_wire(x0, yb, xb, yb)
                    add_global_label(net, xb, yb, 0, "left")
            else:  # Pin exits UP (-Y)
                if net in ("+3V3", "+5V"):
                    yp = round(y0 - 3.81, 4)
                    add_wire(x0, y0, x0, yp)
                    add_power(f"power:{net}", net, x0, yp, 0)
                else:
                    yb = round(y0 - 2.54, 4)
                    xb = round(x0 + 2.54, 4)
                    add_wire(x0, y0, x0, yb)
                    add_wire(x0, yb, xb, yb)
                    add_global_label(net, xb, yb, 0, "left")

    lines.extend([
        "\t(sheet_instances",
        '\t\t(path "/"',
        '\t\t\t(page "1")',
        "\t\t)",
        "\t)",
        ")",
    ])

    with open(SCH_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    kcli = hw_paths.KICAD_CLI
    if os.path.exists(kcli):
        import subprocess
        subprocess.run([kcli, "sch", "upgrade", SCH_PATH], check=False, capture_output=True)
    print(f"Generated clean KiCad 10 Schematic ({len(PARTS_SPEC)} components) -> {SCH_PATH}")


if __name__ == "__main__":
    main()
