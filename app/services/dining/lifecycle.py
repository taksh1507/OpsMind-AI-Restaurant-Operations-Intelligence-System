"""Order and reservation state machines, cancellation and fulfilment."""

from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AppOrder, Customer, CustomerAccount, PaymentMethod, Reservation, Sale, SaleItem, User,
)
from app.models.user import UserRole
from . import billing, pickup
from .common import audit, get_profile, money, notify, now, restaurant_name, tenant_lock

KITCHEN_ROLES = (UserRole.OWNER, UserRole.MANAGER, UserRole.CHEF)
FRONT_ROLES = (UserRole.OWNER, UserRole.MANAGER, UserRole.STAFF)
MANAGER_ROLES = (UserRole.OWNER, UserRole.MANAGER)
EARLY_START = timedelta(minutes=10)

# action -> (from statuses, to status, roles)
ORDER_ACTIONS = {
    "start": (("confirmed",), "preparing", KITCHEN_ROLES),
    "ready": (("preparing",), "ready", KITCHEN_ROLES),
    "serve": (("ready",), "completed", FRONT_ROLES),
    "cancel": (("confirmed", "preparing", "ready"), "cancelled", MANAGER_ROLES),
    "not_collected": (("ready",), "cancelled", MANAGER_ROLES),
}
RESERVATION_ACTIONS = {
    "check_in": (("confirmed",), "checked_in", FRONT_ROLES),
    "seat": (("confirmed", "checked_in"), "seated", FRONT_ROLES),
    "complete": (("seated",), "completed", FRONT_ROLES),
    "no_show": (("confirmed",), "no_show", FRONT_ROLES),
    "cancel": (("confirmed", "checked_in"), "cancelled", MANAGER_ROLES),
}


def _allow(actions, action, status, role):
    if action not in actions:
        raise HTTPException(422, "Unknown action")
    sources, target, roles = actions[action]
    if role not in roles:
        raise HTTPException(403, "Your role cannot perform this action")
    if status not in sources:
        raise HTTPException(409, f"Status is {status}; '{action}' is not allowed")
    return target


