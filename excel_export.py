import io
from datetime import date, datetime
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter


def date_to_excel_serial(d):
    """Convert Python date to Excel serial number (1900 date system)."""
    epoch = date(1899, 12, 30)
    return (d - epoch).days


def format_price(price):
    """Return price as a whole-number value so Excel can calculate with it.
    Empty string for no-flight days."""
    if price is None:
        return ""
    return round(float(price))


def build_excel(rows, origin, destination, collection_date=None):
    """
    Build Excel file matching the example format.
    rows: list of dicts with keys: date, weekday, price_outbound, price_inbound,
          days_to_departure, collection_date
    Returns bytes of .xlsx file.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "Prices"
    _fill_sheet(ws, rows, origin, destination, collection_date)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


def build_excel_multi(routes_data):
    """
    One workbook, one sheet per route.
    routes_data: list of (origin, destination, rows, collection_date_or_None).
    Returns bytes of .xlsx file.
    """
    wb = Workbook()
    wb.remove(wb.active)
    for origin, destination, rows, collection_date in routes_data:
        ws = wb.create_sheet(title=f"{origin}-{destination}"[:31])
        _fill_sheet(ws, rows, origin, destination, collection_date)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


def format_transfer(minutes, display_str=None):
    """Transfer time as the site shows it ("14h:25m"). Prefers the site's own
    string; falls back to formatting the computed minutes."""
    if display_str:
        return display_str
    if minutes is None:
        return ""
    return f"{minutes // 60:02d}h:{minutes % 60:02d}m"


def build_transit_excel(rows, origin, destination, collection_date=None):
    """One sheet for one connecting (transit) route direction."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Transit"
    _fill_transit_sheet(ws, rows, origin, destination, collection_date)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


def build_transit_excel_multi(routes_data):
    """
    One workbook, one sheet per transit route.
    routes_data: list of (origin, destination, via, rows, collection_date_or_None).
    """
    wb = Workbook()
    wb.remove(wb.active)
    for origin, destination, via, rows, collection_date in routes_data:
        title = f"{origin}-{via}-{destination}" if via else f"{origin}-{destination}"
        ws = wb.create_sheet(title=title[:31])
        _fill_transit_sheet(ws, rows, origin, destination, collection_date)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


def _fill_transit_sheet(ws, rows, origin, destination, collection_date=None):
    """Connecting-route sheet: leg dates, hub, transfer time, itinerary prices
    (Base/Optimal) and the per-leg tariff breakdown."""
    if collection_date is None:
        collection_date = datetime.now().date()

    header_font = Font(name="Arial", bold=True)

    # ── Row 1: group headers ───────────────────────────────────────────────
    ws["A1"] = "Date Leg 1"
    ws["B1"] = "Weekday"
    ws["C1"] = "Date Leg 2"
    ws["D1"] = "Via"
    ws["E1"] = "Transfer"
    ws["F1"] = "Centrum Air "
    ws["H1"] = "Leg 1 Tariff"
    ws["L1"] = "Leg 2 Tariff"
    ws["P1"] = "Days to Departure"
    ws["Q1"] = "One-way compare"
    for col in ("A", "B", "C", "D", "E", "F", "H", "L", "P", "Q"):
        ws[f"{col}1"].font = header_font

    # ── Row 2: sub-headers + collection date ───────────────────────────────
    ws["F2"] = f"{origin}-{destination} (BASE)"
    ws["G2"] = f"{origin}-{destination} (OPTIMAL)"
    ws["H2"] = "Flight"
    ws["I2"] = "Segment"
    ws["J2"] = "Class"
    ws["K2"] = "Fare"
    ws["L2"] = "Flight"
    ws["M2"] = "Segment"
    ws["N2"] = "Class"
    ws["O2"] = "Fare"
    ws["P2"] = date_to_excel_serial(collection_date)
    ws["P2"].number_format = "DD/MM/YYYY"
    ws["Q2"] = "Leg 1 OW"
    ws["R2"] = "Leg 2 OW"
    ws["S2"] = "OW+OW"
    ws["T2"] = "Diff Base"
    ws["U2"] = "Diff Optimal"
    for col in ("F", "G", "H", "I", "J", "K", "L", "M", "N", "O",
                "Q", "R", "S", "T", "U"):
        ws[f"{col}2"].font = header_font

    # ── Data rows (starting row 3) ─────────────────────────────────────────
    for i, row in enumerate(rows, start=3):
        d = row["flight_date"]
        ws.cell(row=i, column=1).value = date_to_excel_serial(d)
        ws.cell(row=i, column=1).number_format = "DD/MM/YYYY"
        ws.cell(row=i, column=2).value = row.get("weekday")
        d2 = row.get("flight_date_leg2")
        if d2:
            ws.cell(row=i, column=3).value = date_to_excel_serial(d2)
            ws.cell(row=i, column=3).number_format = "DD/MM/YYYY"
        ws.cell(row=i, column=4).value = row.get("via")
        ws.cell(row=i, column=5).value = format_transfer(
            row.get("transfer_minutes"), row.get("transfer_str"))

        for col, key in ((6, "price_base"), (7, "price_optimal"),
                         (11, "seg1_amount"), (15, "seg2_amount"),
                         (17, "leg1_ow"), (18, "leg2_ow"), (19, "ow_total"),
                         (20, "diff_base"), (21, "diff_optimal")):
            value = format_price(row.get(key))
            ws.cell(row=i, column=col).value = value
            if value != "":
                ws.cell(row=i, column=col).number_format = "0"

        ws.cell(row=i, column=8).value = row.get("seg1_flight")
        ws.cell(row=i, column=9).value = row.get("seg1_code")
        ws.cell(row=i, column=10).value = row.get("seg1_fareclass")
        ws.cell(row=i, column=12).value = row.get("seg2_flight")
        ws.cell(row=i, column=13).value = row.get("seg2_code")
        ws.cell(row=i, column=14).value = row.get("seg2_fareclass")
        ws.cell(row=i, column=16).value = row.get(
            "days_to_departure", (d - collection_date).days)

    # ── Column widths ──────────────────────────────────────────────────────
    widths = {"A": 14, "B": 10, "C": 14, "D": 8, "E": 12, "F": 20, "G": 22,
              "H": 10, "I": 12, "J": 12, "K": 10, "L": 10, "M": 12, "N": 12,
              "O": 10, "P": 18, "Q": 10, "R": 10, "S": 10, "T": 10, "U": 12}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width


