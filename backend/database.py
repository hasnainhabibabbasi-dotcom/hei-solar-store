"""
===============================================================================
HEI - HORIZONE ENGINEERING INNOVATION
Database Layer (backend/database.py)
===============================================================================
Supports TWO modes automatically:
1. SUPABASE MODE (Online Cloud Database - Production)
2. LOCAL SQLITE MODE (Offline Fallback for Local Testing & Demo)

Includes automatic non-destructive schema upgrades for local SQLite so existing
data stays intact when new columns (images, specifications, purchase_price,
total_cost, net_profit, unit_purchase_price) are introduced.
===============================================================================
"""

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import bcrypt
import httpx
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
LOCAL_DB_PATH = Path("/tmp/hei_local.db") if os.getenv("VERCEL") else (BASE_DIR / "hei_local.db")

# Solar Equipment & Installation Categories
DEFAULT_CATEGORIES = [
    ("Solar Panels", "High-efficiency Mono PERC and N-Type solar panels for residential and commercial setups."),
    ("Solar Inverters", "On-Grid, Hybrid, and Off-Grid solar inverters for clean power conversion and net metering."),
    ("Solar Batteries", "Tubular, lithium (LiFePO4), and deep-cycle solar backup batteries for uninterrupted power."),
    ("Solar Cables & Accessories", "Pure copper DC/AC solar cables, MC4 connectors, breakers, mounting structures, and protection gear."),
]

