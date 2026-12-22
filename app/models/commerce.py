"""Customer accounts, bookings, app orders, payments and pickup verification.

A ``CustomerAccount`` is platform-wide (one login, many restaurants) and is
distinct from ``customers``, the per-restaurant profile used for analytics.
App orders enter the ``sales`` ledger only once they are fulfilled.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    JSON, Boolean, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import BaseModel
from .dining import UTCDateTime, tenant_fk


def customer_fk(**kwargs):
    return mapped_column(Integer, ForeignKey("customer_accounts.id", ondelete="CASCADE"), **kwargs)


def money(default="0"):
    return mapped_column(Numeric(10, 2), default=Decimal(default))


class CustomerAccount(BaseModel):
    __tablename__ = "customer_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(30), default="")
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)


class CustomerSession(BaseModel):
    __tablename__ = "customer_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = customer_fk(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)


class CustomerCode(BaseModel):
    """Emailed one-time code for verification or password reset (hash only)."""

    __tablename__ = "customer_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = customer_fk(index=True)
    purpose: Mapped[str] = mapped_column(String(10))  # verify | reset
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class Reservation(BaseModel):
    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    # Null for walk-ins seated by staff.
    customer_id: Mapped[Optional[int]] = customer_fk(index=True, nullable=True)
    reference: Mapped[str] = mapped_column(String(12), unique=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("restaurant_tables.id"), index=True)
    guest_name: Mapped[str] = mapped_column(String(80), default="")
    guests: Mapped[int] = mapped_column(Integer)
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    blocked_until: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(20), default="pending_payment", index=True)
    fee: Mapped[Decimal] = money()
    notes: Mapped[str] = mapped_column(String(300), default="")
    hold_expires_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    checked_in_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    seated_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    cancel_reason: Mapped[str] = mapped_column(String(200), default="")


class AppOrder(BaseModel):
    __tablename__ = "app_orders"
    __table_args__ = (UniqueConstraint("customer_id", "idempotency_key", name="uq_order_idempotency"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    customer_id: Mapped[int] = customer_fk(index=True)
    number: Mapped[str] = mapped_column(String(12), unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(64))
    order_type: Mapped[str] = mapped_column(String(10))  # takeaway | dine_in
    status: Mapped[str] = mapped_column(String(20), default="pending_payment", index=True)
    reservation_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("reservations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    pickup_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)  # or arrival time
    prep_start_at: Mapped[datetime] = mapped_column(UTCDateTime)
    prep_minutes: Mapped[int] = mapped_column(Integer)
    delay_minutes: Mapped[int] = mapped_column(Integer, default=0)
    delay_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    subtotal: Mapped[Decimal] = money()
    tax: Mapped[Decimal] = money()
    fees: Mapped[Decimal] = money()
    total: Mapped[Decimal] = money()
    notes: Mapped[str] = mapped_column(String(300), default="")
    hold_expires_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    preparing_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    ready_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    cancel_reason: Mapped[str] = mapped_column(String(200), default="")
    sale_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("sales.id", ondelete="SET NULL"), nullable=True
    )
    # Pickup verification counters, cumulative across code rotations.
    otp_failures: Mapped[int] = mapped_column(Integer, default=0)
    otp_rotations: Mapped[int] = mapped_column(Integer, default=0)
    otp_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    otp_cooldown_until: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)

    items = relationship("AppOrderItem", cascade="all, delete-orphan", lazy="selectin", order_by="AppOrderItem.id")
    events = relationship("AppOrderEvent", cascade="all, delete-orphan", lazy="selectin", order_by="AppOrderEvent.id")


class AppOrderItem(BaseModel):
    """Name and price are snapshots taken by the server at checkout."""

    __tablename__ = "app_order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("app_orders.id", ondelete="CASCADE"), index=True)
    menu_item_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = money()
    options: Mapped[list] = mapped_column(JSON, default=list)
    instructions: Mapped[str] = mapped_column(String(200), default="")


class AppOrderEvent(BaseModel):
    __tablename__ = "app_order_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("app_orders.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    staff_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime)


class Payment(BaseModel):
    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("customer_id", "idempotency_key", name="uq_payment_idempotency"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    customer_id: Mapped[int] = customer_fk(index=True)
    order_id: Mapped[Optional[int]] = mapped_column(ForeignKey("app_orders.id"), nullable=True, index=True)
    reservation_id: Mapped[Optional[int]] = mapped_column(ForeignKey("reservations.id"), nullable=True, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(64))
    amount: Mapped[Decimal] = money()
    reservation_amount: Mapped[Decimal] = money()  # portion that is the table fee
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    provider: Mapped[str] = mapped_column(String(12))
    provider_ref: Mapped[str] = mapped_column(String(80), unique=True)
    provider_payment_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    checkout_url: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="created", index=True)
    receipt_number: Mapped[Optional[str]] = mapped_column(String(24), nullable=True, unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    paid_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    failure_reason: Mapped[str] = mapped_column(String(200), default="")


class PaymentEvent(BaseModel):
    """Processed webhook ids, so a redelivery changes nothing."""

    __tablename__ = "payment_events"
    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_payment_event"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(12))
    event_id: Mapped[str] = mapped_column(String(100))
    event_type: Mapped[str] = mapped_column(String(60))


class Refund(BaseModel):
    __tablename__ = "refunds"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), index=True)
    # One refund per business reason per payment.
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True)
    provider_payment_id: Mapped[str] = mapped_column(String(80))
    amount: Mapped[Decimal] = money()
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    provider_refund_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    processed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)


class PickupSession(BaseModel):
    """One pickup code. The code is stored encrypted (for its owner) and MACed."""

    __tablename__ = "pickup_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("app_orders.id", ondelete="CASCADE"), index=True)
    customer_id: Mapped[int] = customer_fk(index=True)
    code_encrypted: Mapped[str] = mapped_column(Text)
    code_mac: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="active")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    consumed_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class PickupAttempt(BaseModel):
    __tablename__ = "pickup_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("app_orders.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("pickup_sessions.id", ondelete="CASCADE"))
    staff_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    succeeded: Mapped[bool] = mapped_column(Boolean)
    at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class Notification(BaseModel):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = customer_fk(index=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String(300))
    dedupe_key: Mapped[str] = mapped_column(String(120), unique=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    read_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    push_status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    push_attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)


class PushToken(BaseModel):
    __tablename__ = "push_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = customer_fk(index=True)
    token: Mapped[str] = mapped_column(String(200), unique=True)


class AuditLog(BaseModel):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = tenant_fk(index=True)
    actor_type: Mapped[str] = mapped_column(String(10))  # staff | customer | system
    actor_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
