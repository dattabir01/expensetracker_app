# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**Al-Ameen Holdings** — an AI-powered receipt and expense tracking web application targeting the Middle East (primarily Saudi Arabia). Users photograph or upload receipts; Claude vision extracts structured data automatically.

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI (Python), SQLAlchemy ORM, SQLite |
| AI Extraction | Anthropic Claude (`claude-sonnet-4-6`) via `anthropic` SDK |
| Auth | JWT (python-jose), bcrypt password hashing |
| Frontend | Vanilla HTML/CSS/JS (no framework) |
| PDF support | PyMuPDF (`fitz`) — renders first page as JPEG for vision |
| Deployment | Docker + docker-compose |

## Project Structure

```
ExpenseTracker_App/
├── app/
│   ├── main.py          # FastAPI app, all API routes
│   ├── models.py        # SQLAlchemy ORM models
│   ├── database.py      # DB engine & session setup
│   ├── auth.py          # JWT auth helpers, dependency injectors
│   └── ai_agent.py      # Claude vision receipt extraction logic
├── frontend/
│   ├── index.html           # Login / landing page
│   ├── dashboard.html       # Main dashboard
│   ├── upload.html          # Receipt upload page
│   ├── admin.html           # Admin panel
│   ├── admin-login.html     # Admin login
│   ├── category-deepdive.html
│   ├── retailer-comparison.html
│   └── static/
│       ├── css/styles.css
│       └── js/
│           ├── api.js       # Shared API client
│           └── dashboard.js
├── Images/
│   ├── Logo/logo.png
│   └── Invoices/            # Reference invoice images and OCR questionnaire
├── uploads/                 # Uploaded receipt files (git-ignored)
├── data/                    # SQLite DB volume (Docker)
├── run.py                   # Local dev entrypoint (uvicorn)
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── .env                     # ANTHROPIC_API_KEY and other secrets (not committed)
```

## Data Models

### User
- RBAC roles: `admin`, `analyst`, `category_manager`, `store_manager`
- Fields: `username`, `email`, `hashed_password`, `full_name`, `is_admin`, `role`, `region`, `shopper_segment`

### Invoice
- Tracks uploaded file metadata and processing status (`pending` → `processing` → `processed` / `failed`)
- Supports multi-page PDF stitching via `parent_invoice_id`
- Source types: `paper_scan`, `pdf`, `email`, `screenshot`
- `file_hash` — SHA-256 of raw file bytes, used for Layer 1 exact-duplicate detection

### Expense
- Transaction header extracted from each receipt
- Key fields: `vendor_name`, `store_name`, `expense_date`, `transaction_time`, `amount`, `currency`, `payment_type`, `loyalty_id`, `category`, `tax_amount`, `subtotal`
- Shopper-panel metadata: `trip_purpose`, `planned_vs_impulse`, `promo_mechanic`, `mission_type`
- Quality flags: `ocr_confidence`, `needs_manual_review`, `review_reason`, `duplicate_hash`
- Default currency: **SAR** (Saudi Riyal)

### ReceiptLineItem
- Normalised product-level data (one-to-many from Expense)
- Fields: `product_name`, `brand`, `manufacturer`, `barcode`, `category`, `subcategory`, `pack_size`, `flavor`, `quantity`, `unit_price`, `total_price`, `discount_value`, `final_price`, `is_on_promotion`, `promo_label`

## API Endpoints

### Auth
- `POST /api/auth/register` — create user
- `POST /api/auth/login` — returns JWT
- `GET  /api/auth/me` — current user info

### Invoices
- `POST /api/invoices/upload` — upload receipt image/PDF, triggers AI extraction
- `GET  /api/invoices` — list user's invoices

### Dashboard
- `GET /api/dashboard/summary` — totals, this/last month
- `GET /api/dashboard/categories` — spend by category
- `GET /api/dashboard/monthly` — last 12 months trend
- `GET /api/dashboard/recent` — last 10 expenses

### Shopper Intelligence
- `GET /api/insights/overview?days=N` — KPIs: spend, basket size, frequency, loyalty rate
- `GET /api/insights/wallet-share?days=N` — share of wallet by retailer (Major/Challenger/Niche tiers)
- `GET /api/insights/promo?days=N` — promo uplift by vendor

### Analytics
- `GET /api/analytics/basket-composition?days=N&retailer=X&category=Y` — line-item breakdown
- `GET /api/analytics/retailer-comparison?days=N` — head-to-head benchmarking
- `GET /api/analytics/category-deepdive?category=X&days=N` — full category KPIs

