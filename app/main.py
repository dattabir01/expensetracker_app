import os
import uuid
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, status
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, text
from dotenv import load_dotenv

from .database import engine, get_db, Base
from . import models
from .auth import (
    verify_password,
    get_password_hash,
    create_access_token,
    get_current_user,
    get_current_admin,
)
from .ai_agent import parse_invoice_with_ai, compute_file_hash

# Load .env relative to this file's location so it works regardless of cwd
load_dotenv(dotenv_path=Path(__file__).parent.parent / ".env", override=True)

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------
app = FastAPI(title="Al-Ameen Holdings", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
UPLOADS_DIR = Path(__file__).parent.parent / "uploads"


@app.on_event("startup")
async def startup_event():
    UPLOADS_DIR.mkdir(exist_ok=True)
    Base.metadata.create_all(bind=engine)

    # Non-destructive migrations — add new columns without dropping existing data
    with engine.connect() as conn:
        # ── users table ──────────────────────────────────────────────────────
        user_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(users)")).fetchall()]
        if "is_admin" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT 0"))
        if "role" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'analyst'"))
        if "region" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN region TEXT"))
        if "shopper_segment" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN shopper_segment TEXT"))

        # ── invoices table ───────────────────────────────────────────────────
        inv_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(invoices)")).fetchall()]
        for col, ddl in [
            ("source_type",       "TEXT DEFAULT 'paper_scan'"),
            ("page_count",        "INTEGER DEFAULT 1"),
            ("parent_invoice_id", "INTEGER"),
            ("file_hash",         "TEXT"),
        ]:
            if col not in inv_cols:
                conn.execute(text(f"ALTER TABLE invoices ADD COLUMN {col} {ddl}"))

        # ── expenses table ───────────────────────────────────────────────────
        exp_cols = [r[1] for r in conn.execute(text("PRAGMA table_info(expenses)")).fetchall()]
        for col, ddl in [
            ("store_name",          "TEXT"),
            ("transaction_time",    "TEXT"),
            ("payment_type",        "TEXT"),
            ("loyalty_id",          "TEXT"),
            ("trip_purpose",        "TEXT"),
            ("planned_vs_impulse",  "TEXT"),
            ("promo_mechanic",      "TEXT"),
            ("mission_type",        "TEXT"),
            ("ocr_confidence",      "REAL"),
            ("needs_manual_review", "BOOLEAN DEFAULT 0"),
            ("review_reason",       "TEXT"),
            ("duplicate_hash",      "TEXT"),
            ("source_type",         "TEXT"),
        ]:
            if col not in exp_cols:
                conn.execute(text(f"ALTER TABLE expenses ADD COLUMN {col} {ddl}"))

        conn.commit()


# ---------------------------------------------------------------------------
# Static files & frontend pages
# ---------------------------------------------------------------------------
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR / "static")), name="static")
app.mount("/images", StaticFiles(directory=str(Path(__file__).parent.parent / "Images")), name="images")


@app.get("/", response_class=FileResponse)
async def index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/dashboard", response_class=FileResponse)
async def dashboard():
    return FileResponse(str(FRONTEND_DIR / "dashboard.html"))


@app.get("/upload", response_class=FileResponse)
async def upload_page():
    return FileResponse(str(FRONTEND_DIR / "upload.html"))


@app.get("/admin/login", response_class=FileResponse)
async def admin_login_page():
    return FileResponse(str(FRONTEND_DIR / "admin-login.html"))


@app.get("/admin", response_class=FileResponse)
async def admin_page():
    return FileResponse(str(FRONTEND_DIR / "admin.html"))


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    username: str
    email: str
    password: str
    full_name: Optional[str] = None


class LoginRequest(BaseModel):
    username: str
    password: str


# ---------------------------------------------------------------------------
# Auth endpoints
# ---------------------------------------------------------------------------
@app.post("/api/auth/register", status_code=201)
async def register(req: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(models.User).filter(models.User.username == req.username).first():
        raise HTTPException(status_code=400, detail="Username already taken")
    if db.query(models.User).filter(models.User.email == req.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")

    user = models.User(
        username=req.username,
        email=req.email,
        hashed_password=get_password_hash(req.password),
        full_name=req.full_name,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"message": "User created", "user_id": user.id}


@app.post("/api/auth/login")
async def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.username == req.username).first()
    if not user or not verify_password(req.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token({"sub": user.username})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "full_name": user.full_name,
            "is_admin": user.is_admin,
        },
    }


@app.get("/api/auth/me")
async def me(current_user: models.User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": current_user.email,
        "full_name": current_user.full_name,
        "is_admin": current_user.is_admin,
        "created_at": current_user.created_at,
    }


# ---------------------------------------------------------------------------
# Invoice upload
# ---------------------------------------------------------------------------
ALLOWED_TYPES = {
    "image/jpeg", "image/png", "image/gif", "image/webp",
    "image/tiff", "application/pdf",
}


def _build_duplicate_info(
    match_type: str,
    confidence: float,
    orig_invoice: "models.Invoice",
    orig_expense: "models.Expense",
) -> dict:
    """Build a structured duplicate_info payload returned to the frontend."""
    return {
        "match_type":        match_type,   # "exact_file" | "semantic" | "fuzzy"
        "confidence":        confidence,   # 1.0 / 1.0 / 0.0–1.0
        "original_invoice_id": orig_invoice.id,
        "original_expense_id": orig_expense.id if orig_expense else None,
        "original_filename": orig_invoice.original_filename,
        "original_upload_date": orig_invoice.upload_date.isoformat() if orig_invoice.upload_date else None,
        "original_vendor":   orig_expense.vendor_name if orig_expense else None,
        "original_date":     orig_expense.expense_date if orig_expense else None,
        "original_amount":   orig_expense.amount if orig_expense else None,
        "original_currency": orig_expense.currency if orig_expense else None,
        "original_category": orig_expense.category if orig_expense else None,
    }


