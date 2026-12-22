"""Initial Twiggy schema, ETA functions and city seed.

Why raw SQL: the DDL is the frozen contract, so the migration mirrors it
statement by statement instead of relying on autogenerate output.
"""

from __future__ import annotations

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

CITIES_SQL = """
INSERT INTO cities (name, lat, lng, avg_speed_kmh) VALUES
    ('Bengaluru', 12.9716, 77.5946, 20.0),
    ('Mumbai', 19.0760, 72.8777, 20.0),
    ('Delhi', 28.6139, 77.2090, 20.0),
    ('Hyderabad', 17.3850, 78.4867, 20.0),
    ('Chennai', 13.0827, 80.2707, 20.0),
    ('Pune', 18.5204, 73.8567, 20.0)
ON CONFLICT (name) DO NOTHING
"""

FUNCTIONS_SQL = """
CREATE OR REPLACE FUNCTION haversine_km(
    r_lat double precision,
    r_lng double precision,
    u_lat double precision,
    u_lng double precision
) RETURNS double precision
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT 2 * 6371.0088 * asin(sqrt(
        power(sin(radians(r_lat - u_lat) / 2), 2)
        + cos(radians(u_lat)) * cos(radians(r_lat))
          * power(sin(radians(r_lng - u_lng) / 2), 2)
    ))
$$;

CREATE OR REPLACE FUNCTION twiggy_eta_minutes(
    prep integer,
    r_lat double precision,
    r_lng double precision,
    u_lat double precision,
    u_lng double precision,
    speed_kmh double precision,
    buffer_min double precision
) RETURNS integer
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT ceil(
        prep + haversine_km(r_lat, r_lng, u_lat, u_lng) / speed_kmh * 60.0 + buffer_min
    )::integer
$$;
"""

EXTENSION_SQL = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm') THEN
        CREATE EXTENSION IF NOT EXISTS pg_trgm;
    ELSE
        RAISE NOTICE 'pg_trgm is unavailable; the restaurant name index is skipped';
    END IF;
END
$$;
"""

TRIGRAM_INDEX_SQL = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
        CREATE INDEX IF NOT EXISTS ix_restaurants_name_trgm
            ON restaurants USING gin (name gin_trgm_ops);
    ELSE
        RAISE NOTICE 'pg_trgm is unavailable; the restaurant name index is skipped';
    END IF;
END
$$;
"""

USERS_SQL = """
CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text UNIQUE,
    password_hash text,
    source text NOT NULL DEFAULT 'signup',
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_users_source_domain CHECK (source IN ('signup', 'eval')),
    CONSTRAINT ck_users_source_eval_nulls
        CHECK ((source = 'eval') = (email IS NULL AND password_hash IS NULL)),
    CONSTRAINT ck_users_source_signup_fields
        CHECK ((source = 'signup') = (email IS NOT NULL AND password_hash IS NOT NULL))
)
"""

USER_PROFILES_SQL = """
CREATE TABLE user_profiles (
    user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    display_name text,
    phone text,
    diet text NOT NULL DEFAULT 'nonveg',
    allergens text[] NOT NULL DEFAULT '{}',
    default_budget_inr integer,
    address_line text,
    city text NOT NULL,
    lat double precision NOT NULL,
    lng double precision NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_user_profiles_diet
        CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    CONSTRAINT ck_user_profiles_budget CHECK (default_budget_inr > 0),
    CONSTRAINT ck_user_profiles_lat CHECK (lat BETWEEN -90 AND 90),
    CONSTRAINT ck_user_profiles_lng CHECK (lng BETWEEN -180 AND 180)
);

CREATE INDEX ix_user_profiles_city ON user_profiles (city)
"""

CITIES_TABLE_SQL = """
CREATE TABLE cities (
    name text PRIMARY KEY,
    lat double precision NOT NULL,
    lng double precision NOT NULL,
    avg_speed_kmh double precision NOT NULL DEFAULT 20.0
)
"""

