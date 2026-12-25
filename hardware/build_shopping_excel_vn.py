"""Generate a 4-sheet Excel procurement & TP.HCM fabrication workbook for Tommm V4."""

from __future__ import annotations

import csv
import urllib.parse
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent
OUT_XLSX = ROOT / "Tommm_V4_Mua_Linh_Kien_Va_Dat_Gia_Cong_VN.xlsx"

MAIN_BOM = ROOT / "pcb" / "bom.csv"
USBC_BOM = ROOT / "pcb_usbc_wing" / "tommm_usbc_wing_bom.csv"
SD_BOM = ROOT / "pcb_sd_wing" / "tommm_sd_wing_bom.csv"

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)
HEADER_FILL = PatternFill("solid", fgColor="0F172A")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="0F172A")
SUB_FONT = Font(name="Calibri", size=10, italic=True, color="475569")
ZEBRA_FILL = PatternFill("solid", fgColor="F8FAFC")
WHITE_FILL = PatternFill("solid", fgColor="FFFFFF")
TOTAL_FILL = PatternFill("solid", fgColor="E0F2FE")
TOTAL_FONT = Font(name="Calibri", size=11, bold=True, color="0369A1")
LINK_FONT = Font(name="Calibri", size=10, color="0284C7", underline="single")
BODY_FONT = Font(name="Calibri", size=10, color="1E293B")
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="0F172A")
VND_FMT = '#,##0 "₫"'


def q(text: str) -> str:
    return urllib.parse.quote(text)


def shopee_url(kw: str) -> str:
    return f"https://shopee.vn/search?keyword={q(kw)}"


def tgic_url(kw: str) -> str:
    return f"https://www.thegioiic.com/search?q={q(kw)}"


def hshop_url(kw: str) -> str:
    return f"https://hshop.vn/search?q={q(kw)}"


def nshop_url(kw: str) -> str:
    return f"https://nshopvn.com/?s={q(kw)}"


def style_banner(ws, max_col: int, title: str, subtitle: str) -> int:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.cell(1, 1, title).font = TITLE_FONT
    ws.cell(1, 1).alignment = Alignment(vertical="center", horizontal="left")
    ws.row_dimensions[1].height = 26

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    ws.cell(2, 1, subtitle).font = SUB_FONT
    ws.cell(2, 1).alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)
    ws.row_dimensions[2].height = 22
    return 4


