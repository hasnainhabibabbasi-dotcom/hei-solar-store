"""
===============================================================================
HEI - HORIZONE ENGINEERING INNOVATION
Python FastAPI Backend Server (backend/main.py)
===============================================================================
Connects the HTML/JS Frontend to Supabase (or Local SQLite fallback).

Modules:
1. Authentication (Customer Signup, Customer & Admin Login)
2. Solar Equipment Catalog (Panels, Inverters, Batteries, Cables + Multi-Image Gallery + Specs + Reviews)
3. Checkout & Orders (Cash on Delivery + Card-Only Online Payments + Profit Calc)
4. Services (HEI Assistant Chatbot + Account-Required Live Chat)
5. Customer Support (Support Queries & Order Tracking)
6. Complete 10-Module Admin Panel APIs:
   Dashboard (Revenue + Net Profit), Users, Products (Purchase/Selling Price +
   Multi-Image Gallery), Categories, Orders, Payments (Card/COD),
   Implementation, Employees, Reviews, Reports (Profit Breakdowns) + Live Chat Inbox
===============================================================================
"""

import base64
import hashlib
import hmac
import json
import os
import re
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import bcrypt
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from database import db

# =============================================================================
# 1. CONFIGURATION, SECURITY & TOKEN HELPERS
# =============================================================================
JWT_SECRET = os.getenv("JWT_SECRET", "hei-horizone-engineering-innovation-secret-key-2026")
TOKEN_EXPIRY_SECONDS = 7 * 24 * 60 * 60  # 7 days
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", "*").strip()
ALLOWED_ORIGINS = [o.strip() for o in ALLOWED_ORIGINS_RAW.split(",") if o.strip()] or ["*"]

# In-memory brute-force rate limiter for authentication routes (15 attempts / 5 min per IP)
AUTH_RATE_WINDOW_SEC = 300
AUTH_MAX_ATTEMPTS = 15
_auth_attempts: Dict[str, List[float]] = defaultdict(list)


def check_auth_rate_limit(client_ip: str) -> None:
    """Prevent brute-force password guessing attacks per client IP."""
    now = time.time()
    recent = [ts for ts in _auth_attempts[client_ip] if now - ts < AUTH_RATE_WINDOW_SEC]
    _auth_attempts[client_ip] = recent
    if len(recent) >= AUTH_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=429,
            detail="Too many authentication attempts. Please wait a few minutes and try again.",
        )
    _auth_attempts[client_ip].append(now)


def validate_password_strength(password: str) -> None:
    """Enforce basic strong password rule: at least 6 characters with letters and digits."""
    if len(password) < 6 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise HTTPException(
            status_code=400,
            detail="Password must be at least 6 characters and include both letters and numbers.",
        )


def create_token(user_id: int, role: str, full_name: str, email: str) -> str:
    payload = {
        "uid": user_id,
        "role": role,
        "name": full_name,
        "email": email,
        "exp": int(time.time()) + TOKEN_EXPIRY_SECONDS,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8")
    signature = hmac.new(JWT_SECRET.encode("utf-8"), encoded.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def verify_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        encoded, signature = token.split(".", 1)
        expected_sig = hmac.new(JWT_SECRET.encode("utf-8"), encoded.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected_sig):
            return None
        payload = json.loads(base64.urlsafe_b64decode(encoded.encode("utf-8")).decode("utf-8"))
        if payload.get("exp", 0) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def sanitize_user(user: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in user.items() if k != "password_hash"}


def sanitize_public_product(prod: Dict[str, Any]) -> Dict[str, Any]:
    """Hide internal cost price (purchase_price) from public customer endpoints."""
    return {k: v for k, v in prod.items() if k != "purchase_price"}


def get_optional_user(authorization: Optional[str] = Header(default=None)) -> Optional[Dict[str, Any]]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    payload = verify_token(token)
    if not payload:
        return None
    user = db.select_one("users", {"id": payload["uid"]})
    if not user or user.get("is_active") is False:
        return None
    return sanitize_user(user)


def require_user(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    user = get_optional_user(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="Please login first to access this feature.")
    return user


def require_admin(user: Dict[str, Any] = Depends(require_user)) -> Dict[str, Any]:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


# =============================================================================
# 2. FASTAPI APP SETUP
# =============================================================================
@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        db.seed_defaults()
    except Exception as exc:
        print(f"[HEI Startup Warning] Could not seed defaults: {exc}")
    yield


app = FastAPI(
    title="HEI - Horizone Engineering Innovation API",
    description="Solar Panels, Inverters, Batteries, Cables, Installation Services & Admin Profit Tracking API",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Attach standard HTTP security headers to every API and page response."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


# =============================================================================
# 3. PYDANTIC REQUEST SCHEMAS
# =============================================================================
class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2)
    email: str = Field(..., min_length=5)
    phone: str = ""
    address: str = ""
    password: str = Field(..., min_length=6)


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2)
    phone: str = ""
    address: str = ""


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)


class CategoryPayload(BaseModel):
    name: str = Field(..., min_length=2)
    description: str = ""


class ProductPayload(BaseModel):
    category_id: Optional[int] = None
    name: str = Field(..., min_length=2)
    description: str = ""
    specifications: str = ""
    solar_type: str = "general"  # general | ongrid | hybrid | offgrid
    purchase_price: float = Field(default=0.0, ge=0)  # Cost price (Admin only)
    price: float = Field(..., ge=0)  # Selling price
    stock: int = Field(default=0, ge=0)
    image_url: str = ""
    images: List[str] = Field(default_factory=list)


class CartItemInput(BaseModel):
    product_id: int
    quantity: int = Field(..., ge=1)


class OrderCreateRequest(BaseModel):
    customer_name: str = Field(..., min_length=2)
    customer_phone: str = Field(..., min_length=7)
    customer_email: str = ""
    shipping_address: str = Field(..., min_length=5)
    payment_method: str = Field(..., pattern="^(COD|ONLINE)$")
    payment_provider: str = "Cash on Delivery"  # Cash on Delivery | Debit / Credit Card
    card_last4: str = ""
    card_holder: str = ""
    transaction_ref: str = ""
    items: List[CartItemInput]


class OrderStatusUpdate(BaseModel):
    order_status: str


class PaymentUpdate(BaseModel):
    payment_status: str
    transaction_ref: Optional[str] = None


class EmployeePayload(BaseModel):
    name: str = Field(..., min_length=2)
    cnic: str = Field(..., min_length=5)
    designation: str = Field(..., min_length=2)
    phone_no: str = Field(..., min_length=7)


class ImplementationPayload(BaseModel):
    order_id: Optional[int] = None
    customer_name: str = Field(..., min_length=2)
    customer_phone: str = Field(..., min_length=7)
    site_address: str = Field(..., min_length=4)
    system_type: str = "Hybrid"
    system_capacity: str = ""
    assigned_employee_id: Optional[int] = None
    status: str = "Scheduled"
    scheduled_date: Optional[str] = None
    notes: str = ""


class ReviewCreateRequest(BaseModel):
    product_id: Optional[int] = None
    customer_name: str = Field(..., min_length=2)
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(..., min_length=2)


class ReviewApprovalUpdate(BaseModel):
    is_approved: bool


class ChatbotRequest(BaseModel):
    message: str = Field(..., min_length=1)


class ChatMessageRequest(BaseModel):
    message: str = Field(..., min_length=1)


class SupportTicketRequest(BaseModel):
    customer_name: str = Field(..., min_length=2)
    customer_email: str = ""
    customer_phone: str = Field(..., min_length=7)
    subject: str = Field(..., min_length=2)
    message: str = Field(..., min_length=3)


class SupportStatusUpdate(BaseModel):
    status: str


class UserRoleUpdate(BaseModel):
    role: Optional[str] = None
    is_active: Optional[bool] = None


# =============================================================================
# HELPER: CALCULATE ORDER COST & NET PROFIT ACCURATELY
# =============================================================================
def compute_order_financials(
    orders: List[Dict[str, Any]],
    all_items: List[Dict[str, Any]],
    products_by_id: Dict[int, Dict[str, Any]],
) -> None:
    """Attach accurate total_cost and net_profit to each order object in-place."""
    items_by_order: Dict[int, List[Dict[str, Any]]] = {}
    for item in all_items:
        items_by_order.setdefault(item["order_id"], []).append(item)

    for order in orders:
        o_items = items_by_order.get(order["id"], [])
        revenue = float(order.get("total_amount", 0))
        stored_cost = float(order.get("total_cost", 0) or 0)

        if stored_cost > 0 or not o_items:
            cost = stored_cost
        else:
            # Fallback calculation for older orders before total_cost was saved
            cost = 0.0
            for item in o_items:
                unit_cost = float(item.get("unit_purchase_price", 0) or 0)
                if unit_cost == 0 and item.get("product_id") in products_by_id:
                    unit_cost = float(products_by_id[item["product_id"]].get("purchase_price", 0) or 0)
                cost += unit_cost * int(item["quantity"])

        order["total_cost"] = round(cost, 2)
        order["net_profit"] = round(revenue - cost, 2)


# =============================================================================
# 4. HEALTH CHECK
# =============================================================================
@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "company": "HEI - HORIZONE ENGINEERING INNOVATION",
        "database_mode": db.mode,
    }


