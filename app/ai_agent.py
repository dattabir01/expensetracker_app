"""
AI-powered receipt / invoice extraction agent.

Enhancements over v1:
- Richer line-item schema: brand, subcategory, pack_size, flavor, discount, promo flag
- Transaction header: store_name, transaction_time, payment_type, loyalty_id
- Respondent metadata: trip_purpose, planned_vs_impulse, promo_mechanic
- OCR confidence self-reporting (0.0–1.0)
- Source-type classification (paper_scan / pdf / email / screenshot)
- Duplicate-detection hash (SHA-256 of user_id+date+amount+vendor)
"""

import anthropic
import base64
import hashlib
import json
import re
import os
from datetime import date
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

# Load .env relative to this file's location so it works regardless of cwd
load_dotenv(dotenv_path=Path(__file__).parent.parent / ".env", override=True)

# ─── Category taxonomy ────────────────────────────────────────────────────────
CATEGORIES = [
    "Food & Dining",
    "Transportation",
    "Accommodation",
    "Office Supplies",
    "Technology",
    "Healthcare",
    "Entertainment",
    "Utilities",
    "Travel",
    "Other",
]

SUBCATEGORIES = {
    "Food & Dining": [
        "Fresh Produce", "Meat & Seafood", "Dairy & Eggs", "Bakery",
        "Beverages", "Snacks & Confectionery", "Frozen Foods", "Ready Meals",
        "Condiments & Sauces", "Restaurant / Café", "Fast Food", "Grocery Other",
    ],
    "Transportation": ["Fuel", "Taxi / Ride-hail", "Public Transit", "Parking", "Car Rental"],
    "Healthcare": ["Pharmacy", "Medical Consultation", "Lab / Diagnostics", "Optical"],
    "Technology": ["Electronics", "Software / Subscriptions", "Accessories", "Repairs"],
    "Entertainment": ["Cinema", "Gaming", "Events / Concerts", "Streaming"],
    "Travel": ["Flights", "Hotels", "Tour Packages", "Travel Accessories"],
    "Utilities": ["Electricity", "Water", "Internet", "Mobile Top-up"],
    "Other": ["Other"],
}

# ─── Confidence threshold ─────────────────────────────────────────────────────
OCR_CONFIDENCE_THRESHOLD = 0.70   # below this → flag for manual review

# ─── Prompts ──────────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """You are an expert retail receipt data extraction AI for a shopper-measurement
research platform operating in the Middle East (primarily Saudi Arabia).
You extract fully structured data from receipt images, PDFs, e-receipts, and screenshots.
You handle Arabic RTL text, Saudi VAT (15%), and SAR currency.
You are precise about product-level detail: brand, pack size, discount values, and promo labels.
Always respond with ONLY valid JSON — no markdown fences, no explanations."""

EXTRACTION_PROMPT = f"""Extract ALL data from this receipt / invoice image.
Return ONLY one JSON object matching this exact schema:

{{
  "vendor_name":          "string — legal business / chain name",
  "store_name":           "string — specific branch / outlet name (may equal vendor_name)",
  "date":                 "YYYY-MM-DD",
  "transaction_time":     "HH:MM or null",
  "total_amount":         number,
  "currency":             "SAR|USD|EUR|GBP|AED",
  "payment_type":         "cash|card|mada|apple_pay|stc_pay|credit|unknown",
  "loyalty_id":           "string or null — any loyalty/membership card number visible",
  "tax_amount":           number or null,
  "subtotal":             number or null,
  "category":             "exactly one of: {', '.join(CATEGORIES)}",
  "description":          "brief summary of the purchase",
  "trip_purpose":         "weekly_shop|top_up|special_occasion|impulse|work_related|other or null",
  "planned_vs_impulse":   "planned|impulse|mixed or null",
  "promo_mechanic":       "BOGOF|pct_off|cashback|loyalty_pts|meal_deal|none or null",
  "receipt_type":         "paper_scan|pdf|email|screenshot",
  "ocr_confidence":       number between 0.0 and 1.0 — your confidence in accuracy of all extracted fields,
  "line_items": [
    {{
      "product_name":    "string — translated to English if Arabic",
      "brand":           "string or null",
      "manufacturer":    "string or null",
      "barcode":         "string or null",
      "category":        "one of the top-level categories above or null",
      "subcategory":     "string — e.g. Beverages, Fresh Produce, Dairy & Eggs",
      "pack_size":       "string or null — e.g. 500ml, 1kg, 6-pack",
      "flavor":          "string or null",
      "quantity":        number,
      "unit_price":      number,
      "total_price":     number,
      "discount_value":  number or 0,
      "final_price":     number,
      "is_on_promotion": boolean,
      "promo_label":     "string or null — e.g. Buy 2 Get 1, 20% off"
    }}
  ]
}}

Extraction rules:
1. Arabic text: read RTL, translate all vendor/product names to English.
2. Saudi VAT (15%): ضريبة القيمة المضافة = tax_amount.
3. Currency defaults to SAR for Saudi receipts.
4. category must EXACTLY match one of the 10 listed values.
5. ocr_confidence: 1.0 = perfectly clear printed receipt; 0.5 = handwritten/blurry; 0.3 = partial/damaged.
6. If a field is truly not visible, use null — do NOT guess store addresses or barcodes.
7. line_items should list EVERY product line; omit sub-totals and tax lines.
8. final_price = total_price - discount_value.
9. receipt_type: paper_scan if it looks like a photo of a paper receipt; pdf if digital/e-receipt; screenshot if it's a device screenshot; email if it looks like an HTML email receipt."""