def style_headers(ws, row_idx: int, headers: list[str]) -> None:
    ws.row_dimensions[row_idx].height = 26
    for ci, h in enumerate(headers, 1):
        c = ws.cell(row_idx, ci, h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.border = THIN_BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = f"A{row_idx + 1}"


def auto_fit_columns(ws, min_w: int = 8, max_w: int = 44) -> None:
    for col in ws.columns:
        col_idx = col[0].column
        max_len = 0
        for cell in col:
            if cell.row <= 2:
                continue
            val = str(cell.value or "")
            if val.startswith("="):
                val = "12,345,678 ₫"
            lines = val.splitlines() or [""]
            max_len = max(max_len, *(len(ln) for ln in lines))
        ws.column_dimensions[get_column_letter(col_idx)].width = max(min_w, min(max_w, max_len + 4))


def estimate_pcb_part(ref: str, val: str, fp: str) -> tuple[int, str, str]:
    """Return (unit_price_vnd, tgic_query, shopee_query) for a BOM line."""
    u_val = val.upper()
    if "ESP32-S3-WROOM-1" in u_val:
        return (115000, "ESP32-S3-WROOM-1", "ESP32-S3-WROOM-1 N16R8")
    if "TP4056" in u_val:
        return (6000, "TP4056 SOIC-8", "IC TP4056 SOP8")
    if "AMS1117" in u_val:
        return (4000, "AMS1117-3.3 SOT-223", "AMS1117 3.3V SOT-223")
    if "AP2112" in u_val:
        return (5500, "AP2112K-3.3 SOT-23-5", "AP2112K-3.3 SOT-23-5")
    if "AO3401" in u_val:
        return (2500, "AO3401A SOT-23", "AO3401 SOT-23")
    if "USBLC6" in u_val:
        return (6500, "USBLC6-2SC6", "USBLC6-2SC6")
    if "B5819" in u_val:
        return (2000, "B5819W SOD-123", "B5819W SOD-123")
    if "TYPE-C" in u_val:
        return (9000, "USB Type-C 16P", "cong sac USB Type C 16 chan")
    if "MICROSD" in u_val or "MICRO_SD" in u_val:
        return (12000, "Micro SD socket hinge", "khe cam the nho microSD lat nap SMD")
    if "JST_PH_B6B" in fp:
        return (3500, "JST PH 2.0 6P", "jack JST PH 2.0mm 6 pin")
    if "JST_PH_B2B" in fp:
        return (2500, "JST PH 2.0 2P", "jack JST PH 2.0mm 2 pin")
    if "PinHeader" in fp:
        pins = "8P" if "1x08" in fp else ("6P" if "1x06" in fp else ("4P" if "1x04" in fp else ("3P" if "1x03" in fp else "2P")))
        return (2000, f"Header 2.54mm {pins}", f"hang rao 2.54mm {pins}")
    if "SW_DIP" in fp:
        return (4000, "cong tac DIP 1P SMD 2.54mm", "cong tac DIP 1 bit SMD")
    if "TL3342" in fp or ref.startswith("SW"):
        return (2500, "nut nhan dan SMD 4 chan", "nut nhan SMD 3x4")
    if "FerriteBead" in fp or "L_0603" in fp:
        return (1500, "ferrite bead 0603 220R 2A", "ferrite bead 0603 220R")
    if "WS2812" in u_val or "SK6812" in u_val or "SK6812" in fp.upper():
        return (3500, "SK6812 MINI 3535", "LED SK6812 MINI 3535 RGB")
    if "LED" in fp or "LED" in u_val:
        return (1000, "LED dan 0603", "LED SMD 0603")
    if "C_0603" in fp:
        return (500, f"tu dan 0603 {val}", f"tu SMD 0603 {val}")
    if "R_0603" in fp:
        return (400, f"tro dan 0603 {val}", f"dien tro SMD 0603 {val}")
    return (3000, val, val)


def part_note(ref: str, val: str, fp: str) -> str:
    """Buying note for the parts that are easy to get wrong."""
    u_val = val.upper()
    first_ref = ref.split(",")[0].split("-")[0]
    if "SK6812" in u_val or "SK6812" in fp.upper():
        return "Đúng loại SK6812MINI 3535 (mã LCSC ghi bên). Hai mã từng ghi trước đây (C527089, C2922787) KHÔNG vừa kiểu chân này."
    if "L_0603" in fp:
        return "Hạt ferrite 220 Ω@100 MHz, chịu dòng ≥ 2 A (TDK MPZ1608S221A). FB1 mang toàn bộ dòng sạc + dòng máy nên không dùng loại dòng nhỏ."
    if "SW_DIP" in fp:
        return "Công tắc DIP 1 vị trí loại dán chân chìa (gull-wing), hai hàng chân cách ~8,6 mm (YE DSIC01LSGET hoặc tương đương)."
    if "MICROSD" in u_val or "MICRO_SD" in u_val:
        return "Khe thẻ loại LẬT NẮP (hinged), chuẩn chân Molex 47219-2001 / Würth 693072010801. Loại đẩy-nhả (push-push) khác chân, không hàn vừa."
    if "AO3401" in u_val and "Q2" in ref:
        return "Q1: tự chuyển nguồn pin/USB. Q2: chống cắm ngược cực pin."
    if "100K" in u_val and first_ref in ("R12", "R13"):
        return "Cầu chia đo điện áp nguồn/pin về GPIO3."
    if "PinHeader_1x03" in fp:
        return "Có thể cắt từ thanh rào đực 1x40 chân 2,54 mm thông dụng."
    if "TYPE-C" in u_val:
        return "Cổng USB-C 16 chân loại dán nằm ngang (HRO TYPE-C-31-M-12 hoặc tương đương cùng kiểu chân)."
    return ""


def load_pcb_bom_rows() -> list[tuple[str, str, str, str, str, int, int, int, str, str, str]]:
    """Read the three KiCad-exported BOM files (same columns; the LCSC code comes from the schematic)."""
    rows: list[tuple[str, str, str, str, str, int, int, int, str, str, str]] = []
    boards = [
        ("Mạch chính (2 lớp)", MAIN_BOM, True),
        ("Mạch phụ USB-C (306°)", USBC_BOM, False),
        ("Mạch phụ MicroSD (234°)", SD_BOM, False),
    ]
    for board_name, bpath, is_main in boards:
        with open(bpath, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                ref = r["Reference"]
                val = r["Value"]
                fp = r["Footprint"]
                lcsc = r["LCSC"].strip() or "-"
                qty = int(r["QUANTITY"])
                if is_main:
                    buy_qty = qty + (3 if ("0603" in fp or "LED" in fp) else (1 if qty >= 2 else 0))
                else:
                    buy_qty = qty + (2 if "0603" in fp else 0)
                note = part_note(ref, val, fp)
                if is_main and ref == "J2" and "TFT" in val:
                    val = "TFT_2.0_IPS_HDR (8P)"
                price, tq, sq = estimate_pcb_part(ref, val, fp)
                rows.append((board_name, ref, val, fp, lcsc, qty, buy_qty, price, tq, sq, note))
    return rows


def main() -> None:
    wb = Workbook()

    # =========================================================================
    # SHEET 2: Module rời & Quang học (build first to know exact total row!)
    # =========================================================================
    ws2 = wb.create_sheet("2_Module_Va_Quang_Hoc")
    r0 = style_banner(
        ws2,
        10,
        "DANH SÁCH MODULE RỜI, PIN, CÁP & QUANG HỌC HOLOGRAM (MUA TẠI TP.HCM / SHOPEE VN)",
        "Lưu ý: Bấm trực tiếp vào link xanh để tìm đúng linh kiện trên Shopee hoặc các shop TP.HCM (HShop, NShop, Thế Giới IC).",
    )
    h2 = [
        "STT",
        "Hạng mục",
        "Thông số khớp CAD & PCB Tommm",
        "ĐVT",
        "SL",
        "Đơn giá dự kiến (VNĐ)",
        "Thành tiền (VNĐ)",
        "Link Mua Chính (Shopee / TP.HCM)",
        "Link Dự Phòng (TP.HCM)",
        "Trạng thái",
    ]
    style_headers(ws2, r0, h2)

    modules_data = [
        ("Màn hình đỉnh 2.0\" IPS", "ST7789, 240x320, SPI 8 chân (3.3V), bo gọn <= 48 x 35 mm", "Cái", 1, 115000, ("Shopee VN (2.0 IPS ST7789)", shopee_url("man hinh ips 2.0 st7789 spi")), ("HShop TP.HCM", hshop_url("st7789"))),
        ("Màn hình mặt trước 0.96\" OLED", "SSD1306 I2C 4 chân (128x64), bo <= 27 x 27 mm", "Cái", 1, 55000, ("HShop TP.HCM", hshop_url("oled 0.96 i2c")), ("NShop TP.HCM", nshop_url("oled 0.96 i2c"))),
        ("Micro số INMP441", "Chuẩn I2S MEMS đa hướng, 6 chân 2.54mm", "Cái", 1, 45000, ("HShop TP.HCM", hshop_url("inmp441")), ("NShop TP.HCM", nshop_url("inmp441"))),
        ("Mạch khuếch đại MAX98357A", "Amp I2S Class-D 3W mono, bo <= 17.5 x 18.5 mm", "Cái", 1, 45000, ("HShop TP.HCM", hshop_url("max98357a")), ("NShop TP.HCM", nshop_url("max98357a"))),
        ("Loa mini tròn 28mm", "4 Ohm - 3W, đường kính ngoài đúng 28 mm", "Cái", 1, 30000, ("Shopee VN (Loa 28mm 4R 3W)", shopee_url("loa mini 28mm 4 ohm 3w")), ("NShop TP.HCM", nshop_url("loa 3w 4ohm"))),
        ("Cảm biến Hall loại chạy được 3.3V", "DRV5023 / A3213 / A3214 / AH180 dạng TO-92 3 chân, ngõ ra kéo xuống mass. KHÔNG dùng A3144: cần >= 4.5V trong khi J5 chỉ cấp 3.3V", "Cái", 1, 15000, ("TheGioiIC TP.HCM", tgic_url("DRV5023")), ("Shopee VN (Hall 3.3V)", shopee_url("cam bien hall DRV5023"))),
        ("Pin Li-Po 3.7V (103040 — 1200mAh)", "Cỡ 103040 (<= 42 x 32 x 10.2 mm, vừa cả 603040/803040), có mạch bảo vệ + jack JST-PH 2.0 2P. Kiểm tra dây đỏ (+) trùng dấu + in cạnh J10 trước khi cắm (thứ tự dây của jack mỗi nơi bán một kiểu)", "Viên", 1, 85000, ("Shopee VN (Pin 103040 PH2.0)", shopee_url("pin lipo 103040 3.7v jst ph2.0")), ("NShop TP.HCM", nshop_url("pin lipo 3.7v"))),
        ("Dây cáp nối mạch phụ 6-pin", "Cáp 2 đầu JST-PH 2.0mm 6 chân thẳng (dài 10 cm) nối J1 & J7", "Sợi", 2, 12000, ("Shopee VN (Cáp JST-PH 6P)", shopee_url("day jst ph2.0 6pin 2 dau")), ("Shopee (Cáp PH2.0 6P)", shopee_url("jst ph2.0 6p"))),
        ("Dây cáp nối loa 2-pin", "Cáp đầu JST-PH 2.0mm 2 chân (nối loa 28mm vào J6)", "Sợi", 1, 8000, ("Shopee VN (Cáp JST-PH 2P)", shopee_url("day jst ph2.0 2pin")), ("NShop TP.HCM", nshop_url("jst ph 2.0"))),
        ("Công tắc nhấn giữ tự khóa 8x8mm + dây 2P", "Nút nhấn giữ 8x8mm (6 chân tự khóa) gắn sau phím cam mặt 18° + dây 2P nối J12", "Bộ", 1, 8000, ("Shopee VN (Công tắc 8x8)", shopee_url("cong tac nhan giu tu khoa 8x8")), ("NShop TP.HCM", nshop_url("cong tac nhan giu 8x8"))),
        ("Trụ đồng M3 đực-cái + ốc M3 + Nam châm", "3 trụ lục giác M3x10+6mm loại ĐỰC-CÁI (thân 10 mm, ren đực 6 mm vặn qua lỗ PCB xuống lỗ mồi Ø2.7 của trụ nhựa trên đế, đầu cái bắt khung giữa) + 3 ốc M3x6 + nam châm nhỏ kích cảm biến Hall", "Bộ", 1, 35000, ("Shopee VN (Trụ đồng M3 đực cái)", shopee_url("tru dong m3 duc cai 10mm")), ("TheGioiIC TP.HCM", tgic_url("tru dong m3"))),
        ("Bộ ốc vít M2 + M2.5 (bắt vỏ & module)", "3x M2.5x12mm bắt ẩn từ đáy (342/54/198°): xuyên đế + đai halo 3.4 mm rồi ăn ~6 mm vào trụ vỏ (ốc 10 mm chỉ ăn ~4 mm) + 6x M2x4mm bắt màn IPS 2.0 & Amp", "Bộ", 1, 25000, ("Shopee VN (Ốc M2 M2.5)", shopee_url("oc vit M2.5x12 M2x4 den")), ("TheGioiIC TP.HCM", tgic_url("oc M2.5"))),
        ("Mút xốp dán 1 mặt dày 1 mm (đệm pin + đệm mic)", "Cắt thêm 1 vòng Ø5 mm lỗ Ø2 mm dán vào đầu ống dẫn âm trong vỏ rồi ép bo mic INMP441 lên (ép còn ~0.5 mm cho kín âm). Cắt 1 miếng ~30 x 20 mm dán dưới nắp giữ pin. Khe thiết kế 1 mm cho pin dày 10.2 mm; pin mỏng hơn thì dán thêm lớp cho vừa chạm, không ép phồng pin", "Miếng", 1, 10000, ("Shopee VN (Mút xốp dán 1mm)", shopee_url("mut xop dan 1 mat 1mm")), ("Shopee (Băng keo xốp EVA)", shopee_url("bang keo xop eva 1mm"))),
        ("Công tắc gạt mini tắt mic (đặt chìm dưới đáy đế)", "Loại SS12D00G4: thân ~8.6 x 4.4 mm, cần gạt cao 4 mm, 3 chân. Ấn vào hốc trong đế (sau khay pin), cần gạt chĩa xuống hốc dưới đáy; cố định bằng 1 giọt keo. Nối 3 dây mảnh (AWG30): chân GIỮA -> J3 chân 5 (MIC_SD); chân ngoài phía dấu '|' -> chân SD của mô-đun INMP441; chân ngoài phía dấu 'o' -> GND. SW3 trên bo để ON. Dùng đồng hồ đo thông mạch kiểm tra phía nào là bật trước khi hàn", "Cái", 1, 10000, ("Shopee VN (Công tắc gạt SS12D00G4)", shopee_url("cong tac gat ss12d00g4")), ("NShop TP.HCM", nshop_url("cong tac gat ss12d00"))),
        ("Tấm gương bán mạ 50/50", "Mica/kính 2 chiều dày 1.5mm (cắt 31x40mm lắp khe 45 độ)", "Tấm", 1, 60000, ("Shopee VN (Gương bán mạ)", shopee_url("guong ban ma 50 50 hologram")), ("Shopee (Gương 2 chiều)", shopee_url("guong hai chieu acrylic"))),
        ("Thấu kính Fresnel mỏng (tùy chọn)", "Dạng tấm mỏng 0.5-0.8mm cắt vừa mặt đỉnh ~Ø46mm phóng to thêm", "Tấm", 1, 30000, ("Shopee VN (Fresnel mỏng)", shopee_url("thau kinh fresnel mong")), ("Shopee (Kính phóng đại tấm)", shopee_url("tam fresnel"))),
    ]

    cur = r0 + 1
    s2_first = cur
    for idx, (name, spec, unit, qty, price, (lbl1, url1), (lbl2, url2)) in enumerate(modules_data, 1):
        fill = WHITE_FILL if idx % 2 == 1 else ZEBRA_FILL
        vals = [idx, name, spec, unit, qty, price, f"=E{cur}*F{cur}", lbl1, lbl2, "Chưa mua"]
        ws2.row_dimensions[cur].height = 24
        for ci, v in enumerate(vals, 1):
            c = ws2.cell(cur, ci, v)
            c.fill = fill
            c.border = THIN_BORDER
            c.font = BODY_FONT
            c.alignment = Alignment(vertical="center", horizontal="center" if ci in (1, 4, 5, 10) else ("right" if ci in (6, 7) else "left"), wrap_text=True)
            if ci in (6, 7):
                c.number_format = VND_FMT
            if ci == 8:
                c.hyperlink = url1
                c.font = LINK_FONT
            elif ci == 9:
                c.hyperlink = url2
                c.font = LINK_FONT
        cur += 1

    s2_last = cur - 1
    s2_total_row = cur
    ws2.row_dimensions[cur].height = 26
    ws2.merge_cells(start_row=cur, start_column=1, end_row=cur, end_column=6)
    ws2.cell(cur, 1, "TỔNG CỘNG MODULE RỜI, PIN, CÁP & QUANG HỌC").font = TOTAL_FONT
    ws2.cell(cur, 1).alignment = Alignment(horizontal="right", vertical="center")
    tot_c = ws2.cell(cur, 7, f"=SUM(G{s2_first}:G{s2_last})")
    tot_c.number_format = VND_FMT
    for ci in range(1, 11):
        c = ws2.cell(cur, ci)
        c.fill = TOTAL_FILL
        c.border = THIN_BORDER
        if ci != 1:
            c.font = TOTAL_FONT

    # =========================================================================
    # SHEET 3: Linh kiện hàn trên 3 bo PCB (đọc trực tiếp từ 3 file BOM CSV)
    # =========================================================================
    ws3 = wb.create_sheet("3_Linh_Kien_Han_PCB")
    r0 = style_banner(
        ws3,
        14,
        "DANH SÁCH LINH KIỆN HÀN TRÊN 3 BO MẠCH PCB (MẠCH CHÍNH + USB-C + MICROSD)",
        "Mã LCSC lấy thẳng từ 3 file BOM do KiCad xuất (cùng nguồn với sơ đồ mạch). Đơn giá và link tìm kiếm chỉ là gợi ý; đọc cột Ghi chú trước khi mua các linh kiện dễ nhầm.",
    )
    h3 = [
        "STT",
        "Bo mạch",
        "Ký hiệu (Ref)",
        "Giá trị / Mã LK",
        "Kiểu chân (Footprint)",
        "Mã LCSC",
        "SL / 1 máy",
        "SL nên mua (+dự phòng)",
        "Đơn giá dự kiến (VNĐ)",
        "Thành tiền (VNĐ)",
        "Link Thế Giới IC (TP.HCM)",
        "Link Shopee VN",
        "Trạng thái",
        "Ghi chú khi mua",
    ]
    style_headers(ws3, r0, h3)

    pcb_rows = load_pcb_bom_rows()
    cur = r0 + 1
    s3_first = cur
    for idx, (bname, ref, val, fp, lcsc, qty, buy_qty, price, tq, sq, note) in enumerate(pcb_rows, 1):
        fill = WHITE_FILL if idx % 2 == 1 else ZEBRA_FILL
        vals = [
            idx, bname, ref, val, fp, lcsc, qty, buy_qty, price,
            f"=H{cur}*I{cur}",
            f"Tìm {tq.split()[0]} (TGIC)",
            "Tìm trên Shopee",
            "Chưa mua",
            note,
        ]
        ws3.row_dimensions[cur].height = 44 if note else 22
        for ci, v in enumerate(vals, 1):
            c = ws3.cell(cur, ci, v)
            c.fill = fill
            c.border = THIN_BORDER
            c.font = BODY_FONT
            c.alignment = Alignment(
                vertical="center",
                horizontal="center" if ci in (1, 6, 7, 8, 13) else ("right" if ci in (9, 10) else "left"),
                wrap_text=True,
            )
            if ci in (9, 10):
                c.number_format = VND_FMT
            if ci == 11:
                c.hyperlink = tgic_url(tq)
                c.font = LINK_FONT
            elif ci == 12:
                c.hyperlink = shopee_url(sq)
                c.font = LINK_FONT
        cur += 1

    s3_last = cur - 1
    s3_total_row = cur
    ws3.row_dimensions[cur].height = 26
    ws3.merge_cells(start_row=cur, start_column=1, end_row=cur, end_column=9)
    ws3.cell(cur, 1, "TỔNG CỘNG LINH KIỆN HÀN PCB (ĐÃ GỒM LINH KIỆN DỰ PHÒNG)").font = TOTAL_FONT
    ws3.cell(cur, 1).alignment = Alignment(horizontal="right", vertical="center")
    c3 = ws3.cell(cur, 10, f"=SUM(J{s3_first}:J{s3_last})")
    c3.number_format = VND_FMT
    for ci in range(1, 15):
        c = ws3.cell(cur, ci)
        c.fill = TOTAL_FILL
        c.border = THIN_BORDER
        if ci != 1:
            c.font = TOTAL_FONT

    # =========================================================================
    # SHEET 4: Đặt mạch PCB (TP.HCM thanh toán VNĐ) + In 3D SLA + Cắt Laser
    # =========================================================================
    ws4 = wb.create_sheet("4_Dat_Mach_Va_In_3D_TPHCM")
    r0 = style_banner(
        ws4,
        9,
        "ĐẶT GIA CÔNG MẠCH IN PCB, IN 3D VỎ/LĂNG TRỤ SLA & CẮT LASER TẠI TP.HCM (THANH TOÁN VNĐ)",
        "Không cần thẻ quốc tế hay tự đặt nước ngoài: gửi file Gerber/STL/DXF qua Zalo/Web cho các xưởng tại TP.HCM để báo giá & chuyển khoản VNĐ.",
    )
    h4 = [
        "STT",
        "Hạng mục gia công",
        "File gửi cho tiệm (trong thư mục hardware\\ của dự án)",
        "Quy cách kỹ thuật dặn tiệm",
        "SL bộ / tấm",
        "Chi phí dự kiến (VNĐ)",
        "Đơn vị gợi ý tại TP.HCM",
        "Website / Đặt hàng VNĐ",
        "Ghi chú lựa chọn",
    ]
    style_headers(ws4, r0, h4)

    fab_rows = [
        (
            "Đặt mạch in chính (2 lớp)",
            r"pcb\fab\gerbers.zip (hoặc thư mục pcb\fab\gerbers)",
            "FR-4 dày 1.6mm, 2 lớp, đồng 1 oz, phủ xanh/đen, HASL không chì. Kích thước bo ~73.2 x 69.8 mm (ngũ giác vát góc)",
            "5 tấm (tối thiểu)",
            220000,
            "Thế Giới IC (Thủ Đức) / Điện Tử Tương Lai / HPTECH (Q.12) / PCB24H (Gò Vấp)",
            ("TheGioiIC Đặt PCB", "https://www.thegioiic.com/pages/pcb-service"),
            "Rẻ nhất (~50k tiền phôi JLCPCB + ship/phí đặt hộ ~170k). Bo thiết kế 2 lớp; chưa có số đo thực tế về nhiễu.",
        ),
        (
            "Đặt 2 mạch phụ (USB-C Wing + MicroSD Wing)",
            r"pcb_usbc_wing\fab\gerbers.zip & pcb_sd_wing\fab\gerbers.zip",
            "FR-4 dày 1.6mm, 2 lớp (18x20mm & 18x26mm)",
            "Mỗi loại 5 tấm",
            220000,
            "Gộp chung 1 đơn đặt PCB tại Thế Giới IC / Điện Tử Tương Lai / Thế Giới Chíp",
            ("DienTuTuongLai.com", "https://dientutuonglai.com"),
            "Gom chung đơn với mạch chính để tiết kiệm phí vận chuyển về TP.HCM.",
        ),
        (
            "In 3D Vỏ trên + Đế khắc Tommm + Khung xương giữa + Đai halo + Nắp giữ pin",
            r"cad\exports\holocore_shell.STL, holocore_base.STL, holocore_mid_chassis.STL, holocore_halo_ring.STL, holocore_battery_cover.STL, holocore_accents.STL",
            "Vỏ: Nhựa trắng mịn (SLA/Resin hoặc FDM 0.12mm); Đế + Nắp giữ pin: Đen; Đai halo: nhựa TRONG / tự nhiên (PETG trong hoặc resin trong, KHÔNG sơn) để 4 LED chiếu xuyên qua; Viền: Cam + Cyan",
            "1 bộ (6 file)",
            470000,
            "3DMaker.vn / 3DServices.vn / 3DCube.vn / In3DPlus.com (TP.HCM)",
            ("3DMaker TP.HCM", "https://3dmaker.vn"),
            "Bản in nhựa SLA trắng sẽ láng mịn như gốm; muốn rẻ hơn (~200-250k) có thể in FDM lớp 0.12-0.16mm rồi sơn nhám. Đai halo in nằm phẳng; nắp giữ pin in úp mặt phẳng xuống bàn (không cần support).",
        ),
        (
            "In 3D Lăng trụ ngũ giác TRONG SUỐT",
            r"cad\exports\holocore_prism_cap.STEP (hoặc .STL)",
            "SLA Clear / Transparent Resin — BẮT BUỘC dặn tiệm: Đánh bóng trong suốt + Phủ UV Clear Coat",
            "1 cái",
            220000,
            "3DMaker.vn / In3DPlus.com (chuyên SLA Clear Resin TP.HCM)",
            ("In3DPlus TP.HCM", "https://in3dplus.com"),
            "Có sẵn rãnh trượt gương 45° đúc liền bên trong. Nếu không thích in Resin có thể cắt laser mica 2mm từ file DXF ở dòng dưới (~50k).",
        ),
        (
            "Cắt Laser tấm gương bán mạ 45° (31x40mm)",
            r"cad\exports\holocore_prism_laser_2mm.DXF",
            "Cắt miếng chữ nhật 31x40mm từ tấm gương bán mạ 50/50 dày 1.5mm (hoặc mica trong 2mm)",
            "1 tấm gương",
            50000,
            "Tiệm cắt Laser Mica khu vực Q.5, Q.10, Tân Bình TP.HCM",
            ("HPTECH Đặt Mạch Q.12", "https://datmachin.com"),
            "File DXF đã có sẵn tấm gương 31x40mm + cả 5 vách + nắp ngũ giác nếu muốn tự ghép bằng mica.",
        ),
    ]

    cur = r0 + 1
    s4_first = cur
    for idx, (item, fpath, spec, qty_lbl, cost, shop, (lbl, url), note) in enumerate(fab_rows, 1):
        fill = WHITE_FILL if idx % 2 == 1 else ZEBRA_FILL
        vals = [idx, item, fpath, spec, qty_lbl, cost, shop, lbl, note]
        ws4.row_dimensions[cur].height = 38
        for ci, v in enumerate(vals, 1):
            c = ws4.cell(cur, ci, v)
            c.fill = fill
            c.border = THIN_BORDER
            c.font = BODY_FONT
            c.alignment = Alignment(vertical="center", horizontal="center" if ci in (1, 5) else ("right" if ci == 6 else "left"), wrap_text=True)
            if ci == 6:
                c.number_format = VND_FMT
            if ci == 8:
                c.hyperlink = url
                c.font = LINK_FONT
        cur += 1

    s4_last = cur - 1
    s4_total_row = cur
    ws4.row_dimensions[cur].height = 26
    ws4.merge_cells(start_row=cur, start_column=1, end_row=cur, end_column=5)
    ws4.cell(cur, 1, "TỔNG CỘNG ĐẶT MẠCH IN PCB + IN 3D + CẮT LASER (TP.HCM)").font = TOTAL_FONT
    ws4.cell(cur, 1).alignment = Alignment(horizontal="right", vertical="center")
    c4 = ws4.cell(cur, 6, f"=SUM(F{s4_first}:F{s4_last})")
    c4.number_format = VND_FMT
    for ci in range(1, 10):
        c = ws4.cell(cur, ci)
        c.fill = TOTAL_FILL
        c.border = THIN_BORDER
        if ci != 1:
            c.font = TOTAL_FONT

    # =========================================================================
    # SHEET 1: Tổng hợp chi phí (đặt đầu tiên)
    # =========================================================================
    ws1 = wb.active
    ws1.title = "1_Tong_Hop_Chi_Phi"
    r0 = style_banner(
        ws1,
        5,
        "TỔNG HỢP DỰ TOÁN MUA LINH KIỆN & GIA CÔNG TOMMM TẠI VIỆT NAM (VNĐ)",
        "Tất cả con số tự động tính bằng công thức Excel liên kết từ 3 sheet chi tiết. Có thể sửa trực tiếp đơn giá ở Sheet 2-4 khi hỏi báo giá thực tế.",
    )
    h1 = ["STT", "Nhóm chi phí", "Sheet chi tiết", "Chi phí dự kiến (VNĐ)", "Ghi chú tiết kiệm / nâng cấp"]
    style_headers(ws1, r0, h1)

    summary_rows = [
        (1, "Module rời (Màn 2.0\" IPS, OLED, Mic, Amp, Loa, Pin, Cáp, Gương 50/50)", "2_Module_Va_Quang_Hoc", f"='2_Module_Va_Quang_Hoc'!G{s2_total_row}", "Mua tại HShop / NShop / Shopee VN (lọc shop TP.HCM giao hỏa tốc)"),
        (2, "Linh kiện hàn trên 3 bo PCB (Main + USB-C + MicroSD, có dự phòng)", "3_Linh_Kien_Han_PCB", f"='3_Linh_Kien_Han_PCB'!J{s3_total_row}", "Mua lẻ tại Thế Giới IC (Thủ Đức) hoặc gửi BOM đặt hàn hộ"),
        (3, "Đặt mạch PCB (2 lớp tại TP.HCM) + In 3D Vỏ/Lăng trụ SLA + Cắt Laser", "4_Dat_Mach_Va_In_3D_TPHCM", f"='4_Dat_Mach_Va_In_3D_TPHCM'!F{s4_total_row}", "Mỗi bo PCB dư 4 tấm dự phòng (cả 3 bo đều là mạch 2 lớp)"),
    ]
    cur = r0 + 1
    s1_first = cur
    for stt, grp, sht, formula, note in summary_rows:
        fill = WHITE_FILL if stt % 2 == 1 else ZEBRA_FILL
        ws1.row_dimensions[cur].height = 28
        for ci, v in enumerate([stt, grp, sht, formula, note], 1):
            c = ws1.cell(cur, ci, v)
            c.fill = fill
            c.border = THIN_BORDER
            c.font = BOLD_FONT if ci == 2 else BODY_FONT
            c.alignment = Alignment(vertical="center", horizontal="center" if ci in (1, 3) else ("right" if ci == 4 else "left"), wrap_text=True)
            if ci == 4:
                c.number_format = VND_FMT
        cur += 1

    s1_last = cur - 1
    ws1.row_dimensions[cur].height = 28
    ws1.merge_cells(start_row=cur, start_column=1, end_row=cur, end_column=3)
    ws1.cell(cur, 1, "TỔNG CHI PHÍ DỰ KIẾN LÀM 1 MÁY HOÀN CHỈNH (MẠCH 2 LỚP)").font = TOTAL_FONT
    ws1.cell(cur, 1).alignment = Alignment(horizontal="right", vertical="center")
    ctot = ws1.cell(cur, 4, f"=SUM(D{s1_first}:D{s1_last})")
    ctot.number_format = VND_FMT
    ws1.cell(cur, 5, "Giá là ước lượng; đặt tối thiểu 5 tấm mỗi bo nên dư 4 bộ phôi PCB.")
    for ci in range(1, 6):
        c = ws1.cell(cur, ci)
        c.fill = TOTAL_FILL
        c.border = THIN_BORDER
        if ci != 1:
            c.font = TOTAL_FONT

    cur += 2
    tips = [
        "MẸO TIẾT KIỆM & ĐẶT HÀNG DỄ NHẤT KHI VỀ TP.HCM:",
        "1) Về mạch in: Nếu sợ tự đặt JLCPCB nước ngoài rắc rối thanh toán, cứ nén thư mục gerbers thành .zip rồi gửi Zalo cho Thế Giới IC, Điện Tử Tương Lai, HPTECH hoặc PCB24H tại TP.HCM — họ nhận chuyển khoản VNĐ và báo giá trọn gói.",
        "2) File đặt mạch: bo chính là hardware\\pcb\\fab\\gerbers.zip (2 lớp, mặt dưới phủ GND). Trước khi gửi, chạy lại run_live_pcb_pipeline.py và chỉ đặt khi báo ERC/DRC = 0.",
        "3) Về hàn linh kiện SMD nhỏ: Có thể mua linh kiện tại Thế Giới IC rồi thuê thợ sửa điện thoại/tiệm hàn SMD khò con ESP32-S3, USBLC6 và TP4056 giúp (chỉ vài chục nghìn, an toàn hơn tự hàn tay).",
    ]
    for i, t in enumerate(tips):
        ws1.merge_cells(start_row=cur + i, start_column=1, end_row=cur + i, end_column=5)
        c = ws1.cell(cur + i, 1, t)
        c.font = BOLD_FONT if i == 0 else BODY_FONT
        c.alignment = Alignment(vertical="center", horizontal="left", wrap_text=True)
        ws1.row_dimensions[cur + i].height = 24 if i == 0 else 28

    for ws in (ws1, ws2, ws3, ws4):
        auto_fit_columns(ws)
    ws1.column_dimensions["B"].width = 48
    ws1.column_dimensions["E"].width = 52
    ws2.column_dimensions["C"].width = 42
    ws4.column_dimensions["C"].width = 42
    ws4.column_dimensions["D"].width = 42
    ws4.column_dimensions["I"].width = 44

    wb.save(OUT_XLSX)
    print(f"Generated Excel -> {OUT_XLSX} ({OUT_XLSX.stat().st_size:,} bytes) | PCB BOM rows={len(pcb_rows)}")


if __name__ == "__main__":
    main()