RESTAURANTS_SQL = """
CREATE TABLE restaurants (
    id text PRIMARY KEY,
    name text NOT NULL,
    city text NOT NULL REFERENCES cities(name),
    cuisine text NOT NULL,
    description text NOT NULL DEFAULT '',
    lat double precision NOT NULL,
    lng double precision NOT NULL,
    rating numeric(2, 1) NOT NULL,
    open_hours text NOT NULL,
    open_time time,
    close_time time,
    crosses_midnight boolean NOT NULL DEFAULT false,
    is_open boolean NOT NULL,
    price_band smallint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_restaurants_id_format CHECK (id ~ '^R[0-9]{3}$'),
    CONSTRAINT ck_restaurants_lat CHECK (lat BETWEEN -90 AND 90),
    CONSTRAINT ck_restaurants_lng CHECK (lng BETWEEN -180 AND 180),
    CONSTRAINT ck_restaurants_rating CHECK (rating >= 0 AND rating <= 5),
    CONSTRAINT ck_restaurants_price_band CHECK (price_band BETWEEN 1 AND 4)
);

CREATE INDEX ix_restaurants_city_cuisine ON restaurants (city, cuisine);
CREATE INDEX ix_restaurants_open_rating ON restaurants (is_open, rating DESC)
"""

DISHES_SQL = """
CREATE TABLE dishes (
    id text PRIMARY KEY,
    restaurant_id text NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    name text NOT NULL,
    veg_type text NOT NULL,
    jain_friendly boolean NOT NULL,
    spice_level smallint NOT NULL,
    allergens text[] NOT NULL DEFAULT '{}',
    price_inr integer NOT NULL,
    prep_minutes smallint NOT NULL,
    rating numeric(2, 1) NOT NULL,
    is_available boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_dishes_id_format CHECK (id ~ '^D[0-9]{4}$'),
    CONSTRAINT ck_dishes_veg_type CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    CONSTRAINT ck_dishes_spice_level CHECK (spice_level BETWEEN 0 AND 5),
    CONSTRAINT ck_dishes_price CHECK (price_inr > 0),
    CONSTRAINT ck_dishes_prep_minutes CHECK (prep_minutes BETWEEN 0 AND 120),
    CONSTRAINT ck_dishes_rating CHECK (rating >= 0 AND rating <= 5)
);

CREATE INDEX ix_dishes_restaurant ON dishes (restaurant_id);
CREATE INDEX ix_dishes_price ON dishes (price_inr);
CREATE INDEX ix_dishes_diet_profile ON dishes (veg_type, jain_friendly, prep_minutes);
CREATE INDEX ix_dishes_allergens ON dishes USING gin (allergens)
"""

CARTS_SQL = """
CREATE TABLE carts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'active',
    restaurant_id text REFERENCES restaurants(id),
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_carts_status CHECK (status IN ('active', 'converted', 'abandoned'))
);

CREATE UNIQUE INDEX uq_carts_active_user ON carts (user_id) WHERE status = 'active'
"""

CART_ITEMS_SQL = """
CREATE TABLE cart_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cart_id uuid NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
    dish_id text NOT NULL REFERENCES dishes(id),
    quantity smallint NOT NULL,
    unit_price_inr integer NOT NULL,
    added_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_cart_items_cart_dish UNIQUE (cart_id, dish_id),
    CONSTRAINT ck_cart_items_quantity CHECK (quantity BETWEEN 1 AND 20),
    CONSTRAINT ck_cart_items_unit_price CHECK (unit_price_inr > 0)
);

CREATE INDEX ix_cart_items_cart ON cart_items (cart_id)
"""

CONFIRMATIONS_SQL = """
CREATE TABLE confirmations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cart_hash text NOT NULL,
    subtotal_inr integer NOT NULL,
    total_inr integer NOT NULL,
    over_budget_disclosed boolean NOT NULL DEFAULT false,
    items_snapshot jsonb NOT NULL,
    expires_at timestamptz NOT NULL,
    consumed boolean NOT NULL DEFAULT false,
    consumed_at timestamptz,
    order_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_confirmations_subtotal CHECK (subtotal_inr >= 0),
    CONSTRAINT ck_confirmations_total CHECK (total_inr >= 0)
);

CREATE INDEX ix_confirmations_live ON confirmations (user_id, expires_at) WHERE consumed = false
"""

