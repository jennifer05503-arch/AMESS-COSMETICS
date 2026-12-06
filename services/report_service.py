import os
from datetime import datetime
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer,
)
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import cm

from database.db import get_connection

REPORT_FOLDER = "reports"
os.makedirs(REPORT_FOLDER, exist_ok=True)

# ------------------------------------------------------------------
# AMESS Cosmetics gold palette (matches the web theme)
# ------------------------------------------------------------------
AMESS_GOLD       = colors.HexColor("#C8A24A")
AMESS_GOLD_LIGHT = colors.HexColor("#E6C878")
AMESS_GOLD_DEEP  = colors.HexColor("#9A7B2F")
AMESS_ESPRESSO   = colors.HexColor("#16120B")
AMESS_IVORY      = colors.HexColor("#F7F4EC")
AMESS_CREAM      = colors.HexColor("#FBF8F1")
AMESS_BORDER     = colors.HexColor("#D9CDAA")

# Fallbacks used when app_settings has empty / missing values
SHOP_DEFAULTS = {
    "shop_name":  "AMESS COSMETICS",
    "complement": "BEAUTY, SKINCARE & COSMETICS",
    "phone":      "",
    "email":      "",
    "thank_you":  "Thank you for shopping with us!",
    "footer":     "Come again anytime",
    "dev_name":   "HUMMINGBIRD DIGITAL SOLUTIONS",
    "dev_contact": "",
    "currency":   "₵",
}


