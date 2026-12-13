import os
import threading
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from datetime import datetime

# --------------------------- SHOP INFO ---------------------------
SHOP_NAME = "TOMFRIMP MOBICOM SOLUTIONS"
COMPLEMENT = "HOME OF COMPUTER, PHONES, AND ACCESSORIES"
PHONE = "0246418380"
EMAIL = "frimpongt97@gmail.com"

# --------------------------- DEVELOPER INFO ---------------------------
DEV_NAME = "HUMMINGBIRD DIGITAL SOLUTIONS"
DEV_CONTACT = "0533052562 / 0201404188"

RECEIPTS_DIR = "receipts"
os.makedirs(RECEIPTS_DIR, exist_ok=True)


def _get_receipt_config():
    """Current receipt config. Reads from app_settings when available;
    falls back to module constants on any error."""
    cfg = {
        'shop_name':   SHOP_NAME,
        'complement':  COMPLEMENT,
        'phone':       PHONE,
        'email':       EMAIL,
        'dev_name':    DEV_NAME,
        'dev_contact': DEV_CONTACT,
        'thank_you':   'Thank you for shopping with us!',
        'footer':      'Come again anytime \u2764\uFE0F',
    }
    try:
        from services.settings_service import get_app_settings
        s = get_app_settings() or {}
        pairs = [
            ('receipt_shop_name',   'shop_name'),
            ('receipt_complement',  'complement'),
            ('receipt_phone',       'phone'),
            ('receipt_email',       'email'),
            ('receipt_dev_name',    'dev_name'),
            ('receipt_dev_contact', 'dev_contact'),
            ('receipt_thank_you',   'thank_you'),
            ('receipt_footer',      'footer'),
        ]
        for src, dst in pairs:
            v = s.get(src)
            if v:
                cfg[dst] = v
    except Exception as e:
        print(f"[receipt] app_settings read failed: {e}")
    return cfg


