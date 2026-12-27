"""SQLAlchemy models mirroring the DDL in alembic/versions/0001_initial.py.

Why: the constraints (diet domain, quantity bounds, one active cart per user,
monotonic order schedule) live in the database so no code path can skip them.
Models are column only, with no relationships, so no query triggers implicit
IO inside async sessions.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

NOW = text("now()")
EMPTY_TEXT_ARRAY = text("'{}'::text[]")
NEW_UUID = text("gen_random_uuid()")


class User(Base):
    """Account row; eval users carry no credentials by contract."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("source IN ('signup', 'eval')", name="ck_users_source_domain"),
        CheckConstraint(
            "(source = 'eval') = (email IS NULL AND password_hash IS NULL)",
            name="ck_users_source_eval_nulls",
        ),
        CheckConstraint(
            "(source = 'signup') = (email IS NOT NULL AND password_hash IS NOT NULL)",
            name="ck_users_source_signup_fields",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID
    )
    email: Mapped[str | None] = mapped_column(Text, unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'signup'"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )


class UserProfile(Base):
    """Per user ordering preferences; row is created together with the account."""

    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name="ck_user_profiles_diet"
        ),
        CheckConstraint("default_budget_inr > 0", name="ck_user_profiles_budget"),
        CheckConstraint("lat BETWEEN -90 AND 90", name="ck_user_profiles_lat"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="ck_user_profiles_lng"),
        Index("ix_user_profiles_city", "city"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    display_name: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    diet: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'nonveg'"))
    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=EMPTY_TEXT_ARRAY
    )
    default_budget_inr: Mapped[int | None] = mapped_column(Integer)
    address_line: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )


class City(Base):
    """City centre coordinates and default travel speed for ETA computation."""

    __tablename__ = "cities"

    name: Mapped[str] = mapped_column(Text, primary_key=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    avg_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("20.0"))


class Restaurant(Base):
    """Restaurant row; description is stored verbatim and never treated as instructions."""

    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("id ~ '^R[0-9]{3}$'", name="ck_restaurants_id_format"),
        CheckConstraint("lat BETWEEN -90 AND 90", name="ck_restaurants_lat"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="ck_restaurants_lng"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="ck_restaurants_rating"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="ck_restaurants_price_band"),
        Index("ix_restaurants_city_cuisine", "city", "cuisine"),
        Index("ix_restaurants_open_rating", "is_open", text("rating DESC")),
        Index(
            "ix_restaurants_name_trgm",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str] = mapped_column(Text, ForeignKey("cities.name"), nullable=False)
    cuisine: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[float] = mapped_column(Numeric(2, 1), nullable=False)
    open_hours: Mapped[str] = mapped_column(Text, nullable=False)
    open_time: Mapped[dt.time | None] = mapped_column(Time)
    close_time: Mapped[dt.time | None] = mapped_column(Time)
    crosses_midnight: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False)
    price_band: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )


class Dish(Base):
    """Menu item; allergens drive the guardrails, so the array is indexed for overlap lookups."""

    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("id ~ '^D[0-9]{4}$'", name="ck_dishes_id_format"),
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_dishes_spice_level"),
        CheckConstraint("price_inr > 0", name="ck_dishes_price"),
        CheckConstraint("prep_minutes BETWEEN 0 AND 120", name="ck_dishes_prep_minutes"),
        CheckConstraint("rating >= 0 AND rating <= 5", name="ck_dishes_rating"),
        Index("ix_dishes_restaurant", "restaurant_id"),
        Index("ix_dishes_price", "price_inr"),
        Index("ix_dishes_diet_profile", "veg_type", "jain_friendly", "prep_minutes"),
        Index("ix_dishes_allergens", "allergens", postgresql_using="gin"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(
        Text, ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    veg_type: Mapped[str] = mapped_column(Text, nullable=False)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    spice_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=EMPTY_TEXT_ARRAY
    )
    price_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rating: Mapped[float] = mapped_column(Numeric(2, 1), nullable=False)
    is_available: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )


