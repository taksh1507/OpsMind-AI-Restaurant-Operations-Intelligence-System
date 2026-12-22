"""Server-side pricing and booking creation. Client prices are never read."""

import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    AppOrder, AppOrderItem, Category, CustomerAccount, MenuItem, MenuItemDetail,
    MenuItemOption, Payment, Reservation,
)
from . import availability, billing
from .common import get_profile, money, now, require_aware, tenant_lock

MAX_OPEN_HOLDS = 3
MAX_UPCOMING_FREE = 5


class CartLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    menu_item_id: int
    quantity: int = Field(ge=1, le=50)
    option_ids: list[int] = Field(default_factory=list, max_length=20)
    instructions: str = Field(default="", max_length=200)


class BookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["reservation", "dine_in", "takeaway"]
    items: list[CartLine] = Field(default_factory=list, max_length=50)
    starts_at: Optional[datetime] = None  # arrival, or pickup (omit for ASAP)
    guests: Optional[int] = Field(default=None, ge=1, le=100)
    section: Optional[str] = Field(default=None, max_length=60)
    notes: str = Field(default="", max_length=300)
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


def _reference(prefix: str) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return prefix + "".join(secrets.choice(alphabet) for _ in range(7))


async def price_cart(db: AsyncSession, profile, lines: list[CartLine], kind: str) -> dict:
    if not lines:
        raise HTTPException(422, "Add at least one menu item")
    ids = {line.menu_item_id for line in lines}
    rows = (await db.execute(
        select(MenuItem, MenuItemDetail)
        .join(Category, Category.id == MenuItem.category_id)
        .outerjoin(MenuItemDetail, MenuItemDetail.menu_item_id == MenuItem.id)
        .where(
            MenuItem.id.in_(ids), MenuItem.tenant_id == profile.tenant_id,
            MenuItem.is_available.is_(True), Category.is_active.is_(True),
        )
        .execution_options(populate_existing=True)
    )).all()
    items = {item.id: (item, detail) for item, detail in rows}
    options = {
        o.id: o for o in (await db.scalars(select(MenuItemOption).where(
            MenuItemOption.menu_item_id.in_(ids), MenuItemOption.tenant_id == profile.tenant_id,
            MenuItemOption.is_available.is_(True),
        ).execution_options(populate_existing=True))).all()
    }
    priced, prep_times, subtotal, quantity = [], [], Decimal("0"), 0
    for line in lines:
        if line.menu_item_id not in items:
            raise HTTPException(409, "An item in your cart is no longer available")
        item, detail = items[line.menu_item_id]
        allowed = detail is None or (detail.allow_takeaway if kind == "takeaway" else detail.allow_dine_in)
        if not allowed:
            raise HTTPException(409, f"{item.name} is not available for this order type")
        chosen, groups = [], set()
        for option_id in line.option_ids:
            option = options.get(option_id)
            if option is None or option.menu_item_id != item.id:
                raise HTTPException(409, f"A customisation for {item.name} is no longer available")
            if option.single_choice and option.group_name in groups:
                raise HTTPException(422, f"Choose only one {option.group_name} for {item.name}")
            groups.add(option.group_name)
            chosen.append(option)
        if len({o.id for o in chosen}) != len(chosen):
            raise HTTPException(422, "Duplicate customisation")
        unit = money(item.price + sum((o.price for o in chosen), Decimal("0")))
        subtotal += unit * line.quantity
        quantity += line.quantity
        prep_times.append(detail.prep_minutes if detail else 15)
        priced.append({
            "menu_item_id": item.id, "name": item.name, "quantity": line.quantity, "unit_price": unit,
            "options": [{"id": o.id, "name": o.name, "price": str(o.price)} for o in chosen],
            "instructions": line.instructions.strip(),
        })
    return {"lines": priced, "subtotal": money(subtotal), "prep_times": prep_times, "quantity": quantity}


