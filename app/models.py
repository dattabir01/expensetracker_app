from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, Text, Enum, Boolean
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from .database import Base
import enum


# ─── Enumerations ─────────────────────────────────────────────────────────────

class InvoiceStatus(str, enum.Enum):
    pending    = "pending"
    processing = "processing"
    processed  = "processed"
    failed     = "failed"


class UserRole(str, enum.Enum):
    """RBAC roles — determines which dashboard views and exports are accessible."""
    admin            = "admin"
    analyst          = "analyst"
    category_manager = "category_manager"
    store_manager    = "store_manager"


class ReceiptSource(str, enum.Enum):
    """Origin channel of the ingested receipt."""
    paper_scan = "paper_scan"
    pdf        = "pdf"
    email      = "email"
    screenshot = "screenshot"


class TripPurpose(str, enum.Enum):
    weekly_shop       = "weekly_shop"
    top_up            = "top_up"
    special_occasion  = "special_occasion"
    impulse           = "impulse"
    work_related      = "work_related"
    other             = "other"


# ─── Core User ────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id              = Column(Integer, primary_key=True, index=True)
    username        = Column(String(50),  unique=True, index=True, nullable=False)
    email           = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name       = Column(String(255))
    is_admin        = Column(Boolean, default=False, nullable=False, server_default="0")
    # RBAC role — coexists with is_admin flag for backwards compatibility
    role            = Column(String(30), default=UserRole.analyst, nullable=False, server_default="analyst")
    # Respondent metadata (for shopper-panel context)
    region          = Column(String(100))          # e.g. "Riyadh", "Jeddah"
    shopper_segment = Column(String(100))          # e.g. "Family", "Single", "Young Professional"
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

    invoices = relationship("Invoice", back_populates="user")
    expenses = relationship("Expense", back_populates="user")


# ─── Invoice (receipt image / PDF header) ─────────────────────────────────────

class Invoice(Base):
    __tablename__ = "invoices"

    id                = Column(Integer, primary_key=True, index=True)
    user_id           = Column(Integer, ForeignKey("users.id"), nullable=False)
    filename          = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_type         = Column(String(50))
    upload_date       = Column(DateTime(timezone=True), server_default=func.now())
    status            = Column(String(20), default="pending")
    error_message     = Column(Text)
    # Ingestion pipeline metadata
    source_type       = Column(String(20), default=ReceiptSource.paper_scan)
    page_count        = Column(Integer, default=1)       # multi-page stitch support
    parent_invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=True)  # for stitched pages
    file_hash         = Column(String(64), index=True)   # SHA-256 of raw file bytes for exact-duplicate detection

    user     = relationship("User", back_populates="invoices")
    expense  = relationship("Expense", back_populates="invoice", uselist=False)
    children = relationship("Invoice", foreign_keys=[parent_invoice_id])


# ─── Expense (transaction header extracted from receipt) ──────────────────────

class Expense(Base):
    __tablename__ = "expenses"

    id                  = Column(Integer, primary_key=True, index=True)
    user_id             = Column(Integer, ForeignKey("users.id"),   nullable=False)
    invoice_id          = Column(Integer, ForeignKey("invoices.id"), nullable=False)

    # ── Transaction Header ──────────────────────────────────────────────────
    vendor_name         = Column(String(255))
    store_name          = Column(String(255))       # store branch / outlet name
    expense_date        = Column(String(20))         # YYYY-MM-DD
    transaction_time    = Column(String(10))         # HH:MM (24h)
    amount              = Column(Float)              # total_amount paid
    currency            = Column(String(10),  default="SAR")
    payment_type        = Column(String(50))         # cash | card | mada | apple_pay | stc_pay
    loyalty_id          = Column(String(100))        # loyalty programme card / ID
    tax_amount          = Column(Float)
    subtotal            = Column(Float)

    # ── Classification ──────────────────────────────────────────────────────
    category            = Column(String(100))
    description         = Column(Text)

    # ── Respondent Metadata (shopper-panel fields) ──────────────────────────
    trip_purpose        = Column(String(50))         # TripPurpose enum value
    planned_vs_impulse  = Column(String(20))         # planned | impulse | mixed
    promo_mechanic      = Column(String(100))        # BOGOF | pct_off | cashback | loyalty_pts | none
    mission_type        = Column(String(100))        # big_weekly | quick_lunch | pharmacy_run …

    # ── OCR Quality & Pipeline ──────────────────────────────────────────────
    ocr_confidence      = Column(Float)              # 0.0 – 1.0 (Claude's self-reported confidence)
    needs_manual_review = Column(Boolean, default=False, server_default="0")
    review_reason       = Column(String(255))        # low_confidence | duplicate_suspect | parse_error
    duplicate_hash      = Column(String(64))         # SHA-256 of (user_id+date+amount+vendor)
    source_type         = Column(String(20))         # mirrors Invoice.source_type

    # ── Legacy JSON fallback (kept for backwards compat) ─────────────────
    line_items          = Column(Text)               # JSON string (old schema)
    created_at          = Column(DateTime(timezone=True), server_default=func.now())

    user        = relationship("User",    back_populates="expenses")
    invoice     = relationship("Invoice", back_populates="expense")
    line_items_rel = relationship("ReceiptLineItem", back_populates="expense",
                                  cascade="all, delete-orphan")


# ─── Receipt Line Items (one-to-many from Expense) ────────────────────────────

class ReceiptLineItem(Base):
    """
    Normalised product-level data extracted from each receipt.
    Replaces the legacy Expense.line_items JSON blob.
    """
    __tablename__ = "receipt_line_items"

    id              = Column(Integer, primary_key=True, index=True)
    expense_id      = Column(Integer, ForeignKey("expenses.id"), nullable=False, index=True)

    # ── Product identity ────────────────────────────────────────────────────
    product_name    = Column(String(500))
    brand           = Column(String(255))
    manufacturer    = Column(String(255))
    barcode         = Column(String(50))

    # ── Classification ──────────────────────────────────────────────────────
    category        = Column(String(100))            # top-level (mirrors parent Expense.category)
    subcategory     = Column(String(100))            # e.g. "Carbonated Drinks", "Fresh Produce"

    # ── Product attributes ──────────────────────────────────────────────────
    pack_size       = Column(String(50))             # e.g. "500ml", "6-pack", "1kg"
    flavor          = Column(String(100))            # e.g. "Original", "Diet", "Mango"
    attributes      = Column(Text)                   # JSON: any extra key-value attributes

    # ── Pricing ─────────────────────────────────────────────────────────────
    quantity        = Column(Float, default=1)
    unit_price      = Column(Float)
    total_price     = Column(Float)                  # quantity × unit_price before discount
    discount_value  = Column(Float, default=0)       # monetary discount applied to this line
    final_price     = Column(Float)                  # total_price − discount_value

    # ── Promo flag ──────────────────────────────────────────────────────────
    is_on_promotion = Column(Boolean, default=False, server_default="0")
    promo_label     = Column(String(100))            # e.g. "Buy 2 Get 1", "20% off"

    expense         = relationship("Expense", back_populates="line_items_rel")
