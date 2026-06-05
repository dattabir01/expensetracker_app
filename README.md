# Al-Ameen Holdings — AI-Powered Receipt Intelligence Platform

An intelligent expense tracking and retail analytics web application. Users upload invoice images or PDFs; **Claude Sonnet 4.6 vision AI** extracts fully structured receipt data including line-item detail. Interactive dashboards answer shopper-measurement questions: share of wallet, basket composition, promo uplift, retailer benchmarking, and category deep-dives. Supports Arabic RTL receipts, Saudi VAT (15 %), multi-currency, multi-file batch upload, and a full admin analytics view.

---

## Table of Contents

1. [Features](#features)
2. [Tech Stack](#tech-stack)
3. [Architecture Overview](#architecture-overview)
4. [Project Structure](#project-structure)
5. [Prerequisites](#prerequisites)
6. [Quick Start — Local Dev](#quick-start--local-dev)
7. [Docker Deployment](#docker-deployment)
8. [Environment Variables](#environment-variables)
9. [API Reference](#api-reference)
   - [Authentication](#authentication-endpoints)
   - [Invoices](#invoice-endpoints)
   - [Shopper Intelligence](#shopper-intelligence-endpoints)
   - [Seller Insights](#seller-insights-endpoints)
   - [Analytics — Retailer & Shopper Measurement](#analytics-endpoints)
   - [Data Export](#export-endpoints)
   - [Admin](#admin-endpoints)
10. [Database Schema](#database-schema)
11. [AI Invoice Parsing](#ai-invoice-parsing)
12. [Frontend Architecture](#frontend-architecture)
13. [CSS Component Guide](#css-component-guide)
14. [Authentication & Security](#authentication--security)
15. [Admin Guide](#admin-guide)
16. [Development Notes](#development-notes)
17. [Known Limitations](#known-limitations)

---

## Features

### Core Receipt Processing
- **AI Invoice Extraction** — Upload any receipt or invoice; Claude vision extracts vendor, date, total, payment type, loyalty ID, transaction time, all line items (with brand, subcategory, pack size, promo label), tax, subtotal, and category
- **Richer Line-Item Schema** — Each product is stored as a normalised `receipt_line_items` row: `product_name`, `brand`, `manufacturer`, `subcategory`, `pack_size`, `flavor`, `quantity`, `unit_price`, `discount_value`, `final_price`, `is_on_promotion`
- **OCR Confidence Scoring** — Claude self-reports an extraction confidence (0.0–1.0). Receipts below the 0.70 threshold are automatically flagged `needs_manual_review`
- **Duplicate Detection** — SHA-256 hash of `(user_id, date, amount, vendor)` prevents the same receipt from being counted twice
- **Multi-file Batch Upload** — Upload multiple receipts at once; each is queued and processed sequentially with per-file progress indicators
- **Arabic & RTL Support** — Full support for Arabic receipts (right-to-left), with English translation of vendor and item names
- **Saudi VAT Recognition** — Detects Arabic VAT label `ضريبة` and standard 15 % VAT; stores `tax_amount` and `subtotal` separately
- **Multi-Currency** — SAR, USD, EUR, GBP, AED and more; defaults to SAR
- **PDF Support** — PDFs rendered to high-resolution JPEG (2× zoom via PyMuPDF) before AI processing; page count tracked for multi-page stitch support
- **Source Classification** — Each receipt is tagged: `paper_scan`, `pdf`, `email`, or `screenshot`

### Shopper Intelligence Dashboard (Buyer View)
- **Period filter** — All Time / 30D / 90D / 1Y controls all sections simultaneously; client-side cache prevents redundant API calls
- **Command Center KPIs** — Total spend, avg basket, visit frequency (per month), retailer count, top category, loyalty rate, period-over-period change %
- **Share of Wallet** — Proportional stacked bar + ranked retailer table with **Major / Challenger / Niche** tier classification (top 4 by spend = Major, matching ME market structure)
- **Category Intelligence** — Spending-by-category donut + 12-month horizontal bar trend
- **Basket & Promo Effectiveness** — Period-over-period avg basket per retailer with uplift ▲/▼ indicators
- **Transaction Log** — Full receipt history table

### Seller Insights Dashboard
- Revenue KPIs: total revenue, outstanding balance (invoices > 30 days), avg order value, client count
- Accounts Receivable Aging chart (Current / 1–30 Days / 31–60+ Days)
- Revenue-by-client donut (top 8 clients + Others)
- Top customers table with status badges (Current / Overdue / Late)

### Analytics Module — Retailer & Shopper Measurement
- **Category Deep-Dive** (`/analytics/category`) — Pick any category + period; see 6 KPIs, monthly trend, subcategory donut, retailer breakdown within category, top 20 products (from line items), promo mechanic mix cards
- **Retailer Comparison** (`/analytics/retailer`) — Full benchmark table with sort-by-column; Share of Wallet bar coloured by tier; head-to-head panel (select any two retailers for side-by-side stat cards + normalised radar chart)
- **Basket Composition API** — Line-item aggregates filterable by period, retailer, and category
- **Promo Uplift API** — Current vs prior period avg basket comparison per retailer

### Data Export
- **Row-level CSV** — One row per line item, all transaction header fields included; filterable by period, category, retailer — for Analysts
- **Aggregated Summary JSON** — Category breakdown + retailer ranking for any period — feeds reporting tools (PowerPoint / PDF) for Managers

### Admin Portal
- Separate login page at `/admin/login` (different URL from user login)
- System-wide KPIs across all users
- Per-user stats table with ADMIN chip
- System-wide category and monthly charts
- Secure one-time bootstrap to promote the first admin

### Infrastructure
- JWT authentication (7-day tokens, HS256)
- bcrypt password hashing (direct, no passlib)
- RBAC role field on User (`admin`, `analyst`, `category_manager`, `store_manager`)
- Non-destructive startup migrations — new columns added automatically without data loss
- Multi-file upload queue with sequential processing and live status
- Docker + Docker Compose one-command deployment

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend framework | FastAPI 0.109+ |
| ASGI server | Uvicorn |
| ORM | SQLAlchemy 2.0 |
| Database | SQLite (default) / PostgreSQL-compatible |
| Authentication | python-jose (JWT HS256) + bcrypt |
| AI Vision | Anthropic Claude Sonnet 4.6 |
| PDF rendering | PyMuPDF (fitz) |
| Frontend | Vanilla HTML / CSS / JavaScript |
| Charts | Chart.js 4.4 (CDN) — bar, doughnut, radar |
| Type contracts | TypeScript `.d.ts` interfaces (`frontend/types/receipt.d.ts`) |
| Containerisation | Docker + Docker Compose |

---

## Architecture Overview

```
┌──────────────────────────────────────────────────────────────────────────┐
│                                 Browser                                   │
│                                                                           │
│  index.html   dashboard.html   upload.html   admin.html   admin-login.html│
│  category-deepdive.html        retailer-comparison.html                   │
│                    │                                                       │
│               api.js  ←── JWT-aware fetch wrapper (all API calls)         │
└────────────────────┬─────────────────────────────────────────────────────┘
                     │  HTTP / JSON  (Authorization: Bearer <token>)
┌────────────────────▼─────────────────────────────────────────────────────┐
│                         FastAPI  (app/main.py)                            │
│                                                                           │
│  /api/auth/*          /api/invoices/*      /api/dashboard/*               │
│  /api/insights/*      /api/seller/*        /api/analytics/*               │
│  /api/export/*        /api/admin/*                                        │
│                                                                           │
│  auth.py              ai_agent.py          SQLAlchemy ORM                 │
│  JWT / bcrypt         Claude Sonnet 4.6    models.py                      │
└──────────┬────────────────────┬───────────────────────┬───────────────────┘
           │                    │                       │
    ┌──────▼──────┐   ┌─────────▼────────┐  ┌──────────▼──────────┐
    │  SQLite DB   │   │  Anthropic API   │  │  /uploads directory │
    │  3 tables +  │   │  Claude Sonnet   │  │  (invoice files)    │
    │  line items  │   │  vision model    │  └─────────────────────┘
    └─────────────┘   └─────────────────┘
```

**Receipt upload lifecycle:**

```
Browser → POST /api/invoices/upload (multipart)
  → Validate MIME type
  → Detect source_type (pdf | paper_scan)
  → Save file to /uploads/{uuid}.{ext}
  → INSERT Invoice(status="processing")
  → ai_agent.parse_invoice_with_ai(file_bytes, user_id)
      → If PDF: PyMuPDF page 0 at 2× zoom → JPEG
      → Base64-encode → Claude Sonnet 4.6 vision call
      → Extract: vendor, store, date, time, payment_type, loyalty_id,
                 total, tax, subtotal, category, trip_purpose,
                 promo_mechanic, planned_vs_impulse, ocr_confidence,
                 receipt_type, line_items[]{brand, subcategory, pack_size…}
      → Validate & normalise; score OCR confidence
      → Compute SHA-256 duplicate_hash
      → Flag needs_manual_review if confidence < 0.70
  → Check duplicate_hash against existing expenses
  → INSERT Expense (all header fields)
  → INSERT ReceiptLineItem × N (one per product line)
  → UPDATE Invoice(status="processed")
  → Return {invoice_id, expense_id, is_duplicate, needs_review, extracted}
```

---

## Project Structure

```
ExpenseTracker_App/
│
├── app/                          # FastAPI application package
│   ├── __init__.py
│   ├── main.py                   # App factory, all routes (~1 100 lines)
│   ├── database.py               # SQLAlchemy engine, SessionLocal, Base
│   ├── models.py                 # ORM models: User, Invoice, Expense,
│   │                             #   ReceiptLineItem (+ enums)
│   ├── auth.py                   # JWT, bcrypt, get_current_user/admin deps
│   └── ai_agent.py               # Claude vision parser (confidence, dedup,
│                                 #   source classification, rich line items)
│
├── frontend/                     # Static frontend (served by FastAPI)
│   ├── index.html                # Login / Register
│   ├── dashboard.html            # Shopper Intelligence + Seller Insights
│   ├── upload.html               # Batch invoice upload with AI analysis
│   ├── admin.html                # Admin system-wide analytics
│   ├── admin-login.html          # Separate admin portal login (/admin/login)
│   ├── category-deepdive.html    # Category Deep-Dive analytics page
│   ├── retailer-comparison.html  # Retailer Comparison + Head-to-Head page
│   ├── types/
│   │   └── receipt.d.ts          # TypeScript interfaces for all API shapes
│   └── static/
│       ├── css/
│       │   └── styles.css        # Full stylesheet (Deep Navy + Warm Gold)
│       └── js/
│           ├── api.js            # JWT-aware fetch wrapper + all API helpers
│           └── dashboard.js      # Chart.js rendering + period filter logic
│
├── Images/                       # Logo and reference receipts
│   ├── Logo/
│   │   └── logo.png              # Al-Ameen Holdings eagle emblem
│   └── Invoices/                 # Sample Arabic SAR receipts for testing
│
├── data/                         # SQLite DB (Docker volume mount point)
├── uploads/                      # Uploaded invoice files (Docker volume)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── run.py                        # Local dev entry point (uvicorn + reload)
├── .env.example
├── .gitignore
├── CLAUDE.md
└── README.md
```

---

## Prerequisites

### Local Development
- Python 3.10 or later
- pip
- An **Anthropic API key** (console.anthropic.com)

### Docker Deployment
- Docker Engine 24+
- Docker Compose v2 (`docker compose` — no hyphen)
- An Anthropic API key

---

## Quick Start — Local Dev

### 1. Enter the project directory

```bash
cd ExpenseTracker_App
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```env
ANTHROPIC_API_KEY=sk-ant-api03-...        # Required
SECRET_KEY=change-this-to-a-random-secret  # Required — change before production
DATABASE_URL=sqlite:///./expense_tracker.db # Optional — default shown
```

### 5. Start the server

```bash
python run.py
```

Server starts on **http://localhost:8000** with hot-reload enabled.

### 6. Register and log in

1. Open http://localhost:8000
2. Click **Register**, create an account
3. Log in — redirected to the dashboard

### 7. Upload a test invoice

- Go to **Upload Invoice**
- Drop or select a receipt image (e.g. from `Images/Invoices/`)
- The AI extracts: vendor, store name, date, time, total, all line items with brand/subcategory/promo details, tax, category, OCR confidence
- View results on the **Shopper Intelligence** dashboard

### 8. Explore the Analytics module

- **Sidebar → Category Deep-Dive** (`/analytics/category`) — pick a category to see full product-level breakdown
- **Sidebar → Retailer Comparison** (`/analytics/retailer`) — benchmark all retailers, use the Head-to-Head panel to compare two side-by-side on a radar chart
- **Export CSV** button on either analytics page downloads a row-per-line-item flat file

### 9. Promote yourself to admin (optional)

```bash
# Get your token
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"YOUR_USERNAME","password":"YOUR_PASSWORD"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# Bootstrap — works only when no admin exists yet
curl -s -X POST http://localhost:8000/api/admin/bootstrap \
  -H "Authorization: Bearer $TOKEN"
```

Log out and log back in. A **🛡️ Admin** link appears in the sidebar. The dedicated admin login is at http://localhost:8000/admin/login.

---

## Docker Deployment

### 1. Prepare environment

```bash
cp .env.example .env
# Add ANTHROPIC_API_KEY and a strong SECRET_KEY
```

### 2. Build and start

```bash
docker compose up -d
```

### 3. Open the app

```
http://localhost:8000
```

### Useful commands

```bash
docker compose logs -f                          # Live logs
docker compose down                             # Stop (data preserved)
docker compose up -d --build                    # Rebuild after code changes
docker compose exec app bash                    # Shell inside container
docker inspect expensetracker --format='{{.State.Health.Status}}'
```

### Volume mapping

| Host path | Container path | Contents |
|-----------|---------------|----------|
| `./data/` | `/app/data/` | `expense_tracker.db` |
| `./uploads/` | `/app/uploads/` | Uploaded invoice files |

---

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | **Yes** | — | Claude Sonnet 4.6 API key |
| `SECRET_KEY` | **Yes** | `fallback-secret-change-in-production` | JWT signing secret |
| `DATABASE_URL` | No | `sqlite:///./expense_tracker.db` | SQLAlchemy connection string |

---

## API Reference

All authenticated endpoints require:
```
Authorization: Bearer <access_token>
```

On `401` the frontend clears localStorage and redirects to `/` (or `/admin/login` for admin pages).

---

### Authentication Endpoints

#### `POST /api/auth/register`
Create a new user account.

**Request:**
```json
{ "username": "john", "email": "john@example.com", "password": "secret", "full_name": "John Doe" }
```
**Response `201`:** `{ "message": "User created", "user_id": 1 }`

---

#### `POST /api/auth/login`
Authenticate and receive a JWT token.

**Request:** `{ "username": "john", "password": "secret" }`

**Response `200`:**
```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "user": { "id": 1, "username": "john", "email": "...", "full_name": "John Doe", "is_admin": false }
}
```

---

#### `GET /api/auth/me`
Returns the current user's profile.

---

### Invoice Endpoints

#### `POST /api/invoices/upload`
Upload a receipt file; AI extracts all data; saves `Expense` + all `ReceiptLineItem` rows.

**Request:** `multipart/form-data` — field `file`

**Accepted types:** `image/jpeg`, `image/png`, `image/gif`, `image/webp`, `image/tiff`, `application/pdf`

**Response `200`:**
```json
{
  "invoice_id": 1,
  "expense_id": 1,
  "is_duplicate": false,
  "needs_review": false,
  "extracted": {
    "vendor_name": "Ghat Al-Nasheer Turathi",
    "store_name": "Ghat Al-Nasheer Turathi",
    "date": "2023-01-26",
    "transaction_time": "13:45",
    "total_amount": 516.29,
    "currency": "SAR",
    "payment_type": "card",
    "loyalty_id": null,
    "category": "Food & Dining",
    "trip_purpose": "special_occasion",
    "promo_mechanic": "none",
    "ocr_confidence": 0.92,
    "receipt_type": "paper_scan",
    "needs_manual_review": false,
    "line_items": [
      {
        "product_name": "Sahani Al-Bardan",
        "brand": null,
        "subcategory": "Restaurant / Café",
        "quantity": 1,
        "unit_price": 90.0,
        "discount_value": 0,
        "final_price": 90.0,
        "is_on_promotion": false
      }
    ],
    "tax_amount": 67.34,
    "subtotal": 448.95
  },
  "message": "Invoice processed successfully"
}
```

**New response fields vs v1:**

| Field | Description |
|-------|-------------|
| `is_duplicate` | `true` if the SHA-256 hash matched an existing expense |
| `needs_review` | `true` if `ocr_confidence < 0.70` or duplicate suspected |
| `extracted.store_name` | Specific branch / outlet name |
| `extracted.transaction_time` | `HH:MM` if visible |
| `extracted.payment_type` | `cash \| card \| mada \| apple_pay \| stc_pay \| credit \| unknown` |
| `extracted.loyalty_id` | Loyalty card number if visible |
| `extracted.trip_purpose` | `weekly_shop \| top_up \| special_occasion \| impulse \| work_related \| other` |
| `extracted.promo_mechanic` | `BOGOF \| pct_off \| cashback \| loyalty_pts \| meal_deal \| none` |
| `extracted.ocr_confidence` | `0.0–1.0` — Claude's self-reported accuracy |
| `extracted.receipt_type` | `paper_scan \| pdf \| email \| screenshot` |
| `line_items[].brand` | Product brand (if visible) |
| `line_items[].subcategory` | e.g. `"Carbonated Drinks"`, `"Fresh Produce"` |
| `line_items[].pack_size` | e.g. `"500ml"`, `"1kg"`, `"6-pack"` |
| `line_items[].discount_value` | Monetary discount on this line |
| `line_items[].is_on_promotion` | `true` if any discount or promo label present |
| `line_items[].promo_label` | e.g. `"Buy 2 Get 1"`, `"20% off"` |

---

#### `GET /api/invoices`
List all invoices for the current user, newest first, with linked expense data.

---

### Shopper Intelligence Endpoints

All scoped to the current authenticated user. All support a `?days=` query parameter (`0` = all time, `30` / `90` / `365` for rolling windows).

---

#### `GET /api/insights/overview?days=0`
Command Center KPIs.

**Response:**
```json
{
  "total_spend": 741.74,
  "avg_basket": 105.96,
  "visit_count": 7,
  "retailer_count": 4,
  "top_category": "Food & Dining",
  "loyalty_rate": 50.0,
  "freq_per_month": 2.3,
  "change_pct": 12.5,
  "prev_spend": 659.32
}
```

| Field | Description |
|-------|-------------|
| `loyalty_rate` | % of vendors visited more than once |
| `freq_per_month` | `visit_count / (days / 30)` — `null` for all-time |
| `change_pct` | % change vs prior equivalent period; `null` for all-time |

---

#### `GET /api/insights/wallet-share?days=0`
Retailers ranked by share of spend; tier classification.

**Response:** Array sorted by spend descending.
```json
[
  {
    "vendor": "Noon Food",
    "amount": 132.30,
    "share_pct": 17.8,
    "visits": 3,
    "avg_basket": 44.10,
    "last_visit": "2026-02-03",
    "tier": "Major"
  }
]
```

Tier logic: rank 1–4 = `"Major"` (ME's 4 big players), 5–8 = `"Challenger"`, 9+ = `"Niche"`.

---

#### `GET /api/insights/promo?days=30`
Promo effectiveness — avg basket current period vs prior equivalent period.

**Response:**
```json
[
  {
    "vendor": "Noon Food",
    "curr_avg": 44.10,
    "prev_avg": 38.50,
    "uplift_pct": 14.5,
    "curr_visits": 3,
    "curr_total": 132.30
  }
]
```

Sorted by `abs(uplift_pct)` descending. `uplift_pct` is `null` when no prior-period data exists.

---

### Seller Insights Endpoints

Buyer data re-pivoted: `vendor_name` = client, `amount` = revenue.

#### `GET /api/seller/summary`
```json
{ "total_revenue": 741.74, "outstanding_balance": 516.29, "aov": 105.96, "invoice_count": 7 }
```

#### `GET /api/seller/customers`
Array of customers with `total_invoiced`, `invoice_count`, `status` (Current / Overdue / Late), `last_transaction`.

#### `GET /api/seller/aging`
Buckets: `"Current"`, `"1-30 Days"`, `"31-60+ Days"` — each with `amount` and `count`.

---

### Analytics Endpoints

#### `GET /api/analytics/basket-composition`

**Query params:** `days`, `retailer`, `category`

Returns line-item aggregates: top 50 products by spend + subcategory rollup.

```json
{
  "products": [
    {
      "product_name": "Pepsi 500ml",
      "brand": "Pepsi",
      "subcategory": "Carbonated Drinks",
      "total_units": 6,
      "avg_unit_price": 4.50,
      "total_spend": 27.00,
      "total_discount": 0,
      "promo_rate_pct": 0
    }
  ],
  "subcategories": [
    { "subcategory": "Carbonated Drinks", "total_spend": 27.00, "item_count": 6, "total_discount": 0 }
  ]
}
```

---

#### `GET /api/analytics/retailer-comparison?days=0`

Full retailer benchmark — all retailers with tier, share, avg basket, loyalty usage %, promo mechanics used, top 3 categories.

```json
[
  {
    "vendor": "Noon Food",
    "tier": "Major",
    "visits": 3,
    "total_spend": 132.30,
    "avg_basket": 44.10,
    "share_pct": 17.8,
    "category_count": 1,
    "loyalty_usage_pct": 0.0,
    "promo_mechanics": [],
    "top_categories": [{ "category": "Food & Dining", "spend": 132.30 }],
    "last_visit": "2026-02-03"
  }
]
```

---

#### `GET /api/analytics/category-deepdive?category=Food+%26+Dining&days=0`

Full deep-dive for one category:

```json
{
  "category": "Food & Dining",
  "kpis": {
    "total_spend": 736.79, "avg_basket": 122.80, "visit_count": 6,
    "total_tax": 67.54, "promo_rate_pct": 0, "loyalty_rate_pct": 0
  },
  "retailers": [{ "vendor": "...", "visits": 1, "total": 516.29, "share_pct": 70.1, "..." : "..." }],
  "monthly": [{ "month": "2026-02", "total": 220.50, "count": 5 }],
  "products": [{ "product_name": "...", "brand": "...", "subcategory": "...", "..." : "..." }],
  "promo_mix": [{ "mechanic": "none", "count": 6, "total": 736.79 }],
  "subcategories": [{ "subcategory": "Restaurant / Café", "total_spend": 736.79, "item_count": 6 }]
}
```

---

### Export Endpoints

#### `GET /api/export/csv?days=30&category=&retailer=`
Streams a CSV file — one row per line item, all transaction header columns included.

**Headers:** `receipt_id`, `vendor_name`, `store_name`, `expense_date`, `transaction_time`, `receipt_total`, `currency`, `payment_type`, `loyalty_id`, `receipt_category`, `promo_mechanic`, `trip_purpose`, `planned_vs_impulse`, `ocr_confidence`, `source_type`, `product_name`, `brand`, `subcategory`, `pack_size`, `flavor`, `quantity`, `unit_price`, `discount_value`, `final_price`, `is_on_promotion`, `promo_label`

**Auth required:** Yes — any authenticated user (Analyst role)

---

#### `GET /api/export/summary?days=30`
Returns aggregated JSON for reporting tools (feed into PowerPoint / PDF generation).

```json
{
  "period_days": 30,
  "generated_at": "2026-02-19T16:00:00",
  "summary": { "total_spend": 220.50, "transaction_count": 5, "retailer_count": 2, "avg_basket": 44.10 },
  "category_breakdown": [{ "category": "Food & Dining", "total": 220.50, "visits": 5, "share_pct": 100.0 }],
  "retailer_ranking": [{ "vendor": "Noon Food", "total": 132.30, "visits": 3, "avg_basket": 44.10, "share_pct": 60.0 }]
}
```

**Auth required:** Yes — any authenticated user (Manager role)

---

### Admin Endpoints

All require `is_admin = true` (except `bootstrap`).

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/admin/bootstrap` | Promote caller to admin — works only when 0 admins exist |
| `GET` | `/api/admin/summary` | System-wide KPIs across all users |
| `GET` | `/api/admin/users` | All users with invoice count + total spent |
| `GET` | `/api/admin/categories` | System-wide category breakdown |
| `GET` | `/api/admin/monthly` | System-wide 12-month trend |

---

## Database Schema

### Entity Relationship Diagram

```
┌──────────────────────┐       ┌───────────────────────────┐
│        users         │       │         invoices           │
├──────────────────────┤       ├───────────────────────────┤
│ id           PK INT  │◄──┐   │ id             PK INT     │
│ username     STR(50) │   │   │ user_id        FK → users │
│ email        STR(255)│   └───│ filename       STR(255)   │
│ hashed_pw    STR(255)│       │ original_file  STR(255)   │
│ full_name    STR(255)│       │ status         STR(20)    │
│ is_admin     BOOL    │       │ source_type    STR(20)    │
│ role         STR(30) │       │ page_count     INT        │
│ region       STR(100)│       │ parent_invoice FK (self)  │
│ shopper_seg  STR(100)│       └───────────────────────────┘
│ created_at   DATETIME│                    │ 1:1
└──────────────────────┘                    ▼
                                ┌───────────────────────────┐
                                │         expenses           │
                                ├───────────────────────────┤
                                │ id             PK INT     │
                                │ user_id        FK → users │
                                │ invoice_id     FK → inv.  │
                                │ vendor_name    STR(255)   │
                                │ store_name     STR(255)   │
                                │ expense_date   STR(20)    │
                                │ transaction_time STR(10)  │
                                │ amount         FLOAT      │
                                │ currency       STR(10)    │
                                │ payment_type   STR(50)    │
                                │ loyalty_id     STR(100)   │
                                │ category       STR(100)   │
                                │ trip_purpose   STR(50)    │
                                │ planned_vs_imp STR(20)    │
                                │ promo_mechanic STR(100)   │
                                │ mission_type   STR(100)   │
                                │ ocr_confidence FLOAT      │
                                │ needs_review   BOOL       │
                                │ review_reason  STR(255)   │
                                │ duplicate_hash STR(64)    │
                                │ source_type    STR(20)    │
                                │ tax_amount     FLOAT      │
                                │ subtotal       FLOAT      │
                                │ line_items     TEXT(JSON) │ ← legacy fallback
                                └───────────────────────────┘
                                           │ 1:many
                                           ▼
                                ┌───────────────────────────┐
                                │    receipt_line_items      │
                                ├───────────────────────────┤
                                │ id             PK INT     │
                                │ expense_id     FK → exp.  │
                                │ product_name   STR(500)   │
                                │ brand          STR(255)   │
                                │ manufacturer   STR(255)   │
                                │ barcode        STR(50)    │
                                │ category       STR(100)   │
                                │ subcategory    STR(100)   │
                                │ pack_size      STR(50)    │
                                │ flavor         STR(100)   │
                                │ quantity       FLOAT      │
                                │ unit_price     FLOAT      │
                                │ total_price    FLOAT      │
                                │ discount_value FLOAT      │
                                │ final_price    FLOAT      │
                                │ is_on_promotion BOOL      │
                                │ promo_label    STR(100)   │
                                └───────────────────────────┘
```

### Startup Migrations

On every server start, non-destructive `ALTER TABLE` statements add any missing columns automatically — no data loss, no manual migration steps required:

```
users        → role, region, shopper_segment
invoices     → source_type, page_count, parent_invoice_id
expenses     → store_name, transaction_time, payment_type, loyalty_id,
               trip_purpose, planned_vs_impulse, promo_mechanic, mission_type,
               ocr_confidence, needs_manual_review, review_reason,
               duplicate_hash, source_type
receipt_line_items → created by SQLAlchemy create_all (new table)
```

---

## AI Invoice Parsing

### Model & Configuration

| Setting | Value |
|---------|-------|
| Model ID | `claude-sonnet-4-6` |
| Max output tokens | `2048` (increased from 1024 for full line-item extraction) |
| OCR confidence threshold | `0.70` — below this triggers `needs_manual_review` |
| Duplicate detection | SHA-256 of `user_id + date + amount + vendor` |

### Extracted Fields (v2 schema)

**Transaction header:** `vendor_name`, `store_name`, `date`, `transaction_time`, `total_amount`, `currency`, `payment_type`, `loyalty_id`, `tax_amount`, `subtotal`, `category`

**Respondent metadata:** `trip_purpose`, `planned_vs_impulse`, `promo_mechanic`, `receipt_type`, `ocr_confidence`

**Per line item:** `product_name`, `brand`, `manufacturer`, `barcode`, `category`, `subcategory`, `pack_size`, `flavor`, `quantity`, `unit_price`, `total_price`, `discount_value`, `final_price`, `is_on_promotion`, `promo_label`

### OCR Confidence Logic

```python
OCR_CONFIDENCE_THRESHOLD = 0.70

# Claude self-scores each extraction 0.0 – 1.0:
#   1.0 = perfectly clear printed digital receipt
#   0.7 = legible paper scan, minor blur
#   0.5 = handwritten or significantly blurred
#   0.3 = partial / damaged receipt

if confidence < OCR_CONFIDENCE_THRESHOLD:
    expense.needs_manual_review = True
    expense.review_reason = "low_confidence"
```

### Duplicate Detection

```python
def compute_duplicate_hash(user_id, date_str, amount, vendor) -> str:
    raw = f"{user_id}|{date_str}|{round(amount, 2)}|{vendor.strip().lower()}"
    return hashlib.sha256(raw.encode()).hexdigest()
```

If the hash matches an existing expense, `is_duplicate=True` is returned and `review_reason` is set to `"duplicate_suspect"`. The record is saved anyway (user decides whether to delete).

### PDF Handling

```python
import fitz  # PyMuPDF
doc = fitz.open(stream=file_bytes, filetype="pdf")
page_count = len(doc)          # stored on Invoice.page_count
page = doc[0]                  # first page only for now
pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0))  # 2× zoom
jpeg_bytes = pix.tobytes("jpeg")
```

### Category Taxonomy

10 top-level categories, each with subcategories used in line-item classification:

| Category | Example subcategories |
|----------|----------------------|
| Food & Dining | Fresh Produce, Meat & Seafood, Beverages, Snacks, Restaurant / Café, Fast Food |
| Transportation | Fuel, Taxi / Ride-hail, Public Transit, Parking |
| Healthcare | Pharmacy, Medical Consultation, Lab / Diagnostics |
| Technology | Electronics, Software / Subscriptions, Accessories |
| Entertainment | Cinema, Gaming, Events / Concerts, Streaming |
| Travel | Flights, Hotels, Tour Packages |
| Utilities | Electricity, Water, Internet, Mobile Top-up |
| Accommodation | — |
| Office Supplies | — |
| Other | Other |

---

## Frontend Architecture

### Page Map

| URL | File | Purpose |
|-----|------|---------|
| `/` | `index.html` | Login / Register |
| `/dashboard` | `dashboard.html` | Shopper Intelligence + Seller Insights |
| `/upload` | `upload.html` | Batch invoice upload (multi-file queue) |
| `/admin/login` | `admin-login.html` | Admin portal login (separate URL) |
| `/admin` | `admin.html` | Admin system-wide analytics |
| `/analytics/category` | `category-deepdive.html` | Category Deep-Dive |
| `/analytics/retailer` | `retailer-comparison.html` | Retailer Comparison + Head-to-Head |

### Sidebar Navigation

Both analytics pages and the dashboard inject an **Admin** nav item for `is_admin` users via inline JS:

```javascript
if (user.is_admin) {
  const a = document.createElement('a');
  a.href = '/admin'; a.className = 'nav-item';
  a.innerHTML = '<span class="nav-icon">🛡️</span><span>Admin</span>';
  document.querySelector('.sidebar-nav').appendChild(a);
}
```

### `api.js` — Complete Function Inventory

| Function | Method & Path |
|----------|--------------|
| `login(user, pass)` | POST `/api/auth/login` |
| `register(user, email, pass, name)` | POST `/api/auth/register` |
| `getMe()` | GET `/api/auth/me` |
| `uploadInvoice(file)` | POST `/api/invoices/upload` |
| `getInvoices()` | GET `/api/invoices` |
| `getDashboardSummary()` | GET `/api/dashboard/summary` |
| `getDashboardCategories()` | GET `/api/dashboard/categories` |
| `getDashboardMonthly()` | GET `/api/dashboard/monthly` |
| `getDashboardRecent()` | GET `/api/dashboard/recent` |
| `getInsightsOverview(days)` | GET `/api/insights/overview` |
| `getInsightsWalletShare(days)` | GET `/api/insights/wallet-share` |
| `getInsightsPromo(days)` | GET `/api/insights/promo` |
| `getSellerSummary()` | GET `/api/seller/summary` |
| `getSellerCustomers()` | GET `/api/seller/customers` |
| `getSellerAging()` | GET `/api/seller/aging` |
| `getCategoryDeepdive(cat, days)` | GET `/api/analytics/category-deepdive` |
| `getRetailerComparison(days)` | GET `/api/analytics/retailer-comparison` |
| `getBasketComposition(days, retailer, cat)` | GET `/api/analytics/basket-composition` |
| `getExportSummary(days)` | GET `/api/export/summary` |
| `adminBootstrap()` | POST `/api/admin/bootstrap` |
| `getAdminSummary()` | GET `/api/admin/summary` |
| `getAdminUsers()` | GET `/api/admin/users` |
| `getAdminCategories()` | GET `/api/admin/categories` |
| `getAdminMonthly()` | GET `/api/admin/monthly` |
| `getCurrentUser()` | localStorage read |
| `requireAuth()` | Redirect to `/` if no token |
| `logout()` | Clear localStorage + redirect |

### `dashboard.js` — Key Structures

**Period state & caching:**
```javascript
let activePeriod = 0;              // 0 = all time, 30 / 90 / 365
const _insightsCache = {};         // keyed by period string — avoids refetch on tab switch
const _cache = { seller: null };
```

**Charts rendered:** `donutChart`, `barChart`, `agingChart`, `revenueDonut` (Chart.js 4.4)

**Period switching:** `switchPeriod(days)` updates button state, invalidates nothing (cache by key), calls `loadInsightsDashboard(days)`.

### TypeScript Interfaces

`frontend/types/receipt.d.ts` provides full type contracts for all API response shapes and proposed React component props:

- `Receipt`, `ReceiptLineItem` — core data models
- `InsightsOverview`, `WalletShareEntry`, `PromoEntry`
- `BasketCompositionResponse`, `RetailerComparisonEntry`
- `CategoryDeepdiveResponse`, `ExportSummaryResponse`
- React component prop interfaces: `CategorySelectorProps`, `KpiCommandCenterProps`, `RetailerTableProps`, `ProductTableProps`, `PromoMechanicMixProps`, `ExportToolbarProps`

---

## CSS Component Guide

### Design Tokens

```css
:root {
  --navy:        #0D1B2A;   /* Deep Navy — sidebar, headings */
  --navy-mid:    #162236;
  --navy-light:  #1E3250;
  --gold:        #C9A84C;   /* Warm Gold — primary accent */
  --gold-light:  #DBBF6C;
  --gold-dark:   #A07830;
  --success:     #16A34A;
  --warning:     #D97706;
  --danger:      #DC2626;
  --bg:          #F5F3EE;   /* Warm off-white page background */
  --sidebar-width: 256px;
  --border-radius: 12px;
}
```

### Layout Classes

| Class | Description |
|-------|-------------|
| `.app-layout` | `display:flex` full-height container |
| `.sidebar` | 256 px fixed, deep navy gradient |
| `.main-content` | `margin-left:256px`, flex column |
| `.topbar` | 64 px sticky header |
| `.page-content` | `padding:28px` |

### Insight-specific Components (new)

| Class | Description |
|-------|-------------|
| `.period-filter` / `.period-btn` | All Time / 30D / 90D / 1Y toggle |
| `.section-header` / `.section-title` | Section label rows |
| `.wallet-bar-track` / `.wallet-segment` | Proportional spend bar |
| `.tier-badge` + `.tier-major` / `.tier-challenger` / `.tier-niche` | Retailer tier pills |
| `.kpi-trend.up` / `.kpi-trend.down` | Period-change trend chips (▲ green / ▼ red) |
| `.wallet-table` / `.promo-table` | Analytics table styles |
| `.insight-section` | White bordered card for analytics content blocks |
| `.uplift-pos` / `.uplift-neg` | Promo uplift colour coding |

### Category Badges

```
.badge-food  .badge-transport  .badge-accom   .badge-office
.badge-tech  .badge-health     .badge-entertain .badge-utilities
.badge-travel  .badge-other
```

### Multi-file Upload Components

| Class | Description |
|-------|-------------|
| `.file-queue` / `.fqi` | Queue container + individual file item |
| `.fqi-status-badge` + `.queued` / `.processing` / `.done` / `.failed` | Status pills |
| `.upload-progress` / `.progress-track` / `.progress-fill` | Batch progress bar |
| `.batch-summary` / `.batch-stat` | Post-upload summary card |

### Responsive Breakpoints

At `max-width: 768px`: sidebar collapses to 64 px (icons only), charts stack to 1 column, KPI grid → 2 columns.

---

## Authentication & Security

### JWT Flow

```
Login → HS256 JWT: { sub: "username", exp: now + 7 days }
      → stored in localStorage["access_token"]
      → sent as Authorization: Bearer header on every request
      → 401 → clearAuth() → redirect to / (or /admin/login for admin pages)
```

### Admin Portal Separation

Two completely separate login flows:

| Flow | Login URL | On 401 redirect to |
|------|-----------|-------------------|
| Regular user | `/` | `/` |
| Admin | `/admin/login` | `/admin/login` |

`admin-login.html` verifies `is_admin` from the login response before redirecting to `/admin`. If `is_admin` is false, credentials are cleared and an error is shown.

`admin.html` also has an immediate JS guard:
```javascript
if (!user || !user.is_admin) window.location.href = "/admin/login";
```

### RBAC Roles

The `User.role` field supports four values: `admin`, `analyst`, `category_manager`, `store_manager`. Currently used for data classification and TypeScript interface contracts. Endpoint-level enforcement per role is the recommended next step for production.

### Security Checklist for Production

- [ ] Set a long random `SECRET_KEY` (`openssl rand -hex 32`)
- [ ] Restrict CORS `allow_origins` to your domain
- [ ] Deploy behind HTTPS (nginx / Caddy / Traefik)
- [ ] Rotate `ANTHROPIC_API_KEY` if ever exposed
- [ ] Add `max_upload_size` FastAPI middleware
- [ ] Consider PostgreSQL for multi-user concurrency

---

## Admin Guide

### Creating the First Admin

```bash
# Step 1 — get your token
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"YOUR_USERNAME","password":"YOUR_PASSWORD"}' \
  | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# Step 2 — bootstrap (works only once — when zero admins exist)
curl -s -X POST http://localhost:8000/api/admin/bootstrap \
  -H "Authorization: Bearer $TOKEN"
# → {"message":"YOUR_USERNAME is now an admin"}

# Step 3 — log out and log back in
# is_admin:true is now in the login response
# 🛡️ Admin nav item appears in the sidebar
```

Admin login going forward: **http://localhost:8000/admin/login**

---

## Development Notes

### Hot-reload

`python run.py` passes `reload=True` to uvicorn — server restarts automatically on any Python file change. Frontend changes (HTML/CSS/JS) take effect on browser refresh with no restart needed.

### Adding a New Expense Category

1. Add string to `CATEGORIES` in `app/ai_agent.py`
2. Add to `SUBCATEGORIES` dict in `app/ai_agent.py`
3. Add `.badge-{name}` CSS rule in `styles.css`
4. Add entry to `CATEGORY_BADGE` in `dashboard.js`
5. Add option to `<select>` in `category-deepdive.html`

### Switching from SQLite to PostgreSQL

1. `pip install psycopg2-binary`
2. Set `DATABASE_URL=postgresql://user:pass@host:5432/dbname`
3. Remove `connect_args={"check_same_thread": False}` from `database.py`
4. Wrap the startup `PRAGMA` migration block in a SQLite dialect check or remove it (columns are created by `create_all` on a fresh database)

### Database Location

| Mode | Path |
|------|------|
| Local dev | `./expense_tracker.db` |
| Docker | `/app/data/expense_tracker.db` → `./data/expense_tracker.db` on host |

---

## Known Limitations

| Limitation | Detail |
|-----------|--------|
| Single-page PDF | Only page 1 of a PDF is sent to the AI; `page_count` is stored for future multi-page stitching |
| Synchronous AI call | Upload blocks until Claude responds (typically 5–15 s per receipt) |
| SQLite concurrency | Single-writer limitation; use PostgreSQL for high-concurrency production |
| No expense editing | Extracted data cannot be corrected in the UI after upload |
| Manual review queue | Receipts flagged `needs_manual_review` are marked in the DB but there is no dedicated review UI yet |
| RBAC enforcement | `User.role` field exists and is stored, but endpoint-level access control per role is not yet implemented |
| English output | Arabic names are translated to English; original Arabic text is not stored |
| Admin self-promotion only | No UI to promote other users; requires bootstrap curl or direct DB edit |
| No file size cap | Add `ContentSizeLimitMiddleware` from `starlette` if needed |