def cancellation_policy(profile) -> str:
    return (
        f"Full refund if cancelled at least {profile.cancel_cutoff_hours} hour(s) before your booking; "
        f"{profile.late_cancel_refund_percent}% after that; "
        f"{profile.preparing_cancel_refund_percent}% once food preparation has started; "
        f"{profile.no_show_refund_percent}% if you do not arrive. "
        "Full refund if the restaurant cancels."
    )


async def quote(db: AsyncSession, tenant_id: int, request: BookingRequest) -> dict:
    """Price a booking without holding anything."""
    profile = await get_profile(db, tenant_id, published=True)
    enabled = {
        "reservation": profile.accepts_reservations,
        "dine_in": profile.accepts_advance_orders,
        "takeaway": profile.accepts_takeaway,
    }[request.kind]
    if not enabled:
        raise HTTPException(409, "This restaurant does not offer that ordering method")
    cart = None
    if request.kind != "reservation":
        cart = await price_cart(db, profile, request.items, request.kind)
    elif request.items:
        raise HTTPException(422, "A table-only booking cannot contain food; choose dine-in ordering")
    subtotal = cart["subtotal"] if cart else Decimal("0")
    tax = money(subtotal * profile.tax_rate)
    packaging = money(profile.packaging_fee) if request.kind == "takeaway" else Decimal("0.00")
    table_fee = money(profile.reservation_fee) if request.kind != "takeaway" else Decimal("0.00")
    prep = None
    if cart:
        prep = await availability.estimate_prep_minutes(db, profile, cart["prep_times"], cart["quantity"])
    return {
        "profile": profile, "cart": cart, "prep_minutes": prep,
        "currency": settings.payment_currency,
        "subtotal": subtotal, "tax": tax, "packaging_fee": packaging, "reservation_fee": table_fee,
        "discount": Decimal("0.00"), "total": money(subtotal + tax + packaging + table_fee),
        "cancellation_policy": cancellation_policy(profile),
    }


async def _existing(db, customer_id: int, key: str):
    """A repeated submit returns the first booking instead of making another."""
    payment = await db.scalar(select(Payment).where(
        Payment.customer_id == customer_id, Payment.idempotency_key == key
    ).execution_options(populate_existing=True))
    return payment


async def _assert_hold_limit(db, customer_id: int):
    holds = await db.scalar(select(func.count(Payment.id)).where(
        Payment.customer_id == customer_id, Payment.status == "created", Payment.expires_at > now()
    ))
    if holds >= MAX_OPEN_HOLDS:
        raise HTTPException(409, "Finish or cancel your pending payments first")
    upcoming = await db.scalar(select(func.count(Reservation.id)).where(
        Reservation.customer_id == customer_id, Reservation.status == "confirmed",
        Reservation.fee == 0, Reservation.starts_at > now(),
    ))
    if upcoming >= MAX_UPCOMING_FREE:
        raise HTTPException(409, "You have too many upcoming bookings")


async def _hold_table(db, profile, customer, request) -> Reservation:
    if request.guests is None or request.starts_at is None:
        raise HTTPException(422, "Guests and arrival time are required")
    start = require_aware(request.starts_at)
    availability.check_window(profile, start)
    await availability.assert_slot(db, profile, start)
    mine = await db.scalar(
        availability.blocking_reservations(profile.tenant_id).where(
            Reservation.customer_id == customer.id, Reservation.starts_at == start
        ).limit(1)
    )
    if mine is not None:
        raise HTTPException(409, "You already have a booking at that time")
    tables = await availability.free_tables(db, profile, start, request.guests)
    if request.section:
        tables = [t for t in tables if t.section == request.section]
    if not tables:
        raise HTTPException(409, "No suitable table is free at that time")
    table = tables[0]
    end, blocked_until = availability.table_window(profile, table, start)
    reservation = Reservation(
        tenant_id=profile.tenant_id, customer_id=customer.id, reference=_reference("R"),
        table_id=table.id, guest_name=customer.name, guests=request.guests, starts_at=start,
        ends_at=end, blocked_until=blocked_until, status="pending_payment",
        notes=request.notes.strip(), hold_expires_at=billing.hold_deadline(profile),
    )
    db.add(reservation)
    await db.flush()
    return reservation


