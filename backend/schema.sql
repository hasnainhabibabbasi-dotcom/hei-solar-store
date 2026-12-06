-- ============================================================================
-- HEI - HORIZONE ENGINEERING INNOVATION
-- Supabase PostgreSQL Database Schema (Electronics, Appliances & Solar Store)
-- ============================================================================
-- Best Practices Applied:
-- 1. bigint generated always as identity primary keys on every table
-- 2. text, timestamptz, numeric(12,2), jsonb, boolean, and CHECK constraints
-- 3. Explicit B-tree indexes on all foreign key columns
-- 4. Row Level Security (RLS) enabled on every table in the public schema
-- ============================================================================

-- 1. USERS TABLE (Customers and Admins)
create table if not exists public.users (
    id bigint generated always as identity primary key,
    full_name text not null,
    email text not null unique,
    phone text,
    address text,
    password_hash text not null,
    role text not null default 'customer' check (role in ('customer', 'admin')),
    is_active boolean not null default true,
    created_at timestamptz not null default now()
);

-- 2. PRODUCT CATEGORIES TABLE (Solar + General Electronics & Appliances)
create table if not exists public.categories (
    id bigint generated always as identity primary key,
    name text not null unique,
    description text,
    created_at timestamptz not null default now()
);

-- 3. PRODUCTS TABLE
-- Supports multiple images (images jsonb array), specifications,
-- purchase_price (cost price for Admin profit tracking), and price (selling price).
create table if not exists public.products (
    id bigint generated always as identity primary key,
    category_id bigint references public.categories(id) on delete set null,
    name text not null,
    description text,
    specifications text,
    solar_type text not null default 'general' check (solar_type in ('general', 'ongrid', 'hybrid', 'offgrid')),
    purchase_price numeric(12,2) not null default 0 check (purchase_price >= 0),
    price numeric(12,2) not null check (price >= 0),
    stock integer not null default 0 check (stock >= 0),
    image_url text,
    images jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now()
);
create index if not exists products_category_id_idx on public.products (category_id);

-- 4. ORDERS TABLE
create table if not exists public.orders (
    id bigint generated always as identity primary key,
    user_id bigint references public.users(id) on delete set null,
    customer_name text not null,
    customer_phone text not null,
    customer_email text,
    shipping_address text not null,
    total_amount numeric(12,2) not null check (total_amount >= 0),
    total_cost numeric(12,2) not null default 0 check (total_cost >= 0),
    net_profit numeric(12,2) not null default 0,
    payment_method text not null check (payment_method in ('COD', 'ONLINE')),
    order_status text not null default 'Pending' check (order_status in ('Pending', 'Confirmed', 'Shipped', 'Delivered', 'Cancelled')),
    created_at timestamptz not null default now()
);
create index if not exists orders_user_id_idx on public.orders (user_id);

-- 5. ORDER ITEMS TABLE (Snapshots both selling price & purchase cost at checkout)
create table if not exists public.order_items (
    id bigint generated always as identity primary key,
    order_id bigint not null references public.orders(id) on delete cascade,
    product_id bigint references public.products(id) on delete set null,
    product_name text not null,
    quantity integer not null check (quantity > 0),
    unit_price numeric(12,2) not null check (unit_price >= 0),
    unit_purchase_price numeric(12,2) not null default 0 check (unit_purchase_price >= 0)
);
create index if not exists order_items_order_id_idx on public.order_items (order_id);
create index if not exists order_items_product_id_idx on public.order_items (product_id);

-- 6. PAYMENTS TABLE (Cash on Delivery / Debit & Credit Card Online Payments)
create table if not exists public.payments (
    id bigint generated always as identity primary key,
    order_id bigint not null references public.orders(id) on delete cascade,
    payment_method text not null check (payment_method in ('COD', 'ONLINE')),
    provider text,
    transaction_ref text,
    amount numeric(12,2) not null check (amount >= 0),
    payment_status text not null default 'Pending' check (payment_status in ('Pending', 'Paid', 'Failed', 'Refunded')),
    paid_at timestamptz,
    created_at timestamptz not null default now()
);
create index if not exists payments_order_id_idx on public.payments (order_id);

-- 7. EMPLOYEES TABLE (Name, CNIC, Designation, Phone No)
create table if not exists public.employees (
    id bigint generated always as identity primary key,
    name text not null,
    cnic text not null unique,
    designation text not null,
    phone_no text not null,
    created_at timestamptz not null default now()
);

