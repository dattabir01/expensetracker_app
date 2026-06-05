/**
 * TypeScript Interfaces — Retailer & Shopper Measurement Module
 * Al-Ameen Holdings · Receipt Intelligence Platform
 *
 * These interfaces describe the full data contract between the FastAPI backend
 * and any TypeScript/React frontend that consumes it.
 */

// ─── Enumerations ─────────────────────────────────────────────────────────────

export type UserRole =
  | "admin"
  | "analyst"
  | "category_manager"
  | "store_manager";

export type ReceiptSource =
  | "paper_scan"
  | "pdf"
  | "email"
  | "screenshot";

export type PaymentType =
  | "cash"
  | "card"
  | "mada"
  | "apple_pay"
  | "stc_pay"
  | "credit"
  | "unknown";

export type TripPurpose =
  | "weekly_shop"
  | "top_up"
  | "special_occasion"
  | "impulse"
  | "work_related"
  | "other";

export type PlannedVsImpulse = "planned" | "impulse" | "mixed";

export type PromoMechanic =
  | "BOGOF"
  | "pct_off"
  | "cashback"
  | "loyalty_pts"
  | "meal_deal"
  | "none";

export type RetailerTier = "Major" | "Challenger" | "Niche";

export type Category =
  | "Food & Dining"
  | "Transportation"
  | "Accommodation"
  | "Office Supplies"
  | "Technology"
  | "Healthcare"
  | "Entertainment"
  | "Utilities"
  | "Travel"
  | "Other";

// ─── Core Models ──────────────────────────────────────────────────────────────

/** A single product line item extracted from a receipt. */
export interface ReceiptLineItem {
  id:             number;
  expense_id:     number;

  // Product identity
  product_name:   string;
  brand:          string | null;
  manufacturer:   string | null;
  barcode:        string | null;

  // Classification
  category:       Category | null;
  subcategory:    string | null;     // e.g. "Carbonated Drinks", "Fresh Produce"

  // Product attributes
  pack_size:      string | null;     // e.g. "500ml", "1kg", "6-pack"
  flavor:         string | null;

  // Pricing
  quantity:       number;
  unit_price:     number;
  total_price:    number;            // quantity × unit_price before discount
  discount_value: number;            // monetary amount saved
  final_price:    number;            // total_price − discount_value

  // Promotion
  is_on_promotion: boolean;
  promo_label:    string | null;     // e.g. "Buy 2 Get 1", "20% off"
}

/** Transaction header extracted from a receipt (one per scanned document). */
export interface Receipt {
  id:                  number;
  user_id:             number;
  invoice_id:          number;

  // Transaction header
  vendor_name:         string;
  store_name:          string;       // specific branch / outlet
  expense_date:        string;       // ISO date: YYYY-MM-DD
  transaction_time:    string | null; // HH:MM
  amount:              number;        // total paid
  currency:            string;        // ISO 4217
  payment_type:        PaymentType;
  loyalty_id:          string | null;
  tax_amount:          number | null;
  subtotal:            number | null;

  // Classification
  category:            Category;
  description:         string;

  // Respondent metadata
  trip_purpose:        TripPurpose | null;
  planned_vs_impulse:  PlannedVsImpulse | null;
  promo_mechanic:      PromoMechanic | null;
  mission_type:        string | null;

  // OCR quality
  ocr_confidence:      number;        // 0.0–1.0
  needs_manual_review: boolean;
  review_reason:       string | null;
  source_type:         ReceiptSource;
  duplicate_hash:      string;

  // Relations
  line_items:          ReceiptLineItem[];
  created_at:          string;
}

// ─── API Response Shapes ──────────────────────────────────────────────────────

export interface InsightsOverview {
  total_spend:     number;
  avg_basket:      number;
  visit_count:     number;
  retailer_count:  number;
  top_category:    Category;
  loyalty_rate:    number;           // %
  freq_per_month:  number | null;
  change_pct:      number | null;    // vs prior period
  prev_spend:      number;
}

export interface WalletShareEntry {
  vendor:      string;
  amount:      number;
  share_pct:   number;
  visits:      number;
  avg_basket:  number;
  last_visit:  string;
  tier:        RetailerTier;
}

export interface PromoEntry {
  vendor:       string;
  curr_avg:     number;
  prev_avg:     number | null;
  uplift_pct:   number | null;
  curr_visits:  number;
  curr_total:   number;
}

// ─── Analytics Responses ──────────────────────────────────────────────────────

