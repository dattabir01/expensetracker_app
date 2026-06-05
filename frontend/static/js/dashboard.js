// ─── Palette ─────────────────────────────────────────────────────────────────
const CATEGORY_COLORS = [
  "#C9A84C", "#1A4A7A", "#2E7D52", "#C15A2E", "#4A6FA5",
  "#9C6B2E", "#2D6B8C", "#7A3B69", "#4A7C59", "#854D0E",
];

const WALLET_COLORS = [
  "#1A4A7A", "#C9A84C", "#2E7D52", "#C15A2E", "#4A6FA5",
  "#9C6B2E", "#2D6B8C", "#7A3B69", "#4A7C59", "#854D0E",
];

const CATEGORY_BADGE = {
  "Food & Dining":   "badge-food",
  "Transportation":  "badge-transport",
  "Accommodation":   "badge-accom",
  "Office Supplies": "badge-office",
  "Technology":      "badge-tech",
  "Healthcare":      "badge-health",
  "Entertainment":   "badge-entertain",
  "Utilities":       "badge-utilities",
  "Travel":          "badge-travel",
  "Other":           "badge-other",
};

// Aging status colours
const AGING_COLORS  = ["#16A34A", "#D97706", "#DC2626"];
const AGING_BUCKETS = ["Current", "1-30 Days", "31-60+ Days"];

// ─── Formatters ───────────────────────────────────────────────────────────────
function formatCurrency(amount, currency = "SAR") {
  if (amount == null) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency", currency: currency || "SAR",
    minimumFractionDigits: 2, maximumFractionDigits: 2,
  }).format(amount);
}

function formatDate(dateStr) {
  if (!dateStr) return "—";
  try {
    return new Date(dateStr).toLocaleDateString("en-US", {
      year: "numeric", month: "short", day: "numeric",
    });
  } catch { return dateStr; }
}

function categoryBadge(cat) {
  const cls = CATEGORY_BADGE[cat] || "badge-other";
  return `<span class="badge ${cls}">${cat || "Other"}</span>`;
}

// ─── State ─────────────────────────────────────────────────────────────────
let activePeriod = 0;   // days; 0 = all time
const _insightsCache = {};   // keyed by period days string
const _cache = { seller: null };

// ─── Chart instances ──────────────────────────────────────────────────────────
let donutChart = null, barChart = null, agingChart = null, revenueDonut = null;

// ═════════════════════════════════════════════════════════════════════════════
// PERIOD FILTER
// ═════════════════════════════════════════════════════════════════════════════
function switchPeriod(days) {
  activePeriod = days;

  // Update button styles
  document.querySelectorAll(".period-btn").forEach(btn => {
    btn.classList.toggle("active", +btn.dataset.days === days);
  });

  // Period label
  const labels = { 0: "All time", 30: "Last 30 days", 90: "Last 90 days", 365: "Last 12 months" };
  const el = document.getElementById("kpi-period-label");
  if (el) el.textContent = labels[days] || `Last ${days} days`;

  const promoEl = document.getElementById("promo-period-label");
  if (promoEl) {
    const d = days || 30;
    promoEl.textContent = `vs. prior ${d}-day period`;
  }

  loadInsightsDashboard(days);
}

// ═════════════════════════════════════════════════════════════════════════════
// BUYER / INSIGHTS VIEW
// ═════════════════════════════════════════════════════════════════════════════
async function loadInsightsDashboard(days) {
  const key = String(days);
  if (_insightsCache[key]) {
    const c = _insightsCache[key];
    renderInsightsKPIs(c.overview);
    renderWalletBar(c.wallet);
    renderWalletTable(c.wallet);
    renderDonutChart(c.categories);
    renderBarChart(c.monthly);
    renderPromoTable(c.promo, days);
    populateRecent(c.recent);
    return;
  }

  try {
    const promoDays = days || 30;
    const [overview, wallet, categories, monthly, promo, recent] = await Promise.all([
      getInsightsOverview(days),
      getInsightsWalletShare(days),
      getDashboardCategories(),
      getDashboardMonthly(),
      getInsightsPromo(promoDays),
      getDashboardRecent(),
    ]);
    _insightsCache[key] = { overview, wallet, categories, monthly, promo, recent };
    renderInsightsKPIs(overview);
    renderWalletBar(wallet);
    renderWalletTable(wallet);
    renderDonutChart(categories);
    renderBarChart(monthly);
    renderPromoTable(promo, promoDays);
    populateRecent(recent);
  } catch (err) {
    console.error("Insights load error:", err);
  }
}