# Sample Solar Products (auto-seeded only when the products table is empty)
DEFAULT_PRODUCTS = [
    {
        "category": "Solar Panels",
        "name": "Longi Hi-MO 6 585W N-Type Bifacial Solar Panel",
        "description": "Tier-1 N-Type bifacial monocrystalline solar panel delivering high yield even in low-light and high-temperature conditions. Ideal for residential and commercial rooftop arrays.",
        "specifications": "Brand: Longi Solar\nRated Power: 585W\nCell Technology: N-Type Monocrystalline Bifacial\nModule Efficiency: 22.8%\nProduct Warranty: 12 Years\nPerformance Warranty: 25 Years Linear",
        "solar_type": "ongrid",
        "purchase_price": 18500,
        "price": 22500,
        "stock": 45,
        "image_url": "assets/prod-solar-panel.jpg",
        "images": ["assets/prod-solar-panel.jpg", "assets/hero-solar.jpg"],
    },
    {
        "category": "Solar Panels",
        "name": "Jinko Tiger Neo 575W TOPCon Solar Panel",
        "description": "High-efficiency N-Type TOPCon half-cut solar panel engineered for low degradation, anti-PID protection, and reliable year-round power generation.",
        "specifications": "Brand: Jinko Solar\nRated Power: 575W\nCell Type: N-Type TOPCon Half-Cut\nModule Efficiency: 22.3%\nFrame: Anodized Aluminum Alloy\nWarranty: 12 Years Product / 25 Years Linear",
        "solar_type": "hybrid",
        "purchase_price": 17800,
        "price": 21500,
        "stock": 60,
        "image_url": "assets/prod-solar-panel.jpg",
        "images": ["assets/prod-solar-panel.jpg", "assets/solar-installation.jpg"],
    },
    {
        "category": "Solar Inverters",
        "name": "Inverex Nitrox 6kW IP65 Hybrid Solar Inverter",
        "description": "Weatherproof IP65 hybrid solar inverter with dual MPPT trackers, seamless load-shedding switchover, Net Metering support, and smart Wi-Fi monitoring.",
        "specifications": "Brand: Inverex\nRated Power: 6000W (Single Phase)\nSystem Mode: Hybrid with Net Metering\nIngress Protection: IP65 Waterproof & Dustproof\nMPPT Trackers: Dual MPPT\nWarranty: 5 Years Official",
        "solar_type": "hybrid",
        "purchase_price": 245000,
        "price": 285000,
        "stock": 14,
        "image_url": "assets/prod-hybrid-inverter.jpg",
        "images": ["assets/prod-hybrid-inverter.jpg"],
    },
    {
        "category": "Solar Inverters",
        "name": "Sungrow 10kW Three-Phase On-Grid String Inverter",
        "description": "Commercial-grade 10kW three-phase grid-tied string inverter designed for maximum export efficiency, silent cooling, and Net Metering compliance.",
        "specifications": "Brand: Sungrow\nRated Power: 10kW Three-Phase\nSystem Mode: On-Grid Net Metering\nMax Efficiency: 98.6%\nMonitoring: Built-in Wi-Fi App\nWarranty: 5 Years Official",
        "solar_type": "ongrid",
        "purchase_price": 215000,
        "price": 255000,
        "stock": 10,
        "image_url": "assets/prod-ongrid-inverter.jpg",
        "images": ["assets/prod-ongrid-inverter.jpg"],
    },
    {
        "category": "Solar Inverters",
        "name": "Fronus 8kW Off-Grid Dual-MPPT Solar Inverter",
        "description": "Heavy-duty pure sine wave off-grid solar inverter built for farmhouses and independent sites running continuously from solar panels and battery banks.",
        "specifications": "Brand: Fronus\nRated Power: 8000W\nSystem Mode: Off-Grid Backup\nBattery Voltage: 48V DC\nOutput Waveform: Pure Sine Wave\nWarranty: 2 Years Official",
        "solar_type": "offgrid",
        "purchase_price": 165000,
        "price": 198000,
        "stock": 12,
        "image_url": "assets/prod-hybrid-inverter.jpg",
        "images": ["assets/prod-hybrid-inverter.jpg", "assets/prod-ongrid-inverter.jpg"],
    },
    {
        "category": "Solar Batteries",
        "name": "Pylontech 5.12kWh 48V LiFePO4 Lithium Solar Battery",
        "description": "Compact wall-mountable lithium iron phosphate battery pack with intelligent BMS protection, rapid solar charging, and 6000+ deep cycles for long-term backup.",
        "specifications": "Brand: Pylontech\nCapacity: 5.12kWh (48V / 100Ah)\nChemistry: Lithium Iron Phosphate (LiFePO4)\nCycle Life: 6000+ Cycles at 90% DoD\nMounting: Wall-Mount or Rack-Mount\nWarranty: 7 Years Official",
        "solar_type": "hybrid",
        "purchase_price": 235000,
        "price": 275000,
        "stock": 18,
        "image_url": "assets/prod-lithium-battery.jpg",
        "images": ["assets/prod-lithium-battery.jpg"],
    },
    {
        "category": "Solar Batteries",
        "name": "Phoenix TX-2500 230Ah Tall Tubular Solar Battery",
        "description": "Heavy-duty deep-cycle tall tubular solar battery engineered for long power outages, high thermal tolerance, and dependable hybrid or off-grid backup.",
        "specifications": "Brand: Phoenix\nCapacity: 230Ah / 12V\nType: Deep-Cycle Tall Tubular\nIdeal For: Hybrid & Off-Grid Battery Banks\nMaintenance: Low Water-Loss Float Caps\nWarranty: 1 Year Official",
        "solar_type": "offgrid",
        "purchase_price": 54000,
        "price": 64500,
        "stock": 28,
        "image_url": "assets/prod-tubular-battery.jpg",
        "images": ["assets/prod-tubular-battery.jpg"],
    },
    {
        "category": "Solar Cables & Accessories",
        "name": "6mm Pure Copper DC Solar Cable (100m) + MC4 & SPD Kit",
        "description": "TUV-certified 99.9% tinned pure copper 6mm DC solar PV cable bundle (50m Red + 50m Black) complete with waterproof MC4 connectors and a 1000V DC surge breaker.",
        "specifications": "Conductor: 99.9% Tinned Pure Copper (6mm2)\nInsulation: UV & Weatherproof Dual-Layer XLPE\nLength: 100 Meters (50m Red + 50m Black)\nIncluded Accessories: 4x Waterproof MC4 Pairs + 1000V DC Breaker\nStandard: TUV EN 50618 Solar PV Certified",
        "solar_type": "general",
        "purchase_price": 24000,
        "price": 31000,
        "stock": 35,
        "image_url": "assets/prod-solar-cables.jpg",
        "images": ["assets/prod-solar-cables.jpg"],
    },
]