# =============================================================================
# 5. AUTHENTICATION & CUSTOMER PROFILE ROUTES
# =============================================================================
@app.post("/api/auth/register")
def register_customer(body: RegisterRequest, request: Request):
    client_ip = request.client.host if request.client else "unknown"
    check_auth_rate_limit(client_ip)
    validate_password_strength(body.password)

    email = body.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if db.select_one("users", {"email": email}):
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    pw_hash = bcrypt.hashpw(body.password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    new_user = db.insert(
        "users",
        {
            "full_name": body.full_name.strip(),
            "email": email,
            "phone": body.phone.strip(),
            "address": body.address.strip(),
            "password_hash": pw_hash,
            "role": "customer",
            "is_active": True,
        },
    )
    token = create_token(new_user["id"], new_user["role"], new_user["full_name"], new_user["email"])
    return {"message": "Account created successfully!", "token": token, "user": sanitize_user(new_user)}


@app.post("/api/auth/login")
def login(body: LoginRequest, request: Request):
    client_ip = request.client.host if request.client else "unknown"
    check_auth_rate_limit(client_ip)

    email = body.email.strip().lower()
    user = db.select_one("users", {"email": email})
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    if user.get("is_active") is False:
        raise HTTPException(status_code=403, detail="This account has been blocked by the administrator.")

    stored_hash = user.get("password_hash", "")
    if not bcrypt.checkpw(body.password.encode("utf-8"), stored_hash.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_token(user["id"], user["role"], user["full_name"], user["email"])
    return {"message": "Login successful!", "token": token, "user": sanitize_user(user)}


@app.get("/api/auth/me")
def get_me(user: Dict[str, Any] = Depends(require_user)):
    return {"user": user}


@app.put("/api/auth/profile")
def update_my_profile(body: ProfileUpdateRequest, user: Dict[str, Any] = Depends(require_user)):
    """Allow authenticated customers (or admins) to update their own profile info."""
    updated = db.update(
        "users",
        user["id"],
        {
            "full_name": body.full_name.strip(),
            "phone": body.phone.strip(),
            "address": body.address.strip(),
        },
    )
    if not updated:
        raise HTTPException(status_code=404, detail="User not found.")
    token = create_token(updated["id"], updated["role"], updated["full_name"], updated["email"])
    return {"message": "Profile updated successfully!", "token": token, "user": sanitize_user(updated)}


@app.put("/api/auth/change-password")
def change_my_password(body: ChangePasswordRequest, user: Dict[str, Any] = Depends(require_user)):
    """Verify current password and securely save new bcrypt-hashed password."""
    full_user = db.select_one("users", {"id": user["id"]})
    if not full_user:
        raise HTTPException(status_code=404, detail="User not found.")
    if not bcrypt.checkpw(body.current_password.encode("utf-8"), full_user["password_hash"].encode("utf-8")):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    validate_password_strength(body.new_password)

    new_hash = bcrypt.hashpw(body.new_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    db.update("users", user["id"], {"password_hash": new_hash})
    return {"message": "Password changed successfully!"}


# =============================================================================
# 6. PUBLIC STOREFRONT ROUTES (Categories, Products, Product Details, Reviews)
# =============================================================================
@app.get("/api/categories")
def list_categories():
    return db.select("categories", order_by="id", desc=False)


@app.get("/api/products")
def list_products(
    category_id: Optional[int] = Query(default=None),
    solar_type: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
):
    """Return public product catalog (cost/purchase_price is never exposed to shoppers)."""
    products = db.select("products", order_by="id", desc=True)
    categories = {c["id"]: c["name"] for c in db.select("categories")}
    reviews = db.select("reviews", filters={"is_approved": True})

    ratings_map: Dict[int, List[int]] = {}
    for rev in reviews:
        pid = rev.get("product_id")
        if pid is not None:
            ratings_map.setdefault(pid, []).append(rev["rating"])

    result = []
    search_lower = search.strip().lower() if search else ""
    for prod in products:
        if category_id is not None and prod.get("category_id") != category_id:
            continue
        if solar_type and solar_type != "all" and prod.get("solar_type") != solar_type:
            continue
        if search_lower:
            haystack = (
                f"{prod.get('name', '')} {prod.get('description', '')} "
                f"{prod.get('specifications', '')} {categories.get(prod.get('category_id'), '')}"
            ).lower()
            if search_lower not in haystack:
                continue

        public_prod = sanitize_public_product(prod)
        prod_ratings = ratings_map.get(prod["id"], [])
        public_prod["category_name"] = categories.get(prod.get("category_id"), "General")
        public_prod["review_count"] = len(prod_ratings)
        public_prod["avg_rating"] = round(sum(prod_ratings) / len(prod_ratings), 1) if prod_ratings else 0.0
        result.append(public_prod)

    return result


@app.post("/api/orders/{order_id}/cancel")
def cancel_my_order(order_id: int, user: Dict[str, Any] = Depends(require_user)):
    """Allow a customer to cancel their own Pending order and restore product stock."""
    order = db.select_one("orders", {"id": order_id})
    if not order or order.get("user_id") != user["id"]:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order["order_status"] not in ("Pending", "Confirmed"):
        raise HTTPException(
            status_code=400,
            detail="Only Pending or Confirmed orders can be cancelled.",
        )

    db.update("orders", order_id, {"order_status": "Cancelled"})
    items = db.select("order_items", filters={"order_id": order_id})
    for item in items:
        if item.get("product_id"):
            prod = db.select_one("products", {"id": item["product_id"]})
            if prod:
                db.update("products", prod["id"], {"stock": int(prod["stock"]) + int(item["quantity"])})
    return {"message": f"Order #{order_id} has been cancelled."}


@app.get("/api/products/{product_id}")
def get_product_detail(product_id: int):
    """Return full details for the dedicated Product Details page (gallery, specs, reviews, related)."""
    prod = db.select_one("products", {"id": product_id})
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")

    categories = {c["id"]: c["name"] for c in db.select("categories")}
    public_prod = sanitize_public_product(prod)
    public_prod["category_name"] = categories.get(prod.get("category_id"), "General")

    reviews = db.select("reviews", filters={"product_id": product_id, "is_approved": True}, order_by="id", desc=True)
    public_prod["reviews"] = reviews
    public_prod["review_count"] = len(reviews)
    public_prod["avg_rating"] = round(sum(r["rating"] for r in reviews) / len(reviews), 1) if reviews else 0.0

    # Include up to 4 related products from the same category
    related = []
    if prod.get("category_id"):
        same_cat = db.select("products", filters={"category_id": prod["category_id"]}, order_by="id", desc=True)
        for rp in same_cat:
            if rp["id"] != product_id:
                clean_rp = sanitize_public_product(rp)
                clean_rp["category_name"] = public_prod["category_name"]
                related.append(clean_rp)
            if len(related) >= 4:
                break
    public_prod["related_products"] = related
    return public_prod


@app.get("/api/reviews")
def list_public_reviews(product_id: Optional[int] = Query(default=None)):
    filters: Dict[str, Any] = {"is_approved": True}
    if product_id is not None:
        filters["product_id"] = product_id
    reviews = db.select("reviews", filters=filters, order_by="id", desc=True)
    products = {p["id"]: p["name"] for p in db.select("products")}
    for rev in reviews:
        rev["product_name"] = products.get(rev.get("product_id"), "HEI Store & Services")
    return reviews


@app.post("/api/reviews")
def create_review(body: ReviewCreateRequest, user: Optional[Dict[str, Any]] = Depends(get_optional_user)):
    review = db.insert(
        "reviews",
        {
            "product_id": body.product_id,
            "user_id": user["id"] if user else None,
            "customer_name": body.customer_name.strip(),
            "rating": body.rating,
            "comment": body.comment.strip(),
            "is_approved": True,
        },
    )
    return {"message": "Thank you! Your review has been posted.", "review": review}


# =============================================================================
# 7. CHECKOUT FLOW: CASH ON DELIVERY OR CARD-ONLY ONLINE PAYMENT + PROFIT CALC
# =============================================================================
@app.post("/api/orders")
def place_order(body: OrderCreateRequest, user: Optional[Dict[str, Any]] = Depends(get_optional_user)):
    """
    Checkout endpoint:
    - Accepts Cash on Delivery (COD) OR Debit/Credit Card online payment ONLY.
      (Local wallets EasyPaisa & JazzCash are not accepted.)
    - Calculates Selling Revenue, Purchase Cost, and Net Profit per order.
    - Deducts stock and saves Order, Order Items, and Payment records.
    """
    if not body.items:
        raise HTTPException(status_code=400, detail="Your cart is empty.")

    # Enforce Card-Only rule for Online Payments (reject local wallets)
    is_online = body.payment_method == "ONLINE"
    if is_online:
        provider_check = (body.payment_provider or "").strip().lower()
        if "jazzcash" in provider_check or "easypaisa" in provider_check:
            raise HTTPException(
                status_code=400,
                detail="Only Debit / Credit Card payments are supported for online checkout.",
            )

    validated_items = []
    total_amount = 0.0
    total_cost = 0.0

    for item in body.items:
        prod = db.select_one("products", {"id": item.product_id})
        if not prod:
            raise HTTPException(status_code=404, detail=f"Product ID {item.product_id} not found.")
        if prod["stock"] < item.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Not enough stock for '{prod['name']}'. Available: {prod['stock']}",
            )
        sell_price = float(prod["price"])
        cost_price = float(prod.get("purchase_price", 0) or 0)
        total_amount += sell_price * item.quantity
        total_cost += cost_price * item.quantity
        validated_items.append((prod, item.quantity, sell_price, cost_price))

    net_profit = round(total_amount - total_cost, 2)

    order = db.insert(
        "orders",
        {
            "user_id": user["id"] if user else None,
            "customer_name": body.customer_name.strip(),
            "customer_phone": body.customer_phone.strip(),
            "customer_email": body.customer_email.strip() or (user["email"] if user else ""),
            "shipping_address": body.shipping_address.strip(),
            "total_amount": round(total_amount, 2),
            "total_cost": round(total_cost, 2),
            "net_profit": net_profit,
            "payment_method": body.payment_method,
            "order_status": "Pending",
        },
    )

    created_items = []
    for prod, qty, sell_price, cost_price in validated_items:
        oi = db.insert(
            "order_items",
            {
                "order_id": order["id"],
                "product_id": prod["id"],
                "product_name": prod["name"],
                "quantity": qty,
                "unit_price": sell_price,
                "unit_purchase_price": cost_price,
            },
        )
        created_items.append(oi)
        db.update("products", prod["id"], {"stock": max(0, int(prod["stock"]) - qty)})

    # Build masked card reference (never store raw card numbers)
    last4 = re.sub(r"\D", "", body.card_last4 or "")[-4:]
    tx_ref = body.transaction_ref.strip()
    if is_online and not tx_ref:
        suffix = f"-{last4}" if last4 else f"-{int(time.time()) % 10000}"
        tx_ref = f"CARD-{order['id']}{suffix}"

    payment = db.insert(
        "payments",
        {
            "order_id": order["id"],
            "payment_method": body.payment_method,
            "provider": "Debit / Credit Card" if is_online else "Cash on Delivery",
            "transaction_ref": tx_ref if is_online else f"COD-{order['id']}",
            "amount": round(total_amount, 2),
            "payment_status": "Paid" if is_online else "Pending",
            "paid_at": datetime.now(timezone.utc).isoformat() if is_online else None,
        },
    )

    # Return clean customer-facing order summary (without exposing internal cost/profit)
    public_order = {k: v for k, v in order.items() if k not in ("total_cost", "net_profit")}
    return {
        "message": "Order placed successfully!",
        "order": public_order,
        "items": [{k: v for k, v in i.items() if k != "unit_purchase_price"} for i in created_items],
        "payment": payment,
    }


@app.get("/api/my-orders")
def get_my_orders(user: Dict[str, Any] = Depends(require_user)):
    orders = db.select("orders", filters={"user_id": user["id"]}, order_by="id", desc=True)
    all_items = db.select("order_items")
    all_payments = db.select("payments")
    all_impls = db.select("implementations")

    items_by_order: Dict[int, List[Dict[str, Any]]] = {}
    for item in all_items:
        clean_item = {k: v for k, v in item.items() if k != "unit_purchase_price"}
        items_by_order.setdefault(item["order_id"], []).append(clean_item)

    payment_by_order = {p["order_id"]: p for p in all_payments}
    impl_by_order = {im["order_id"]: im for im in all_impls if im.get("order_id")}

    result = []
    for o in orders:
        clean_o = {k: v for k, v in o.items() if k not in ("total_cost", "net_profit")}
        clean_o["items"] = items_by_order.get(o["id"], [])
        clean_o["payment"] = payment_by_order.get(o["id"])
        clean_o["implementation"] = impl_by_order.get(o["id"])
        result.append(clean_o)
    return result


@app.post("/api/orders/{order_id}/cancel")
def cancel_my_order(order_id: int, user: Dict[str, Any] = Depends(require_user)):
    """Allow a customer to cancel their own Pending order and restore product stock."""
    order = db.select_one("orders", {"id": order_id})
    if not order or order.get("user_id") != user["id"]:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order["order_status"] not in ("Pending", "Confirmed"):
        raise HTTPException(
            status_code=400,
            detail="Only Pending or Confirmed orders can be cancelled.",
        )

    db.update("orders", order_id, {"order_status": "Cancelled"})
    items = db.select("order_items", filters={"order_id": order_id})
    for item in items:
        if item.get("product_id"):
            prod = db.select_one("products", {"id": item["product_id"]})
            if prod:
                db.update("products", prod["id"], {"stock": int(prod["stock"]) + int(item["quantity"])})
    return {"message": f"Order #{order_id} has been cancelled."}


# =============================================================================
# 8. SERVICES: HEI ASSISTANT CHATBOT (Public) & LIVE CHAT (Account Required)
# =============================================================================
@app.post("/api/chatbot")
def solar_chatbot(body: ChatbotRequest):
    """Public HEI Assistant for Solar Installations, Panels, Inverters, Batteries & Cables."""
    msg = body.message.strip().lower()

    if any(w in msg for w in ("compare", "difference", "types", "guide")) or (
        ("ongrid" in msg or "on-grid" in msg) and "hybrid" in msg
    ):
        return {
            "reply": (
                "HEI Solar Systems Quick Comparison:\n\n"
                "1) ON-GRID: No battery required, works with utility grid (WAPDA) and Net Metering -> Lowest Cost (most economical option).\n"
                "2) HYBRID: Includes battery storage for backup during power outages while working with the grid -> Medium Cost (best for load shedding).\n"
                "3) OFF-GRID: Dedicated battery bank required, completely independent of the utility grid, no Net Metering -> Higher Cost (best for remote areas).\n\n"
                "Share your budget or backup requirements, or ask about our solar panels, inverters, batteries, and cables!"
            ),
            "suggested_system": "Comparison",
        }

    if any(w in msg for w in ("ongrid", "on-grid", "on grid", "less cost", "low cost", "low budget", "cheap", "no battery", "without battery", "net metering")):
        return {
            "reply": (
                "Recommendation: ON-GRID SOLAR SYSTEM\n\n"
                "• Battery: No battery required.\n"
                "• Cost: Lowest Cost (most budget-friendly option).\n"
                "• Grid & Net Metering: Connects directly to the utility grid (WAPDA) with Net Metering support.\n"
                "• Best For: Homes and businesses in stable grid areas looking to reduce monthly electricity bills."
            ),
            "suggested_system": "On-Grid",
        }

    if any(w in msg for w in ("hybrid", "backup", "load shedding", "loadshedding", "outage", "mid cost", "medium")):
        return {
            "reply": (
                "Recommendation: HYBRID SOLAR SYSTEM\n\n"
                "• Battery: Includes battery storage to keep your home or office powered during load shedding.\n"
                "• Cost: Medium Cost (balanced investment).\n"
                "• Grid & Backup: Seamlessly combines solar generation, utility grid (WAPDA), and battery backup.\n"
                "• Best For: Homes and offices wanting both lower electricity bills and reliable backup power."
            ),
            "suggested_system": "Hybrid",
        }

    if any(w in msg for w in ("offgrid", "off-grid", "off grid", "no wapda", "without grid", "without utility", "remote", "village", "farm", "expensive")):
        return {
            "reply": (
                "Recommendation: OFF-GRID SOLAR SYSTEM\n\n"
                "• Battery: Dedicated battery bank is required for day and night power.\n"
                "• Grid & Net Metering: Works independently without utility grid (WAPDA) access; Net Metering is not supported.\n"
                "• Cost: Higher Cost (due to the full-capacity battery bank).\n"
                "• Best For: Remote sites, farmhouses, and areas without utility grid electricity."
            ),
            "suggested_system": "Off-Grid",
        }

    if any(w in msg for w in ("product", "catalog", "panel", "plate", "battery", "batteries", "cable", "wire", "copper", "inverter", "price", "rate", "cost", "accessor")):
        products = db.select("products")
        if products:
            sample = "\n".join([f"• {p['name']} — PKR {int(p['price']):,}" for p in products[:6]])
            return {
                "reply": (
                    f"Here are some solar products currently available at HEI Store:\n{sample}\n\n"
                    "Explore all Solar Panels, Inverters, Batteries & Solar Cables on our Products page!"
                ),
                "suggested_system": None,
            }
        return {
            "reply": (
                "HEI Store specializes exclusively in Solar Energy Equipment & Installations:\n"
                "• Solar Panels (Mono PERC & N-Type)\n"
                "• Solar Inverters (On-Grid, Hybrid & Off-Grid)\n"
                "• Solar Batteries (Tubular & Lithium LiFePO4)\n"
                "• Pure Copper DC/AC Solar Cables, Breakers & Mounting Accessories\n\n"
                "Browse the Products page to view photos, technical specifications, and prices!"
            ),
            "suggested_system": None,
        }

    if any(w in msg for w in ("contact", "phone", "number", "office", "address", "location", "install", "service", "survey")):
        return {
            "reply": (
                "HEI - HORIZONE ENGINEERING INNOVATION Contact & Offices:\n\n"
                "• Live Chat: Sign in on this page to message our solar engineering team directly\n"
                "• Email: horizonengineeringinovation@gmail.com\n"
                "• Head Office: Midway Centerum, 1st Floor, Office M-20, Murree Road, Rawalpindi\n"
                "• Site Office: Main Samli Dam Road, Bhara Kahu, Islamabad"
            ),
            "suggested_system": None,
        }

    if any(w in msg for w in ("return", "warranty", "refund", "policy", "payment", "cod", "card", "debit", "credit")):
        return {
            "reply": (
                "Payments & Return Policy:\n\n"
                "• Accepted Payments: Cash on Delivery (COD) and Debit / Credit Card online payments.\n"
                "• Returns: Eligible damaged or incorrect solar items can be returned or replaced within 7 days in original packaging.\n"
                "• See our Customer Support page for complete warranty and return terms."
            ),
            "suggested_system": None,
        }

    if re.search(r"\b(hello|hi|hey|greetings)\b", msg):
        return {
            "reply": (
                "Hello! Welcome to HEI (Horizone Engineering Innovation).\n\n"
                "Feel free to ask any question about our Solar Installations (On-Grid, Hybrid, Off-Grid), Solar Panels, Inverters, Batteries, or Solar Cables!"
            ),
            "suggested_system": None,
        }

    return {
        "reply": (
            "Thank you for reaching out! For solar pricing, equipment stock, or installation estimates:\n\n"
            "• Ask about 'On-Grid', 'Hybrid', 'Off-Grid', 'Inverters', 'Batteries', 'Cables', or 'Payment'\n"
            "• Sign in on the right to start a Live Chat directly with our solar engineers\n"
            "• Or email us at horizonengineeringinovation@gmail.com"
        ),
        "suggested_system": None,
    }


@app.get("/api/live-chat")
def get_customer_live_chat(user: Dict[str, Any] = Depends(require_user)):
    return db.select("chat_messages", filters={"user_id": user["id"]}, order_by="id", desc=False)


@app.post("/api/live-chat")
def send_customer_live_chat(body: ChatMessageRequest, user: Dict[str, Any] = Depends(require_user)):
    msg = db.insert(
        "chat_messages",
        {
            "user_id": user["id"],
            "sender_role": "customer",
            "sender_name": user["full_name"],
            "message": body.message.strip(),
        },
    )
    return {"message": "Sent", "chat": msg}


# =============================================================================
# 9. CUSTOMER SUPPORT ROUTE
# =============================================================================
@app.post("/api/support")
def submit_support_ticket(body: SupportTicketRequest, user: Optional[Dict[str, Any]] = Depends(get_optional_user)):
    ticket = db.insert(
        "support_tickets",
        {
            "user_id": user["id"] if user else None,
            "customer_name": body.customer_name.strip(),
            "customer_email": body.customer_email.strip(),
            "customer_phone": body.customer_phone.strip(),
            "subject": body.subject.strip(),
            "message": body.message.strip(),
            "status": "Open",
        },
    )
    return {"message": "Thank you! Your message has been received by the HEI Support Team.", "ticket": ticket}


# =============================================================================
# 10. ADMIN PANEL ROUTES (All 10 Modules + Profit Analytics + Live Chat Inbox)
# =============================================================================

# --- (i) ADMIN DASHBOARD (Includes Total Revenue, Total Cost, Net Profit & Margin) ---
@app.get("/api/admin/dashboard")
def admin_dashboard(_admin: Dict[str, Any] = Depends(require_admin)):
    users = db.select("users")
    products = db.select("products")
    categories = db.select("categories")
    orders = db.select("orders", order_by="id", desc=True)
    all_items = db.select("order_items")
    payments = db.select("payments")
    implementations = db.select("implementations")
    employees = db.select("employees")
    reviews = db.select("reviews")
    tickets = db.select("support_tickets")
    chats = db.select("chat_messages")

    products_by_id = {p["id"]: p for p in products}
    compute_order_financials(orders, all_items, products_by_id)

    valid_orders = [o for o in orders if o["order_status"] != "Cancelled"]
    total_revenue = sum(float(o["total_amount"]) for o in valid_orders)
    total_cost = sum(float(o["total_cost"]) for o in valid_orders)
    net_profit = total_revenue - total_cost
    profit_margin_pct = round((net_profit / total_revenue) * 100, 1) if total_revenue > 0 else 0.0

    paid_revenue = sum(float(p["amount"]) for p in payments if p["payment_status"] == "Paid")
    pending_orders = sum(1 for o in orders if o["order_status"] == "Pending")
    active_impls = sum(1 for im in implementations if im["status"] in ("Scheduled", "In Progress"))
    open_tickets = sum(1 for t in tickets if t["status"] == "Open")
    unique_chat_users = len({c["user_id"] for c in chats})

    return {
        "database_mode": db.mode,
        "stats": {
            "total_users": len(users),
            "total_products": len(products),
            "total_categories": len(categories),
            "total_orders": len(orders),
            "pending_orders": pending_orders,
            "total_revenue": round(total_revenue, 2),
            "total_cost": round(total_cost, 2),
            "net_profit": round(net_profit, 2),
            "profit_margin_pct": profit_margin_pct,
            "paid_revenue": round(paid_revenue, 2),
            "total_employees": len(employees),
            "active_implementations": active_impls,
            "total_reviews": len(reviews),
            "open_tickets": open_tickets,
            "chat_conversations": unique_chat_users,
        },
        "recent_orders": orders[:6],
    }


# --- (ii) ADMIN USERS ---
@app.get("/api/admin/users")
def admin_list_users(_admin: Dict[str, Any] = Depends(require_admin)):
    return [sanitize_user(u) for u in db.select("users", order_by="id", desc=True)]


@app.put("/api/admin/users/{user_id}")
def admin_update_user_role(user_id: int, body: UserRoleUpdate, admin: Dict[str, Any] = Depends(require_admin)):
    updates: Dict[str, Any] = {}
    if body.role is not None:
        if body.role not in ("customer", "admin"):
            raise HTTPException(status_code=400, detail="Role must be 'customer' or 'admin'.")
        if user_id == admin["id"] and body.role != "admin":
            raise HTTPException(status_code=400, detail="You cannot remove your own admin role.")
        updates["role"] = body.role
    if body.is_active is not None:
        if user_id == admin["id"] and body.is_active is False:
            raise HTTPException(status_code=400, detail="You cannot block your own logged-in admin account.")
        updates["is_active"] = body.is_active
    if not updates:
        raise HTTPException(status_code=400, detail="No valid fields provided to update.")
    updated = db.update("users", user_id, updates)
    if not updated:
        raise HTTPException(status_code=404, detail="User not found.")
    return sanitize_user(updated)


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(user_id: int, admin: Dict[str, Any] = Depends(require_admin)):
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own logged-in admin account.")
    db.delete("users", user_id)
    return {"message": "User deleted."}


# --- (iii) ADMIN PRODUCTS (With Purchase Price, Selling Price & Multi-Image Gallery) ---
def _prepare_product_data(body: ProductPayload) -> Dict[str, Any]:
    if body.solar_type not in ("general", "ongrid", "hybrid", "offgrid"):
        raise HTTPException(status_code=400, detail="Invalid system type.")
    clean_imgs = [u.strip() for u in (body.images or []) if isinstance(u, str) and u.strip()]
    cover = body.image_url.strip()
    if cover and cover not in clean_imgs:
        clean_imgs.insert(0, cover)
    final_cover = clean_imgs[0] if clean_imgs else ""

    return {
        "category_id": body.category_id,
        "name": body.name.strip(),
        "description": body.description.strip(),
        "specifications": body.specifications.strip(),
        "solar_type": body.solar_type,
        "purchase_price": round(float(body.purchase_price), 2),
        "price": round(float(body.price), 2),
        "stock": int(body.stock),
        "image_url": final_cover,
        "images": clean_imgs,
    }


@app.get("/api/admin/products")
def admin_list_products(_admin: Dict[str, Any] = Depends(require_admin)):
    """Return full product catalog INCLUDING purchase_price and unit profit for Admin Panel."""
    products = db.select("products", order_by="id", desc=True)
    categories = {c["id"]: c["name"] for c in db.select("categories")}
    for p in products:
        sell = float(p.get("price", 0))
        cost = float(p.get("purchase_price", 0) or 0)
        profit = round(sell - cost, 2)
        p["category_name"] = categories.get(p.get("category_id"), "Uncategorized")
        p["unit_profit"] = profit
        p["margin_pct"] = round((profit / sell) * 100, 1) if sell > 0 else 0.0
    return products


@app.post("/api/admin/products")
def admin_create_product(body: ProductPayload, _admin: Dict[str, Any] = Depends(require_admin)):
    created = db.insert("products", _prepare_product_data(body))
    return {"message": "Product added successfully!", "product": created}


@app.put("/api/admin/products/{product_id}")
def admin_update_product(product_id: int, body: ProductPayload, _admin: Dict[str, Any] = Depends(require_admin)):
    updated = db.update("products", product_id, _prepare_product_data(body))
    if not updated:
        raise HTTPException(status_code=404, detail="Product not found.")
    return {"message": "Product updated successfully!", "product": updated}


@app.delete("/api/admin/products/{product_id}")
def admin_delete_product(product_id: int, _admin: Dict[str, Any] = Depends(require_admin)):
    db.delete("products", product_id)
    return {"message": "Product deleted."}


# --- (iv) ADMIN PRODUCT CATEGORIES ---
@app.post("/api/admin/categories")
def admin_create_category(body: CategoryPayload, _admin: Dict[str, Any] = Depends(require_admin)):
    if db.select_one("categories", {"name": body.name.strip()}):
        raise HTTPException(status_code=400, detail="Category name already exists.")
    created = db.insert("categories", {"name": body.name.strip(), "description": body.description.strip()})
    return {"message": "Category created!", "category": created}


@app.put("/api/admin/categories/{category_id}")
def admin_update_category(category_id: int, body: CategoryPayload, _admin: Dict[str, Any] = Depends(require_admin)):
    updated = db.update("categories", category_id, {"name": body.name.strip(), "description": body.description.strip()})
    if not updated:
        raise HTTPException(status_code=404, detail="Category not found.")
    return {"message": "Category updated!", "category": updated}


@app.delete("/api/admin/categories/{category_id}")
def admin_delete_category(category_id: int, _admin: Dict[str, Any] = Depends(require_admin)):
    db.delete("categories", category_id)
    return {"message": "Category deleted."}


# --- (v) ADMIN ORDERS ---
@app.get("/api/admin/orders")
def admin_list_orders(_admin: Dict[str, Any] = Depends(require_admin)):
    orders = db.select("orders", order_by="id", desc=True)
    all_items = db.select("order_items")
    all_payments = db.select("payments")
    products_by_id = {p["id"]: p for p in db.select("products")}
    compute_order_financials(orders, all_items, products_by_id)

    items_map: Dict[int, List[Dict[str, Any]]] = {}
    for item in all_items:
        items_map.setdefault(item["order_id"], []).append(item)
    pay_map = {p["order_id"]: p for p in all_payments}

    for o in orders:
        o["items"] = items_map.get(o["id"], [])
        o["payment"] = pay_map.get(o["id"])
    return orders


@app.put("/api/admin/orders/{order_id}")
def admin_update_order(order_id: int, body: OrderStatusUpdate, _admin: Dict[str, Any] = Depends(require_admin)):
    allowed = ("Pending", "Confirmed", "Shipped", "Delivered", "Cancelled")
    if body.order_status not in allowed:
        raise HTTPException(status_code=400, detail=f"Status must be one of {allowed}")
    updated = db.update("orders", order_id, {"order_status": body.order_status})
    if not updated:
        raise HTTPException(status_code=404, detail="Order not found.")
    return {"message": "Order status updated!", "order": updated}


# --- (vi) ADMIN PAYMENTS (CARD ONLINE / COD) ---
@app.get("/api/admin/payments")
def admin_list_payments(_admin: Dict[str, Any] = Depends(require_admin)):
    payments = db.select("payments", order_by="id", desc=True)
    orders = {o["id"]: o for o in db.select("orders")}
    for p in payments:
        order = orders.get(p["order_id"], {})
        p["customer_name"] = order.get("customer_name", "Unknown")
        p["customer_phone"] = order.get("customer_phone", "")
        p["order_status"] = order.get("order_status", "")
    return payments


@app.put("/api/admin/payments/{payment_id}")
def admin_update_payment(payment_id: int, body: PaymentUpdate, _admin: Dict[str, Any] = Depends(require_admin)):
    allowed = ("Pending", "Paid", "Failed", "Refunded")
    if body.payment_status not in allowed:
        raise HTTPException(status_code=400, detail=f"Payment status must be one of {allowed}")
    update_data: Dict[str, Any] = {"payment_status": body.payment_status}
    if body.payment_status == "Paid":
        update_data["paid_at"] = datetime.now(timezone.utc).isoformat()
    if body.transaction_ref is not None:
        update_data["transaction_ref"] = body.transaction_ref.strip()
    updated = db.update("payments", payment_id, update_data)
    if not updated:
        raise HTTPException(status_code=404, detail="Payment not found.")
    return {"message": "Payment updated!", "payment": updated}


# --- (vii) ADMIN IMPLEMENTATION ---
@app.get("/api/admin/implementations")
def admin_list_implementations(_admin: Dict[str, Any] = Depends(require_admin)):
    impls = db.select("implementations", order_by="id", desc=True)
    emps = {e["id"]: e for e in db.select("employees")}
    for im in impls:
        emp = emps.get(im.get("assigned_employee_id"))
        im["employee_name"] = emp["name"] if emp else "Unassigned"
        im["employee_phone"] = emp["phone_no"] if emp else ""
    return impls


@app.post("/api/admin/implementations")
def admin_create_implementation(body: ImplementationPayload, _admin: Dict[str, Any] = Depends(require_admin)):
    payload = body.model_dump()
    if not payload.get("scheduled_date"):
        payload["scheduled_date"] = None
    created = db.insert("implementations", payload)
    return {"message": "Implementation record added!", "implementation": created}


@app.put("/api/admin/implementations/{impl_id}")
def admin_update_implementation(impl_id: int, body: ImplementationPayload, _admin: Dict[str, Any] = Depends(require_admin)):
    payload = body.model_dump()
    if not payload.get("scheduled_date"):
        payload["scheduled_date"] = None
    updated = db.update("implementations", impl_id, payload)
    if not updated:
        raise HTTPException(status_code=404, detail="Implementation record not found.")
    return {"message": "Implementation updated!", "implementation": updated}


@app.delete("/api/admin/implementations/{impl_id}")
def admin_delete_implementation(impl_id: int, _admin: Dict[str, Any] = Depends(require_admin)):
    db.delete("implementations", impl_id)
    return {"message": "Implementation record deleted."}


# --- (viii) ADMIN EMPLOYEES ---
@app.get("/api/admin/employees")
def admin_list_employees(_admin: Dict[str, Any] = Depends(require_admin)):
    return db.select("employees", order_by="id", desc=True)


@app.post("/api/admin/employees")
def admin_create_employee(body: EmployeePayload, _admin: Dict[str, Any] = Depends(require_admin)):
    if db.select_one("employees", {"cnic": body.cnic.strip()}):
        raise HTTPException(status_code=400, detail="An employee with this CNIC already exists.")
    created = db.insert(
        "employees",
        {
            "name": body.name.strip(),
            "cnic": body.cnic.strip(),
            "designation": body.designation.strip(),
            "phone_no": body.phone_no.strip(),
        },
    )
    return {"message": "Employee added!", "employee": created}


@app.put("/api/admin/employees/{emp_id}")
def admin_update_employee(emp_id: int, body: EmployeePayload, _admin: Dict[str, Any] = Depends(require_admin)):
    updated = db.update(
        "employees",
        emp_id,
        {
            "name": body.name.strip(),
            "cnic": body.cnic.strip(),
            "designation": body.designation.strip(),
            "phone_no": body.phone_no.strip(),
        },
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Employee not found.")
    return {"message": "Employee updated!", "employee": updated}


@app.delete("/api/admin/employees/{emp_id}")
def admin_delete_employee(emp_id: int, _admin: Dict[str, Any] = Depends(require_admin)):
    db.delete("employees", emp_id)
    return {"message": "Employee deleted."}


# --- (ix) ADMIN REVIEWS ---
@app.get("/api/admin/reviews")
def admin_list_reviews(_admin: Dict[str, Any] = Depends(require_admin)):
    reviews = db.select("reviews", order_by="id", desc=True)
    products = {p["id"]: p["name"] for p in db.select("products")}
    for rev in reviews:
        rev["product_name"] = products.get(rev.get("product_id"), "HEI Store & Services")
    return reviews


@app.put("/api/admin/reviews/{review_id}")
def admin_update_review(review_id: int, body: ReviewApprovalUpdate, _admin: Dict[str, Any] = Depends(require_admin)):
    updated = db.update("reviews", review_id, {"is_approved": body.is_approved})
    if not updated:
        raise HTTPException(status_code=404, detail="Review not found.")
    return {"message": "Review status updated!", "review": updated}


@app.delete("/api/admin/reviews/{review_id}")
def admin_delete_review(review_id: int, _admin: Dict[str, Any] = Depends(require_admin)):
    db.delete("reviews", review_id)
    return {"message": "Review deleted."}


# --- (x) ADMIN REPORTS (With Detailed Revenue, Cost & Net Profit Breakdowns) ---
@app.get("/api/admin/reports")
def admin_reports(_admin: Dict[str, Any] = Depends(require_admin)):
    orders = db.select("orders", order_by="id", desc=True)
    all_items = db.select("order_items")
    payments = db.select("payments")
    products = db.select("products")
    categories = {c["id"]: c["name"] for c in db.select("categories")}
    implementations = db.select("implementations")
    employees = db.select("employees")

    products_by_id = {p["id"]: p for p in products}
    compute_order_financials(orders, all_items, products_by_id)

    cancelled_ids = {o["id"] for o in orders if o["order_status"] == "Cancelled"}
    valid_orders = [o for o in orders if o["order_status"] != "Cancelled"]

    total_sales = sum(float(o["total_amount"]) for o in valid_orders)
    total_cost = sum(float(o["total_cost"]) for o in valid_orders)
    net_profit = total_sales - total_cost
    profit_margin_pct = round((net_profit / total_sales) * 100, 1) if total_sales > 0 else 0.0

    cod_total = sum(float(p["amount"]) for p in payments if p["payment_method"] == "COD")
    online_total = sum(float(p["amount"]) for p in payments if p["payment_method"] == "ONLINE")
    paid_total = sum(float(p["amount"]) for p in payments if p["payment_status"] == "Paid")
    pending_pay_total = sum(float(p["amount"]) for p in payments if p["payment_status"] == "Pending")

    # Category-wise and Product-wise revenue & net profit breakdowns
    cat_stats: Dict[str, Dict[str, Any]] = {}
    prod_stats: Dict[str, Dict[str, Any]] = {}
    for item in all_items:
        if item["order_id"] in cancelled_ids:
            continue
        qty = int(item["quantity"])
        rev = float(item["unit_price"]) * qty
        unit_cost = float(item.get("unit_purchase_price", 0) or 0)
        prod_obj = products_by_id.get(item.get("product_id"))
        if unit_cost == 0 and prod_obj:
            unit_cost = float(prod_obj.get("purchase_price", 0) or 0)
        cost = unit_cost * qty
        profit = rev - cost

        cat_name = categories.get(prod_obj.get("category_id"), "General") if prod_obj else "General"
        cs = cat_stats.setdefault(cat_name, {"category_name": cat_name, "units_sold": 0, "revenue": 0.0, "cost": 0.0, "net_profit": 0.0})
        cs["units_sold"] += qty
        cs["revenue"] = round(cs["revenue"] + rev, 2)
        cs["cost"] = round(cs["cost"] + cost, 2)
        cs["net_profit"] = round(cs["net_profit"] + profit, 2)

        pname = item["product_name"]
        ps = prod_stats.setdefault(pname, {"product_name": pname, "units_sold": 0, "revenue": 0.0, "cost": 0.0, "net_profit": 0.0})
        ps["units_sold"] += qty
        ps["revenue"] = round(ps["revenue"] + rev, 2)
        ps["cost"] = round(ps["cost"] + cost, 2)
        ps["net_profit"] = round(ps["net_profit"] + profit, 2)

    orders_by_status: Dict[str, int] = {}
    for o in orders:
        orders_by_status[o["order_status"]] = orders_by_status.get(o["order_status"], 0) + 1

    impl_by_status: Dict[str, int] = {}
    for im in implementations:
        impl_by_status[im["status"]] = impl_by_status.get(im["status"], 0) + 1

    low_stock_products = [p for p in products if int(p["stock"]) <= 5]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "financials": {
            "total_sales": round(total_sales, 2),
            "total_cost": round(total_cost, 2),
            "net_profit": round(net_profit, 2),
            "profit_margin_pct": profit_margin_pct,
            "paid_total": round(paid_total, 2),
            "pending_payment_total": round(pending_pay_total, 2),
            "cod_total": round(cod_total, 2),
            "online_total": round(online_total, 2),
        },
        "category_breakdown": sorted(cat_stats.values(), key=lambda x: x["net_profit"], reverse=True),
        "product_breakdown": sorted(prod_stats.values(), key=lambda x: x["net_profit"], reverse=True),
        "orders_by_status": orders_by_status,
        "implementations_by_status": impl_by_status,
        "total_employees": len(employees),
        "low_stock_products": low_stock_products,
        "orders_table": orders,
    }


# --- ADMIN LIVE CHAT INBOX ---
@app.get("/api/admin/live-chat/conversations")
def admin_chat_conversations(_admin: Dict[str, Any] = Depends(require_admin)):
    messages = db.select("chat_messages", order_by="id", desc=False)
    users = {u["id"]: sanitize_user(u) for u in db.select("users")}

    threads: Dict[int, Dict[str, Any]] = {}
    for m in messages:
        uid = m["user_id"]
        user = users.get(uid, {"full_name": m["sender_name"], "email": "", "phone": ""})
        threads[uid] = {
            "user_id": uid,
            "customer_name": user.get("full_name", m["sender_name"]),
            "customer_email": user.get("email", ""),
            "customer_phone": user.get("phone", ""),
            "last_message": m["message"],
            "last_sender": m["sender_role"],
            "last_time": m["created_at"],
            "message_count": threads.get(uid, {}).get("message_count", 0) + 1,
        }

    return sorted(threads.values(), key=lambda x: x["last_time"], reverse=True)


@app.get("/api/admin/live-chat/{user_id}")
def admin_get_user_chat(user_id: int, _admin: Dict[str, Any] = Depends(require_admin)):
    return db.select("chat_messages", filters={"user_id": user_id}, order_by="id", desc=False)


@app.post("/api/admin/live-chat/{user_id}")
def admin_reply_chat(user_id: int, body: ChatMessageRequest, admin: Dict[str, Any] = Depends(require_admin)):
    target = db.select_one("users", {"id": user_id})
    if not target:
        raise HTTPException(status_code=404, detail="Customer account not found.")
    msg = db.insert(
        "chat_messages",
        {
            "user_id": user_id,
            "sender_role": "admin",
            "sender_name": f"{admin['full_name']} (HEI Team)",
            "message": body.message.strip(),
        },
    )
    return {"message": "Reply sent!", "chat": msg}


# --- ADMIN SUPPORT TICKETS ---
@app.get("/api/admin/support")
def admin_list_support(_admin: Dict[str, Any] = Depends(require_admin)):
    return db.select("support_tickets", order_by="id", desc=True)


@app.put("/api/admin/support/{ticket_id}")
def admin_update_support(ticket_id: int, body: SupportStatusUpdate, _admin: Dict[str, Any] = Depends(require_admin)):
    if body.status not in ("Open", "Resolved"):
        raise HTTPException(status_code=400, detail="Status must be 'Open' or 'Resolved'.")
    updated = db.update("support_tickets", ticket_id, {"status": body.status})
    if not updated:
        raise HTTPException(status_code=404, detail="Support ticket not found.")
    return {"message": "Ticket updated!", "ticket": updated}


# =============================================================================
# 11. SERVE FRONTEND STATIC FILES FOR LOCAL TESTING
# =============================================================================
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