async def _scoped(db, model, tenant_id, key):
    row = await db.scalar(
        select(model).where(model.id == key, model.tenant_id == tenant_id)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(404, "Not found")
    return row


async def complete_order(db: AsyncSession, order: AppOrder, staff_id: int) -> None:
    """Fulfilment: close the order and enter it in the sales ledger once."""
    order.status, order.completed_at = "completed", now()
    billing.add_event(db, order, "completed", staff_id)
    account = await db.get(CustomerAccount, order.customer_id)
    profile_row = await db.scalar(select(Customer).where(
        Customer.tenant_id == order.tenant_id, Customer.email == account.email
    ).execution_options(populate_existing=True))
    if profile_row is None:
        profile_row = Customer(
            tenant_id=order.tenant_id, email=account.email, name=account.name,
            total_spent_inr=0, visit_count=0, preferences=dict(account.preferences or {}),
        )
        db.add(profile_row)
        await db.flush()
    spent = order.subtotal + order.tax
    profile_row.visit_count += 1
    profile_row.total_spent_inr = Decimal(str(profile_row.total_spent_inr)) + spent
    sale = Sale(
        tenant_id=order.tenant_id, customer_id=profile_row.id, total_amount=order.subtotal,
        tax_amount=order.tax, payment_method=PaymentMethod.DIGITAL_WALLET, timestamp=now(),
        order_type=order.order_type, order_status="completed", customer_name=account.name[:80],
        sale_items=[
            SaleItem(
                tenant_id=order.tenant_id, menu_item_id=i.menu_item_id,
                quantity=i.quantity, unit_price_at_sale=i.unit_price,
            ) for i in order.items
        ],
    )
    db.add(sale)
    await db.flush()
    order.sale_id = sale.id
    served = order.order_type == "dine_in"
    await notify(
        db, customer_id=order.customer_id, tenant_id=order.tenant_id,
        kind="served" if served else "picked_up",
        title="Order served" if served else "Order picked up",
        body=f"Order {order.number} is complete. Thank you!",
        key=f"completed:{order.id}", order_id=order.id,
    )


async def _refund_percent(profile, order, reservation, cause: str) -> int:
    if cause == "restaurant":
        return 100
    if cause == "no_show":
        return profile.no_show_refund_percent
    if order is not None and order.status in ("preparing", "ready"):
        return profile.preparing_cancel_refund_percent
    due = reservation.starts_at if reservation is not None else order.pickup_at
    if due - now() >= timedelta(hours=profile.cancel_cutoff_hours):
        return 100
    return profile.late_cancel_refund_percent


async def cancel_booking(db, order, reservation, *, cause: str, reason: str, actor_type: str, actor_id):
    """Cancel an order and/or its table together and queue the refund. Caller holds the lock.

    ``cause`` is ``customer``, ``restaurant`` or ``no_show``.
    """
    tenant_id = (order or reservation).tenant_id
    profile = await get_profile(db, tenant_id)
    payment = await billing.payment_for(
        db, order_id=order.id if order else None, reservation_id=reservation.id if reservation else None
    )
    percent = await _refund_percent(profile, order, reservation, cause)
    if order is not None and order.status not in ("completed", "cancelled", "expired"):
        order.status, order.cancelled_at, order.cancel_reason = "cancelled", now(), reason[:200]
        billing.add_event(db, order, "cancelled", actor_id if actor_type == "staff" else None)
        session = await pickup.active_session(db, order.id)
        if session is not None:
            session.status = "invalidated"
    if reservation is not None and reservation.status not in ("completed", "cancelled", "expired"):
        reservation.status = "no_show" if cause == "no_show" else "cancelled"
        reservation.cancelled_at, reservation.cancel_reason = now(), reason[:200]
    await db.flush()
    refund_amount = Decimal("0")
    if payment is not None:
        if payment.status == "created":
            payment.status = "expired"
        elif payment.status == "paid":
            refund_amount = money(payment.amount * percent / 100)
            await billing.queue_refund(db, payment, refund_amount, reason or "Cancelled")
    audit(db, tenant_id, actor_type, actor_id, f"booking_{cause}_cancel",
          "order" if order else "reservation", (order or reservation).id, refund=str(refund_amount))
    target = order or reservation
    customer_id = target.customer_id
    label = f"order {order.number}" if order else f"booking {reservation.reference}"
    await notify(
        db, customer_id=customer_id, tenant_id=tenant_id, kind="cancelled", title="Booking cancelled",
        body=f"{await restaurant_name(db, tenant_id)}: {label} was cancelled.",
        key=f"cancelled:{'o' if order else 'r'}{target.id}",
    )
    return refund_amount


async def customer_cancel(db: AsyncSession, customer_id: int, *, order_id=None, reservation_id=None):
    model, key = (AppOrder, order_id) if order_id else (Reservation, reservation_id)
    row = await db.scalar(select(model).where(model.id == key, model.customer_id == customer_id))
    if row is None:
        raise HTTPException(404, "Not found")
    tenant_id = row.tenant_id
    async with tenant_lock(db, tenant_id):
        order, reservation = await _pair(db, order_id, reservation_id)
        if order is not None and order.status not in ("pending_payment", "confirmed", "preparing"):
            raise HTTPException(409, "This order can no longer be cancelled")
        if reservation is not None and reservation.status not in ("pending_payment", "confirmed"):
            raise HTTPException(409, "This booking can no longer be cancelled")
        amount = await cancel_booking(
            db, order, reservation, cause="customer", reason="Cancelled by customer",
            actor_type="customer", actor_id=customer_id,
        )
        await db.commit()
    await billing.process_refunds(db, tenant_id)
    return amount


async def _pair(db, order_id=None, reservation_id=None):
    """An advance order and its table are one booking."""
    order = await billing.fresh(db, AppOrder, order_id)
    if order is None and reservation_id is not None:
        order = await db.scalar(
            select(AppOrder).where(AppOrder.reservation_id == reservation_id)
            .execution_options(populate_existing=True)
        )
    reservation_id = reservation_id or (order.reservation_id if order else None)
    return order, await billing.fresh(db, Reservation, reservation_id)


async def order_action(db: AsyncSession, staff: User, order_id: int, action: str, reason: str = ""):
    staff_id, role, tenant_id = staff.id, staff.role, staff.tenant_id
    await _scoped(db, AppOrder, tenant_id, order_id)
    async with tenant_lock(db, tenant_id):
        order = await _scoped(db, AppOrder, tenant_id, order_id)
        target = _allow(ORDER_ACTIONS, action, order.status, role)
        reservation = await billing.fresh(db, Reservation, order.reservation_id)
        if action in ("cancel", "not_collected"):
            if action == "cancel" and not reason.strip():
                raise HTTPException(422, "Give a reason for cancelling")
            await cancel_booking(
                db, order, reservation, cause="restaurant" if action == "cancel" else "no_show",
                reason=reason.strip() or "Not collected", actor_type="staff", actor_id=staff_id,
            )
        elif action == "serve":
            if order.order_type != "dine_in":
                raise HTTPException(409, "Takeaway orders are completed only by verifying the customer's code")
            if reservation is None or reservation.status not in ("checked_in", "seated"):
                raise HTTPException(409, "Check the guest in before serving")
            await complete_order(db, order, staff_id)
        else:
            arrived = reservation is not None and reservation.status in ("checked_in", "seated")
            if action == "start" and not arrived and now() < order.prep_start_at - EARLY_START:
                raise HTTPException(409, "Too early to start this scheduled order")
            order.status = target
            billing.add_event(db, order, target, staff_id)
            await _kitchen_progress(db, order, target)
        audit(db, tenant_id, "staff", staff_id, f"order_{action}", "order", order.id)
        await db.commit()
    await billing.process_refunds(db, tenant_id)
    return await _scoped(db, AppOrder, tenant_id, order_id)


async def _kitchen_progress(db, order: AppOrder, status: str):
    common = dict(customer_id=order.customer_id, tenant_id=order.tenant_id, order_id=order.id)
    if status == "preparing":
        order.preparing_at = now()
        await notify(db, kind="preparing", title="Preparation started",
                     body=f"Order {order.number} is being prepared.", key=f"preparing:{order.id}", **common)
        return
    order.ready_at = now()
    takeaway = order.order_type == "takeaway"
    await notify(
        db, kind="ready", title="Order ready",
        body=f"Order {order.number} is ready." + (" Come and collect it." if takeaway else ""),
        key=f"ready:{order.id}", **common,
    )
    if takeaway:
        await pickup.issue(db, order, await get_profile(db, order.tenant_id))
        await notify(db, kind="otp_available", title="Pickup code available",
                     body="Open the app to see your pickup code.", key=f"otp:{order.id}", **common)


async def delay_order(db: AsyncSession, staff: User, order_id: int, minutes: int):
    staff_id, tenant_id = staff.id, staff.tenant_id
    await _scoped(db, AppOrder, tenant_id, order_id)
    async with tenant_lock(db, tenant_id):
        order = await _scoped(db, AppOrder, tenant_id, order_id)
        if order.status not in ("confirmed", "preparing"):
            raise HTTPException(409, "Only an order awaiting preparation or in preparation can be delayed")
        order.delay_minutes, order.delay_notified = minutes, True
        await notify(
            db, customer_id=order.customer_id, tenant_id=tenant_id, kind="delayed", title="Order delayed",
            body=f"Order {order.number} is running about {minutes} minutes late.",
            key=f"delay:{order.id}:{minutes}", order_id=order.id,
        )
        audit(db, tenant_id, "staff", staff_id, "order_delayed", "order", order.id, minutes=minutes)
        await db.commit()
    return await _scoped(db, AppOrder, tenant_id, order_id)


async def reservation_action(db: AsyncSession, staff: User, reservation_id: int, action: str, reason: str = ""):
    staff_id, role, tenant_id = staff.id, staff.role, staff.tenant_id
    await _scoped(db, Reservation, tenant_id, reservation_id)
    async with tenant_lock(db, tenant_id):
        reservation = await _scoped(db, Reservation, tenant_id, reservation_id)
        target = _allow(RESERVATION_ACTIONS, action, reservation.status, role)
        order, _ = await _pair(db, None, reservation_id)
        current = now()
        if action in ("check_in", "seat") and current < reservation.starts_at - timedelta(hours=2):
            raise HTTPException(409, "It is too early to check in this booking")
        if action == "no_show":
            profile = await get_profile(db, tenant_id)
            if current < reservation.starts_at + timedelta(minutes=profile.grace_minutes):
                raise HTTPException(409, "The arrival grace period has not ended")
        if action in ("cancel", "no_show"):
            if action == "cancel" and not reason.strip():
                raise HTTPException(422, "Give a reason for cancelling")
            await cancel_booking(
                db, order, reservation, cause="restaurant" if action == "cancel" else "no_show",
                reason=reason.strip() or "Did not arrive", actor_type="staff", actor_id=staff_id,
            )
        else:
            if action == "complete" and order is not None and order.status not in ("completed", "cancelled"):
                raise HTTPException(409, "Serve or cancel the food order first")
            reservation.status = target
            if action == "check_in":
                reservation.checked_in_at = current
            elif action == "seat":
                reservation.checked_in_at = reservation.checked_in_at or current
                reservation.seated_at = current
            else:
                reservation.completed_at = current
        audit(db, tenant_id, "staff", staff_id, f"reservation_{action}", "reservation", reservation.id)
        await db.commit()
    await billing.process_refunds(db, tenant_id)
    return await _scoped(db, Reservation, tenant_id, reservation_id)