export interface BasketCompositionResponse {
  products: {
    product_name:    string;
    brand:           string | null;
    subcategory:     string | null;
    category:        Category | null;
    total_units:     number;
    line_count:      number;
    avg_unit_price:  number;
    total_spend:     number;
    total_discount:  number;
    promo_rate_pct:  number;
  }[];
  subcategories: {
    subcategory:    string;
    total_spend:    number;
    item_count:     number;
    total_discount: number;
  }[];
}

export interface RetailerComparisonEntry {
  vendor:             string;
  tier:               RetailerTier;
  visits:             number;
  total_spend:        number;
  avg_basket:         number;
  last_visit:         string;
  share_pct:          number;
  category_count:     number;
  loyalty_usage_pct:  number;
  promo_mechanics:    PromoMechanic[];
  top_categories:     { category: Category; spend: number }[];
}

export interface CategoryDeepdiveResponse {
  category: Category;
  kpis: {
    total_spend:       number;
    avg_basket:        number;
    visit_count:       number;
    total_tax:         number;
    promo_rate_pct:    number;
    loyalty_rate_pct:  number;
  };
  retailers: {
    vendor:      string;
    visits:      number;
    total:       number;
    avg_basket:  number;
    last_visit:  string;
    share_pct:   number;
  }[];
  monthly: { month: string; total: number; count: number }[];
  products: {
    product_name:    string;
    brand:           string | null;
    subcategory:     string | null;
    total_spend:     number;
    total_units:     number;
    freq:            number;
    avg_price:       number;
    total_discount:  number;
    promo_rate_pct:  number;
  }[];
  promo_mix: { mechanic: PromoMechanic; count: number; total: number }[];
  subcategories: { subcategory: string; total_spend: number; item_count: number }[];
}

export interface ExportSummaryResponse {
  period_days:   number;
  generated_at:  string;
  summary: {
    total_spend:        number;
    transaction_count:  number;
    retailer_count:     number;
    avg_basket:         number;
  };
  category_breakdown: {
    category:   Category;
    total:      number;
    visits:     number;
    share_pct:  number;
  }[];
  retailer_ranking: {
    vendor:      string;
    total:       number;
    visits:      number;
    avg_basket:  number;
    share_pct:   number;
  }[];
}

// ─── React Component Props (for Category Deep-Dive view) ─────────────────────

/**
 * Proposed component structure for the Category Deep-Dive view.
 *
 * <CategoryDeepdivePage>            ← route: /analytics/category
 *   <CategorySelector />             ← dropdown + period filter
 *   <KpiCommandCenter data={kpis} /> ← 5 stat cards
 *   <TrendChart data={monthly} />    ← bar chart
 *   <SubcategoryDonut data={subcats} />
 *   <RetailerTable data={retailers} />
 *   <ProductTable data={products} /> ← line-item level
 *   <PromoMechanicMix data={promo_mix} />
 *   <ExportToolbar category onExportCSV onExportSummary />
 * </CategoryDeepdivePage>
 *
 * <RetailerComparisonPage>          ← route: /analytics/retailer
 *   <GlobalFilters />                ← time range, region, segment, mission
 *   <TierLegend />                   ← Major / Challenger / Niche
 *   <WalletShareBar retailers />
 *   <RetailerBenchmarkTable retailers />
 *   <HeadToHeadChart retailerA retailerB />
 * </RetailerComparisonPage>
 *
 * <BasketCompositionPage>           ← route: /analytics/basket
 *   <FilterBar />
 *   <SubcategoryDonut />
 *   <ProductLeaderboard />
 *   <DiscountHeatmap />
 * </BasketCompositionPage>
 */

export interface CategorySelectorProps {
  value:    Category | "";
  onChange: (cat: Category | "") => void;
}

export interface KpiCommandCenterProps {
  totalSpend:       number;
  avgBasket:        number;
  visitCount:       number;
  promoRatePct:     number;
  loyaltyRatePct:   number;
  periodLabel:      string;
}

export interface RetailerTableProps {
  retailers: CategoryDeepdiveResponse["retailers"];
}

export interface ProductTableProps {
  products: CategoryDeepdiveResponse["products"];
  onClickProduct?: (productName: string) => void;
}

export interface PromoMechanicMixProps {
  promoMix: { mechanic: PromoMechanic; count: number; total: number }[];
}

export interface ExportToolbarProps {
  category:        Category;
  days:            number;
  onExportCSV:     () => void;
  onExportSummary: () => Promise<ExportSummaryResponse>;
}