def _fill_sheet(ws, rows, origin, destination, collection_date=None):
    if collection_date is None:
        collection_date = datetime.now().date()

    col_date = date_to_excel_serial(collection_date)

    # Header style
    header_font = Font(name="Arial", bold=True)
    center_align = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin"),
    )

    # ── Row 1: column headers ──────────────────────────────────────────────
    ws["A1"] = "Date "
    ws["B1"] = "Weekday"
    ws["C1"] = "Centrum Air "
    ws["D1"] = ""
    ws["E1"] = ""
    ws["F1"] = ""
    ws["G1"] = "Days to Departure"

    for cell in [ws["A1"], ws["B1"], ws["C1"], ws["G1"]]:
        cell.font = header_font

    # ── Row 2: direction sub-headers + collection date ─────────────────────
    ws["A2"] = ""
    ws["B2"] = ""
    ws["C2"] = f"{origin}-{destination} (BASE)"
    ws["D2"] = f"{destination}-{origin} (BASE)"
    ws["E2"] = f"{origin}-{destination} (OPTIMAL)"
    ws["F2"] = f"{destination}-{origin} (OPTIMAL)"
    ws["G2"] = col_date

    for cell in [ws["C2"], ws["D2"], ws["E2"], ws["F2"]]:
        cell.font = header_font

    # Style G2 as a date number (Excel date serial)
    ws["G2"].number_format = "DD/MM/YYYY"

    # ── Data rows (starting row 3) ─────────────────────────────────────────
    for i, row in enumerate(rows, start=3):
        d = row["date"]
        serial = date_to_excel_serial(d)
        price_out = format_price(row.get("price_outbound"))
        price_in = format_price(row.get("price_inbound"))
        price_out_opt = format_price(row.get("price_outbound_optimal"))
        price_in_opt = format_price(row.get("price_inbound_optimal"))
        dtd = row.get("days_to_departure", (d - collection_date).days)

        ws.cell(row=i, column=1).value = serial
        ws.cell(row=i, column=2).value = row["weekday"]
        ws.cell(row=i, column=3).value = price_out
        ws.cell(row=i, column=4).value = price_in
        ws.cell(row=i, column=5).value = price_out_opt
        ws.cell(row=i, column=6).value = price_in_opt
        ws.cell(row=i, column=7).value = dtd

        # Date serial formatting
        ws.cell(row=i, column=1).number_format = "DD/MM/YYYY"

        # Numeric price formatting (whole numbers) — only when a price exists
        if price_out != "":
            ws.cell(row=i, column=3).number_format = "0"
        if price_in != "":
            ws.cell(row=i, column=4).number_format = "0"
        if price_out_opt != "":
            ws.cell(row=i, column=5).number_format = "0"
        if price_in_opt != "":
            ws.cell(row=i, column=6).number_format = "0"

    # ── Column widths ──────────────────────────────────────────────────────
    ws.column_dimensions["A"].width = 14
    ws.column_dimensions["B"].width = 10
    ws.column_dimensions["C"].width = 20
    ws.column_dimensions["D"].width = 20
    ws.column_dimensions["E"].width = 20
    ws.column_dimensions["F"].width = 20
    ws.column_dimensions["G"].width = 18