// ── Command Center KPIs ───────────────────────────────────────────────────────
function renderInsightsKPIs(data) {
  const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };

  set("ins-total-spend", formatCurrency(data.total_spend));
  set("ins-avg-basket",  formatCurrency(data.avg_basket));
  set("ins-retailers",   data.retailer_count);
  set("ins-top-cat",     data.top_category || "—");

  // Visit frequency
  const freqEl = document.getElementById("ins-freq");
  const freqSub = document.getElementById("ins-freq-sub");
  if (freqEl) {
    if (data.freq_per_month != null) {
      freqEl.textContent = data.freq_per_month.toFixed(1);
      if (freqSub) freqSub.textContent = "Visits / month";
    } else {
      freqEl.textContent = data.visit_count;
      if (freqSub) freqSub.textContent = "Total visits";
    }
  }

  // Loyalty sub
  const loyaltySub = document.getElementById("ins-loyalty-sub");
  if (loyaltySub) loyaltySub.textContent = `${data.loyalty_rate}% loyalty rate`;

  // Period-over-period trend
  const trendEl = document.getElementById("ins-change-trend");
  if (trendEl) {
    if (data.change_pct == null) {
      trendEl.innerHTML = "";
    } else {
      const up = data.change_pct >= 0;
      const arrow = up ? "▲" : "▼";
      const cls   = up ? "up" : "down";
      trendEl.innerHTML = `<span class="kpi-trend ${cls}">${arrow} ${Math.abs(data.change_pct)}% vs prior period</span>`;
    }
  }
}

// ── Share of Wallet bar ───────────────────────────────────────────────────────
function renderWalletBar(wallet) {
  const bar    = document.getElementById("wallet-bar");
  const legend = document.getElementById("wallet-bar-legend");
  if (!bar) return;

  if (!wallet || !wallet.length) {
    bar.innerHTML = '<div style="flex:1;background:var(--gray-100);border-radius:6px;"></div>';
    if (legend) legend.innerHTML = "";
    return;
  }

  const top    = wallet.slice(0, 8);
  const others = wallet.slice(8).reduce((s, r) => s + r.share_pct, 0);

  bar.innerHTML = top.map((r, i) =>
    `<div class="wallet-segment" title="${r.vendor} ${r.share_pct}%"
          style="width:${r.share_pct}%;background:${WALLET_COLORS[i % WALLET_COLORS.length]};">
     </div>`
  ).join("") + (others > 0.5
    ? `<div class="wallet-segment" title="Others ${others.toFixed(1)}%"
             style="flex:1;background:var(--gray-200);"></div>` : "");

  if (legend) {
    legend.innerHTML = top.map((r, i) =>
      `<span style="display:inline-flex;align-items:center;gap:4px;">
        <span style="width:10px;height:10px;border-radius:2px;background:${WALLET_COLORS[i % WALLET_COLORS.length]};display:inline-block;"></span>
        ${r.vendor} <strong>${r.share_pct}%</strong>
      </span>`
    ).join("") + (others > 0.5
      ? `<span style="display:inline-flex;align-items:center;gap:4px;">
          <span style="width:10px;height:10px;border-radius:2px;background:var(--gray-200);display:inline-block;"></span>
          Others <strong>${others.toFixed(1)}%</strong>
         </span>` : "");
  }
}