### Exports
- `GET /api/export/csv?days=N&category=X&retailer=Y` — row-level CSV download
- `GET /api/export/summary?days=N` — aggregated JSON summary

### Admin (requires `is_admin`)
- `POST /api/admin/bootstrap` — promote first user to admin
- `GET  /api/admin/summary` — platform-wide stats
- `GET  /api/admin/users` — all users with spend totals
- `GET  /api/admin/categories` — global category breakdown
- `GET  /api/admin/monthly` — global monthly trend

## Duplicate Invoice Detection

Three-layer system running on every upload. Each layer is progressively more expensive but catches more subtle duplicates.

| Layer | Trigger | Method | Cost |
|---|---|---|---|
| 1 — Exact file | Pre-AI | SHA-256 of raw file bytes matches an existing `Invoice.file_hash` for this user | Free (no AI call) |
| 2 — Semantic | Post-AI | SHA-256 of `(user_id, date, amount, vendor)` matches an existing `Expense.duplicate_hash` | AI already done |
| 3 — Fuzzy | Post-AI | Same vendor (case-insensitive) + amount within ±1% + date within ±3 days | SQL query |

**Layer 1** is the only one that blocks the AI call entirely — it returns immediately with `is_duplicate: true` and no `invoice_id`/`expense_id`.
**Layers 2 & 3** allow the upload to complete but flag it with `needs_manual_review` and return a `duplicate_info` payload.

### `duplicate_info` payload fields
- `match_type` — `"exact_file"` | `"semantic"` | `"fuzzy"`
- `confidence` — `1.0` for exact/semantic, `0.85` for fuzzy
- `original_invoice_id`, `original_expense_id`
- `original_filename`, `original_upload_date`
- `original_vendor`, `original_date`, `original_amount`, `original_currency`, `original_category`

### UI behaviour
- **Modal popup** appears automatically during batch processing for each duplicate
- Shows match type badge (Exact / Semantic / Possible), description, and original invoice details
- Two actions: "Dismiss & View Dashboard" (navigate away) or "Keep This Upload" (continue batch)
- **Inline banner** on each queue item shows the duplicate type and is clickable to re-open the modal
- Batch summary shows a separate "Duplicates" count stat

## AI Extraction (`app/ai_agent.py`)

- Model: `claude-sonnet-4-6` with vision (base64 image input)
- Handles Arabic RTL text, translates product names to English
- Extracts full receipt schema: header + line items + shopper metadata
- OCR confidence self-reporting (0.0–1.0); flags receipts below 0.70 for manual review
- Duplicate detection: SHA-256 hash of `user_id + date + amount + vendor`
- PDF support: converts first page to JPEG via PyMuPDF before sending to Claude

### Category Taxonomy (10 top-level)
`Food & Dining`, `Transportation`, `Accommodation`, `Office Supplies`, `Technology`, `Healthcare`, `Entertainment`, `Utilities`, `Travel`, `Other`

## Running Locally

```bash
# Install dependencies
pip install -r requirements.txt

# Set environment variables
cp .env.example .env   # add ANTHROPIC_API_KEY

# Start dev server
python run.py
# → http://localhost:8000
```

## Running with Docker

```bash
docker-compose up --build
# → http://localhost:8000
```

The `data/` and `uploads/` directories are bind-mounted as volumes so data persists across container restarts.

## Database Migrations

There is no migration framework. `app/main.py` performs non-destructive `ALTER TABLE` migrations at startup using `PRAGMA table_info` checks. When adding new columns, follow the same pattern in the `startup_event` function rather than dropping/recreating tables.

## Environment Variables

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Required — Claude API access |
| `DATABASE_URL` | SQLite path (defaults to `./expense_tracker.db`; Docker overrides to `/app/data/expense_tracker.db`) |
| `SECRET_KEY` | JWT signing secret |

## Key Conventions

- All monetary amounts in **SAR** by default
- Dates stored as `YYYY-MM-DD` strings in SQLite
- Times stored as `HH:MM` (24h) strings
- Line items stored both as JSON blob (`Expense.line_items`) for backwards compatibility AND as normalised `ReceiptLineItem` rows
- Frontend pages are served as `FileResponse` by FastAPI routes (no separate static site server)
- CORS is open (`allow_origins=["*"]`) — suitable for local/internal use; restrict before public deployment

## Reference Material

- `Images/Invoices/` — sample Saudi Arabic receipts used for testing OCR extraction
- `Images/Logo/logo.png` — application logo
- `Images/Invoices/OCR_requirement_questionnaire.docx` — original requirements document
