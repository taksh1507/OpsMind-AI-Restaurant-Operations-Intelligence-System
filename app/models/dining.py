"""Customer-facing restaurant setup: public profile, hours, tables and menu extras.

All rows are scoped to one restaurant (``tenant_id``). Menu extras live beside
``menu_items`` so the existing menu, costing and analytics code is untouched.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text,
    TypeDecorator, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import BaseModel


class UTCDateTime(TypeDecorator):
    """Store UTC, always hand back timezone-aware values (SQLite drops the zone)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not allowed")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def tenant_fk(**kwargs):
    return mapped_column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, **kwargs)


class RestaurantProfile(BaseModel):
    __tablename__ = "restaurant_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(unique=True, index=True)
    # Visibility in the customer app is opt-in.
    is_published: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(Text, default="")
    cuisine: Mapped[str] = mapped_column(String(120), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    city: Mapped[str] = mapped_column(String(120), default="", index=True)
    phone: Mapped[str] = mapped_column(String(30), default="")
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")

    accepts_reservations: Mapped[bool] = mapped_column(Boolean, default=True)
    accepts_advance_orders: Mapped[bool] = mapped_column(Boolean, default=True)
    accepts_takeaway: Mapped[bool] = mapped_column(Boolean, default=True)

    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0.05"))
    packaging_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    reservation_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))

    reservation_slot_minutes: Mapped[int] = mapped_column(Integer, default=60)
    reservation_duration_minutes: Mapped[int] = mapped_column(Integer, default=60)
    turnover_buffer_minutes: Mapped[int] = mapped_column(Integer, default=15)
    min_advance_minutes: Mapped[int] = mapped_column(Integer, default=60)
    max_advance_days: Mapped[int] = mapped_column(Integer, default=30)
    max_reservations_per_slot: Mapped[int] = mapped_column(Integer, default=0)  # 0 = table limit only
    grace_minutes: Mapped[int] = mapped_column(Integer, default=20)
    hold_minutes: Mapped[int] = mapped_column(Integer, default=10)

    pickup_slot_minutes: Mapped[int] = mapped_column(Integer, default=15)
    max_orders_per_slot: Mapped[int] = mapped_column(Integer, default=8)
    max_concurrent_orders: Mapped[int] = mapped_column(Integer, default=15)
    extra_delay_minutes: Mapped[int] = mapped_column(Integer, default=0)
    ordering_paused_until: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)

    cancel_cutoff_hours: Mapped[int] = mapped_column(Integer, default=2)
    late_cancel_refund_percent: Mapped[int] = mapped_column(Integer, default=50)
    preparing_cancel_refund_percent: Mapped[int] = mapped_column(Integer, default=0)
    no_show_refund_percent: Mapped[int] = mapped_column(Integer, default=0)

    otp_ttl_minutes: Mapped[int] = mapped_column(Integer, default=120)
    otp_max_rotations: Mapped[int] = mapped_column(Integer, default=2)
    otp_cooldown_seconds: Mapped[int] = mapped_column(Integer, default=30)

    # Bumped to serialise bookings for one restaurant (see services.dining.locks).
    lock_version: Mapped[int] = mapped_column(Integer, default=0)


class OpeningHours(BaseModel):
    """One service period on a weekday. ``close_minute`` may pass midnight."""

    __tablename__ = "opening_hours"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    kind: Mapped[str] = mapped_column(String(10), default="dining")  # dining | kitchen
    weekday: Mapped[int] = mapped_column(Integer)  # Monday = 0
    name: Mapped[str] = mapped_column(String(40), default="")
    open_minute: Mapped[int] = mapped_column(Integer)
    close_minute: Mapped[int] = mapped_column(Integer)


class SpecialDay(BaseModel):
    """Holiday closure or one-off hours for a single date."""

    __tablename__ = "special_days"
    __table_args__ = (UniqueConstraint("tenant_id", "day", name="uq_special_day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    day: Mapped[date] = mapped_column(Date)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=True)
    open_minute: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    close_minute: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(120), default="")


class RestaurantTable(BaseModel):
    __tablename__ = "restaurant_tables"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_table_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    code: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(60), default="")
    seats: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(60), default="Main")
    is_outdoor: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    under_maintenance: Mapped[bool] = mapped_column(Boolean, default=False)
    online_bookable: Mapped[bool] = mapped_column(Boolean, default=True)
    duration_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    turnover_buffer_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class BlockedSlot(BaseModel):
    """Temporarily closed time window, for one table or the whole restaurant."""

    __tablename__ = "blocked_slots"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    table_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("restaurant_tables.id", ondelete="CASCADE"), nullable=True
    )
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    reason: Mapped[str] = mapped_column(String(120), default="")


class MenuItemDetail(BaseModel):
    """Customer-app fields for an existing menu item."""

    __tablename__ = "menu_item_details"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    menu_item_id: Mapped[int] = mapped_column(
        ForeignKey("menu_items.id", ondelete="CASCADE"), unique=True
    )
    image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    dietary: Mapped[list] = mapped_column(JSON, default=list)
    prep_minutes: Mapped[int] = mapped_column(Integer, default=15)
    allow_takeaway: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_dine_in: Mapped[bool] = mapped_column(Boolean, default=True)


class MenuItemOption(BaseModel):
    """A customisation or add-on. Options sharing ``group_name`` are alternatives."""

    __tablename__ = "menu_item_options"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    menu_item_id: Mapped[int] = mapped_column(
        ForeignKey("menu_items.id", ondelete="CASCADE"), index=True
    )
    group_name: Mapped[str] = mapped_column(String(60), default="Add-ons")
    name: Mapped[str] = mapped_column(String(80))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    single_choice: Mapped[bool] = mapped_column(Boolean, default=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)