// ── Share of Wallet table ─────────────────────────────────────────────────────
function renderWalletTable(wallet) {
  const tbody = document.getElementById("wallet-tbody");
  if (!tbody) return;

  if (!wallet || !wallet.length) {
    tbody.innerHTML = `<tr><td colspan="8">
      <div class="empty-state"><span style="font-size:28px">🛒</span>
      <p>No retailer data yet — upload invoices to see share of wallet.</p></div>
    </td></tr>`;
    return;
  }

  const tierBadge = (t) => {
    const map = { Major: "tier-major", Challenger: "tier-challenger", Niche: "tier-niche" };
    return `<span class="tier-badge ${map[t] || "tier-niche"}">${t}</span>`;
  };

  const maxShare = wallet[0]?.share_pct || 1;

  tbody.innerHTML = wallet.map((r, i) => `
    <tr>
      <td style="color:var(--gray-400);font-weight:600;">${i + 1}</td>
      <td><strong style="color:var(--navy);">${r.vendor || "—"}</strong></td>
      <td>${tierBadge(r.tier)}</td>
      <td>
        <div class="wallet-share-cell">
          <div class="wallet-share-bar" style="width:${Math.round((r.share_pct / maxShare) * 80)}px;"></div>
          <span style="font-weight:700;color:var(--navy);">${r.share_pct}%</span>
        </div>
      </td>
      <td class="amount-cell">${formatCurrency(r.amount)}</td>
      <td style="color:var(--gray-600);font-weight:600;">${r.visits}</td>
      <td class="amount-cell">${formatCurrency(r.avg_basket)}</td>
      <td style="color:var(--gray-400);">${formatDate(r.last_visit)}</td>
    </tr>`).join("");
}

// ── Promo table ───────────────────────────────────────────────────────────────
function renderPromoTable(promo, days) {
  const tbody = document.getElementById("promo-tbody");
  if (!tbody) return;

  if (!promo || !promo.length) {
    tbody.innerHTML = `<tr><td colspan="6">
      <div class="empty-state"><span style="font-size:28px">📊</span>
      <p>No data for this period yet.</p></div>
    </td></tr>`;
    return;
  }

  // Sort by absolute uplift descending; nulls at bottom
  const sorted = [...promo].sort((a, b) => {
    if (a.uplift_pct == null && b.uplift_pct == null) return 0;
    if (a.uplift_pct == null) return 1;
    if (b.uplift_pct == null) return -1;
    return Math.abs(b.uplift_pct) - Math.abs(a.uplift_pct);
  });

  tbody.innerHTML = sorted.map(r => {
    let upliftHtml;
    if (r.uplift_pct == null) {
      upliftHtml = '<span class="uplift-na">N/A</span>';
    } else {
      const arrow = r.uplift_pct >= 0 ? "▲" : "▼";
      const cls   = r.uplift_pct >= 0 ? "uplift-pos" : "uplift-neg";
      upliftHtml  = `<span class="${cls}">${arrow} ${Math.abs(r.uplift_pct)}%</span>`;
    }

    return `<tr>
      <td><strong style="color:var(--navy);">${r.vendor || "—"}</strong></td>
      <td class="amount-cell">${formatCurrency(r.curr_avg)}</td>
      <td class="amount-cell">${r.prev_avg != null ? formatCurrency(r.prev_avg) : '<span class="uplift-na">N/A</span>'}</td>
      <td>${upliftHtml}</td>
      <td style="color:var(--gray-600);font-weight:600;">${r.curr_visits}</td>
      <td class="amount-cell">${formatCurrency(r.curr_total)}</td>
    </tr>`;
  }).join("");
}

// ── Category donut (reused from original) ────────────────────────────────────
function renderDonutChart(data) {
  const ctx = document.getElementById("donut-chart");
  if (!ctx) return;
  if (donutChart) donutChart.destroy();

  if (!data || !data.length) {
    ctx.closest(".chart-card").querySelector(".chart-wrapper").innerHTML =
      '<div class="empty-state"><span style="font-size:36px">📊</span><p>No data yet</p></div>';
    return;
  }

  donutChart = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: data.map(d => d.category),
      datasets: [{
        data: data.map(d => d.total),
        backgroundColor: CATEGORY_COLORS.slice(0, data.length),
        borderWidth: 2, borderColor: "#fff", hoverOffset: 6,
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false, cutout: "65%",
      plugins: {
        legend: { position: "right", labels: { font: { size: 11 }, padding: 12, usePointStyle: true, pointStyleWidth: 8 } },
        tooltip: { callbacks: { label: c => ` ${formatCurrency(c.parsed)} (${c.label})` } },
      },
    },
  });
}