ORDERS_SQL = """
CREATE TABLE orders (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    restaurant_id text NOT NULL REFERENCES restaurants(id),
    confirmation_id uuid NOT NULL REFERENCES confirmations(id),
    status text NOT NULL DEFAULT 'PLACED',
    placed_at timestamptz NOT NULL,
    scheduled_accept_at timestamptz NOT NULL,
    scheduled_prepare_at timestamptz NOT NULL,
    scheduled_out_for_delivery_at timestamptz NOT NULL,
    scheduled_delivered_at timestamptz NOT NULL,
    cancelled_at timestamptz,
    cancellation_reason text,
    subtotal_inr integer NOT NULL,
    delivery_fee_inr integer NOT NULL DEFAULT 0,
    total_inr integer NOT NULL,
    eta_minutes integer NOT NULL,
    promised_by timestamptz NOT NULL,
    travel_km double precision NOT NULL,
    delivery_lat double precision NOT NULL,
    delivery_lng double precision NOT NULL,
    delivery_address text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_orders_status
        CHECK (status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY',
                          'DELIVERED', 'CANCELLED')),
    CONSTRAINT ck_orders_subtotal CHECK (subtotal_inr >= 0),
    CONSTRAINT ck_orders_delivery_fee CHECK (delivery_fee_inr >= 0),
    CONSTRAINT ck_orders_total CHECK (total_inr >= 0),
    CONSTRAINT ck_orders_eta_minutes CHECK (eta_minutes >= 0),
    CONSTRAINT ck_orders_schedule_monotonic CHECK (
        placed_at <= scheduled_accept_at
        AND scheduled_accept_at <= scheduled_prepare_at
        AND scheduled_prepare_at <= scheduled_out_for_delivery_at
        AND scheduled_out_for_delivery_at <= scheduled_delivered_at
    ),
    CONSTRAINT ck_orders_terminal_consistency
        CHECK ((status = 'CANCELLED') = (cancelled_at IS NOT NULL))
);

CREATE INDEX ix_orders_user_placed ON orders (user_id, placed_at DESC);
CREATE INDEX ix_orders_user_status ON orders (user_id, status)
"""

ORDER_ITEMS_SQL = """
CREATE TABLE order_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id uuid NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id text NOT NULL REFERENCES dishes(id),
    name_snapshot text NOT NULL,
    veg_type_snapshot text NOT NULL,
    jain_friendly_snapshot boolean NOT NULL,
    allergens_snapshot text[] NOT NULL DEFAULT '{}',
    quantity smallint NOT NULL,
    unit_price_inr integer NOT NULL,
    line_total_inr integer NOT NULL,
    CONSTRAINT ck_order_items_veg
        CHECK (veg_type_snapshot IN ('veg', 'egg', 'nonveg')),
    CONSTRAINT ck_order_items_quantity CHECK (quantity BETWEEN 1 AND 20),
    CONSTRAINT ck_order_items_unit_price CHECK (unit_price_inr > 0),
    CONSTRAINT ck_order_items_line_total CHECK (line_total_inr > 0)
);

CREATE INDEX ix_order_items_order ON order_items (order_id)
"""

CONFIRMATION_ORDER_FK_SQL = """
ALTER TABLE confirmations
    ADD CONSTRAINT fk_confirmations_order
    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE SET NULL
"""

TABLES_IN_CREATION_ORDER: tuple[tuple[str, str], ...] = (
    ("cities", CITIES_TABLE_SQL),
    ("users", USERS_SQL),
    ("user_profiles", USER_PROFILES_SQL),
    ("restaurants", RESTAURANTS_SQL),
    ("dishes", DISHES_SQL),
    ("carts", CARTS_SQL),
    ("cart_items", CART_ITEMS_SQL),
    ("confirmations", CONFIRMATIONS_SQL),
    ("orders", ORDERS_SQL),
    ("order_items", ORDER_ITEMS_SQL),
)


def upgrade() -> None:
    # pg_trgm powers the fuzzy restaurant name search; gen_random_uuid needs no extension.
    op.execute(EXTENSION_SQL)
    op.execute(FUNCTIONS_SQL)
    for _name, sql in TABLES_IN_CREATION_ORDER:
        op.execute(sql)
    op.execute(TRIGRAM_INDEX_SQL)
    op.execute(CONFIRMATION_ORDER_FK_SQL)
    op.execute(CITIES_SQL)


def downgrade() -> None:
    # CASCADE resolves the circular confirmations <-> orders references in one statement.
    op.execute(
        "DROP TABLE IF EXISTS order_items, confirmations, orders, cart_items, carts, "
        "dishes, restaurants, user_profiles, users, cities CASCADE"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS twiggy_eta_minutes(integer, double precision, "
        "double precision, double precision, double precision, double precision, "
        "double precision)"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS haversine_km(double precision, double precision, "
        "double precision, double precision)"
    )
