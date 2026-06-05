const API_BASE = "";

function getToken() {
  return localStorage.getItem("access_token");
}

function setToken(token) {
  localStorage.setItem("access_token", token);
}

function clearAuth() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("user");
}

async function apiCall(method, path, body = null, formData = null) {
  const headers = {};
  const token = getToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const options = { method, headers };

  if (formData) {
    options.body = formData;
    // Don't set Content-Type — browser sets it with boundary for multipart
  } else if (body) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  const response = await fetch(`${API_BASE}${path}`, options);

  if (response.status === 401) {
    clearAuth();
    const onAdminPage = window.location.pathname.startsWith("/admin");
    window.location.href = onAdminPage ? "/admin/login" : "/";
    return;
  }

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const message = data.detail || data.message || `HTTP ${response.status}`;
    throw new Error(typeof message === "string" ? message : JSON.stringify(message));
  }

  return data;
}

// Auth helpers
async function login(username, password) {
  const data = await apiCall("POST", "/api/auth/login", { username, password });
  setToken(data.access_token);
  localStorage.setItem("user", JSON.stringify(data.user));
  return data;
}

async function register(username, email, password, fullName) {
  return apiCall("POST", "/api/auth/register", {
    username,
    email,
    password,
    full_name: fullName || undefined,
  });
}

async function getMe() {
  return apiCall("GET", "/api/auth/me");
}

// Invoice helpers
async function uploadInvoice(file) {
  const fd = new FormData();
  fd.append("file", file);
  return apiCall("POST", "/api/invoices/upload", null, fd);
}

async function getInvoices() {
  return apiCall("GET", "/api/invoices");
}

// Dashboard helpers
async function getDashboardSummary() {
  return apiCall("GET", "/api/dashboard/summary");
}

async function getDashboardCategories() {
  return apiCall("GET", "/api/dashboard/categories");
}

async function getDashboardMonthly() {
  return apiCall("GET", "/api/dashboard/monthly");
}

async function getDashboardRecent() {
  return apiCall("GET", "/api/dashboard/recent");
}

function getCurrentUser() {
  try {
    return JSON.parse(localStorage.getItem("user"));
  } catch {
    return null;
  }
}

function requireAuth() {
  if (!getToken()) {
    window.location.href = "/";
    return false;
  }
  return true;
}

function logout() {
  clearAuth();
  window.location.href = "/";
}

// Seller helpers
async function getSellerSummary()   { return apiCall("GET", "/api/seller/summary"); }
async function getSellerCustomers() { return apiCall("GET", "/api/seller/customers"); }
async function getSellerAging()     { return apiCall("GET", "/api/seller/aging"); }

// Shopper Intelligence helpers
async function getInsightsOverview(days = 0)    { return apiCall("GET", `/api/insights/overview?days=${days}`); }
async function getInsightsWalletShare(days = 0) { return apiCall("GET", `/api/insights/wallet-share?days=${days}`); }
async function getInsightsPromo(days = 30)      { return apiCall("GET", `/api/insights/promo?days=${days}`); }

// Analytics — Retailer & Shopper Measurement module
async function getCategoryDeepdive(category, days = 0) {
  return apiCall("GET", `/api/analytics/category-deepdive?category=${encodeURIComponent(category)}&days=${days}`);
}
async function getRetailerComparison(days = 0) {
  return apiCall("GET", `/api/analytics/retailer-comparison?days=${days}`);
}
async function getBasketComposition(days = 0, retailer = "", category = "") {
  const p = new URLSearchParams({ days, retailer, category });
  return apiCall("GET", `/api/analytics/basket-composition?${p}`);
}
async function getExportSummary(days = 30) {
  return apiCall("GET", `/api/export/summary?days=${days}`);
}

// Admin helpers
async function adminBootstrap() {
  return apiCall("POST", "/api/admin/bootstrap");
}

async function getAdminSummary() {
  return apiCall("GET", "/api/admin/summary");
}

async function getAdminUsers() {
  return apiCall("GET", "/api/admin/users");
}

async function getAdminCategories() {
  return apiCall("GET", "/api/admin/categories");
}

async function getAdminMonthly() {
  return apiCall("GET", "/api/admin/monthly");
}