# ------------------------------------------------------------------
# Shop settings loader — reads whatever the admin saved in Settings
# ------------------------------------------------------------------
def _load_shop_settings():
    """
    Read the receipt/shop fields the admin configured on the Settings
    page. Falls back to AMESS Cosmetics defaults if the table is
    missing, empty, or any field is blank.
    """
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT receipt_shop_name, receipt_complement, receipt_phone,
                   receipt_email, receipt_thank_you, receipt_footer,
                   receipt_dev_name, receipt_dev_contact, currency_symbol
            FROM app_settings
            LIMIT 1
        """)
        row = cursor.fetchone()
        conn.close()
        if row:
            return {
                "shop_name":   row[0] or SHOP_DEFAULTS["shop_name"],
                "complement":  row[1] or SHOP_DEFAULTS["complement"],
                "phone":       row[2] or SHOP_DEFAULTS["phone"],
                "email":       row[3] or SHOP_DEFAULTS["email"],
                "thank_you":   row[4] or SHOP_DEFAULTS["thank_you"],
                "footer":      row[5] or SHOP_DEFAULTS["footer"],
                "dev_name":    row[6] or SHOP_DEFAULTS["dev_name"],
                "dev_contact": row[7] or SHOP_DEFAULTS["dev_contact"],
                "currency":    row[8] or SHOP_DEFAULTS["currency"],
            }
    except Exception as e:
        print(f"[report] Could not load shop settings, using defaults: {e}")
    return dict(SHOP_DEFAULTS)


# ------------------------------------------------------------------
# PDF building blocks shared by both report functions
# ------------------------------------------------------------------
def _paragraph_styles(styles):
    """Custom paragraph styles matching the AMESS gold theme."""
    return {
        "title": ParagraphStyle(
            "AmessTitle", parent=styles["Title"],
            textColor=AMESS_GOLD_DEEP, fontSize=20, leading=24,
            alignment=1, spaceAfter=2,
        ),
        "tagline": ParagraphStyle(
            "AmessTagline", parent=styles["Normal"],
            textColor=AMESS_GOLD_DEEP, fontSize=10, leading=13,
            alignment=1, spaceAfter=2,
        ),
        "contact": ParagraphStyle(
            "AmessContact", parent=styles["Normal"],
            textColor=AMESS_ESPRESSO, fontSize=8.5, leading=11,
            alignment=1,
        ),
        "subtitle": ParagraphStyle(
            "AmessSubtitle", parent=styles["Heading2"],
            textColor=AMESS_ESPRESSO, fontSize=13, leading=16,
            alignment=1, spaceBefore=8, spaceAfter=8,
        ),
        "section": ParagraphStyle(
            "AmessSection", parent=styles["Heading3"],
            textColor=AMESS_GOLD_DEEP, fontSize=11, leading=14,
            spaceBefore=6, spaceAfter=4,
        ),
        "center": ParagraphStyle(
            "AmessCenter", parent=styles["Normal"],
            fontSize=9, leading=12, alignment=1,
        ),
        "italic_center": ParagraphStyle(
            "AmessItal", parent=styles["Normal"],
            fontSize=9, leading=12, alignment=1,
            textColor=AMESS_GOLD_DEEP,
        ),
        "small_center": ParagraphStyle(
            "AmessSmall", parent=styles["Normal"],
            fontSize=7.5, leading=10, alignment=1,
            textColor=colors.grey,
        ),
    }


def _build_header(elements, styles, shop, subtitle):
    """Shop identity block: name, tagline, contact, report title."""
    P = _paragraph_styles(styles)
    elements.append(Paragraph(shop["shop_name"], P["title"]))
    if shop["complement"]:
        elements.append(Paragraph(shop["complement"], P["tagline"]))

    contact_bits = []
    if shop["phone"]:
        contact_bits.append(f"Tel: {shop['phone']}")
    if shop["email"]:
        contact_bits.append(shop["email"])
    if contact_bits:
        elements.append(Paragraph("  ·  ".join(contact_bits), P["contact"]))

    elements.append(Spacer(1, 10))
    elements.append(Paragraph(subtitle, P["subtitle"]))
    elements.append(Spacer(1, 6))


def _build_footer(elements, styles, shop):
    """Thank-you, closing note, timestamp, and powered-by credit."""
    P = _paragraph_styles(styles)
    elements.append(Spacer(1, 18))
    if shop["thank_you"]:
        elements.append(Paragraph(f"<i>{shop['thank_you']}</i>", P["italic_center"]))
    if shop["footer"]:
        elements.append(Paragraph(shop["footer"], P["center"]))
    elements.append(Spacer(1, 8))
    elements.append(Paragraph(
        f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        P["small_center"],
    ))
    if shop["dev_name"]:
        line = f"Powered by <b>{shop['dev_name']}</b>"
        if shop["dev_contact"]:
            line += f"  ·  {shop['dev_contact']}"
        elements.append(Paragraph(line, P["small_center"]))


def _build_table_style():
    """AMESS gold-theme table styling."""
    return TableStyle([
        # Header row
        ("BACKGROUND",    (0, 0),  (-1, 0),  AMESS_ESPRESSO),
        ("TEXTCOLOR",     (0, 0),  (-1, 0),  AMESS_GOLD_LIGHT),
        ("FONTNAME",      (0, 0),  (-1, 0),  "Helvetica-Bold"),
        # Body rows
        ("FONTNAME",      (0, 1),  (-1, -2), "Helvetica"),
        ("FONTSIZE",      (0, 0),  (-1, -1), 8),
        ("VALIGN",        (0, 0),  (-1, -1), "MIDDLE"),
        ("ALIGN",         (3, 1),  (6, -2),  "CENTER"),
        ("ALIGN",         (3, -1), (6, -1),  "CENTER"),
        ("GRID",          (0, 0),  (-1, -1), 0.3, AMESS_BORDER),
        # Alternating cream rows
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, AMESS_CREAM]),
        # Totals row
        ("BACKGROUND",    (0, -1), (-1, -1), AMESS_IVORY),
        ("TEXTCOLOR",     (0, -1), (-1, -1), AMESS_GOLD_DEEP),
        ("FONTNAME",      (0, -1), (-1, -1), "Helvetica-Bold"),
        ("LINEABOVE",     (0, -1), (-1, -1), 1.0, AMESS_GOLD),
    ])


# ------------------------------------------------------------------
# Report 1 — Today's sales
# ------------------------------------------------------------------
def generate_sales_report():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT 
            products.name,
            products.brand,
            sales_items.quantity,
            (sales_items.quantity * sales_items.selling_price) AS total,
            sales_items.profit,
            purchase_batches.id AS batch_id,
            purchase_batches.cost_price,
            sales.date,
            sales.payment_method,
            sales.cheque_number
        FROM sales
        JOIN sales_items ON sales.id = sales_items.sale_id
        JOIN products ON products.id = sales_items.product_id
        JOIN purchase_batches ON purchase_batches.id = sales_items.batch_id
        WHERE DATE(sales.date) = DATE('now','localtime')
        AND sales.reversed = 0
        ORDER BY sales.date DESC
    """)

    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return None

    shop = _load_shop_settings()
    currency = shop["currency"]

    total_qty    = sum(r[2] for r in rows)
    total_sales  = sum(r[3] for r in rows)
    total_profit = sum(r[4] for r in rows)

    payment_totals = {}
    for r in rows:
        method = r[8] if len(r) > 8 else "cash"
        payment_totals[method] = payment_totals.get(method, 0) + r[3]

    today_str = datetime.now().strftime("%Y-%m-%d")
    filename = os.path.join(REPORT_FOLDER, f"amess_sales_{today_str}.pdf")

    styles = getSampleStyleSheet()
    P = _paragraph_styles(styles)
    elements = []

    _build_header(elements, styles, shop, f"Daily Sales Report — {today_str}")

    # Summary
    elements.append(Paragraph("SALES SUMMARY", P["section"]))
    elements.append(Paragraph(f"Total Items Sold: <b>{total_qty}</b>", styles["Normal"]))
    elements.append(Paragraph(f"Total Sales: <b>{currency}{total_sales:.2f}</b>", styles["Normal"]))
    elements.append(Paragraph(f"Total Profit: <b>{currency}{total_profit:.2f}</b>", styles["Normal"]))
    elements.append(Spacer(1, 10))

    # Payment breakdown
    elements.append(Paragraph("PAYMENT BREAKDOWN", P["section"]))
    for method, amount in payment_totals.items():
        if method == "cash":
            elements.append(Paragraph(f"💵 Cash: {currency}{amount:.2f}", styles["Normal"]))
        elif method == "momo":
            elements.append(Paragraph(f"📱 Mobile Money: {currency}{amount:.2f}", styles["Normal"]))
        elif method == "cheque":
            elements.append(Paragraph(f"📝 Cheque: {currency}{amount:.2f}", styles["Normal"]))
        else:
            elements.append(Paragraph(f"{method.title()}: {currency}{amount:.2f}", styles["Normal"]))
    elements.append(Spacer(1, 16))

    # Table
    table_data = [
        ["Product", "Brand", "Batch", "Qty",
         f"Cost ({currency})", f"Total ({currency})", f"Profit ({currency})",
         "Payment", "Time"]
    ]

    for r in rows:
        time_str = str(r[7]).split(" ")[1] if " " in str(r[7]) else str(r[7])
        method = r[8] if len(r) > 8 else "cash"
        if method == "cash":
            payment_display = "Cash"
        elif method == "momo":
            payment_display = "MoMo"
        elif method == "cheque":
            cheque_num = r[9] if len(r) > 9 else ""
            payment_display = f"Cheque #{cheque_num[:10]}" if cheque_num else "Cheque"
        else:
            payment_display = method.title()

        table_data.append([
            r[0][:25] + "..." if len(r[0]) > 25 else r[0],
            r[1] or "-",
            f"#{r[5]}",
            r[2],
            f"{r[6]:.2f}",
            f"{r[3]:.2f}",
            f"{r[4]:.2f}",
            payment_display,
            time_str,
        ])

    table_data.append([
        "TOTAL", "", "", total_qty, "",
        f"{total_sales:.2f}", f"{total_profit:.2f}", "", ""
    ])

    col_widths = [5*cm, 3.5*cm, 2*cm, 1.5*cm,
                  2.5*cm, 2.5*cm, 2.5*cm, 2.5*cm, 2.5*cm]
    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(_build_table_style())
    elements.append(table)

    _build_footer(elements, styles, shop)

    doc = SimpleDocTemplate(filename, pagesize=A4)
    doc.build(elements)
    return filename


