/* ============================================================================
   HEI - HORIZONE ENGINEERING INNOVATION
   Shared Configuration & Helper Functions (frontend/config.js)
   ============================================================================
   1. Auto-selects local FastAPI server (127.0.0.1:8000) or live Render URL.
   2. Manages login session, shopping cart (with custom qty), currency (PKR),
      and mobile navigation toggle.
   ============================================================================ */

const LIVE_BACKEND_URL = "https://hei-solar-api.onrender.com";

const API_BASE_URL =
  window.location.hostname === "127.0.0.1" ||
  window.location.hostname === "localhost" ||
  window.location.protocol === "file:"
    ? "http://127.0.0.1:8000"
    : LIVE_BACKEND_URL;

/* -------------------- AUTH SESSION HELPERS -------------------- */
function getAuthToken() {
  return localStorage.getItem("hei_token") || "";
}

function getCurrentUser() {
  try {
    const raw = localStorage.getItem("hei_user");
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function saveAuthSession(token, user) {
  localStorage.setItem("hei_token", token);
  localStorage.setItem("hei_user", JSON.stringify(user));
}

function logoutUser() {
  localStorage.removeItem("hei_token");
  localStorage.removeItem("hei_user");
  window.location.href = "login.html";
}

function authHeaders(extra = {}) {
  const headers = { "Content-Type": "application/json", ...extra };
  const token = getAuthToken();
  if (token) {
    headers["Authorization"] = "Bearer " + token;
  }
  return headers;
}

/* -------------------- SHOPPING CART HELPERS -------------------- */
function getCart() {
  try {
    return JSON.parse(localStorage.getItem("hei_cart") || "[]");
  } catch {
    return [];
  }
}

function saveCart(cart) {
  localStorage.setItem("hei_cart", JSON.stringify(cart));
  updateNavbarState();
}

// Supports adding 1 or multiple units (used on Product Details & Catalog pages)
function addProductToCart(product, qty = 1, silent = false) {
  const addQty = Math.max(1, Number(qty) || 1);
  if (!product || product.stock <= 0) {
    alert("Sorry, this product is currently out of stock.");
    return false;
  }
  const cart = getCart();
  const coverImage =
    (Array.isArray(product.images) && product.images.length ? product.images[0] : product.image_url) || "";
  const existing = cart.find((item) => item.id === product.id);
  if (existing) {
    if (existing.quantity + addQty <= product.stock) {
      existing.quantity += addQty;
    } else {
      alert(`Only ${product.stock} unit(s) available in stock.`);
      return false;
    }
  } else {
    if (addQty > product.stock) {
      alert(`Only ${product.stock} unit(s) available in stock.`);
      return false;
    }
    cart.push({
      id: product.id,
      name: product.name,
      price: Number(product.price),
      image_url: coverImage,
      stock: product.stock,
      quantity: addQty,
    });
  }
  saveCart(cart);
  if (!silent) {
    alert(`Added ${addQty} x "${product.name}" to your cart.`);
  }
  return true;
}

/* -------------------- UI & FORMATTING HELPERS -------------------- */
function formatPKR(amount) {
  const num = Number(amount || 0);
  return "PKR " + num.toLocaleString("en-PK", { maximumFractionDigits: 0 });
}

function escapeHTML(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Toggle mobile hamburger navigation drawer on small screens
function toggleMobileNav() {
  const nav = document.getElementById("main-nav-links");
  if (nav) nav.classList.toggle("open");
}

function updateNavbarState() {
  const cart = getCart();
  const totalQty = cart.reduce((sum, item) => sum + item.quantity, 0);
  const cartBadge = document.getElementById("nav-cart-count");
  if (cartBadge) {
    cartBadge.textContent = totalQty;
  }

  const authSlot = document.getElementById("nav-auth-slot");
  if (!authSlot) return;

  const user = getCurrentUser();
  if (user) {
    const adminBtn =
      user.role === "admin"
        ? `<a href="admin.html" class="nav-pill nav-admin-pill">Admin Panel</a>`
        : "";
    authSlot.innerHTML = `
      ${adminBtn}
      <a href="profile.html" class="nav-profile-link">My Profile (${escapeHTML(user.full_name.split(" ")[0])})</a>
      <button type="button" class="nav-logout-btn" onclick="logoutUser()">Sign Out</button>
    `;
  } else {
    authSlot.innerHTML = `<a href="login.html" class="nav-pill">Sign In</a>`;
  }
}

document.addEventListener("DOMContentLoaded", updateNavbarState);