-- 8. IMPLEMENTATIONS TABLE (Installation & Engineering Site Tracking)
create table if not exists public.implementations (
    id bigint generated always as identity primary key,
    order_id bigint references public.orders(id) on delete set null,
    customer_name text not null,
    customer_phone text not null,
    site_address text not null,
    system_type text not null default 'Hybrid' check (system_type in ('On-Grid', 'Hybrid', 'Off-Grid', 'Custom')),
    system_capacity text,
    assigned_employee_id bigint references public.employees(id) on delete set null,
    status text not null default 'Scheduled' check (status in ('Scheduled', 'In Progress', 'Completed', 'On Hold')),
    scheduled_date date,
    notes text,
    created_at timestamptz not null default now()
);
create index if not exists implementations_order_id_idx on public.implementations (order_id);
create index if not exists implementations_employee_id_idx on public.implementations (assigned_employee_id);

-- 9. REVIEWS TABLE (Customer Product & Service Reviews)
create table if not exists public.reviews (
    id bigint generated always as identity primary key,
    product_id bigint references public.products(id) on delete cascade,
    user_id bigint references public.users(id) on delete set null,
    customer_name text not null,
    rating integer not null check (rating between 1 and 5),
    comment text not null,
    is_approved boolean not null default true,
    created_at timestamptz not null default now()
);
create index if not exists reviews_product_id_idx on public.reviews (product_id);
create index if not exists reviews_user_id_idx on public.reviews (user_id);

-- 10. LIVE CHAT MESSAGES TABLE (Requires Customer Account)
create table if not exists public.chat_messages (
    id bigint generated always as identity primary key,
    user_id bigint not null references public.users(id) on delete cascade,
    sender_role text not null check (sender_role in ('customer', 'admin')),
    sender_name text not null,
    message text not null,
    created_at timestamptz not null default now()
);
create index if not exists chat_messages_user_id_idx on public.chat_messages (user_id);

-- 11. SUPPORT TICKETS TABLE (Customer Support & Service Inquiries)
create table if not exists public.support_tickets (
    id bigint generated always as identity primary key,
    user_id bigint references public.users(id) on delete set null,
    customer_name text not null,
    customer_email text,
    customer_phone text not null,
    subject text not null,
    message text not null,
    status text not null default 'Open' check (status in ('Open', 'Resolved')),
    created_at timestamptz not null default now()
);
create index if not exists support_tickets_user_id_idx on public.support_tickets (user_id);

-- ============================================================================
-- ENABLE ROW LEVEL SECURITY (RLS) ON ALL TABLES IN PUBLIC SCHEMA
-- ============================================================================
alter table public.users enable row level security;
alter table public.categories enable row level security;
alter table public.products enable row level security;
alter table public.orders enable row level security;
alter table public.order_items enable row level security;
alter table public.payments enable row level security;
alter table public.employees enable row level security;
alter table public.implementations enable row level security;
alter table public.reviews enable row level security;
alter table public.chat_messages enable row level security;
alter table public.support_tickets enable row level security;

-- Read-only catalog policies (note: purchase_price is hidden by FastAPI public API)
drop policy if exists "Public can read categories" on public.categories;
create policy "Public can read categories" on public.categories
    for select to anon, authenticated using (true);

drop policy if exists "Public can read approved reviews" on public.reviews;
create policy "Public can read approved reviews" on public.reviews
    for select to anon, authenticated using (is_approved = true);

-- ============================================================================
-- DEFAULT EXPANDED CATEGORIES (Solar + General Electronics & Appliances)
-- ============================================================================
insert into public.categories (name, description)
values
    ('Home Appliances', 'Inverter ACs, refrigerators, washing machines, fans, dispensers, and voltage stabilizers.'),
    ('Kitchen Electronics', 'Microwave ovens, air fryers, blenders, electric kettles, juicers, and kitchen essentials.'),
    ('Lighting & LEDs', 'Energy-saving LED bulbs, panel lights, flood lights, smart lamps, and emergency lights.'),
    ('Batteries & Inverters', 'On-Grid, Hybrid, and Off-Grid inverters along with tubular, lithium, and UPS batteries.'),
    ('Solar Plates (Panels)', 'High-efficiency Mono PERC and N-Type solar panels for residential and commercial setups.'),
    ('Audio & Video', 'Smart LED TVs, soundbars, Bluetooth speakers, home theater systems, and receivers.'),
    ('Copper Wires & Cables', 'Pure copper DC/AC cables, electrical wiring rolls, breakers, and protection gear.'),
    ('Accessories & Gadgets', 'Extension boards, surge protectors, adapters, power banks, remotes, and everyday electronics.')
on conflict (name) do nothing;