# ------------------------------------------------------------------
# Report 2 — Sales by date range
# ------------------------------------------------------------------
def generate_sales_report_by_date_range(start_date, end_date):
    """
    Generate sales report for a date range with payment information.
    Uses the same AMESS shop settings and gold theme as the daily report.
    """
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT 
            products.name,
            products.brand,
            sales_items.quantity,
            (sales_items.quantity * sales_items.selling_price) AS total,
            sales_items.profit,
            purchase_batches.id AS batch_id,
            purchase_batches.cost_price,
            sales.date,
            sales.payment_method,
            sales.cheque_number,
            sales.id AS sale_id
        FROM sales
        JOIN sales_items ON sales.id = sales_items.sale_id
        JOIN products ON products.id = sales_items.product_id
        JOIN purchase_batches ON purchase_batches.id = sales_items.batch_id
        WHERE DATE(sales.date) BETWEEN %s AND %s
        AND sales.reversed = 0
        ORDER BY sales.date DESC
    """, (start_date, end_date))

    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return None

    shop = _load_shop_settings()
    currency = shop["currency"]

    total_qty    = sum(r[2] for r in rows)
    total_sales  = sum(r[3] for r in rows)
    total_profit = sum(r[4] for r in rows)

    # Sum totals per sale (each sale row is per-item, so dedupe by sale_id)
    payment_totals = {}
    unique_sales = set()
    for r in rows:
        method = r[8] if len(r) > 8 else "cash"
        sale_id = r[10] if len(r) > 10 else None
        if sale_id not in unique_sales:
            unique_sales.add(sale_id)
            payment_totals[method] = payment_totals.get(method, 0) + r[3]

    start_str = start_date.strftime("%Y-%m-%d") if hasattr(start_date, "strftime") else str(start_date)
    end_str   = end_date.strftime("%Y-%m-%d")   if hasattr(end_date,   "strftime") else str(end_date)
    filename = os.path.join(REPORT_FOLDER, f"amess_sales_{start_str}_to_{end_str}.pdf")

    styles = getSampleStyleSheet()
    P = _paragraph_styles(styles)
    elements = []

    _build_header(elements, styles, shop, f"Sales Report — {start_str} to {end_str}")

    # Summary
    elements.append(Paragraph("SALES SUMMARY", P["section"]))
    elements.append(Paragraph(f"Total Items Sold: <b>{total_qty}</b>", styles["Normal"]))
    elements.append(Paragraph(f"Total Sales: <b>{currency}{total_sales:.2f}</b>", styles["Normal"]))
    elements.append(Paragraph(f"Total Profit: <b>{currency}{total_profit:.2f}</b>", styles["Normal"]))
    elements.append(Spacer(1, 10))

    # Payment breakdown
    elements.append(Paragraph("PAYMENT BREAKDOWN", P["section"]))
    for method, amount in payment_totals.items():
        if method == "cash":
            elements.append(Paragraph(f"💵 Cash: {currency}{amount:.2f}", styles["Normal"]))
        elif method == "momo":
            elements.append(Paragraph(f"📱 Mobile Money: {currency}{amount:.2f}", styles["Normal"]))
        elif method == "cheque":
            elements.append(Paragraph(f"📝 Cheque: {currency}{amount:.2f}", styles["Normal"]))
        else:
            elements.append(Paragraph(f"{method.title()}: {currency}{amount:.2f}", styles["Normal"]))
    elements.append(Spacer(1, 16))

    # Table
    table_data = [
        ["Date", "Product", "Brand", "Batch", "Qty",
         f"Total ({currency})", f"Profit ({currency})", "Payment"]
    ]

    for r in rows:
        date_str = r[7].strftime("%Y-%m-%d %H:%M") if hasattr(r[7], "strftime") else str(r[7])[:16]
        method = r[8] if len(r) > 8 else "cash"
        if method == "cash":
            payment_display = "Cash"
        elif method == "momo":
            payment_display = "MoMo"
        elif method == "cheque":
            cheque_num = r[9] if len(r) > 9 else ""
            payment_display = f"Cheque #{cheque_num[:10]}" if cheque_num else "Cheque"
        else:
            payment_display = method.title()

        table_data.append([
            date_str,
            r[0][:20] + "..." if len(r[0]) > 20 else r[0],
            r[1] or "-",
            f"#{r[5]}",
            r[2],
            f"{r[3]:.2f}",
            f"{r[4]:.2f}",
            payment_display,
        ])

    table_data.append([
        "TOTAL", "", "", "", total_qty,
        f"{total_sales:.2f}", f"{total_profit:.2f}", ""
    ])

    col_widths = [4*cm, 5*cm, 3.5*cm, 2*cm, 1.5*cm,
                  2.5*cm, 2.5*cm, 2.5*cm]
    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(_build_table_style())
    elements.append(table)

    _build_footer(elements, styles, shop)

    doc = SimpleDocTemplate(filename, pagesize=A4)
    doc.build(elements)
    return filename