class Database:
    """Unified CRUD helper for Supabase PostgREST and Local SQLite."""

    def __init__(self) -> None:
        self.use_supabase = bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)
        self.mode = "supabase" if self.use_supabase else "local_sqlite"

        if not self.use_supabase:
            self._init_sqlite()

    # -------------------------------------------------------------------------
    # LOCAL SQLITE INITIALIZATION & AUTOMATIC COLUMN MIGRATIONS
    # -------------------------------------------------------------------------
    def _get_sqlite_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(LOCAL_DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _ensure_column(self, cur: sqlite3.Cursor, table: str, col: str, ddl: str) -> None:
        """Safely add a column to an existing SQLite table if missing."""
        existing = {row[1] for row in cur.execute(f"PRAGMA table_info({table})").fetchall()}
        if col not in existing:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

    def _init_sqlite(self) -> None:
        """Create all tables locally and upgrade any older local database."""
        conn = self._get_sqlite_conn()
        cur = conn.cursor()

        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                phone TEXT,
                address TEXT,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'customer',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                description TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
                name TEXT NOT NULL,
                description TEXT,
                specifications TEXT,
                solar_type TEXT NOT NULL DEFAULT 'general',
                purchase_price REAL NOT NULL DEFAULT 0,
                price REAL NOT NULL DEFAULT 0,
                stock INTEGER NOT NULL DEFAULT 0,
                image_url TEXT,
                images TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                customer_email TEXT,
                shipping_address TEXT NOT NULL,
                total_amount REAL NOT NULL DEFAULT 0,
                total_cost REAL NOT NULL DEFAULT 0,
                net_profit REAL NOT NULL DEFAULT 0,
                payment_method TEXT NOT NULL,
                order_status TEXT NOT NULL DEFAULT 'Pending',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                unit_purchase_price REAL NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                payment_method TEXT NOT NULL,
                provider TEXT,
                transaction_ref TEXT,
                amount REAL NOT NULL DEFAULT 0,
                payment_status TEXT NOT NULL DEFAULT 'Pending',
                paid_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS employees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                cnic TEXT NOT NULL UNIQUE,
                designation TEXT NOT NULL,
                phone_no TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS implementations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER REFERENCES orders(id) ON DELETE SET NULL,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                site_address TEXT NOT NULL,
                system_type TEXT NOT NULL DEFAULT 'Hybrid',
                system_capacity TEXT,
                assigned_employee_id INTEGER REFERENCES employees(id) ON DELETE SET NULL,
                status TEXT NOT NULL DEFAULT 'Scheduled',
                scheduled_date TEXT,
                notes TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                customer_name TEXT NOT NULL,
                rating INTEGER NOT NULL,
                comment TEXT NOT NULL,
                is_approved INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                sender_role TEXT NOT NULL,
                sender_name TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS support_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                customer_name TEXT NOT NULL,
                customer_email TEXT,
                customer_phone TEXT NOT NULL,
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Open',
                created_at TEXT NOT NULL
            );
            """
        )

        # Safely upgrade any pre-existing hei_local.db created before this update
        self._ensure_column(cur, "users", "is_active", "INTEGER NOT NULL DEFAULT 1")
        self._ensure_column(cur, "products", "specifications", "TEXT")
        self._ensure_column(cur, "products", "purchase_price", "REAL NOT NULL DEFAULT 0")
        self._ensure_column(cur, "products", "images", "TEXT NOT NULL DEFAULT '[]'")
        self._ensure_column(cur, "orders", "total_cost", "REAL NOT NULL DEFAULT 0")
        self._ensure_column(cur, "orders", "net_profit", "REAL NOT NULL DEFAULT 0")
        self._ensure_column(cur, "order_items", "unit_purchase_price", "REAL NOT NULL DEFAULT 0")

        now = datetime.now(timezone.utc).isoformat()
        for name, desc in DEFAULT_CATEGORIES:
            cur.execute(
                "INSERT OR IGNORE INTO categories (name, description, created_at) VALUES (?, ?, ?)",
                (name, desc, now),
            )

        conn.commit()
        conn.close()

    # -------------------------------------------------------------------------
    # SUPABASE HTTP HELPERS & NORMALIZATION
    # -------------------------------------------------------------------------
    def _supabase_headers(self) -> Dict[str, str]:
        headers = {
            "apikey": SUPABASE_SERVICE_ROLE_KEY,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        # Legacy service_role JWTs use Authorization: Bearer; new sb_secret_ keys authenticate via apikey alone.
        if not SUPABASE_SERVICE_ROLE_KEY.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {SUPABASE_SERVICE_ROLE_KEY}"
        return headers

    def _normalize_row(self, table: str, row: Dict[str, Any]) -> Dict[str, Any]:
        """Ensure identical JSON/Python types across SQLite and Supabase."""
        item = dict(row)
        if table == "reviews" and "is_approved" in item:
            item["is_approved"] = bool(item["is_approved"])
        if table == "users" and "is_active" in item:
            item["is_active"] = bool(item["is_active"])

        for num_col in (
            "price",
            "purchase_price",
            "total_amount",
            "total_cost",
            "net_profit",
            "amount",
            "unit_price",
            "unit_purchase_price",
        ):
            if num_col in item and item[num_col] is not None:
                item[num_col] = float(item[num_col])

        if table == "products":
            raw_imgs = item.get("images")
            if isinstance(raw_imgs, str):
                try:
                    parsed = json.loads(raw_imgs)
                    imgs = [u for u in parsed if isinstance(u, str) and u.strip()]
                except Exception:
                    imgs = []
            elif isinstance(raw_imgs, list):
                imgs = [u for u in raw_imgs if isinstance(u, str) and u.strip()]
            else:
                imgs = []

            # Backwards compatibility: if image_url exists but images is empty
            cover = (item.get("image_url") or "").strip()
            if not imgs and cover:
                imgs = [cover]
            item["images"] = imgs
            item["image_url"] = imgs[0] if imgs else ""

        return item

    def _serialize_for_sqlite(self, data: Dict[str, Any]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for k, v in data.items():
            if isinstance(v, bool):
                out[k] = int(v)
            elif isinstance(v, (list, dict)):
                out[k] = json.dumps(v)
            else:
                out[k] = v
        return out

    # -------------------------------------------------------------------------
    # UNIFIED CRUD METHODS
    # -------------------------------------------------------------------------
    def select(
        self,
        table: str,
        filters: Optional[Dict[str, Any]] = None,
        order_by: Optional[str] = "id",
        desc: bool = False,
    ) -> List[Dict[str, Any]]:
        if self.use_supabase:
            url = f"{SUPABASE_URL}/rest/v1/{table}"
            params: Dict[str, str] = {"select": "*"}
            if filters:
                for key, val in filters.items():
                    params[key] = f"eq.{str(val).lower()}" if isinstance(val, bool) else f"eq.{val}"
            if order_by:
                params["order"] = f"{order_by}.{'desc' if desc else 'asc'}"

            resp = httpx.get(url, headers=self._supabase_headers(), params=params, timeout=15.0)
            resp.raise_for_status()
            return [self._normalize_row(table, r) for r in resp.json()]

        conn = self._get_sqlite_conn()
        sql = f"SELECT * FROM {table}"
        values: List[Any] = []
        if filters:
            clauses = []
            for key, val in filters.items():
                clauses.append(f"{key} = ?")
                values.append(int(val) if isinstance(val, bool) else val)
            sql += " WHERE " + " AND ".join(clauses)
        if order_by:
            sql += f" ORDER BY {order_by} {'DESC' if desc else 'ASC'}"

        rows = conn.execute(sql, values).fetchall()
        conn.close()
        return [self._normalize_row(table, dict(r)) for r in rows]

    def select_one(self, table: str, filters: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        rows = self.select(table, filters=filters)
        return rows[0] if rows else None

    def insert(self, table: str, data: Dict[str, Any]) -> Dict[str, Any]:
        clean_data = {k: v for k, v in data.items() if v is not None}

        if self.use_supabase:
            url = f"{SUPABASE_URL}/rest/v1/{table}"
            resp = httpx.post(url, headers=self._supabase_headers(), json=clean_data, timeout=15.0)
            resp.raise_for_status()
            created = resp.json()
            row = created[0] if isinstance(created, list) else created
            return self._normalize_row(table, row)

        if "created_at" not in clean_data and table != "order_items":
            clean_data["created_at"] = datetime.now(timezone.utc).isoformat()

        sqlite_data = self._serialize_for_sqlite(clean_data)
        cols = ", ".join(sqlite_data.keys())
        placeholders = ", ".join(["?"] * len(sqlite_data))

        conn = self._get_sqlite_conn()
        cur = conn.cursor()
        cur.execute(f"INSERT INTO {table} ({cols}) VALUES ({placeholders})", list(sqlite_data.values()))
        new_id = cur.lastrowid
        conn.commit()
        row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (new_id,)).fetchone()
        conn.close()
        return self._normalize_row(table, dict(row))

    def update(self, table: str, row_id: int, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not data:
            return self.select_one(table, {"id": row_id})

        if self.use_supabase:
            url = f"{SUPABASE_URL}/rest/v1/{table}"
            resp = httpx.patch(
                url,
                headers=self._supabase_headers(),
                params={"id": f"eq.{row_id}"},
                json=data,
                timeout=15.0,
            )
            resp.raise_for_status()
            updated = resp.json()
            if not updated:
                return None
            return self._normalize_row(table, updated[0])

        sqlite_data = self._serialize_for_sqlite(data)
        assignments = ", ".join([f"{k} = ?" for k in sqlite_data.keys()])
        values = list(sqlite_data.values()) + [row_id]

        conn = self._get_sqlite_conn()
        conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", values)
        conn.commit()
        row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
        conn.close()
        return self._normalize_row(table, dict(row)) if row else None

    def delete(self, table: str, row_id: int) -> bool:
        if self.use_supabase:
            url = f"{SUPABASE_URL}/rest/v1/{table}"
            resp = httpx.delete(
                url,
                headers=self._supabase_headers(),
                params={"id": f"eq.{row_id}"},
                timeout=15.0,
            )
            resp.raise_for_status()
            return True

        conn = self._get_sqlite_conn()
        cur = conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
        conn.commit()
        deleted = cur.rowcount > 0
        conn.close()
        return deleted

    # -------------------------------------------------------------------------
    # SEED DEFAULT ADMIN ACCOUNT & SOLAR CATEGORIES
    # -------------------------------------------------------------------------
    def seed_defaults(self) -> None:
        admin_email = os.getenv("ADMIN_EMAIL", "admin@hei.pk").strip().lower()
        admin_password = os.getenv("ADMIN_PASSWORD", "Admin@123").strip()

        existing_admin = self.select_one("users", {"email": admin_email})
        if not existing_admin:
            pw_hash = bcrypt.hashpw(admin_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
            self.insert(
                "users",
                {
                    "full_name": "HEI Admin",
                    "email": admin_email,
                    "phone": "",
                    "address": "Midway Centerum, 1st Floor, Office M-20, Murree Road, Rawalpindi",
                    "password_hash": pw_hash,
                    "role": "admin",
                },
            )

        existing_cats = {c["name"]: c["id"] for c in self.select("categories")}
        for name, desc in DEFAULT_CATEGORIES:
            if name not in existing_cats:
                try:
                    created = self.insert("categories", {"name": name, "description": desc})
                    existing_cats[name] = created["id"]
                except Exception:
                    pass

        if not self.select("products"):
            for item in DEFAULT_PRODUCTS:
                cat_id = existing_cats.get(item["category"])
                if not cat_id:
                    continue
                try:
                    self.insert(
                        "products",
                        {
                            "category_id": cat_id,
                            "name": item["name"],
                            "description": item["description"],
                            "specifications": item["specifications"],
                            "solar_type": item["solar_type"],
                            "purchase_price": item["purchase_price"],
                            "price": item["price"],
                            "stock": item["stock"],
                            "image_url": item["image_url"],
                            "images": item["images"],
                        },
                    )
                except Exception:
                    pass


db = Database()