// ── Monthly bar (reused from original) ───────────────────────────────────────
function renderBarChart(data) {
  const ctx = document.getElementById("bar-chart");
  if (!ctx) return;
  if (barChart) barChart.destroy();

  if (!data || !data.length) {
    ctx.closest(".chart-card").querySelector(".chart-wrapper").innerHTML =
      '<div class="empty-state"><span style="font-size:36px">📈</span><p>No data yet</p></div>';
    return;
  }

  const labels = data.map(d => {
    const [y, m] = (d.month || "").split("-");
    return new Date(+y, +m - 1).toLocaleDateString("en-US", { month: "short", year: "2-digit" });
  });

  barChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [{
        label: "Spending",
        data: data.map(d => d.total),
        backgroundColor: "rgba(201,168,76,0.78)",
        borderColor: "#A07830",
        borderWidth: 1.5, borderRadius: 6, borderSkipped: false,
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false, indexAxis: "y",
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: c => ` ${formatCurrency(c.parsed.x)}` } },
      },
      scales: {
        x: { grid: { color: "#EDECE7" }, ticks: { font: { size: 11 }, callback: v => formatCurrency(v) } },
        y: { grid: { display: false }, ticks: { font: { size: 11 } } },
      },
    },
  });
}

// ── Recent transactions ───────────────────────────────────────────────────────
function populateRecent(data) {
  const tbody = document.getElementById("recent-tbody");
  if (!tbody) return;
  if (!data || !data.length) {
    tbody.innerHTML = `<tr><td colspan="5">
      <div class="empty-state"><span style="font-size:36px">🧾</span>
      <p>No transactions yet — upload your first invoice!</p></div>
    </td></tr>`;
    return;
  }
  tbody.innerHTML = data.map(e => `
    <tr>
      <td>${formatDate(e.expense_date)}</td>
      <td><strong style="color:var(--navy)">${e.vendor_name || "—"}</strong></td>
      <td>${categoryBadge(e.category)}</td>
      <td class="amount-cell">${formatCurrency(e.amount, e.currency)}</td>
      <td style="color:var(--gray-400)">${e.currency || "SAR"}</td>
    </tr>`).join("");
}

// ═════════════════════════════════════════════════════════════════════════════
// SELLER VIEW
// ═════════════════════════════════════════════════════════════════════════════
function renderAgingChart(data) {
  const ctx = document.getElementById("aging-chart");
  if (!ctx) return;
  if (agingChart) agingChart.destroy();

  const map = {};
  (data || []).forEach(d => { map[d.bucket] = d; });
  const amounts = AGING_BUCKETS.map(b => map[b] ? map[b].amount : 0);
  const counts  = AGING_BUCKETS.map(b => map[b] ? map[b].count  : 0);

  if (amounts.every(v => v === 0)) {
    ctx.closest(".chart-card").querySelector(".chart-wrapper").innerHTML =
      '<div class="empty-state"><span style="font-size:36px">📋</span><p>No aging data yet</p></div>';
    return;
  }

  agingChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: AGING_BUCKETS,
      datasets: [{
        label: "Amount",
        data: amounts,
        backgroundColor: AGING_COLORS.map(c => c + "CC"),
        borderColor: AGING_COLORS,
        borderWidth: 1.5,
        borderRadius: 7,
        borderSkipped: false,
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: c => ` ${formatCurrency(c.parsed.y)}`,
            afterLabel: (c) => ` ${counts[c.dataIndex]} invoice${counts[c.dataIndex] !== 1 ? "s" : ""}`,
          },
        },
      },
      scales: {
        x: { grid: { display: false }, ticks: { font: { size: 12, weight: "600" } } },
        y: {
          grid: { color: "#EDECE7" },
          ticks: { font: { size: 11 }, callback: v => formatCurrency(v) },
        },
      },
    },
  });
}

function renderRevenueDonut(customers) {
  const ctx = document.getElementById("revenue-donut");
  if (!ctx) return;
  if (revenueDonut) revenueDonut.destroy();

  if (!customers || !customers.length) {
    ctx.closest(".chart-card").querySelector(".chart-wrapper").innerHTML =
      '<div class="empty-state"><span style="font-size:36px">🤝</span><p>No client data yet</p></div>';
    return;
  }

  const top = customers.slice(0, 8);
  const other = customers.slice(8).reduce((s, c) => s + c.total_invoiced, 0);
  const labels = top.map(c => c.vendor_name || "Unknown");
  const values = top.map(c => c.total_invoiced);
  if (other > 0) { labels.push("Others"); values.push(other); }

  revenueDonut = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels,
      datasets: [{
        data: values,
        backgroundColor: CATEGORY_COLORS.slice(0, labels.length),
        borderWidth: 2, borderColor: "#fff", hoverOffset: 6,
      }],
    },
    options: {
      responsive: true, maintainAspectRatio: false, cutout: "62%",
      plugins: {
        legend: { position: "right", labels: { font: { size: 11 }, padding: 12, usePointStyle: true, pointStyleWidth: 8 } },
        tooltip: { callbacks: { label: c => ` ${formatCurrency(c.parsed)} (${c.label})` } },
      },
    },
  });
}