def _round_up(moment: datetime, minutes: int = 5) -> datetime:
    step = minutes * 60
    return datetime.fromtimestamp(-(-moment.timestamp() // step) * step, tz=timezone.utc)


async def create_booking(db: AsyncSession, customer: CustomerAccount, tenant_id: int, request: BookingRequest):
    """Hold capacity and open a payment. Returns ``(order, reservation, payment)``."""
    customer_id = customer.id
    key = request.idempotency_key
    await get_profile(db, tenant_id, published=True)
    async with tenant_lock(db, tenant_id):
        payment = await _existing(db, customer_id, key)
        order_id, reservation_id = (payment.order_id, payment.reservation_id) if payment else (None, None)
        if payment is None:
            order = reservation = None
            customer = await billing.fresh(db, CustomerAccount, customer_id)
            priced = await quote(db, tenant_id, request)
            profile = priced["profile"]
            await _assert_hold_limit(db, customer_id)
            if request.kind != "takeaway":
                reservation = await _hold_table(db, profile, customer, request)
                reservation.fee = priced["reservation_fee"]
            if request.kind != "reservation":
                order = await _hold_order(db, profile, customer_id, request, priced, reservation)
            total = priced["total"]
            payment = Payment(
                tenant_id=tenant_id, customer_id=customer_id, amount=total,
                reservation_amount=priced["reservation_fee"], currency=priced["currency"],
                provider=settings.payment_provider if total > 0 else "none",
                order_id=order.id if order else None,
                reservation_id=reservation.id if reservation else None,
                idempotency_key=key, provider_ref="pending-" + secrets.token_hex(16), checkout_url="",
                expires_at=billing.hold_deadline(profile),
            )
            db.add(payment)
            await db.flush()
            if total == 0:
                # Only a table with no configured charge can be free.
                payment.status = "not_required"
                await billing.confirm(db, payment)
            order_id, reservation_id = payment.order_id, payment.reservation_id
        await db.commit()
    if payment.status == "created" and not payment.checkout_url:
        payment = await billing.start_payment(db, payment)
    order = await billing.fresh(db, AppOrder, order_id)
    reservation = await billing.fresh(db, Reservation, reservation_id)
    return order, reservation, payment


async def _hold_order(db, profile, customer_id, request, priced, reservation) -> AppOrder:
    prep = priced["prep_minutes"]
    if reservation is not None:
        pickup_at = reservation.starts_at
        if pickup_at < now() + timedelta(minutes=prep):
            raise HTTPException(409, f"This order needs about {prep} minutes. Choose a later time.")
    elif request.starts_at is None:
        pickup_at = _round_up(now() + timedelta(minutes=prep))
    else:
        pickup_at = require_aware(request.starts_at)
        if pickup_at < now() + timedelta(minutes=prep - 1):
            raise HTTPException(409, f"The earliest pickup is in about {prep} minutes")
        if pickup_at > now() + timedelta(days=profile.max_advance_days):
            raise HTTPException(409, f"Orders open {profile.max_advance_days} days in advance")
    await availability.assert_kitchen_open(db, profile, pickup_at)
    prep_start = pickup_at - timedelta(minutes=prep)
    await availability.assert_pickup_capacity(db, profile, pickup_at, prep_start)
    cart = priced["cart"]
    order = AppOrder(
        tenant_id=profile.tenant_id, customer_id=customer_id, number=_reference("O"),
        idempotency_key=request.idempotency_key,
        order_type="dine_in" if reservation is not None else "takeaway",
        status="pending_payment", reservation_id=reservation.id if reservation else None,
        pickup_at=pickup_at, prep_start_at=prep_start, prep_minutes=prep,
        subtotal=priced["subtotal"], tax=priced["tax"],
        fees=priced["packaging_fee"] + priced["reservation_fee"], total=priced["total"],
        notes=request.notes.strip(), hold_expires_at=billing.hold_deadline(profile),
        items=[AppOrderItem(**line) for line in cart["lines"]],
    )
    db.add(order)
    await db.flush()
    billing.add_event(db, order, "placed")
    await db.flush()
    return order