# ─── PDF helper ───────────────────────────────────────────────────────────────
def _pdf_to_jpeg_bytes(file_bytes: bytes) -> bytes:
    """Convert first page of PDF to JPEG using PyMuPDF at 2× zoom."""
    import fitz
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    page = doc[0]
    pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0))
    jpeg = pix.tobytes("jpeg")
    doc.close()
    return jpeg


def _pdf_page_count(file_bytes: bytes) -> int:
    """Return total page count of a PDF."""
    try:
        import fitz
        doc = fitz.open(stream=file_bytes, filetype="pdf")
        count = len(doc)
        doc.close()
        return count
    except Exception:
        return 1


# ─── Duplicate-detection hashes ───────────────────────────────────────────────
def compute_file_hash(file_bytes: bytes) -> str:
    """SHA-256 of the raw file bytes — catches byte-identical re-uploads instantly."""
    return hashlib.sha256(file_bytes).hexdigest()


def compute_duplicate_hash(user_id: int, date_str: str, amount: float, vendor: str) -> str:
    """SHA-256 semantic fingerprint — catches same receipt re-photographed/rescanned."""
    raw = f"{user_id}|{date_str}|{round(amount, 2)}|{(vendor or '').strip().lower()}"
    return hashlib.sha256(raw.encode()).hexdigest()


# ─── Main extraction function ─────────────────────────────────────────────────
async def parse_invoice_with_ai(
    file_bytes: bytes,
    media_type: str,
    filename: str,
    user_id: Optional[int] = None,
    file_hash: Optional[str] = None,
) -> dict:
    """
    Parse a receipt / invoice using Claude vision.

    Returns a dict with all extracted fields plus:
      - ``needs_manual_review`` (bool)
      - ``review_reason`` (str | None)
      - ``duplicate_hash`` (str)
      - ``page_count`` (int)

    Raises ``ValueError`` on unrecoverable parse failure.
    """
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY is not set")

    is_pdf = media_type == "application/pdf" or filename.lower().endswith(".pdf")
    page_count = _pdf_page_count(file_bytes) if is_pdf else 1

    # Convert to image bytes for Claude vision
    if is_pdf:
        image_bytes      = _pdf_to_jpeg_bytes(file_bytes)
        image_media_type = "image/jpeg"
    else:
        image_bytes      = file_bytes
        image_media_type = media_type if media_type.startswith("image/") else "image/jpeg"

    image_data = base64.standard_b64encode(image_bytes).decode("utf-8")

    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=[{
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": image_media_type,
                        "data": image_data,
                    },
                },
                {"type": "text", "text": EXTRACTION_PROMPT},
            ],
        }],
    )

    raw_text = message.content[0].text.strip()

    # Strip markdown fences if present
    raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
    raw_text = re.sub(r"\s*```$", "", raw_text)
    raw_text = raw_text.strip()

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as e:
        raise ValueError(f"AI returned invalid JSON: {e}\nRaw: {raw_text[:500]}")

    # ── Normalise / validate ────────────────────────────────────────────────
    data.setdefault("vendor_name",   "Unknown Vendor")
    data.setdefault("store_name",    data.get("vendor_name"))
    data.setdefault("currency",      "SAR")
    data.setdefault("line_items",    [])
    data.setdefault("ocr_confidence", 0.85)
    data.setdefault("receipt_type",  "paper_scan" if not is_pdf else "pdf")
    data.setdefault("payment_type",  "unknown")
    data.setdefault("loyalty_id",    None)
    data.setdefault("transaction_time", None)
    data.setdefault("trip_purpose",  None)
    data.setdefault("planned_vs_impulse", None)
    data.setdefault("promo_mechanic", None)

    if not data.get("total_amount"):
        raise ValueError("AI could not extract total amount from invoice")
    if data.get("category") not in CATEGORIES:
        data["category"] = "Other"

    # Normalise line items
    clean_items = []
    for item in (data.get("line_items") or []):
        qty         = float(item.get("quantity") or 1)
        unit_price  = float(item.get("unit_price") or 0)
        total_price = float(item.get("total_price") or (qty * unit_price))
        discount    = float(item.get("discount_value") or 0)
        final_price = float(item.get("final_price") or (total_price - discount))
        clean_items.append({
            "product_name":    item.get("product_name") or item.get("name", "Unknown"),
            "brand":           item.get("brand"),
            "manufacturer":    item.get("manufacturer"),
            "barcode":         item.get("barcode"),
            "category":        item.get("category"),
            "subcategory":     item.get("subcategory"),
            "pack_size":       item.get("pack_size"),
            "flavor":          item.get("flavor"),
            "quantity":        qty,
            "unit_price":      unit_price,
            "total_price":     total_price,
            "discount_value":  discount,
            "final_price":     final_price,
            "is_on_promotion": bool(item.get("is_on_promotion", discount > 0)),
            "promo_label":     item.get("promo_label"),
        })
    data["line_items"] = clean_items

    # ── OCR quality gate ────────────────────────────────────────────────────
    confidence    = float(data.get("ocr_confidence", 0.85))
    manual_review = confidence < OCR_CONFIDENCE_THRESHOLD
    review_reason = "low_confidence" if manual_review else None

    # ── Duplicate hash ──────────────────────────────────────────────────────
    dup_hash = compute_duplicate_hash(
        user_id   = user_id or 0,
        date_str  = data.get("date") or str(date.today()),
        amount    = float(data.get("total_amount", 0)),
        vendor    = data.get("vendor_name", ""),
    )

    data["needs_manual_review"] = manual_review
    data["review_reason"]       = review_reason
    data["duplicate_hash"]      = dup_hash
    data["page_count"]          = page_count
    data["file_hash"]           = file_hash or compute_file_hash(file_bytes)

    return data
