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

# Expanded Electronics, Appliances & Solar Categories
DEFAULT_CATEGORIES = [
    ("Home Appliances", "Inverter ACs, refrigerators, washing machines, fans, dispensers, and voltage stabilizers."),
    ("Kitchen Electronics", "Microwave ovens, air fryers, blenders, electric kettles, juicers, and kitchen essentials."),
    ("Lighting & LEDs", "Energy-saving LED bulbs, panel lights, flood lights, smart lamps, and emergency lights."),
    ("Batteries & Inverters", "On-Grid, Hybrid, and Off-Grid inverters along with tubular, lithium, and UPS batteries."),
    ("Solar Plates (Panels)", "High-efficiency Mono PERC and N-Type solar panels for residential and commercial setups."),
    ("Audio & Video", "Smart LED TVs, soundbars, Bluetooth speakers, home theater systems, and receivers."),
    ("Copper Wires & Cables", "Pure copper DC/AC cables, electrical wiring rolls, breakers, and protection gear."),
    ("Accessories & Gadgets", "Extension boards, surge protectors, adapters, power banks, remotes, and everyday electronics."),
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
    # SEED DEFAULT ADMIN ACCOUNT & EXPANDED ELECTRONICS/SOLAR CATEGORIES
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

        existing_cats = {c["name"] for c in self.select("categories")}
        for name, desc in DEFAULT_CATEGORIES:
            if name not in existing_cats:
                try:
                    self.insert("categories", {"name": name, "description": desc})
                except Exception:
                    pass


db = Database()