@app.post("/api/invoices/upload")
async def upload_invoice(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {file.content_type}. Allowed: images and PDFs."
        )

    file_bytes = await file.read()

    # ── Layer 1: exact file-byte duplicate check (pre-AI, instant) ──────────
    raw_file_hash = compute_file_hash(file_bytes)
    existing_invoice_by_hash = db.query(models.Invoice).filter(
        models.Invoice.file_hash == raw_file_hash,
        models.Invoice.user_id   == current_user.id,
        models.Invoice.status    == "processed",
    ).first()

    if existing_invoice_by_hash:
        orig_expense = existing_invoice_by_hash.expense
        dup_info = _build_duplicate_info(
            "exact_file", 1.0, existing_invoice_by_hash, orig_expense
        )
        return JSONResponse(status_code=200, content={
            "invoice_id":     None,
            "expense_id":     None,
            "is_duplicate":   True,
            "duplicate_info": dup_info,
            "extracted":      None,
            "message":        "Exact duplicate: this file has already been uploaded.",
        })

    # Save file
    ext = Path(file.filename).suffix or ".bin"
    stored_filename = f"{uuid.uuid4().hex}{ext}"
    file_path = UPLOADS_DIR / stored_filename
    file_path.write_bytes(file_bytes)

    # Detect source type
    is_pdf      = file.content_type == "application/pdf" or file.filename.lower().endswith(".pdf")
    source_type = "pdf" if is_pdf else "paper_scan"

    # Create invoice record (store file hash immediately)
    invoice = models.Invoice(
        user_id=current_user.id,
        filename=stored_filename,
        original_filename=file.filename,
        file_type=file.content_type,
        status="processing",
        source_type=source_type,
        file_hash=raw_file_hash,
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)

    # AI parsing
    try:
        extracted = await parse_invoice_with_ai(
            file_bytes, file.content_type, file.filename,
            user_id=current_user.id,
            file_hash=raw_file_hash,
        )
    except Exception as exc:
        invoice.status = "failed"
        invoice.error_message = str(exc)
        db.commit()
        raise HTTPException(status_code=422, detail=f"AI parsing failed: {exc}")

    # ── Layer 2: semantic hash duplicate (same vendor+date+amount, re-photo) ─
    dup_hash     = extracted.get("duplicate_hash")
    is_duplicate = False
    duplicate_info: dict | None = None

    if dup_hash:
        existing_by_semantic = db.query(models.Expense).filter(
            models.Expense.user_id        == current_user.id,
            models.Expense.duplicate_hash == dup_hash,
        ).first()
        if existing_by_semantic:
            is_duplicate = True
            orig_inv = db.query(models.Invoice).filter(
                models.Invoice.id == existing_by_semantic.invoice_id
            ).first()
            duplicate_info = _build_duplicate_info(
                "semantic", 1.0, orig_inv, existing_by_semantic
            )
            extracted["needs_manual_review"] = True
            extracted["review_reason"]       = "duplicate_suspect"

    # ── Layer 3: fuzzy near-match (±1% amount, ±3 days, same vendor) ─────────
    if not is_duplicate and extracted.get("total_amount") and extracted.get("vendor_name"):
        ai_amount = float(extracted["total_amount"])
        ai_vendor = extracted["vendor_name"].strip().lower()
        ai_date   = extracted.get("date", "")

        # Pull all expenses for this user with same vendor (case-insensitive)
        candidates = db.execute(text("""
            SELECT e.id, e.amount, e.expense_date, e.vendor_name, e.currency,
                   e.category, e.invoice_id
            FROM expenses e
            WHERE e.user_id = :uid
              AND LOWER(TRIM(e.vendor_name)) = :vendor
              AND e.amount IS NOT NULL
        """), {"uid": current_user.id, "vendor": ai_vendor}).fetchall()

        for c in candidates:
            c_amount = float(c[1]) if c[1] else 0.0
            c_date   = str(c[2] or "")

            # Amount within 1%
            if c_amount > 0 and abs(c_amount - ai_amount) / c_amount > 0.01:
                continue

            # Date within 3 days (if both are present)
            if ai_date and c_date:
                try:
                    from datetime import date as _date
                    d1 = _date.fromisoformat(ai_date[:10])
                    d2 = _date.fromisoformat(c_date[:10])
                    if abs((d1 - d2).days) > 3:
                        continue
                except ValueError:
                    pass

            # Passed both filters — flag as fuzzy duplicate
            is_duplicate = True
            orig_expense = db.query(models.Expense).filter(
                models.Expense.id == c[0]
            ).first()
            orig_inv = db.query(models.Invoice).filter(
                models.Invoice.id == c[6]
            ).first()
            if orig_inv:
                duplicate_info = _build_duplicate_info(
                    "fuzzy", 0.85, orig_inv, orig_expense
                )
            extracted["needs_manual_review"] = True
            extracted["review_reason"]       = "duplicate_suspect"
            break

    invoice.page_count = extracted.get("page_count", 1)

    # Save expense
    expense = models.Expense(
        user_id             = current_user.id,
        invoice_id          = invoice.id,
        vendor_name         = extracted.get("vendor_name"),
        store_name          = extracted.get("store_name"),
        expense_date        = extracted.get("date"),
        transaction_time    = extracted.get("transaction_time"),
        amount              = extracted.get("total_amount"),
        currency            = extracted.get("currency", "SAR"),
        payment_type        = extracted.get("payment_type"),
        loyalty_id          = extracted.get("loyalty_id"),
        category            = extracted.get("category", "Other"),
        description         = extracted.get("description"),
        line_items          = json.dumps(extracted.get("line_items", []), ensure_ascii=False),
        tax_amount          = extracted.get("tax_amount"),
        subtotal            = extracted.get("subtotal"),
        trip_purpose        = extracted.get("trip_purpose"),
        planned_vs_impulse  = extracted.get("planned_vs_impulse"),
        promo_mechanic      = extracted.get("promo_mechanic"),
        ocr_confidence      = extracted.get("ocr_confidence"),
        needs_manual_review = extracted.get("needs_manual_review", False),
        review_reason       = extracted.get("review_reason"),
        duplicate_hash      = dup_hash,
        source_type         = extracted.get("receipt_type", source_type),
    )
    db.add(expense)
    db.flush()

    # Persist normalised line items
    for item in (extracted.get("line_items") or []):
        li = models.ReceiptLineItem(
            expense_id      = expense.id,
            product_name    = item.get("product_name"),
            brand           = item.get("brand"),
            manufacturer    = item.get("manufacturer"),
            barcode         = item.get("barcode"),
            category        = item.get("category"),
            subcategory     = item.get("subcategory"),
            pack_size       = item.get("pack_size"),
            flavor          = item.get("flavor"),
            quantity        = item.get("quantity", 1),
            unit_price      = item.get("unit_price"),
            total_price     = item.get("total_price"),
            discount_value  = item.get("discount_value", 0),
            final_price     = item.get("final_price"),
            is_on_promotion = item.get("is_on_promotion", False),
            promo_label     = item.get("promo_label"),
        )
        db.add(li)

    invoice.status = "processed"
    db.commit()
    db.refresh(expense)

    match_label = ""
    if is_duplicate and duplicate_info:
        mt = duplicate_info.get("match_type", "")
        match_label = {
            "exact_file": " — exact file duplicate detected",
            "semantic":   " — semantic duplicate detected",
            "fuzzy":      " — possible duplicate detected",
        }.get(mt, " — duplicate detected")

    return {
        "invoice_id":     invoice.id,
        "expense_id":     expense.id,
        "is_duplicate":   is_duplicate,
        "duplicate_info": duplicate_info,
        "needs_review":   expense.needs_manual_review,
        "extracted":      extracted,
        "message":        "Invoice processed successfully" + match_label,
    }