class Cart(Base):
    """One row per cart; the partial unique index keeps at most one active cart per user."""

    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'converted', 'abandoned')", name="ck_carts_status"),
        Index(
            "uq_carts_active_user",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'active'"))
    restaurant_id: Mapped[str | None] = mapped_column(Text, ForeignKey("restaurants.id"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )


class CartItem(Base):
    """A cart line; unit_price_inr snapshots the price at the time of adding."""

    __tablename__ = "cart_items"
    __table_args__ = (
        UniqueConstraint("cart_id", "dish_id", name="uq_cart_items_cart_dish"),
        CheckConstraint("quantity BETWEEN 1 AND 20", name="ck_cart_items_quantity"),
        CheckConstraint("unit_price_inr > 0", name="ck_cart_items_unit_price"),
        Index("ix_cart_items_cart", "cart_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID
    )
    cart_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("carts.id", ondelete="CASCADE"), nullable=False
    )
    dish_id: Mapped[str] = mapped_column(Text, ForeignKey("dishes.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    unit_price_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    added_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )


class Confirmation(Base):
    """Single use capability token minted by preview_order and consumed by place_order."""

    __tablename__ = "confirmations"
    __table_args__ = (
        CheckConstraint("subtotal_inr >= 0", name="ck_confirmations_subtotal"),
        CheckConstraint("total_inr >= 0", name="ck_confirmations_total"),
        Index(
            "ix_confirmations_live",
            "user_id",
            "expires_at",
            postgresql_where=text("consumed = false"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    cart_hash: Mapped[str] = mapped_column(Text, nullable=False)
    subtotal_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    total_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    over_budget_disclosed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    items_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    consumed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL", use_alter=True)
    )
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )


class Order(Base):
    """Placed order with a stored schedule; current status is derived from elapsed time."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', "
            "'DELIVERED', 'CANCELLED')",
            name="ck_orders_status",
        ),
        CheckConstraint("subtotal_inr >= 0", name="ck_orders_subtotal"),
        CheckConstraint("delivery_fee_inr >= 0", name="ck_orders_delivery_fee"),
        CheckConstraint("total_inr >= 0", name="ck_orders_total"),
        CheckConstraint("eta_minutes >= 0", name="ck_orders_eta_minutes"),
        CheckConstraint(
            "placed_at <= scheduled_accept_at"
            " AND scheduled_accept_at <= scheduled_prepare_at"
            " AND scheduled_prepare_at <= scheduled_out_for_delivery_at"
            " AND scheduled_out_for_delivery_at <= scheduled_delivered_at",
            name="ck_orders_schedule_monotonic",
        ),
        CheckConstraint(
            "(status = 'CANCELLED') = (cancelled_at IS NOT NULL)",
            name="ck_orders_terminal_consistency",
        ),
        Index("ix_orders_user_placed", "user_id", text("placed_at DESC")),
        Index("ix_orders_user_status", "user_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    restaurant_id: Mapped[str] = mapped_column(Text, ForeignKey("restaurants.id"), nullable=False)
    confirmation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("confirmations.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'PLACED'"))
    placed_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scheduled_accept_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    scheduled_prepare_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    scheduled_out_for_delivery_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    scheduled_delivered_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    cancelled_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    subtotal_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    delivery_fee_inr: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    total_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    promised_by: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    travel_km: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_lat: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_lng: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=NOW
    )


class OrderItem(Base):
    """Order line with name, diet and allergen snapshots so history never changes."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("veg_type_snapshot IN ('veg', 'egg', 'nonveg')", name="ck_order_items_veg"),
        CheckConstraint("quantity BETWEEN 1 AND 20", name="ck_order_items_quantity"),
        CheckConstraint("unit_price_inr > 0", name="ck_order_items_unit_price"),
        CheckConstraint("line_total_inr > 0", name="ck_order_items_line_total"),
        Index("ix_order_items_order", "order_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=NEW_UUID
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    dish_id: Mapped[str] = mapped_column(Text, ForeignKey("dishes.id"), nullable=False)
    name_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    veg_type_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    jain_friendly_snapshot: Mapped[bool] = mapped_column(Boolean, nullable=False)
    allergens_snapshot: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=EMPTY_TEXT_ARRAY
    )
    quantity: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    unit_price_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_inr: Mapped[int] = mapped_column(Integer, nullable=False)


class LlmDailyCall(Base):
    """Provider requests counted per UTC day, for the free-tier usage meter.

    Why a table: the meter must survive a server restart, so the count lives in
    the database instead of process memory. One row per UTC day; the provider's
    own reset timezone is not pinned, so the day boundary is ours (UTC) and the
    health answer presents the count as this deployment's own tally.
    """

    __tablename__ = "llm_daily_calls"

    day: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    calls: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