# ==============================================================
# THERMAL RECEIPT GENERATOR (80mm PROFESSIONAL STYLE)
# ==============================================================
def generate_receipt_multi(cart_items, total, payment_method='cash', cheque_number=None):
    """
    Generates a professional thermal-style 80mm receipt.
    cart_items: list of cart items from SalesPage, each containing:
        - product: dict (name, brand, etc.)
        - selected_batches: list of dicts with keys "batch" and "qty"
        - discount: discount applied to this product
        - final: final total for this product (not used directly, we compute per batch)
    total: grand total of the sale
    payment_method: 'cash', 'momo', or 'cheque'
    cheque_number: cheque number if payment_method is 'cheque'
    Returns: (filepath, preview_text)
    """
    cfg = _get_receipt_config()
    SHOP_NAME      = cfg['shop_name']
    COMPLEMENT     = cfg['complement']
    PHONE          = cfg['phone']
    EMAIL          = cfg['email']
    DEV_NAME       = cfg['dev_name']
    DEV_CONTACT    = cfg['dev_contact']
    THANK_YOU      = cfg['thank_you']
    FOOTER_NOTE    = cfg['footer']

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d %H:%M")
    receipt_no = now.strftime("%Y%m%d%H%M%S")

    filename = os.path.join(RECEIPTS_DIR, f"receipt_{receipt_no}.pdf")

    # ---------------- THERMAL SIZE ----------------
    width = 80 * mm
    height = 280 * mm
    c = canvas.Canvas(filename, pagesize=(width, height))

    y = height - 8 * mm
    center = width / 2

    def divider(style="solid"):
        nonlocal y
        c.setFont("Helvetica", 8)
        line = "-" * 32 if style == "solid" else "." * 32
        c.drawCentredString(center, y, line)
        y -= 5 * mm

    def space(h=3):
        nonlocal y
        y -= h * mm

    # ---------------- HEADER ----------------
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(center, y, SHOP_NAME)
    y -= 5 * mm

    c.setFont("Helvetica", 8)
    c.drawCentredString(center, y, COMPLEMENT)
    y -= 4 * mm

    c.drawCentredString(center, y, f"Tel: {PHONE}")
    y -= 4 * mm
    c.drawCentredString(center, y, EMAIL)
    y -= 5 * mm

    divider()

    # ---------------- RECEIPT INFO ----------------
    c.setFont("Helvetica", 8)
    c.drawString(5 * mm, y, f"Receipt No: {receipt_no}")
    y -= 4 * mm
    c.drawString(5 * mm, y, f"Date: {date_str}")
    y -= 5 * mm

    divider("dot")

    # ---------------- ITEMS HEADER ----------------
    c.setFont("Helvetica-Bold", 8)
    c.drawString(5 * mm, y, "Item / Batch")
    c.drawRightString(width - 5 * mm, y, "Total")
    y -= 4 * mm

    divider("dot")

    preview_lines = [
        SHOP_NAME,
        COMPLEMENT,
        f"Tel: {PHONE}",
        EMAIL,
        "-" * 32
    ]

    # ---------------- PRODUCTS WITH BATCHES ----------------
    for item in cart_items:
        product = item["product"]
        name = product["name"]
        brand = product.get("brand", "")
        discount = item.get("discount", 0)
        selected_batches = item.get("selected_batches", [])

        # For each batch in this product, print a line
        for sb in selected_batches:
            batch = sb["batch"]
            batch_id = batch.get("batch_id", "?")
            qty = sb["qty"]
            price = batch["selling_price"]   # USE BATCH SELLING PRICE
            subtotal = qty * price

            # Product name + batch ID
            c.setFont("Helvetica-Bold", 8)
            c.drawString(5 * mm, y, f"{name} ({brand})" if brand else name)
            y -= 4 * mm

            c.setFont("Helvetica", 7)
            c.drawString(5 * mm, y, f"  Batch: {batch_id} | {qty} x ₵{price:.2f}")
            c.drawRightString(width - 5 * mm, y, f"₵{subtotal:.2f}")
            y -= 4 * mm

            # Add to preview
            preview_lines.append(f"{name} ({brand})" if brand else name)
            preview_lines.append(f"  Batch {batch_id}: {qty} x ₵{price:.2f} = ₵{subtotal:.2f}")

        # Discount line for this product (if any)
        if discount > 0:
            c.setFont("Helvetica", 7)
            c.drawString(5 * mm, y, "Discount")
            c.drawRightString(width - 5 * mm, y, f"-₵{discount:.2f}")
            y -= 4 * mm
            preview_lines.append(f"  Discount: -₵{discount:.2f}")

        divider("dot")

    # ---------------- TOTAL ----------------
    space(2)
    divider()

    c.setFont("Helvetica-Bold", 11)
    c.drawString(5 * mm, y, "TOTAL")
    c.drawRightString(width - 5 * mm, y, f"₵{total:.2f}")
    y -= 6 * mm

    divider()

    # ---------------- PAYMENT INFORMATION ----------------
    c.setFont("Helvetica-Bold", 9)
    c.drawString(5 * mm, y, "PAYMENT METHOD:")
    y -= 4 * mm
    
    c.setFont("Helvetica", 9)
    if payment_method == 'cash':
        payment_display = "💵 CASH"
    elif payment_method == 'momo':
        payment_display = "📱 MOBILE MONEY"
    elif payment_method == 'cheque':
        payment_display = f"📝 CHEQUE"
        c.drawString(5 * mm, y, payment_display)
        y -= 4 * mm
        c.drawString(5 * mm, y, f"   Cheque #: {cheque_number}")
    else:
        payment_display = "UNKNOWN"
        c.drawString(5 * mm, y, payment_display)
    
    if payment_method != 'cheque':
        c.drawString(5 * mm, y, payment_display)
    
    y -= 5 * mm
    
    divider()

    # ---------------- FOOTER ----------------
    c.setFont("Helvetica", 8)
    c.drawCentredString(center, y, f"{date_str}")
    y -= 5 * mm

    c.setFont("Helvetica-Oblique", 9)
    c.drawCentredString(center, y, THANK_YOU)
    y -= 6 * mm
    divider("dot")

    # ---------------- DEVELOPER FOOTER ----------------
    c.setFont("Helvetica", 7)
    c.drawCentredString(center, y, "Powered by")
    y -= 4 * mm

    c.setFont("Helvetica-Bold", 8)
    c.drawCentredString(center, y, DEV_NAME)
    y -= 4 * mm

    c.setFont("Helvetica", 7)
    c.drawCentredString(center, y, DEV_CONTACT)

    threading.Thread(target=c.save).start()

    # ---------------- PREVIEW TEXT ----------------
    preview_lines.append("-" * 32)
    preview_lines.append(f"TOTAL: ₵{total:.2f}")
    
    # Add payment info to preview
    if payment_method == 'cash':
        preview_lines.append("PAYMENT: CASH")
    elif payment_method == 'momo':
        preview_lines.append("PAYMENT: MOBILE MONEY")
    elif payment_method == 'cheque':
        preview_lines.append(f"PAYMENT: CHEQUE #{cheque_number}")
    
    preview_lines.append(date_str)
    preview_lines.append(THANK_YOU)
    preview_lines.append(FOOTER_NOTE)
    preview_lines.append("-" * 32)
    preview_lines.append(DEV_NAME)
    preview_lines.append(DEV_CONTACT)

    preview = "\n".join(preview_lines)

    return filename, preview