function populateSellerKPIs(summary, customers) {
  const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  set("s-kpi-revenue",      formatCurrency(summary.total_revenue));
  set("s-kpi-outstanding",  formatCurrency(summary.outstanding_balance));
  set("s-kpi-aov",          formatCurrency(summary.aov));
  set("s-kpi-clients",      customers.length);
}

function populateCustomers(customers) {
  const tbody   = document.getElementById("customers-tbody");
  const countEl = document.getElementById("s-client-count");
  if (countEl) countEl.textContent = `${customers.length} client${customers.length !== 1 ? "s" : ""}`;

  if (!customers || !customers.length) {
    tbody.innerHTML = `<tr><td colspan="6">
      <div class="empty-state"><span style="font-size:36px">🤝</span>
      <p>No customer data yet — upload invoices to see insights.</p></div>
    </td></tr>`;
    return;
  }

  const statusBadge = (s) => {
    const map = { Current: "status-current", Overdue: "status-overdue", Late: "status-late" };
    return `<span class="status-badge ${map[s] || "status-current"}">${s}</span>`;
  };

  tbody.innerHTML = customers.map((c, i) => `
    <tr>
      <td style="color:var(--gray-400); font-weight:600;">${i + 1}</td>
      <td><strong style="color:var(--navy)">${c.vendor_name}</strong></td>
      <td class="amount-cell">${formatCurrency(c.total_invoiced)}</td>
      <td style="color:var(--gray-600); font-weight:600;">${c.invoice_count}</td>
      <td>${statusBadge(c.status)}</td>
      <td style="color:var(--gray-400)">${formatDate(c.last_transaction)}</td>
    </tr>`).join("");
}

async function loadSellerView() {
  if (_cache.seller) {
    populateSellerKPIs(_cache.seller.summary, _cache.seller.customers);
    renderAgingChart(_cache.seller.aging);
    renderRevenueDonut(_cache.seller.customers);
    populateCustomers(_cache.seller.customers);
    return;
  }
  try {
    const [summary, customers, aging] = await Promise.all([
      getSellerSummary(), getSellerCustomers(), getSellerAging(),
    ]);
    _cache.seller = { summary, customers, aging };
    populateSellerKPIs(summary, customers);
    renderAgingChart(aging);
    renderRevenueDonut(customers);
    populateCustomers(customers);
  } catch (err) {
    console.error("Seller view load error:", err);
  }
}

// ═════════════════════════════════════════════════════════════════════════════
// VIEW SWITCHER
// ═════════════════════════════════════════════════════════════════════════════
function switchView(view) {
  const isSeller = view === "seller";

  document.getElementById("view-buyer").style.display  = isSeller ? "none" : "block";
  document.getElementById("view-seller").style.display = isSeller ? "block" : "none";

  document.getElementById("tab-buyer").classList.toggle("active", !isSeller);
  document.getElementById("tab-seller").classList.toggle("active", isSeller);

  const titleEl = document.getElementById("topbar-title");
  if (titleEl) titleEl.textContent = isSeller ? "Seller Insights" : "Dashboard";

  if (isSeller) {
    loadSellerView();
  }
}

// ═════════════════════════════════════════════════════════════════════════════
// INIT
// ═════════════════════════════════════════════════════════════════════════════
async function initDashboard() {
  if (!requireAuth()) return;

  const user     = getCurrentUser();
  const nameEl   = document.getElementById("topbar-username");
  const avatarEl = document.getElementById("user-avatar");
  if (nameEl && user)   nameEl.textContent  = user.full_name || user.username;
  if (avatarEl && user) avatarEl.textContent = (user.full_name || user.username || "U")[0].toUpperCase();

  // Load default buyer / insights view (All Time)
  loadInsightsDashboard(0);
}

document.addEventListener("DOMContentLoaded", initDashboard);