# ---------------------------------------------------------------------------
# Invoices list
# ---------------------------------------------------------------------------
@app.get("/api/invoices")
async def list_invoices(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    invoices = (
        db.query(models.Invoice)
        .filter(models.Invoice.user_id == current_user.id)
        .order_by(models.Invoice.upload_date.desc())
        .all()
    )

    result = []
    for inv in invoices:
        expense_data = None
        if inv.expense:
            e = inv.expense
            expense_data = {
                "id": e.id,
                "vendor_name": e.vendor_name,
                "amount": e.amount,
                "currency": e.currency,
                "category": e.category,
                "expense_date": e.expense_date,
                "description": e.description,
            }
        result.append({
            "id": inv.id,
            "original_filename": inv.original_filename,
            "file_type": inv.file_type,
            "upload_date": inv.upload_date,
            "status": inv.status,
            "error_message": inv.error_message,
            "expense": expense_data,
        })
    return result


# ---------------------------------------------------------------------------
# Dashboard endpoints
# ---------------------------------------------------------------------------
@app.get("/api/dashboard/summary")
async def dashboard_summary(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    user_id = current_user.id

    # All-time totals
    total_result = db.query(func.sum(models.Expense.amount)).filter(
        models.Expense.user_id == user_id
    ).scalar() or 0.0

    total_count = db.query(func.count(models.Expense.id)).filter(
        models.Expense.user_id == user_id
    ).scalar() or 0

    invoice_count = db.query(func.count(models.Invoice.id)).filter(
        models.Invoice.user_id == user_id
    ).scalar() or 0

    # This month
    now = datetime.utcnow()
    current_month = f"{now.year}-{now.month:02d}"

    this_month_result = db.query(func.sum(models.Expense.amount)).filter(
        models.Expense.user_id == user_id,
        models.Expense.expense_date.like(f"{current_month}%"),
    ).scalar() or 0.0

    # Last month
    if now.month == 1:
        last_month = f"{now.year - 1}-12"
    else:
        last_month = f"{now.year}-{now.month - 1:02d}"

    last_month_result = db.query(func.sum(models.Expense.amount)).filter(
        models.Expense.user_id == user_id,
        models.Expense.expense_date.like(f"{last_month}%"),
    ).scalar() or 0.0

    categories_used = db.query(func.count(func.distinct(models.Expense.category))).filter(
        models.Expense.user_id == user_id
    ).scalar() or 0

    return {
        "total_expenses": round(total_result, 2),
        "total_count": total_count,
        "invoice_count": invoice_count,
        "this_month": round(this_month_result, 2),
        "last_month": round(last_month_result, 2),
        "categories_used": categories_used,
    }


@app.get("/api/dashboard/categories")
async def dashboard_categories(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rows = (
        db.query(
            models.Expense.category,
            func.sum(models.Expense.amount).label("total"),
            func.count(models.Expense.id).label("count"),
        )
        .filter(models.Expense.user_id == current_user.id)
        .group_by(models.Expense.category)
        .order_by(func.sum(models.Expense.amount).desc())
        .all()
    )
    return [
        {"category": r.category, "total": round(r.total, 2), "count": r.count}
        for r in rows
    ]


@app.get("/api/dashboard/monthly")
async def dashboard_monthly(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rows = db.execute(
        text("""
            SELECT strftime('%Y-%m', expense_date) as month,
                   SUM(amount) as total,
                   COUNT(*) as count
            FROM expenses
            WHERE user_id = :user_id
              AND expense_date IS NOT NULL
              AND expense_date != ''
              AND expense_date >= date('now', '-12 months')
            GROUP BY month
            ORDER BY month ASC
        """),
        {"user_id": current_user.id},
    ).fetchall()
    return [
        {"month": r[0], "total": round(r[1], 2), "count": r[2]}
        for r in rows
    ]


@app.get("/api/dashboard/recent")
async def dashboard_recent(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    expenses = (
        db.query(models.Expense)
        .filter(models.Expense.user_id == current_user.id)
        .order_by(models.Expense.created_at.desc())
        .limit(10)
        .all()
    )
    return [
        {
            "id": e.id,
            "vendor_name": e.vendor_name,
            "expense_date": e.expense_date,
            "amount": e.amount,
            "currency": e.currency,
            "category": e.category,
            "description": e.description,
            "invoice_id": e.invoice_id,
        }
        for e in expenses
    ]


# ---------------------------------------------------------------------------
# Shopper Intelligence endpoints  (period-aware, ME retail analytics)
# ---------------------------------------------------------------------------
@app.get("/api/insights/overview")
async def insights_overview(
    days: int = 0,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """KPIs for Command Center — spend, basket, frequency, retailers, loyalty."""
    uid = current_user.id
    date_sql = f"AND expense_date >= date('now', '-{days} days')" if days > 0 else ""

    curr = db.execute(text(f"""
        SELECT
            COALESCE(SUM(amount),  0) AS total_spend,
            COUNT(*)                  AS visit_count,
            COUNT(DISTINCT vendor_name) AS retailer_count,
            COALESCE(AVG(amount),  0) AS avg_basket
        FROM expenses
        WHERE user_id = :uid {date_sql}
    """), {"uid": uid}).fetchone()

    top_cat = db.execute(text(f"""
        SELECT category FROM expenses
        WHERE user_id = :uid {date_sql} AND category IS NOT NULL
        GROUP BY category ORDER BY SUM(amount) DESC LIMIT 1
    """), {"uid": uid}).scalar()

    # Loyalty = vendors visited more than once as % of all visited vendors
    loyalty = db.execute(text(f"""
        SELECT
            COUNT(DISTINCT CASE WHEN cnt > 1 THEN vendor_name END),
            COUNT(DISTINCT vendor_name)
        FROM (
            SELECT vendor_name, COUNT(*) AS cnt FROM expenses
            WHERE user_id = :uid {date_sql} AND vendor_name IS NOT NULL
            GROUP BY vendor_name
        )
    """), {"uid": uid}).fetchone()

    repeat_vendors = loyalty[0] or 0
    total_vendors  = loyalty[1] or 0
    loyalty_rate   = round((repeat_vendors / total_vendors) * 100, 1) if total_vendors else 0

    visit_count = curr[1] or 0
    freq_per_month = round(visit_count / max(days / 30, 1), 1) if days > 0 else None

    # Period-over-period spend comparison
    change_pct, prev_spend = None, 0.0
    if days > 0:
        prev_spend = db.execute(text(f"""
            SELECT COALESCE(SUM(amount), 0) FROM expenses
            WHERE user_id = :uid
              AND expense_date >= date('now', '-{days * 2} days')
              AND expense_date <  date('now', '-{days} days')
        """), {"uid": uid}).scalar() or 0.0
        curr_spend = curr[0] or 0.0
        if prev_spend > 0:
            change_pct = round(((curr_spend - prev_spend) / prev_spend) * 100, 1)

    return {
        "total_spend":    round(curr[0] or 0, 2),
        "avg_basket":     round(curr[3] or 0, 2),
        "visit_count":    visit_count,
        "retailer_count": curr[2] or 0,
        "top_category":   top_cat or "—",
        "loyalty_rate":   loyalty_rate,
        "freq_per_month": freq_per_month,
        "change_pct":     change_pct,
        "prev_spend":     round(prev_spend, 2),
    }


@app.get("/api/insights/wallet-share")
async def insights_wallet_share(
    days: int = 0,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Share of wallet by retailer — top 4 = Major (ME's 4 big players)."""
    uid = current_user.id
    date_sql = f"AND expense_date >= date('now', '-{days} days')" if days > 0 else ""

    rows = db.execute(text(f"""
        SELECT
            vendor_name,
            SUM(amount)       AS total,
            COUNT(*)          AS visits,
            AVG(amount)       AS avg_basket,
            MAX(expense_date) AS last_visit
        FROM expenses
        WHERE user_id = :uid {date_sql} AND vendor_name IS NOT NULL
        GROUP BY vendor_name
        ORDER BY total DESC
    """), {"uid": uid}).fetchall()

    grand_total = sum(r[1] for r in rows) or 1
    result = []
    for i, r in enumerate(rows):
        tier = "Major" if i < 4 else ("Challenger" if i < 8 else "Niche")
        result.append({
            "vendor":     r[0],
            "amount":     round(r[1], 2),
            "share_pct":  round((r[1] / grand_total) * 100, 1),
            "visits":     r[2],
            "avg_basket": round(r[3], 2),
            "last_visit": r[4],
            "tier":       tier,
        })
    return result


@app.get("/api/insights/promo")
async def insights_promo(
    days: int = 30,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Promo effectiveness: avg basket current period vs prior equivalent period."""
    uid = current_user.id

    curr_rows = db.execute(text(f"""
        SELECT vendor_name, AVG(amount), COUNT(*), SUM(amount)
        FROM expenses
        WHERE user_id = :uid
          AND expense_date >= date('now', '-{days} days')
          AND vendor_name IS NOT NULL
        GROUP BY vendor_name
    """), {"uid": uid}).fetchall()

    prev_rows = db.execute(text(f"""
        SELECT vendor_name, AVG(amount), COUNT(*)
        FROM expenses
        WHERE user_id = :uid
          AND expense_date >= date('now', '-{days * 2} days')
          AND expense_date <  date('now', '-{days} days')
          AND vendor_name IS NOT NULL
        GROUP BY vendor_name
    """), {"uid": uid}).fetchall()

    prev_map = {r[0]: {"avg": r[1], "cnt": r[2]} for r in prev_rows}
    result = []
    for r in curr_rows:
        vendor, curr_avg, curr_cnt, curr_total = r
        prev  = prev_map.get(vendor)
        uplift = None
        if prev and prev["avg"]:
            uplift = round(((curr_avg - prev["avg"]) / prev["avg"]) * 100, 1)
        result.append({
            "vendor":      vendor,
            "curr_avg":    round(curr_avg, 2),
            "prev_avg":    round(prev["avg"], 2) if prev else None,
            "uplift_pct":  uplift,
            "curr_visits": curr_cnt,
            "curr_total":  round(curr_total, 2),
        })
    result.sort(key=lambda x: abs(x["uplift_pct"]) if x["uplift_pct"] is not None else -1, reverse=True)
    return result


# ---------------------------------------------------------------------------
# Seller endpoints  (buyer data re-pivoted: vendor_name = client, amount = revenue)
# ---------------------------------------------------------------------------
@app.get("/api/seller/summary")
async def seller_summary(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    uid = current_user.id

    total_revenue = db.query(func.sum(models.Expense.amount)).filter(
        models.Expense.user_id == uid
    ).scalar() or 0.0

    invoice_count = db.query(func.count(models.Expense.id)).filter(
        models.Expense.user_id == uid
    ).scalar() or 0

    aov = (total_revenue / invoice_count) if invoice_count else 0.0

    # Outstanding = invoices whose date is older than 30 days (past standard terms)
    outstanding = db.execute(
        text("""
            SELECT COALESCE(SUM(amount), 0)
            FROM expenses
            WHERE user_id = :uid
              AND expense_date IS NOT NULL AND expense_date != ''
              AND expense_date < date('now', '-30 days')
        """),
        {"uid": uid},
    ).scalar() or 0.0

    return {
        "total_revenue":       round(total_revenue, 2),
        "outstanding_balance": round(outstanding, 2),
        "aov":                 round(aov, 2),
        "invoice_count":       invoice_count,
    }


@app.get("/api/seller/customers")
async def seller_customers(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rows = (
        db.query(
            models.Expense.vendor_name,
            func.sum(models.Expense.amount).label("total_invoiced"),
            func.count(models.Expense.id).label("invoice_count"),
            func.max(models.Expense.expense_date).label("last_transaction"),
        )
        .filter(models.Expense.user_id == current_user.id)
        .group_by(models.Expense.vendor_name)
        .order_by(func.sum(models.Expense.amount).desc())
        .all()
    )

    today = datetime.utcnow().date()
    result = []
    for r in rows:
        days_ago = None
        if r.last_transaction:
            try:
                from datetime import date as _date
                days_ago = (today - _date.fromisoformat(str(r.last_transaction)[:10])).days
            except Exception:
                pass
        if days_ago is None or days_ago < 30:
            status = "Current"
        elif days_ago < 60:
            status = "Overdue"
        else:
            status = "Late"

        result.append({
            "vendor_name":      r.vendor_name or "Unknown",
            "total_invoiced":   round(r.total_invoiced, 2),
            "invoice_count":    r.invoice_count,
            "last_transaction": r.last_transaction,
            "status":           status,
        })
    return result


@app.get("/api/seller/aging")
async def seller_aging(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    rows = db.execute(
        text("""
            SELECT
              CASE
                WHEN expense_date >= date('now', '-30 days') THEN 'Current'
                WHEN expense_date >= date('now', '-60 days') THEN '1-30 Days'
                ELSE '31-60+ Days'
              END AS bucket,
              COUNT(*)           AS cnt,
              COALESCE(SUM(amount), 0) AS amount
            FROM expenses
            WHERE user_id = :uid
              AND expense_date IS NOT NULL AND expense_date != ''
            GROUP BY bucket
            ORDER BY
              CASE bucket
                WHEN 'Current'     THEN 1
                WHEN '1-30 Days'   THEN 2
                ELSE 3
              END
        """),
        {"uid": current_user.id},
    ).fetchall()
    return [{"bucket": r[0], "count": r[1], "amount": round(r[2], 2)} for r in rows]


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------
@app.post("/api/admin/bootstrap")
async def admin_bootstrap(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    """Promote caller to admin — only works when zero admins currently exist."""
    admin_count = db.query(func.count(models.User.id)).filter(
        models.User.is_admin == True  # noqa: E712
    ).scalar() or 0
    if admin_count > 0:
        raise HTTPException(
            status_code=400,
            detail="An admin already exists. Cannot bootstrap again."
        )
    current_user.is_admin = True
    db.commit()
    db.refresh(current_user)
    return {"message": f"{current_user.username} is now an admin"}


@app.get("/api/admin/summary")
async def admin_summary(
    db: Session = Depends(get_db),
    _: models.User = Depends(get_current_admin),
):
    user_count = db.query(func.count(models.User.id)).scalar() or 0
    invoice_count = db.query(func.count(models.Invoice.id)).scalar() or 0
    total_expenses = db.query(func.sum(models.Expense.amount)).scalar() or 0.0
    avg_per_user = (total_expenses / user_count) if user_count else 0.0
    categories_used = db.query(
        func.count(func.distinct(models.Expense.category))
    ).scalar() or 0
    return {
        "user_count": user_count,
        "invoice_count": invoice_count,
        "total_expenses": round(total_expenses, 2),
        "avg_per_user": round(avg_per_user, 2),
        "categories_used": categories_used,
    }


@app.get("/api/admin/users")
async def admin_users(
    db: Session = Depends(get_db),
    _: models.User = Depends(get_current_admin),
):
    users = db.query(models.User).order_by(models.User.created_at.asc()).all()
    result = []
    for u in users:
        invoice_count = db.query(func.count(models.Invoice.id)).filter(
            models.Invoice.user_id == u.id
        ).scalar() or 0
        total_spent = db.query(func.sum(models.Expense.amount)).filter(
            models.Expense.user_id == u.id
        ).scalar() or 0.0
        result.append({
            "id": u.id,
            "username": u.username,
            "email": u.email,
            "full_name": u.full_name,
            "is_admin": u.is_admin,
            "invoice_count": invoice_count,
            "total_spent": round(total_spent, 2),
            "joined": u.created_at,
        })
    return result


@app.get("/api/admin/categories")
async def admin_categories(
    db: Session = Depends(get_db),
    _: models.User = Depends(get_current_admin),
):
    rows = (
        db.query(
            models.Expense.category,
            func.sum(models.Expense.amount).label("total"),
            func.count(models.Expense.id).label("count"),
        )
        .group_by(models.Expense.category)
        .order_by(func.sum(models.Expense.amount).desc())
        .all()
    )
    return [
        {"category": r.category, "total": round(r.total, 2), "count": r.count}
        for r in rows
    ]


@app.get("/api/admin/monthly")
async def admin_monthly(
    db: Session = Depends(get_db),
    _: models.User = Depends(get_current_admin),
):
    rows = db.execute(
        text("""
            SELECT strftime('%Y-%m', expense_date) as month,
                   SUM(amount) as total,
                   COUNT(*) as count
            FROM expenses
            WHERE expense_date IS NOT NULL
              AND expense_date != ''
              AND expense_date >= date('now', '-12 months')
            GROUP BY month
            ORDER BY month ASC
        """)
    ).fetchall()
    return [
        {"month": r[0], "total": round(r[1], 2), "count": r[2]}
        for r in rows
    ]


# ---------------------------------------------------------------------------
# New Analytics pages (frontend routes)
# ---------------------------------------------------------------------------
@app.get("/analytics/category", response_class=FileResponse)
async def category_deepdive_page():
    return FileResponse(str(FRONTEND_DIR / "category-deepdive.html"))

@app.get("/analytics/retailer", response_class=FileResponse)
async def retailer_comparison_page():
    return FileResponse(str(FRONTEND_DIR / "retailer-comparison.html"))


# ---------------------------------------------------------------------------
# Basket Composition  — line-item level breakdown per category/retailer
# ---------------------------------------------------------------------------
@app.get("/api/analytics/basket-composition")
async def basket_composition(
    days:     int = 0,
    retailer: str = "",
    category: str = "",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    uid     = current_user.id
    params  = {"uid": uid}
    filters = ["rli.expense_id = e.id", "e.user_id = :uid"]

    if days > 0:
        filters.append(f"e.expense_date >= date('now', '-{days} days')")
    if retailer:
        filters.append("e.vendor_name = :retailer")
        params["retailer"] = retailer
    if category:
        filters.append("(rli.category = :cat OR e.category = :cat)")
        params["cat"] = category

    where = " AND ".join(filters)

    rows = db.execute(text(f"""
        SELECT
            rli.product_name,
            rli.brand,
            rli.subcategory,
            rli.category,
            ROUND(SUM(rli.quantity), 2)                 AS total_units,
            COUNT(*)                                    AS line_count,
            ROUND(AVG(rli.unit_price), 2)               AS avg_unit_price,
            ROUND(SUM(rli.final_price), 2)              AS total_spend,
            ROUND(SUM(rli.discount_value), 2)           AS total_discount,
            ROUND(AVG(rli.is_on_promotion) * 100, 1)    AS promo_rate_pct
        FROM receipt_line_items rli, expenses e
        WHERE {where} AND rli.product_name IS NOT NULL
        GROUP BY rli.product_name, rli.brand, rli.subcategory, rli.category
        ORDER BY total_spend DESC LIMIT 50
    """), params).fetchall()

    sub_rows = db.execute(text(f"""
        SELECT
            COALESCE(rli.subcategory, 'Uncategorised') AS subcategory,
            ROUND(SUM(rli.final_price), 2)             AS total_spend,
            COUNT(*)                                   AS item_count,
            ROUND(SUM(rli.discount_value), 2)          AS total_discount
        FROM receipt_line_items rli, expenses e
        WHERE {where}
        GROUP BY subcategory ORDER BY total_spend DESC
    """), params).fetchall()

    return {
        "products": [
            {
                "product_name":   r[0], "brand": r[1], "subcategory": r[2], "category": r[3],
                "total_units":    r[4], "line_count": r[5], "avg_unit_price": r[6],
                "total_spend":    r[7], "total_discount": r[8], "promo_rate_pct": r[9],
            }
            for r in rows
        ],
        "subcategories": [
            {"subcategory": r[0], "total_spend": r[1], "item_count": r[2], "total_discount": r[3]}
            for r in sub_rows
        ],
    }


# ---------------------------------------------------------------------------
# Retailer Comparison  — head-to-head benchmarking
# ---------------------------------------------------------------------------
@app.get("/api/analytics/retailer-comparison")
async def retailer_comparison(
    days: int = 0,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    uid      = current_user.id
    date_sql = f"AND e.expense_date >= date('now', '-{days} days')" if days > 0 else ""

    rows = db.execute(text(f"""
        SELECT
            e.vendor_name,
            COUNT(*)                               AS visits,
            ROUND(SUM(e.amount), 2)                AS total_spend,
            ROUND(AVG(e.amount), 2)                AS avg_basket,
            MAX(e.expense_date)                    AS last_visit,
            COUNT(DISTINCT e.category)             AS category_count,
            ROUND(AVG(CASE WHEN e.loyalty_id IS NOT NULL AND e.loyalty_id != ''
                           THEN 1.0 ELSE 0.0 END) * 100, 1) AS loyalty_usage_pct,
            GROUP_CONCAT(DISTINCT e.promo_mechanic) AS promo_mechanics
        FROM expenses e
        WHERE e.user_id = :uid {date_sql} AND e.vendor_name IS NOT NULL
        GROUP BY e.vendor_name ORDER BY total_spend DESC
    """), {"uid": uid}).fetchall()

    grand_total = sum(r[2] for r in rows) or 1

    result = []
    for i, r in enumerate(rows):
        tier = "Major" if i < 4 else ("Challenger" if i < 8 else "Niche")
        cat_rows = db.execute(text(f"""
            SELECT category, ROUND(SUM(amount), 2) AS total
            FROM expenses
            WHERE user_id = :uid AND vendor_name = :vendor {date_sql}
              AND category IS NOT NULL
            GROUP BY category ORDER BY total DESC LIMIT 3
        """), {"uid": uid, "vendor": r[0]}).fetchall()

        result.append({
            "vendor": r[0], "tier": tier, "visits": r[1],
            "total_spend": r[2], "avg_basket": r[3], "last_visit": r[4],
            "share_pct": round((r[2] / grand_total) * 100, 1),
            "category_count": r[5], "loyalty_usage_pct": r[6],
            "promo_mechanics": [m for m in (r[7] or "").split(",") if m and m != "none"],
            "top_categories": [{"category": c[0], "spend": c[1]} for c in cat_rows],
        })
    return result


# ---------------------------------------------------------------------------
# Category Deep-Dive
# ---------------------------------------------------------------------------
@app.get("/api/analytics/category-deepdive")
async def category_deepdive(
    category: str,
    days:     int = 0,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    uid      = current_user.id
    params   = {"uid": uid, "cat": category}
    date_sql = f"AND expense_date >= date('now', '-{days} days')" if days > 0 else ""
    li_date  = f"AND e.expense_date >= date('now', '-{days} days')" if days > 0 else ""

    kpi = db.execute(text(f"""
        SELECT
            COALESCE(SUM(amount), 0), COALESCE(AVG(amount), 0), COUNT(*),
            COALESCE(SUM(tax_amount), 0),
            ROUND(AVG(CASE WHEN promo_mechanic IS NOT NULL AND promo_mechanic != 'none'
                           THEN 1.0 ELSE 0.0 END) * 100, 1),
            ROUND(AVG(CASE WHEN loyalty_id IS NOT NULL AND loyalty_id != ''
                           THEN 1.0 ELSE 0.0 END) * 100, 1)
        FROM expenses
        WHERE user_id = :uid AND category = :cat {date_sql}
    """), params).fetchone()

    retailers = db.execute(text(f"""
        SELECT vendor_name, COUNT(*) AS visits,
               ROUND(SUM(amount),2) AS total, ROUND(AVG(amount),2) AS avg_basket,
               MAX(expense_date) AS last_visit
        FROM expenses
        WHERE user_id = :uid AND category = :cat {date_sql} AND vendor_name IS NOT NULL
        GROUP BY vendor_name ORDER BY total DESC
    """), params).fetchall()

    monthly = db.execute(text(f"""
        SELECT strftime('%Y-%m', expense_date) AS month,
               ROUND(SUM(amount),2) AS total, COUNT(*) AS count
        FROM expenses
        WHERE user_id = :uid AND category = :cat
          AND expense_date IS NOT NULL AND expense_date >= date('now', '-12 months')
        GROUP BY month ORDER BY month ASC
    """), params).fetchall()

    products = db.execute(text(f"""
        SELECT rli.product_name, rli.brand, rli.subcategory,
               ROUND(SUM(rli.final_price),2) AS total_spend, ROUND(SUM(rli.quantity),1) AS total_units,
               COUNT(*) AS freq, ROUND(AVG(rli.unit_price),2) AS avg_price,
               ROUND(SUM(rli.discount_value),2) AS total_discount,
               ROUND(AVG(rli.is_on_promotion)*100,1) AS promo_rate_pct
        FROM receipt_line_items rli JOIN expenses e ON e.id = rli.expense_id
        WHERE e.user_id = :uid AND (rli.category = :cat OR e.category = :cat)
          {li_date} AND rli.product_name IS NOT NULL
        GROUP BY rli.product_name, rli.brand, rli.subcategory
        ORDER BY total_spend DESC LIMIT 20
    """), params).fetchall()

    promos = db.execute(text(f"""
        SELECT COALESCE(promo_mechanic,'none') AS mechanic,
               COUNT(*) AS count, ROUND(SUM(amount),2) AS total
        FROM expenses
        WHERE user_id = :uid AND category = :cat {date_sql}
        GROUP BY mechanic ORDER BY count DESC
    """), params).fetchall()

    subcats = db.execute(text(f"""
        SELECT COALESCE(rli.subcategory,'Uncategorised') AS subcategory,
               ROUND(SUM(rli.final_price),2) AS total_spend, COUNT(*) AS item_count
        FROM receipt_line_items rli JOIN expenses e ON e.id = rli.expense_id
        WHERE e.user_id = :uid AND (rli.category = :cat OR e.category = :cat) {li_date}
        GROUP BY subcategory ORDER BY total_spend DESC
    """), params).fetchall()

    grand = kpi[0] or 1
    return {
        "category": category,
        "kpis": {
            "total_spend": round(kpi[0] or 0, 2), "avg_basket": round(kpi[1] or 0, 2),
            "visit_count": kpi[2] or 0, "total_tax": round(kpi[3] or 0, 2),
            "promo_rate_pct": kpi[4] or 0, "loyalty_rate_pct": kpi[5] or 0,
        },
        "retailers": [
            {"vendor": r[0], "visits": r[1], "total": r[2], "avg_basket": r[3],
             "last_visit": r[4], "share_pct": round((r[2] / grand) * 100, 1)}
            for r in retailers
        ],
        "monthly":  [{"month": r[0], "total": r[1], "count": r[2]} for r in monthly],
        "products": [
            {"product_name": r[0], "brand": r[1], "subcategory": r[2],
             "total_spend": r[3], "total_units": r[4], "freq": r[5],
             "avg_price": r[6], "total_discount": r[7], "promo_rate_pct": r[8]}
            for r in products
        ],
        "promo_mix": [{"mechanic": r[0], "count": r[1], "total": r[2]} for r in promos],
        "subcategories": [{"subcategory": r[0], "total_spend": r[1], "item_count": r[2]}
                          for r in subcats],
    }


# ---------------------------------------------------------------------------
# CSV Row-level Export  (Analysts)
# ---------------------------------------------------------------------------
import csv, io
from fastapi.responses import StreamingResponse

@app.get("/api/export/csv")
async def export_csv(
    days:     int = 0,
    category: str = "",
    retailer: str = "",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    uid     = current_user.id
    params  = {"uid": uid}
    filters = ["e.user_id = :uid"]
    if days > 0:
        filters.append(f"e.expense_date >= date('now', '-{days} days')")
    if category:
        filters.append("e.category = :cat"); params["cat"] = category
    if retailer:
        filters.append("e.vendor_name = :vendor"); params["vendor"] = retailer
    where = " AND ".join(filters)

    rows = db.execute(text(f"""
        SELECT e.id, e.vendor_name, e.store_name, e.expense_date, e.transaction_time,
               e.amount, e.currency, e.payment_type, e.loyalty_id, e.category,
               e.promo_mechanic, e.trip_purpose, e.planned_vs_impulse,
               e.ocr_confidence, e.source_type,
               rli.product_name, rli.brand, rli.subcategory, rli.pack_size, rli.flavor,
               rli.quantity, rli.unit_price, rli.discount_value, rli.final_price,
               rli.is_on_promotion, rli.promo_label
        FROM expenses e
        LEFT JOIN receipt_line_items rli ON rli.expense_id = e.id
        WHERE {where}
        ORDER BY e.expense_date DESC, e.id, rli.id
    """), params).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "receipt_id","vendor_name","store_name","expense_date","transaction_time",
        "receipt_total","currency","payment_type","loyalty_id","receipt_category",
        "promo_mechanic","trip_purpose","planned_vs_impulse","ocr_confidence","source_type",
        "product_name","brand","subcategory","pack_size","flavor",
        "quantity","unit_price","discount_value","final_price","is_on_promotion","promo_label",
    ])
    for r in rows:
        writer.writerow(list(r))
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=receipts_export.csv"},
    )


# ---------------------------------------------------------------------------
# Aggregated Summary Export  (Managers)
# ---------------------------------------------------------------------------
@app.get("/api/export/summary")
async def export_summary(
    days: int = 30,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    uid      = current_user.id
    date_sql = f"AND expense_date >= date('now', '-{days} days')" if days > 0 else ""
    params   = {"uid": uid}

    total = db.execute(text(f"""
        SELECT COALESCE(SUM(amount),0), COUNT(*), COUNT(DISTINCT vendor_name)
        FROM expenses WHERE user_id = :uid {date_sql}
    """), params).fetchone()

    categories = db.execute(text(f"""
        SELECT category, ROUND(SUM(amount),2) AS total, COUNT(*) AS visits
        FROM expenses WHERE user_id = :uid {date_sql} AND category IS NOT NULL
        GROUP BY category ORDER BY total DESC
    """), params).fetchall()

    retailers = db.execute(text(f"""
        SELECT vendor_name, ROUND(SUM(amount),2) AS total,
               COUNT(*) AS visits, ROUND(AVG(amount),2) AS avg_basket
        FROM expenses WHERE user_id = :uid {date_sql} AND vendor_name IS NOT NULL
        GROUP BY vendor_name ORDER BY total DESC LIMIT 10
    """), params).fetchall()

    grand = total[0] or 1
    return {
        "period_days":  days,
        "generated_at": datetime.utcnow().isoformat(),
        "summary": {
            "total_spend":       round(total[0], 2),
            "transaction_count": total[1],
            "retailer_count":    total[2],
            "avg_basket":        round(total[0] / total[1], 2) if total[1] else 0,
        },
        "category_breakdown": [
            {"category": r[0], "total": r[1], "visits": r[2],
             "share_pct": round((r[1] / grand) * 100, 1)}
            for r in categories
        ],
        "retailer_ranking": [
            {"vendor": r[0], "total": r[1], "visits": r[2], "avg_basket": r[3],
             "share_pct": round((r[1] / grand) * 100, 1)}
            for r in retailers
        ],
    }
